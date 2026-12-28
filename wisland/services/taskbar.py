# -*- coding: utf-8 -*-
"""任务栏窗口条的数据源。

顺序与运行状态直接读系统任务栏（UIAutomation 的 MSTaskListWClass 节点），窗口句柄 / 图标 /
标题来自 WindowService；两者按「aid 里的 exe 路径 → 包族名 / 窗口 AUMID → exe 文件描述」匹配，
explorer 这类对不上的用别名表兜住。读不到任务栏时退回「固定项目录 + 窗口列表」的近似方案。

collect() 在后台线程里跑（UIA 是 COM 对象，每个线程各自创建、用完即弃）。
"""
from __future__ import annotations

import ctypes
import os
import re
import threading
import time
import traceback
import uuid
from ctypes import wintypes as W

from PySide6 import QtCore, QtGui

from ..core.bg import run_hidden
from ..core.config import expand
from .system import WindowService

_u32 = ctypes.windll.user32
_gdi = ctypes.windll.gdi32
_shell32 = ctypes.windll.shell32
_ver = ctypes.windll.version
_ole32 = ctypes.windll.ole32

_PINNED_DIR = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Internet Explorer",
                           "Quick Launch", "User Pinned", "TaskBar")
_TASKLIST_CLASS = "MSTaskListWClass"
_CT_BUTTON = 50000
_INVOKE_PATTERN = 10000
_SRCCOPY = 0x00CC0020

# 任务栏按钮的 AUMID -> 进程名（窗口自己没写 AUMID、文件描述也对不上的那几个）
_ALIAS = {"Microsoft.Windows.Explorer": "explorer.exe"}

# 没有目标 exe 的外壳快捷方式（任务栏固定项）-> 进程名
_SHELL_LNK = {"file explorer": "explorer.exe", "explorer": "explorer.exe", "文件资源管理器": "explorer.exe"}

# 按钮名末尾的「- 1 个运行窗口」/「- 2 running windows」
_COUNT_RE = re.compile(r"-\s*(\d+)\s*(?:个)?\s*(?:运行)?(?:窗口|windows?)\s*$", re.I)

# 任务栏按钮抠图标失败后的冷却（秒）：失败一次就不再每秒重抓屏
_GRAB_COOLDOWN_S = 30.0


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]


class _PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("ptr", ctypes.c_void_p)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                ("biSizeImage", W.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


_u32.FindWindowW.restype = W.HWND
_u32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
_u32.GetDpiForWindow.restype = ctypes.c_uint
_u32.GetDpiForWindow.argtypes = [W.HWND]
_u32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
_u32.GetThreadDpiAwarenessContext.argtypes = []
_u32.GetAwarenessFromDpiAwarenessContext.restype = ctypes.c_int
_u32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_u32.GetDC.restype = ctypes.c_void_p
_u32.GetDC.argtypes = [ctypes.c_void_p]
_u32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

_gdi.CreateCompatibleDC.restype = ctypes.c_void_p
_gdi.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
_gdi.CreateCompatibleBitmap.restype = ctypes.c_void_p
_gdi.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
_gdi.SelectObject.restype = ctypes.c_void_p
_gdi.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_gdi.BitBlt.restype = ctypes.c_int
_gdi.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
_gdi.GetDIBits.restype = ctypes.c_int
_gdi.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
_gdi.DeleteObject.argtypes = [ctypes.c_void_p]
_gdi.DeleteDC.argtypes = [ctypes.c_void_p]

_shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
_shell32.SHGetPropertyStoreForWindow.argtypes = [W.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]

_ver.GetFileVersionInfoSizeW.restype = ctypes.c_uint
_ver.GetFileVersionInfoSizeW.argtypes = [W.LPCWSTR, ctypes.POINTER(W.DWORD)]
_ver.GetFileVersionInfoW.restype = ctypes.c_int
_ver.GetFileVersionInfoW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p]
_ver.VerQueryValueW.restype = ctypes.c_int
_ver.VerQueryValueW.argtypes = [ctypes.c_void_p, W.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                ctypes.POINTER(ctypes.c_uint)]

