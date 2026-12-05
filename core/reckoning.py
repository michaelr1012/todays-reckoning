"""对账计算：分类汇总、时间缺口检测、兜底追问。

全部是纯函数（不 import streamlit、不发网络请求），可以直接 pytest。
"""

from __future__ import annotations

import datetime as dt

from core.models import CATEGORIES, SLOT_RANGES, SLOTS

# 一天可支配时间的粗略上限，只用于提示"还有大块时间没交代"，不当事实
AWAKE_MINUTES = 16 * 60

# 这两段基本就是睡觉时间。追问"那会儿在做什么"的收益极低，
# 还容易让人觉得自己被查岗，所以永远不当时间缺口。
SLEEP_SLOTS = frozenset({"深夜", "清晨"})


def summarize(segments: list[dict]) -> dict:
    """按分类汇总已知时长，并把「未知时长」单独计数。

    ``known_minutes`` 只累加用户真的说过的时长；``minutes`` 为 None 的条目
    只进 ``unknown_count``，绝不按 0 混进占比。
    """
    by_category = {category: 0 for category in CATEGORIES}
    unknown_by_category = {category: 0 for category in CATEGORIES}
    unknown_count = 0

    for segment in segments:
        category = segment.get("category") or "杂事"
        minutes = segment.get("minutes")
        if minutes:
            by_category[category] = by_category.get(category, 0) + int(minutes)
        else:
            unknown_count += 1
            unknown_by_category[category] = unknown_by_category.get(category, 0) + 1

    known_minutes = sum(by_category.values())
    return {
        "by_category": by_category,
        "known_minutes": known_minutes,
        "unknown_count": unknown_count,
        "unknown_by_category": unknown_by_category,
        "segment_count": len(segments),
        "counted_segments": sum(1 for segment in segments if segment.get("minutes")),
        "share": {
            category: (minutes / known_minutes if known_minutes else 0.0)
            for category, minutes in by_category.items()
        },
    }


def detect_followup_targets(
    segments: list[dict],
    *,
    now: dt.datetime | None = None,
    limit: int = 2,
) -> list[dict]:
    """找出该追问的洞，最多 ``limit`` 个。

    三类目标，按这个优先级：

    - ``detail``：他交代了做了什么，但缺时长或缺时段。这是最有价值的一类——
      没有时长，饼图就画不出来；没有时段，时间线就立不起来。
    - ``slot``：他交代的时段之外，还有某个已经过去的时段完全没提。
    - ``total``：兜底，提示还有大块时间没交代。

    深夜（00:00–05:00）和清晨（05:00–08:00）永远不当缺口 —— 那段大概率是睡觉。
    也正因为 detail 这类不依赖"时段是否已经过去"，早上对账也能问出东西。
    """
    now = now or dt.datetime.now()
    current = now.hour + now.minute / 60.0

    # 一句活动都没拆出来（"今天什么都没做"）：给一个开放式问题，
    # 这句话本来就是目标用户最常说的，必须接得住，不能报错。
    if not segments:
        return [
            {
                "key": "open:today",
                "kind": "open",
                "anchor": "今天",
                "activity": None,
                "minutes": None,
                "slot": None,
                "weight": 0,
            }
        ]

    # 先补细节：缺时长的优先（饼图靠它），其次缺时段的
    missing_minutes = [
        segment
        for segment in segments
        if segment.get("minutes") is None and segment.get("activity")
    ]
    missing_slot = [
        segment
        for segment in segments
        if segment.get("minutes") is not None
        and not segment.get("slot")
        and segment.get("activity")
    ]
    ordered = missing_minutes + missing_slot
    if ordered:
        return [
            {
                "key": f"detail:{segment['id']}",
                "kind": "detail",
                "anchor": segment.get("activity") or "那件事",
                "activity": segment.get("activity") or "那件事",
                "minutes": segment.get("minutes"),
                "slot": segment.get("slot"),
                "need_duration": segment.get("minutes") is None,
                "need_slot": not segment.get("slot"),
                "weight": segment.get("minutes") or 0,
            }
            for segment in ordered[:limit]
        ]

    covered = {segment.get("slot") for segment in segments if segment.get("slot")}
    targets: list[dict] = []
    for slot in SLOTS:
        if slot in SLEEP_SLOTS:
            continue
        start, end = SLOT_RANGES[slot]
        if current < end:
            continue
        if slot in covered:
            continue
        targets.append(
            {
                "key": f"slot:{slot}",
                "kind": "slot",
                "anchor": f"{slot}（{start:02d}:00–{end:02d}:00）",
                "activity": None,
                "minutes": None,
                "slot": slot,
                "weight": (end - start) * 60,
            }
        )

    targets.sort(key=lambda target: target["weight"], reverse=True)
    targets = targets[:limit]
    if targets:
        return targets

    summary = summarize(segments)
    missing = AWAKE_MINUTES - summary["known_minutes"]
    if current >= 12 and summary["known_minutes"] and missing >= 180:
        return [
            {
                "key": "total",
                "kind": "total",
                "anchor": "今天整体",
                "activity": None,
                "minutes": None,
                "slot": None,
                "weight": missing,
            }
        ]
    return []


def answer_options(target: dict) -> list[str]:
    """能给"点一下就答"的选项就给，给不了就让用户自己写。

    只对"单纯缺时长"或"单纯缺时段"的追问给选项；两样都缺时选项会互相冲突，
    直接用输入框。
    """
    if target.get("kind") != "detail":
        return []

    need_duration = bool(target.get("need_duration"))
    need_slot = bool(target.get("need_slot"))

    if need_duration and not need_slot:
        return ["约 30 分钟", "约 1 小时", "约 2 小时", "更久"]
    if need_slot and not need_duration:
        return ["上午", "下午", "晚上"]
    return []


def local_questions(targets: list[dict], *, limit: int = 2) -> list[dict]:
    """不走模型也能问的兜底追问，同样带锚点，并且带上 target_key 用于去重。"""
    questions: list[dict] = []
    for target in targets[:limit]:
        kind = target.get("kind")
        if kind == "detail":
            activity = target.get("activity") or "那件事"
            if target.get("need_duration") and target.get("need_slot"):
                text = f"「{activity}」大概花了多久，是在上午、下午还是晚上？"
            elif target.get("need_duration"):
                text = f"「{activity}」大概花了多久？半小时、一小时，还是更久？"
            else:
                text = f"「{activity}」是在上午、下午还是晚上？"
        elif kind == "open":
            text = "那今天大概都做了些什么？躺着、刷手机也算，随便说一两件就行。"
        elif kind == "slot":
            text = f"{target['anchor']} 这段时间在你刚才的交代里是空着的，那会儿在做什么？"
        else:
            hours = max(1, round(target.get("weight", 0) / 60))
            text = (
                f"你今天只交代了大约 {round((AWAKE_MINUTES - target.get('weight', 0)) / 60)} 小时，"
                f"剩下 {hours} 小时去哪了？"
            )
        questions.append(
            {
                "question": text,
                "anchor": target.get("anchor"),
                "target_key": target.get("key"),
            }
        )
    return questions


def humanize(minutes: int | None) -> str:
    """分钟数 -> 人话。None 一律显示「未知」。"""
    if not minutes:
        return "未知"
    if minutes < 60:
        return f"{minutes} 分钟"
    hours, rest = divmod(int(minutes), 60)
    if rest == 0:
        return f"{hours} 小时"
    return f"{hours} 小时 {rest} 分"


def day_category_minutes(day: dict | None) -> dict[str, int]:
    if not day:
        return {category: 0 for category in CATEGORIES}
    return summarize(day.get("segments") or [])["by_category"]
