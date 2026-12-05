"""账本上的三种手动操作。所有写入都通过 v2.6.1 流水线。"""

from __future__ import annotations

import streamlit as st

from core import llm, models, pipeline


def _save(store, operation, message):
    try:
        store.save_day(operation())
    except (ValueError, llm.LLMError) as exc:
        st.error(str(exc))
        return
    st.toast(message)
    st.rerun()


def _split(store, day, fact, key):
    total = fact.get("minutes")
    if total:
        st.caption(f"这笔共 {total} 分钟。填一段能确认的时长，剩余的自动记为「待确认」。")
    else:
        st.caption("这笔的总时长未知。只填你能确认的那段时间。")
    activity = st.text_input("这段时间做了什么？", key=f"{key}_activity", max_chars=120,
                             placeholder="例如：看线代课")
    category = st.selectbox("这段的分类", models.CATEGORIES, index=None,
                            placeholder="请选择分类", key=f"{key}_category")
    minutes = st.number_input("确认的分钟数", min_value=1, max_value=models.MAX_MINUTES,
                              value=None, step=1, key=f"{key}_minutes")
    stamp_to = None
    if total and minutes and minutes < total:
        st.caption(f"拆完后：已确认 {minutes} 分钟，另有 {total - minutes} 分钟用途待确认。")
        if fact.get("weight"):
            stamp_to = st.radio("原来的章和原因跟哪一段走？", (0, 1),
                                format_func=("已确认的部分", "用途待确认的部分").__getitem__,
                                key=f"{key}_stamp_to")
    if st.button("确认拆账", key=f"{key}_submit",
                 disabled=not (activity.strip() and category and minutes)):
        part = {"activity": activity.strip(), "category": category, "minutes": minutes}
        with st.spinner("正在根据新账目更新证词…"):
            _save(store, lambda: pipeline.split_fact(day, fact["id"], [part], stamp_to=stamp_to),
                  "新账目已保存")


def _stamp(store, day, fact, key):
    old_weight = fact.get("weight")
    options = ("heavy", "light")
    weight = st.radio("这件事对你来说", options, format_func=models.WEIGHT_LABELS.get,
                      index=options.index(old_weight) if old_weight in options else 0,
                      horizontal=True, key=f"{key}_weight")
    note = st.text_input("原因（选填）", value=fact.get("weight_note") or "", max_chars=120,
                         key=f"{key}_reason", placeholder="例如：这通电话拖了一周，今天终于打了")
    changed = (weight != old_weight) or ((note or "").strip() != (fact.get("weight_note") or "").strip())

    if old_weight and not changed:
        # 已经盖过了：把按钮换成"已盖上"的状态，避免重复点击
        label = models.WEIGHT_LABELS.get(old_weight, old_weight)
        suffix = f" · {fact['weight_note']}" if fact.get("weight_note") else ""
        st.success(f"已盖上「{label}」{suffix}。想改就换个选项或改原因。")
    elif st.button("更新这枚章" if old_weight else "盖上这枚章", key=f"{key}_mark"):
        _save(store, lambda: pipeline.mark_weight(day, fact["id"], weight, note), "印章已保存")

    if old_weight and st.button("撤下这枚章", key=f"{key}_clear"):
        _save(store, lambda: pipeline.clear_stamp(day, fact["id"]), "印章已撤下")


def render(store, day):
    """Render once per completed day, outside any enclosing form or expander."""
    key = f"ledger_actions_{day['date']}"
    facts = {fact['id']: fact for fact in day.get('segments') or [] if fact.get('id')}
    if facts:
        labels = {}
        for index, (fact_id, fact) in enumerate(facts.items(), start=1):
            minutes = fact.get('minutes')
            duration = f"{minutes} 分钟" if minutes else "时长未知"
            labels[fact_id] = f"第 {index} 笔 · {fact['activity']} · {duration}"
        with st.expander("拆一笔账"):
            selected = st.selectbox("要拆哪一笔？", list(facts), format_func=labels.get,
                                    key=f"{key}_split_id")
            _split(store, day, facts[selected], f"{key}_split_{selected}")
        with st.expander("给一笔账盖章"):
            selected = st.selectbox("章盖在哪一笔？", list(facts), format_func=labels.get,
                                    key=f"{key}_stamp_id")
            # A changed or cleared saved stamp starts a fresh edit, including its note.
            stamp_key = f"{key}_stamp_{selected}_{facts[selected].get('weight') or 'blank'}"
            _stamp(store, day, facts[selected], stamp_key)
    with st.expander("留一张抽屉纸条"):
        st.caption("留好后，明天进门时台面上会看到；今晚的小票背面也会印上。")
        text = st.text_area("下次想从哪里接着做？", value=day.get("carry_note") or "",
                            max_chars=300, key=f"{key}_paper",
                            placeholder="例如：图画好了，明天先给横轴补上单位。")
        if st.button("保存纸条", key=f"{key}_save_paper"):
            _save(store, lambda: pipeline.save_carry_note(day, text),
                  "纸条已放进抽屉" if text.strip() else "纸条已清空")
        if day.get("carry_note"):
            st.caption(f"抽屉里现在是：{day['carry_note']}")
