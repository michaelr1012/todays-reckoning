"""离线跑通聊天式对账流程：mock 掉 HTTP，不花 token。

重点是三条产品不变量：
1. 追问阶段不给证词/处方（先问清楚，再下判断）；
2. AI 不能只追问，要有一句回应；
3. 「今天什么都没做」也是合法输入，不能报错。
"""

from __future__ import annotations

import json

import pytest

from core import config, llm, models, pipeline

ACK = "嗯，先记着，我们把它理清楚。"

COMPOSE = {
    "testimony": "你今天上了两节课，晚上还花了一些时间在刷手机上。",
    "prescription": {
        "action": "打开线代作业第 3 章，做完前 5 题",
        "duration_minutes": 45,
        "reason": "今天作业状态不错。",
        "tip": "明天午饭后先做，那会儿你最坐得住。",
    },
}


class _FakeResponse:
    def __init__(self, payload: dict):
        self.status_code = 200
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict:
        return self._payload


def _wrap(content: dict) -> dict:
    return {"choices": [{"message": {"content": json.dumps(content, ensure_ascii=False)}}]}


def _install_fake_api(
    monkeypatch, *, extract: dict, compose: dict, questions: dict, shrink: dict | None = None
) -> list[dict]:
    calls: list[dict] = []

    def fake_post(url, headers=None, json=None, timeout=None, **_kwargs):
        calls.append(json)
        system = json["messages"][0]["content"]
        if "记录员" in system:
            return _FakeResponse(_wrap(extract))
        if "处方编辑" in system:
            return _FakeResponse(
                _wrap(
                    shrink
                    or {
                        "action": "把作业翻到第一题，只圈出一个看不懂的地方",
                        "duration_minutes": 10,
                        "reason": "先把门槛降到最低。",
                        "tip": "明天起床后顺手做。",
                    }
                )
            )
        if "本次语气" in system:  # 证词/处方：由 tones 拼出来的人设段
            return _FakeResponse(_wrap(compose))
        return _FakeResponse(_wrap(questions))

    monkeypatch.setattr(config, "api_key", lambda: "test-key")
    monkeypatch.setattr(llm.requests, "post", fake_post)
    return calls


def _two_segment_extract() -> dict:
    return {
        "segments": [
            {"category": "学习", "activity": "上课", "minutes": 180, "slot": "上午"},
            {"category": "娱乐", "activity": "刷手机", "minutes": None, "slot": "晚上"},
        ],
        "day_summary": "上课和刷手机",
    }


# ————————————————————— 先追问，后结论 —————————————————————


