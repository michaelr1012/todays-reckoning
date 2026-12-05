"""今日对账页：聊天式交互、账目编辑与当日小票。"""

from __future__ import annotations

import datetime as dt
import hashlib

import pandas as pd
import streamlit as st

from core import config, ddl as ddl_core, llm, models, pipeline, receipt, reckoning, tones
from ui import components, ledger_actions, raccoon_style, scene

PROBE_FALLBACK = "还有几个细节想跟你确认一下。"
SAMPLES = [
    "上午上课，下午写作业，晚上刷手机",
    "今天什么都没干",
    "和室友打了一下午游戏",
    "今天好无聊，什么都没做",
]


def render(store, today: dt.date) -> None:
    date_str = today.isoformat()
    day = store.get_day(date_str)
    raccoon_style.theme()

    if not config.llm_configured():
        components.api_hint()

    stage = _stage(day)
    _stepper(stage)

    if day is None:
        _opening(store, date_str)
        return

    pending = [question for question in day.get("questions") or [] if not question.get("answered")]
    side = st.session_state.get(f"ticket_view_{date_str}", "closed")
    if side == "done":
        scene.draw_scene(lit=False, show_sign=True, raccoon_image="shy")  # 收工：关灯
    else:
        scene.draw_scene(
            lit=True,
            show_sign=True,
            raccoon_image="confused" if pending else "shy",
        )

    if day.get("carry_note"):
        st.caption("抽屉里的纸条 · 一直放在台面上")
        st.info(day["carry_note"], icon=":material/sticky_note_2:")

    _transcript(store, day, pending)

    if not pending:
        _after_final(store, day)

    # 随时可退：追问没答完、模型挂了、或者就是记错了，都要能从这里重来
    _restart_block(store, day)


def _stage(day: dict | None) -> int:
    """1 说一句 / 2 核对 / 3 撕小票 / 4 收工。"""
    if day is None:
        return 1
    side = st.session_state.get(f"ticket_view_{day.get('date')}", "closed")
    if side == "done":
        return 4
    if side in ("front", "back"):
        return 3
    return 2


def _stepper(stage: int) -> None:
    steps = (("①", "说一句"), ("②", "核对"), ("③", "撕小票"))
    cells = []
    for index, (mark, label) in enumerate(steps, start=1):
        css = "step active" if index == stage else ("step done" if index < stage else "step")
        cells.append(f'<div class="{css}">{mark} {label}</div>')
    st.html(f'<div class="stepper">{"".join(cells)}</div>')


def _greeting() -> str:
    hour = dt.datetime.now().hour
    if hour < 5:
        return "这么晚还没睡。今天过得怎么样？用一句话交代一下，不用讲全。"
    if hour < 11:
        return "早上好。今天过得怎么样？用一句话交代一下就行，不用讲全，我帮你理。"
    if hour < 18:
        return "下午好。今天过得怎么样？用一句话交代一下就行，不用讲全，我帮你理。"
    return "晚上好。今天过得怎么样？用一句话交代一下就行，不用讲全，我帮你理。"


def _opening(store, date_str: str) -> None:
    lamp = f"lamp_{date_str}"
    lit = st.session_state.get(lamp, False)
    scene.draw_scene(lit=lit, show_sign=lit, raccoon_image="happy" if lit else "wave")

    if not lit:
        # 开门前只有一件事可做：点灯。这一步是"走进店里"的仪式感。
        st.caption("夜里账房还黑着，小浣熊在桌边等你。点一下台灯。")
        if st.button(
            "点亮台灯",
            key=f"light_{date_str}",
            type="primary",
            width="stretch",
            icon=":material/lightbulb:",
        ):
            st.session_state[lamp] = True
            st.rerun()
        return

    st.subheader("今晚最想弄清哪一笔？")
    with st.chat_message("assistant"):
        st.markdown(_greeting())
    previous = store.previous_carry_note(date_str)
    if previous:
        st.caption(f"抽屉里 · {previous['date']}")
        st.text(previous['note'])
    mode = st.radio("今晚的营业牌", ["帮我理一理", "也帮我想想明天"], index=1,
                    horizontal=True, key=f"mode_{date_str}")

    feel = st.segmented_control(
        "今天感觉怎么样",
        options=tones.feel_options(),
        default=tones.FEEL_UNSET,
        format_func=tones.format_feel,
        key=f"feel_{date_str}",
        help=(
            "可以不选（说不好），AI 会按你写下的事判断。"
            "选了也不决定语气——它只用来和事实对照，防止你低估自己。"
        ),
    )
    sample = st.pills("不会写的话，直接点一个：", SAMPLES, key=f"sample_{date_str}")
    prompt = st.chat_input("用一句话交代今天…") or sample
    if prompt:
        feel_level = None if feel in (None, tones.FEEL_UNSET) else feel
        _run(
            store,
            lambda: pipeline.start_day(
                date_str, prompt, feel_level=feel_level, ddl_hint=_hint(store),
                    want_prescription=mode == "也帮我想想明天", previous_day=store.get_day(date_str),
            ),
            "正在听你说…",
        )


