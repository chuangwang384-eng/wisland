# 宠物功能 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在灵动岛上养一只小宠物：靠用其他功能（完成待办、翻译、收藏、屏蔽、岛上停留）喂养，不喂会变蔫，喂够了会进化。

**Architecture:** 一个 `PetService`（纯逻辑 + `data/pet.json` 原子写）持有全部状态；`PetFace`（收起态已有的发光双眼小形象）加 `stage` / `wilt` 两个属性按阶段换画法；新增 `PetPage` 只读展示；`app.py` 把现成信号接到 `PetService.feed()`。饱食度是 `fed_at` 与当前时间的纯函数，不靠定时器写盘。

**Tech Stack:** Python 3.12、PySide6（QtCore / QtGui / QtWidgets）、pytest。零新依赖。

## Global Constraints

- 规格来源：`docs/pet-design.md`（本轮唯一方案文档）。
- 数值一律照抄规格：衰减 `2.5`/小时、每次喂食 `+40`、变蔫阈值 `< 30`、每日上限 `20`、阶段阈值 `0 / 15 / 45`、喂食记录 `5` 条。
- 平台：Windows。测试只碰纯逻辑与离屏绘制，**不得创建窗口、不得碰真实的 `data/`**（用 `monkeypatch` 换存储路径）。
- 存盘一律「临时文件 + `os.replace`」原子写；坏文件不能让启动崩掉。
- 中文注释，只注释代码表达不了的「为什么」。
- 不新增依赖。CI 只装 `PySide6-Essentials httpx pytest`，跑 `python -m compileall -q wisland run.pyw` 与 `python -m pytest -q`。
- 页面里**不放任何按钮**——喂食只能靠用其他功能。

## 与规格的三处偏离（已确认更省，先看这里）

1. **不新建 `wisland/ui/petart.py`**：三阶段画法直接加进 `wisland/ui/compact.py` 的 `PetFace`（加 `stage` / `wilt` 两个属性），`pages/pet.py` 直接 `from ..compact import PetFace`。`PetFace.paint()` 有 130 多行，另起一个文件只能靠复制或子类重写，都更贵。
2. **`data/pet.json` 多两个字段**：`day`（`YYYY-MM-DD`）和 `xp_today`，用来实现「每天上限 20」。规格的 JSON 示例没写这两个字段，但每日上限必须有「今天已经喂了多少」的落盘。
3. **`snapshot()` 多返回 `from_xp`**：进化进度条按「当前阶段内」算比例（`(xp - from_xp) / (next_xp - from_xp)`），否则跨阶段时进度条会从满格跳回低位。

## 测试里的固定时刻

所有测试用 `NOW = 1_700_000_000.0`（2023-11-15，**过去的**时刻）。原因：新宠物的 `fed_at` 默认是真实当前时间，`decayed()` 遇到 `now < fed_at` 会算 0 小时；用过去的 `NOW` 才能让「全新宠物饱食度 = 100」这类断言稳定成立。

---

## File Structure

| 文件 | 责任 |
| --- | --- |
| `wisland/services/pet.py`（新建） | 宠物状态：衰减、喂食、每日上限、阶段、原子写。零 UI 依赖 |
| `tests/test_pet.py`（新建） | 衰减 / 喂食 / 上限 / 进化 / 坏数据的纯逻辑测试 |
| `wisland/services/todo.py`（改） | 加 `completed` 信号：勾掉一条待办的那一刻 |
| `tests/test_todo.py`（改） | 补 `completed` 只在勾选时发的用例 |
| `wisland/ui/compact.py`（改） | `PetFace` 加 `stage` / `wilt`：三阶段画法 + 变蔫压暗 |
| `tests/test_petart.py`（新建） | 三个阶段 × 是否变蔫的离屏绘制冒烟测试 |
| `wisland/ui/pages/pet.py`（新建） | 宠物页面：大号形象、阶段、两条进度条、最近喂食记录 |
| `tests/test_pet_page.py`（新建） | 页面能建起来、喂食后能刷新的离屏冒烟测试 |
| `wisland/app.py`（改） | 建 `ctx.pet`、注册 `PetPage`、接喂食信号、停留计时、同步胶囊 |

