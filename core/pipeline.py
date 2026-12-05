"""从「一句话」到「一张对账卡」的完整流程（聊天式）。

    start_day     用户第一句 → 拆解 → 第一轮追问（问不出来就直接出结论）
    answer_round  回答这一轮 → 回填 → 下一轮追问（问完了就出结论）
    skip_round    不想答 → 直接出结论

关键约定：**追问阶段不生成证词/处方**，只在所有追问结束后生成一次。
这样既省接口调用，也符合"先把时间问清楚，再下判断"的产品逻辑。

这一层只做编排，不 import streamlit。
"""

from __future__ import annotations

from core import llm, models, reckoning

# 一天最多追问 6 个问题（每轮 1–2 个，最多 3 轮）
MAX_QUESTIONS_PER_DAY = 6
# 一轮最多问 2 个，再多就变成审讯了
MAX_QUESTIONS_PER_ROUND = 2


# ————————————————————— 小工具 —————————————————————


def _append_turn(
    day: dict,
    role: str,
    text: str,
    kind: str,
    question_ids: list[str] | None = None,
) -> None:
    day.setdefault("chat", []).append(
        {
            "role": role,
            "text": str(text or ""),
            "kind": kind,
            "question_ids": [str(item) for item in (question_ids or [])],
        }
    )


def _apply_composition(day: dict, composed: dict) -> None:
    """把一次证词/处方的结果写回当天记录（保留处方完成状态）。"""
    done = bool(day["prescription"].get("done"))
    day["testimony"] = composed["testimony"]
    day["prescription"] = composed["prescription"]
    day["prescription"]["done"] = done
    day["tone_key"] = composed["tone_key"]
    day["tone_mode"] = composed["tone_mode"]
    day["tone_reason"] = composed["tone_reason"]
    day["level"] = composed["level"]
    day["cited_facts"] = composed.get("used_fact_ids") or []


def _finish(day: dict, *, ddl_hint: str | None = None) -> None:
    """收尾：生成证词 + 处方，并记一条 final 气泡。"""
    composed = llm.compose_reckoning(
        day,
        day.get("feel_level"),
        ddl_hint=ddl_hint,
        want_prescription=bool(day.get("want_prescription", True)),
    )
    _apply_composition(day, composed)

    # 一句活动都没有（想不起来 / 故意不说还跳过）：给个台阶，别训人
    text = ""
    if not day.get("segments"):
        text = "今天什么也想不起来也没关系。明天哪怕只留下一个词，也比一片空白强。"
    _append_turn(day, "assistant", text, "final")


def _probe(day: dict, targets: list[dict], *, ddl_hint: str | None = None) -> bool:
    """能问就问一轮；问不出来返回 False，由调用方去收尾。"""
    if not targets or len(day.get("questions") or []) >= MAX_QUESTIONS_PER_DAY:
        return False

    asked = {str(key) for key in day.get("asked_anchors") or []}
    fresh = [target for target in targets if target.get("key") not in asked]
    fresh = fresh[:MAX_QUESTIONS_PER_ROUND]
    if not fresh:
        return False

    try:
        data = llm.ask_followups(day, fresh)
        ack = data.get("ack") or ""
        raw_questions = data.get("questions") or []
    except (llm.AuthError, llm.QuotaError):
        raise  # Key 无效或额度问题，不能当成没说话吞掉
    except llm.LLMError:
        # 追问只是锦上添花，接口挂了也不能让对账失败
        data = None
        ack = ""
        raw_questions = reckoning.local_questions(fresh)

    questions = models.normalize_questions(raw_questions)[: len(fresh)]
    # prompt 要求按顺序回一个问题，这里按位置对回 target_key
    for question, target in zip(questions, fresh):
        question["target_key"] = question.get("target_key") or str(target.get("key") or "")
        if not question.get("options"):
            question["options"] = reckoning.answer_options(target)
    questions = [question for question in questions if question.get("target_key")]
    if not questions:
        return False

    day["questions"].extend(questions)
    _append_turn(
        day,
        "assistant",
        ack,
        "probe",
        [question["id"] for question in questions],
    )
    return True


