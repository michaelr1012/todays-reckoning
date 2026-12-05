"""数据结构与规范化。

原则：AI 返回的、磁盘里读出来的、用户输入的，全部先过一遍这里的
`normalize_*`，保证下游拿到的字段永远存在、类型永远正确。

关于"不能编造时长"：`minutes` 的合法值是正整数或 ``None``。
``None`` 表示"用户没说，未知"，UI 会把它单独列成"未计量"，
绝不当成 0 混进占比里。
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

# 七分类：前六个由 AI 产生，「待确认」只由用户拆账时产生（时长被拆出一部分但用途不明）
CATEGORIES: tuple[str, ...] = ("学习", "运动", "社交", "娱乐", "杂事", "睡眠", "待确认")

CATEGORY_COLORS: dict[str, str] = {
    "学习": "#3b6e5a",
    "运动": "#d1603d",
    "社交": "#8a6f9e",
    "娱乐": "#c98a3c",
    "杂事": "#8d8577",
    "睡眠": "#5b6f9c",
    "待确认": "#c0b8a8",
}

# 用户能盖的章：这件事对他有多费劲（时长照实保留，不参与计算）
WEIGHTS: tuple[str, ...] = ("light", "heavy")
WEIGHT_LABELS: dict[str, str] = {"light": "还好", "heavy": "挺费劲"}

# 七个时段，用于"时间缺口"检测和追问锚点
SLOT_RANGES: dict[str, tuple[int, int]] = {
    "清晨": (5, 8),
    "上午": (8, 12),
    "中午": (12, 14),
    "下午": (14, 18),
    "傍晚": (18, 20),
    "晚上": (20, 24),
    "深夜": (0, 5),
}
SLOTS: tuple[str, ...] = tuple(SLOT_RANGES)

MAX_MINUTES = 24 * 60

# 一条事实是谁给的：AI 拆的 / 用户回答追问补的 / 用户手改的
SOURCE_LABELS: dict[str, str] = {
    "ai_extract": "AI 识别",
    "user_answer": "你的回答",
    "user_edit": "你改过",
}

_SOURCE_ALIASES: dict[str, str] = {
    "self": "ai_extract",
    "ai": "ai_extract",
    "ai_extract": "ai_extract",
    "followup": "user_answer",
    "answer": "user_answer",
    "user_answer": "user_answer",
    "user_edit": "user_edit",
    "manual": "user_edit",
}


def normalize_source(value: Any) -> str:
    return _SOURCE_ALIASES.get(str(value or "").strip(), "ai_extract")


def source_label(value: Any) -> str:
    return SOURCE_LABELS.get(normalize_source(value), "AI 识别")


def normalize_edits(raw: Any) -> list[dict]:
    """一条事实被改过的记录（只留能看懂的字段）。"""
    if not isinstance(raw, list):
        return []
    edits: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        edits.append(
            {
                "at": str(item.get("at") or "")[:32],
                "field": str(item.get("field") or "")[:20],
                "from": item.get("from"),
                "to": item.get("to"),
            }
        )
    return edits[-20:]

# 模型偶尔会自己造分类名，这里做一次收敛，避免图表出现第 6 个颜色
_CATEGORY_ALIASES: dict[str, str] = {
    "学习": "学习",
    "工作": "学习",
    "上课": "学习",
    "自习": "学习",
    "科研": "学习",
    "实习": "学习",
    "运动": "运动",
    "健身": "运动",
    "锻炼": "运动",
    "跑步": "运动",
    "打球": "运动",
    "娱乐": "娱乐",
    "游戏": "娱乐",
    "刷剧": "娱乐",
    "看剧": "娱乐",
    "刷手机": "娱乐",
    "追番": "娱乐",
    "睡眠": "睡眠",
    "睡觉": "睡眠",
    "午睡": "睡眠",
    "小睡": "睡眠",
    "杂事": "杂事",
    "家务": "杂事",
    "通勤": "杂事",
    "吃饭": "杂事",
    "生活": "杂事",
    "社交": "社交",
    "聚会": "社交",
    "聊天": "社交",
    "约会": "社交",
    "社团": "社交",
}

# 关键词优先于模型给的分类：模型偶尔会把"跑步"塞进杂事或娱乐。
# 命中多个关键词时取最长的那一个（"图书馆看剧"应该判成学习，因为"图书馆"更具体）。
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "学习": (
        "上课", "听课", "自习", "复习", "预习", "作业", "论文", "背单词", "背书",
        "做题", "刷题", "网课", "图书馆", "实验", "编程", "写代码", "组会", "课设",
    ),
    "运动": (
        "跑步", "晨跑", "夜跑", "长跑", "慢跑", "跑操", "跑圈", "健身", "健身房",
        "撸铁", "打球", "篮球", "足球", "羽毛球", "网球", "乒乓", "游泳", "骑车",
        "骑行", "瑜伽", "跳绳", "锻炼", "散步", "爬山", "徒步", "飞盘", "滑板",
        "拉伸", "体育课", "田径", "球场", "操场", "跳舞", "街舞", "滑雪", "攀岩",
        "拳击", "划船", "夜骑",
    ),
    "社交": (
        "聚会", "聚餐", "开会", "社团", "约饭", "生日", "聊天", "讨论", "团建",
        "面基", "桌游", "串门",
    ),
    "娱乐": (
        "刷手机", "短视频", "打游戏", "游戏", "刷剧", "看剧", "追番", "看视频",
        "看小说", "看电影", "刷微博", "小红书", "抖音", "B站", "动漫", "听歌",
    ),
    "睡眠": ("睡觉", "午睡", "小睡", "补觉", "赖床", "入睡", "睡了"),
    "杂事": (
        "吃饭", "早饭", "午饭", "晚饭", "早餐", "午餐", "晚餐", "洗澡", "洗衣服",
        "取快递", "通勤", "地铁", "公交", "打扫", "收拾", "排队", "买东西", "买菜",
    ),
}

_MINUTES_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(小时|个小时|h|hr|hours?|分钟|分|mins?|m)?", re.I)
_HOUR_UNITS = {"小时", "个小时", "h", "hr", "hour", "hours"}

# "半小时""两个小时""四十五分钟"这类口语时长
_CN_CHARS = "零一二两三四五六七八九十半"
_CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_DURATION_RE = re.compile(rf"([{_CN_CHARS}]+)\s*(?:个)?\s*(小时|分钟|分)")


def _parse_cn_number(chunk: str) -> float | None:
    """把「半」「三」「十二」「四十五」转成数字。认不出就 None。"""
    chunk = chunk.strip()
    if not chunk:
        return None
    if chunk == "半":
        return 0.5
    if "十" in chunk:
        tens_text, _, ones_text = chunk.partition("十")
        tens = 1 if not tens_text else _CN_DIGITS.get(tens_text)
        ones = 0 if not ones_text else _CN_DIGITS.get(ones_text)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(chunk) == 1:
        return _CN_DIGITS.get(chunk)
    return None


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def normalize_category(value: Any) -> str:
    """把任意分类名收敛到五分类之一，猜不到就算「杂事」。"""
    text = str(value or "").strip()
    if text in CATEGORIES:
        return text
    for alias, category in _CATEGORY_ALIASES.items():
        if alias in text:
            return category
    return "杂事"


def infer_category(activity: Any, fallback: Any = None) -> str:
    """先用活动里的关键词判分类，判不出来再用模型给的分类。

    为什么必须结合活动词：模型经常把"跑步"归到娱乐或杂事，
    而"运动"要算正向投入，归错会直接影响语气判断。
    """
    text = str(activity or "")
    best_category: str | None = None
    best_length = 0
    for category, words in _CATEGORY_KEYWORDS.items():
        for word in words:
            if word in text and len(word) > best_length:
                best_category, best_length = category, len(word)
    if best_category is not None:
        return best_category
    return normalize_category(fallback)


def normalize_slot(value: Any) -> str | None:
    """把「下午」「14:00-18:00」「afternoon」之类统一成七时段之一。"""
    text = str(value or "").strip()
    if not text:
        return None
    for slot in SLOTS:
        if slot in text:
            return slot
    match = re.search(r"(\d{1,2})\s*[:：]", text)
    if match:
        hour = int(match.group(1))
        for slot, (start, end) in SLOT_RANGES.items():
            if start <= hour < end or (slot == "晚上" and hour == 24):
                return slot
        return "深夜"
    return None


def parse_minutes(value: Any) -> int | None:
    """解析时长。无法确定时一律返回 None —— 绝不猜。

    接受的输入：180 / 180.0 / "180" / "3小时" / "3 h" / "45分钟"。
    0、负数、乱码、空值 -> None。
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _clamp_minutes(int(round(value)))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None

        match = _MINUTES_RE.search(text)
        if match:
            number = float(match.group(1))
            unit = (match.group(2) or "").lower()
            if unit in _HOUR_UNITS:
                number *= 60
            return _clamp_minutes(int(round(number)))

        # 阿拉伯数字没命中时再试中文口语（半小时 / 两个小时 / 四十五分钟）
        cn_match = _CN_DURATION_RE.search(text.replace(" ", ""))
        if not cn_match:
            return None
        number = _parse_cn_number(cn_match.group(1))
        if number is None:
            return None
        if cn_match.group(2) == "小时":
            number *= 60
        return _clamp_minutes(int(round(number)))
    return None


