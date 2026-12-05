"""环境变量、路径与模型配置。

密钥只从环境变量（.env 由 python-dotenv 载入）读取，代码里不出现任何 Key。
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # 允许未安装 dotenv 时仍能用系统环境变量启动
    load_dotenv = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if load_dotenv is not None:
    # override=False：已存在的系统环境变量优先级更高，方便部署时覆盖
    load_dotenv(PROJECT_ROOT / ".env", override=False)

APP_NAME = "今日对账"
APP_TAGLINE = "把今天交代清楚，明天先做这一件。"

# 本地 JSON 数据文件（纯 Streamlit 环境，不接数据库）
DATA_PATH = Path(
    os.getenv("TODAYS_RECKONING_DATA") or (PROJECT_ROOT / "data.json")
).expanduser()

# 任意 OpenAI 兼容接口，默认 DeepSeek
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.deepseek.com/v1").rstrip("/")
LLM_MODEL = os.getenv("LLM_MODEL") or "deepseek-chat"
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT") or 60)

# 趋势页展示的天数
TREND_DAYS = 7


def api_key() -> str:
    """按优先级读取 Key；空字符串表示未配置。"""
    return (os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()


def llm_configured() -> bool:
    return bool(api_key())