def _append_extracted(day: dict, answer: str, question: dict) -> None:
    """普通追问的回答：可能夹着新的活动和时长，再拆一次追加进来。"""
    try:
        extra = llm.extract_day(
            answer,
            extra_context=f"（这是对「{question.get('anchor') or '某个时段'}」追问的补充回答）",
        )
    except (llm.AuthError, llm.QuotaError):
        raise  # Key 无效或额度问题，不能当成没说话吞掉
    except llm.LLMError:
        return
    for segment in extra["segments"]:
        segment["source"] = "followup"
        day["segments"].append(segment)


def _fill_segment_details(day: dict, segment_id: str, answer: str) -> None:
    """「补细节」的回答：把时长和时段贴回原来那条活动，不再拆一条，避免重复计时。"""
    segment = next(
        (item for item in day["segments"] if item.get("id") == segment_id), None
    )
    if segment is None:
        return

    minutes = models.parse_minutes(answer)
    slot = models.normalize_slot(answer)

    need_minutes = segment.get("minutes") is None
    need_slot = not segment.get("slot")

    if (need_minutes and minutes is None) or (need_slot and slot is None):
        # "三点""一个多小时"这类本地解析不了的，让模型读一次，但只取时长和时段
        try:
            extra = llm.extract_day(answer, extra_context="（用户在补充某件事的时长和时段）")
        except (llm.AuthError, llm.QuotaError):
            raise  # Key 无效或额度问题，不能当成没说话吞掉
        except llm.LLMError:
            extra = {"segments": []}
        for item in extra["segments"]:
            if minutes is None and item.get("minutes"):
                minutes = item["minutes"]
            if slot is None and item.get("slot"):
                slot = item["slot"]

    if minutes is not None and need_minutes:
        segment["minutes"] = minutes
    if slot and need_slot:
        segment["slot"] = slot


# ————————————————————— 三个入口 —————————————————————


def start_day(
    date_str: str,
    raw_text: str,
    *,
    feel_level: int | None = None,
    ddl_hint: str | None = None,
    want_prescription: bool | None = None,
    previous_day: dict | None = None,
    replace_confirmed: bool = False,
) -> dict:
    """用户第一句：拆解 → 第一轮追问，问不出来就直接给结论。

    ``want_prescription=False`` 对应营业牌的「帮我理一理」：只给证词、不给明天建议。
    不传就沿用 ``previous_day`` 的选择（没有则默认给建议）。

    ``previous_day`` 是今天已有的记录（前端用 ``store.get_day(日期)`` 拿到）。
    **传了它，就不会丢用户改过的账**：用户确认过的条目原样保留（章、原因、
    修改历史一起），只把 AI 没确认过的部分换成这次拆出来的，纸条也留着。
    不传 = 旧行为：整天从零重建。

    ``replace_confirmed=True`` 才是真正的"推倒重来"（清空今天请用 ``store.delete_day``）。
    """
    previous = models.normalize_day(previous_day, date_str) if previous_day else None

    kept: list[dict] = []
    if previous is not None and not replace_confirmed:
        kept = [segment for segment in previous["segments"] if segment.get("confirmed")]

    try:
        extracted = llm.extract_day(raw_text)
    except (llm.AuthError, llm.QuotaError):
        raise  # Key 无效或额度问题，不能当成没说话吞掉
    except llm.LLMError:
        # 短句、纯情绪的话（"好无聊""今天啥也没干"）偶尔会拆不出东西。
        # 这时候不能让用户看到"对账失败"，当成"什么都没交代"继续走追问；
        # 如果真的是接口挂了，会在最后生成结论时暴露出来。
        extracted = {"segments": [], "day_summary": ""}

    segments = list(kept)
    if kept:
        # 保留的是用户确认过的账，新拆出来的只补它没有的部分
        seen = {
            (segment.get("activity"), segment.get("category"), segment.get("minutes"))
            for segment in kept
        }
        segments += [
            segment
            for segment in extracted["segments"]
            if (segment.get("activity"), segment.get("category"), segment.get("minutes"))
            not in seen
        ]
    else:
        segments = extracted["segments"]

    if want_prescription is None:
        want_prescription = (
            previous.get("want_prescription", True) if previous is not None else True
        )

    day = models.new_day(date_str, raw_text)
    day["segments"] = segments
    day["day_summary"] = extracted["day_summary"]
    day["feel_level"] = (
        feel_level
        if feel_level is not None
        else (previous.get("feel_level") if previous is not None else None)
    )
    day["want_prescription"] = bool(want_prescription)

    if previous is not None:
        day["carry_note"] = previous.get("carry_note") or ""
        if kept and previous.get("raw_text"):
            # 原话别丢：小票上的"进门原话"要能看到最初是怎么说的
            day["raw_text"] = f"{previous['raw_text']}\n补充：{raw_text}"

    _append_turn(day, "user", raw_text, "opening")

    targets = reckoning.detect_followup_targets(day["segments"])
    if not _probe(day, targets, ddl_hint=ddl_hint):
        _finish(day, ddl_hint=ddl_hint)
    return day


