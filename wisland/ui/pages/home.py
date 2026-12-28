# -*- coding: utf-8 -*-
"""主页（正在播放 + 快捷操作 + 任务栏窗口条）与消息页（QQ / 微信 / 企业微信提醒）。"""
from __future__ import annotations

import os
import time
import zlib

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import launch, run_bg
from ...core.config import cfg, expand
from ..anim import Spring, clamp
from ..theme import KIND_COLORS, G, W, icon_font, theme, ui_font
from ..widgets import (Card, Hoverable, IconButton, Label, PillButton, ScrollArea, Themed, fmt_time, hbox,
                       painter, rounded_pixmap, vbox)
from .base import Page

Qt = QtCore.Qt


# ======================================================================== 播放卡片
class Progress(QtWidgets.QWidget, Themed):
    seek = QtCore.Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self.pos_ = 0.0
        self.dur = 0.0
        self.stamp = 0.0
        self.playing = False
        self.hover = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hook_theme()

    def set_state(self, m: dict):
        self.pos_ = float(m.get("position") or 0)
        self.dur = float(m.get("duration") or 0)
        self.stamp = float(m.get("stamp") or time.monotonic())
        self.playing = bool(m.get("playing"))
        self.update()

    def current(self) -> float:
        p = self.pos_ + ((time.monotonic() - self.stamp) if self.playing else 0)
        return clamp(p, 0, self.dur) if self.dur else p

    def mouseReleaseEvent(self, e):
        if self.dur > 0:
            self.seek.emit(clamp(e.position().x() / max(1, self.width()), 0, 1) * self.dur)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        y = 6
        th = 4 + 3 * self.hover
        tr = QtCore.QRectF(0, y - th / 2, r.width(), th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.track())
        p.drawRoundedRect(tr, th / 2, th / 2)
        cur = self.current()
        if self.dur > 0:
            p.setBrush(theme.text(0.85 + 0.15 * self.hover))
            p.drawRoundedRect(QtCore.QRectF(0, y - th / 2, max(th, r.width() * cur / self.dur), th), th / 2, th / 2)
        p.setFont(ui_font(10.5, num=True))
        p.setPen(theme.text3())
        p.drawText(QtCore.QRectF(0, 10, 60, 12), Qt.AlignmentFlag.AlignLeft, fmt_time(cur))
        if self.dur > 0:
            p.drawText(QtCore.QRectF(r.width() - 60, 10, 60, 12), Qt.AlignmentFlag.AlignRight, fmt_time(self.dur))