---

### Task 1: PetService 纯逻辑

**Files:**
- Create: `wisland/services/pet.py`
- Test: `tests/test_pet.py`

**Interfaces:**
- Consumes: `wisland.core.config.DATA_DIR`（与 `services/todo.py` 相同）
- Produces:
  - 常量：`STORE_PATH: Path`、`NAME = "小岛"`、`DECAY_PER_HOUR = 2.5`、`FEED_GAIN = 40.0`、`WILT_BELOW = 30.0`、`DAILY_CAP = 20`、`STAGE_XP = (0, 15, 45)`、`STAGE_NAMES = ("幼年", "少年", "成年")`、`LOG_MAX = 5`、`SRC_NAMES: dict[str, str]`
  - `stage_of(xp: int) -> int`
  - `decayed(satiety: float, fed_at: float, now: float) -> float`
  - `class PetService(QtCore.QObject)`：`changed = Signal()`；`snapshot(now: float | None = None) -> dict`（键：`name / stage / stage_name / xp / xp_today / from_xp / next_xp / satiety / wilted / log`）；`feed(src: str, now: float | None = None) -> bool`

- [ ] **Step 1: 写失败的测试**

```python
# -*- coding: utf-8 -*-
"""宠物服务：衰减、喂食、每日上限、进化、坏数据。"""
import json

import pytest

from wisland.services import pet as pet_mod

HOUR = 3600.0
NOW = 1_700_000_000.0          # 过去的固定时刻：测试不依赖真实时间，且不会让新宠物被算掉饱食度


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """把存盘路径指到临时文件，绝不碰真实的 data/pet.json。"""
    path = tmp_path / "pet.json"
    monkeypatch.setattr(pet_mod, "STORE_PATH", path)
    return path


def _write(path, **kw):
    path.write_text(json.dumps(kw, ensure_ascii=False), encoding="utf-8")


def test_new_pet_starts_full_and_young(store):
    s = pet_mod.PetService().snapshot(NOW)
    assert s["satiety"] == 100.0 and s["wilted"] is False
    assert s["stage"] == 0 and s["stage_name"] == "幼年"
    assert s["xp"] == 0 and s["from_xp"] == 0 and s["next_xp"] == 15


def test_satiety_decays_to_zero_in_40_hours(store):
    _write(store, satiety=100.0, fed_at=NOW - 40 * HOUR)
    s = pet_mod.PetService().snapshot(NOW)
    assert s["satiety"] == 0.0 and s["wilted"] is True


@pytest.mark.parametrize("hours, wilted", [(27, False), (29, True)])
def test_wilt_threshold(store, hours, wilted):
    _write(store, satiety=100.0, fed_at=NOW - hours * HOUR)
    assert pet_mod.PetService().snapshot(NOW)["wilted"] is wilted


def test_feed_restores_satiety_and_grows_xp(store):
    _write(store, satiety=0.0, fed_at=NOW - HOUR)
    svc = pet_mod.PetService()
    assert svc.feed("todo", NOW) is True
    s = svc.snapshot(NOW)
    assert s["satiety"] == 40.0 and s["wilted"] is False
    assert s["xp"] == 1 and s["log"][0]["src"] == "todo"


def test_daily_cap_stops_xp_but_still_feeds(store):
    svc = pet_mod.PetService()
    for _ in range(pet_mod.DAILY_CAP):
        assert svc.feed("todo", NOW) is True
    assert svc.feed("todo", NOW) is False, "今天到上限后不该再涨经验"
    s = svc.snapshot(NOW)
    assert s["xp"] == pet_mod.DAILY_CAP and s["satiety"] == 100.0


def test_cap_resets_next_day(store):
    svc = pet_mod.PetService()
    for _ in range(pet_mod.DAILY_CAP):
        svc.feed("todo", NOW)
    assert svc.feed("todo", NOW + 24 * HOUR) is True


@pytest.mark.parametrize("xp, stage, name", [
    (0, 0, "幼年"), (14, 0, "幼年"), (15, 1, "少年"), (44, 1, "少年"), (45, 2, "成年"),
])
def test_stage_of(xp, stage, name):
    assert pet_mod.stage_of(xp) == stage
    assert pet_mod.STAGE_NAMES[pet_mod.stage_of(xp)] == name


def test_log_keeps_five_newest(store):
    svc = pet_mod.PetService()
    for i in range(7):
        svc.feed("todo", NOW + i)
    log = svc.snapshot(NOW + 7)["log"]
    assert len(log) == pet_mod.LOG_MAX
    assert log[0]["at"] == NOW + 6, "最新的排在最前"


def test_corrupt_file_does_not_crash(store):
    store.write_text("{ 不是 JSON", encoding="utf-8")
    assert pet_mod.PetService().snapshot(NOW)["xp"] == 0
    store.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert pet_mod.PetService().snapshot(NOW)["satiety"] == 100.0


def test_save_roundtrip(store):
    svc = pet_mod.PetService()
    svc.feed("translate", NOW)
    assert pet_mod.PetService().snapshot(NOW)["xp"] == 1
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `python -m pytest tests/test_pet.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'wisland.services.pet'`

- [ ] **Step 3: 写实现**

```python
# -*- coding: utf-8 -*-
"""宠物：靠用灵动岛的其他功能喂养，不喂会变蔫（不会消失），喂够了会进化。

持久化：data/pet.json（data/ 不进仓库），和待办一样用「临时文件 + os.replace」原子写。
饱食度是纯函数：只由 fed_at 和当前时间决定，不靠定时器写盘，进程随时被杀都不会算错。
"""
from __future__ import annotations

