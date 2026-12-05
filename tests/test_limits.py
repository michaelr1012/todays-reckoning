"""模型调用上限：公开链接不能被反复刷（离线测试，不发请求）。"""

from __future__ import annotations

import pytest

from core import llm


def test_call_guard_runs_before_any_request(monkeypatch):
    """上限触发时必须在发请求之前就停下，一分钱都不能花。"""

    def stop() -> None:
        raise llm.LLMError("这个会话已经用完 40 次模型调用")

    monkeypatch.setattr(llm, "CALL_GUARD", stop)
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: pytest.fail("不该发请求"))

    with pytest.raises(llm.LLMError, match="用完"):
        llm._request([{"role": "user", "content": "x"}], temperature=0, max_tokens=8)


def test_no_guard_falls_through_to_key_check(monkeypatch):
    """没装 guard 时行为不变：仍然是"没有 Key"而不是被拦。"""
    monkeypatch.setattr(llm, "CALL_GUARD", None)
    monkeypatch.setattr(llm.config, "api_key", lambda: "")

    with pytest.raises(llm.LLMError, match="API Key"):
        llm._request([{"role": "user", "content": "x"}], temperature=0, max_tokens=8)