def answer_round(
    day: dict,
    answers: dict[str, str],
    *,
    ddl_hint: str | None = None,
) -> dict:
    """回答这一轮追问（空字符串 = 跳过该题），然后继续下一轮或收尾。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    pending = [question for question in clean["questions"] if not question.get("answered")]
    if not pending:
        return clean

    for question in pending:
        answer = str(answers.get(question["id"]) or "").strip()
        question["answered"] = True
        target_key = str(question.get("target_key") or "")

        if answer:
            question["answer"] = answer
            _append_turn(clean, "user", answer, "answer", [question["id"]])
            if target_key.startswith("detail:"):
                _fill_segment_details(clean, target_key.split(":", 1)[1], answer)
            else:
                _append_extracted(clean, answer, question)

        # 跳过也算问过：记下来，不要下轮再问一遍同样的洞
        if target_key:
            clean["asked_anchors"].append(target_key)
        elif question.get("anchor"):
            clean["asked_anchors"].append(str(question["anchor"]))

    clean["asked_anchors"] = list(dict.fromkeys(clean["asked_anchors"]))

    if not any(question.get("answer") for question in pending):
        _append_turn(clean, "user", "（这轮先跳过）", "answer", [])

    remaining = reckoning.detect_followup_targets(clean["segments"])
    if not _probe(clean, remaining, ddl_hint=ddl_hint):
        _finish(clean, ddl_hint=ddl_hint)
    return clean


def skip_round(day: dict, *, ddl_hint: str | None = None) -> dict:
    """不想答了：把这轮没答的问题全部标记为跳过，直接出结论。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    pending = [question for question in clean["questions"] if not question.get("answered")]
    for question in pending:
        question["answered"] = True
        target_key = str(question.get("target_key") or "")
        if target_key:
            clean["asked_anchors"].append(target_key)
    clean["asked_anchors"] = list(dict.fromkeys(clean["asked_anchors"]))

    if pending:
        _append_turn(
            clean,
            "user",
            "（跳过，直接看结论）",
            "answer",
            [question["id"] for question in pending],
        )
    _finish(clean, ddl_hint=ddl_hint)
    return clean


