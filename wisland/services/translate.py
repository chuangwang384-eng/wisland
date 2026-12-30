# -*- coding: utf-8 -*-
"""中英互译：DeepSeek（OpenAI 兼容）流式接口。

方向由调用方给：target="zh"（译成中文）/ target="en"（译成英文）；
默认先用 detect_lang() 判断——纯英文译成中文、纯中文译成英文、中英混排交给用户选。

信号
  delta(int, str)     (请求 id, 新增片段)
  finished(int, str)  (请求 id, 完整译文)
  failed(int, str)    (请求 id, 友好错误信息)
新请求会让上一个在途请求作废（流读取循环中协作检查，之后不再发出它的信号）。
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time

import httpx
from PySide6 import QtCore

from wisland.core.bg import launch, run_bg, ui
from wisland.core.config import DATA_DIR, cfg, expand

HISTORY_PATH = DATA_DIR / "translate_history.json"
HISTORY_MAX = 30
DEFAULT_BASE_URL = "https://api.deepseek.com"
TOTAL_DEADLINE_S = 60.0

_PROMPT_TO_ZH = (
    "你是专业的英译中翻译。把用户给出的文本翻译成简体中文。\n"
    "要求：\n"
    "1. 只输出译文，不加解释、原文、引号或任何前后缀。\n"
    "2. 译文自然、简洁，符合中文表达习惯；保留原文的语气、情绪、时态、否定和疑问。\n"
    "3. 保留原文的段落与换行结构；专有名词、人名使用中文圈通行译法，没有通行译法时音译或保留原文。\n"
    "4. 网络用语与俚语按语境意译。\n"
    "5. 原文省略主语时不擅自补出；句子没说完时保留未完成的语气。\n"
    "6. 如果输入不是英语，也照样翻译成简体中文。"
)

_PROMPT_TO_EN = (
    "你是专业的中译英翻译。把用户给出的文本翻译成英语（美式）。\n"
    "要求：\n"
    "1. 只输出译文，不加解释、原文、引号或任何前后缀。\n"
    "2. 译文地道、自然、简洁，符合英语母语者的表达习惯；保留原文的语气、情绪、时态、否定和疑问。\n"
    "3. 保留原文的段落与换行结构；专有名词、人名用通行英文译法（人名用汉语拼音），没有通行译法时保留原文。\n"
    "4. 网络用语与俚语按语境意译。\n"
    "5. 原文省略主语时按英语习惯补出必要的代词；句子没说完时保留未完成的语气。\n"
    "6. 如果输入不是中文，也照样翻译成英语。"
)


def system_prompt(target: str) -> str:
    return _PROMPT_TO_EN if target == "en" else _PROMPT_TO_ZH


def detect_lang(text: str) -> str:
    """粗判输入语种：'en'（纯英文）/ 'zh'（纯中文，含假名、谚文）/ 'mixed'（中英混排）/ 'none'。

    只要同时出现汉字类字符和拉丁字母就算 mixed，交给用户选方向。
    """
    cjk = latin = 0
    for ch in text or "":
        o = ord(ch)
        if (0x3000 <= o <= 0x30FF or 0x3400 <= o <= 0x4DBF or 0x4E00 <= o <= 0x9FFF
                or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF):
            cjk += 1
        elif ch.isalpha() and o < 0x0250:
            latin += 1
    if cjk and latin:
        return "mixed"
    if cjk:
        return "zh"
    if latin:
        return "en"
    return "none"


class _Cancelled(Exception):
    pass


def friendly_error(e: Exception) -> str:
    """给配置引导 / 翻译结果用的友好报错。不含 Key 本身。"""
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        hints = {400: "请求格式错误", 401: "API Key 无效", 402: "账户余额不足", 403: "无权限",
                 404: "模型名不对（或接口地址填错）", 422: "请求参数错误", 429: "请求过于频繁",
                 500: "服务端出错", 503: "服务繁忙"}
        return hints.get(code, f"HTTP {code}")
    if isinstance(e, httpx.TimeoutException):
        return "请求超时"
    if isinstance(e, httpx.ConnectError):
        return "连不上接口地址（地址填错，或服务没启动）"
    if isinstance(e, TimeoutError):
        return "翻译超时"
    return str(e)[:160] or e.__class__.__name__


class TranslateService(QtCore.QObject):
    delta = QtCore.Signal(int, str)
    finished = QtCore.Signal(int, str)
    failed = QtCore.Signal(int, str)
    probe_done = QtCore.Signal(bool, str)          # 配置引导里的「保存并测试」结果

    def __init__(self, parent=None, record_history: bool = True):
        """record_history=False：只用它翻一段文字，不写进翻译历史（如 GitHub 仓库简介）。"""
        super().__init__(parent)
        ui(lambda: None)  # 确保 bg 回调 invoker 在主线程创建
        self._record = record_history
        self._client: httpx.Client | None = None
        self._client_lock = threading.Lock()
        self._seq = 0
        self._current = 0
        self._imported: dict | None = None
        self.history: list[dict] = self._load_history() if record_history else []

    def start(self):
        pass

    def stop(self):
        self._current = -1  # 作废在途请求
        with self._client_lock:
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:  # noqa: BLE001
                    pass
                self._client = None

    # ---------- settings ----------
    def _settings(self) -> tuple[str, str, str]:
        key = str(cfg.get("translate.api_key") or "").strip()
        base = str(cfg.get("translate.base_url") or "").strip()
        model = str(cfg.get("translate.model") or "").strip()
        if not key:
            imp = self._import_settings()
            key = imp.get("api_key", "")
            base = imp.get("base_url") or base
            model = imp.get("model") or model
        return key, (base or DEFAULT_BASE_URL).rstrip("/"), model or "deepseek-flash"

    def _import_settings(self) -> dict:
        """从 译声 的 config.json 读取 translate.*（仅内存，不写回我们的配置）。"""
        if self._imported is not None:
            return self._imported
        out: dict = {}
        path = expand(cfg.get("translate.import_from") or "")
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    t = (json.load(f) or {}).get("translate") or {}
                out = {"api_key": str(t.get("api_key") or "").strip(),
                       "base_url": str(t.get("base_url") or "").strip(),
                       "model": str(t.get("model") or "").strip()}
            except Exception:  # noqa: BLE001
                out = {}
        if out.get("api_key"):
            self._imported = out  # 找到 key 才缓存；没找到时下次再读（用户可能稍后配置）
        return out

    def has_key(self) -> bool:
        return bool(self._settings()[0])

    # ---------- 配置引导用 ----------
    def settings(self) -> dict:
        key, base, model = self._settings()
        return {"api_key": key, "base_url": base, "model": model}

    def save_settings(self, key: str, base: str, model: str):
        """把引导里填的内容写回 config.json（Key 明文存在本机，不要把 config.json 发给别人）。"""
        cfg.set("translate.api_key", (key or "").strip())
        cfg.set("translate.base_url", (base or DEFAULT_BASE_URL).strip().rstrip("/"))
        cfg.set("translate.model", (model or "").strip())
        self._imported = None          # 手动配过就不再从 译声 的配置里读

    def probe(self):
        """后台发一次最小请求，确认 Key / 接口地址 / 模型名都可用。"""
        run_bg(self._probe_work)

    def _probe_work(self):
        try:
            key, base, model = self._settings()
            if not key:
                raise RuntimeError("还没填 API Key")
            payload = {"model": model,
                       "messages": [{"role": "system", "content": system_prompt("zh")},
                                    {"role": "user", "content": "你好"}],
                       "max_tokens": 48, "temperature": 0.0, "stream": False}
            r = self._http().post(base + "/chat/completions", json=payload,
                                  headers={"Authorization": f"Bearer {key}"})
            if r.status_code >= 400:
                r.raise_for_status()
            data = r.json() or {}
            out = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")).strip()
            if not out:
                raise RuntimeError("接口连上了，但没返回内容（模型名可能不对）")
            self.probe_done.emit(True, f"可用，模型回了「{' '.join(out.split())[:16]}」")
        except Exception as e:  # noqa: BLE001
            self.probe_done.emit(False, friendly_error(e))

    def _http(self) -> httpx.Client:
        with self._client_lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    # read 放宽到 60 s：本地小模型（Ollama）冷启动首次要读 2 GB 权重，
                    # 20 s 会在出第一个字之前就超时
                    timeout=httpx.Timeout(60.0, connect=8.0, read=60.0), follow_redirects=True,
                    limits=httpx.Limits(max_connections=4, max_keepalive_connections=4, keepalive_expiry=120))
            return self._client

    # ---------- translate ----------
    def translate(self, text: str, target: str = "zh") -> int:
        """target: "zh" = 译成中文（默认），"en" = 译成英文。"""
        self._seq += 1
        rid = self._seq
        self._current = rid
        text = (text or "").strip()
        if not text:
            QtCore.QTimer.singleShot(0, lambda: self.failed.emit(rid, "没有要翻译的文字"))
            return rid
        run_bg(self._work, rid, text, "en" if target == "en" else "zh")
        return rid

    def cancel(self):
        self._current = 0

    def _alive(self, rid: int) -> bool:
        return self._current == rid

    def _work(self, rid: int, text: str, target: str = "zh"):
        if not self._alive(rid):
            return  # 还没开始就已被更新的请求取代
        try:
            key, base, model = self._settings()
            if not key:
                raise RuntimeError("还没配置翻译模型：点翻译页右上角的齿轮，按引导填 API Key")
            payload = {
                "model": model,
                "messages": [{"role": "system", "content": system_prompt(target)},
                             {"role": "user", "content": text}],
                "temperature": 1.0,
                "thinking": {"type": "disabled"},
                "max_tokens": max(256, min(4000, len(text) * 3 + 200)),
                "stream": True,
            }
            deadline = time.monotonic() + TOTAL_DEADLINE_S
            parts: list[str] = []
            with self._http().stream("POST", base + "/chat/completions", json=payload,
                                     headers={"Authorization": f"Bearer {key}"}) as r:
                if r.status_code >= 400:
                    r.read()
                    r.raise_for_status()
                for line in r.iter_lines():
                    if not self._alive(rid):
                        raise _Cancelled()
                    if time.monotonic() > deadline:
                        raise TimeoutError()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                    except ValueError:
                        continue
                    choices = obj.get("choices") or []
                    piece = str((choices[0].get("delta") or {}).get("content") or "") if choices else ""
                    if piece:
                        parts.append(piece)
                        self.delta.emit(rid, piece)
            out = "".join(parts).strip()
            if not self._alive(rid):
                return
            if not out:
                raise RuntimeError("DeepSeek 未返回译文")
            self.finished.emit(rid, out)
            if self._record:
                ui(lambda: self._add_history(text, out, target))
        except _Cancelled:
            return
        except Exception as e:  # noqa: BLE001
            if self._alive(rid):
                self.failed.emit(rid, friendly_error(e))

    # ---------- history ----------
    def _load_history(self) -> list[dict]:
        try:
            h = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            return [x for x in h if isinstance(x, dict)][:HISTORY_MAX]
        except Exception:  # noqa: BLE001
            return []

    def _add_history(self, src: str, dst: str, target: str = "zh"):
        self.history = [h for h in self.history if h.get("src") != src]
        self.history.insert(0, {"src": src[:2000], "dst": dst[:4000], "target": target, "time": time.time()})
        del self.history[HISTORY_MAX:]
        try:
            tmp = HISTORY_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.history, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, HISTORY_PATH)
        except Exception:  # noqa: BLE001
            pass

    def clear_history(self):
        self.history = []
        try:
            HISTORY_PATH.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass

