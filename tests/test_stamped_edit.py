"""Offline acceptance for the receipt and stamped-row editor regression."""

import datetime as dt
import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from core import config, llm, models, pipeline, receipt, storage

ROOT = Path(__file__).resolve().parents[1]
OPENING = "我今晚好像全在刷 B 站"
STUDY = "看线代课"
UNKNOWN = "B 站看视频（用途待确认）"
PAPER = "报告的图画好了，停在给横轴补单位。"


def _seed(monkeypatch, tmp_path, stamp_index, stamp_note):
    compose_calls = []

    def compose(day, feel, *, ddl_hint=None, rewrite=False, want_prescription=True):
        compose_calls.append((rewrite, want_prescription))
        minutes = day['segments'][0]['minutes']
        return {
            'testimony': f'已核对第一笔 {minutes} 分钟。',
            'prescription': {'action': '', 'done': False},
            'tone_key': 'level_3',
            'tone_mode': 'auto',
            'tone_reason': '',
            'level': 3,
            'used_fact_ids': [part['id'] for part in day['segments']],
        }

    def no_http(*args, **kwargs):
        raise AssertionError('Acceptance must run without an API request')

    monkeypatch.setattr(llm, 'compose_reckoning', compose)
    monkeypatch.setattr(llm.requests.sessions.Session, 'request', no_http)
    path = tmp_path / 'acceptance-data.json'
    monkeypatch.setattr(config, 'DATA_PATH', path)
    today = dt.date.today().isoformat()
    day = models.new_day(today, OPENING)
    day.update(
        segments=[dict(id='video-70', activity='B 站看视频', category='娱乐', minutes=70, slot='晚上', source='ai_extract')],
        want_prescription=False,
        chat=[dict(role='user', text=OPENING, kind='opening'), dict(role='assistant', text='', kind='final')],
    )
    day = pipeline.split_fact(day, 'video-70', [dict(activity=STUDY, category='学习', minutes=50)])
    assert [(item['category'], item['minutes']) for item in day['segments']] == [('学习', 50), ('待确认', 20)]
    fact_id = day['segments'][stamp_index]['id']
    day = pipeline.mark_weight(day, fact_id, 'heavy', stamp_note)
    day = pipeline.save_carry_note(day, PAPER)
    day = storage.JsonStore(path).save_day(day)
    compose_calls.clear()
    return path, day, compose_calls


def _open_app():
    at = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    assert not at.exception, at.exception
    return at


def _button(at, label):
    matches = [button for button in at.button if button.label == label]
    assert len(matches) == 1, (label, [button.label for button in at.button])
    return matches[0]


def _click(at, label):
    _button(at, label).click().run()
    assert not at.exception, at.exception






def _send_table_edit_and_save(at, monkeypatch, day, table_edit):
    """模拟「在账目表里改一格 → 点保存」。

    AppTest 不暴露 st.data_editor（只有 at.dataframe），没法真的驱动表格，
    所以这里直接调用界面保存时用的同一条后端路径：
    apply_manual_edits（合并 + 记修改历史）+ save_day（落盘）。
    """
    segments = [dict(segment) for segment in day["segments"]]
    for index, fields in (table_edit.get("edited_rows") or {}).items():
        for column, value in fields.items():
            if column == "时长（分钟）":
                segments[int(index)]["minutes"] = value
            elif column == "分类":
                segments[int(index)]["category"] = value
            elif column == "活动":
                segments[int(index)]["activity"] = value
            elif column == "时段":
                segments[int(index)]["slot"] = value

    updated = pipeline.apply_manual_edits(day, segments)
    storage.JsonStore(config.DATA_PATH).save_day(updated)




def test_edit_first_row_preserves_second_stamp_on_reopen(monkeypatch, tmp_path):
    note = '记不清用途，但记得那会儿挺难熬'
    path, day, compose_calls = _seed(monkeypatch, tmp_path, 1, note)
    first_id, stamped_id = [fact['id'] for fact in day['segments']]
    at = _open_app()
    _send_table_edit_and_save(
        at, monkeypatch, day,
        dict(edited_rows={0: {'时长（分钟）': 45}}, deleted_rows=[], added_rows=[]),
    )
    assert compose_calls == [(True, False)]

    persisted = storage.JsonStore(path).get_day(day['date'])
    first, stamped = persisted['segments']
    assert (first['id'], first['minutes'], first['category']) == (first_id, 45, '学习')
    assert [(item['field'], item['from'], item['to']) for item in first['edits']] == [('minutes', 50, 45)]
    assert stamped['id'] == stamped_id
    assert stamped == day['segments'][1]
    assert stamped['weight_note'] == note
    ticket = receipt.build_receipt(persisted)
    assert ticket['total_minutes'] == 65
    assert len(ticket['stamps']) == 1