def test_start_day_asks_before_judging(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机", feel_level=4)

    assert day["testimony"] == ""  # 追问阶段不给结论
    assert day["prescription"]["action"] == ""
    assert day["questions"], "应该先追问"
    assert day["chat"][-1]["kind"] == "probe"
    assert day["chat"][-1]["text"] == ACK, "不能只追问，要有一句回应"


def test_empty_day_is_comforted_and_questioned(monkeypatch):
    """「今天什么都没做」是目标用户最常说的一句话，必须接得住。"""
    _install_fake_api(
        monkeypatch,
        extract={"segments": [], "day_summary": "用户说今天什么都没做"},
        compose=COMPOSE,
        questions={
            "ack": "嗯，什么都没做的一天也是过完了一天。",
            "questions": [{"question": "那今天大概都做了什么？", "anchor": "今天"}],
        },
    )

    day = pipeline.start_day("2026-12-02", "今天什么都没做")

    assert day["segments"] == []
    assert day["testimony"] == ""
    assert day["questions"][0]["target_key"] == "open:today"
    assert "一天也是过完了一天" in day["chat"][-1]["text"]


def test_answer_round_fills_duration_without_judging(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机", feel_level=3)
    question = day["questions"][0]

    updated = pipeline.answer_round(day, {question["id"]: "两小时"})

    segment = next(item for item in updated["segments"] if item["activity"] == "刷手机")
    assert segment["minutes"] == 120
    assert updated["chat"][-1]["role"] in ("assistant", "user")


def test_skip_round_gives_the_verdict(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")
    updated = pipeline.skip_round(day)

    assert updated["testimony"]
    assert updated["prescription"]["tip"]  # 处方带上了时间安排建议
    assert updated["chat"][-1]["kind"] == "final"
    assert updated["questions"][0]["answered"] is True


def test_api_failure_in_probe_falls_back_to_local_questions(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": []},
    )
    monkeypatch.setattr(
        llm, "ask_followups", lambda *args, **kwargs: (_ for _ in ()).throw(llm.LLMError("boom"))
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")

    assert day["questions"], "接口挂了也要问得出问题"
    assert day["chat"][-1]["text"] == ""  # 没有 ack 就不显示气泡文字


# ————————————————————— prompt 内容 —————————————————————


def test_prompt_payload_contains_no_fabrication_rule(monkeypatch):
    calls = _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")

    extract_prompt = calls[0]["messages"][0]["content"]
    assert "绝对不要估算" in extract_prompt
    assert "什么都没做" in extract_prompt  # 空条目也是合法输入


def test_compose_prompt_carries_persona_examples_and_ddl(monkeypatch):
    calls = _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day(
        "2026-12-02",
        "上午上课，晚上刷手机",
        feel_level=2,
        ddl_hint="「社会学导论 essay 初稿」截止 2026-12-05 23:59，还有 3 天。",
    )
    pipeline.skip_round(day, ddl_hint="「社会学导论 essay 初稿」截止 2026-12-05 23:59，还有 3 天。")

    system = calls[-1]["messages"][0]["content"]
    user = calls[-1]["messages"][1]["content"]

    assert "温柔肯定" in system
    assert "点头式的温和" in system
    assert "25–40 字" in system
    assert "处方时长上限：15 分钟" in system
    assert "你今天把那件事推着往前走了嘛" in system  # 例句当 few-shot
    assert "社会学导论 essay 初稿" in user


def test_safety_valve_overrides_level_and_caps_prescription(monkeypatch):
    calls = _install_fake_api(
        monkeypatch,
        extract={"segments": [], "day_summary": "崩溃"},
        compose={
            "testimony": "嗯，今天哪怕只把这一笔记下来，也说明你还在认真过日子。",
            "prescription": {"action": "喝杯水，洗把脸，然后去睡", "duration_minutes": 45, "reason": "先照顾好自己。"},
        },
        questions={"ack": "嗯，先别急着评价今天。", "questions": [{"question": "今天大概怎么了？", "anchor": "今天"}]},
    )

    day = pipeline.start_day("2026-12-02", "今天特别崩溃，什么都没做成", feel_level=5)
    updated = pipeline.skip_round(day)

    assert updated["tone_key"] == "safety"
    assert updated["prescription"]["duration_minutes"] == 10  # 安全阀上限

    system = calls[-1]["messages"][0]["content"]
    assert "像深夜安慰朋友" in system
    assert "毒舌、调侃、任何批评和加码一律禁用" in system


def test_flat_chinese_json_output_is_accepted(monkeypatch):
    """模型直接按队友模板吐 {"证词", "处方"}（没有嵌套对象）也不能崩。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"category": "学习", "activity": "上课", "minutes": 60, "slot": "上午"},
                {"category": "杂事", "activity": "吃饭", "minutes": 40, "slot": "中午"},
                {"category": "娱乐", "activity": "看剧", "minutes": 60, "slot": "下午"},
                {"category": "娱乐", "activity": "刷手机", "minutes": 30, "slot": "傍晚"},
                {"category": "娱乐", "activity": "打游戏", "minutes": 30, "slot": "晚上"},
            ],
            "day_summary": "一整天",
        },
        compose={"证词": "今天你去自习了，这一小时是真的。", "处方": "20 分钟，把线代第三章的例题过一遍"},
        questions={"ack": ACK, "questions": []},
    )

    day = pipeline.start_day("2026-12-02", "一整天都在忙")

    assert day["testimony"] == "今天你去自习了，这一小时是真的。"
    assert day["prescription"]["duration_minutes"] == 20
    assert day["prescription"]["action"] == "把线代第三章的例题过一遍"


def test_no_ddl_hint_tells_model_not_to_invent_one(monkeypatch):
    calls = _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")
    pipeline.skip_round(day)

    assert "用户还没有录入 DDL" in calls[-1]["messages"][1]["content"]


def test_extract_failure_still_starts_a_chat(monkeypatch):
    """短句/纯情绪输入拆不出东西时，不能让用户看到「对账失败」。"""
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": "嗯，先记着。", "questions": [{"question": "今天大概做了什么？", "anchor": "今天"}]},
    )
    monkeypatch.setattr(
        llm, "extract_day", lambda *args, **kwargs: (_ for _ in ()).throw(llm.LLMError("没有返回 JSON"))
    )

    day = pipeline.start_day("2026-12-02", "好无聊")

    assert day["segments"] == []
    assert day["chat"][-1]["kind"] == "probe"
    assert day["questions"]


def test_question_carries_quick_options(monkeypatch):
    """缺时长的问题要带上可以直接点的选项。"""
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")

    assert day["questions"][0]["options"] == ["约 30 分钟", "约 1 小时", "约 2 小时", "更久"]


def test_shrink_makes_the_prescription_smaller(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "上午上课，晚上刷手机"))
    before = day["prescription"]["duration_minutes"]

    updated = pipeline.shrink_prescription(day)

    assert updated["prescription"]["duration_minutes"] < before
    assert "圈出" in updated["prescription"]["action"]


def test_manual_edits_recompose_the_day(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "看线代课程视频", "minutes": 50, "slot": "上午"},
                {"id": "f2", "category": "娱乐", "activity": "刷手机", "minutes": 20, "slot": "晚上"},
            ],
            "day_summary": "看视频和刷手机",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "看了线代视频，刷手机"))

    # AI 归成娱乐，用户改成学习
    segments = [dict(segment) for segment in day["segments"]]
    segments[0]["category"] = "学习"

    updated = pipeline.apply_manual_edits(day, segments)

    assert updated["segments"][0]["category"] == "学习"
    assert updated["segments"][0]["source"] == "user_edit"      # 标出「你改过」
    assert updated["segments"][0]["confirmed"] is True
    assert updated["segments"][0]["edits"][0]["field"] == "category"
    assert updated["testimony"] == COMPOSE["testimony"]         # 证词跟着重算了


def test_manual_edit_keeps_user_category(monkeypatch):
    """队友的那个 bug：「B站看线代」改成学习，保存后不能又变回娱乐。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站看线代课程", "minutes": 50, "slot": "下午"}
            ],
            "day_summary": "看视频",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站看线代课程"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "下午在B站看线代课程"))

    segments = [dict(segment) for segment in day["segments"]]
    segments[0]["category"] = "学习"
    segments[0]["minutes"] = 45
    segments[0]["slot"] = "下午"

    updated = pipeline.apply_manual_edits(day, segments)

    assert updated["segments"][0]["category"] == "学习"   # 用户的选择赢了关键词
    assert updated["segments"][0]["minutes"] == 45
    assert updated["segments"][0]["confirmed"] is True


def test_manual_edit_forces_testimony_rewrite(monkeypatch):
    """改账后证词必须重写：上一版证词不能出现在 prompt 里让模型照抄。"""
    calls = _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "刷手机", "minutes": 60, "slot": "晚上"}
            ],
            "day_summary": "刷手机",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "晚上刷手机"))

    segments = [dict(segment) for segment in day["segments"]]
    segments[0]["category"] = "学习"
    pipeline.apply_manual_edits(day, segments)

    compose_user = calls[-1]["messages"][1]["content"]
    assert COMPOSE["testimony"] not in compose_user  # 旧证词没有被塞回去给模型抄
    assert "已作废" in compose_user