import json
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
        d = {}
        try:
            raw = json.loads(STORE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                d = raw
        except Exception:  # noqa: BLE001
            pass
        now = time.time()
        self._d = {
            "name": NAME,
            "xp": max(0, int(d.get("xp") or 0)),
            "xp_today": max(0, int(d.get("xp_today") or 0)),
            "day": str(d.get("day") or ""),
            "satiety": min(100.0, max(0.0, float(d.get("satiety", 100.0) or 0.0))),
            "fed_at": float(d.get("fed_at") or now),
            "born": float(d.get("born") or now),
            "log": [x for x in (d.get("log") or [])
                    if isinstance(x, dict) and x.get("src")][:LOG_MAX],
        }

    def _save(self):
        try:
            tmp = STORE_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._d, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, STORE_PATH)
        except Exception:  # noqa: BLE001
            pass
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_pet.py -q`
Expected: PASS（11 passed）

- [ ] **Step 5: 跑全量测试确认没弄坏别的**

Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 6: 提交**

```bash
git add wisland/services/pet.py tests/test_pet.py
git commit -m "新增宠物服务：衰减、喂食、每日上限与三阶段进化"
```

---

### Task 2: TodoService.completed 信号

**Files:**
- Modify: `wisland/services/todo.py`（`class TodoService` 的信号声明，以及 `toggle()`）
- Test: `tests/test_todo.py`

**Interfaces:**
- Consumes: 无
- Produces: `TodoService.completed = QtCore.Signal()` —— **只在勾掉一条待办的那一刻发**，取消勾选、删除、`clear_done()` 都不发

- [ ] **Step 1: 写失败的测试**

在 `tests/test_todo.py` 末尾追加：

```python
def test_completed_fires_only_on_checking(store):
    svc = todo_mod.TodoService()
    svc.add("甲")
    hits = []
    svc.completed.connect(lambda: hits.append(1))
    iid = svc.items()[0]["id"]

    svc.toggle(iid)                 # 勾掉：发一次
    assert len(hits) == 1
    svc.toggle(iid)                 # 取消勾选：不发
    assert len(hits) == 1
    svc.toggle(iid)                 # 再勾一次：再发一次
    assert len(hits) == 2
    svc.remove(iid)                 # 删除：不发
    assert len(hits) == 2
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `python -m pytest tests/test_todo.py::test_completed_fires_only_on_checking -q`
Expected: FAIL —— `AttributeError: 'TodoService' object has no attribute 'completed'`

