"""纯逻辑测试：时长解析、规范化、缺口检测、本地存储、DDL 倒计时。"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from core import ddl as ddl_core
from core import models, reckoning
from core.storage import JsonStore


# ————————————————————— 时长：绝不编数字 —————————————————————


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (180, 180),
        (180.4, 180),
        ("180", 180),
        ("3小时", 180),
        ("3 h", 180),
        ("45分钟", 45),
        ("半小时", 30),
        ("0", None),
        (-5, None),
        ("", None),
        (None, None),
        ("不知道", None),
        (True, None),
    ],
)
def test_parse_minutes(raw, expected):
    assert models.parse_minutes(raw) == expected


def test_parse_minutes_caps_one_day():
    assert models.parse_minutes("30小时") == models.MAX_MINUTES


def test_segment_without_activity_is_dropped():
    assert models.normalize_segment({"category": "学习", "minutes": 60}) is None


def test_missing_minutes_stays_unknown():
    segment = models.normalize_segment({"category": "学习", "activity": "复习"})
    assert segment is not None
    assert segment["minutes"] is None


def test_confirmed_category_beats_keyword_inference():
    """用户确认过的分类，不能被「B站」这类关键词翻回去。"""
    confirmed = models.normalize_segment(
        {"activity": "B站看线代课程", "category": "学习", "confirmed": True}
    )
    assert confirmed["category"] == "学习"

    guessed = models.normalize_segment({"activity": "B站看线代课程", "category": "学习"})
    assert guessed["category"] == "娱乐"  # 没确认过，关键词优先


def test_unknown_category_falls_back_to_misc():
    assert models.normalize_category("打游戏") == "娱乐"
    assert models.normalize_category("量子纠缠") == "杂事"


def test_category_is_inferred_from_the_activity_text():
    """模型把跑步归成杂事/娱乐，也要按活动词纠正成运动。"""
    assert models.infer_category("晨跑", "杂事") == "运动"
    assert models.infer_category("和室友打羽毛球", "娱乐") == "运动"
    assert models.infer_category("吃饭", "杂事") == "杂事"
    assert models.infer_category("图书馆写作业", "杂事") == "学习"
    assert models.infer_category("量子纠缠", "学习") == "学习"  # 没命中关键词就信模型


def test_longest_keyword_wins():
    # "图书馆"比"看剧"更具体
    assert models.infer_category("在图书馆看剧", "娱乐") == "学习"


def test_exercise_gets_its_own_category():
    segment = models.normalize_segment(
        {"category": "杂事", "activity": "晚上去操场跑步", "minutes": 40}
    )
    assert segment is not None
    assert segment["category"] == "运动"


def test_slot_normalization():
    assert models.normalize_slot("下午三点") == "下午"
    assert models.normalize_slot("14:00-18:00") == "下午"
    assert models.normalize_slot("") is None


# ————————————————————— 汇总 —————————————————————


def test_summary_excludes_unknown_minutes():
    segments = models.normalize_segments(
        [
            {"category": "学习", "activity": "上课", "minutes": 180, "slot": "上午"},
            {"category": "娱乐", "activity": "刷手机", "slot": "晚上"},
        ]
    )
    summary = reckoning.summarize(segments)

    assert summary["known_minutes"] == 180
    assert summary["unknown_count"] == 1
    assert summary["by_category"]["娱乐"] == 0
    assert summary["share"]["学习"] == pytest.approx(1.0)
    assert summary["share"]["娱乐"] == pytest.approx(0.0)


def test_prescription_accepts_flat_string_from_teammate_template():
    """队友模板的 {"处方": "25 分钟，把线代…"} 也要能吃。"""
    prescription = models.normalize_prescription("25 分钟，把线代第三章第二问收个尾")
    assert prescription["duration_minutes"] == 25
    assert prescription["action"] == "把线代第三章第二问收个尾"


def test_flat_prescription_does_not_misread_numbers_mid_sentence():
    prescription = models.normalize_prescription("把第三章的 3 道题做完")
    assert prescription["duration_minutes"] is None  # 句首没有时长，就不许猜
    assert prescription["action"] == "把第三章的 3 道题做完"


def test_flat_prescription_reads_chinese_duration():
    prescription = models.normalize_prescription("二十分钟，背两组单词")
    assert prescription["duration_minutes"] == 20
    assert prescription["action"] == "背两组单词"


def test_prescription_from_dict_still_works():
    prescription = models.normalize_prescription(
        {"action": "做完前 5 题", "duration_minutes": 45, "reason": "趁热", "done": True}
    )
    assert prescription == {
        "action": "做完前 5 题",
        "duration_minutes": 45,
        "reason": "趁热",
        "tip": "",
        "done": True,
    }


def test_prescription_keeps_schedule_tip():
    prescription = models.normalize_prescription(
        {
            "action": "做完前 5 题",
            "duration_minutes": 20,
            "reason": "趁热",
            "tip": "明天午饭后先做，那会儿你最坐得住。",
        }
    )
    assert prescription["tip"].startswith("明天午饭后")


# ————————————————————— 缺口检测 —————————————————————


def test_followup_targets_ask_for_missing_details():
    """没说多久就问多久，没说几点就问几点；缺时长的排最前（饼图靠它）。"""
    segments = models.normalize_segments(
        [
            {"category": "学习", "activity": "学习", "minutes": 180},
            {"category": "娱乐", "activity": "刷手机"},
        ]
    )
    targets = reckoning.detect_followup_targets(
        segments, now=dt.datetime(2026, 12, 2, 21, 0), limit=2
    )

    assert [target["kind"] for target in targets] == ["detail", "detail"]
    assert targets[0]["activity"] == "刷手机"
    assert targets[0]["need_duration"] is True
    assert targets[0]["need_slot"] is True
    assert targets[1]["activity"] == "学习"
    assert targets[1]["need_duration"] is False
    assert targets[1]["need_slot"] is True
    assert all(target["key"].startswith("detail:") for target in targets)


def test_followup_targets_fall_back_to_empty_slots():
    segments = models.normalize_segments(
        [{"category": "学习", "activity": "上课", "minutes": 180, "slot": "上午"}]
    )
    targets = reckoning.detect_followup_targets(
        segments, now=dt.datetime(2026, 12, 2, 21, 0), limit=2
    )

    slots = [target["slot"] for target in targets]
    assert targets and all(target["kind"] == "slot" for target in targets)
    assert "上午" not in slots
    assert "深夜" not in slots  # 凌晨 0-5 点永远不当缺口
    assert "清晨" not in slots  # 5-8 点也基本在睡觉


def test_late_night_is_never_a_gap():
    segments = models.normalize_segments(
        [{"category": "学习", "activity": "上课", "minutes": 60, "slot": "上午"}]
    )
    for hour in (9, 15, 23):
        targets = reckoning.detect_followup_targets(
            segments, now=dt.datetime(2026, 12, 2, hour, 0)
        )
        assert all(target["slot"] != "深夜" for target in targets)


def test_local_questions_cover_duration_and_slot():
    targets = [
        {
            "key": "detail:a",
            "kind": "detail",
            "anchor": "刷手机",
            "activity": "刷手机",
            "minutes": None,
            "slot": None,
            "need_duration": True,
            "need_slot": True,
        },
        {
            "key": "detail:b",
            "kind": "detail",
            "anchor": "学习",
            "activity": "学习",
            "minutes": 180,
            "slot": None,
            "need_duration": False,
            "need_slot": True,
        },
    ]
    questions = reckoning.local_questions(targets)

    assert questions[0]["target_key"] == "detail:a"
    assert "多久" in questions[0]["question"]
    assert "上午" in questions[0]["question"]
    assert "多久" not in questions[1]["question"]


# ————————————————————— 存储 —————————————————————


def test_store_roundtrip(tmp_path):
    store = JsonStore(tmp_path / "data.json")
    day = models.new_day("2026-12-02", "学了 3 小时")
    day["segments"] = models.normalize_segments(
        [{"category": "学习", "activity": "学习", "minutes": 180}]
    )
    store.save_day(day)

    reloaded = JsonStore(tmp_path / "data.json")
    again = reloaded.get_day("2026-12-02")

    assert again is not None
    assert again["segments"][0]["minutes"] == 180
    assert again["raw_text"] == "学了 3 小时"


def test_store_survives_corrupt_file(tmp_path):
    path = tmp_path / "data.json"
    path.write_text("{ not json", encoding="utf-8")

    store = JsonStore(path)
    assert store.get_day("2026-12-02") is None
    assert store.last_error is not None
    assert list(tmp_path.glob("data.json.corrupt-*"))


def test_store_window_returns_none_for_missing_days(tmp_path):
    store = JsonStore(tmp_path / "data.json")
    store.save_day(models.new_day("2026-12-02", "今天"))

    window = store.window(3, today=dt.date(2026, 12, 2))
    assert len(window) == 3
    assert window[-1] is not None
    assert window[0] is None


def test_ddl_add_and_delete(tmp_path):
    store = JsonStore(tmp_path / "data.json")
    ddl = store.add_ddl("Essay", "2026-12-05T23:59", "SOCI 1001")
    assert len(store.ddls()) == 1

    store.delete_ddl(ddl["id"])
    assert store.ddls() == []


# ————————————————————— DDL —————————————————————


def test_nearest_prefers_upcoming():
    now = dt.datetime(2026, 12, 2, 12, 0)
    ddls = [
        {"id": "1", "title": "已过期", "due": "2026-12-01T23:59"},
        {"id": "2", "title": "后天", "due": "2026-12-04T09:00"},
    ]
    nearest = ddl_core.nearest(ddls, now=now)
    assert nearest is not None
    assert nearest["ddl"]["id"] == "2"
    assert nearest["status"] == "future"


def test_nearest_falls_back_to_overdue():
    now = dt.datetime(2026, 12, 2, 12, 0)
    nearest = ddl_core.nearest([{"id": "1", "title": "过期", "due": "2026-12-01T23:59"}], now=now)
    assert nearest is not None
    assert nearest["status"] == "overdue"
    assert "逾期" in nearest["text"]


def test_countdown_formatting():
    now = dt.datetime(2026, 12, 2, 12, 0)
    assert ddl_core.countdown(dt.datetime(2026, 12, 4, 16, 0), now=now)["text"] == "还有 2 天 4 小时"


# ————————————————————— 演示数据可用 —————————————————————


def test_receipt_contains_stamps_and_note():
    from core import receipt

    day = models.new_day("2026-12-02", "B站 70 分钟")
    day["segments"] = models.normalize_segments(
        [
            {"category": "学习", "activity": "B站看线代", "minutes": 50, "slot": "下午", "confirmed": True},
            {"category": "待确认", "activity": "B站（用途待确认）", "minutes": 20, "slot": "下午", "confirmed": True},
            {
                "category": "社交",
                "activity": "给学姐打电话",
                "minutes": 5,
                "weight": "heavy",
                "weight_note": "拖了一周才敢打",
            },
        ]
    )
    day["carry_note"] = "下次从图表开始"

    ticket = receipt.build_receipt(day)

    assert ticket["total_minutes"] == 75
    assert ticket["by_category"]["学习"] == 50
    assert ticket["by_category"]["待确认"] == 20
    assert ticket["stamps"][0]["activity"] == "给学姐打电话"
    assert ticket["carry_note"] == "下次从图表开始"


def test_previous_carry_note(tmp_path):
    store = JsonStore(tmp_path / "data.json")
    older = models.new_day("2026-12-01", "前天")
    older["carry_note"] = "先把图例补上"
    store.save_day(older)

    later = models.new_day("2026-12-02", "昨天")
    later["carry_note"] = "报告的图停在横轴单位"
    store.save_day(later)

    note = store.previous_carry_note("2026-12-03")
    assert note is not None
    assert note["date"] == "2026-12-02"
    assert note["note"].startswith("报告的图")

    # 当天的纸条不算"上次"
    assert store.previous_carry_note("2026-12-02")["date"] == "2026-12-01"


def test_demo_seed_is_valid(tmp_path):
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from scripts.seed_demo import build_doc

    doc = build_doc(dt.date(2026, 12, 2))
    path = tmp_path / "data.json"
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    store = JsonStore(path)
    assert len(store.all_days()) == 7
    assert len(store.ddls()) == 2
