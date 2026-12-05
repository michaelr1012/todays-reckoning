"""生成两份演示样例：同一笔账「改之前 / 改之后」。

不调用任何接口，纯本地构造，目的是把界面要吃的数据结构钉死。
用法：python scripts/make_samples.py
输出：docs/samples/before.json / after.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import models  # noqa: E402

DATE = "2026-12-04"
OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "samples"


def _base() -> dict:
    day = models.new_day(DATE, "下午在 B 站看视频，晚上刷手机")
    day["feel_level"] = None
    day["want_prescription"] = True
    day["chat"] = [
        {"role": "user", "text": "下午在 B 站看视频，晚上刷手机", "kind": "opening", "question_ids": []},
        {
            "role": "assistant",
            "text": "嗯，先把这两段记下来。B 站那段能再具体一点吗？",
            "kind": "probe",
            "question_ids": ["q1"],
        },
        {"role": "user", "text": "看的是线代课，大概 50 分钟", "kind": "answer", "question_ids": ["q1"]},
        {"role": "assistant", "text": "", "kind": "final", "question_ids": []},
    ]
    day["questions"] = [
        {
            "id": "q1",
            "question": "B 站那段大概在做什么？",
            "anchor": "B站看视频",
            "answer": "看的是线代课，大概 50 分钟",
            "answered": True,
            "target_key": "detail:f1",
            "options": [],
        }
    ]
    day["asked_anchors"] = ["detail:f1"]
    return day


def make_before() -> dict:
    """改之前：AI 把整段 70 分钟都记成娱乐。"""
    day = _base()
    day["segments"] = models.normalize_segments(
        [
            {"id": "f1", "category": "娱乐", "activity": "B站看视频", "minutes": 70, "slot": "下午"},
        ]
    )
    day["testimony"] = "你今天在 B 站待了整整 70 分钟。"
    day["cited_facts"] = ["f1"]
    day["tone_key"] = "level_3"
    day["tone_mode"] = "auto"
    day["tone_reason"] = "按今天的记录判断。"
    day["prescription"] = models.normalize_prescription(
        {
            "action": "打开线代作业第 3 章，做完前 5 题",
            "duration_minutes": 20,
            "reason": "今天只看了课没动笔，先接上题目。",
            "tip": "明天午饭后先做，那会儿你最坐得住。",
        }
    )
    return day


def make_after() -> dict:
    """改之后：B 站 70 分钟拆成「学习 50 + 待确认 20」，总数不变。"""
    day = _base()
    day["segments"] = models.normalize_segments(
        [
            {
                "id": "f1a",
                "category": "学习",
                "activity": "B站看线代课程",
                "minutes": 50,
                "slot": "下午",
                "source": "user_edit",
                "confirmed": True,
            },
            {
                "id": "f1b",
                "category": "待确认",
                "activity": "B站看视频（用途待确认）",
                "minutes": 20,
                "slot": "下午",
                "source": "user_edit",
                "confirmed": True,
            },
        ]
    )
    day["testimony"] = "你今天在 B 站看了 50 分钟线代课程，剩下 20 分钟还没对上用途。"
    day["cited_facts"] = ["f1a", "f1b"]
    day["tone_key"] = "level_2"
    day["tone_mode"] = "auto"
    day["tone_reason"] = "按今天的记录判断。"
    day["prescription"] = models.normalize_prescription(
        {
            "action": "把线代第三章的例题过一遍",
            "duration_minutes": 15,
            "reason": "课已经看了一半，趁记忆还在做两道题。",
            "tip": "明天早上第一件事，先翻到例题那一页。",
        }
    )
    return day


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, day in (("before", make_before()), ("after", make_after())):
        path = OUT_DIR / f"{name}.json"
        path.write_text(
            json.dumps(models.normalize_day(day, DATE), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        minutes = sum(segment.get("minutes") or 0 for segment in day["segments"])
        print(f"{path.name}: {len(day['segments'])} 条事实，总时长 {minutes} 分钟")


if __name__ == "__main__":
    main()