- [ ] **Step 3: 写实现**

`wisland/services/todo.py` 里，把类声明改成：

```python
class TodoService(QtCore.QObject):
    changed = QtCore.Signal()
    completed = QtCore.Signal()      # 勾掉一条待办的那一刻（取消勾选、删除都不发）
```

把 `toggle()` 改成：

```python
    def toggle(self, id: int):
        for it in self._items:
            if it["id"] == id:
                it["done"] = not it["done"]
                it["done_at"] = time.time() if it["done"] else None
                self._save()
                if it["done"]:
                    self.completed.emit()
                return
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_todo.py -q`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add wisland/services/todo.py tests/test_todo.py
git commit -m "待办服务新增 completed 信号：只在勾掉一条时发"
```

---

### Task 3: 小形象三阶段与变蔫

**Files:**
- Modify: `wisland/ui/compact.py`（`class PetFace`：`__init__`、`_step`、`paint`）
- Test: `tests/test_petart.py`

**Interfaces:**
- Consumes: 无
- Produces: `PetFace.stage: int`（0 幼年 / 1 少年 / 2 成年，默认 1）与 `PetFace.wilt: bool`（默认 False）。`paint()` 签名不变。

**几何约束（收起态 `pet` 视图高度只有 34px，中心 y≈16）：** 成年阶段耳朵尖必须在 y > 0 内，所以 `paint()` 里成年整体下移 `3.0 * s`，耳朵尖放在 `cy - 15.0 * s`。

- [ ] **Step 1: 写失败的测试**

```python
# -*- coding: utf-8 -*-
"""小形象：三个阶段 × 是否变蔫都能画出来（离屏，不开窗口）。"""
import pytest
from PySide6 import QtCore, QtGui, QtWidgets

from wisland.ui.compact import PetFace


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _has_ink(img: QtGui.QImage) -> bool:
    """画完至少有一个非透明像素：证明真的画上去了，而不是空跑一遍。"""
    return any(img.pixelColor(x, y).alpha() > 0
               for x in range(0, img.width(), 2) for y in range(0, img.height(), 2))


@pytest.mark.parametrize("stage", [0, 1, 2])
@pytest.mark.parametrize("wilt", [False, True])
def test_pet_face_paints_every_stage(app, stage, wilt):
    img = QtGui.QImage(200, 60, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.transparent)      # 起始全透明，才能判断有没有画上去
    p = QtGui.QPainter(img)
    face = PetFace()
    face.stage, face.wilt = stage, wilt
    face.paint(p, 100, 30, 1.0, 1.0, QtCore.QPointF(0, 0), False)
    p.end()
    assert _has_ink(img)


def test_stage_defaults_to_teen(app):
    face = PetFace()
    assert face.stage == 1 and face.wilt is False
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `python -m pytest tests/test_petart.py -q`
Expected: FAIL —— `AttributeError: 'PetFace' object has no attribute 'stage'`

- [ ] **Step 3: 写实现**

3a. `PetFace.__init__` 末尾（`self.tilt = 0.0` 那一行之后）加两行：

```python
        self.stage = 1          # 0 幼年 / 1 少年 / 2 成年（由 app 按宠物服务状态设置）
        self.wilt = False       # 饱食度低于阈值：困倦 + 整体压暗
```

3b. `PetFace._step` 里，把这一行：

```python
        self.tired.to(0.55 if (now - self.last_attention > 60 and m == "default") else 0.0)
```

改成：

```python
        self.tired.to(0.85 if self.wilt else (0.55 if (now - self.last_attention > 60 and m == "default") else 0.0))
```

3c. `PetFace.paint` 开头，把这两行：