def test_split_fact_keeps_total_minutes(monkeypatch):
    """B 站 70 分钟 → 学习 50 + 待确认 20，总数仍是 70。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))

    updated = pipeline.split_fact(
        day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 50}]
    )

    minutes = sorted(segment["minutes"] for segment in updated["segments"])
    assert minutes == [20, 50]
    assert sum(minutes) == 70, "拆账不能改变总时长"
    assert {segment["category"] for segment in updated["segments"]} == {"学习", "待确认"}
    assert all(segment["confirmed"] for segment in updated["segments"])


def test_split_over_original_is_rejected(monkeypatch):
    """原账只有 70 分钟，拆出 80 分钟必须被拦下，且原账不动。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))

    with pytest.raises(ValueError, match="超过原时长"):
        pipeline.split_fact(
            day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 80}]
        )

    assert day["segments"][0]["minutes"] == 70  # 原账没有被改


def test_manual_edit_keeps_prescription(monkeypatch):
    """改账只重算证词，不动明天那件事。"""
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "上午上课，晚上刷手机"))
    day["prescription"]["action"] = "原来的处方"

    segments = [dict(segment) for segment in day["segments"]]
    segments[0]["category"] = "学习"
    kept = pipeline.apply_manual_edits(day, segments)

    assert kept["prescription"]["action"] == "原来的处方"
    assert kept["testimony"] == COMPOSE["testimony"]

    regenerated = pipeline.apply_manual_edits(day, segments, keep_prescription=False)
    assert regenerated["prescription"]["action"] == COMPOSE["prescription"]["action"]


