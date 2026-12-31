# -*- coding: utf-8 -*-
"""宠物：靠用灵动岛的其他功能喂养，不喂会变蔫（不会消失），喂够了会进化。

持久化：data/pet.json（data/ 不进仓库），和待办一样用「临时文件 + os.replace」原子写。
饱食度是纯函数：只由 fed_at 和当前时间决定，不靠定时器写盘，进程随时被杀都不会算错。
"""
from __future__ import annotations

import json
import math
import os
import time
from datetime import date

from PySide6 import QtCore

from wisland.core.config import DATA_DIR

STORE_PATH = DATA_DIR / "pet.json"
NAME = "小岛"
DECAY_PER_HOUR = 2.5        # 饱食度每小时掉多少（约 40 小时从满到空）
FEED_GAIN = 40.0            # 每次喂食涨多少：喂一次必定脱离变蔫
WILT_BELOW = 30.0           # 低于它算变蔫
DAILY_CAP = 20              # 每天最多涨多少经验，防止挂机刷
STAGE_XP = (0, 15, 45)      # 各阶段的起始经验
STAGE_NAMES = ("幼年", "少年", "成年")
LOG_MAX = 5                 # 喂食记录留几条
SRC_NAMES = {
    "todo": "完成待办",
    "translate": "翻译",
    "favorite": "收藏仓库",
    "block": "屏蔽作者",
    "stay": "岛上停留",
}


def stage_of(xp: int) -> int:
    """经验 → 阶段下标。经验只增不减，所以阶段单向不退回。"""
    return sum(1 for t in STAGE_XP[1:] if xp >= t)


def decayed(satiety: float, fed_at: float, now: float) -> float:
    """按上次结算到现在过了多久，把饱食度衰减掉（不低于 0）。"""
    hours = max(0.0, (now - fed_at) / 3600.0)
    return max(0.0, satiety - hours * DECAY_PER_HOUR)


def _day(now: float) -> str:
    return date.fromtimestamp(now).isoformat()


def _clean_log(raw) -> list[dict]:
    """喂食记录只留 src 和时间戳都是好值的条目，其余丢掉。"""
    if not isinstance(raw, list):
        return []
    out = []
    for x in raw:
        if not isinstance(x, dict) or not x.get("src"):
            continue
        try:
            at = float(x.get("at"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(at):
            continue
        try:
            time.localtime(at)          # 页面会直接交给 time.localtime，超出平台范围的先丢掉
        except (OSError, OverflowError, ValueError):
            continue
        out.append({"src": str(x["src"]), "at": at})
    return out[:LOG_MAX]


class PetService(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._d: dict = {}
        self._load()

    # ---------- 查询 ----------
    def snapshot(self, now: float | None = None) -> dict:
        """当前状态（已按 now 结算衰减）。界面只读这个，不直接读 _d。"""
        now = time.time() if now is None else now
        d = self._d
        stage = stage_of(d["xp"])
        satiety = decayed(d["satiety"], d["fed_at"], now)
        return {
            "name": d["name"],
            "stage": stage,
            "stage_name": STAGE_NAMES[stage],
            "xp": d["xp"],
            "xp_today": d["xp_today"] if d["day"] == _day(now) else 0,
            "from_xp": STAGE_XP[stage],
            "next_xp": next((t for t in STAGE_XP if t > d["xp"]), None),
            "satiety": satiety,
            "wilted": satiety < WILT_BELOW,
            "log": list(d["log"]),
        }

    # ---------- 喂食 ----------
    def feed(self, src: str, now: float | None = None) -> bool:
        """喂一次。返回是否真的涨了经验：今天到上限后不再涨，但饱食度照常恢复。"""
        now = time.time() if now is None else now
        d = self._d
        d["satiety"] = min(100.0, decayed(d["satiety"], d["fed_at"], now) + FEED_GAIN)
        d["fed_at"] = now
        if d["day"] != _day(now):
            d["day"], d["xp_today"] = _day(now), 0
        grew = d["xp_today"] < DAILY_CAP
        if grew:
            d["xp"] += 1
            d["xp_today"] += 1
        d["log"] = ([{"src": src, "at": now}] + d["log"])[:LOG_MAX]
        self._save()
        self.changed.emit()
        return grew

    # ---------- 持久化 ----------
    def _load(self):
        now = time.time()
        self._d = {"name": NAME, "xp": 0, "xp_today": 0, "day": "",
                   "satiety": 100.0, "fed_at": now, "born": now, "log": []}
        try:
            raw = json.loads(STORE_PATH.read_text(encoding="utf-8"))
            d = raw if isinstance(raw, dict) else {}
            filled = {
                "xp": max(0, int(d.get("xp") or 0)),
                "xp_today": max(0, int(d.get("xp_today") or 0)),
                "day": str(d.get("day") or ""),
                "satiety": min(100.0, max(0.0, float(d.get("satiety", 100.0) or 0.0))),
                "fed_at": float(d.get("fed_at") or now),
                "born": float(d.get("born") or now),
                # at 必须是数值：页面会直接喂给 time.localtime，坏值在这里就丢掉
                "log": _clean_log(d.get("log")),
            }
            self._d.update(filled)
        except Exception:  # noqa: BLE001  坏文件 / 坏字段都不该让启动崩掉
            pass

    def _save(self):
        try:
            tmp = STORE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, STORE_PATH)
        except Exception:  # noqa: BLE001
            pass