```python
        b = self._step(look, near, s)
        m = getattr(self, "_m", "default")
```

改成：

```python
        b = self._step(look, near, s)
        m = getattr(self, "_m", "default")
        stage = max(0, min(2, int(self.stage)))
        s = s * (0.8, 1.0, 1.1)[stage]
        if stage == 2:
            cy += 3.0 * s                       # 成年有耳朵：整体下移，别顶出 34px 高的胶囊
        a = a * (0.6 if self.wilt else 1.0)      # 变蔫：整体压暗
```

3d. 同一个 `paint` 里，把这一行：

```python
        base_w, base_h, gap = 11.0 * s, 15.0 * s, 15.0 * s
```

改成：

```python
        base_w, base_h, gap = 11.0 * s, 15.0 * s, 15.0 * s
        if stage == 0:                          # 幼年：眼睛更圆、靠得更近
            base_w, base_h, gap = 11.0 * s, 12.0 * s, 12.0 * s
```

3e. 同一个 `paint` 里，把这一行：

```python
                rad = min(w, r.height()) * 0.42
```

改成：

```python
                rad = min(w, r.height()) * (0.5 if stage == 0 else 0.42)
```

3f. 同一个 `paint` 里，在 `centers = []` 这一行**之前**插入成年耳朵：

```python
        if stage == 2:                          # 成年：一对小尖耳朵
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.text(0.95 * a))
            for side in (-1, 1):
                ex = cx + side * 12.0 * s
                ear = QtGui.QPainterPath()
                ear.moveTo(ex - 4.5 * s, cy - 8.5 * s)
                ear.lineTo(ex, cy - 15.0 * s)
                ear.lineTo(ex + 4.5 * s, cy - 8.5 * s)
                ear.closeSubpath()
                p.drawPath(ear)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_petart.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 6: 提交**

```bash
git add wisland/ui/compact.py tests/test_petart.py
git commit -m "小形象支持三阶段进化与变蔫压暗"
```

---

### Task 4: 宠物页面

**Files:**
- Create: `wisland/ui/pages/pet.py`
- Test: `tests/test_pet_page.py`
- Modify: `wisland/app.py`（import、`ctx.pet = PetService()`、`pages` 列表加一项）

**Interfaces:**
- Consumes:
  - `PetService.snapshot()`、`SRC_NAMES`（Task 1）
  - `PetFace.stage` / `.wilt`（Task 3）
  - `Page` 基类（`wisland/ui/pages/base.py`）：`key / glyph / title / height`、`set_height()`、`on_show()`
  - `wisland/ui/widgets.py`：`Label(text, px, weight, level, wrap)`、`Label.text()`、`hbox`、`vbox`、`painter`
  - `wisland/ui/theme.py`：`W`、`theme.card(a)`、`theme.changed`
- Produces: `class PetPage(Page)`，`key = "pet"`、`title = "宠物"`、`refresh() -> None`（读 `ctx.pet.snapshot()` 刷新全部控件）、公开控件 `name / stage / xp_label / xp_bar / sat_label / sat_bar / log_rows / art`

**导航栏不用改**：`Island.__init__` 里 `self.nav = NavBar([(pg.key, pg.glyph, pg.title) for pg in pages], ...)`，把 `PetPage` 加进 `pages` 列表就会自动多出一个标签。

- [ ] **Step 1: 写失败的测试**

```python
# -*- coding: utf-8 -*-
"""宠物页面：能建起来、能显示状态、喂食后能刷新（离屏，不开窗口）。"""
from types import SimpleNamespace

import pytest
from PySide6 import QtWidgets

from wisland.services import pet as pet_mod
from wisland.ui.pages.pet import PetPage


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture()
def ctx(tmp_path, monkeypatch, app):
    """宠物存盘指到临时文件，绝不碰真实的 data/pet.json。"""
    monkeypatch.setattr(pet_mod, "STORE_PATH", tmp_path / "pet.json")
    return SimpleNamespace(pet=pet_mod.PetService())


