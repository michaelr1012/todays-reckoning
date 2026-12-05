"""DDL 清单页：录入、倒计时、删除。数据存在本地 data.json 里。"""

from __future__ import annotations

import datetime as dt

import streamlit as st

from core import ddl as ddl_core


def render(store, today: dt.date) -> None:
    _add_form(store, today)
    st.divider()
    _ddl_list(store)


def _add_form(store, today: dt.date) -> None:
    st.markdown("**添加一条 DDL**")

    with st.form("add_ddl", clear_on_submit=True):
        title = st.text_input("截止事项", placeholder="例如：社会学导论 essay 初稿")
        course = st.text_input("课程 / 标签（可选）", placeholder="例如：SOCI 1001")
        with st.container(horizontal=True):
            due_date = st.date_input(
                "截止日期",
                value=today + dt.timedelta(days=3),
                min_value=today - dt.timedelta(days=365),
            )
            due_time = st.time_input("截止时间", value=dt.time(23, 59))

        submitted = st.form_submit_button(
            "添加",
            type="primary",
            icon=":material/add:",
            width="stretch",
        )

    if not submitted:
        return

    if not title.strip():
        st.warning("先写清楚要交什么。")
        return

    store.add_ddl(
        title.strip(),
        ddl_core.due_input_to_iso(due_date, due_time),
        course.strip(),
    )
    st.rerun()


def _ddl_list(store) -> None:
    ddls = ddl_core.sorted_ddls(store.ddls())
    st.markdown("**全部 DDL**")

    if not ddls:
        st.caption("还没有 DDL。加一条，今日对账页就会出现倒计时。")
        return

    for ddl in ddls:
        due = ddl_core.parse_due(ddl.get("due"))
        info = ddl_core.countdown(due)

        with st.container(border=True):
            main_col, status_col, action_col = st.columns(
                [5, 2, 1], vertical_alignment="center"
            )

            with main_col:
                st.markdown(f"**{ddl.get('title', '')}**")
                meta = [ddl.get("course") or ""]
                meta.append(f"截止 {due:%Y-%m-%d %H:%M}" if due else "截止时间无法解析")
                st.caption(" · ".join(part for part in meta if part))

            with status_col:
                if info["status"] == "overdue":
                    st.markdown(f":red[{info['text']}]")
                elif info["status"] == "unknown":
                    st.caption(info["text"])
                else:
                    st.markdown(info["text"])

            with action_col:
                if st.button(
                    "删除",
                    key=f"del_ddl_{ddl.get('id')}",
                    icon=":material/delete:",
                    help="删除这条 DDL",
                ):
                    store.delete_ddl(ddl.get("id"))
                    st.rerun()
