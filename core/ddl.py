"""DDL 截止时间解析与倒计时。纯函数。

时间一律按本机本地时间处理（naive datetime），MVP 不处理时区。
"""

from __future__ import annotations

import datetime as dt

_FORMATS = (
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
)


def parse_due(value: object) -> dt.datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in _FORMATS:
        try:
            return dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return dt.datetime.fromisoformat(text)
    except ValueError:
        return None


def format_remaining(delta: dt.timedelta) -> str:
    total_minutes = int(abs(delta.total_seconds()) // 60)
    if total_minutes < 1:
        return "不到 1 分钟"
    days, rest = divmod(total_minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    if days:
        return f"{days} 天 {hours} 小时"
    if hours:
        return f"{hours} 小时 {minutes} 分"
    return f"{minutes} 分钟"


def countdown(due: dt.datetime | None, *, now: dt.datetime | None = None) -> dict:
    """返回 {'status': 'future'|'overdue'|'unknown', 'text': '还有 …'}。"""
    if due is None:
        return {"status": "unknown", "text": "截止时间无法解析"}
    now = now or dt.datetime.now()
    delta = due - now
    if delta.total_seconds() >= 0:
        return {"status": "future", "text": f"还有 {format_remaining(delta)}"}
    return {"status": "overdue", "text": f"已逾期 {format_remaining(delta)}"}


def nearest(ddls: list[dict], *, now: dt.datetime | None = None) -> dict | None:
    """最近一个要交的 DDL：优先未来最近的；全都过期则取最早逾期的那个。"""
    now = now or dt.datetime.now()
    parsed = [(parse_due(item.get("due")), item) for item in ddls or []]
    parsed = [(due, item) for due, item in parsed if due is not None]
    if not parsed:
        return None

    upcoming = [(due, item) for due, item in parsed if due >= now]
    if upcoming:
        due, item = min(upcoming, key=lambda pair: pair[0])
    else:
        due, item = min(parsed, key=lambda pair: pair[0])

    return {
        "ddl": item,
        "due": due,
        "status": "future" if due >= now else "overdue",
        "text": countdown(due, now=now)["text"],
        "days_left": (due - now).total_seconds() / 86400,
    }


def sorted_ddls(ddls: list[dict]) -> list[dict]:
    """按截止时间升序；解析失败的排最后。"""
    def key(item: dict):
        due = parse_due(item.get("due"))
        return (due is None, due or dt.datetime.max)

    return sorted(ddls or [], key=key)


def due_input_to_iso(day: dt.date, time_value: dt.time) -> str:
    """date_input + time_input -> 存盘用的 ISO 字符串。"""
    return dt.datetime.combine(day, time_value).strftime("%Y-%m-%dT%H:%M")


def hint_for_prompt(ddls: list[dict], *, now: dt.datetime | None = None) -> str:
    """给证词/处方用的最近 DDL 上下文。

    没有它，prompt 里那句"从最近 DDL 的最小一步里挑"会让模型自己编一个 DDL 出来。
    """
    nearest_ddl = nearest(ddls, now=now)
    if nearest_ddl is None:
        return "用户还没有录入 DDL。"

    ddl = nearest_ddl["ddl"]
    due = nearest_ddl["due"]
    due_text = f"{due:%Y-%m-%d %H:%M}" if due else "截止时间未知"
    course = f"（{ddl['course']}）" if ddl.get("course") else ""
    return f"「{ddl.get('title', '')}」{course} 截止 {due_text}，{nearest_ddl['text']}。"