class CoverView(QtWidgets.QWidget):
    """封面：悬停时轻微放大上浮，并在身后透出封面主色的柔光。"""
    def __init__(self, size: int, parent=None):
        super().__init__(parent)
        self.size_ = size
        self.pm: QtGui.QPixmap | None = None
        self.glow = QtGui.QColor(255, 255, 255, 0)
        self.h = 0.0
        self.setFixedSize(size + 12, size + 12)

    def set_pixmap(self, pm, glow: QtGui.QColor | None):
        self.pm = pm
        self.glow = glow or QtGui.QColor(255, 255, 255, 0)
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        c = QtCore.QRectF(self.rect()).center()
        s = 1.0 + 0.07 * self.h
        r = QtCore.QRectF(0, 0, self.size_ * s, self.size_ * s)
        r.moveCenter(c - QtCore.QPointF(0, 2.5 * self.h))
        if self.h > 0.01 and self.glow.alpha():
            g = QtGui.QRadialGradient(r.center() + QtCore.QPointF(0, 6), r.width() * 0.75)
            col = QtGui.QColor(self.glow)
            col.setAlpha(round(150 * self.h))
            g.setColorAt(0, col)
            col2 = QtGui.QColor(self.glow)
            col2.setAlpha(0)
            g.setColorAt(1, col2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(r.adjusted(-8, -4, 8, 14))
        if self.pm is not None:
            p.drawPixmap(r.toRect(), self.pm)


class CoverTitle(QtWidgets.QWidget):
    """封面在上方居中（正对播放键），标题压在封面下沿、向两侧延伸，但不超出播放卡片。"""
    COVER = 58

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pm: QtGui.QPixmap | None = None
        self.glow = QtGui.QColor(255, 255, 255, 0)
        self.h = 0.0
        self.title = "未在播放"
        self.sub = ""
        self.setFixedHeight(self.COVER + 30)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        theme.changed.connect(self.update)

    def set_pixmap(self, pm, glow):
        self.pm = pm
        self.glow = glow or QtGui.QColor(255, 255, 255, 0)
        self.update()

    def set_text(self, title, sub):
        self.title, self.sub = title, sub
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        W_ = self.width()
        s = 1.0 + 0.07 * self.h
        size = self.COVER * s
        cr = QtCore.QRectF(0, 0, size, size)
        cr.moveCenter(QtCore.QPointF(W_ / 2, 4 + self.COVER / 2 - 2.5 * self.h))
        if self.h > 0.01 and self.glow.alpha():
            g = QtGui.QRadialGradient(cr.center() + QtCore.QPointF(0, 6), cr.width() * 0.8)
            c1 = QtGui.QColor(self.glow)
            c1.setAlpha(round(150 * self.h))
            c2 = QtGui.QColor(self.glow)
            c2.setAlpha(0)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(cr.adjusted(-10, -6, 10, 14))
        if self.pm is not None:
            p.drawPixmap(cr.toRect(), self.pm)
        # 标题：压住封面下沿，左右延伸（限制在卡片内），底下垫一块半透明玻璃保证可读
        f = ui_font(13.5, W.DemiBold)
        fm = QtGui.QFontMetrics(f)
        text = self.title + (f"  ·  {self.sub}" if self.sub else "")
        maxw = W_ - 16
        text = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(maxw - 20))
        tw = fm.horizontalAdvance(text) + 20
        tr = QtCore.QRectF((W_ - tw) / 2, cr.bottom() - 12, tw, fm.height() + 8)
        p.setFont(f)
        sh = QtGui.QColor(0, 0, 0, 120) if theme.dark else QtGui.QColor(255, 255, 255, 170)
        p.setPen(sh)
        for dx, dy in ((0, 1), (1, 0), (-1, 0), (0, -1)):
            p.drawText(tr.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(theme.text())
        p.drawText(tr, Qt.AlignmentFlag.AlignCenter, text)


class MediaCard(Card):
    def __init__(self, ctx, parent=None):
        super().__init__(parent, 20)
        self.ctx = ctx
        self.cover_px: QtGui.QPixmap | None = None
        self.cover = CoverTitle(self)
        self._hov = Spring(0, 260, 0.6, 0.004)
        self._ht = QtCore.QTimer(self, interval=16, timeout=self._hover_tick)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.title = Label("未在播放", 15, W.DemiBold)
        self.artist = Label("", 12.5, level=2)
        self.app = Label("", 11, level=3)
        self.prog = Progress()
        self.prev = IconButton(G.PREV, 34, 15, "上一首")
        self.play = IconButton(G.PLAY, 40, 18, "播放 / 暂停", filled=True)
        self.next = IconButton(G.NEXT, 34, 15, "下一首")
        self.open_btn = PillButton("打开网易云", G.MUSIC, height=28)
        self.prev.clicked.connect(lambda: ctx.media.prev())
        self.next.clicked.connect(lambda: ctx.media.next())
        self.play.clicked.connect(lambda: ctx.media.play_pause())
        self.prog.seek.connect(lambda s: ctx.media.seek(s))
        self.open_btn.clicked.connect(self._open_player)
        self.open_btn.hide()
        self.title.hide()
        self.artist.hide()
        self.app.hide()
        ctrls = hbox(None, self.prev, self.play, self.next, None, spacing=8)   # 播放键正对封面
        self.setLayout(vbox(self.cover, self.prog, ctrls, None, spacing=0, margins=(10, 6, 10, 6)))
        self._tick = QtCore.QTimer(self, interval=500, timeout=self.prog.update)
        self._set_cover(None)

    # --- 悬停动画 ---
    def enterEvent(self, e):
        self._hov.to(1.0, 260, 0.6)
        self._ht.start()

    def leaveEvent(self, e):
        self._hov.to(0.0, 220, 0.8)
        self._ht.start()

    def _hover_tick(self):
        self._hov.step(0.016)
        h = max(0.0, self._hov.x)
        self.cover.h = h
        self.cover.update()
        self.prog.hover = h
        self.prog.update()
        self.update()
        if self._hov.rest:
            self._ht.stop()

    def paintEvent(self, e):
        """不画独立背景，直接嵌在灵动岛玻璃上（悬停时封面 / 进度条有动画）。"""
        return

    def _open_player(self):
        items = cfg.get("launcher") or []
        it = next((i for i in items if "cloudmusic" in str(i.get("path", "")).lower()), items[0] if items else None)
        if it:
            self.ctx.windows.open_or_focus(expand(it["path"]), it.get("exe"))

    def _set_cover(self, img):
        px = rounded_pixmap(img, 58, 13) if img is not None else None
        glow = None
        if img is not None:
            q = img if isinstance(img, QtGui.QImage) else img.toImage()
            glow = q.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0)
            h, s_, v, _ = glow.getHsv()
            glow = QtGui.QColor.fromHsv(max(0, h), min(255, int(s_ * 1.4) + 40), max(170, v))
        if px is None:
            pm = QtGui.QPixmap(116, 116)
            pm.fill(Qt.GlobalColor.transparent)
            p = QtGui.QPainter(pm)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.6))
            p.drawRoundedRect(QtCore.QRectF(0, 0, 116, 116), 26, 26)
            p.setFont(icon_font(44))
            p.setPen(theme.text(0.6))
            p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, G.MUSIC)
            p.end()
            pm.setDevicePixelRatio(2)
            px = pm
        self.cover.set_pixmap(px, glow)

    def set_cover(self, img):
        self._set_cover(img)

    def set_media(self, m: dict):
        has = bool(m.get("has_session") and m.get("title"))
        self.cover.set_text(m.get("title") or "未在播放", m.get("artist") or "")
        self.play.set_glyph(G.PAUSE if m.get("playing") else G.PLAY)
        self.prog.set_state(m)
        self.prog.setVisible(True)
        self.prog.setEnabled(has and (m.get("duration") or 0) > 0)
        # 按钮始终可用：没有媒体会话（播放器没接入系统媒体控件）时会改发键盘媒体键

        if m.get("playing"):
            self._tick.start()
        else:
            self._tick.stop()