def _transcript(store, day: dict, pending: list[dict]) -> None:
    turns = day.get("chat") or []
    last_index = len(turns) - 1
    form_in_last = bool(pending) and last_index >= 0 and turns[last_index].get("kind") == "probe"

    for index, turn in enumerate(turns):
        with st.chat_message(turn.get("role") or "assistant"):
            if turn.get("text"):
                st.markdown(turn["text"])
            if turn.get("kind") == "final":
                _final(store, day)
            elif form_in_last and index == last_index:
                _probe_form(store, day, pending)

    if pending and not form_in_last:
        with st.chat_message("assistant"):
            st.markdown(PROBE_FALLBACK)
            _probe_form(store, day, pending)


def _probe_form(store, day: dict, pending: list[dict]) -> None:
    with st.form(f"probe_{day.get('date')}_{pending[0]['id']}"):
        answers: dict[str, str] = {}
        for question in pending:
            options = question.get("options") or []
            if options:
                picked = st.pills(question["question"], options, key=f"pick_{question['id']}")
                typed = st.text_input(
                    "其他答案", key=f"ans_{question['id']}",
                    placeholder="也可以自己写，比如「一个半小时」", label_visibility="collapsed",
                )
                answers[question["id"]] = (typed or "").strip() or (picked or "")
            else:
                answers[question["id"]] = st.text_input(
                    question["question"], key=f"ans_{question['id']}",
                    placeholder="留空就是跳过这题",
                )
        submitted = st.form_submit_button("就这样，继续", type="primary")
        skipped = st.form_submit_button("还是跳过吧，直接看结论")

    st.caption("答不上来也没关系，点「还是跳过吧」我现在就给你算。")
    if submitted:
        _run(store, lambda: pipeline.answer_round(day, answers, ddl_hint=_hint(store)), "正在整理…")
    elif skipped:
        _run(store, lambda: pipeline.skip_round(day, ddl_hint=_hint(store)), "正在收尾…")


def _final(store, day: dict) -> None:
    """最后一条气泡：证词、可选处方、图表与账目编辑。"""
    components.testimony_card(day)

    prescription = day.get("prescription") or {}
    if day.get("want_prescription", True) and prescription.get("action"):
        done = components.prescription_card(day)
        if done != bool(prescription.get("done")):
            day["prescription"]["done"] = done
            store.save_day(day)
        if st.button(
            "还是太大，再小一点", icon=":material/compress:",
            key=f"shrink_{day.get('date')}", help="把它缩成一个现在几乎拒绝不了的动作",
        ):
            _run(
                store,
                lambda: pipeline.shrink_prescription(day, ddl_hint=_hint(store)),
                "再缩小一档…",
            )

    components.time_donut(day)
    ledger_actions.render(store, day)
    with st.expander("改一下这笔账"):
        st.caption("AI 整理得不对？直接改，改完证词和时间图会一起重算。")
        _ledger_editor(store, day)