_ole32.CoInitializeEx.restype = ctypes.c_long
_ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
_ole32.CoUninitialize.restype = None
_ole32.CoUninitialize.argtypes = []

_IID_IPropertyStore = _GUID()
_PKEY_AUMID = _PROPERTYKEY()


def _mkguid(s: str) -> _GUID:
    u = uuid.UUID(s)
    g = _GUID()
    g.Data1, g.Data2, g.Data3 = u.time_low, u.time_mid, u.time_hi_version
    g.Data4 = (ctypes.c_ubyte * 8)(*u.bytes[8:])
    return g


_IID_IPropertyStore = _mkguid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
_PKEY_AUMID.fmtid = _mkguid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
_PKEY_AUMID.pid = 5

_GetValue = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_DESC_CACHE: dict[str, str] = {}


def _win_aumid(hwnd: int) -> str:
    """窗口自己声明的 AppUserModelID（只有部分应用写，例如 Chrome）。"""
    try:
        store = ctypes.c_void_p()
        if _shell32.SHGetPropertyStoreForWindow(W.HWND(int(hwnd)), ctypes.byref(_IID_IPropertyStore),
                                                ctypes.byref(store)) != 0 or not store.value:
            return ""
        vtbl = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        pv = _PROPVARIANT()
        if _GetValue(vtbl[5])(store, ctypes.byref(_PKEY_AUMID), ctypes.byref(pv)) != 0:
            return ""
        if pv.vt == 31 and pv.ptr:                      # VT_LPWSTR
            return ctypes.cast(pv.ptr, ctypes.c_wchar_p).value or ""
    except Exception:  # noqa: BLE001
        pass
    return ""


