"""今日小票：把一天里用户真正确认过的东西，排成一张可以回看的单据。

只做组装，不做请求、不碰 UI。小票上出现的每个数字都来自 `segments`，
所以"改过账 → 小票跟着变"是天然的，不需要额外同步。
"""

from __future__ import annotations

from core import reckoning


def build_receipt(day: dict) -> dict:
    """返回一张小票需要的全部数据。"""
    segments = day.get("segments") or []

    facts = [
        {
            "activity": segment.get("activity") or "",
            "category": segment.get("category") or "",
            "minutes": segment.get("minutes"),
            "slot": segment.get("slot"),
            "source": segment.get("source"),
            "weight": segment.get("weight") or "",
            "weight_note": segment.get("weight_note") or "",
        }
        for segment in segments
    ]

    summary = reckoning.summarize(segments)
    return {
        "date": day.get("date") or "",
        "opening": day.get("raw_text") or "",
        "facts": facts,
        "total_minutes": summary["known_minutes"],
        "unknown_count": summary["unknown_count"],
        "by_category": summary["by_category"],
        "testimony": day.get("testimony") or "",
        "prescription": day.get("prescription") or {},
        "stamps": [fact for fact in facts if fact["weight"]],
        "carry_note": day.get("carry_note") or "",
    }
