"""7 天趋势页：那件事的完成情况 + 时间分布。"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import streamlit as st

from core import config, models, reckoning


def render(store, today: dt.date) -> None:
    days = store.window(config.TREND_DAYS, today)  # 升序；没记录的那天是 None
    dates = [
        today - dt.timedelta(days=offset)
        for offset in range(config.TREND_DAYS - 1, -1, -1)
    ]
    recorded = [day for day in days if day]

    if not recorded:
        st.info(
            "最近 7 天还没有记录。先去「今日对账」写一天，这里就有趋势了。",
            icon=":material/insights:",
        )
        return

    frames = []
    for date, day in zip(dates, days):
        by_category = reckoning.day_category_minutes(day)
        row = {"日期": f"{date.month}/{date.day}"}
        row.update({category: by_category.get(category, 0) for category in models.CATEGORIES})
        frames.append(row)
    frame = pd.DataFrame(frames)

    completed = sum(1 for day in recorded if day["prescription"].get("done"))
    total_known = sum(
        reckoning.summarize(day["segments"])["known_minutes"] for day in recorded
    )

    with st.container(horizontal=True):
        st.metric("记录了几天", f"{len(recorded)} / {config.TREND_DAYS}", border=True)
        st.metric("那件事完成", f"{completed} 次", border=True)
        st.metric("累计已计量", reckoning.humanize(total_known), border=True)

    st.markdown("**时间分布趋势**")
    st.bar_chart(
        frame.set_index("日期")[list(models.CATEGORIES)],
        stack=True,
        color=[models.CATEGORY_COLORS[category] for category in models.CATEGORIES],
        height=300,
        alt="最近 7 天各分类已计量时长的堆叠柱状图",
    )
    st.caption("只统计你亲口说过的时长；没说的时间不会进图，所以柱子矮不代表没做事。")

    st.markdown("**那件事的完成情况**")
    table_rows = []
    for date, day in zip(dates, days):
        label = f"{date.month}/{date.day}"
        if day is None:
            table_rows.append({"日期": label, "那件事": "—", "状态": "未记录"})
            continue
        table_rows.append(
            {
                "日期": label,
                "那件事": day["prescription"].get("action") or "—",
                "状态": "已完成" if day["prescription"].get("done") else "未完成",
            }
        )
    st.dataframe(
        pd.DataFrame(table_rows),
        hide_index=True,
        width="stretch",
        alt="最近 7 天「明天先做这一件」的完成情况",
    )
