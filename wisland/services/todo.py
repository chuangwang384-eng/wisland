# -*- coding: utf-8 -*-
"""待办清单：今日要做什么。

持久化：data/todos.json（已在 .gitignore 里，不进仓库）。
离线优先、不依赖任何外部服务，和剪贴板服务一样用「临时文件 + os.replace」原子写。
条目 item: {id, title, done, created, done_at}

未完成待办的顺序以清单里的排列为准（拖拽会重排并存盘）；
已完成待办按完成时间倒序排在后面。
"""
from __future__ import annotations

import json
import os
import time

from PySide6 import QtCore

from wisland.core.config import DATA_DIR

STORE_PATH = DATA_DIR / "todos.json"
TITLE_MAX = 200


class TodoService(QtCore.QObject):
    changed = QtCore.Signal()
    completed = QtCore.Signal()      # 勾掉一条待办的那一刻（取消勾选、删除都不发）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[dict] = []
        self._next_id = 1
        self._load()

    # ---------- 查询 ----------
    def items(self) -> list[dict]:
        """未完成在前（按清单顺序 = 拖拽后的顺序），已完成后置（按完成时间倒序）。"""
        undone = [i for i in self._items if not i["done"]]
        done = sorted((i for i in self._items if i["done"]), key=lambda i: i["done_at"] or 0, reverse=True)
        return undone + done

    def undone_count(self) -> int:
        return sum(1 for i in self._items if not i["done"])

    # ---------- 增删改 ----------
    def add(self, title: str) -> bool:
        t = " ".join(str(title or "").split())
        if not t:
            return False
        self._items.append({"id": self._next_id, "title": t[:TITLE_MAX], "done": False,
                            "created": time.time(), "done_at": None})
        self._next_id += 1
        self._save()
        return True

    def toggle(self, id: int):
        for it in self._items:
            if it["id"] == id:
                it["done"] = not it["done"]
                it["done_at"] = time.time() if it["done"] else None
                self._save()
                if it["done"]:
                    self.completed.emit()
                return

    def update_title(self, id: int, title: str) -> bool:
        t = " ".join(str(title or "").split())
        if not t:
            return False
        for it in self._items:
            if it["id"] == id:
                it["title"] = t[:TITLE_MAX]
                self._save()
                return True
        return False

    def reorder(self, ids: list[int]):
        """按给定顺序重排未完成待办（拖拽用）。已完成的不受影响。"""
        undone = {i["id"]: i for i in self._items if not i["done"]}
        order = [undone[i] for i in ids if i in undone]
        rest = [i for i in self._items if i["id"] not in {x["id"] for x in order}]
        new = order + rest
        if [i["id"] for i in new] != [i["id"] for i in self._items]:
            self._items = new
            self._save()

    def remove(self, id: int):
        n = len(self._items)
        self._items = [i for i in self._items if i["id"] != id]
        if len(self._items) != n:
            self._save()

    def clear_done(self):
        n = len(self._items)
        self._items = [i for i in self._items if not i["done"]]
        if len(self._items) != n:
            self._save()

    # ---------- 持久化 ----------
    def _load(self):
        try:
            data = json.loads(STORE_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return
        if not isinstance(data, dict):        # 手改坏了的文件不该让启动崩掉
            return
        items = []
        for d in data.get("items", []):
            if not isinstance(d, dict):        # 手改坏了的条目直接跳过
                continue
            title = " ".join(str(d.get("title") or "").split())
            if not title:
                continue
            items.append({"id": int(d.get("id") or 0), "title": title[:TITLE_MAX], "done": bool(d.get("done")),
                          "created": float(d.get("created") or 0), "done_at": d.get("done_at")})
        seen = set()
        for it in items:                     # 保留存盘里的 id（手改文件 / 多开时不会撞号）；坏 id 才重编
            if it["id"] <= 0 or it["id"] in seen:
                it["id"] = self._next_id
            seen.add(it["id"])
            self._next_id = max(self._next_id, it["id"] + 1)
        self._items = items

    def _save(self):
        data = {"items": [{"id": i["id"], "title": i["title"], "done": i["done"],
                           "created": i["created"], "done_at": i["done_at"]} for i in self._items]}
        try:
            tmp = STORE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, STORE_PATH)
        except Exception:  # noqa: BLE001
            pass
        self.changed.emit()
