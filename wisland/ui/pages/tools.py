# -*- coding: utf-8 -*-
"""剪贴板历史与中英互译（含翻译模型配置引导）。"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.bg import launch
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import (Card, Hoverable, IconButton, Label, LineEdit, PillButton, ScrollArea, TextEdit, hbox,
                       painter, vbox)
from .base import Page

Qt = QtCore.Qt


class ClipRow(Hoverable):
    """一条剪贴板记录：点击复制；右侧图钉（置顶）和 X（删除）。"""
    pin_toggled = QtCore.Signal()
    delete_clicked = QtCore.Signal()

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.flash = 0.0
        th = item.get("thumb")
        self.pm = QtGui.QPixmap.fromImage(th) if isinstance(th, QtGui.QImage) and not th.isNull() else None
        self.setMinimumHeight(150)

    def resizeEvent(self, e):
        # 接近正方形：高度跟随宽度
        h = max(150, round(self.width() * 0.82))
        if self.height() != h:
            self.setFixedHeight(h)
        self.setMouseTracking(True)
        self._hot = None

    def _pin_rect(self):
        return QtCore.QRectF(self.width() - 66, self.height() - 34, 26, 26)

    def _del_rect(self):
        return QtCore.QRectF(self.width() - 36, self.height() - 34, 26, 26)

    def mouseMoveEvent(self, e):
        hot = "pin" if self._pin_rect().contains(e.position()) else "del" if self._del_rect().contains(e.position()) else None
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self._pin_rect().contains(e.position()):
                self.pin_toggled.emit()
                return
            if self._del_rect().contains(e.position()):
                self.delete_clicked.emit()
                return
        super().mouseReleaseEvent(e)

    def mark_copied(self):
        self.flash = 1.0
        self.update()
        def off():
            try:
                self.flash = 0.0
                self.update()
            except RuntimeError:      # 行已被重建删除
                pass
        QtCore.QTimer.singleShot(900, off)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        sc = self.press_scale()
        p.translate(r.center())
        p.scale(sc, sc)
        p.translate(-r.center())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.active_pill() if self.flash else theme.card(0.75 + 0.8 * self._hover.x))
        p.drawRoundedRect(r, 18, 18)
        body = QtCore.QRectF(r.x() + 12, r.y() + 12, r.width() - 24, r.height() - 48)
        if self.flash:
            p.setFont(ui_font(14, W.DemiBold))
            p.setPen(theme.pill_text())
            p.drawText(body, Qt.AlignmentFlag.AlignCenter, "已复制")
        elif self.pm is not None:
            path = QtGui.QPainterPath()
            path.addRoundedRect(body, 10, 10)
            p.save()
            p.setClipPath(path)
            p.setBrush(theme.track())
            p.drawRoundedRect(body, 10, 10)
            img = self.pm.scaled(body.size().toSize() * 2, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            img.setDevicePixelRatio(2)
            off = QtCore.QPointF((body.width() - img.width() / 2) / 2, (body.height() - img.height() / 2) / 2)
            p.drawPixmap(body.topLeft() + off, img)
            p.restore()
        else:
            txt = " ".join((self.item.get("text") or "").split())
            p.setFont(ui_font(12.5))
            p.setPen(theme.text())
            fm = QtGui.QFontMetrics(p.font())
            lines = max(1, int(body.height() // fm.lineSpacing()))
            # 手动按宽度断行，最多 lines 行，末行省略
            out, cur = [], ""
            for ch in txt:
                if fm.horizontalAdvance(cur + ch) > body.width():
                    out.append(cur)
                    cur = ch
                    if len(out) >= lines:
                        break
                else:
                    cur += ch
            if len(out) < lines and cur:
                out.append(cur)
            if len(out) == lines and (len("".join(out)) < len(txt)):
                out[-1] = fm.elidedText(out[-1] + "…", Qt.TextElideMode.ElideRight, int(body.width()))
            for i, line in enumerate(out[:lines]):
                p.drawText(QtCore.QRectF(body.x(), body.y() + i * fm.lineSpacing(), body.width(), fm.lineSpacing()),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
        # 底栏：时间 · 置顶 · 删除
        p.setFont(ui_font(10.5, num=True))
        p.setPen(theme.text3())
        p.drawText(QtCore.QRectF(r.x() + 14, r.bottom() - 34, 80, 30), Qt.AlignmentFlag.AlignVCenter,
                   time.strftime("%H:%M", time.localtime(self.item.get("time", 0))))
        pinned = self.item.get("pinned")
        for rect, glyph, hot, base in ((self._pin_rect(), G.PIN if pinned else G.UNPIN, self._hot == "pin", 0.9 if pinned else 0.4),
                                       (self._del_rect(), G.CLOSE, self._hot == "del", 0.4)):
            if hot:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.hover())
                p.drawEllipse(rect)
            p.setFont(icon_font(11))
            p.setPen(theme.text(1.0 if hot else base))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)


class ClipboardPage(Page):
    key, glyph, title, height = "clip", G.CLIP, "剪贴板", 400

    def __init__(self, ctx):
        super().__init__(ctx)
        clear = PillButton("清空", G.TRASH, height=28)
        self.clear_btn = clear
        clear.clicked.connect(lambda: ctx.clipboard.clear())
        self.sc = ScrollArea()
        self.list = QtWidgets.QGridLayout(self.sc.inner)
        self.list.setContentsMargins(36, 2, 40, 10)     # 与两侧边缘留出更大距离
        self.list.setHorizontalSpacing(22)
        self.list.setVerticalSpacing(20)
        self.list.setColumnStretch(0, 1)
        self.list.setColumnStretch(1, 1)
        self.setLayout(vbox(hbox(None, clear, margins=(0, 0, 14, 0)), (self.sc, 1), spacing=6))
        ctx.clipboard.changed.connect(self._changed)
        self._dirty = True
        self.height = 400 if ctx.clipboard.items() else 150      # 打开时直接用对的高度
        self._just = None

    def _changed(self):
        self._dirty = True
        if self.active:
            self.refresh()

    def refresh(self):
        self._dirty = False
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        q = ""
        n = 0
        for item in self.ctx.clipboard.items():
            if q and (item.get("kind") != "text" or q not in (item.get("text") or "").lower()):
                continue
            row = ClipRow(item)
            iid = item["id"]
            row.clicked.connect(lambda iid=iid, row=row: self._copy(iid, row))
            row.pin_toggled.connect(lambda iid=iid, it=item: self.ctx.clipboard.pin(iid, not it.get("pinned")))
            row.delete_clicked.connect(lambda iid=iid: self.ctx.clipboard.remove(iid))
            self.list.addWidget(row, n // 2, n % 2)
            if self._just and self._just[0] == iid and time.monotonic() - self._just[1] < 0.9:
                row.mark_copied()
            n += 1
        self.list.setRowStretch(max(1, (n + 1) // 2), 1)
        self.sc.setVisible(n > 0)
        self.clear_btn.setVisible(n > 0)
        self.set_height(400 if n > 0 else 150)        # 没有内容时回到默认高度

    def _copy(self, iid, row):
        """点击 = 复制到剪贴板（不粘贴）。"""
        self._just = (iid, time.monotonic())
        row.mark_copied()
        self.ctx.clipboard.copy(iid)

    def on_show(self):
        super().on_show()
        if self._dirty:
            self.refresh()


class ModelSetup(QtWidgets.QWidget):
    """翻译模型配置引导：没配 Key 时自动出现，也可以点齿轮随时打开。

    三步：拿 Key → 选服务商（自动填好接口地址和模型名）→ 填进去并测试。全程不用改代码。
    """
    closed = QtCore.Signal()
    configured = QtCore.Signal()

    # (按钮文字, 接口地址, 模型名, Key 占位；本地 Ollama 不校验 Key，占位填 ollama)
    PRESETS = [
        ("DeepSeek 官方", "https://api.deepseek.com", "deepseek-flash", ""),
        ("本地 Ollama", "http://127.0.0.1:11434/v1", "qwen2.5:3b", "ollama"),
    ]

    def __init__(self, ctx, want_focus, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._testing = False

        self.head = Label("翻译模型还没配置", 15, W.DemiBold)
        self.close_btn = IconButton(G.CLOSE, 26, 11, "先不配（之后点齿轮再来）")
        self.close_btn.clicked.connect(self.closed.emit)

        s1 = Label("① 到 DeepSeek 开放平台 →「API Keys」→ 创建 → 复制（只显示一次）", 11.5, level=2)
        open_btn = PillButton("打开 API Keys 页面", G.OPEN, height=28)
        open_btn.clicked.connect(lambda: launch("https://platform.deepseek.com/api_keys"))

        s2 = Label("② 选服务商（点了自动填好下面两项）", 11.5, level=2)
        presets = []
        for p in self.PRESETS:
            b = PillButton(p[0], G.CHECK, height=28)
            b.clicked.connect(lambda p=p: self._preset(p))
            presets.append(b)

        s3 = Label("③ 填进去，然后点「保存并测试」", 11.5, level=2)
        self.key = LineEdit("粘贴 API Key（本地 Ollama 填 ollama 即可）")
        self.key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.eye = IconButton(G.EYE, 30, 13, "显示 / 隐藏 Key")
        self.eye.clicked.connect(self._toggle_eye)
        self.base = LineEdit("https://api.deepseek.com")
        self.model = LineEdit("deepseek-flash")

        self.save_btn = PillButton("保存并测试", G.CHECK, height=30, primary=True)
        self.save_btn.clicked.connect(self._save)
        self.status = Label("", 11.5, level=3)
        note = Label("Key 会明文存在本机 config.json 里，别把这个文件发给别人。", 11, level=3)

        for e in (self.key, self.base, self.model):
            e.focus_wanted.connect(want_focus)

        self.setLayout(vbox(
            hbox(self.head, None, self.close_btn, spacing=6),
            hbox(s1, None, open_btn, spacing=6),
            hbox(s2, *presets, None, spacing=6),
            s3,
            hbox(Label("API Key", 11.5, level=3), (self.key, 1), self.eye, spacing=6),
            hbox(vbox(Label("接口地址", 11.5, level=3), self.base, spacing=2),
                 vbox(Label("模型名", 11.5, level=3), self.model, spacing=2), spacing=8),
            hbox(self.save_btn, None, self.status, spacing=8),
            note,
            spacing=7))

        ctx.translate.probe_done.connect(self._on_probe)

    def reload(self):
        """把当前配置填进表单（打开引导时调用）。"""
        s = self.ctx.translate.settings()
        self.key.setText(s["api_key"])
        self.base.setText(s["base_url"])
        self.model.setText(s["model"])
        self.head.setText("翻译模型配置" if s["api_key"] else "翻译模型还没配置")
        self.status.setText("")
        self._testing = False

    def _preset(self, p):
        name, base, model, placeholder = p
        self.base.setText(base)
        self.model.setText(model)
        if placeholder and not self.key.text().strip():
            self.key.setText(placeholder)
        self.status.setText(f"已填好「{name}」的接口地址和模型名"
                            + ("；本地 Ollama 不校验 Key，填 ollama 就行"
                               if placeholder else "；再把 API Key 粘到上面"))

    def _toggle_eye(self):
        hidden = self.key.echoMode() == QtWidgets.QLineEdit.EchoMode.Password
        self.key.setEchoMode(QtWidgets.QLineEdit.EchoMode.Normal if hidden
                             else QtWidgets.QLineEdit.EchoMode.Password)
        self.eye.set_glyph(G.EYE_OFF if hidden else G.EYE)

    def _save(self):
        if self._testing:
            return
        key = self.key.text().strip()
        base = self.base.text().strip()
        model = self.model.text().strip()
        if not key:
            self.status.setText("API Key 还没填")
            return
        if not base or not model:
            self.status.setText("接口地址和模型名都要填")
            return
        self.ctx.translate.save_settings(key, base, model)
        self._testing = True
        self.status.setText("正在测试连接…")
        self.ctx.translate.probe()

    def _on_probe(self, ok: bool, msg: str):
        self._testing = False
        if ok:
            self.status.setText("测试通过：" + msg)
            self.configured.emit()
        else:
            self.status.setText("测试失败：" + msg + "（设置已保存，可改了再试）")


class TranslatePage(Page):
    key, glyph, title, height = "trans", G.TRANSLATE, "翻译", 330

    def __init__(self, ctx):
        super().__init__(ctx)
        self.req = -1
        self._pending = ""
        self._dismissed = False
        self.input = TextEdit("输入中文或英文，自动互译")
        self.input.setFixedHeight(86)
        self.input.focus_wanted.connect(self.want_focus)
        self.input.submit.connect(self.go)
        go = PillButton("翻译", G.TRANSLATE, height=30, primary=True)
        go.clicked.connect(self.go)
        clipb = PillButton("翻译剪贴板", G.CLIP, height=30)
        clipb.clicked.connect(lambda: ctx.actions.translate_clipboard(show_page=True))
        self.cfg_btn = IconButton(G.GEAR, 30, 13, "配置翻译模型")
        self.cfg_btn.clicked.connect(self.show_setup)
        self.copy = IconButton(G.COPY, 30, 13, "复制译文")
        self.copy.clicked.connect(self._copy)
        self.out_card = Card(radius=16)
        self.out = QtWidgets.QLabel()
        self.out.setWordWrap(True)
        self.out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.out.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.out.setFont(ui_font(15, W.Medium))
        sc = ScrollArea()
        lay = QtWidgets.QVBoxLayout(sc.inner)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.out)
        lay.addStretch(1)
        self.state = Label("", 11, level=3)
        self.out_card.setLayout(vbox(hbox(self.state, None, self.copy),
                                     (sc, 1), spacing=2, margins=(14, 6, 8, 10)))
        # 中英混排：不猜方向，弹出两个按钮让用户选
        self.to_zh = PillButton("译成中文", G.TRANSLATE, height=28)
        self.to_en = PillButton("译成英文", G.TRANSLATE, height=28)
        self.to_zh.clicked.connect(lambda: self._pick("zh"))
        self.to_en.clicked.connect(lambda: self._pick("en"))
        self.choice = QtWidgets.QWidget()
        self.choice.setLayout(hbox(Label("中英混排，译成：", 12, level=2),
                                   self.to_zh, self.to_en, None, spacing=6))
        self.choice.hide()

        self.body = QtWidgets.QWidget()
        self.body.setLayout(vbox(self.input, hbox(go, clipb, None, self.cfg_btn, spacing=6),
                                 self.choice, (self.out_card, 1), spacing=8))

        # 模型配置引导：没配 Key 时自动出现
        self.setup = ModelSetup(ctx, self.want_focus)
        self.setup.closed.connect(self._dismiss)
        self.setup.configured.connect(self._show_text)
        self.setLayout(vbox((self.body, 1), (self.setup, 1), spacing=0))

        theme.changed.connect(self._style)
        self._style()
        ctx.translate.delta.connect(self._delta)
        ctx.translate.finished.connect(self._done)
        ctx.translate.failed.connect(self._fail)
        self._buf = ""
        # 输入框右上角的清空按钮（有内容时才出现）
        self.clear_btn = IconButton(G.CLOSE, 24, 10, "清空", self.input)
        self.clear_btn.clicked.connect(self._clear_all)
        self.clear_btn.hide()
        self.input.textChanged.connect(self._sync_clear)
        self.input.installEventFilter(self)

        if ctx.translate.has_key():
            self._show_text()
        else:
            self.show_setup()

    # ---------------- 模型配置引导 ----------------
    def show_setup(self):
        """打开模型配置引导：齿轮按钮 / 没配 Key 时自动 / 翻译热键发现没配 Key。"""
        self._dismissed = False
        self.setup.reload()
        self.setup.show()
        self.body.hide()

    def _dismiss(self):
        self._dismissed = True
        self._show_text()

    def _show_text(self):
        self.setup.hide()
        self.body.show()

    def on_show(self):
        super().on_show()
        if not self._dismissed and not self.ctx.translate.has_key():
            self.show_setup()

    # ---------------- 翻译 ----------------
    def ask_direction(self, text: str):
        """中英混排：不自动翻译，弹出「译成中文 / 译成英文」让用户选。"""
        self.ctx.translate.cancel()
        self.req = -1
        self._pending = text
        if self.input.toPlainText().strip() != text.strip():
            self.input.setPlainText(text)
        self._buf = ""
        self.out.setText("")
        self.state.setText("检测到中英混排，请选择翻译方向")
        self.choice.show()

    def _pick(self, target: str):
        text = self._pending or self.input.toPlainText().strip()
        self.choice.hide()
        self._pending = ""
        if text:
            self.ctx.actions.translate_text(text, show_page=True, target=target)

    def _sync_clear(self):
        self.clear_btn.setVisible(bool(self.input.toPlainText().strip()))
        self._place_clear()

    def _place_clear(self):
        self.clear_btn.move(self.input.width() - self.clear_btn.width() - 8, 6)
        self.clear_btn.raise_()

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() == QtCore.QEvent.Type.Resize:
            self._place_clear()
        return False

    def _clear_all(self):
        self.ctx.translate.cancel()
        self.req = -1
        self._pending = ""
        self.choice.hide()
        self.input.clear()
        self.out.setText("")
        self.state.setText("")

    def _style(self):
        self.out.setStyleSheet(f"color:{theme.qss_color(theme.text())};background:transparent")

    def go(self):
        txt = self.input.toPlainText().strip()
        if txt:
            self.ctx.actions.translate_text(txt, show_page=True)

    def start(self, text: str, req: int, target: str = "zh"):
        self._show_text()
        self.choice.hide()
        self._pending = ""
        if self.input.toPlainText().strip() != text.strip():
            self.input.setPlainText(text)
        self.req = req
        self._buf = ""
        self.out.setText("")
        self.state.setText(f"正在译成{'英文' if target == 'en' else '中文'}…")

    def _delta(self, rid, piece):
        if rid == self.req:
            self._buf += piece
            self.out.setText(self._buf)

    def _done(self, rid, text):
        if rid == self.req:
            self.out.setText(text)
            self.state.setText("")

    def _fail(self, rid, err):
        if rid == self.req:
            self.state.setText("")
            self.out.setText(f"翻译失败：{err}")

    def _copy(self):
        QtGui.QGuiApplication.clipboard().setText(self.out.text())
        self.state.setText("已复制")
