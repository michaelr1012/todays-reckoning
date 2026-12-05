"""界面冒烟测试：用 Streamlit 官方的 AppTest，不用浏览器也不花 token。

注意：这里只做渲染与轻交互的断言，**不点会触发接口调用的按钮**
（`.env` 里可能配了真 Key，测试不能花钱）。
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from streamlit.testing.v1 import AppTest

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


def _seed_day(done: bool = False) -> dict:
    today = dt.date.today().isoformat()
    return {
        "version": 1,
        "days": {
            today: {
                "date": today,
                "raw_text": "上午上了两节课，下午在图书馆写作业，晚上刷手机",
                "day_summary": "上课、写作业、刷手机",
                "segments": [
                    {"id": "s1", "category": "学习", "activity": "上课", "minutes": 180, "slot": "上午"},
                    {"id": "s2", "category": "学习", "activity": "图书馆写作业", "minutes": 120, "slot": "下午"},
                    {"id": "s3", "category": "娱乐", "activity": "刷手机", "slot": "晚上"},
                ],
                "testimony": "你今天上了两节课，下午又在图书馆坐了两个小时。",
                "cited_facts": ["s1", "s2"],
                "prescription": {
                    "action": "打开线代作业第 3 章，做完前 5 题",
                    "duration_minutes": 45,
                    "reason": "今天作业状态不错，明天先把这一件事做完。",
                    "tip": "明天午饭后先做，那会儿你最坐得住。",
                    "done": done,
                },
                "level": 3,
                "questions": [],
                "asked_anchors": [],
            }
        },
        "ddls": [
            {
                "id": "ddl1",
                "title": "社会学导论 essay 初稿",
                "course": "SOCI 1001",
                "due": f"{dt.date.today() + dt.timedelta(days=2)}T23:59",
            }
        ],
        "settings": {},
    }


def _seed_pending_day() -> dict:
    """一条正等着用户回答追问的记录（「今天什么都没做」的样子）。"""
    today = dt.date.today().isoformat()
    return {
        "version": 1,
        "days": {
            today: {
                "date": today,
                "raw_text": "今天什么都没做",
                "day_summary": "用户说今天什么都没做",
                "segments": [],
                "testimony": "",
                "prescription": {
                    "action": "",
                    "duration_minutes": None,
                    "reason": "",
                    "tip": "",
                    "done": False,
                },
                "level": 3,
                "feel_level": None,
                "tone_key": "level_3",
                "tone_mode": "auto",
                "tone_reason": "",
                "questions": [
                    {
                        "id": "q1",
                        "question": "那今天大概都做了些什么？",
                        "anchor": "今天",
                        "answer": "",
                        "answered": False,
                        "target_key": "open:today",
                    }
                ],
                "asked_anchors": [],
                "chat": [
                    {
                        "role": "user",
                        "text": "今天什么都没做",
                        "kind": "opening",
                        "question_ids": [],
                    },
                    {
                        "role": "assistant",
                        "text": "嗯，什么都没做的一天也是过完了一天。",
                        "kind": "probe",
                        "question_ids": ["q1"],
                    },
                ],
            }
        },
        "ddls": [],
        "settings": {},
    }


def _app(monkeypatch, tmp_path, doc: dict | None = None) -> AppTest:
    import core.config as config

    data_path = tmp_path / "data.json"
    if doc is not None:
        data_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "DATA_PATH", data_path)

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


def _light_lamp(at: AppTest) -> AppTest:
    """进门先点灯：新页面默认只有这一件事可做。"""
    buttons = [button for button in at.button if button.label == "点亮台灯"]
    assert len(buttons) == 1, [button.label for button in at.button]
    buttons[0].click().run()
    return at


def test_empty_day_shows_only_the_lamp_button(monkeypatch, tmp_path):
    """开门前只有「点亮台灯」：先让人走进店里，再问今天。"""
    at = _app(monkeypatch, tmp_path)

    assert not at.exception
    assert "点亮台灯" in [button.label for button in at.button]
    # 侧边栏和 DDL 页也有控件，所以只断言"问今天"的那两样还没出现
    assert len(at.chat_input) == 0
    assert len(at.segmented_control) == 0


def test_torn_ticket_renders_both_sides(monkeypatch, tmp_path):
    """撕下小票后，正面和背面都必须能渲染（曾经把整个背面吞进别的函数里）。"""
    at = _app(monkeypatch, tmp_path, _seed_day(done=True))
    today = dt.date.today().isoformat()

    at.session_state[f"ticket_view_{today}"] = "front"
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]

    at.session_state[f"ticket_view_{today}"] = "back"
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]

    at.session_state[f"ticket_view_{today}"] = "done"
    at.run()
    assert not at.exception


def test_restart_is_available_while_probing(monkeypatch, tmp_path):
    """追问没答完时也必须能退出重来（曾经这里是死角：模型一挂就卡住）。"""
    at = _app(monkeypatch, tmp_path, _seed_pending_day())

    assert not at.exception
    assert "清空今天，重新开始" in [button.label for button in at.button]


def test_access_code_gate_blocks_until_entered(monkeypatch, tmp_path):
    """配置了 ACCESS_CODE 才拦；本地不配就完全不受影响。"""
    monkeypatch.setenv("ACCESS_CODE", "raccoon2026")
    at = _app(monkeypatch, tmp_path)

    assert not at.exception
    assert "访问码" in [widget.label for widget in at.text_input]
    assert len(at.chat_input) == 0

    wrong = next(widget for widget in at.text_input if widget.label == "访问码")
    wrong.set_value("nope")
    next(button for button in at.button if button.label == "进入").click().run()
    assert "访问码不对" in " ".join(error.value for error in at.error)

    right = next(widget for widget in at.text_input if widget.label == "访问码")
    right.set_value("raccoon2026")
    next(button for button in at.button if button.label == "进入").click().run()

    assert not at.exception
    assert "点亮台灯" in [button.label for button in at.button]
    assert "访问码" not in [widget.label for widget in at.text_input]


def test_renders_empty_state_as_chat(monkeypatch, tmp_path):
    at = _light_lamp(_app(monkeypatch, tmp_path))

    assert not at.exception
    assert len(at.chat_input) == 1
    assert at.chat_input[0].placeholder.startswith("用一句话交代今天")
    texts = " ".join(element.value for element in at.markdown)
    assert "今天过得怎么样" in texts


def test_feel_picker_shows_states_and_allows_skip(monkeypatch, tmp_path):
    """滑条显示"今天怎么样"，默认不选（说不好）。"""
    at = _light_lamp(_app(monkeypatch, tmp_path))

    control = at.segmented_control[0]
    assert control.label == "今天感觉怎么样"
    assert "说不好" in control.options
    assert "1 超能打" in control.options
    assert all("毒舌自嘲" not in option for option in control.options)
    assert control.value == 0


def test_probe_bubble_offers_answer_and_skip(monkeypatch, tmp_path):
    """追问阶段：只给问题 + 跳过，不给证词和处方。"""
    at = _app(monkeypatch, tmp_path, _seed_pending_day())

    assert not at.exception
    assert "那今天大概都做了些什么？" in [item.label for item in at.text_input]

    labels = [button.label for button in at.form_submit_button]
    assert "就这样，继续" in labels
    assert "还是跳过吧，直接看结论" in labels

    texts = " ".join(element.value for element in at.markdown)
    assert "什么都没做的一天也是过完了一天" in texts  # 不是只追问
    assert "证词" not in texts  # 结论还没出


def test_renders_existing_day(monkeypatch, tmp_path):
    at = _app(monkeypatch, tmp_path, _seed_day())

    assert not at.exception
    texts = " ".join(element.value for element in at.markdown) + " ".join(
        element.value for element in at.caption
    )
    assert "证词" in texts
    assert "你今天上了两节课" in texts
    assert "打开线代作业第 3 章" in texts
    assert "时间安排：" in texts
    assert "这段来自 2 件事" in texts  # 可追溯：证词能对回事实
    # 时长未知的条目必须显示「未知」，不能变成 0
    tables = [
        frame.value
        for frame in at.dataframe
        if "时长" in getattr(frame.value, "columns", [])
    ]
    assert tables, "没找到明细表"
    assert "未知" in set(tables[0]["时长"])


def test_toggle_prescription_done_persists(monkeypatch, tmp_path):
    at = _app(monkeypatch, tmp_path, _seed_day(done=False))
    at.toggle[0].set_value(True).run()
    assert not at.exception

    saved = json.loads((tmp_path / "data.json").read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()
    assert saved["days"][today]["prescription"]["done"] is True


def test_add_ddl_from_form(monkeypatch, tmp_path):
    at = _app(monkeypatch, tmp_path, _seed_day())

    inputs = {field.label: field for field in at.text_input}
    inputs["截止事项"].set_value("线性代数作业第 3 章")
    inputs["课程 / 标签（可选）"].set_value("MAT 1010")
    submit = [
        button for button in at.form_submit_button if getattr(button, "label", "") == "添加"
    ]
    assert submit, "没找到 DDL 表单的提交按钮"
    submit[0].click()
    at.run()

    assert not at.exception
    saved = json.loads((tmp_path / "data.json").read_text(encoding="utf-8"))
    titles = [item["title"] for item in saved["ddls"]]
    assert "线性代数作业第 3 章" in titles


def test_ledger_editor_is_available(monkeypatch, tmp_path):
    """用户可以改 AI 的账：活动 / 分类 / 时长三列都在。"""
    at = _app(monkeypatch, tmp_path, _seed_day())

    editors = [
        frame.value
        for frame in at.dataframe
        if "活动" in getattr(frame.value, "columns", [])
    ]
    assert editors, "没找到可编辑的账目表"
    assert {"活动", "分类", "时段", "时长（分钟）"} <= set(editors[0].columns)
    assert any(button.label == "保存，重新生成" for button in at.button)
    assert any(button.label == "还是太大，再小一点" for button in at.button)


def test_seven_day_trend_with_demo_data(monkeypatch, tmp_path):
    from scripts.seed_demo import build_doc

    at = _app(monkeypatch, tmp_path, build_doc(dt.date.today()))

    assert not at.exception
    metrics = " ".join(metric.label for metric in at.metric)
    assert "记录了几天" in metrics
    assert "那件事完成" in metrics
