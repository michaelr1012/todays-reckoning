"""本地 JSON 持久化（纯 Streamlit 环境，不接数据库）。

设计要点：
1. 单文件 ``data.json``，结构见 ``models.empty_doc``。
2. 写入走「临时文件 + os.replace」的原子替换，中途崩掉不会写坏原文件。
3. 每次 ``streamlit run`` 的脚本运行会新建一个 ``JsonStore``，读一次盘并缓存在
   实例里；多标签页各自读写同一个文件，MVP 足够用。
   （真正的多进程并发需要文件锁或数据库，留给第二版迁移。）
4. 文件损坏时自动备份成 ``data.json.corrupt-时间戳``，不让用户数据直接消失。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from core import models


class JsonStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._cache: dict | None = None
        self.last_error: str | None = None

    # —————————————————— 底层读写 ——————————————————

    def _refreshed_doc(self) -> dict:
        with self._lock:
            if self._cache is None:
                self._cache = self._read()
            return self._cache

    def preload(self) -> None:
        """提前读一次盘，让 ``last_error`` 在页面顶部就能显示。"""
        self._refreshed_doc()

    def _read(self) -> dict:
        if not self.path.exists():
            return models.empty_doc()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as exc:
            backup = self.path.with_name(f"{self.path.name}.corrupt-{models.stamp()}")
            try:
                self.path.replace(backup)
            except OSError:
                pass
            self.last_error = f"数据文件读取失败，已备份为 {backup.name}：{exc}"
            return models.empty_doc()

        doc = models.normalize_doc(raw)
        if not isinstance(raw, dict):
            self.last_error = "数据文件结构异常，已按空数据启动。"
        return doc

    def _write(self, doc: dict) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle, tmp_name = tempfile.mkstemp(
                dir=str(self.path.parent), prefix=".data-", suffix=".tmp"
            )
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=2)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp_name, self.path)
                self._cache = doc
            finally:
                if os.path.exists(tmp_name):
                    try:
                        os.remove(tmp_name)
                    except OSError:
                        pass

    def _snapshot(self) -> dict:
        """返回可安全修改的副本（避免调用方改坏缓存）。"""
        return json.loads(json.dumps(self._refreshed_doc(), ensure_ascii=False))

    # —————————————————— 每日记录 ——————————————————

    def get_day(self, date_str: str) -> dict | None:
        raw = self._refreshed_doc()["days"].get(date_str)
        if raw is None:
            return None
        return models.normalize_day(raw, date_str)

    def save_day(self, day: dict) -> dict:
        date_str = str(day.get("date") or "").strip()
        if len(date_str) != 10:
            raise ValueError(f"日期格式必须是 YYYY-MM-DD，收到：{date_str!r}")
        cleaned = models.normalize_day(day, date_str)
        cleaned["updated_at"] = models.now_iso()
        cleaned["created_at"] = day.get("created_at") or cleaned["created_at"]
        doc = self._snapshot()
        doc["days"][date_str] = cleaned
        self._write(doc)
        return cleaned

    def delete_day(self, date_str: str) -> None:
        doc = self._snapshot()
        if doc["days"].pop(date_str, None) is not None:
            self._write(doc)

    def all_days(self) -> dict[str, dict]:
        return {date: models.normalize_day(day, date) for date, day in self._refreshed_doc()["days"].items()}

    def window(self, days: int, today: dt.date | None = None) -> list[dict | None]:
        """最近 N 天（含今天），按时间升序；没记录的那天是 None。"""
        end = today or dt.date.today()
        return [
            self.get_day((end - dt.timedelta(days=offset)).isoformat())
            for offset in range(days - 1, -1, -1)
        ]

    def previous_carry_note(self, before_date: str) -> dict | None:
        """最近一次留下的「下次从哪接」纸条（严格早于 before_date）。"""
        candidates = [
            (date_str, day.get("carry_note") or "")
            for date_str, day in self._refreshed_doc()["days"].items()
            if date_str < before_date and str(day.get("carry_note") or "").strip()
        ]
        if not candidates:
            return None
        date_str, note = max(candidates, key=lambda pair: pair[0])
        return {"date": date_str, "note": note}

    # —————————————————— DDL ——————————————————

    def ddls(self) -> list[dict]:
        return [dict(item) for item in self._refreshed_doc()["ddls"]]

    def add_ddl(self, title: str, due: str, course: str = "") -> dict:
        ddl = models.normalize_ddl({"title": title, "due": due, "course": course})
        if ddl is None:
            raise ValueError("DDL 需要标题和截止时间。")
        doc = self._snapshot()
        doc["ddls"].append(ddl)
        self._write(doc)
        return ddl

    def delete_ddl(self, ddl_id: str) -> None:
        doc = self._snapshot()
        before = len(doc["ddls"])
        doc["ddls"] = [item for item in doc["ddls"] if item.get("id") != ddl_id]
        if len(doc["ddls"]) != before:
            self._write(doc)

    # —————————————————— 维护 ——————————————————

    def clear_all(self) -> None:
        self._write(models.empty_doc())

    def settings(self) -> dict[str, Any]:
        return dict(self._refreshed_doc()["settings"])
