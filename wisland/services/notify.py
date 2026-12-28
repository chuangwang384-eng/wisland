# -*- coding: utf-8 -*-
"""消息提醒：QQ / 微信 / 企业微信。

两个来源：
  A. 轮询 Windows 通知数据库 wpndatabase.db（只读），新出现的 toast 按 PrimaryId 前缀映射。
  B. UI 收到 HSHELL_FLASH 时调用 on_flash(hwnd)，按进程名映射（8 秒内同类去重）。

隐私：不对外暴露消息正文；QQ / 微信 / 企业微信 仅可选带 "sender"（toast 第一行文字）。
"""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import sqlite3
import threading
import time
import winreg
from ctypes import wintypes

from PySide6 import QtCore

from wisland.core.bg import launch, run_bg, run_hidden, ui
from wisland.core.config import cfg, expand

WPN_DB = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db")
POLL_MS = 1500
FLASH_DEDUPE_S = 8.0
HISTORY_MAX = 50
KINDS = ("qq", "wechat", "wecom")

_FILETIME_EPOCH_DIFF = 116444736000000000  # 1601 -> 1970，单位 100ns


def filetime_to_epoch(ft) -> float:
    try:
        ft = int(ft)
    except (TypeError, ValueError):
        return time.time()
    if ft <= 0:
        return time.time()
    return (ft - _FILETIME_EPOCH_DIFF) / 1e7


_TEXT_RE = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S | re.I)


def toast_first_text(payload) -> str:
    """toast XML 的第一个 <text>（通常是发送者 / 群名）。解析失败返回空串。"""
    try:
        s = payload.decode("utf-8", "replace") if isinstance(payload, (bytes, bytearray)) else str(payload or "")
        m = _TEXT_RE.search(s)
        if not m:
            return ""
        t = re.sub(r"<[^>]+>", "", m.group(1))
        t = (t.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
             .replace("&apos;", "'").replace("&amp;", "&")).strip()
        return t[:40]
    except Exception:  # noqa: BLE001
        return ""


# ---------------- hwnd -> exe ----------------

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                  ctypes.POINTER(wintypes.DWORD)]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def exe_of_hwnd(hwnd: int) -> str:
    """窗口句柄 -> 小写 exe 文件名（失败返回空串）。"""
    try:
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(wintypes.HWND(int(hwnd)), ctypes.byref(pid))
        if not pid.value:
            return ""
        h = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if h:
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if _kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    return os.path.basename(buf.value).lower()
            finally:
                _kernel32.CloseHandle(h)
        try:
            import psutil
            return psutil.Process(pid.value).name().lower()
        except Exception:  # noqa: BLE001
            return ""
    except Exception:  # noqa: BLE001
        return ""


# ---------------- 裸 exe 名 -> 真实路径 ----------------

_exe_cache: dict[str, str] = {}
_start_menu_cache: dict[str, str] | None = None


def _exe_from_process(exe: str) -> str:
    try:
        import psutil
        for p in psutil.process_iter(["name", "exe"]):
            if (p.info.get("name") or "").lower() != exe:
                continue
            path = p.info.get("exe")
            if path and os.path.isfile(path):
                return path
    except Exception:  # noqa: BLE001
        pass
    return ""


def _exe_from_app_paths(exe: str) -> str:
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                val, _ = winreg.QueryValueEx(k, "")
                val = expand(val)
                if os.path.isfile(val):
                    return val
        except OSError:
            continue
    return ""


