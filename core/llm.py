"""OpenAI 兼容接口（默认 DeepSeek）的调用层。

对外只暴露三个业务函数：
- ``extract_day``      一句话 -> 事实条目
- ``compose_reckoning`` 事实条目 -> 证词 + 处方
- ``ask_followups``    时间缺口 -> 1–2 个带锚点的追问

返回值都已经过 ``core.models`` 规范化，UI 不需要再处理 JSON 细节。
所有失败都抛 ``LLMError``，由 UI 决定怎么提示用户。
"""

from __future__ import annotations

import json
import re

import requests

from core import config, models, prompts, reckoning, state, tones


class LLMError(RuntimeError):
    """接口不可用 / 返回内容不是合法 JSON / 关键字段缺失。"""


class AuthError(LLMError):
    """Key 无效或过期（401）——这类错误不该被"当成没说话"吞掉。"""


class QuotaError(LLMError):
    """余额不足或限流（402 / 429）——同上，要让人看见。"""


def ping() -> None:
    """用一次最小请求验证 Key 是否真的能用（会消耗一次调用额度）。"""
    _request(
        [{"role": "user", "content": '只回复这个 JSON：{"ok": true}'}],
        temperature=0,
        max_tokens=8,
    )


# 界面层可以注入一个"调用前检查"（比如每会话次数上限）。
# core 不 import streamlit，所以这里只留一个空钩子，由 app.py 填。
CALL_GUARD = None