def test_split_keeps_prescription_too(monkeypatch):
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))
    day["prescription"]["action"] = "原来的处方"

    updated = pipeline.split_fact(
        day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 50}]
    )

    assert updated["prescription"]["action"] == "原来的处方"
    assert sum(segment["minutes"] or 0 for segment in updated["segments"]) == 70


def test_manual_edit_only_marks_the_changed_segment(monkeypatch):
    """只改第一笔，第二笔不能跟着变成「用户已确认」。"""
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "上午上课，晚上刷手机"))
    assert all(segment["confirmed"] is False for segment in day["segments"])

    segments = [dict(segment) for segment in day["segments"]]
    segments[0]["minutes"] = 90
    updated = pipeline.apply_manual_edits(day, segments)

    assert updated["segments"][0]["confirmed"] is True
    assert updated["segments"][0]["source"] == "user_edit"
    assert updated["segments"][1]["confirmed"] is False  # 没动的那条还是 AI 识别
    assert updated["segments"][1]["source"] == "ai_extract"


def test_split_keeps_want_prescription_false(monkeypatch):
    """选了「帮我理一理」，拆完账也不该冒出明日处方。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(
        pipeline.start_day("2026-12-02", "B站 70 分钟", want_prescription=False)
    )
    assert day["prescription"]["action"] == ""

    updated = pipeline.split_fact(
        day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 50}]
    )

    assert updated["testimony"]
    assert updated["prescription"]["action"] == ""  # 还是空的


def test_split_carries_the_stamp(monkeypatch):
    """先盖章再拆账，章和当初写的原因要跟着走，不能丢。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))
    day = pipeline.mark_weight(day, "f1", "heavy", "拖了一周才敢打开")

    # 默认跟第一段（学习 50）
    first = pipeline.split_fact(
        day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 50}]
    )
    stamped = [segment for segment in first["segments"] if segment["weight"] == "heavy"]
    assert len(stamped) == 1
    assert stamped[0]["minutes"] == 50
    assert stamped[0]["weight_note"] == "拖了一周才敢打开"

    # 也可以指定跟第二段（待确认 20）
    second = pipeline.split_fact(
        day,
        "f1",
        [{"activity": "B站看线代", "category": "学习", "minutes": 50}],
        stamp_to=1,
    )
    moved = [segment for segment in second["segments"] if segment["weight"] == "heavy"]
    assert len(moved) == 1
    assert moved[0]["minutes"] == 20


def test_restart_keeps_confirmed_facts_and_stamps(monkeypatch):
    """再交代一句不会丢账：确认过的条目、章、原因、纸条都留着。"""
    previous = models.new_day("2026-12-02", "B站 70 分钟")
    previous["segments"] = models.normalize_segments(
        [
            {
                "id": "f1a",
                "activity": "B站看线代",
                "category": "学习",
                "minutes": 50,
                "slot": "下午",
                "source": "user_edit",
                "confirmed": True,
                "weight": "heavy",
                "weight_note": "拖了一周才敢打开",
            }
        ]
    )
    previous["carry_note"] = "下次从图表开始"
    previous["feel_level"] = 4

    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f9", "category": "运动", "activity": "晚上跑步", "minutes": 30, "slot": "晚上"}
            ],
            "day_summary": "跑步",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": []},
    )

    day = pipeline.start_day("2026-12-02", "补充：晚上还跑了步", previous_day=previous)

    activities = [segment["activity"] for segment in day["segments"]]
    assert "B站看线代" in activities
    assert "晚上跑步" in activities

    kept = next(segment for segment in day["segments"] if segment["activity"] == "B站看线代")
    assert kept["minutes"] == 50
    assert kept["weight"] == "heavy"
    assert kept["weight_note"] == "拖了一周才敢打开"

    assert day["carry_note"] == "下次从图表开始"
    assert day["feel_level"] == 4
    assert "B站 70 分钟" in day["raw_text"]  # 原话没丢
    assert "补充" in day["raw_text"]


