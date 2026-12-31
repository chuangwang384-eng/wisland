# -*- coding: utf-8 -*-
"""GitHub 仓库探索页：随机抽一个仓库，看中文简介、Star 收藏数、最后更新日期。

- 点「换一个」再抽一个；收起态胶囊上点仓库名也能换。
- 点「在 GitHub 中查看」用系统默认浏览器打开仓库地址。
- 「收藏」把仓库存进本地收藏夹（data/github_favorites.json），不依赖 GitHub 账号。
"""
from __future__ import annotations

import webbrowser

from PySide6 import QtCore, QtGui, QtWidgets

from ...services.github import fmt_count
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import (Card, Hoverable, Label, PillButton, ScrollArea, draw_github_cat,
                       hbox, painter, vbox)
from .base import Page

Qt = QtCore.Qt
QWidget = QtWidgets.QWidget

TILE = 46          # 仓库头像方块
CARD_W = 148       # 右侧统计卡宽度
CARD_H = 78
LEFT_W = 454       # 左侧文字列宽（约值），用来算简介折行


def _thousands(n) -> str:
    return f"{int(n or 0):,}"


class Dot(QWidget):
    """标题行前面的小圆点。"""

    def __init__(self, px: int = 8, parent=None):
        super().__init__(parent)
        self.px = px
        self.setFixedSize(px, px)

    def paintEvent(self, e):
        p = painter(self)
        c = QtGui.QColor(theme.accent)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QtCore.QRectF(0, 0, self.px, self.px))


class WrapLabel(Label):
    """按折行自动调整高度的文字。"""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._fit()

    def setText(self, t: str):
        super().setText(t)
        self._fit()

    def _fit(self):
        fm = QtGui.QFontMetrics(self.font_)
        w = self.width() if self.width() > 0 else LEFT_W
        h = fm.boundingRect(QtCore.QRect(0, 0, w, 10000),
                            int(Qt.TextFlag.TextWordWrap), self.text()).height()
        want = max(fm.height(), h) + 2
        if want != self.height():
            self.setFixedHeight(want)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class Glyph(QWidget):
    """只画一个图标字形（Label 用的是正文字体，画不出图标字形）。"""

    def __init__(self, glyph: str, px: int = 12, parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.px = px
        self.setFixedSize(px + 4, px + 4)

    def paintEvent(self, e):
        p = painter(self)
        p.setFont(icon_font(self.px))
        p.setPen(theme.text3())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.glyph)