def _clamp_minutes(minutes: int) -> int | None:
    if minutes <= 0:
        return None
    return min(minutes, MAX_MINUTES)


def normalize_segment(raw: Any, *, source: str = "self") -> dict | None:
    """单条活动记录。没有具体活动内容的一律丢弃。

    分类的优先级：**用户确认过 > 活动关键词 > 模型给的分类**。
    用户明确改过的分类不能被"B站""图书馆"这类关键词再翻回去。
    """
    if isinstance(raw, str):
        raw = {"activity": raw}
    if not isinstance(raw, dict):
        return None

    activity = str(
        raw.get("activity") or raw.get("content") or raw.get("text") or ""
    ).strip()
    if not activity:
        return None

    confirmed = bool(raw.get("confirmed"))
    if confirmed:
        category = normalize_category(raw.get("category"))
    else:
        category = infer_category(activity, raw.get("category"))

    return {
        "id": str(raw.get("id") or _new_id()),
        "category": category,
        "activity": activity[:120],
        "minutes": parse_minutes(raw.get("minutes")),
        "slot": normalize_slot(raw.get("slot")),
        "source": normalize_source(raw.get("source") or source),
        "confirmed": confirmed,
        "edits": normalize_edits(raw.get("edits")),
        # 用户盖的章：只影响小票上"这件事对用户的分量"，不改时长
        "weight": str(raw.get("weight") or "") if raw.get("weight") in WEIGHTS else "",
        "weight_note": str(raw.get("weight_note") or "").strip()[:120],
    }