def rewrite_tone(day: dict, feel_level: int | None, *, ddl_hint: str | None = None) -> dict:
    """按新的自评重写证词/处方，保留「那件事」的完成状态。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    clean["feel_level"] = feel_level

    composed = llm.compose_reckoning(
        clean,
        feel_level,
        ddl_hint=ddl_hint,
        want_prescription=bool(clean.get("want_prescription", True)),
    )
    _apply_composition(clean, composed)
    return clean


def apply_manual_edits(
    day: dict,
    segments: list[dict],
    *,
    ddl_hint: str | None = None,
    keep_prescription: bool = True,
) -> dict:
    """用户手动改了账：记下改了什么，再用新条目重算证词。

    「改过」这件事必须留下来：重算证词时不能把用户的修正冲掉，
    界面也要能标出哪一条是他自己改的。

    默认**保留原来的处方**——用户改的是今天的事实，不是明天的建议。
    想连处方一起换，传 ``keep_prescription=False``。
    """
    clean = models.normalize_day(day, str(day.get("date") or ""))
    previous_prescription = dict(clean.get("prescription") or {})
    old_by_id = {str(item.get("id")): item for item in clean["segments"]}

    merged: list[dict] = []
    for item in segments:
        item = dict(item)
        segment_id = str(item.get("id") or "")
        old = old_by_id.get(segment_id)

        if old is None:
            item["source"] = "user_edit"
            item["confirmed"] = True
            merged.append(item)
            continue

        # 以旧记录为底，只覆盖编辑器管得到的四个字段。
        # 盖章、原因、以及以后新增的字段都不会因为表格没提交而丢掉。
        base = dict(old)
        for field in ("activity", "category", "minutes", "slot"):
            if field in item:
                base[field] = item.get(field)

        changes = [
            {
                "at": models.now_iso(),
                "field": field,
                "from": old.get(field),
                "to": base.get(field),
            }
            for field in ("activity", "category", "minutes", "slot")
            if base.get(field) != old.get(field)
        ]
        if changes:
            base["source"] = "user_edit"
            base["edits"] = (old.get("edits") or []) + changes
            base["confirmed"] = True
        else:
            # 没改的条目保持原样：AI 识别的仍然标 AI 识别，别一起变成「你确认过」
            base["source"] = old.get("source")
            base["edits"] = old.get("edits") or []
            base["confirmed"] = bool(old.get("confirmed"))
        merged.append(base)

    clean["segments"] = models.normalize_segments(merged)

    # rewrite=True：用户刚改过账，上一版证词作废，必须重写（否则模型会照抄旧句子）
    composed = llm.compose_reckoning(
        clean,
        clean.get("feel_level"),
        ddl_hint=ddl_hint,
        rewrite=True,
        want_prescription=bool(clean.get("want_prescription", True)),
    )
    _apply_composition(clean, composed)

    if keep_prescription and previous_prescription.get("action"):
        clean["prescription"] = previous_prescription
    return clean


def shrink_prescription(day: dict, *, ddl_hint: str | None = None) -> dict:
    """用户点「还是太大」：把明天那件事再缩小一档。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    shrunk = llm.shrink_prescription(clean, ddl_hint=ddl_hint)

    done = bool(clean["prescription"].get("done"))
    clean["prescription"] = shrunk
    clean["prescription"]["done"] = done
    return clean


# ————————————————————— 拆账 / 盖章 / 纸条 —————————————————————


