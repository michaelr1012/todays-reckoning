"""用事实判断「今天过得怎么样」，而不是用感受。

为什么需要这一层：目标用户是"觉得自己啥也没干"的人，他的自评系统性偏低。
如果直接拿自评去选语气，"效率高而不自知"的人会先给自己贴一个「彻底摆烂」，
然后被毒舌嘲一句 —— 正好在他最难受的时候补一刀。

所以这一层的规则是：
1. 默认不要求自评（滑条上的「说不好」），AI 先按记录里的事实判断；
2. 自评只当对照信号：自评远低于事实时，用事实的语气，并在证词里点出落差；
3. 证据不够硬就绝不纠正用户，也不硬夸 —— 只夸真实做过的事；
4. 情绪优先：文字里有低落信号时，以上全部让路。

另外一个刻意的约束：**AI 不主动毒舌**。事实评估只在 1–3 档之间浮动，
4、5 档（轻度调侃 / 毒舌自嘲）只能由用户自评触发。他愿意拿自己开玩笑才开。
"""

from __future__ import annotations

from core import reckoning, tones

# 这几类算「向前推进」。娱乐、杂事（吃饭/通勤/家务）和睡眠不算，但也不扣分
PRODUCTIVE_CATEGORIES: tuple[str, ...] = ("学习", "运动", "社交")

# 事实评估的落点：只到 3 档，不主动毒舌
_ACTUAL_BY_EVIDENCE: dict[str, int] = {"strong": 2, "some": 3, "none": 3}

_EVIDENCE_LABEL: dict[str, str] = {
    "strong": "有明显推进",
    "some": "有一点推进",
    "none": "没有可称道的推进",
}


def assess(day: dict) -> dict:
    """按记录里的事实评估今天，返回证据强度和一个 1–5 的实际状态。"""
    segments = day.get("segments") or []
    productive = [
        segment for segment in segments if segment.get("category") in PRODUCTIVE_CATEGORIES
    ]
    productive_minutes = sum(segment.get("minutes") or 0 for segment in productive)
    known_minutes = sum(segment.get("minutes") or 0 for segment in segments)
    prescription_done = bool((day.get("prescription") or {}).get("done"))

    if (
        productive_minutes >= 120
        or len(productive) >= 2
        or (prescription_done and productive_minutes >= 60)
    ):
        evidence = "strong"
    elif productive_minutes > 0 or prescription_done:
        evidence = "some"
    else:
        evidence = "none"

    return {
        "evidence": evidence,
        "evidence_label": _EVIDENCE_LABEL[evidence],
        "productive_minutes": productive_minutes,
        "productive_count": len(productive),
        "known_minutes": known_minutes,
        "prescription_done": prescription_done,
        "actual": _ACTUAL_BY_EVIDENCE[evidence],
    }


def _mood_text(day: dict) -> str:
    parts = [str(day.get("raw_text") or ""), str(day.get("day_summary") or "")]
    parts += [
        str(question.get("answer") or "")
        for question in day.get("questions") or []
        if question.get("answered")
    ]
    return " ".join(part for part in parts if part)


def _valid_feel(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 5:
        return value
    return None


def _underrated_detail(assessment: dict) -> str:
    if assessment["productive_minutes"]:
        return f"{reckoning.humanize(assessment['productive_minutes'])}正向投入"
    return f"{assessment['productive_count']} 件正经事"


def _reason(mode: str, feel: int | None, assessment: dict) -> str:
    if mode == "safety":
        return "文字里有情绪信号，先照顾情绪，不看滑条。"
    if mode == "auto":
        return "按今天的记录判断。"
    if mode == "underrated":
        return (
            f"你自评「{tones.state(feel)}」，但记录里有 {_underrated_detail(assessment)}，"
            "所以按事实来。"
        )
    if mode == "soften":
        return "自评比记录更严，语气稍微收了一点。"
    if mode == "no_evidence":
        return "记录里没有可称道的推进，先不硬夸。"
    return "按你的自评。"


def choose_tone(day: dict, feel_level: int | None = None) -> dict:
    """决定这次用哪套人设，并给出人看的理由。

    返回 ``{"profile", "level", "mode", "reason", "assessment", "feel"}``。
    """
    assessment = assess(day)
    feel = _valid_feel(feel_level)
    text = _mood_text(day)

    if tones.detect_low_mood(text):
        return {
            "profile": dict(tones.SAFETY_VALVE),
            "level": 5 if feel is None else feel,
            "mode": "safety",
            "reason": _reason("safety", feel, assessment),
            "assessment": assessment,
            "feel": feel,
        }

    if feel is None:
        mode, level = "auto", assessment["actual"]
    elif assessment["evidence"] == "strong" and feel - assessment["actual"] >= 2:
        # 自评远低于事实：这才是「效率高而不自知」，用事实的语气，并点出落差
        mode, level = "underrated", assessment["actual"]
    elif assessment["evidence"] == "some" and feel >= 5:
        # 证据只到"一些"，不便把毒舌压下来，但也不跟着加码
        mode, level = "soften", 3
    elif assessment["evidence"] == "none" and feel <= 2:
        # 记录里没有对应的推进，不硬夸
        mode, level = "no_evidence", 3
    else:
        mode, level = "match", feel

    return {
        "profile": tones.tone(level),
        "level": level,
        "mode": mode,
        "reason": _reason(mode, feel, assessment),
        "assessment": assessment,
        "feel": feel,
    }


def feeling_block(day: dict, decision: dict) -> str:
    """写进 prompt 的「自评 vs 事实」说明，决定证词的主线。"""
    mode = decision["mode"]
    feel = decision.get("feel")
    assessment = decision["assessment"]

    if mode == "safety":
        return (
            "情绪优先：这段以安慰为主，不要列举成绩，也不要提「效率」「推进」这类词。"
        )

    if mode == "auto":
        return (
            "用户没有自评。请只依据上面的条目判断今天：有推进就说出具体的事，"
            "没推进就如实写「今天主要是在休息」，不用硬找亮点。"
        )

    if mode == "underrated":
        return (
            f"用户自评：{feel}「{tones.state(feel)}」，明显低于记录。\n"
            f"事实：{assessment['evidence_label']}，{_underrated_detail(assessment)}。\n"
            "证词的主线放在「你以为自己在摆烂，其实你做了这些」：把记录里的事实摆出来，"
            "让他自己看见。不要用「你想错了」「你其实很棒」这种否定或空夸，"
            "也不要在结尾加码布置任务。"
        )

    if mode == "no_evidence":
        return (
            "用户自评不错，但记录里没有对应的推进。不要硬夸，如实写今天做了什么，"
            "语气保持温和。"
        )

    if mode == "soften":
        return (
            f"用户自评：{feel}「{tones.state(feel)}」，但记录里的推进不算多。"
            "语气别太热，肯定要落在具体做过的事上。"
        )

    return f"用户自评：{feel}「{tones.state(feel)}」，和记录基本吻合，按这个状态写。"