def normalize_segments(raw_list: Any, *, source: str = "self") -> list[dict]:
    if isinstance(raw_list, dict):
        raw_list = raw_list.get("segments") or []
    if not isinstance(raw_list, (list, tuple)):
        return []
    segments: list[dict] = []
    for item in raw_list:
        segment = normalize_segment(item, source=source)
        if segment is not None:
            segments.append(segment)
    return segments


def normalize_question(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    text = str(raw.get("question") or "").strip()
    if not text:
        return None
    anchor = normalize_slot(raw.get("anchor")) or str(raw.get("anchor") or "").strip() or None
    return {
        "id": str(raw.get("id") or _new_id()),
        "question": text[:160],
        "anchor": anchor,
        "answer": str(raw.get("answer") or "").strip(),
        "answered": bool(raw.get("answered")),
        # 回填时用它去重：detail:<segment_id> / slot:下午 / open:today
        "target_key": str(raw.get("target_key") or ""),
        # 可以直接点选的答案（如"约 1 小时""下午"），没有就是空列表
        "options": [str(item) for item in (raw.get("options") or []) if item][:6],
    }


def normalize_questions(raw_list: Any) -> list[dict]:
    if isinstance(raw_list, dict):
        raw_list = raw_list.get("questions") or []
    if not isinstance(raw_list, (list, tuple)):
        return []
    questions: list[dict] = []
    for item in raw_list:
        question = normalize_question(item)
        if question is not None:
            questions.append(question)
    return questions


# 处方如果是一个整句（"25 分钟，把线代第三章第二问收个尾"），
# 只认句首那个时长，避免把"第三章的 3 道题"里的 3 当成分钟。
_LEADING_DURATION_RE = re.compile(
    r"^\s*(?:约|大概|只要|花)?\s*([0-9]+(?:\.[0-9]+)?|[零一二两三四五六七八九十半]+)\s*"
    r"(?:个)?\s*(分钟|分|小时|h|min)\s*[，,、。:：]?\s*",
    re.I,
)


def _prescription_from_text(text: str) -> dict:
    raw = str(text or "").strip()
    minutes = None
    action = raw

    match = _LEADING_DURATION_RE.match(raw)
    if match:
        token = match.group(1)
        try:
            number = _parse_cn_number(token) if token[0] in _CN_CHARS else float(token)
        except ValueError:
            number = None
        if number is not None:
            if match.group(2) == "小时":
                number *= 60
            minutes = _clamp_minutes(int(round(number)))
        action = raw[match.end() :].strip() or raw

    return {
        "action": action[:160],
        "duration_minutes": minutes,
        "reason": "",
        "tip": "",
        "done": False,
    }


def normalize_prescription(raw: Any) -> dict:
    """处方：一件事 + 动作 + 时长 + 理由 + 一句时间安排建议。

    同时兼容队友模板里的平铺写法 ``{"处方": "25 分钟，把线代……"}``。
    """
    if isinstance(raw, str):
        return _prescription_from_text(raw)

    raw = raw if isinstance(raw, dict) else {}
    action = str(raw.get("action") or raw.get("task") or "").strip()

    if not action and isinstance(raw.get("处方"), str):
        return _prescription_from_text(raw["处方"])

    reason = str(raw.get("reason") or raw.get("why") or "").strip()
    tip = str(raw.get("tip") or raw.get("建议") or "").strip()
    minutes = parse_minutes(raw.get("duration_minutes") or raw.get("minutes"))
    return {
        "action": action[:160],
        "duration_minutes": minutes,
        "reason": reason[:200],
        "tip": tip[:160],
        "done": bool(raw.get("done")),
    }


def new_day(date_str: str, raw_text: str = "") -> dict:
    """一天的空白骨架。字段固定，UI 可以放心直接取用。"""
    return {
        "date": date_str,
        "raw_text": str(raw_text or "").strip(),
        "day_summary": "",
        "segments": [],
        "testimony": "",
        "cited_facts": [],
        "prescription": {
            "action": "",
            "duration_minutes": None,
            "reason": "",
            "tip": "",
            "done": False,
        },
        "level": 3,
        "feel_level": None,
        "tone_key": "level_3",
        "tone_mode": "auto",
        "tone_reason": "",
        "questions": [],
        "asked_anchors": [],
        "chat": [],
        "carry_note": "",
        "want_prescription": True,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }


def normalize_turn(raw: Any) -> dict | None:
    """聊天记录里的一条。只保留渲染需要的东西。"""
    if not isinstance(raw, dict):
        return None
    role = str(raw.get("role") or "")
    if role not in ("user", "assistant"):
        return None
    return {
        "role": role,
        "text": str(raw.get("text") or "")[:2000],
        "kind": str(raw.get("kind") or "message")[:20],
        "question_ids": [
            str(item) for item in (raw.get("question_ids") or []) if item
        ][:4],
    }


def normalize_day(raw: Any, date_str: str) -> dict:
    """读盘时修复缺字段 / 类型错乱的旧数据。"""
    raw = raw if isinstance(raw, dict) else {}
    day = new_day(date_str, str(raw.get("raw_text") or ""))
    day["day_summary"] = str(raw.get("day_summary") or "")
    day["segments"] = normalize_segments(raw.get("segments"))
    day["testimony"] = str(raw.get("testimony") or "")
    day["cited_facts"] = [
        str(item) for item in (raw.get("cited_facts") or []) if item
    ][:20]
    day["prescription"] = normalize_prescription(raw.get("prescription"))
    day["level"] = normalize_level(raw.get("level"))

    raw_feel = raw.get("feel_level")
    day["feel_level"] = (
        int(raw_feel)
        if isinstance(raw_feel, int) and not isinstance(raw_feel, bool) and 1 <= raw_feel <= 5
        else None
    )

    day["tone_key"] = str(raw.get("tone_key") or f"level_{day['level']}")
    day["tone_mode"] = str(raw.get("tone_mode") or "auto")[:20]
    day["tone_reason"] = str(raw.get("tone_reason") or "")[:120]
    day["questions"] = normalize_questions(raw.get("questions"))
    asked = raw.get("asked_anchors")
    day["asked_anchors"] = [str(a) for a in asked if a] if isinstance(asked, list) else []
    day["carry_note"] = str(raw.get("carry_note") or "")[:300]
    day["want_prescription"] = bool(raw.get("want_prescription", True))
    day["created_at"] = str(raw.get("created_at") or day["created_at"])
    day["updated_at"] = str(raw.get("updated_at") or day["updated_at"])

    # 聊天记录：老数据没有 chat 字段，按「原话 → 结论」补一条最简单的对话
    raw_chat = raw.get("chat")
    if isinstance(raw_chat, list):
        for item in raw_chat:
            turn = normalize_turn(item)
            if turn is not None:
                day["chat"].append(turn)
    if not day["chat"] and day["raw_text"]:
        day["chat"].append(
            {"role": "user", "text": day["raw_text"], "kind": "opening", "question_ids": []}
        )
        if day["testimony"]:
            day["chat"].append(
                {"role": "assistant", "text": "", "kind": "final", "question_ids": []}
            )
    return day


def normalize_level(value: Any) -> int:
    try:
        level = int(value)
    except (TypeError, ValueError):
        return 3
    return min(5, max(1, level))


def normalize_ddl(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title") or "").strip()
    due = str(raw.get("due") or "").strip()
    if not title or not due:
        return None
    return {
        "id": str(raw.get("id") or _new_id()),
        "title": title[:120],
        "course": str(raw.get("course") or "").strip()[:60],
        "due": due,
        "created_at": str(raw.get("created_at") or now_iso()),
    }


def empty_doc() -> dict:
    return {"version": 1, "days": {}, "ddls": [], "settings": {}}


def normalize_doc(raw: Any) -> dict:
    """整个 data.json 的结构校验与修复。"""
    raw = raw if isinstance(raw, dict) else {}
    doc = empty_doc()

    days = raw.get("days")
    if isinstance(days, dict):
        for date_str, day_raw in days.items():
            if isinstance(date_str, str) and len(date_str) == 10:
                doc["days"][date_str] = normalize_day(day_raw, date_str)

    ddls = raw.get("ddls")
    if isinstance(ddls, list):
        for item in ddls:
            ddl = normalize_ddl(item)
            if ddl is not None:
                doc["ddls"].append(ddl)

    settings = raw.get("settings")
    if isinstance(settings, dict):
        doc["settings"] = settings

    return doc
