# -*- coding: utf-8 -*-
"""待办页：快速添加 + 今日清单。

- 点圆圈：完成 / 取消完成
- 点文字：复制这条待办（状态行提示「已复制」）
- 右侧 ✎ / 🗑：就地编辑 / 删除
- 左侧手柄：按住拖动改顺序（**只有手柄能拖**），松手顺滑落位
- 行高不设上限，待办细则全部显示；条数多了岛就跟着长，超过上限才滚动

数据存本地 data/todos.json，不联网不上传。
"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui

from ..anim import Spring
from ..theme import G, icon_font, theme, ui_font
from ..widgets import Hoverable, Label, LineEdit, PillButton, ScrollArea, TextEdit, hbox, painter, vbox
from .base import Page

Qt = QtCore.Qt

ROW_MIN_H = 32        # 行高下限
SPACING = 2           # 行间距
LIST_MAX = 380        # 列表区最大高度，超过就在列表里滚动
LIST_L, LIST_T, LIST_R, LIST_B = 4, 2, 4, 4   # 列表区内边距
SPRING_K, SPRING_RATIO = 300, 0.72            # 让位弹簧：偏硬、略欠阻尼
HANDLE_W = 16         # 左侧拖拽手柄
BTN = 18              # 右侧按钮
ROW_W = 600           # 行宽（约值），用来算文字折行
TITLE_W = ROW_W - 46 - (BTN * 2 + 18)


class _Edit(TextEdit):
    """就地编辑用的多行输入框：Esc 取消。

    内边距必须是 0：行高只有一行文字那么高，8px 的上下内边距加一条水平滚动条
    会把视口挤到只剩两三个像素，文字就显示不完整了。
    """

    cancelled = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent=parent, pad="0 6px")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # 自动换行，水平滚动条只会白占高度
        self.document().setDocumentMargin(0)                                       # 文字与行内绘制的标题左对齐

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            e.accept()
            return
        super().keyPressEvent(e)


class TodoRow(Hoverable):
    """一行待办：拖拽手柄 + 圆圈 + 文字（可多行）+ 右侧编辑 / 删除。"""

    toggled = QtCore.Signal(int)
    deleted = QtCore.Signal(int)
    copied = QtCore.Signal(int)
    edited = QtCore.Signal(int, str)
    focus_wanted = QtCore.Signal()
    drag_started = QtCore.Signal(object)
    drag_moved = QtCore.Signal(object, object)     # row, 全局坐标
    drag_ended = QtCore.Signal(object)
    edit_started = QtCore.Signal(object)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.setMouseTracking(True)
        self._press_pos: QtCore.QPointF | None = None
        self._armed = False          # 按下时是否按在手柄上
        self._dragging = False
        self._grab = 0.0             # 按下点在行内的 y 偏移
        self.dragging = False
        self._edit: _Edit | None = None
        self._fit_height()

    # ---------- 位置 ----------
    def _handle_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.x() + 4, r.center().y() - 8, HANDLE_W, 16)

    def _circle_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.x() + 26, r.center().y() - 7, 14, 14)

    def _edit_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.right() - BTN * 2 - 10, r.center().y() - BTN / 2, BTN, BTN)

    def _del_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.right() - BTN - 4, r.center().y() - BTN / 2, BTN, BTN)

    def _title_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        left = self._circle_rect().right() + 10
        right = r.right() - (BTN * 2 + 18)
        return QtCore.QRectF(left, r.y() + 5, max(20.0, right - left), r.height() - 10)

    # ---------- 尺寸 ----------
    def _fit_height(self):
        fm = QtGui.QFontMetrics(ui_font(13))
        h = fm.boundingRect(QtCore.QRect(0, 0, TITLE_W, 10000),
                             int(Qt.TextFlag.TextWordWrap), self.item["title"]).height()
        want = max(ROW_MIN_H, h + 16)
        if want != self.height():
            self.setFixedHeight(want)

    def set_item(self, item: dict):
        self.item = item
        self._fit_height()
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_height()
        if self._edit is not None and self._edit.isVisible():
            self._place_edit()          # 行高/行宽变了，编辑框跟着重新铺

    # ---------- 编辑 ----------
    def _place_edit(self):
        """编辑框正好铺在标题区上：父控件是本行，所以是就地编辑，不会弹独立窗口。

        左右各留 6px 内边距、宽度与标题区一致，文字起点和换行结果都跟绘制的标题相同。
        """
        tr = self._title_rect()
        self._edit.setGeometry(int(tr.left()) - 6, int(tr.y()), int(tr.width()) + 12, int(tr.height()))

    def start_edit(self):
        if self._edit is None:
            self._edit = _Edit(self)          # 父控件 = 本行
            self._edit.submit.connect(self._commit)
            self._edit.cancelled.connect(self._cancel)
            self._edit.focus_wanted.connect(self.focus_wanted)
        self._edit.setPlainText(self.item["title"])
        self._place_edit()
        self._edit.show()
        self._edit.raise_()
        self._edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._edit.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
        self.update()
        self.edit_started.emit(self)       # 页面收到后把别的行的编辑框收掉

    def cancel_edit(self):
        if self._edit is not None and self._edit.isVisible():
            self._edit.hide()
            self.update()

    def _commit(self):
        if self._edit is None or not self._edit.isVisible():
            return
        text = self._edit.toPlainText().strip()
        self._edit.hide()
        self.update()
        if text:
            self.edited.emit(self.item["id"], text)

    def _cancel(self):
        if self._edit is not None:
            self._edit.hide()
        self.update()

    # ---------- 鼠标 ----------
    def mousePressEvent(self, e):
        self._press_pos = e.position()
        self._armed = self._handle_rect().contains(e.position())
        self._dragging = False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press_pos is None:
            return
        if not self._dragging:
            if self._armed and (e.position() - self._press_pos).manhattanLength() > 5:
                self._dragging = True
                self._grab = e.position().y()
                self.drag_started.emit(self)
        if self._dragging:
            self.drag_moved.emit(self, e.globalPosition().toPoint())

    def mouseReleaseEvent(self, e):
        moved = self._press_pos is not None and (e.position() - self._press_pos).manhattanLength() > 5
        self._press_pos = None
        self._armed = False
        self._press.to(0)
        self._kick()
        if self._dragging:
            self._dragging = False
            self.drag_ended.emit(self)
            e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton and not moved and self.rect().contains(e.position().toPoint()):
            if self._del_rect().contains(e.position()):
                self.deleted.emit(self.item["id"])
            elif self._edit_rect().contains(e.position()):
                self.start_edit()
            elif self._circle_rect().contains(e.position()):
                self.toggled.emit(self.item["id"])
            else:
                self.copied.emit(self.item["id"])
        e.accept()

    # ---------- 绘制 ----------
    def paintEvent(self, e):
        p = painter(self)
        p.save()
        r = QtCore.QRectF(self.rect())
        done = self.item["done"]
        hot = self._hover.x
        if hot > 0.01 or self.dragging:
            p.setPen(Qt.PenStyle.NoPen)
            bg = theme.card() if self.dragging else theme.hover()
            p.setBrush(bg)
            p.drawRoundedRect(r, 10, 10)
        # 拖拽手柄：两列三点
        hr = self._handle_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.text(0.5 + 0.5 * hot) if self._armed or hot > 0.05 else theme.text3())
        for i in range(3):
            for j in range(2):
                p.drawEllipse(QtCore.QPointF(hr.left() + 4 + j * 7, hr.top() + 3 + i * 5), 1.5, 1.5)
        # 圆圈
        cr = self._circle_rect()
        p.setPen(QtGui.QPen(theme.text2(), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(cr)
        if done:
            p.setPen(QtGui.QPen(theme.text3(), 1.6))
            p.drawLine(cr.x() + 3.5, cr.center().y(), cr.x() + 6, cr.bottom() - 4)
            p.drawLine(cr.x() + 6, cr.bottom() - 4, cr.x() + 11, cr.y() + 3.5)
        # 文字（多行完整显示）
        if self._edit is None or not self._edit.isVisible():
            f = ui_font(13)
            if done:
                f.setStrikeOut(True)
            p.setFont(f)
            p.setPen(theme.text3() if done else theme.text())
            tr = self._title_rect()
            p.drawText(tr, int(self._align()) | int(Qt.TextFlag.TextWordWrap), self.item["title"])
        # 右侧：编辑 / 删除
        p.setFont(icon_font(12))
        p.setPen(theme.text(0.45 + 0.55 * hot))
        p.drawText(self._edit_rect(), Qt.AlignmentFlag.AlignCenter, "\uE70F")
        p.setPen(theme.text(0.35 + 0.45 * hot))
        p.drawText(self._del_rect(), Qt.AlignmentFlag.AlignCenter, G.TRASH)
        p.restore()

    @staticmethod
    def _align():
        return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter


class TodoPage(Page):
    key, glyph, title, height = "todo", G.CHECK, "待办", 150

    def __init__(self, ctx):
        super().__init__(ctx)
        self._dirty = True
        self._drag_row = None
        self._drag_order: list[TodoRow] = []
        self._widgets: list[TodoRow] = []            # 当前顺序（= 服务端顺序）
        self._springs: dict[TodoRow, Spring] = {}    # 每行一个 y 弹簧，页面单一定时器推进
        self._last = time.perf_counter()
        self._timer = QtCore.QTimer(self, interval=16, timeout=self._tick)
        self.add_edit = LineEdit("今天要做什么？回车添加")
        self.add_edit.focus_wanted.connect(self.want_focus)
        self.add_edit.returnPressed.connect(self._add)
        self.sc = ScrollArea()
        self.sc.inner.installEventFilter(self)       # 宽度变了要重新摆行
        self.state = Label("", 11, level=3)
        self.clear_btn = PillButton("清空已完成", G.TRASH, height=26)
        self.clear_btn.clicked.connect(lambda: ctx.todo.clear_done())
        self.setLayout(vbox(self.add_edit, (self.sc, 1), hbox(self.state, None, self.clear_btn), spacing=6))
        self._flash_timer = QtCore.QTimer(self, singleShot=True, interval=2200)
        self._flash_timer.timeout.connect(self._state_text)
        ctx.todo.changed.connect(self._changed)

    # ---------- 操作 ----------
    def _add(self):
        if self.ctx.todo.add(self.add_edit.text()):
            self.add_edit.clear()
            self.add_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _copy(self, iid: int):
        for it in self.ctx.todo.items():
            if it["id"] == iid:
                QtGui.QGuiApplication.clipboard().setText(it["title"])
                self.state.setText("已复制：" + it["title"][:24])
                self._flash_timer.start()
                break

    def _edit_title(self, iid: int, text: str):
        self.ctx.todo.update_title(iid, text)

    def _changed(self):
        self._dirty = True
        if self.active:
            self.refresh()

    # ---------- 摆位 ----------
    def _rows(self) -> list[TodoRow]:
        return list(self._widgets)

    def _place(self, order: list[TodoRow] | None = None, animate: bool = True,
               skip: TodoRow | None = None):
        """按 order 排行：animate 时每行从当前真实位置滑到新槽位，skip 那行交给指针。

        行是真的 move() 过去的 —— 靠自绘平移会被控件自身的 rect 裁掉，卡片直接消失。
        """
        order = self._widgets if order is None else order
        x = LIST_L
        w = max(40, self.sc.inner.width() - LIST_L - LIST_R)
        y = LIST_T
        for r in order:
            s = self._springs.get(r)
            if s is None:
                s = self._springs[r] = Spring(float(r.y()), SPRING_K, SPRING_RATIO, 0.05)
            s.x = float(r.y())          # 弹簧以真实几何为准（被拖过的行弹簧已经过期）
            r.setGeometry(x, r.y(), w, r.height())
            if r is not skip:
                if animate:
                    s.to(y)
                else:
                    s.snap(y)
                    r.move(x, y)
            y += r.height() + SPACING
        self.sc.inner.setMinimumHeight(y - SPACING + LIST_B)
        if animate:
            self._kick()

    def _kick(self):
        if not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, now - self._last)     # 真实帧间隔，卡顿后不跳一大步
        self._last = now
        busy = False
        for r, s in self._springs.items():
            if r is self._drag_row:          # 拖着的行归指针管，弹簧别抢
                continue
            s.step(dt)
            if s.rest:
                s.snap(s.target)
            else:
                busy = True
            r.move(r.x(), round(s.x))
        if not busy:
            self._timer.stop()

    def eventFilter(self, obj, e):
        if obj is self.sc.inner and e.type() == QtCore.QEvent.Type.Resize:
            self._place(self._drag_order if self._drag_row else None, animate=False, skip=self._drag_row)
        return super().eventFilter(obj, e)

    def _close_edits(self, row):
        """同时只留一个编辑框：打开新的一行时把别的行收掉。"""
        for r in self._rows():
            if r is not row:
                r.cancel_edit()

    # ---------- 拖拽排序 ----------
    def _cancel_drag(self):
        """拖到一半页面收起 / 鼠标抓取丢了：把悬在半路的行放回槽位。"""
        row, self._drag_row = self._drag_row, None
        self._drag_order = []
        if row is None:
            return
        row.dragging = False
        self._place(animate=True)

    def _drag_start(self, row):
        self._cancel_drag()             # 上一次拖动没正常收尾就先归位
        self._drag_row = row
        row.dragging = True
        row.raise_()                    # 拖着的行画在最上面，不被让位的行盖住
        self._drag_order = list(self._widgets)

    def _drag_move(self, row, gpos):
        if self._drag_row is not row:
            return
        pos = self.sc.inner.mapFromGlobal(gpos)
        order = self._drag_order or list(self._widgets)
        # 插入位按「当前目标布局」（含被拖行的占位）算：占位在哪，别的行就往哪让
        idx, y = len(order), LIST_T
        for i, r in enumerate(order):
            if pos.y() < y + r.height() / 2:
                idx = i
                break
            y += r.height() + SPACING
        # 摘掉被拖行再插回去：它在前面时下标要补回一格，否则往下拖会多跳一格
        cur = order.index(row)
        others = [r for r in order if r is not row]
        others.insert(idx - 1 if idx > cur else idx, row)
        self._drag_order = others
        top = self.sc.verticalScrollBar().value()          # 可视区在列表坐标里的上沿
        lo, hi = top, max(top, top + self.sc.viewport().height() - row.height())
        row.move(row.x(), round(min(max(pos.y() - row._grab, lo), hi)))   # 1:1 跟手，夹在可视区内不被裁
        self._place(self._drag_order, animate=True, skip=row)

    def _drag_end(self, row):
        if self._drag_row is not row:
            return
        self._drag_row = None
        row.dragging = False
        order = self._drag_order or self._widgets
        self._drag_order = []
        self._widgets = order
        self.ctx.todo.reorder([r.item["id"] for r in order])   # 存盘 → changed → refresh()
        self._place(animate=True)                              # 顺序没变时也要落位

    # ---------- 刷新 ----------
    def refresh(self):
        self._dirty = False
        items = self.ctx.todo.items()
        rows = self._rows()
        new_ids = [i["id"] for i in items]
        old_ids = [r.item["id"] for r in rows]
        if set(new_ids) == set(old_ids):
            # 同一批条目：就地更新内容（重建会把正在编辑的那一行弄丢）
            by_id = {r.item["id"]: r for r in rows}
            order = [by_id[i] for i in new_ids]
            for r, item in zip(order, items):
                r.set_item(item)
            self._widgets = order
            self._place(animate=True)
        else:
            self._drag_row, self._drag_order = None, []   # 行要重建了，拖动状态一并清掉
            for r in rows:                     # 先隐藏再脱离，否则旧行会留在列表里当残影
                r.hide()
                r.setParent(None)
                r.deleteLater()
            self._widgets = []
            self._springs.clear()
            for item in items:
                row = TodoRow(item, self.sc.inner)
                iid = item["id"]
                row.toggled.connect(lambda iid=iid: self.ctx.todo.toggle(iid))
                row.deleted.connect(lambda iid=iid: self.ctx.todo.remove(iid))
                row.copied.connect(self._copy)
                row.edited.connect(self._edit_title)
                row.focus_wanted.connect(self.want_focus)
                row.drag_started.connect(self._drag_start)
                row.drag_moved.connect(self._drag_move)
                row.drag_ended.connect(self._drag_end)
                row.edit_started.connect(self._close_edits)
                row.show()
                self._widgets.append(row)
            self._place(animate=False)
        self._state_text()
        self.clear_btn.setVisible(any(i["done"] for i in items))
        self._apply_height()

    def _state_text(self):
        items = self.ctx.todo.items()
        total = len(items)
        undone = self.ctx.todo.undone_count()
        self.state.setText(f"今日 {undone}/{total} 未完成" if total else "今天还没有待办")

    def _apply_height(self):
        """页面高度跟着待办内容走：几条待办就把岛拉多高，全部直接显示在岛里。"""
        rows = self._rows()
        if not rows:
            self.set_height(150)
            return
        list_h = sum(r.height() for r in rows) + SPACING * (len(rows) - 1)
        self.set_height(min(list_h, LIST_MAX) + 78)

    def on_show(self):
        super().on_show()
        if self._dirty:
            self.refresh()

    def on_hide(self):
        self._cancel_drag()             # 收起灵动岛时别把行留在半路
        super().on_hide()
