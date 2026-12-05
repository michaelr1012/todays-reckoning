"""可复用的渲染片段：证词卡、处方卡、时间环形图、DDL 倒计时、明细表。

约定：这里的函数只画界面，并且把需要回写的数据 **return** 给调用方，
不直接操作 store，方便单独预览和替换。
"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from core import ddl as ddl_core
from core import models, reckoning, tones


def testimony_card(day: dict) -> None:
    """证词：聊天里那条最终回复的前半段。

    语气由 AI 按「事实 vs 自评」决定，卡面标出实际用了哪套。
    """
    tone_label = tones.label_for_key(day.get("tone_key"))
    st.caption(f"证词 · 你今天推进了这些 · {tone_label}")

    body = (day.get("testimony") or "").strip()
    if body:
        st.markdown(body)
    else:
        st.caption("还没有证词。")

    # 只在"自评低于事实"时说明原因：这是产品最核心的一刻，用户需要知道为什么。
    # 其他模式（按事实判断 / 不硬夸 / 安抚）是系统的内部依据，不往用户脸上摆。
    if day.get("tone_mode") == "underrated":
        reason = (day.get("tone_reason") or "").strip()
        if reason:
            st.caption(reason)

    _cited_facts(day)


def _cited_facts(day: dict) -> None:
    """可追溯：这段证词是从哪几条事实上长出来的。"""
    cited_ids = {str(item) for item in day.get("cited_facts") or []}
    cited = [
        segment for segment in day.get("segments") or [] if str(segment.get("id")) in cited_ids
    ]
    if not cited:
        return

    st.caption(f"这段来自 {len(cited)} 件事")
    with st.expander("看看是哪几件"):
        for segment in cited:
            minutes = segment.get("minutes")
            duration = reckoning.humanize(minutes) if minutes else "时长未知"
            st.markdown(
                f"- {segment.get('activity')} · {segment.get('category')} · "
                f"{duration} · {models.source_label(segment.get('source'))}"
            )


def prescription_card(day: dict) -> bool:
    """处方：聊天里那条最终回复的后半段。返回「那件事」是否已完成。"""
    prescription = day.get("prescription") or {}
    action = prescription.get("action") or ""

    st.caption("处方 · 明天先做这一件")
    if action:
        st.markdown(f"**{action}**")
    else:
        st.caption("还没有处方。")

    meta: list[str] = []
    if prescription.get("duration_minutes"):
        meta.append(f"预计 {prescription['duration_minutes']} 分钟")
    if prescription.get("reason"):
        meta.append(prescription["reason"])
    if meta:
        st.markdown(" · ".join(meta))

    tip = (prescription.get("tip") or "").strip()
    if tip:
        st.markdown(f"时间安排：{tip}")

    return st.toggle(
        "已完成",
        value=bool(prescription.get("done")),
        key=f"done_{day.get('date')}",
        help="明天做完这一件再回来勾上，7 天趋势页会统计完成情况。",
    )


def time_donut(day: dict) -> None:
    """今天的时间去哪了：环形图 + 百分比 + 中心总时长。

    只统计有明确时长的条目；未知时长不进图，只在下方说明。
    """
    summary = reckoning.summarize(day.get("segments") or [])
    data = pd.DataFrame(
        {
            "分类": list(summary["by_category"].keys()),
            "分钟": list(summary["by_category"].values()),
        }
    )
    data = data[data["分钟"] > 0].reset_index(drop=True)

    # 没有可计量的时长就什么都不画：这时候再写"回答下面的追问"是错的，
    # 因为图出现在所有追问结束之后。
    if data.empty:
        return

    st.markdown("**今天的时间去哪了**")

    total_minutes = int(data["分钟"].sum())
    data["占比"] = data["分钟"] / total_minutes
    present = [category for category in models.CATEGORIES if category in set(data["分类"])]

    ring = (
        alt.Chart(data)
        .mark_arc(innerRadius=95, outerRadius=158, stroke="#faf9f6", strokeWidth=2)
        .encode(
            theta=alt.Theta("分钟:Q", stack=True),
            color=alt.Color(
                "分类:N",
                scale=alt.Scale(
                    domain=present,
                    range=[models.CATEGORY_COLORS[category] for category in present],
                ),
                legend=alt.Legend(
                    title=None,
                    orient="bottom",
                    columns=len(present),
                    symbolSize=140,
                    labelFontSize=13,
                ),
            ),
            order=alt.Order("分钟:Q", sort="descending"),
            tooltip=[
                alt.Tooltip("分类:N"),
                alt.Tooltip("分钟:Q", title="分钟"),
                alt.Tooltip("占比:Q", format=".0%", title="占比"),
            ],
        )
    )

    # 太小的扇形放不下字，只给 ≥6% 的块标百分比
    label_data = data[data["占比"] >= 0.06].copy()
    label_data["百分比"] = (label_data["占比"] * 100).round().astype(int).astype(str) + "%"
    labels = (
        alt.Chart(label_data)
        .mark_text(radius=126, fontSize=13, fontWeight="bold", color="white")
        .encode(
            theta=alt.Theta("分钟:Q", stack=True),
            order=alt.Order("分钟:Q", sort="descending"),
            text=alt.Text("百分比:N"),
        )
    )

    center_text = (
        f"共 {total_minutes / 60:.1f} 小时"
        if total_minutes >= 60
        else f"共 {total_minutes} 分钟"
    )
    center = (
        alt.Chart(pd.DataFrame({"t": [center_text]}))
        .mark_text(fontSize=20, fontWeight="bold", color="#1f1e1b")
        .encode(text=alt.Text("t:N"))
    )

    st.altair_chart(
        (ring + labels + center).properties(height=400),
        width="stretch",
        alt="今天各分类时间占比的环形图",
    )

    parts = [f"已计量 {reckoning.humanize(total_minutes)}"]
    if summary["unknown_count"]:
        parts.append(f"另有 {summary['unknown_count']} 段时长未知，没有计入")
    st.caption(" · ".join(parts))


def countdown_card(ddls: list[dict]) -> None:
    """距最近 DDL 的倒计时。"""
    nearest = ddl_core.nearest(ddls)

    with st.container(border=True):
        st.markdown("**最近 DDL**")
        if nearest is None:
            st.caption("还没有录入 DDL。去「DDL 清单」加一个，倒计时会出现在这里。")
            return

        ddl = nearest["ddl"]
        st.markdown(f"**{ddl.get('title', '')}**")

        meta: list[str] = []
        if ddl.get("course"):
            meta.append(ddl["course"])
        due = nearest["due"]
        meta.append(f"截止 {due:%m-%d %H:%M}" if due else "截止时间未知")
        st.caption(" · ".join(meta))

        if nearest["status"] == "overdue":
            st.markdown(f":red[**{nearest['text']}**]")
        elif nearest.get("days_left", 99) <= 1:
            st.markdown(f":orange[**{nearest['text']}**]")
        else:
            st.markdown(f"**{nearest['text']}**")


def segments_table(day: dict) -> None:
    """今日账目明细。未知时长如实显示「未知」。"""
    segments = day.get("segments") or []
    if not segments:
        st.caption("没有条目。")
        return

    rows = [
        {
            "时段": segment.get("slot") or "未说明",
            "分类": segment.get("category"),
            "事情": segment.get("activity"),
            "时长": reckoning.humanize(segment.get("minutes")),
            "来源": models.source_label(segment.get("source")),
        }
        for segment in segments
    ]
    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
        alt="今日活动条目明细表",
    )


def api_hint() -> None:
    """没配 Key 时的引导（不阻塞页面，能看到结构）。"""
    st.warning(
        "还没有读到 API Key，对账按钮会失败。把 `.env.example` 复制成 `.env`，"
        "填入 `DEEPSEEK_API_KEY`，然后重启应用即可。",
        icon=":material/key_off:",
    )
