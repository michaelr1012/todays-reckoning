"""自检：只理账 → 盖章 → 拆账 → 小票，全程不调用接口。

用法（项目根目录）：
    python scripts/check_flow.py

它演示并打印这一轮修的三件事：
1. 选了「只理账」后，拆账不会冒出明日处方；
2. 只改一笔，另一笔仍是「AI 识别」；
3. 先盖章再拆账，章和原因跟着走到指定的那一段。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import llm, models, pipeline, receipt  # noqa: E402

EMPTY = {"action": "", "duration_minutes": None, "reason": "", "tip": "", "done": False}


def _stub_everything() -> None:
    """把三个会调接口的地方换成固定返回，保证离线可跑。"""

    def fake_extract(raw_text: str, extra_context: str = "") -> dict:
        return {
            "segments": models.normalize_segments(
                [
                    {
                        "id": "f1",
                        "category": "娱乐",
                        "activity": "B站看视频",
                        "minutes": 70,
                        "slot": "下午",
                    }
                ]
            ),
            "day_summary": "B站 70 分钟",
        }

    def fake_ask(day: dict, targets: list[dict]) -> dict:
        return {"ack": "嗯，先记着。", "questions": []}

    def fake_compose(
        day: dict,
        feel_level=None,
        *,
        ddl_hint=None,
        rewrite=False,
        want_prescription=True,
    ) -> dict:
        prescription = (
            {
                "action": "明天先打开报告写一句",
                "duration_minutes": 15,
                "reason": "示例",
                "tip": "示例",
                "done": False,
            }
            if want_prescription
            else dict(EMPTY)
        )
        return {
            "testimony": f"（示例证词）今天你记下了 {len(day.get('segments') or [])} 笔账。",
            "prescription": prescription,
            "tone_key": "level_3",
            "tone_mode": "auto",
            "tone_reason": "",
            "level": 3,
            "used_fact_ids": [],
        }

    llm.extract_day = fake_extract
    llm.ask_followups = fake_ask
    llm.compose_reckoning = fake_compose


def main() -> None:
    _stub_everything()

    # 1）营业牌选「只理一理」
    day = pipeline.start_day("2026-12-04", "B站 70 分钟", want_prescription=False)
    day = pipeline.skip_round(day)
    print("① 只理账：want_prescription =", day["want_prescription"])
    print("   处方动作 =", repr(day["prescription"]["action"]), "（应为空）")

    # 2）给这一笔盖章
    day = pipeline.mark_weight(day, "f1", "heavy", "拖了一周才敢打开")
    print("② 盖章后：", day["segments"][0]["activity"], "→", models.WEIGHT_LABELS["heavy"], "|", day["segments"][0]["weight_note"])

    # 3）拆成 学习 50 + 待确认 20，章跟第一段
    day = pipeline.split_fact(
        day,
        "f1",
        [{"activity": "B站看线代课程", "category": "学习", "minutes": 50}],
        stamp_to=0,
    )
    for segment in day["segments"]:
        stamp = f"【{models.WEIGHT_LABELS.get(segment['weight'], '')}】" if segment["weight"] else ""
        print(f"   {segment['activity']:<18} {segment['category']:<4} {segment['minutes']:>3} 分钟 {stamp}")
    print("   总时长 =", sum(segment["minutes"] or 0 for segment in day["segments"]))

    # 4）小票
    ticket = receipt.build_receipt(day)
    print("③ 小票：总时长 =", ticket["total_minutes"], "| 章 =", len(ticket["stamps"]), "枚")
    print("   小票上的处方 =", repr(ticket["prescription"].get("action", "")), "（只理账时应为空）")

    # 5）F2：另起一天，只给「待确认」那笔盖章，再改「学习」那笔，存盘重读
    day2 = pipeline.split_fact(
        pipeline.skip_round(
            pipeline.start_day("2026-12-04", "B站 70 分钟", want_prescription=False)
        ),
        "f1",
        [{"activity": "B站看线代", "category": "学习", "minutes": 50}],
    )
    pending = next(segment for segment in day2["segments"] if segment["category"] == "待确认")
    day2 = pipeline.mark_weight(day2, pending["id"], "heavy", "最难熬的是等数据那 20 分钟")

    segments = [dict(segment) for segment in day2["segments"]]
    study = next(i for i, segment in enumerate(segments) if segment["category"] == "学习")
    segments[study]["minutes"] = 45
    day2 = pipeline.apply_manual_edits(day2, segments)

    import tempfile

    from core.storage import JsonStore

    store = JsonStore(Path(tempfile.mkdtemp()) / "data.json")
    store.save_day(day2)
    reloaded = store.get_day(day2["date"])

    stamped = [segment for segment in reloaded["segments"] if segment["weight"] == "heavy"]
    total = sum(segment["minutes"] or 0 for segment in reloaded["segments"])
    note = stamped[0]["weight_note"] if stamped else "丢了"
    print(f"④ 改一笔后存盘重读：章 {len(stamped)} 枚 | 原因 = 「{note}」 | 总时长 = {total}")


if __name__ == "__main__":
    main()