def _ledger_editor(store, day: dict) -> None:
    segments = day.get("segments") or []
    if not segments:
        st.caption("今天还没有条目可以改。")
        return

    rows = [
        {
            "_id": str(segment.get("id") or ""),
            "活动": segment.get("activity", ""),
            "分类": segment.get("category", "杂事"),
            "时段": segment.get("slot") or "未说明",
            "时长（分钟）": segment.get("minutes"),
            "来源": models.source_label(segment.get("source")),
        }
        for segment in segments
    ]
    revision = hashlib.sha256(repr(rows).encode()).hexdigest()[:16]
    edited = st.data_editor(
        rows,
        hide_index=True,
        width="stretch",
        num_rows="dynamic",
        key=f"ledger_{day.get('date')}_{revision}",
        column_config={
            "_id": None,
            "活动": st.column_config.TextColumn(),
            "分类": st.column_config.TextColumn(
                help="填：学习 / 运动 / 社交 / 娱乐 / 杂事 / 睡眠（留空按杂事算）"
            ),
            "时段": st.column_config.TextColumn(
                help="填：清晨 / 上午 / 中午 / 下午 / 傍晚 / 晚上 / 深夜，或留空"
            ),
            "时长（分钟）": st.column_config.NumberColumn(min_value=0, max_value=1440, step=5),
            "来源": st.column_config.TextColumn(disabled=True),
        },
    )
    st.caption("分类和时段直接打字就行（不用点下拉框）；空着的行不会保存。")

    if not st.button("保存，重新生成", type="primary", key=f"save_{day.get('date')}"):
        return

    originals = {str(segment.get("id") or ""): segment for segment in segments}
    new_segments: list[dict] = []
    unnamed = 0
    for row in edited:
        activity = str(row.get("活动") or "").strip()
        raw_minutes = row.get("时长（分钟）")
        has_content = (
            str(row.get("分类") or "").strip()
            or str(row.get("时段") or "").strip()
            or (raw_minutes is not None and not pd.isna(raw_minutes) and str(raw_minutes) != "")
        )
        if not activity:
            if has_content:
                unnamed += 1
            continue

        segment_id = str(row.get("_id") or "")
        source = originals.get(segment_id)
        # Preserve all server-owned fields (including weight and weight_note) by ID.
        item = dict(source) if source else {}
        minutes = None
        if raw_minutes is not None and not pd.isna(raw_minutes) and str(raw_minutes) != "":
            minutes = int(raw_minutes)
        raw_slot = str(row.get("时段") or "").strip()
        item.update(
            {
                "id": source.get("id") if source else None,
                "activity": activity,
                "category": models.normalize_category(row.get("分类")),
                "minutes": minutes,
                "slot": None
                if raw_slot in ("", "未说明")
                else models.normalize_slot(raw_slot),
            }
        )
        new_segments.append(item)

    if unnamed:
        st.warning(f"有 {unnamed} 行填了别的信息但没写活动名，这几行不会保存。补上名字再点保存。")
        return

    _run(
        store,
        lambda: pipeline.apply_manual_edits(day, new_segments, ddl_hint=_hint(store)),
        "正在按你改的账重算…",
    )


def _after_final(store, day: dict) -> None:
    _receipt_section(store, day)
    components.countdown_card(store.ddls())

    # 次要设置收进一个「其他」，避免一屏上摆五六个展开块
    with st.expander("其他"):
        st.markdown("**今日明细**")
        components.segments_table(day)
        st.caption(f"你写的是：{day.get('raw_text', '')}")

        st.divider()
        st.markdown("**补充一句**")
        st.caption("已确认的账、章和纸条会保留；其他活动按这次的描述重新整理。")
        with st.form(f"supplement_{day['date']}", clear_on_submit=False):
            extra = st.text_area("还想补充什么？", key=f"extra_{day['date']}")
            add = st.form_submit_button("补充到账本")
        if add and extra.strip():
            _run(store, lambda: pipeline.start_day(day['date'], extra.strip(),
                 feel_level=day.get('feel_level'), previous_day=day, ddl_hint=_hint(store)), "正在补记…")


def _restart_block(store, day: dict) -> None:
    """整页最下面的退路：任何阶段都能清空今天、重新开始。"""
    date_str = str(day.get("date") or "")
    st.divider()
    st.caption("今天记错了，或者卡住了？")
    if st.button(
        "清空今天，重新开始",
        icon=":material/restart_alt:",
        key=f"restart_{date_str}",
        width="stretch",
    ):
        store.delete_day(date_str)
        st.session_state.pop(f"ticket_view_{date_str}", None)
        st.rerun()
    st.caption("会删掉今天的记录。模型连不上时，也可以先清空，等会儿再重来。")