def test_restart_inherits_want_prescription(monkeypatch):
    """只理账的那天，再补一句，仍然不给明日处方。"""
    previous = models.new_day("2026-12-02", "B站 70 分钟")
    previous["want_prescription"] = False
    previous["segments"] = models.normalize_segments(
        [
            {
                "id": "f1a",
                "activity": "B站看线代",
                "category": "学习",
                "minutes": 50,
                "slot": "下午",
                "confirmed": True,
            }
        ]
    )

    _install_fake_api(
        monkeypatch,
        extract={"segments": [], "day_summary": ""},
        compose=COMPOSE,
        questions={"ack": ACK, "questions": []},
    )

    day = pipeline.start_day("2026-12-02", "补充：晚上还跑了步", previous_day=previous)

    assert day["want_prescription"] is False
    assert day["prescription"]["action"] == ""


def test_restart_without_previous_still_rebuilds(monkeypatch):
    """不传 previous_day = 旧行为：从零重建（清空今天走 delete_day）。"""
    _install_fake_api(
        monkeypatch,
        extract=_two_segment_extract(),
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.start_day("2026-12-02", "上午上课，晚上刷手机")

    assert len(day["segments"]) == 2
    assert all(segment["confirmed"] is False for segment in day["segments"])


def test_editing_one_row_keeps_the_other_rows_stamp(monkeypatch, tmp_path):
    """F2：给第二笔盖章，再改第一笔，存盘重读后章还在、原因原话还在。"""
    from core.storage import JsonStore

    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))
    day = pipeline.split_fact(
        day, "f1", [{"activity": "B站看线代", "category": "学习", "minutes": 50}]
    )

    pending = next(segment for segment in day["segments"] if segment["category"] == "待确认")
    day = pipeline.mark_weight(day, pending["id"], "heavy", "这 20 分钟最难熬")

    # 只改学习那一笔（编辑器只会提交表格里的四个字段，不带 weight）
    segments = [dict(segment) for segment in day["segments"]]
    study_index = next(
        i for i, segment in enumerate(segments) if segment["category"] == "学习"
    )
    segments[study_index]["minutes"] = 45

    updated = pipeline.apply_manual_edits(day, segments)

    store = JsonStore(tmp_path / "data.json")
    store.save_day(updated)
    reloaded = store.get_day("2026-12-02")

    stamped = [segment for segment in reloaded["segments"] if segment["weight"] == "heavy"]
    assert len(stamped) == 1
    assert stamped[0]["category"] == "待确认"
    assert stamped[0]["weight_note"] == "这 20 分钟最难熬"
    assert stamped[0]["minutes"] == 20
    assert sum(segment["minutes"] or 0 for segment in reloaded["segments"]) == 65


def test_clear_stamp_removes_it(monkeypatch):
    """盖错了可以取消，不用改账。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "社交", "activity": "给学姐打电话", "minutes": 5, "slot": "下午"}
            ],
            "day_summary": "打电话",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "打了多久？", "anchor": "给学姐打电话"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "给学姐打电话"))
    day = pipeline.mark_weight(day, "f1", "heavy", "拖了一周才敢打")

    cleared = pipeline.clear_stamp(day, "f1")

    assert cleared["segments"][0]["weight"] == ""
    assert cleared["segments"][0]["weight_note"] == ""
    assert cleared["segments"][0]["minutes"] == 5  # 账没动


def test_split_rejects_out_of_range_stamp_to(monkeypatch):
    """stamp_to 传越界是前端算错了，直接报错，别静默挪到第一段。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "娱乐", "activity": "B站", "minutes": 70, "slot": "下午"}
            ],
            "day_summary": "B站",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "看了多久？", "anchor": "B站"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "B站 70 分钟"))
    day = pipeline.mark_weight(day, "f1", "heavy", "拖了一周")

    with pytest.raises(ValueError, match="stamp_to"):
        pipeline.split_fact(
            day,
            "f1",
            [{"activity": "B站看线代", "category": "学习", "minutes": 50}],
            stamp_to=5,
        )


