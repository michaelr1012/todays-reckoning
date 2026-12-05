"""语气判断测试：事实为主、自评作对照、证据不够就绝不硬夸。"""

from __future__ import annotations

from core import models, state, tones


def _day(segments: list[dict], *, done: bool = False, raw_text: str = "") -> dict:
    day = models.new_day("2026-12-02", raw_text or "今天")
    day["segments"] = models.normalize_segments(segments)
    day["prescription"]["done"] = done
    return day


# ————————————————————— 事实评估 —————————————————————


def test_evidence_strong_when_two_hours_forward():
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}])
    assert state.assess(day)["evidence"] == "strong"
    assert state.assess(day)["actual"] == 2


def test_evidence_strong_when_two_separate_things():
    day = _day(
        [
            {"category": "学习", "activity": "上课", "minutes": 60},
            {"category": "运动", "activity": "跑步", "minutes": None},
        ]
    )
    assert state.assess(day)["evidence"] == "strong"


def test_chores_are_not_productive():
    """吃饭、通勤这类杂事不算正向投入。"""
    day = _day(
        [
            {"category": "杂事", "activity": "吃饭", "minutes": 60},
            {"category": "杂事", "activity": "通勤", "minutes": 90},
        ]
    )
    assert state.assess(day)["evidence"] == "none"


def test_exercise_counts_as_productive():
    """运动单开一类，并且算正向投入。"""
    day = _day([{"category": "运动", "activity": "打球", "minutes": 90}])
    assert state.assess(day)["productive_minutes"] == 90
    assert state.assess(day)["evidence"] == "some"


def test_evidence_some_when_only_a_little():
    day = _day([{"category": "学习", "activity": "背单词", "minutes": 30}])
    assert state.assess(day)["evidence"] == "some"


def test_evidence_none_when_only_entertainment():
    day = _day(
        [
            {"category": "娱乐", "activity": "刷手机", "minutes": 300},
            {"category": "睡眠", "activity": "午睡", "minutes": 120},
        ]
    )
    assert state.assess(day)["evidence"] == "none"
    assert state.assess(day)["productive_minutes"] == 0


def test_prescription_done_counts_as_evidence():
    day = _day([{"category": "娱乐", "activity": "刷手机", "minutes": 60}], done=True)
    assert state.assess(day)["evidence"] == "some"


# ————————————————————— 语气决策 —————————————————————


def test_auto_mode_when_user_does_not_rate():
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}])
    decision = state.choose_tone(day, None)

    assert decision["mode"] == "auto"
    assert decision["level"] == 2  # 按事实给了「温柔肯定」
    assert decision["profile"]["name"] == "温柔肯定"


def test_underrated_when_self_rating_is_far_below_facts():
    """「效率高而不自知」：自评彻底摆烂，但记录里学了两小时。"""
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}])
    decision = state.choose_tone(day, 5)

    assert decision["mode"] == "underrated"
    assert decision["level"] == 2
    assert "2 小时" in decision["reason"]
    assert decision["profile"]["name"] == "温柔肯定"


def test_no_evidence_blocks_empty_praise():
    """自评超能打，但记录里什么都没推进 -> 不硬夸。"""
    day = _day([{"category": "娱乐", "activity": "刷手机", "minutes": 300}])
    decision = state.choose_tone(day, 1)

    assert decision["mode"] == "no_evidence"
    assert decision["level"] == 3


def test_small_gap_keeps_self_rating():
    day = _day([{"category": "学习", "activity": "背单词", "minutes": 30}])
    decision = state.choose_tone(day, 4)

    assert decision["mode"] == "match"
    assert decision["level"] == 4
    assert decision["profile"]["name"] == "轻度调侃"


def test_safety_valve_beats_everything():
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}], raw_text="今天崩溃了")
    decision = state.choose_tone(day, 1)

    assert decision["mode"] == "safety"
    assert decision["profile"]["name"] == "温柔安抚"
    assert decision["profile"]["max_minutes"] == 10


def test_choice_returns_a_copy():
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}])
    state.choose_tone(day, None)["profile"]["name"] = "被改了"
    assert tones.tone(2)["name"] == "温柔肯定"


# ————————————————————— prompt 说明 —————————————————————


def test_underrated_block_tells_model_to_show_the_gap():
    day = _day([{"category": "学习", "activity": "写作业", "minutes": 150}])
    decision = state.choose_tone(day, 5)
    block = state.feeling_block(day, decision)

    assert "明显低于记录" in block
    assert "其实你做了这些" in block
    assert "不要用「你想错了」" in block


def test_auto_block_forbids_inventing_highlights():
    day = _day([{"category": "娱乐", "activity": "刷手机", "minutes": 300}])
    block = state.feeling_block(day, state.choose_tone(day, None))

    assert "不用硬找亮点" in block


def test_no_evidence_block_forbids_forced_praise():
    day = _day([{"category": "娱乐", "activity": "刷手机", "minutes": 300}])
    block = state.feeling_block(day, state.choose_tone(day, 1))

    assert "不要硬夸" in block