def split_fact(
    day: dict,
    fact_id: str,
    parts: list[dict],
    *,
    ddl_hint: str | None = None,
    keep_prescription: bool = True,
    stamp_to: int | None = None,
) -> dict:
    """把一条账拆成几段：例如「B 站 70 分钟」→ 学习 50 + 待确认 20。

    ``parts`` 里每段是 ``{"activity": ..., "category": ..., "minutes": ...}``。
    如果几段加起来不到原时长，会自动补一段「用途待确认」，保证总时长不变。

    如果加起来**超过**原时长，直接抛 ``ValueError``（消息可直接展示），
    原账保持不动——不能让用户越拆越多。

    原账上如果盖过章，``stamp_to`` 决定这枚章跟哪一段走（0 = 返回列表里的第一段，
    默认 0）。章和当初写的原因会一起搬过去，不会因为拆账丢掉。
    """
    clean = models.normalize_day(day, str(day.get("date") or ""))
    previous_prescription = dict(clean.get("prescription") or {})
    segments = clean["segments"]
    index = next(
        (i for i, item in enumerate(segments) if str(item.get("id")) == str(fact_id)), None
    )
    if index is None:
        raise ValueError("没有找到要拆分的那条账")

    original = segments[index]
    total = original.get("minutes") or 0
    stamp_weight = str(original.get("weight") or "")
    stamp_note = str(original.get("weight_note") or "")

    new_parts: list[dict] = []
    used = 0
    for part in parts:
        minutes = models.parse_minutes(part.get("minutes"))
        if not minutes:
            continue
        used += minutes
        new_parts.append(
            {
                "activity": str(part.get("activity") or original.get("activity") or "")[:120],
                "category": part.get("category") or "待确认",
                "minutes": minutes,
                "slot": part.get("slot") or original.get("slot"),
                "source": "user_edit",
                "confirmed": True,
            }
        )

    if not new_parts:
        raise ValueError("拆分至少要有一段的时长")

    if total and used > total:
        raise ValueError(
            f"超过原时长：原账只有 {total} 分钟，你拆出了 {used} 分钟，请改小一点"
        )

    if total and used < total:
        new_parts.append(
            {
                "activity": f"{original.get('activity')}（用途待确认）",
                "category": "待确认",
                "minutes": total - used,
                "slot": original.get("slot"),
                "source": "user_edit",
                "confirmed": True,
            }
        )

    # 原账上的章不能因为拆账掉了：默认跟第一段，界面可以让用户选跟哪一段。
    # 传了越界的下标说明前端算错了，直接报错，别静默挪到第一段把 bug 埋掉。
    if stamp_weight and new_parts:
        if stamp_to is None:
            target = 0
        elif (
            not isinstance(stamp_to, int)
            or isinstance(stamp_to, bool)
            or stamp_to < 0
            or stamp_to >= len(new_parts)
        ):
            raise ValueError(
                f"stamp_to 超出范围：拆完只有 {len(new_parts)} 段，收到 {stamp_to!r}"
            )
        else:
            target = stamp_to
        new_parts[target]["weight"] = stamp_weight
        new_parts[target]["weight_note"] = stamp_note

    segments[index : index + 1] = new_parts
    clean["segments"] = models.normalize_segments(segments)

    composed = llm.compose_reckoning(
        clean,
        clean.get("feel_level"),
        ddl_hint=ddl_hint,
        rewrite=True,
        want_prescription=bool(clean.get("want_prescription", True)),
    )
    _apply_composition(clean, composed)

    if keep_prescription and previous_prescription.get("action"):
        clean["prescription"] = previous_prescription
    return clean


def mark_weight(day: dict, fact_id: str, weight: str, note: str = "") -> dict:
    """给某一笔盖章「这件事挺费劲」。只记录分量，不改时长、不重算。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    for segment in clean["segments"]:
        if str(segment.get("id")) == str(fact_id):
            segment["weight"] = weight if weight in models.WEIGHTS else ""
            segment["weight_note"] = str(note or "").strip()[:120]
            break
    return clean


def clear_stamp(day: dict, fact_id: str) -> dict:
    """取消某一笔的章（盖错了 / 想改主意）。

    和 ``mark_weight(day, fact_id, "")`` 等价，单独给前端一个语义清楚的入口。
    """
    return mark_weight(day, fact_id, "", "")


def save_carry_note(day: dict, text: str) -> dict:
    """抽屉里那张「下次从哪接」的纸条。"""
    clean = models.normalize_day(day, str(day.get("date") or ""))
    clean["carry_note"] = str(text or "").strip()[:300]
    return clean