def _ver_query(path: str, name: str) -> str:
    size = _ver.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ""
    buf = ctypes.create_string_buffer(size)
    if not _ver.GetFileVersionInfoW(path, 0, size, buf):
        return ""
    ptr, ln = ctypes.c_void_p(), ctypes.c_uint()
    if not _ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(ln)):
        return ""
    arr = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32))
    for i in range(max(1, ln.value // 4)):
        lang, cp = arr[i] & 0xFFFF, (arr[i] >> 16) & 0xFFFF
        p2, l2 = ctypes.c_void_p(), ctypes.c_uint()
        key = "\\StringFileInfo\\%04x%04x\\%s" % (lang, cp, name)
        if _ver.VerQueryValueW(buf, key, ctypes.byref(p2), ctypes.byref(l2)) and p2.value:
            return ctypes.cast(p2, ctypes.c_wchar_p).value or ""
    return ""


def _file_desc(path: str) -> str:
    """exe 的文件描述 / 产品名（任务栏按钮显示名的主要来源）。"""
    if not path:
        return ""
    key = path.lower()
    if key in _DESC_CACHE:
        return _DESC_CACHE[key]
    val = ""
    if os.path.isfile(path):
        for name in ("FileDescription", "ProductName"):
            try:
                val = _ver_query(path, name)
            except Exception:  # noqa: BLE001
                val = ""
            if val:
                break
    _DESC_CACHE[key] = val
    return val


def _grab(x: int, y: int, w: int, h: int) -> QtGui.QImage | None:
    """抓屏幕上一小块（GDI，不依赖 Qt 的 GUI 线程）。"""
    if w <= 0 or h <= 0:
        return None
    hdc = _u32.GetDC(None)
    if not hdc:
        return None
    mem = bmp = old = None
    try:
        mem = _gdi.CreateCompatibleDC(hdc)
        bmp = _gdi.CreateCompatibleBitmap(hdc, w, h)
        if not mem or not bmp:
            return None
        old = _gdi.SelectObject(mem, bmp)
        if not _gdi.BitBlt(mem, 0, 0, w, h, hdc, x, y, _SRCCOPY):
            return None
        info = _BITMAPINFOHEADER()
        info.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        info.biWidth, info.biHeight = w, -h              # 负数 = 自上而下
        info.biPlanes, info.biBitCount, info.biCompression = 1, 32, 0
        buf = ctypes.create_string_buffer(w * h * 4)
        if not _gdi.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(info), 0):
            return None
        return QtGui.QImage(bytes(buf), w, h, w * 4, QtGui.QImage.Format.Format_ARGB32).copy()
    except Exception:  # noqa: BLE001
        return None
    finally:
        if old:
            _gdi.SelectObject(mem, old)
        if bmp:
            _gdi.DeleteObject(bmp)
        if mem:
            _gdi.DeleteDC(mem)
        _u32.ReleaseDC(None, hdc)


def _icon_from_button(img: QtGui.QImage) -> QtGui.QImage | None:
    """从任务栏按钮的截图里抠出图标：按外圈背景色做色键，再取不透明区域的包围盒。"""
    w, h = img.width(), img.height()
    if w < 16 or h < 16:
        return None
    src = img.convertToFormat(QtGui.QImage.Format.Format_RGB32)
    try:
        raw = bytes(src.constBits())
    except Exception:  # noqa: BLE001
        raw = bytes(src.bits())
    stride = src.bytesPerLine()

    def px(x: int, y: int) -> tuple[int, int, int]:
        o = y * stride + x * 4
        return raw[o + 2], raw[o + 1], raw[o]              # (r, g, b)

    samples = [px(x, y) for x in range(1, w - 1, max(1, (w - 2) // 10)) for y in (1, h - 2)]
    samples += [px(x, y) for y in range(1, h - 1, max(1, (h - 2) // 10)) for x in (1, w - 2)]
    if not samples:
        return None
    bg = tuple(sorted(s[i] for s in samples)[len(samples) // 2] for i in range(3))
    top, bottom = 2, int(h * 0.80)                        # 底部留给运行指示条
    left, right = 2, w - 2
    if bottom - top < 8 or right - left < 8:
        return None
    out = bytearray(w * h * 4)
    minx = miny = 10 ** 9
    maxx = maxy = -1
    for y in range(top, bottom):
        for x in range(left, right):
            r, g, b = px(x, y)
            d = max(abs(r - bg[0]), abs(g - bg[1]), abs(b - bg[2]))
            a = 0 if d <= 14 else (255 if d >= 46 else int((d - 14) * 255 / 32))
            o = (y * w + x) * 4
            out[o], out[o + 1], out[o + 2], out[o + 3] = b, g, r, a
            if a >= 128:
                minx, maxx = min(minx, x), max(maxx, x)
                miny, maxy = min(miny, y), max(maxy, y)
    if maxx < 0:
        return None
    bw, bh = maxx - minx + 1, maxy - miny + 1
    if bw < 8 or bh < 8 or bw > (right - left) * 0.98 or bh > (bottom - top) * 0.98:
        return None                                          # 整片都是背景色 / 噪声：放弃
    x0, y0 = max(0, minx - 1), max(0, miny - 1)
    x1, y1 = min(w, maxx + 2), min(h, maxy + 2)
    cw, ch = x1 - x0, y1 - y0
    crop = bytearray(cw * ch * 4)
    for y in range(ch):
        so = ((y0 + y) * w + x0) * 4
        crop[y * cw * 4:(y + 1) * cw * 4] = out[so:so + cw * 4]
    return QtGui.QImage(bytes(crop), cw, ch, cw * 4, QtGui.QImage.Format.Format_ARGB32).copy()


def _gdi_scale(hwnd) -> float:
    """UIA / GetWindowRect 用的是本进程的坐标系，GDI 抓屏用物理像素。

    进程没有声明 DPI 感知时，前者被系统按 96 DPI 虚拟化（1536x864 之于 1920x1080），
    这里换算回物理像素；已声明感知的进程坐标本身就是物理像素。
    """
    try:
        dpi = _u32.GetDpiForWindow(hwnd)
    except Exception:  # noqa: BLE001
        return 1.0
    if not dpi:
        return 1.0
    try:
        aw = _u32.GetAwarenessFromDpiAwarenessContext(_u32.GetThreadDpiAwarenessContext())
    except Exception:  # noqa: BLE001
        aw = 2
    return 1.0 if aw != 0 else dpi / 96.0

def _rect_hits(rect, avoid) -> bool:
    if not avoid:
        return False
    x0, y0, x1, y1 = rect
    ax, ay, aw, ah = avoid
    return not (x1 <= ax or x0 >= ax + aw or y1 <= ay or y0 >= ay + ah)


def _same_app(key: str, w: dict) -> bool:
    """固定项（目标 exe 路径或进程名）是否就是这个窗口所属的应用。"""
    path = (w.get("path") or "").lower()
    if not path:
        return False
    if "\\" in key:
        return path == key or os.path.basename(path) == os.path.basename(key)
    return os.path.basename(path) == key

def _split_name(name: str) -> tuple[str, int]:
    """按钮名 -> (显示名, 运行窗口数)。没有「N 个运行窗口」后缀时数量为 0。"""
    name = (name or "").strip()
    m = _COUNT_RE.search(name)
    if m:
        return name[:m.start()].strip(), int(m.group(1))
    return name, 0


def _match(aid: str, disp: str, w: dict) -> bool:
    """任务栏按钮（aid / 显示名）是否就是窗口 w 所属的应用。"""
    aid = (aid or "").strip()
    disp = (disp or "").strip()
    if not aid:
        return False
    path = (w.get("path") or "")
    low = path.lower()
    base = os.path.basename(path).lower()
    # 1) aid 是 exe 路径（可能带 {已知文件夹 GUID}\ 前缀）
    if "\\" in aid or aid.lower().endswith(".exe"):
        tail = aid.split("}", 1)[-1] if aid.startswith("{") else aid
        tail = tail.lstrip("\\").lower()
        return bool(tail) and (low == tail or low.endswith("\\" + tail)
                               or base == os.path.basename(tail))
    # 2) Store 应用：Name_PublisherId!App —— 窗口路径里带包名与发布者 ID
    if "!" in aid:
        fam = aid.split("!", 1)[0]
        if "_" in fam:
            nm, pub = fam.rsplit("_", 1)
            if pub and nm and pub.lower() in low and nm.lower() in low:
                return True
    # 3) 窗口自己声明的 AUMID
    if w.get("aumid") and w["aumid"].lower() == aid.lower():
        return True
    # 4) 别名表
    alias = _ALIAS.get(aid)
    if alias and base == alias:
        return True
    # 5) exe 的文件描述 / 产品名 / 文件名
    d = (w.get("desc") or "").strip().lower()
    if d and disp and d == disp.lower():
        return True
    if disp and base in (disp.lower() + ".exe", disp.lower()):
        return True
    return False


class _Com:
    """在当前线程初始化 COM（UIA 需要），退出时配对释放。"""

    def __enter__(self):
        self.hr = _ole32.CoInitializeEx(None, 2)          # COINIT_APARTMENTTHREADED
        return self.hr in (0, 1)

    def __exit__(self, *exc):
        if self.hr in (0, 1):
            _ole32.CoUninitialize()
        return False


def _uia():
    import comtypes.client

    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as UIA
    return comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation), UIA


def _tasklist(uia, UIA):
    """任务栏里「运行中的应用程序」节点；找不到返回 None。"""
    tray = _u32.FindWindowW("Shell_TrayWnd", None)
    if not tray:
        return None
    root = uia.ElementFromHandle(tray)
    return root.FindFirst(UIA.TreeScope_Descendants,
                          uia.CreatePropertyCondition(UIA.UIA_ClassNamePropertyId, _TASKLIST_CLASS))


class TaskbarService(QtCore.QObject):
    """任务栏窗口条的数据源。collect() 在后台线程调用，返回要显示的条目。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._wins = WindowService()
        self._lock = threading.Lock()
        self._icons: dict[str, QtGui.QImage] = {}      # aid -> 上次成功抠到的图标
        self._miss: dict[str, float] = {}              # aid -> 上次抠图失败的时刻（冷却用）
        self._app_path_cache: dict[str, str] = {}     # aid / 显示名 -> 能取到图标的路径
        self._pin_map: dict[str, str] | None = None    # 任务栏固定项 显示名(小写) -> .lnk
        self._lnk: dict[str, str] = {}                 # .lnk -> 目标 exe（兜底模式用）

    # ---------------- 对外 ----------------
    def collect(self, avoid=None) -> list[dict]:
        with self._lock:
            buttons = None
            try:
                buttons = self._read_buttons()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            if buttons:
                return self._from_buttons(buttons, avoid)
            return self._fallback()

    def invoke(self, aid: str) -> bool:
        """按任务栏按钮（等同鼠标点它）：启动未运行的应用 / 切到已运行的应用。"""
        with self._lock:
            try:
                with _Com():
                    uia, UIA = _uia()
                    lst = _tasklist(uia, UIA)
                    if lst is None:
                        return False
                    el = lst.FindFirst(UIA.TreeScope_Descendants,
                                       uia.CreatePropertyCondition(UIA.UIA_AutomationIdPropertyId, aid))
                    if el is None:
                        return False
                    pat = el.GetCurrentPattern(_INVOKE_PATTERN)
                    if not pat:
                        return False
                    pat.QueryInterface(UIA.IUIAutomationInvokePattern).Invoke()
                    return True
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                return False

    # ---------------- 任务栏 ----------------
    def _read_buttons(self):
        with _Com():
            uia, UIA = _uia()
            tray = _u32.FindWindowW("Shell_TrayWnd", None)
            if not tray:
                return None
            root = uia.ElementFromHandle(tray)
            lst = root.FindFirst(UIA.TreeScope_Descendants,
                                uia.CreatePropertyCondition(UIA.UIA_ClassNamePropertyId, _TASKLIST_CLASS))
            if lst is None:
                return None
            scale = _gdi_scale(tray)                    # 换算成物理像素，后面抓屏用
            btns = lst.FindAll(UIA.TreeScope_Descendants,
                               uia.CreatePropertyCondition(UIA.UIA_ControlTypePropertyId, _CT_BUTTON))
            out = []
            for i in range(btns.Length):
                b = btns.GetElement(i)
                r = b.CurrentBoundingRectangle
                out.append({"name": b.CurrentName or "", "aid": b.CurrentAutomationId or "",
                            "rect": (int(r.left * scale), int(r.top * scale),
                                     int(r.right * scale), int(r.bottom * scale))})
            return out or None

    def _from_buttons(self, buttons: list[dict], avoid) -> list[dict]:
        wins = self._wins.list_windows()
        for w in wins:
            w["aumid"] = _win_aumid(w["hwnd"])
            w["desc"] = _file_desc(w.get("path") or "")
        pool = list(wins)
        items = []
        for b in buttons:
            disp, count = _split_name(b["name"])
            mine = [w for w in pool if _match(b["aid"], disp, w)]
            for w in mine:
                pool.remove(w)
            items.append({"b": b, "disp": disp, "count": count, "wins": mine})
        # 已知在运行却没匹配上窗口的按钮：数量与剩下的窗口数正好对得上就按顺序补齐
        pending = [it for it in items if not it["wins"] and it["count"] > 0]
        if pending and pool and sum(it["count"] for it in pending) == len(pool):
            for it in pending:
                it["wins"] = pool[:it["count"]]
                del pool[:it["count"]]
        entries = []
        for it in items:
            if it["wins"]:
                entries.extend(self._window_entry(w) for w in it["wins"])
            else:
                entries.append(self._app_entry(it["b"], it["disp"], it["count"], avoid))
        entries.extend(self._window_entry(w) for w in pool)     # 没匹配上的窗口追加在末尾
        return entries

    def _window_entry(self, w: dict) -> dict:
        path = w.get("path") or ""
        return {"key": ("w", int(w["hwnd"])), "kind": "window", "title": w.get("title") or w.get("exe") or "",
                "icon": w.get("icon"), "running": True, "active": bool(w.get("active")),
                "hwnd": int(w["hwnd"]), "aid": "", "path": path,
                # 排序用的稳定标识：hwnd 每次启动都变，所以用 exe 路径 / 进程名 / 标题
                "oid": "w:" + (path or w.get("exe") or w.get("title") or str(w["hwnd"])).lower()}

    def _app_entry(self, b: dict, disp: str, count: int, avoid) -> dict:
        """没有窗口的按钮：固定未运行，或在运行但没匹配到窗口（此时只剩一个应用图标）。"""
        aid = b.get("aid") or ""
        icon = self._icons.get(aid)
        if icon is None and not _rect_hits(b["rect"], avoid):
            now = time.monotonic()
            if now - self._miss.get(aid, -1e9) >= _GRAB_COOLDOWN_S:
                x0, y0, x1, y1 = b["rect"]
                shot = _grab(x0, y0, x1 - x0, y1 - y0)
                got = _icon_from_button(shot) if shot is not None else None
                if got is not None:
                    icon = got
                    self._icons[aid] = got
                    self._miss.pop(aid, None)
                else:
                    self._miss[aid] = now          # 抠不出来：冷却一段时间，别每秒都抓屏
        return {"key": ("a", aid or disp), "kind": "app", "title": disp, "icon": icon,
                "running": count > 0, "active": False, "hwnd": 0, "aid": aid,
                "path": self._app_path(aid, disp), "oid": "a:" + (aid or disp).lower()}

    def _pinned_map(self) -> dict[str, str]:
        if self._pin_map is None:
            self._pin_map = {name.lower(): lnk for name, lnk in self._pinned_links()}
        return self._pin_map

    def _app_path(self, aid: str, disp: str) -> str:
        """给没窗口的按钮找一个能取到图标的路径：aid 本身是路径，或同名的任务栏固定项。"""
        key = (aid or disp).lower()
        if key in self._app_path_cache:
            return self._app_path_cache[key]
        out = ""
        if aid and ("\\" in aid or "/" in aid) and os.path.exists(aid):
            out = aid
        else:
            lnk = self._pinned_map().get(disp.strip().lower())
            if lnk:
                tgt = expand(self._lnk_target(lnk))
                out = tgt if tgt and os.path.exists(tgt) else lnk
        self._app_path_cache[key] = out
        return out

    # ---------------- 兜底：固定项目录 + 窗口列表 ----------------
    def _fallback(self) -> list[dict]:
        wins = self._wins.list_windows()
        entries = []
        for name, lnk in self._pinned_links():
            target = expand(self._lnk_target(lnk))
            key = target.lower() if target else _SHELL_LNK.get(name.lower(), "")
            if key and any(_same_app(key, w) for w in wins):
                continue                                   # 已经有窗口了，不重复显示
            entries.append({"key": ("p", lnk), "kind": "app", "title": name, "icon": None,
                            "running": False, "active": False, "hwnd": 0, "aid": "", "path": lnk,
                            "oid": "p:" + lnk.lower()})
        entries.extend(self._window_entry(w) for w in wins)
        return entries

    def _pinned_links(self) -> list[tuple[str, str]]:
        out = []
        try:
            for f in sorted(os.listdir(_PINNED_DIR)):
                if f.lower().endswith(".lnk"):
                    out.append((os.path.splitext(f)[0], os.path.join(_PINNED_DIR, f)))
        except OSError:
            pass
        return out

    def _lnk_target(self, lnk: str) -> str:
        if lnk in self._lnk:
            return self._lnk[lnk]
        target = ""
        try:
            r = run_hidden(["powershell", "-NoProfile", "-Command",
                            f"(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}').TargetPath"], timeout=8)
            if r.stdout:
                target = r.stdout.decode("utf-8", "ignore").strip().splitlines()[0]
        except Exception:  # noqa: BLE001
            target = ""
        self._lnk[lnk] = target
        return target
