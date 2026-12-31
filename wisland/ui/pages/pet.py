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