def _start_menu_targets() -> dict[str, str]:
    """开始菜单里所有 .lnk 的目标路径（按 exe 文件名小写索引），一次 PowerShell 扫完。"""
    global _start_menu_cache
    if _start_menu_cache is not None:
        return _start_menu_cache
    out: dict[str, str] = {}
    script = (
        "$sh = New-Object -ComObject WScript.Shell; "
        "foreach ($d in @(\"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\", "
        "\"$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\")) { "
        "Get-ChildItem $d -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object { "
        "$t = $sh.CreateShortcut($_.FullName).TargetPath; if ($t) { $t } } }"
    )
    try:
        r = run_hidden(["powershell", "-NoProfile", "-Command", script], timeout=20)
        raw = r.stdout or b""
        text = ""
        for enc in ("utf-8", "gbk"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            text = raw.decode("utf-8", "ignore")
        for line in text.splitlines():
            line = line.strip()
            if line and os.path.isfile(line):
                out.setdefault(os.path.basename(line).lower(), line)
    except Exception:  # noqa: BLE001
        pass
    _start_menu_cache = out
    return out


def resolve_exe(exe: str) -> str:
    """裸 exe 名 -> 本机真实路径：运行中的进程 → 注册表 App Paths → 开始菜单快捷方式。找不到返回空串。"""
    exe = (exe or "").strip().lower()
    if not exe:
        return ""
    if exe in _exe_cache:
        return _exe_cache[exe]
    found = _exe_from_process(exe) or _exe_from_app_paths(exe) or _start_menu_targets().get(exe, "")
    _exe_cache[exe] = found
    return found


# ---------------- service ----------------

class NotifyService(QtCore.QObject):
    notified = QtCore.Signal(dict)        # {kind, name, source:'toast'|'flash', time, [sender]}
    counts_changed = QtCore.Signal(dict)  # {kind: n}
    notice = QtCore.Signal(str)           # 给灵动岛的提示（打不开应用之类）

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)  # 让 bg 的 invoker 在主线程创建（否则 on_done 回调发不回来）
        self.counts: dict[str, int] = {}
        self.history: list[dict] = []
        self._last_by_kind: dict[str, float] = {}
        self._max_id: int | None = None
        self._busy = False
        self._lock = threading.Lock()
        self._running = False

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)

    # ---------- lifecycle ----------
    def start(self):
        self._running = True
        self._timer.start()
        self._tick()
        run_bg(self._ensure_open_paths)      # 把 notify.open.* 补成真实路径（找到才写回配置）

    def stop(self):
        self._running = False
        self._timer.stop()

    # ---------- public ----------
    def clear(self, kind: str):
        if self.counts.get(kind):
            self.counts[kind] = 0
            self.counts_changed.emit(dict(self.counts))

    def open(self, kind: str):
        name = self._kind_name(kind)
        path = self._resolve_path(kind)
        if not path:
            self.notice.emit(f"没找到{name}，请在 config.json 里填 notify.open.{kind}")
            self.clear(kind)
            return
        opener = getattr(self, "opener", None)     # app.py 注入：已打开则切换窗口
        ok = (opener(expand(path)) != "failed") if opener is not None else launch(expand(path))
        if not ok:
            self.notice.emit(f"没能打开{name}：{path}")
        self.clear(kind)

    def on_flash(self, hwnd: int):
        try:
            exe = exe_of_hwnd(int(hwnd))
            if not exe:
                return
            m = (cfg.get("notify.flash_processes") or {}).get(exe)
            if not m:
                return
            kind = m.get("kind", exe)
            now = time.time()
            if now - self._last_by_kind.get(kind, 0) < FLASH_DEDUPE_S:
                return
            self._emit({"kind": kind, "name": m.get("name", kind), "source": "flash", "time": now})
        except Exception:  # noqa: BLE001
            pass

    # ---------- 路径解析 ----------
    @staticmethod
    def _kind_exe(kind: str) -> str:
        return next((exe for exe, m in (cfg.get("notify.flash_processes") or {}).items()
                     if m.get("kind") == kind), "")

    def _kind_name(self, kind: str) -> str:
        m = (cfg.get("notify.flash_processes") or {}).get(self._kind_exe(kind)) or {}
        return m.get("name") or kind

    def _resolve_path(self, kind: str) -> str:
        """配置里的路径可用就用；否则按 exe 名到本机找一遍，找到就写回配置。"""
        path = expand(cfg.get(f"notify.open.{kind}") or "")
        if path and (os.path.isfile(path) or shutil.which(path)):
            return path
        exe = self._kind_exe(kind)
        if exe:
            found = resolve_exe(exe)
            if found:
                cfg.set(f"notify.open.{kind}", found)
                return found
        return ""

    def _ensure_open_paths(self):
        for kind in KINDS:
            try:
                self._resolve_path(kind)
            except Exception:  # noqa: BLE001
                continue

    # ---------- internal ----------
    def _emit(self, d: dict):
        kind = d["kind"]
        self._last_by_kind[kind] = time.time()
        self.history.insert(0, d)
        del self.history[HISTORY_MAX:]
        self.counts[kind] = self.counts.get(kind, 0) + 1
        self.notified.emit(d)
        self.counts_changed.emit(dict(self.counts))

    @staticmethod
    def _map_handler(primary: str, apps: dict):
        # 前缀后必须是结尾或非字母数字（'Weixin-990…' 命中，'QQExtension_…' 不命中）
        for prefix, m in apps.items():
            if primary and primary.startswith(prefix):
                rest = primary[len(prefix):]
                if not rest or not rest[0].isalnum():
                    return m
        return None

    def _tick(self):
        if self._busy or not self._running:
            return
        self._busy = True
        run_bg(self._poll_db, on_done=self._on_rows, on_error=lambda e: setattr(self, "_busy", False))

    def _query(self, sql: str, args=()):
        uri = "file:" + WPN_DB.replace("\\", "/") + "?mode=ro"
        last = None
        for _ in range(4):
            try:
                con = sqlite3.connect(uri, uri=True, timeout=1.0)
                try:
                    return con.execute(sql, args).fetchall()
                finally:
                    con.close()
            except sqlite3.OperationalError as e:
                last = e
                if "locked" in str(e).lower() or "busy" in str(e).lower():
                    time.sleep(0.15)
                    continue
                raise
        raise last  # type: ignore[misc]

    def _poll_db(self):
        if not os.path.exists(WPN_DB):
            return []
        if self._max_id is None:
            r = self._query("SELECT MAX(Id) FROM Notification")
            self._max_id = int(r[0][0] or 0) if r else 0
            return []
        rows = self._query(
            "SELECT n.Id, h.PrimaryId, n.ArrivalTime, n.Type, n.Payload FROM Notification n "
            "JOIN NotificationHandler h ON h.RecordId = n.HandlerId WHERE n.Id > ? ORDER BY n.Id",
            (self._max_id,))
        if rows:
            self._max_id = max(int(r[0]) for r in rows)
        return rows

    def _on_rows(self, rows):
        self._busy = False
        if not rows:
            return
        apps = cfg.get("notify.toast_apps") or {}
        for _id, primary, arrival, ntype, payload in rows:
            try:
                if str(ntype or "").lower() not in ("toast", ""):
                    continue
                m = self._map_handler(str(primary or ""), apps)
                if not m:
                    continue
                kind = m.get("kind", "other")
                d = {"kind": kind, "name": m.get("name", kind), "source": "toast",
                     "time": filetime_to_epoch(arrival)}
                if kind in KINDS:
                    s = toast_first_text(payload)
                    if s:
                        d["sender"] = s
                self._emit(d)
            except Exception:  # noqa: BLE001
                continue

    # ---------- recent (debug / test) ----------
    def recent_mapped(self, n: int = 3) -> list[dict]:
        """数据库里最近 n 条已映射通知（阻塞，供测试；不含正文）。"""
        apps = cfg.get("notify.toast_apps") or {}
        rows = self._query(
            "SELECT n.Id, h.PrimaryId, n.ArrivalTime, n.Type, n.Payload FROM Notification n "
            "JOIN NotificationHandler h ON h.RecordId = n.HandlerId ORDER BY n.Id DESC LIMIT 500")
        out = []
        for _id, primary, arrival, ntype, payload in rows:
            m = self._map_handler(str(primary or ""), apps)
            if m and str(ntype or "").lower() == "toast":
                d = {"id": _id, "kind": m.get("kind"), "time": filetime_to_epoch(arrival),
                     "sender_len": len(toast_first_text(payload))}
                out.append(d)
                if len(out) >= n:
                    break
        return out