def test_page_shows_initial_state(ctx):
    page = PetPage(ctx)
    assert page.name.text() == "小岛"
    assert page.stage.text() == "幼年"
    assert page.xp_label.text() == "经验 0 / 15"
    assert page.sat_label.text() == "饱食度 100"
    assert [r.text() for r in page.log_rows] == [""] * 5


def test_page_refreshes_after_feed(ctx):
    page = PetPage(ctx)
    ctx.pet.feed("todo")
    page.refresh()
    assert page.xp_label.text() == "经验 1 / 15"
    assert page.log_rows[0].text().startswith("完成待办")
```

- [ ] **Step 2: 跑测试确认它失败**

Run: `python -m pytest tests/test_pet_page.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'wisland.ui.pages.pet'`

- [ ] **Step 3: 写页面**

```python
# -*- coding: utf-8 -*-
"""宠物页：看它长什么样、离进化还差多少、饿不饿。

页面里没有任何按钮——喂食只能靠用其他功能（完成待办、翻译、收藏、屏蔽、岛上停留）。
"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...services.pet import SRC_NAMES
from ..compact import PetFace
from ..theme import W, theme
from ..widgets import Label, hbox, painter, vbox
from .base import Page

Qt = QtCore.Qt
QWidget = QtWidgets.QWidget

ART = 96          # 形象区域边长
BAR_H = 8
LOG_ROWS = 5
XP_COLOR = "#4f8cff"
SAT_COLOR = "#ff9f0a"


def _paw_nav_glyph(p: QtGui.QPainter, rect: QtCore.QRectF, color: QtGui.QColor):
    """导航栏里的爪印：一个大掌垫 + 三个小趾垫（图标字体里没有动物字形）。"""
    s = min(17.0, rect.height() - 10)
    cx, cy = rect.center().x(), rect.center().y() + 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QtCore.QPointF(cx, cy + s * 0.22), s * 0.30, s * 0.24)
    for dx, dy in ((-0.30, -0.16), (0.0, -0.30), (0.30, -0.16)):
        p.drawEllipse(QtCore.QPointF(cx + dx * s, cy + dy * s), s * 0.11, s * 0.13)


class Bar(QWidget):
    """一条进度条：底 + 填充。"""

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = color
        self.ratio = 0.0
        self.setFixedHeight(BAR_H)
        theme.changed.connect(self.update)

    def set_ratio(self, r: float):
        self.ratio = max(0.0, min(1.0, float(r)))
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card(1.0))
        p.drawRoundedRect(r, BAR_H / 2, BAR_H / 2)
        if self.ratio > 0.005:
            p.setBrush(QtGui.QColor(self.color))
            p.drawRoundedRect(
                QtCore.QRectF(r.x(), r.y(), max(BAR_H, r.width() * self.ratio), r.height()),
                BAR_H / 2, BAR_H / 2)


class ArtBox(QWidget):
    """宠物形象：就是收起态那只小形象，放大后按阶段和饥饿状态画。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(ART, ART)
        self.face = PetFace()
        self._t = QtCore.QTimer(self, interval=33, timeout=self.update)

    def set_state(self, stage: int, wilted: bool):
        self.face.stage = stage
        self.face.wilt = wilted
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._t.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t.stop()

    def paintEvent(self, e):
        p = painter(self)
        self.face.paint(p, ART / 2, ART / 2 + 4, 2.0, 1.0, QtCore.QPointF(0, 0), False)


