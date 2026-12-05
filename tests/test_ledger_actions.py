"""Exercise the real ledger widgets and persist every edit to a temporary JsonStore."""

from streamlit.testing.v1 import AppTest

from core import llm, models, storage


DATE = "2026-12-04"


def _open(path):
    script = (
        'from core.storage import JsonStore\nfrom ui.ledger_actions import render\n'
        f'store = JsonStore({str(path)!r})\nrender(store, store.get_day({DATE!r}))'
    )
    at = AppTest.from_string(script, default_timeout=15).run()
    assert not at.exception
    return at


def _seed(path, segments):
    day = models.new_day(DATE, "今晚核一笔 B 站账")
    day.update(segments=segments, want_prescription=False)
    return storage.JsonStore(path).save_day(day)


def _click(at, label):
    next(b for b in at.button if b.label == label).click().run()
    assert not at.exception


def _model_stub(monkeypatch):
    calls = []

    def compose(day, feel, *, ddl_hint=None, rewrite=False, want_prescription=True):
        calls.append((rewrite, want_prescription))
        return dict(testimony="已核对", prescription={"action": ""}, tone_key="level_3",
                    tone_mode="auto", tone_reason="", level=3, used_fact_ids=[])

    monkeypatch.setattr(llm, "compose_reckoning", compose)
    return calls


def _details(at, minutes):
    next(w for w in at.text_input if w.label == "这段时间做了什么？").input("看线代课")
    next(w for w in at.selectbox if w.label == "这段的分类").select("学习")
    at.number_input[0].set_value(minutes).run()
    assert not at.exception


def test_actions_use_new_ids_move_stamp_and_reopen(tmp_path, monkeypatch):
    path = tmp_path / "ledger.json"
    calls = _model_stub(monkeypatch)
    original = _seed(path, [dict(id="keep", activity="B站看视频", minutes=70),
                            dict(id="split", activity="B站看视频", minutes=70)])
    at = _open(path)
    next(w for w in at.selectbox if w.label == "章盖在哪一笔？").select("split").run()
    next(w for w in at.text_input if w.label == "原因（选填）").input("这段挺费劲")
    _click(at, "盖上这枚章")
    next(w for w in at.selectbox if w.label == "要拆哪一笔？").select("split").run()
    _details(at, 50)
    next(w for w in at.radio if w.label == "原来的章和原因跟哪一段走？").set_value(1)
    _click(at, "确认拆账")
    day = storage.JsonStore(path).get_day(DATE)
    kept, first, second = day["segments"]
    assert kept == original["segments"][0]
    assert len({"split", first["id"], second["id"]}) == 3
    assert (first["minutes"], first["category"], first["weight"]) == (50, "学习", "")
    assert (second["minutes"], second["category"], second["weight_note"]) == (20, "待确认", "这段挺费劲")
    assert second["weight"] == "heavy"
    next(w for w in at.selectbox if w.label == "章盖在哪一笔？").select(second["id"]).run()
    _click(at, "撤下这枚章")
    assert next(w for w in at.text_input if w.label == "原因（选填）").value == ""
    at.text_area[0].input("明天先给横轴补单位")
    _click(at, "保存纸条")
    store = storage.JsonStore(path)
    day = store.get_day(DATE)
    assert day["segments"][2]["weight"] == day["segments"][2]["weight_note"] == ""
    assert _open(path).text_area[0].value == day["carry_note"] == "明天先给横轴补单位"
    assert store.previous_carry_note("2026-12-05")["note"] == day["carry_note"]
    assert calls == [(True, False)]


def test_oversplit_shows_backend_error_and_preserves_file(tmp_path, monkeypatch):
    path = tmp_path / "ledger.json"
    calls = _model_stub(monkeypatch)
    _seed(path, [dict(id="f1", activity="看视频", minutes=70)])
    saved = path.read_bytes()
    at = _open(path)
    _details(at, 80)
    _click(at, "确认拆账")
    assert "超过原时长：原账只有 70 分钟，你拆出了 80 分钟，请改小一点" in [e.value for e in at.error]
    assert path.read_bytes() == saved
    assert not calls


def test_can_leave_paper_without_facts(tmp_path):
    path = tmp_path / "ledger.json"
    _seed(path, [])
    at = _open(path)
    assert not at.selectbox
    at.text_area[0].input("下次先找老师确认")
    _click(at, "保存纸条")
    assert storage.JsonStore(path).get_day(DATE)["carry_note"] == "下次先找老师确认"