class RepoTile(QWidget):
    """仓库头像方块：圆角底 + 一只简笔 Github 猫。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(TILE, TILE)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QtGui.QColor(theme.accent)
        bg.setAlphaF(0.16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 14, 14)
        draw_github_cat(p, r.adjusted(9, 8, -9, -7), QtGui.QColor(theme.accent))


def _cat_nav_glyph(p: QtGui.QPainter, rect: QtCore.QRectF, color: QtGui.QColor):
    """导航栏里的 Github 猫（矢量绘制）。"""
    s = min(19.0, rect.height() - 8)
    box = QtCore.QRectF(rect.center().x() - s / 2, rect.center().y() - s / 2, s, s)
    draw_github_cat(p, box, color)


class ForkGlyph(QWidget):
    """Fork 图标：Segoe 图标字体里没有，画一个简单的分叉。"""

    def __init__(self, px: int = 12, parent=None):
        super().__init__(parent)
        self.px = px
        self.setFixedSize(px + 4, px + 4)

    def paintEvent(self, e):
        p = painter(self)
        c = theme.text3()
        p.setPen(QtGui.QPen(c, 1.3))
        p.setBrush(c)
        s = self.px
        cx, cy = self.width() / 2, self.height() / 2
        p.drawEllipse(QtCore.QPointF(cx, cy + s * 0.42), s * 0.16, s * 0.16)
        p.drawLine(QtCore.QPointF(cx, cy + s * 0.26), QtCore.QPointF(cx, cy - s * 0.08))
        p.drawLine(QtCore.QPointF(cx, cy - s * 0.08), QtCore.QPointF(cx - s * 0.3, cy - s * 0.4))
        p.drawLine(QtCore.QPointF(cx, cy - s * 0.08), QtCore.QPointF(cx + s * 0.3, cy - s * 0.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QtCore.QPointF(cx - s * 0.3, cy - s * 0.4), s * 0.13, s * 0.13)
        p.drawEllipse(QtCore.QPointF(cx + s * 0.3, cy - s * 0.4), s * 0.13, s * 0.13)


class Link(Label):
    """可点击的链接文字：点它用默认浏览器打开。"""

    opened = QtCore.Signal(str)

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, 11.5, level=2, parent=parent)
        self.url = ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_url(self, url: str, text: str):
        self.url = url or ""
        self.setText(text)
        self.setVisible(bool(self.url))

    def mouseReleaseEvent(self, e):
        if self.url:
            self.opened.emit(self.url)


class FavRow(Hoverable):
    """收藏夹里的一行：仓库名 + Star 数；点整行打开，右边 ✕ 移除。"""

    opened = QtCore.Signal(str)
    removed = QtCore.Signal(str)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.setFixedHeight(28)

    def _del_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.right() - 28, r.center().y() - 9, 18, 18)

    def mouseReleaseEvent(self, e):
        self._press.to(0)
        self._kick()
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self._del_rect().contains(e.position()):
            self.removed.emit(self.item.get("full_name", ""))
        else:
            self.opened.emit(self.item.get("url", ""))

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        hot = self._hover.x
        if hot > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.hover())
            p.drawRoundedRect(r, 9, 9)
        p.setFont(ui_font(12.5))
        p.setPen(theme.text())
        dr = self._del_rect()
        text_r = QtCore.QRectF(r.x() + 10, r.y(), dr.left() - r.x() - 16, r.height())
        fm = QtGui.QFontMetrics(p.font())
        name = self.item.get("full_name", "")
        stars = fmt_count(self.item.get("stars", 0))
        p.drawText(text_r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm.elidedText(f"{name}   收藏 {stars}", Qt.TextElideMode.ElideRight, int(text_r.width())))
        p.setFont(icon_font(10))
        p.setPen(theme.text(0.5 + 0.5 * hot))
        p.drawText(dr, Qt.AlignmentFlag.AlignCenter, G.CLOSE)


def _stat_card(title: str, value: str, glyph=None) -> tuple[Card, Label]:
    """右侧统计卡：图标居中 + 小标签 + 大数字。"""
    card = Card(radius=14)
    icon_box = QtWidgets.QWidget()
    icon_box.setLayout(hbox(None, glyph, None, spacing=0))
    head = Label(title, 11, level=3, align=Qt.AlignmentFlag.AlignCenter)
    num = Label(value, 18, W.DemiBold, align=Qt.AlignmentFlag.AlignCenter)
    card.setLayout(vbox(icon_box, head, num, spacing=2))
    card.setFixedWidth(CARD_W)
    card.setFixedHeight(CARD_H)
    return card, num


class GitHubPage(Page):
    key = "github"
    glyph = staticmethod(_cat_nav_glyph)     # 导航栏里的图标是自己画的（矢量猫）
    title = "GitHub"
    height = 260

    def __init__(self, ctx):
        super().__init__(ctx)
        # 顶部小标题行
        self.dot = Dot(8)
        self.head = Label("GITHUB · 开源探索", 11, level=3)
        self.kind = Label("随机探索", 11, level=3)
        self.err = Label("", 11.5, level=3)
        self.err.setVisible(False)

        # 仓库名 + 猫头
        self.tile = RepoTile()
        self.owner = Label("", 11.5, level=3)
        self.name = Label("", 17, W.DemiBold)
        self.name_holder = hbox(self.tile, vbox(self.owner, self.name, spacing=1), spacing=12)

        # 简介（中文译文，完整显示）
        self.desc = WrapLabel("", 13, level=1, wrap=True,
                              align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        # meta：最近更新 + 中文入口
        self.updated = Label("", 11.5, level=3)
        self.updated.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed,
                                   QtWidgets.QSizePolicy.Policy.Fixed)
        self.link = Link("在 GitHub 中查看")
        self.link.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                                QtWidgets.QSizePolicy.Policy.Fixed)
        self.link.opened.connect(self._open)
        self.meta = hbox(Glyph("\uE823", 12), self.updated, 10, Glyph("\uE8A7", 12), self.link, spacing=5)

        self.left = vbox(self.name_holder, self.desc, self.meta, self.err, spacing=8)
        self.stars_card, self.stars_num = _stat_card("收藏", "0", Glyph(G.STAR, 15))
        self.forks_card, self.forks_num = _stat_card("Fork", "0", ForkGlyph(15))
        self.right = QtWidgets.QWidget()
        self.right.setLayout(vbox(self.stars_card, self.forks_card, spacing=8))
        self.right.setFixedWidth(CARD_W)

        self.detail = QtWidgets.QWidget()
        self.detail.setLayout(vbox(hbox(self.dot, self.head, None, self.kind, spacing=6),
                                   hbox(self.left, None, self.right, spacing=14), spacing=8))

        # 底部按钮
        self.btn_next = PillButton("换一个", G.REFRESH, height=30, primary=True)
        self.btn_next.clicked.connect(lambda: ctx.github.random_repo())
        self.btn_fav = PillButton("收藏", G.STAR, height=30)
        self.btn_fav.clicked.connect(self._toggle_fav)
        self.btn_list = PillButton("收藏夹 0", G.LIST, height=30)
        self.btn_list.clicked.connect(self._toggle_list)
        self.btn_block = PillButton("屏蔽", G.CLOSE, height=30)
        self.btn_block.clicked.connect(self._toggle_block)

        # 收藏夹
        self.sc = ScrollArea()
        self.fav_list = QtWidgets.QVBoxLayout(self.sc.inner)
        self.fav_list.setContentsMargins(2, 2, 2, 2)
        self.fav_list.setSpacing(2)
        self.fav_list.addStretch(1)
        self._fav_widgets: list[QtWidgets.QWidget] = []
        self.sc.setVisible(False)

        self.setLayout(vbox(self.detail, (self.sc, 1),
                            hbox(self.btn_next, self.btn_fav, self.btn_list, self.btn_block), spacing=10))
        ctx.github.updated.connect(self.set_repo)
        ctx.github.failed.connect(self._failed)
        ctx.github.favorites_changed.connect(self._refresh_favs)
        ctx.github.blocked_changed.connect(self._apply)
        theme.changed.connect(self._apply)

    # ---------- 刷新 ----------
    def set_repo(self, d: dict):
        self._apply()
        self.err.setVisible(False)
        full = d.get("full_name", "")
        owner, _, name = full.partition("/")
        self.owner.setText(owner)
        self.name.setText(name or full)
        zh = d.get("desc_zh") or ""
        en = d.get("desc") or ""
        self.desc.setText(zh or en or "（这个仓库没有写简介）")
        self.updated.setText(f"最近更新 {d.get('updated', '')}")
        self.link.set_url(d.get("url", ""), "在 GitHub 中查看")
        self.stars_num.setText(_thousands(d.get("stars", 0)))
        self.forks_num.setText(_thousands(d.get("forks", 0)))
        self._fav_state(full)
        self._apply_height()

    def _apply(self):
        self.link.set_color(theme.accent)
        cur = self.ctx.github.current() or {}
        self._fav_state(cur.get("full_name", ""))
        self.btn_block.set_text("已屏蔽" if self.ctx.github.is_blocked(cur) else "屏蔽")

    def _apply_height(self):
        """页面高度跟着简介长度走：简介完整显示，岛就跟着长。"""
        left_h = self.name_holder.sizeHint().height() + 8 + self.desc.height() + 8 + self.meta.sizeHint().height()
        body_h = max(left_h, self.right.sizeHint().height())
        detail_h = 18 + 8 + body_h
        self.set_height(detail_h + 10 + 30 + 10)

    def _fav_state(self, name: str):
        on = bool(name) and self.ctx.github.is_favorite(name)
        self.btn_fav.set_text("已收藏" if on else "收藏")

    def _failed(self, msg: str):
        self.err.setText(msg)
        self.err.setVisible(True)

    # ---------- 收藏 ----------
    def _toggle_fav(self):
        cur = self.ctx.github.current()
        if not cur:
            return
        self.ctx.github.toggle_favorite(cur)
        self._fav_state(cur.get("full_name", ""))

    def _toggle_block(self):
        """拉黑当前仓库的作者；不自动换下一个，点错了可以马上再点一次取消。"""
        cur = self.ctx.github.current()
        if cur:
            self.ctx.github.toggle_block(cur)

    def _refresh_favs(self):
        favs = self.ctx.github.favorites()
        self.btn_list.set_text(f"收藏夹 {len(favs)}")
        for w in self._fav_widgets:        # 旧行要先脱离布局并隐藏，否则会和新行叠在一起
            w.setParent(None)
            w.deleteLater()
        self._fav_widgets = []
        if not favs:
            hint = Label("还没有收藏的仓库", 12, level=3)
            self.fav_list.insertWidget(0, hint)
            self._fav_widgets.append(hint)
            return
        for i, f in enumerate(favs):
            row = FavRow(f)
            row.opened.connect(self._open)
            row.removed.connect(self.ctx.github.remove_favorite)
            self.fav_list.insertWidget(i, row)
            self._fav_widgets.append(row)

    def _toggle_list(self):
        show = not self.sc.isVisible()
        self.sc.setVisible(show)
        self.detail.setVisible(not show)
        if show:
            self._refresh_favs()
            self.set_height(220 + 10 + 30 + 10)
        else:
            self._apply_height()

    def _open(self, url: str):
        if url:
            webbrowser.open(url)

    # ---------- 生命周期 ----------
    def on_show(self):
        super().on_show()
        if not self.ctx.github.current():
            self.ctx.github.random_repo()