class PetPage(Page):
    key = "pet"
    glyph = staticmethod(_paw_nav_glyph)
    title = "宠物"
    height = 232

    def __init__(self, ctx):
        super().__init__(ctx)
        self.art = ArtBox()
        self.name = Label("", 16, W.DemiBold)
        self.stage = Label("", 11.5, level=3)
        self.xp_label = Label("", 11.5, level=3)
        self.xp_bar = Bar(XP_COLOR)
        self.sat_label = Label("", 11.5, level=3)
        self.sat_bar = Bar(SAT_COLOR)

        left = vbox(hbox(self.name, None, self.stage, spacing=8),
                    self.xp_label, self.xp_bar,
                    self.sat_label, self.sat_bar, spacing=5)
        self.log_title = Label("最近喂食", 11.5, level=3)
        self.log_rows = [Label("", 11, level=3) for _ in range(LOG_ROWS)]
        self.setLayout(vbox(hbox(self.art, left, spacing=14),
                            self.log_title, *self.log_rows, spacing=4))
        self.refresh()

    def refresh(self):
        s = self.ctx.pet.snapshot()
        self.art.set_state(s["stage"], s["wilted"])
        self.name.setText(s["name"])
        self.stage.setText(s["stage_name"] + (" · 变蔫了" if s["wilted"] else ""))
        nxt = s["next_xp"]
        self.xp_label.setText(f"经验 {s['xp']} / {nxt}" if nxt else f"经验 {s['xp']} · 已成年")
        self.xp_bar.set_ratio(1.0 if nxt is None
                              else (s["xp"] - s["from_xp"]) / (nxt - s["from_xp"]))
        self.sat_label.setText(f"饱食度 {s['satiety']:.0f}")
        self.sat_bar.set_ratio(s["satiety"] / 100.0)
        for row, item in zip(self.log_rows, s["log"]):
            at = time.localtime(item.get("at") or 0)
            row.setText(f"{SRC_NAMES.get(item.get('src'), '喂食')}  {time.strftime('%H:%M', at)}")
        for row in self.log_rows[len(s["log"]):]:
            row.setText("")

    def on_show(self):
        super().on_show()
        self.refresh()
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_pet_page.py -q`
Expected: PASS（2 passed）

- [ ] **Step 5: 在 app.py 里建服务并注册页面**

`wisland/app.py` 的 import 段，在 `from .services.github import GitHubService` 后面加一行：

```python
    from .services.pet import SRC_NAMES, PetService
```

同一段的 `from .ui.pages.github import GitHubPage` 后面加一行：

```python
    from .ui.pages.pet import PetPage
```

在 `ctx.github = GitHubService(...)` 后面加一行：

```python
    ctx.pet = PetService()
```

把 `pages = [...]` 改成（在 `TodoPage` 后面插入 `PetPage`）：

```python
    pages = [HomePage(ctx), TodoPage(ctx), PetPage(ctx), StocksPage(ctx), GitHubPage(ctx),
             ControlsPage(ctx), ClipboardPage(ctx), TranslatePage(ctx)]
