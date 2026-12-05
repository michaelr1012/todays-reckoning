"""今日对账 · Today's Reckoning —— Streamlit 入口。

这一版只做三件事：页面配置、侧边栏、把两个视图装进 st.tabs。
业务逻辑在 core/，渲染在 ui/，入口保持薄，方便队友并行改。
"""

from __future__ import annotations

import datetime as dt
import os

import streamlit as st

from core import config, llm, storage
from ui import ddl_page, home, trend

st.set_page_config(
    page_title=config.APP_NAME,
    page_icon=":material/balance:",
    layout="centered",
    initial_sidebar_state="auto",
)

# 每个浏览器会话最多调用多少次模型（防止公开链接被反复刷）。
MAX_CALLS = int(os.getenv("MAX_CALLS_PER_SESSION") or 40)


def _secret(name: str) -> str:
    """读部署平台的配置：优先环境变量，其次 st.secrets（Streamlit Cloud 用后者）。"""
    value = os.getenv(name)
    if value:
        return value.strip()
    try:
        return str(st.secrets.get(name, "")).strip()
    except Exception:  # 本地没有 secrets.toml
        return ""


def _count_call() -> None:
    """每次请求模型前累加；超限就停，不再产生费用。

    只在真正的 Streamlit 运行时里计数：`app.py` 被 pytest 导入时不生效，
    否则计数器会跨测试累加，把后面的用例误伤。
    """
    try:
        from streamlit.runtime import exists as runtime_exists
    except Exception:
        return
    if not runtime_exists():
        return

    used = int(st.session_state.get("llm_calls", 0)) + 1
    st.session_state["llm_calls"] = used
    if used > MAX_CALLS:
        raise llm.LLMError(
            f"这个会话已经用完 {MAX_CALLS} 次模型调用，先歇一会儿。"
            "刷新页面可以重新开始，但更建议明天再来。"
        )


llm.CALL_GUARD = _count_call


def _gate() -> None:
    """访问码：只有配置了 ACCESS_CODE 才启用；本地不配就完全不拦。"""
    code = _secret("ACCESS_CODE")
    if not code or st.session_state.get("access_ok"):
        return

    st.title(config.APP_NAME)
    st.caption("这是比赛演示版。输入访问码进入。")
    with st.form("access_gate", border=False):
        entered = st.text_input("访问码", type="password")
        submitted = st.form_submit_button("进入", type="primary")
    if submitted:
        if entered.strip() == code:
            st.session_state["access_ok"] = True
            st.rerun()
        else:
            st.error("访问码不对。")
    st.stop()


_gate()


def _header(today: dt.date) -> None:
    st.title(config.APP_NAME)
    st.caption(f"{today.year} 年 {today.month} 月 {today.day} 日 · {config.APP_TAGLINE}")


def _sidebar(store) -> None:
    with st.sidebar:
        st.subheader("状态")

        if config.DATA_PATH.name == "raccoon-demo.json":
            st.info("这是示例账本。你可以翻小票、盖章和留纸条。")
        if config.llm_configured():
            st.caption(f"模型 · {config.LLM_MODEL}")
        else:
            st.warning("没有读到 API Key，对账会失败。", icon=":material/key_off:")

        st.caption("数据 · 本机文件")

        with st.expander("怎么配置 API Key"):
            st.markdown(
                """
1. 把项目根目录的 `.env.example` 复制成 `.env`
2. 填入 `DEEPSEEK_API_KEY=sk-...`
3. 重启 `streamlit run app.py`

`.env` 已在 `.gitignore` 里，不会进仓库。想换接口（任何 OpenAI 兼容服务）就改
`LLM_BASE_URL` 和 `LLM_MODEL`。

**部署在云端时**：不用管 `.env`，直接在平台的 Secrets 里填 `DEEPSEEK_API_KEY`，
改完记得重启（Reboot）应用，否则跑的还是旧配置。
"""
            )
            if st.button("测试一下 Key", icon=":material/network_check:"):
                try:
                    llm.ping()
                except llm.LLMError as exc:
                    st.error(str(exc), icon=":material/error:")
                else:
                    st.success("Key 可用，模型能正常回话。")

        with st.expander("清空所有数据"):
            st.caption("会删掉全部对账记录和 DDL，无法恢复。")
            confirmed = st.checkbox("我确认删除", key="confirm_clear")
            if st.button(
                "清空",
                type="primary",
                icon=":material/delete_forever:",
                disabled=not confirmed,
            ):
                store.clear_all()
                st.rerun()

        st.caption("MVP v0.1 · 数据存在运行环境本地")
        st.caption(f"本会话已用模型调用 {int(st.session_state.get('llm_calls', 0))} / {MAX_CALLS} 次")

        st.divider()
        st.caption("2026 AI Vibe Coding 大赛")
        st.caption("主办｜香港中文大学（深圳）人文社科学院跨文化交流学科部")
        st.caption(
            "2026 AI Vibe Coding Competition · Presented by the Division of "
            "Intercultural Communication, School of Humanities and Social Science, CUHK-Shenzhen"
        )


today = dt.date.today()
store = storage.JsonStore(config.DATA_PATH)
store.preload()

_header(today)
_sidebar(store)

if store.last_error:
    st.error(store.last_error, icon=":material/warning:")

today_tab, trend_tab, ddl_tab = st.tabs(["今日对账", "7 天趋势", "DDL 清单"])

with today_tab:
    home.render(store, today)

with trend_tab:
    trend.render(store, today)

with ddl_tab:
    ddl_page.render(store, today)