def test_auth_error_surfaces_instead_of_empty_day(monkeypatch):
    """Key 无效时不能伪装成"今天没说话"——用户会以为 AI 没读他的输入。"""

    def boom(*args, **kwargs):
        raise llm.AuthError("API Key 无效或已过期（401）")

    monkeypatch.setattr(llm, "extract_day", boom)

    with pytest.raises(llm.AuthError, match="401"):
        pipeline.start_day("2026-12-02", "上午上课，下午写作业")


def test_mark_weight_keeps_minutes(monkeypatch):
    """盖章只记分量，账里的分钟数照旧。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "社交", "activity": "给学姐打电话", "minutes": 5, "slot": "下午"}
            ],
            "day_summary": "打电话",
        },
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "打了多久？", "anchor": "给学姐打电话"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "给学姐打电话"))

    updated = pipeline.mark_weight(day, "f1", "heavy", "拖了一周才敢打")

    assert updated["segments"][0]["weight"] == "heavy"
    assert updated["segments"][0]["weight_note"] == "拖了一周才敢打"
    assert updated["segments"][0]["minutes"] == 5


def test_want_prescription_false_gives_only_testimony(monkeypatch):
    """营业牌选「帮我理一理」：只给证词，不给明天建议。"""
    calls = _install_fake_api(
        monkeypatch,
        extract={"segments": [], "day_summary": "什么都没做"},
        compose=COMPOSE,
        questions={"ack": ACK, "questions": [{"question": "今天做了什么？", "anchor": "今天"}]},
    )
    day = pipeline.skip_round(
        pipeline.start_day("2026-12-02", "今天什么都没做", want_prescription=False)
    )

    assert day["testimony"]
    assert day["prescription"]["action"] == ""
    assert "不要给明天建议" in calls[-1]["messages"][0]["content"]


def test_carry_note_roundtrip():
    day = models.new_day("2026-12-02", "今天")
    updated = pipeline.save_carry_note(day, "报告的图画好了，停在给横轴补单位")
    assert updated["carry_note"].startswith("报告的图")

    again = models.normalize_day(updated, "2026-12-02")
    assert again["carry_note"].startswith("报告的图")


def test_compose_cites_only_real_facts(monkeypatch):
    """证词引用的 id 必须真的存在，模型编的 id 要丢掉。"""
    _install_fake_api(
        monkeypatch,
        extract={
            "segments": [
                {"id": "f1", "category": "学习", "activity": "上课", "minutes": 180, "slot": "上午"},
                {"id": "f2", "category": "娱乐", "activity": "刷手机", "minutes": None, "slot": "晚上"},
            ],
            "day_summary": "上课和刷手机",
        },
        compose={**COMPOSE, "used_facts": ["f1", "f9"]},
        questions={"ack": ACK, "questions": [{"question": "刷了多久？", "anchor": "刷手机"}]},
    )

    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "上午上课，晚上刷手机"))

    assert day["cited_facts"] == ["f1"]


def test_empty_day_gets_a_gentle_nudge(monkeypatch):
    """故意不说还跳过追问：给个台阶，不训人。"""
    _install_fake_api(
        monkeypatch,
        extract={"segments": [], "day_summary": "什么都没做"},
        compose=COMPOSE,
        questions={"ack": "嗯，先记着。", "questions": [{"question": "今天大概做了什么？", "anchor": "今天"}]},
    )
    day = pipeline.skip_round(pipeline.start_day("2026-12-02", "今天什么都没做"))

    assert "一个词" in day["chat"][-1]["text"]


def test_questions_are_capped_per_day(monkeypatch):
    day = models.new_day("2026-12-02", "今天自习了")
    day["questions"] = [
        {"id": f"q{i}", "question": "?", "anchor": "上午", "answered": True}
        for i in range(pipeline.MAX_QUESTIONS_PER_DAY)
    ]
    targets = [
        {
            "key": "slot:下午",
            "kind": "slot",
            "anchor": "下午（14:00–18:00）",
            "slot": "下午",
            "activity": None,
            "minutes": None,
            "weight": 240,
        }
    ]

    assert pipeline.MAX_QUESTIONS_PER_DAY == 6
    assert pipeline._probe(day, targets) is False