```

- [ ] **Step 6: 编译检查**

Run: `python -m compileall -q wisland run.pyw`
Expected: 无输出、退出码 0

- [ ] **Step 7: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 8: 人工确认页面能起来**

Run: `python run.pyw`（或项目既有的启动方式）
Expected: 灵动岛展开后导航栏多出爪印标签「宠物」；点进去能看到形象、阶段名、两条进度条、「最近喂食」五行。**不要跑 `setup.bat`**（结尾的 `choice /c YN` 会卡住）。

- [ ] **Step 9: 提交**

```bash
git add wisland/ui/pages/pet.py tests/test_pet_page.py wisland/app.py
git commit -m "新增宠物页面并注册到导航栏"
```

---

### Task 5: 喂食接线

**Files:**
- Modify: `wisland/app.py`（在「GitHub 仓库探索」段之后加一段）

**Interfaces:**
- Consumes:
  - `ctx.pet.feed(src) -> bool`、`ctx.pet.snapshot()`、`ctx.pet.changed`、`SRC_NAMES`（Task 1）
  - `ctx.todo.completed`（Task 2）
  - `ctx.translate.finished(int, str)`、`ctx.github.favorites_changed`、`ctx.github.blocked_changed`
  - `island.expanded_changed(bool)`、`island.activity(act: dict, duration: float)`、`island._kick()`
  - `compact.pet`（`CompactView` 上的 `PetFace`，Task 3）
  - `P["pet"].refresh()`（Task 4）

- [ ] **Step 1: 写接线**

在 `wisland/app.py` 的「GitHub 仓库探索」段（`island.repo_refresh_requested.connect(...)` 那行）之后插入：

```python
    # ---------------- 宠物：靠用其他功能喂养 ----------------
    def feed(src: str):
        ctx.pet.feed(src)
        if not island.expanded:                    # 展开时页面自己会刷新，不弹气泡
            s = ctx.pet.snapshot()
            island.activity({"glyph": G.STAR, "title": f"{s['name']}吃饱了",
                             "sub": SRC_NAMES.get(src, "")}, 2.0)
        island._kick()

    def sync_pet():
        s = ctx.pet.snapshot()
        compact.pet.stage = s["stage"]
        compact.pet.wilt = s["wilted"]
        P["pet"].refresh()
        island._kick()

    ctx.todo.completed.connect(lambda: feed("todo"))
    ctx.translate.finished.connect(lambda rid, out: feed("translate"))
    ctx.github.favorites_changed.connect(lambda: feed("favorite"))
    ctx.github.blocked_changed.connect(lambda: feed("block"))
    ctx.pet.changed.connect(sync_pet)
    sync_pet()

    # 岛上停留：用 expanded_changed 精确累计展开秒数（只看每分钟采样会丢掉不足一分钟的展开），
    # 满 10 分钟喂一次；每分钟顺带同步一次，让衰减造成的变蔫能自己显现
    stay = {"sec": 0.0, "since": None}
    stay_timer = QtCore.QTimer(app, interval=60_000)

    def on_expanded(on: bool):
        if on:
            stay["since"] = time.monotonic()
        elif stay["since"] is not None:
            stay["sec"] += time.monotonic() - stay["since"]
            stay["since"] = None

    def on_stay_tick():
        if stay["since"] is not None:
            stay["sec"] += time.monotonic() - stay["since"]
            stay["since"] = time.monotonic()
        if stay["sec"] >= 600.0:
            stay["sec"] = 0.0
            feed("stay")
        sync_pet()

    island.expanded_changed.connect(on_expanded)
    stay_timer.timeout.connect(on_stay_tick)
    stay_timer.start()
```

`app.py` 顶部已有 `import time` 与 `from PySide6 import QtCore`，不用新增 import。

- [ ] **Step 2: 编译检查**

Run: `python -m compileall -q wisland run.pyw`
Expected: 无输出、退出码 0

- [ ] **Step 3: 跑全量测试**

Run: `python -m pytest -q`
Expected: 全部通过

- [ ] **Step 4: 人工验收（对照 `docs/pet-design.md` §9）**

Run: `python run.pyw`

逐条确认：
1. 勾掉一条待办 → 收起态弹「小岛吃饱了 / 完成待办」气泡，宠物页经验 +1。
2. **删掉一条未完成待办 → 经验不变**（这是 `completed` 信号存在的理由）。
3. 翻译成功、收藏仓库、屏蔽作者 → 各 +1，气泡来源文字对应。
4. 展开灵动岛累计 10 分钟 → +1，来源显示「岛上停留」。
5. 关掉程序，把 `data/pet.json` 里的 `fed_at` 改成 40 小时前（`time.time() - 144000`），再启动 → 宠物变蔫（变暗 + 困倦眼睑），喂一次立刻恢复。
6. 把 `data/pet.json` 的 `xp` 改成 15 和 45 → 形态分别切到少年、成年（成年多一对尖耳朵）。
7. 一天内喂满 20 次后再喂 → 经验不再涨，饱食度仍恢复。
8. `python -m pytest -q` 全过。

- [ ] **Step 5: 提交**

```bash
git add wisland/app.py
git commit -m "接上喂食信号：待办、翻译、收藏、屏蔽与岛上停留"
```

---

## 验收

全部任务完成后，`docs/pet-design.md` §9 的 8 条验收标准应逐条通过。改动共 5 个新文件、3 个改动文件，零新依赖。
