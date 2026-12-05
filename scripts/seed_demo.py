"""生成一份 7 天的演示数据，方便不花 token 预览界面。

用法（在项目根目录）：
    python scripts/seed_demo.py            # 写入 data.json
    python scripts/seed_demo.py --dry-run  # 只看会写什么

注意：会覆盖同一天的已有记录。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import models  # noqa: E402

DEMO = [
    # (相对今天的天数, 原话, 条目, 证词, 处方, 等级, 是否完成)
    (
        -6,
        "上午上课，下午在图书馆写了两小时作业，晚上和室友打了一晚上游戏",
        [
            ("学习", "上课", 180, "上午"),
            ("学习", "图书馆写作业", 120, "下午"),
            ("娱乐", "和室友打游戏", 240, "晚上"),
        ],
        "你今天上午上了课，下午在图书馆坐了整整两个小时，把作业推出了实质进度。晚上和室友打游戏，也是真实的休息——不是把一天过没了，是过了三种不同的时间。",
        ("打开作业文档，把剩下的两道题写完", 40, "写作业的惯性今天已经建立，明天趁热收尾最省力。"),
        3,
        True,
    ),
    (
        -5,
        "一整天都在刷手机，晚上才发现作业没动",
        [
            ("娱乐", "刷手机", 300, "下午"),
            ("杂事", "发呆", None, "晚上"),
        ],
        "你今天大部分时间都在刷手机，晚上才意识到作业没动。这不是道德问题，是你的注意力被投喂了一整天。至少你现在愿意把它记下来——这本身就是一个动作。",
        ("关掉手机，打开作业文档写下第一行标题", 15, "先打破静止，15 分钟只做开头。"),
        5,
        False,
    ),
    (
        -4,
        "睡到中午，下午去社团开了个会，晚上复习了一小时线代",
        [
            ("睡眠", "睡到中午", None, "上午"),
            ("社交", "社团开会", 120, "下午"),
            ("学习", "复习线代", 60, "晚上"),
        ],
        "你今天睡到了中午，下午在社团里把该开的会开了，晚上还复习了一小时线代。三件事都在推进，只是它们不在同一个时钟上。",
        ("把线代第三章的错题重做一遍", 50, "今天只复习了一小时，明天先把漏洞补上。"),
        3,
        True,
    ),
    (
        -3,
        "跑了三公里，洗了衣服，晚上看了一集剧",
        [
            ("杂事", "洗衣服", None, "下午"),
            ("社交", "跑步", None, "傍晚"),
            ("娱乐", "看剧", 45, "晚上"),
        ],
        "你今天跑了三公里，把衣服洗了，晚上看了一集剧。身体和房间都被照顾到了——这些事情平时最容易被算成「没做什么」。",
        ("把下周要交的 essay 大纲列出来", 35, "生活已经理顺了，明天轮到正事。"),
        2,
        False,
    ),
    (
        -2,
        "上午上课，中午吃饭，下午睡了三小时，晚上赶 DDL 赶到两点",
        [
            ("学习", "上课", 180, "上午"),
            ("杂事", "吃饭", 45, "中午"),
            ("睡眠", "午睡", 180, "下午"),
            ("学习", "赶 DDL", None, "深夜"),
        ],
        "你今天上午上了课，下午睡了三小时，晚上一路把 DDL 赶到了凌晨两点。你确实把事情做完了，只是用睡眠换的。",
        ("今晚 23:30 前关灯，不碰任何屏幕", 30, "连着两天用睡眠换进度，明天先补觉。"),
        4,
        True,
    ),
    (
        -1,
        "和同学讨论了一下午的 group project，晚上复习",
        [
            ("社交", "讨论 group project", 240, "下午"),
            ("学习", "复习", None, "晚上"),
        ],
        "你今天下午和同学讨论了四个小时的 group project，晚上又复习了。协作和自习都占上了，这一天是满的。",
        ("把讨论结论整理成一页文档发群里", 25, "讨论的成果不落地，明天就散了。"),
        3,
        False,
    ),
    (
        0,
        "上午上了两节课，中午吃饭，下午在图书馆写作业，晚上刷手机",
        [
            ("学习", "上课", 180, "上午"),
            ("杂事", "吃饭", 40, "中午"),
            ("学习", "图书馆写作业", 120, "下午"),
            ("娱乐", "刷手机", None, "晚上"),
        ],
        "你今天上了两节课，下午在图书馆把作业写了两小时，晚上用刷手机收尾。学习和休息都到位了，只是晚上那段时间没有名字。",
        ("打开线代作业第 3 章，做完前 5 题", 45, "今天的作业状态不错，明天先把这一件事做完再谈其他。"),
        3,
        False,
    ),
]


def build_doc(today: dt.date) -> dict:
    doc = models.empty_doc()
    for offset, raw_text, segments, testimony, prescription, level, done in DEMO:
        date_str = (today + dt.timedelta(days=offset)).isoformat()
        day = models.new_day(date_str, raw_text)
        day["segments"] = models.normalize_segments(
            [
                {
                    "category": category,
                    "activity": activity,
                    "minutes": minutes,
                    "slot": slot,
                }
                for category, activity, minutes, slot in segments
            ]
        )
        day["day_summary"] = raw_text[:20]
        day["testimony"] = testimony
        day["prescription"] = models.normalize_prescription(
            {
                "action": prescription[0],
                "duration_minutes": prescription[1],
                "reason": prescription[2],
                "done": done,
            }
        )
        day["level"] = level
        doc["days"][date_str] = models.normalize_day(day, date_str)

    doc["ddls"] = [
        models.normalize_ddl(
            {
                "title": "社会学导论 essay 初稿",
                "course": "SOCI 1001",
                "due": f"{(today + dt.timedelta(days=2)).isoformat()}T23:59",
            }
        ),
        models.normalize_ddl(
            {
                "title": "线性代数作业第 3 章",
                "course": "MAT 1010",
                "due": f"{(today + dt.timedelta(days=5)).isoformat()}T12:00",
            }
        ),
    ]
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description="写入演示数据")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    parser.add_argument("--path", default=None, help="目标 json 路径，默认项目根目录 data.json")
    args = parser.parse_args()

    doc = build_doc(dt.date.today())
    target = Path(args.path) if args.path else Path(__file__).resolve().parent.parent / "data.json"

    text = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.dry_run:
        print(text)
        return

    target.write_text(text, encoding="utf-8")
    print(f"已写入 {target}（{len(doc['days'])} 天记录，{len(doc['ddls'])} 条 DDL）")


if __name__ == "__main__":
    main()