def _receipt_section(store, day: dict) -> None:
    """在今日流程末尾显示由已保存 day 生成的可翻面小票。"""
    date_str = str(day.get("date") or "")
    key = f"ticket_view_{date_str}"
    side = st.session_state.get(key, "closed")
    st.divider()
    st.subheader("今日小票")
    if side == "done":
        st.markdown("### 今天就记到这")
        st.success("账目已经保存在本机。")
        st.caption(f"已写入项目根目录的 {config.DATA_PATH.name}，刷新或重启后都还在。")
        if day.get("carry_note"):
            st.caption(f"抽屉里留给明天：{day['carry_note']}")
        st.markdown("晚安。台灯关了，明天进门再点亮。")
        if st.button("再看一眼小票", key=f"receipt_reopen_{date_str}"):
            st.session_state[key] = "front"
            st.rerun()
        return

    if side == "closed":
        if st.button("撕下小票", type="primary", key=f"receipt_open_button_{date_str}"):
            st.session_state[key] = "front"
            st.rerun()
        return

    ticket = receipt.build_receipt(day)
    with st.container(key="night_receipt", border=True):
        st.caption(f"浣熊账房 · {date_str}")
        if side == "front":
            _ticket_heading("进门时我说")
            st.text(ticket.get("opening") or "（没有留下进门原话）")
        else:
            _ticket_heading("今晚核到")
            facts = ticket.get("facts") or []
            known = [f["minutes"] for f in facts if f.get("minutes") is not None]
            total = ticket["total_minutes"]
            if known:
                st.caption(f"已记录总时长：{reckoning.humanize(total)}")
                if 1 < len(known) <= 6:
                    st.text(" + ".join(map(str, known)) + f" = {total} 分钟")
            else:
                st.caption("今晚没有已确认的时长。")
            for fact in facts:
                minutes = fact.get("minutes")
                duration = "时长未知" if minutes is None else f"{minutes} 分钟"
                st.text(f"{fact['activity']} · {fact['category']} · {duration}")
                if fact.get("weight"):
                    # 印章和原因缩进一格、缩小字号、换成浅色，和账目行区分开
                    st.caption(
                        "　　印章：" + str(models.WEIGHT_LABELS.get(fact["weight"], fact["weight"]))
                    )
                    if fact.get("weight_note"):
                        st.caption(f"　　原因：{fact['weight_note']}")
            if ticket.get("unknown_count"):
                st.caption(f"另有 {ticket['unknown_count']} 段时长未知，未计入总时长。")
            if ticket.get("testimony"):
                st.caption("今晚的证词")
                st.text(ticket["testimony"])
            rx = ticket.get("prescription") or {}
            if day.get("want_prescription", True) and rx.get("action"):
                st.caption("明天可以从这里开始")
                st.text(rx['action'])
            if ticket.get("carry_note"):
                st.text(f"纸条：{ticket['carry_note']}")

    with st.container(key="ticket_controls"):
        if side == "front":
            if st.button("翻过来看看", type="primary", key=f"receipt_flip_{date_str}", width="stretch"):
                st.session_state[key] = "back"
                st.rerun()
        elif st.button("翻回正面", key=f"receipt_front_{date_str}", width="stretch"):
            st.session_state[key] = "front"
            st.rerun()
        if st.button("收起小票", key=f"receipt_fold_{date_str}", width="stretch"):
            st.session_state[key] = "closed"
            st.rerun()
        if st.button("今天就记到这", key=f"receipt_done_button_{date_str}", width="stretch"):
            st.session_state[key] = "done"
            st.rerun()


def _ticket_heading(text: str) -> None:
    """标题左边蹲一只小爪印——比压住正文的大爪印干净。"""
    badge, title = st.columns([1, 9], vertical_alignment="center")
    with badge:
        raccoon_style.paw_image(34)
    with title:
        st.markdown(f"### {text}")


def _hint(store) -> str:
    return ddl_core.hint_for_prompt(store.ddls())


def _run(store, worker, label: str) -> None:
    """跑一次流水线：状态提示 → 存盘 → 重跑。"""
    with st.status(label, expanded=False) as status:
        try:
            updated = worker()
        except llm.LLMError as exc:
            status.update(label="出错了", state="error")
            st.error(str(exc), icon=":material/error:")
            return

        store.save_day(updated)
        status.update(label="好了", state="complete")

    st.rerun()