def _request(messages: list[dict], *, temperature: float, max_tokens: int) -> str:
    """发一次请求，返回模型原文。"""
    if CALL_GUARD is not None:
        CALL_GUARD()

    api_key = config.api_key()
    if not api_key:
        raise LLMError(
            "没有读到 API Key。请把 .env.example 复制成 .env，填入 DEEPSEEK_API_KEY，然后重启应用。"
        )

    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }

    try:
        response = requests.post(
            f"{config.LLM_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=config.LLM_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise LLMError(f"接口超时（{config.LLM_TIMEOUT:.0f} 秒），稍后重试。") from exc
    except requests.RequestException as exc:
        raise LLMError(f"网络请求失败：{exc}") from exc

    if response.status_code == 401:
        raise AuthError(
            "API Key 无效或已过期（401）。本地运行请检查 .env；"
            "部署在云端请检查平台 Secrets 里的 DEEPSEEK_API_KEY，改完记得重启应用。"
        )
    if response.status_code == 402:
        raise QuotaError("账户余额不足（402）。")
    if response.status_code == 429:
        raise QuotaError("接口限流或额度用尽（429），等一会儿再试。")
    if response.status_code >= 400:
        raise LLMError(f"接口返回 {response.status_code}：{response.text[:200]}")

    try:
        body = response.json()
        content = body["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"接口返回格式异常：{response.text[:200]}") from exc

    return str(content)


def _chat_json(
    system: str,
    user: str,
    *,
    temperature: float = 0.3,
    max_tokens: int = 1200,
) -> dict:
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    content = _request(messages, temperature=temperature, max_tokens=max_tokens)

    try:
        return _loads_json(content)
    except LLMError:
        # 很短或很情绪化的输入（"好无聊""今天啥也没干"）偶尔会让模型漏掉 JSON 包装。
        # 带上它刚才的输出纠正一次，比直接把错误甩给用户强。
        messages = messages + [
            {"role": "assistant", "content": content[:300]},
            {
                "role": "user",
                "content": "上一次的输出不是合法 JSON。请只输出一个 JSON 对象，不要任何解释、不要代码块。",
            },
        ]
        retry = _request(messages, temperature=0.0, max_tokens=max_tokens)
        return _loads_json(retry)


def _loads_json(content: str) -> dict:
    """容忍模型偶尔套的 markdown 代码块或前后废话。"""
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("模型没有返回 JSON，请重试。")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError("模型返回的 JSON 无法解析，请重试。") from exc

    if not isinstance(data, dict):
        raise LLMError("模型返回的 JSON 不是对象，请重试。")
    return data


# ————————————————————— 提示词拼装 —————————————————————


def facts_block(day: dict) -> str:
    """把条目写成"事实清单"，明确标注哪些时长是用户亲口说的。"""
    segments = day.get("segments") or []
    if not segments:
        return "事实条目：无（用户没有交代任何具体活动）。"

    lines = ["事实条目（括号里的 id 用来在 used_facts 里引用）："]
    for index, segment in enumerate(segments, start=1):
        minutes = segment.get("minutes")
        if minutes:
            duration = f"{minutes} 分钟（{reckoning.humanize(minutes)}，用户明确说了）"
        else:
            duration = "时长未知（用户没说，严禁编造数字）"
        slot = segment.get("slot") or "时段未说明"
        source = models.source_label(segment.get("source"))
        lines.append(
            f"{index}. (id={segment.get('id')}) [{segment.get('category')}] "
            f"{segment.get('activity')} — {duration} — {slot} — 来源：{source}"
        )

    unknown = sum(1 for segment in segments if not segment.get("minutes"))
    lines.append(f"共 {len(segments)} 条，其中 {unknown} 条时长未知。")
    return "\n".join(lines)


def _answers_block(day: dict) -> str:
    answers = [
        (question.get("anchor") or "某个时段", question.get("answer"))
        for question in day.get("questions") or []
        if question.get("answered") and question.get("answer")
    ]
    if not answers:
        return "追问补全：无。"
    lines = ["追问补全（用户刚刚补充的回答，已计入上面的事实条目）："]
    lines += [f"- {anchor}：{answer}" for anchor, answer in answers]
    return "\n".join(lines)


def _previous_block(day: dict, *, rewrite: bool = False) -> str:
    if rewrite:
        # 用户刚改过账：上一版证词已经过期，留着它模型会照抄
        return "注意：用户刚刚修改了账目，上一版证词已作废。必须完全基于新的事实重写，不要沿用旧句子。"
    testimony = (day.get("testimony") or "").strip()
    if not testimony:
        return ""
    return f"上一版证词（仅供参考，可以完全重写）：{testimony}"


def _gaps_block(targets: list[dict]) -> str:
    """把追问目标写成模型好执行的任务清单（两类缺口，各自的问法不同）。"""
    if not targets:
        return "（无）"

    lines: list[str] = []
    for index, target in enumerate(targets, start=1):
        kind = target.get("kind")
        if kind == "detail":
            missing: list[str] = []
            if target.get("need_duration"):
                missing.append("花了多久")
            if target.get("need_slot"):
                missing.append("在什么时候")
            lines.append(
                f"{index}. 类型：补细节｜锚点：{target.get('anchor')}｜"
                f"他说做了「{target.get('activity')}」，但没说{'、'.join(missing)}。"
                "把缺的这部分问出来，给具体选项（半小时/一小时；上午/下午/晚上）。"
            )
        elif kind == "slot":
            lines.append(
                f"{index}. 类型：补空白｜锚点：{target.get('anchor')}｜"
                "这个时段他什么都没交代，问他那段时间在做什么。"
            )
        elif kind == "open":
            lines.append(
                f"{index}. 类型：补空白｜锚点：今天｜"
                "他说今天什么都没做。不要质问，先接住这句，再问他今天大概都做了些什么"
                "（躺着、刷手机也算），给点具体例子让他好开口。"
            )
        else:
            lines.append(
                f"{index}. 类型：补空白｜锚点：今天整体｜"
                "他交代的时间不够填满一天，问他剩下的大块时间大致花在哪了。"
            )
    return "\n".join(lines)


# ————————————————————— 三个业务函数 —————————————————————


def extract_day(raw_text: str, *, extra_context: str = "") -> dict:
    """一句话 -> ``{"segments": [...], "day_summary": str}``。"""
    text = (raw_text or "").strip()
    if not text:
        raise LLMError("先写一句今天做了什么，再来对账。")

    user = prompts.EXTRACT_USER.substitute(
        raw_text=text,
        extra_context=extra_context.strip(),
    )
    data = _chat_json(prompts.EXTRACT_SYSTEM, user, temperature=0.1, max_tokens=1000)

    segments = models.normalize_segments(data.get("segments"))
    # 拆不出条目不是错误：「今天什么都没做」本来就是合法输入，
    # 由后续的追问去接住它，不能让用户看到"对账失败"。
    return {
        "segments": segments,
        "day_summary": str(data.get("day_summary") or "").strip()[:40],
    }


def _first_text(payload: dict, keys: tuple[str, ...]) -> str:
    """按顺序取第一个非空字符串（兼容英文键和队友模板的中文键）。"""
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def compose_reckoning(
    day: dict,
    feel_level: int | None = None,
    *,
    ddl_hint: str | None = None,
    rewrite: bool = False,
    want_prescription: bool = True,
) -> dict:
    """事实条目 + 自评 -> ``{"testimony", "prescription", "tone_*", "level"}``。

    语气由 ``state.choose_tone()`` 决定：默认按事实判断；用户自评只当对照信号；
    命中低落情绪词就强制走安全阀。处方时长会被该人设的上限硬性收口。
    """
    decision = state.choose_tone(day, feel_level)
    profile = decision["profile"]

    system = prompts.COMPOSE_SYSTEM.substitute(
        common_rules=tones.COMMON_RULES,
        tone_name=profile["name"],
        persona=profile["persona"],
        max_minutes=profile["max_minutes"],
        safety_line=tones.safety_line(profile),
        prescription_switch=(
            ""
            if want_prescription
            else "注意：用户这次只想把今天理清楚，不要给明天建议——prescription 返回空对象 {}。"
        ),
        examples=tones.format_examples(profile),
    )
    user = prompts.COMPOSE_USER.substitute(
        date=day.get("date", ""),
        raw_text=day.get("raw_text", ""),
        facts_block=facts_block(day),
        ddl_block=ddl_hint or "用户还没有录入 DDL。",
        answers_block=_answers_block(day),
        feeling_block=state.feeling_block(day, decision),
        previous_block=_previous_block(day, rewrite=rewrite),
    )
    data = _chat_json(system, user, temperature=0.7, max_tokens=900)

    testimony = _first_text(data, ("testimony", "证词"))
    if not testimony:
        raise LLMError("模型没有写出证词，请重试。")

    prescription = models.normalize_prescription(data.get("prescription") or data.get("处方"))
    if want_prescription and not prescription["action"]:
        raise LLMError("模型没有给出具体处方，请重试。")
    if not want_prescription:
        # 用户选了「只理一理」：就算模型给了建议也不展示
        prescription = {
            "action": "",
            "duration_minutes": None,
            "reason": "",
            "tip": "",
            "done": False,
        }

    # prompt 里写了上限，这里再硬收一次：光靠 prompt 约束不住模型
    cap = int(profile["max_minutes"])
    minutes = prescription["duration_minutes"]
    if minutes is not None or prescription["action"]:
        if minutes is None:
            minutes = min(30, cap)
        prescription["duration_minutes"] = max(5, min(minutes, cap))

    # 证词引用了哪几条事实（只保留真实存在的 id，防止模型编造）
    raw_cited = data.get("used_facts") or data.get("引用")
    valid_ids = {str(segment.get("id")) for segment in day.get("segments") or []}
    used_fact_ids = []
    if isinstance(raw_cited, list):
        for item in raw_cited:
            text = str(item).strip()
            if text in valid_ids and text not in used_fact_ids:
                used_fact_ids.append(text)

    return {
        "testimony": testimony,
        "prescription": prescription,
        "tone_key": profile["key"],
        "tone_name": profile["name"],
        "tone_mode": decision["mode"],
        "tone_reason": decision["reason"],
        "level": decision["level"],
        "used_fact_ids": used_fact_ids,
    }


def shrink_prescription(day: dict, *, ddl_hint: str | None = None) -> dict:
    """把处方再缩小一档（用户点「还是太大」时）。

    无论模型给出多长，新时长都会被压到"比原来更小"的上限以内。
    """
    current = day.get("prescription") or {}
    old_minutes = int(current.get("duration_minutes") or 10)
    ceiling = max(5, min(20, old_minutes - 5)) if old_minutes > 5 else 5

    user = prompts.SHRINK_USER.substitute(
        action=current.get("action") or "（还没有）",
        minutes=str(old_minutes),
        reason=current.get("reason") or "（没有写）",
        facts_block=facts_block(day),
        ddl_block=ddl_hint or "用户还没有录入 DDL。",
    )
    data = _chat_json(prompts.SHRINK_SYSTEM, user, temperature=0.7, max_tokens=400)

    prescription = models.normalize_prescription(data)
    if not prescription["action"]:
        raise LLMError("没能想出更小的动作，再试一次？")

    minutes = prescription["duration_minutes"] or ceiling
    prescription["duration_minutes"] = max(5, min(minutes, ceiling))
    return prescription


def ask_followups(day: dict, targets: list[dict]) -> dict:
    """追问目标 -> ``{"ack": 一句回应, "questions": [...]}``。

    顺序与目标一致，便于回填对位；ack 是"别只追问"的那半句。
    """
    if not targets:
        return {"ack": "", "questions": []}

    asked = "、".join(str(anchor) for anchor in day.get("asked_anchors") or []) or "无"
    user = prompts.QUESTIONS_USER.substitute(
        raw_text=day.get("raw_text", ""),
        facts=facts_block(day),
        gaps=_gaps_block(targets),
        asked=asked,
    )
    data = _chat_json(
        prompts.QUESTIONS_SYSTEM,
        user,
        temperature=0.6,
        max_tokens=500,
    )
    return {
        "ack": str(data.get("ack") or data.get("回应") or "").strip(),
        "questions": models.normalize_questions(data.get("questions")),
    }
