# -*- coding: utf-8 -*-
"""待办页：快速添加 + 今日清单。

- 勾选完成：点圆圈（或行的空白处）切换；已完成项划线置灰，右侧出现删除。
- 编辑：点标题就地改成输入框，回车保存、Esc 取消。
- 复制：悬停时标题右边出现 ⧉，点它把待办内容复制到剪贴板。
- 拖拽：按住标题拖动即可调整未完成待办的顺序（存盘）。
- 展开全部：条目多的时候点它把页面拉高，一次看全。
"""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from ..theme import G, icon_font, theme, ui_font
from ..widgets import Hoverable, Label, LineEdit, PillButton, ScrollArea, hbox, painter, vbox
from .base import Page

Qt = QtCore.Qt

ROW_H = 30            # 行高
LIST_STEP = 32        # 行高 + 行间距
LIST_MAX = 380        # 列表区最大高度（约 12 行），再长就在列表里滚动


class _Edit(LineEdit):
    """就地编辑用的输入框：Esc 取消。"""

    cancelled = QtCore.Signal()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            e.accept()
            return
        super().keyPressEvent(e)


class TodoRow(Hoverable):
    """一行待办：左侧圆圈 + 标题；悬停出现复制，已完成项右侧出现删除。"""

    toggled = QtCore.Signal(int)     # id
    deleted = QtCore.Signal(int)     # id
    copied = QtCore.Signal(int)      # id
    edited = QtCore.Signal(int, str)  # id, 新标题
    focus_wanted = QtCore.Signal()
    drag_started = QtCore.Signal(object)
    drag_moved = QtCore.Signal(object, object)   # row, 全局坐标
    drag_ended = QtCore.Signal(object)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.setFixedHeight(ROW_H)
        self._press_pos: QtCore.QPointF | None = None
        self._dragging = False
        self._edit: _Edit | None = None

    # ---------- 位置 ----------
    def _circle_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.x() + 8, r.center().y() - 7, 14, 14)

    def _copy_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.right() - 52, r.center().y() - 9, 18, 18)

    def _del_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        return QtCore.QRectF(r.right() - 28, r.center().y() - 9, 18, 18)

    def _title_rect(self) -> QtCore.QRectF:
        r = QtCore.QRectF(self.rect())
        left = self._circle_rect().right() + 10
        return QtCore.QRectF(left, r.y(), max(10.0, r.right() - 60 - left), r.height())

    # ---------- 编辑 ----------
    def start_edit(self):
        if self._edit is None:
            self._edit = _Edit("")
            self._edit.editingFinished.connect(self._commit)
            self._edit.cancelled.connect(self._cancel)
            self._edit.focus_wanted.connect(self.focus_wanted)
        self._edit.setText(self.item["title"])
        tr = self._title_rect()
        self._edit.setFixedHeight(24)
        self._edit.setGeometry(QtCore.QRectF(tr.left(), tr.center().y() - 12, tr.width(), 24).toRect())
        self._edit.show()
        self._edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._edit.selectAll()
        self.update()

    def _commit(self):
        if self._edit is None or not self._edit.isVisible():
            return
        text = self._edit.text().strip()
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
        self._dragging = False
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press_pos is None:
            return
        if not self._dragging:
            if (e.position() - self._press_pos).manhattanLength() > 6:
                self._dragging = True
                self.drag_started.emit(self)
        if self._dragging:
            self.drag_moved.emit(self, e.globalPosition().toPoint())

    def mouseReleaseEvent(self, e):
        moved = self._press_pos is not None and (e.position() - self._press_pos).manhattanLength() > 6
        self._press_pos = None
        self._press.to(0)          # 复位按压弹簧，否则这个行会一直重绘
        self._kick()
        if self._dragging:
            self._dragging = False
            self.drag_ended.emit(self)
            e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton and not moved and self.rect().contains(e.position().toPoint()):
            if self.item["done"] and self._del_rect().contains(e.position()):
                self.deleted.emit(self.item["id"])
            elif self._copy_rect().contains(e.position()):
                self.copied.emit(self.item["id"])
            elif self._title_rect().contains(e.position()):
                self.start_edit()
            else:
                self.toggled.emit(self.item["id"])
        e.accept()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        done = self.item["done"]
        hot = self._hover.x
        if hot > 0.01:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.hover())
            p.drawRoundedRect(r, 10, 10)
        # 圆圈
        cr = self._circle_rect()
        p.setPen(QtGui.QPen(theme.text2(), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(cr)
        if done:
            p.setPen(QtGui.QPen(theme.text3(), 1.6))
            p.drawLine(cr.x() + 3.5, cr.center().y(), cr.x() + 6, cr.bottom() - 4)
            p.drawLine(cr.x() + 6, cr.bottom() - 4, cr.x() + 11, cr.y() + 3.5)
        # 标题
        if self._edit is None or not self._edit.isVisible():
            f = ui_font(13)
            if done:
                f.setStrikeOut(True)
            p.setFont(f)
            p.setPen(theme.text3() if done else theme.text())
            tr = self._title_rect()
            fm = QtGui.QFontMetrics(f)
            p.drawText(tr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(self.item["title"], Qt.TextElideMode.ElideRight, int(tr.width())))
        # 复制（悬停时出现）
        if hot > 0.05:
            p.setFont(icon_font(11))
            p.setPen(theme.text(0.45 + 0.55 * hot))
            p.drawText(self._copy_rect(), Qt.AlignmentFlag.AlignCenter, G.COPY)
        # 删除（已完成项才有）
        if done:
            p.setFont(icon_font(11))
            p.setPen(theme.text(0.5 + 0.5 * hot))
            p.drawText(self._del_rect(), Qt.AlignmentFlag.AlignCenter, G.CLOSE)


class TodoPage(Page):
    key, glyph, title, height = "todo", G.CHECK, "待办", 320

    def __init__(self, ctx):
        super().__init__(ctx)
        self._dirty = True
        self._drag_row = None
        self.add_edit = LineEdit("今天要做什么？回车添加")
        self.add_edit.focus_wanted.connect(self.want_focus)
        self.add_edit.returnPressed.connect(self._add)
        self.sc = ScrollArea()
        self.list = QtWidgets.QVBoxLayout(self.sc.inner)
        self.list.setContentsMargins(4, 2, 4, 4)
        self.list.setSpacing(2)
        self.list.addStretch(1)
        self.state = Label("", 11, level=3)
        self.clear_btn = PillButton("清空已完成", G.TRASH, height=26)
        self.clear_btn.clicked.connect(lambda: ctx.todo.clear_done())
        self.setLayout(vbox(self.add_edit, (self.sc, 1),
                            hbox(self.state, None, self.clear_btn), spacing=6))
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

    # ---------- 拖拽排序 ----------
    def _rows(self) -> list[TodoRow]:
        out = []
        for i in range(self.list.count()):
            w = self.list.itemAt(i).widget()
            if isinstance(w, TodoRow):
                out.append(w)
        return out

    def _drag_start(self, row):
        self._drag_row = row

    def _drag_move(self, row, gpos):
        if self._drag_row is not row:
            return
        y = self.sc.inner.mapFromGlobal(gpos).y()
        others = [r for r in self._rows() if r is not row]
        k = len(others)
        for i, r in enumerate(others):
            if y < r.geometry().center().y():
                k = i
                break
        self.list.removeWidget(row)
        if k >= len(others):
            self.list.insertWidget(self.list.count() - 1, row)
        else:
            self.list.insertWidget(self.list.indexOf(others[k]), row)

    def _drag_end(self, row):
        if self._drag_row is not row:
            return
        self._drag_row = None
        self.ctx.todo.reorder([r.item["id"] for r in self._rows()])

    # ---------- 刷新 ----------
    def refresh(self):
        self._dirty = False
        items = self.ctx.todo.items()
        rows = self._rows()
        if [r.item["id"] for r in rows] == [i["id"] for i in items]:
            # 还是同一批条目：就地更新，不重建。重建会把正在编辑的那一行弄丢，
            # 旧行在真正被销毁前还会留在列表里（新旧两行叠在一起，看着像一条空行）。
            for row, item in zip(rows, items):
                row.item = item
                row.update()
        else:
            for r in rows:                     # 先隐藏再脱离布局，否则旧行会留在列表里当残影
                r.hide()
                r.setParent(None)
                r.deleteLater()
            while self.list.count() > 1:      # 末尾那个 addStretch 保留
                it = self.list.takeAt(0)
                w = it.widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
            for item in items:
                row = TodoRow(item)
                iid = item["id"]
                row.toggled.connect(lambda iid=iid: self.ctx.todo.toggle(iid))
                row.deleted.connect(lambda iid=iid: self.ctx.todo.remove(iid))
                row.copied.connect(self._copy)
                row.edited.connect(self._edit_title)
                row.focus_wanted.connect(self.want_focus)
                row.drag_started.connect(self._drag_start)
                row.drag_moved.connect(self._drag_move)
                row.drag_ended.connect(self._drag_end)
                self.list.insertWidget(self.list.count() - 1, row)
        total = len(items)
        self._state_text()
        self.clear_btn.setVisible(any(i["done"] for i in items))
        self._apply_height()

    def _state_text(self):
        items = self.ctx.todo.items()
        total = len(items)
        undone = self.ctx.todo.undone_count()
        self.state.setText(f"今日 {undone}/{total} 未完成" if total else "今天还没有待办")

    def _apply_height(self):
        """页面高度跟着待办条数走：几条就把岛拉高几行，全部直接显示在岛里，不留空档。"""
        n = len(self.ctx.todo.items())
        if not n:
            self.set_height(150)
            return
        self.set_height(min(n * LIST_STEP, LIST_MAX) + 78)

    def on_show(self):
        super().on_show()
        if self._dirty:
            self.refresh()
