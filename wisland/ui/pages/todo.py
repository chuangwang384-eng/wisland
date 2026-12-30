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

from PySide6 import QtCore, QtGui, QtWidgets

from ..anim import Spring
from ..theme import G, icon_font, theme, ui_font
from ..widgets import Hoverable, Label, LineEdit, PillButton, ScrollArea, TextEdit, hbox, painter, vbox
from .base import Page

Qt = QtCore.Qt

ROW_MIN_H = 32        # 行高下限
SPACING = 2           # 行间距
LIST_MAX = 380        # 列表区最大高度，超过就在列表里滚动
HANDLE_W = 16         # 左侧拖拽手柄
BTN = 18              # 右侧按钮
ROW_W = 600           # 行宽（约值），用来算文字折行
TITLE_W = ROW_W - 46 - (BTN * 2 + 18)


class _Edit(TextEdit):
    """就地编辑用的多行输入框：Esc 取消。"""

    cancelled = QtCore.Signal()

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

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.setMouseTracking(True)
        self._press_pos: QtCore.QPointF | None = None
        self._armed = False          # 按下时是否按在手柄上
        self._dragging = False
        self._grab = 0.0             # 按下点在行内的 y 偏移
        self.dragging = False
        self._dy = Spring(0.0, 300, 0.72, 0.05)   # 拖动时的位移
        self._dy_timer = QtCore.QTimer(self, interval=16, timeout=self._step_dy)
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

    # ---------- 位移（拖动动画） ----------
    def dy_now(self) -> float:
        return self._dy.x

    def set_dy(self, v: float, animate: bool = True):
        if not animate:
            self._dy.snap(v)
        else:
            self._dy.to(v)
        if not self._dy_timer.isActive():
            self._dy_timer.start()
        self.update()

    def _step_dy(self):
        self._dy.step(1 / 30)
        if self._dy.rest:
            self._dy.snap(self._dy.target)
            self._dy_timer.stop()
        self.update()

    # ---------- 编辑 ----------
    def start_edit(self):
        if self._edit is None:
            self._edit = _Edit()
            self._edit.submit.connect(self._commit)
            self._edit.cancelled.connect(self._cancel)
            self._edit.focus_wanted.connect(self.focus_wanted)
        self._edit.setPlainText(self.item["title"])
        tr = self._title_rect()
        self._edit.setGeometry(tr.toRect())
        self._edit.show()
        self._edit.setFocus(Qt.FocusReason.OtherFocusReason)
        self._edit.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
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
        p.translate(0, self._dy.x)          # 拖动位移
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
        self.add_edit = LineEdit("今天要做什么？回车添加")
        self.add_edit.focus_wanted.connect(self.want_focus)
        self.add_edit.returnPressed.connect(self._add)
        self.sc = ScrollArea()
        self.list = QtWidgets.QVBoxLayout(self.sc.inner)
        self.list.setContentsMargins(4, 2, 4, 4)
        self.list.setSpacing(SPACING)
        self.list.addStretch(1)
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
        row.dragging = True
        self._drag_order = self._rows()

    def _drag_move(self, row, gpos):
        if self._drag_row is not row:
            return
        rows = self._rows()
        pos = self.sc.inner.mapFromGlobal(gpos)
        # 目标位置：光标落在哪一行之前
        idx = len(rows)
        for i, r in enumerate(rows):
            if pos.y() < r.y() + r.height() / 2:
                idx = i
                break
        order = [r for r in rows if r is not row]
        order.insert(idx, row)
        self._drag_order = order
        # 拖动的那行跟着光标
        row.set_dy(pos.y() - row._grab - row.y())
        # 其余的行按目标顺序让位
        cur = {}
        y = 0
        for r in rows:
            cur[id(r)] = y
            y += r.height() + SPACING
        ny = 0
        for r in order:
            if r is not row:
                r.set_dy(ny - cur[id(r)])
            ny += r.height() + SPACING

    def _drag_end(self, row):
        if self._drag_row is not row:
            return
        self._drag_row = None
        row.dragging = False
        order = self._drag_order or self._rows()
        # 提交顺序 → 服务端存盘 → changed → refresh() 里顺滑重排
        self.ctx.todo.reorder([r.item["id"] for r in order])

    def _reorder_rows(self, order: list[TodoRow]):
        """按新顺序摆好行，并让每一行从当前位置滑到新位置。"""
        vis = {id(r): r.y() + r.dy_now() for r in self._rows()}
        for r in order:
            self.list.removeWidget(r)
        for r in order:
            self.list.insertWidget(self.list.count() - 1, r)
        self.list.activate()          # 立刻生效，否则读到的还是旧坐标
        for r in order:
            r.set_dy(vis.get(id(r), r.y()) - r.y())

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
            if [id(r) for r in order] != [id(r) for r in rows]:
                self._reorder_rows(order)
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