# ======================================================================== 快捷操作 / 启动器
class Action(Hoverable):
    def __init__(self, glyph: str, title: str, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.title = title
        self.on = False
        self.setFixedHeight(58)

    def set_on(self, on: bool, glyph: str | None = None, title: str | None = None):
        self.on = on
        if glyph:
            self.glyph = glyph
        if title:
            self.title = title
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        sc = self.press_scale()
        p.translate(r.center())
        p.scale(sc, sc)
        p.translate(-r.center())
        if self._hover.x > 0.01:
            c = theme.hover()
            c.setAlphaF(c.alphaF() * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 16, 16)
        col = theme.on_color() if self.on else theme.text(0.9)
        p.setFont(icon_font(18))
        p.setPen(col)
        p.drawText(QtCore.QRectF(r.x(), r.y() + 6, r.width(), 26), Qt.AlignmentFlag.AlignCenter, self.glyph)
        p.setFont(ui_font(11.5, W.DemiBold if self.on else W.Medium))
        p.setPen(theme.on_color() if self.on else theme.text2())
        p.drawText(QtCore.QRectF(r.x(), r.y() + 32, r.width(), 18), Qt.AlignmentFlag.AlignCenter, self.title)


_icon_provider = None


def file_icon(path: str, size: int = 64) -> QtGui.QPixmap | None:
    global _icon_provider
    if _icon_provider is None:
        _icon_provider = QtWidgets.QFileIconProvider()
    if not path or not os.path.exists(path):
        return None
    ic = _icon_provider.icon(QtCore.QFileInfo(path))
    pm = ic.pixmap(size, size)
    return None if pm.isNull() else pm


class PetWidget(QtWidgets.QWidget):
    """主页中间的大号小形象：眼睛跟随光标，鼠标靠近时开心。"""
    def __init__(self, parent=None, scale: float = 2.3):
        super().__init__(parent)
        from ..compact import PetFace
        self.face = PetFace()
        self.scale = scale
        self.setMinimumWidth(round(64 * scale))
        self._t = QtCore.QTimer(self, interval=16, timeout=self.update)
        self._t.setTimerType(Qt.TimerType.PreciseTimer)
        theme.changed.connect(self.update)

    def showEvent(self, e):
        self._t.start()

    def hideEvent(self, e):
        self._t.stop()

    def paintEvent(self, e):
        p = painter(self)
        c = QtCore.QRectF(self.rect()).center()
        gc = QtCore.QPointF(self.mapToGlobal(c.toPoint()))
        look = QtCore.QPointF(QtGui.QCursor.pos()) - gc
        near = self.rect().adjusted(-24, -24, 24, 24).contains(self.mapFromGlobal(QtGui.QCursor.pos()))
        self.face.paint(p, c.x(), c.y() - 4, self.scale, 1.0, look, near)


class LaunchStrip(QtWidgets.QScrollArea):
    """启动器横条：应用多到放不下时，滚轮横向平滑滚动（不显示滚动条）。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setFixedHeight(46)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea{background:transparent;border:none}")
        self.viewport().setStyleSheet("background:transparent")
        self.inner = QtWidgets.QWidget()
        self.inner.setObjectName("stripInner")
        self.inner.setStyleSheet("#stripInner{background:transparent}")
        self.setWidget(self.inner)
        self.inner.setAutoFillBackground(False)
        self.row = QtWidgets.QHBoxLayout(self.inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(2)
        self._anim = QtCore.QPropertyAnimation(self.horizontalScrollBar(), b"value", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)

    def wheelEvent(self, e):
        bar = self.horizontalScrollBar()
        if bar.maximum() <= 0:
            e.ignore()
            return
        d = e.angleDelta().y() or e.angleDelta().x()
        start = self._anim.endValue() if self._anim.state() == QtCore.QAbstractAnimation.State.Running else bar.value()
        target = max(0, min(bar.maximum(), int(start) - d))
        self._anim.stop()
        self._anim.setStartValue(bar.value())
        self._anim.setEndValue(target)
        self._anim.start()
        e.accept()


_BLOCK_COLORS = [
    (255, 124, 162), (79, 140, 255), (52, 199, 123), (255, 179, 64),
    (175, 122, 255), (0, 199, 214), (255, 105, 97), (142, 142, 147),
]


def _block_color(title: str) -> QtGui.QColor:
    """没图标时的字母块底色：按名字取模，同一个应用每次都是同一个颜色。"""
    n = zlib.crc32((title or "?").encode("utf-8", "ignore"))
    return QtGui.QColor(*_BLOCK_COLORS[n % len(_BLOCK_COLORS)])


class TaskIcon(Hoverable):
    """任务栏窗口条里的一个图标：未运行 / 运行中 / 前台三种状态。

    按住拖动超过 DRAG_PX 就进入“拖拽换位”状态（此时松手不再算点击），由 TaskbarStrip 实时挪位置。
    取不到任何图标时画一个带底色的圆角字母块，不再是光秃秃的一个字母。
    """
    activated = QtCore.Signal(dict)
    close_requested = QtCore.Signal(dict)
    reorder_requested = QtCore.Signal(object, object)     # (自己, 控件内坐标)
    reorder_finished = QtCore.Signal(object)              # (自己)

    DRAG_PX = 8

    def __init__(self, entry: dict, parent=None):
        super().__init__(parent)
        self.entry = entry
        self.pm: QtGui.QPixmap | None = None
        self._press_at: QtCore.QPoint | None = None
        self._dragging = False
        self.setFixedSize(44, 44)
        self.clicked.connect(lambda: self.activated.emit(self.entry))
        self.right_clicked.connect(lambda: self.close_requested.emit(self.entry))
        self.set_entry(entry)

    def set_entry(self, entry: dict):
        self.entry = entry
        img = entry.get("icon")
        if isinstance(img, QtGui.QPixmap):
            self.pm = img
        elif isinstance(img, QtGui.QImage) and not img.isNull():
            self.pm = QtGui.QPixmap.fromImage(img)
        else:
            self.pm = None
        self.setToolTip(entry.get("title") or "")
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_at = e.position().toPoint()
            self._dragging = False
        else:
            self._press_at = None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press_at is not None and not self._dragging \
                and (e.position().toPoint() - self._press_at).manhattanLength() >= self.DRAG_PX:
            self._dragging = True
            self.update()
        if self._dragging:
            self.reorder_requested.emit(self, e.position().toPoint())
        e.accept()                                    # 不往父级冒：否则会被当成拖灵动岛

    def mouseReleaseEvent(self, e):
        if self._dragging:
            self._dragging = False
            self._press_at = None
            self.update()
            self.reorder_finished.emit(self)
            e.accept()
            return
        self._press_at = None
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale() * (1 + 0.06 * self._hover.x)
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        active = bool(self.entry.get("active"))
        running = bool(self.entry.get("running"))
        if active:                                  # 前台窗口：整块底色
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.3))
            p.drawRoundedRect(r, 12, 12)
        if self._dragging:                           # 拖拽中：抬起一层亮底
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.9))
            p.drawRoundedRect(r, 12, 12)
        if self._hover.x > 0.01:
            c = theme.hover()
            c.setAlphaF(c.alphaF() * self._hover.x)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 12, 12)
        ir = QtCore.QRectF(r.center().x() - 14, r.center().y() - 16, 28, 28)
        if self.pm is not None:
            p.setOpacity(1.0 if (running or active) else 0.8)
            p.drawPixmap(ir.toRect(), self.pm)
            p.setOpacity(1.0)
        else:                                        # 没图标：带底色的圆角字母块
            name = (self.entry.get("title") or "?").strip() or "?"
            p.setOpacity(1.0 if (running or active) else 0.8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_block_color(name))
            p.drawRoundedRect(ir, 8, 8)
            p.setFont(ui_font(15, W.Bold))
            p.setPen(QtGui.QColor("white"))
            p.drawText(ir, Qt.AlignmentFlag.AlignCenter, name[0].upper())
            p.setOpacity(1.0)
        if running or active:                       # 运行指示条：前台更宽更亮
            w = 18.0 if active else 10.0
            bar = QtCore.QRectF(r.center().x() - w / 2, r.bottom() - 5.5, w, 3.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.on_color() if active else theme.text(0.5))
            p.drawRoundedRect(bar, 1.5, 1.5)


class TaskbarStrip(LaunchStrip):
    """任务栏窗口条：顺序与系统任务栏一致；同一个应用的多个窗口紧挨着；可按住图标拖拽换位。"""
    activated = QtCore.Signal(dict)
    close_requested = QtCore.Signal(dict)
    reordered = QtCore.Signal(list)                  # 拖完后的新顺序（oid 列表）
    drag_state = QtCore.Signal(bool)                 # 开始 / 结束拖拽（常驻条用它锁住灵动岛不收起）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._icons: list[TaskIcon] = []
        self._sig: tuple = ()
        self._dragging: TaskIcon | None = None
        self._pending: list[dict] | None = None

    def _make(self, e: dict) -> TaskIcon:
        ic = TaskIcon(e)
        ic.activated.connect(self.activated)
        ic.close_requested.connect(self.close_requested)
        ic.reorder_requested.connect(self._on_reorder)
        ic.reorder_finished.connect(self._on_reorder_done)
        return ic

    def set_entries(self, entries: list[dict]):
        if self._dragging is not None:              # 正在拖：先攒着，松手后再应用
            self._pending = entries
            return
        self._apply(entries)

    def _apply(self, entries: list[dict]):
        sig = tuple(e.get("key") for e in entries)
        if sig != self._sig:                        # 窗口集合变了才重建，否则原地更新（保留悬停状态）
            self._sig = sig
            while self.row.count():
                it = self.row.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            self._icons = []
            for e in entries:
                ic = self._make(e)
                self.row.addWidget(ic)
                self._icons.append(ic)
            self.row.addStretch(1)
        else:
            for ic, e in zip(self._icons, entries):
                ic.set_entry(e)

    def _on_reorder(self, icon: TaskIcon, local: QtCore.QPoint):
        """拖拽中：光标越过某个图标的中心线就实时把位置换过去。"""
        if self._dragging is None:
            self._dragging = icon
            self.drag_state.emit(True)
        gx = icon.mapToGlobal(local).x()
        cur = self._icons.index(icon)
        target = cur
        for i, ic in enumerate(self._icons):
            if ic is icon:
                continue
            c = ic.mapToGlobal(QtCore.QPoint(ic.width() // 2, 0)).x()
            if i < cur and gx < c:
                target = min(target, i)
            elif i > cur and gx > c:
                target = max(target, i)
        if target != cur:
            self._icons.insert(target, self._icons.pop(cur))
            self.row.removeWidget(icon)
            self.row.insertWidget(target, icon)

    def _on_reorder_done(self, icon: TaskIcon):
        self._dragging = None
        # 记住新顺序：下一次轮询若还是这批窗口就原地更新，不会把刚拖好的位置重建掉
        self._sig = tuple(ic.entry.get("key") for ic in self._icons)
        self.reordered.emit([str(ic.entry.get("oid") or "") for ic in self._icons])
        self.drag_state.emit(False)
        if self._pending is not None:
            # 拖拽期间攒下的那次刷新是按“旧顺序”排的，直接应用会把刚拖好的位置冲掉：
            # 先按拖完后的可见顺序重排（拖的过程中新开的窗口排到末尾），再应用
            pend, self._pending = self._pending, None
            rank = {ic.entry.get("key"): i for i, ic in enumerate(self._icons)}
            self._apply(sorted(pend, key=lambda e: rank.get(e.get("key"), len(rank))))   # 不改写调用方的列表


class TaskbarDock(TaskbarStrip):
    """岛级常驻任务栏窗口条：挂在灵动岛内容区，所有页面都能看到并跳转到任意窗口。

    灵动岛展开时才开始轮询（收起就停），点图标 = 切到该窗口 / 启动该应用并收起灵动岛。
    """

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.island = None
        self._busy = False
        self._timer = QtCore.QTimer(self, interval=1000, timeout=self._poll)
        self.activated.connect(self._activate)
        self.close_requested.connect(self._close)
        self.reordered.connect(self._save_order)
        self.drag_state.connect(self._lock)

    # ---------------- 顺序记忆 ----------------
    def _lock(self, on: bool):
        """拖拽期间锁住灵动岛（否则鼠标拖出岛外就被收起了）。"""
        if self.island is None:
            return
        if on:
            self.island.locks.add("dock-drag")
        else:
            self.island.locks.discard("dock-drag")

    @staticmethod
    def _order() -> list[str]:
        v = cfg.get("island.dock_order") or []
        return [str(x) for x in v if x] if isinstance(v, list) else []

    def _save_order(self, oids: list[str]):
        seen, out = set(), []
        for o in oids:
            if o and o not in seen:
                seen.add(o)
                out.append(o)
        cfg.set("island.dock_order", out)

    def _sort(self, entries: list[dict]) -> list[dict]:
        """按记住的顺序排；没记住的（新开的窗口）保持任务栏原顺序排在后面。"""
        order = self._order()
        if not order:
            return entries
        rank = {k: i for i, k in enumerate(order)}
        known = sorted((e for e in entries if e.get("oid") in rank), key=lambda e: rank[e["oid"]])
        unknown = [e for e in entries if e.get("oid") not in rank]
        return known + unknown

    def bind(self, island):
        self.island = island

    def start(self):
        """灵动岛展开：立刻读一次任务栏，之后每秒刷新。"""
        self._poll()
        self._timer.start()

    def stop(self):
        self._timer.stop()
        ic = self._dragging
        if ic is not None:                        # 拖到一半灵动岛被收起：就地收尾，别留残状态
            ic._dragging = False
            ic._press_at = None
            self._on_reorder_done(ic)
        else:
            self._lock(False)

    def refresh(self):
        """重新读一次任务栏（重新加载配置时用）。"""
        self._poll()

    def _avoid(self):
        """灵动岛自己的屏幕矩形（物理像素）：抓任务栏图标时避开它。"""
        isl = self.island
        if isl is None:
            return None
        try:
            tl = isl.mapToGlobal(QtCore.QPoint(0, 0))
            dpr = isl.devicePixelRatioF()
            return (int(tl.x() * dpr), int(tl.y() * dpr), int(isl.width() * dpr), int(isl.height() * dpr))
        except Exception:  # noqa: BLE001
            return None

    def _poll(self):
        if self._busy:
            return
        self._busy = True
        run_bg(self.ctx.taskbar.collect, self._avoid(), on_done=self._on_snapshot, on_error=self._on_error)

    def _on_snapshot(self, entries):
        self._busy = False
        for e in entries:
            if e.get("icon") is None and e.get("path"):      # 主线程取文件图标（窗口 exe / 固定项 .lnk）
                e["icon"] = file_icon(e["path"])
        self.set_entries(self._sort(entries))

    def _on_error(self, exc):
        self._busy = False
        print(f"[dock] 读取任务栏失败：{exc!r}")      # 写进 data/wisland.log，别再静默变成一条空条

    def _activate(self, e: dict):
        if e.get("kind") == "window":
            self.ctx.windows.activate(int(e["hwnd"]))
        elif e.get("aid"):
            run_bg(self.ctx.taskbar.invoke, e["aid"])        # 等同点任务栏按钮：启动 / 切到该应用
        elif e.get("path"):
            launch(e["path"])
        if self.island is not None:
            self.island.collapse()
        QtCore.QTimer.singleShot(700, self._poll)

    def _close(self, e: dict):
        if e.get("kind") != "window":
            return
        self.ctx.windows.close(int(e["hwnd"]))
        QtCore.QTimer.singleShot(500, self._poll)



class HomePage(Page):
    key, glyph, title, height = "home", G.HOME, "主页", 160

    def __init__(self, ctx):
        super().__init__(ctx)
        self.media = MediaCard(ctx)
        self.media.setFixedHeight(156)
        self.a_pin = Action(G.UNPIN, "保持展开")
        self.a_pt = Action(G.POINTER, "可穿透")
        self.a_mute = Action(G.VOLUME, "静音")
        self.a_mute.clicked.connect(lambda: ctx.audio.toggle_mute())
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(8)
        grid.addWidget(self.a_pin, 0, 0)
        grid.addWidget(self.a_pt, 0, 1)
        grid.addWidget(self.a_mute, 1, 0)          # 第四格留空
        gw = QtWidgets.QWidget()
        gw.setLayout(grid)
        gw.setFixedWidth(150)
        self.pet = PetWidget()
        # 播放卡贴左、按钮贴右，各自收窄；中间整块留给小形象
        self.media.setFixedWidth(200)
        # 任务栏窗口条已提升为岛级常驻条（TaskbarDock），所有页面共用，主页不再自带
        self.setLayout(vbox(hbox(self.media, (self.pet, 1), gw, spacing=12)))

    def set_muted(self, muted: bool):
        self.a_mute.set_on(muted, G.MUTE if muted else G.VOLUME, "已静音" if muted else "静音")


def cfg_path():
    from ...core.config import CONFIG_PATH
    return CONFIG_PATH


# ======================================================================== 消息
class AppTile(Hoverable):
    def __init__(self, kind: str, name: str, glyph: str, parent=None):
        super().__init__(parent)
        self.kind, self.name, self.glyph = kind, name, glyph
        self.count = 0
        self.last = ""
        self.setFixedHeight(84)

    def set_count(self, n: int, last: str = ""):
        self.count, self.last = n, last
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        s = self.press_scale()
        p.translate(r.center())
        p.scale(s, s)
        p.translate(-r.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card(1.0 + 0.6 * self._hover.x))
        p.drawRoundedRect(r, 18, 18)
        col = KIND_COLORS.get(self.kind, KIND_COLORS["other"])
        cr = QtCore.QRectF(r.x() + 12, r.y() + 12, 30, 30)
        p.setBrush(col)
        p.drawEllipse(cr)
        p.setFont(icon_font(14))
        p.setPen(QtGui.QColor("white"))
        p.drawText(cr, Qt.AlignmentFlag.AlignCenter, self.glyph)
        p.setFont(ui_font(13, W.DemiBold))
        p.setPen(theme.text())
        p.drawText(QtCore.QRectF(cr.right() + 8, cr.y(), 120, 30), Qt.AlignmentFlag.AlignVCenter, self.name)
        p.setFont(ui_font(22, W.Bold, num=True))
        p.setPen(col if self.count else theme.text3())
        p.drawText(QtCore.QRectF(r.x() + 14, r.y() + 46, r.width() - 28, 30), Qt.AlignmentFlag.AlignVCenter,
                   str(self.count) if self.count else "0")
        p.setFont(ui_font(11))
        p.setPen(theme.text3())
        p.drawText(QtCore.QRectF(r.x() + 14, r.y() + 46, r.width() - 26, 30),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.last or "")


class HistoryList(QtWidgets.QWidget, Themed):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []
        self._hook_theme()

    def set_rows(self, rows):
        self.rows = rows[:30]
        self.setFixedHeight(max(30, len(self.rows) * 30))
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        if not self.rows:
            p.setFont(ui_font(12))
            p.setPen(theme.text3())
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无")
            return
        for i, r in enumerate(self.rows):
            y = i * 30
            col = KIND_COLORS.get(r.get("kind"), KIND_COLORS["other"])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QtCore.QPointF(10, y + 15), 4, 4)
            p.setFont(ui_font(12.5, W.Medium))
            p.setPen(theme.text())
            p.drawText(QtCore.QRectF(24, y, 80, 30), Qt.AlignmentFlag.AlignVCenter, r.get("name", ""))
            desc = f"{r['sender']} 发来消息" if r.get("sender") else "新消息"
            p.setFont(ui_font(12.5))
            p.setPen(theme.text2())
            p.drawText(QtCore.QRectF(100, y, self.width() - 170, 30), Qt.AlignmentFlag.AlignVCenter,
                       QtGui.QFontMetrics(p.font()).elidedText(desc, Qt.TextElideMode.ElideRight, self.width() - 170))
            p.setFont(ui_font(11.5, num=True))
            p.setPen(theme.text3())
            p.drawText(QtCore.QRectF(self.width() - 64, y, 60, 30), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       time.strftime("%H:%M", time.localtime(r.get("time", 0))))


class MessagesPage(Page):
    key, glyph, title, height = "msg", G.MESSAGE, "消息", 270

    def __init__(self, ctx):
        super().__init__(ctx)
        self.tiles = {
            "qq": AppTile("qq", "QQ", G.CHAT),
            "wechat": AppTile("wechat", "微信", G.MESSAGE),
            "wecom": AppTile("wecom", "企业微信", G.WECOM),
        }
        for k, t in self.tiles.items():
            t.clicked.connect(lambda k=k: self._open(k))
        self.hist = HistoryList()
        sc = ScrollArea()
        lay = QtWidgets.QVBoxLayout(sc.inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.hist)
        lay.addStretch(1)
        clear = PillButton("全部已读", G.CHECK, height=26)
        clear.clicked.connect(self._clear_all)
        head = hbox(None, clear)
        self.setLayout(vbox(hbox(*self.tiles.values(), spacing=8), head, (sc, 1), spacing=8))

    def _open(self, kind):
        self.ctx.notify.open(kind)
        if self.island:
            self.island.collapse()

    def _clear_all(self):
        for k in list(self.ctx.notify.counts):
            self.ctx.notify.clear(k)

    def refresh(self):
        counts = self.ctx.notify.counts
        hist = list(self.ctx.notify.history)
        for k, t in self.tiles.items():
            last = next((h for h in hist if h.get("kind") == k), None)
            t.set_count(counts.get(k, 0), time.strftime("%H:%M", time.localtime(last["time"])) if last else "")
        self.hist.set_rows(hist)

    def on_show(self):
        super().on_show()
        self.refresh()
