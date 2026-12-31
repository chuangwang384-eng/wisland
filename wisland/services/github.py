# -*- coding: utf-8 -*-
"""GitHub 仓库探索：随机抽一个仓库，看它的中文简介、Star 数、最后更新时间。

取数用 GitHub 公开 Search API（免 Key 也能用，但搜索配额只有 10 次/分钟）：
一次搜索抓 100 个候选仓库存进池子，之后点「换一个」只在池子里随机挑，
不会点一次发一次请求；展示过的仓库会被记住，抽干才重抓，重抓时随机翻页与排序。config.json → github.token 填个人访问令牌可以提高配额。

收藏：本地 data/github_favorites.json（data/ 不进仓库）。
屏蔽：点「屏蔽」把作者写进 data/github_blocklist.json，这个作者的仓库不再抽到。
过滤：搜索条件之外，还用响应里现成的 fork / 归档 / 账龄 / 体积再筛一遍，避开刷星和引流仓库。

中文简介：复用 wisland 的翻译服务（config.json → translate.*，本地 Ollama 即可）
把英文简介翻成中文；没配 Key、模型没起来时直接显示英文原文，不报错。
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import date, timedelta

import httpx
from PySide6 import QtCore

from wisland.core.bg import run_bg, ui
from wisland.core.config import DATA_DIR, cfg

API = "https://api.github.com/search/repositories"
FAV_PATH = DATA_DIR / "github_favorites.json"
BLOCK_PATH = DATA_DIR / "github_blocklist.json"
POOL_TTL = 1800.0        # 候选池多久过期（秒）
MIN_AGE_DAYS = 180       # 账龄太短（批量注册的号）不要
MIN_SIZE_KB = 100        # 只有几个文件的空壳仓库不要
POOL_SIZE = 100
SEEN_MAX = 500           # 记住展示过多少个仓库：没展示过的优先，抽干才重抓
SORTS = ("stars", "updated", "forks")
MAX_PAGE = 10            # 搜索 API 最多给 1000 条（10 页 × 100），翻页才有新候选


def fmt_count(n) -> str:
    """12345 -> 12.3k（Star / Fork 数用）。"""
    n = int(n or 0)
    if n >= 10000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(n)


def mostly_cjk(text: str) -> bool:
    """简介本来就是中文时不用再翻译（省一次模型调用，也免得中英文重复显示）。"""
    text = (text or "").strip()
    if not text:
        return False
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk * 3 >= len(text)


def acceptable(repo: dict) -> bool:
    """客户端兜底过滤：config 里的 query 被人改松了，垃圾仓库也进不了候选池。

    用的是搜索 API 响应里本来就有的字段，不多发一次请求。
    """
    if repo.get("fork") or repo.get("archived"):
        return False
    if int(repo.get("size") or 0) < MIN_SIZE_KB:
        return False
    created = repo.get("created") or ""
    return bool(created) and created <= (date.today() - timedelta(days=MIN_AGE_DAYS)).isoformat()


class GitHubService(QtCore.QObject):
    """随机仓库 + 本地收藏夹。

    updated(dict)  抽到仓库时发一次；中文简介翻好后带着 desc_zh 再发一次。
    failed(str)    拿不到仓库时发一条可读的错误。
    favorites_changed()  收藏夹变化。
    """

    updated = QtCore.Signal(dict)
    failed = QtCore.Signal(str)
    favorites_changed = QtCore.Signal()
    blocked_changed = QtCore.Signal()

    def __init__(self, translator=None, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self._translator = translator
        self._pool: list[dict] = []
        self._pool_at = 0.0
        self._busy = False
        self._seen: set[str] = set()    # 已展示过的仓库全名，避免反复抽到同一个
        self._cur: dict | None = None
        self._zh: dict[int, str] = {}      # 翻译请求 id -> 仓库全名
        self._favs: list[dict] = []
        self._blocked: set[str] = set()   # 拉黑的作者：整个作者的仓库都不再抽
        self._client: httpx.Client | None = None
        self._lock = threading.Lock()
        self._load_favs()
        self._load_blocked()
        if translator is not None:
            translator.finished.connect(self._on_translated)

    # ---------- 当前仓库 ----------
    def start(self):
        """启动时先抽一个仓库，收起态胶囊上就能看到仓库信息。"""
        self.random_repo()

    def stop(self):
        pass

    def current(self) -> dict | None:
        return self._cur

    def random_repo(self):
        """抽一个没展示过的仓库：池子里还有就直接抽，抽干或过期了再联网抓一批新的。"""
        if self._busy:
            return
        if self._pool and time.time() - self._pool_at < POOL_TTL and self._unseen():
            self._pick()
        else:
            self._busy = True
            run_bg(self._fetch_pool, on_done=self._pool_ready, on_error=self._fail)

    def _unseen(self) -> list[dict]:
        return [r for r in self._pool
                if r["full_name"] not in self._seen and r.get("owner", "") not in self._blocked]

    def _remember(self, name: str):
        self._seen.add(name)
        while len(self._seen) > SEEN_MAX:      # 上限：超了随便丢一个，长期运行不会无限增长
            self._seen.pop()

    def _pick(self):
        if not self._pool:
            return
        cand = self._unseen()
        if not cand:                           # 这一批全展示过了：清掉历史重来
            self._seen.clear()
            cur = (self._cur or {}).get("full_name", "")
            cand = [r for r in self._unseen() if r["full_name"] != cur] or self._unseen()
        if not cand:                           # 池子里的全被屏蔽了
            self.failed.emit("候选仓库全被屏蔽了，清掉 data/github_blocklist.json 里的作者可以恢复")
            return
        repo = dict(random.choice(cand))
        repo["desc_zh"] = ""
        self._cur = repo
        self._remember(repo["full_name"])
        self.updated.emit(repo)
        self._translate_desc(repo)

    def _translate_desc(self, repo: dict):
        """把英文简介翻成中文。翻好后 updated 会再发一次，带着 desc_zh。"""
        t = self._translator
        desc = repo.get("desc") or ""
        if not t or not desc or not t.has_key() or mostly_cjk(desc):
            return
        self._zh[t.translate(desc, "zh")] = repo["full_name"]

    def _on_translated(self, rid: int, out: str):
        name = self._zh.pop(rid, None)
        if not name or not self._cur or self._cur["full_name"] != name:
            return                       # 翻译的是上一个仓库，丢掉
        self._cur["desc_zh"] = out
        self.updated.emit(self._cur)

    # ---------- 收藏 ----------
    def favorites(self) -> list[dict]:
        return list(self._favs)

    def is_favorite(self, full_name: str) -> bool:
        return any(f.get("full_name") == full_name for f in self._favs)

    def toggle_favorite(self, repo: dict):
        """收藏 / 取消收藏当前仓库。"""
        if not repo:
            return
        name = repo.get("full_name", "")
        if self.is_favorite(name):
            self._favs = [f for f in self._favs if f.get("full_name") != name]
        else:
            self._favs.insert(0, {
                "full_name": name,
                "url": repo.get("url", ""),
                "desc": repo.get("desc_zh") or repo.get("desc", ""),
                "stars": repo.get("stars", 0),
                "updated": repo.get("updated", ""),
                "added": time.time(),
            })
        self._save_favs()
        self.favorites_changed.emit()

    def remove_favorite(self, full_name: str):
        if self.is_favorite(full_name):
            self._favs = [f for f in self._favs if f.get("full_name") != full_name]
            self._save_favs()
            self.favorites_changed.emit()

    # ---------- 屏蔽 ----------
    def is_blocked(self, repo: dict | None) -> bool:
        return bool(repo) and repo.get("owner", "") in self._blocked

    def toggle_block(self, repo: dict | None):
        """拉黑 / 取消拉黑当前仓库的作者：引流的号往往批量开仓库，只挡一个仓库不够。"""
        owner = (repo or {}).get("owner", "")
        if not owner:
            return
        if owner in self._blocked:
            self._blocked.discard(owner)
        else:
            self._blocked.add(owner)
        self._save_blocked()
        self.blocked_changed.emit()

    def _load_blocked(self):
        try:
            data = json.loads(BLOCK_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return
        owners = data.get("owners") if isinstance(data, dict) else data
        self._blocked = {str(o) for o in (owners or [])}

    def _save_blocked(self):
        try:
            tmp = BLOCK_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps({"owners": sorted(self._blocked)}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, BLOCK_PATH)
        except Exception:  # noqa: BLE001
            pass

    def _load_favs(self):
        try:
            data = json.loads(FAV_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return
        items = data.get("items") if isinstance(data, dict) else data
        self._favs = [f for f in (items or []) if isinstance(f, dict) and f.get("full_name")]

    def _save_favs(self):
        try:
            tmp = FAV_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps({"items": self._favs}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, FAV_PATH)
        except Exception:  # noqa: BLE001
            pass

    # ---------- 网络 ----------
    def _http(self) -> httpx.Client:
        with self._lock:
            if self._client is None or self._client.is_closed:
                self._client = httpx.Client(
                    timeout=httpx.Timeout(15.0, connect=6.0), follow_redirects=True,
                    headers={"Accept": "application/vnd.github+json", "User-Agent": "wisland"})
            return self._client

    def _fetch_pool(self) -> list[dict]:
        query = str(cfg.get("github.query") or "stars:>500 fork:false archived:false mirror:false size:>100").strip()
        token = str(cfg.get("github.token") or "").strip()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        items: list = []
        # 每次随机翻页 + 随机排序，重抓的候选池才不会总是同一批；条件太窄翻到空页时退回第 1 页。
        # 只用降序：升序会把刚过线的低星仓库翻出来，那正是刷星和引流最集中的地方
        for page in (random.randint(1, MAX_PAGE), 1):
            r = self._http().get(API, params={"q": query, "sort": random.choice(SORTS),
                                              "order": "desc",
                                              "page": page, "per_page": POOL_SIZE}, headers=headers)
            if r.status_code in (403, 429):
                raise RuntimeError("GitHub 搜索配额用完了，等几分钟再试（config.json → github.token 可提高配额）")
            r.raise_for_status()
            items = (r.json() or {}).get("items") or []
            if items or page == 1:
                break
        out = []
        for it in items:
            repo = self._norm(it)
            if repo["full_name"] and acceptable(repo):
                out.append(repo)
        return out

    @staticmethod
    def _norm(it: dict) -> dict:
        owner = it.get("owner") or {}
        return {
            "full_name": it.get("full_name") or "",
            "owner": owner.get("login") or "",
            "url": it.get("html_url") or "",
            "desc": (it.get("description") or "").strip(),
            "stars": int(it.get("stargazers_count") or 0),
            "forks": int(it.get("forks_count") or 0),
            "language": it.get("language") or "",
            "updated": (it.get("pushed_at") or it.get("updated_at") or "")[:10],
            "created": (it.get("created_at") or "")[:10],
            "size": int(it.get("size") or 0),
            "fork": bool(it.get("fork")),
            "archived": bool(it.get("archived")),
            "topics": list(it.get("topics") or [])[:4],
        }

    def _pool_ready(self, items: list[dict]):
        self._busy = False
        self._pool = items
        self._pool_at = time.time()
        if not items:
            self.failed.emit("没找到符合条件的仓库，换个搜索条件试试（config.json → github.query）")
            return
        self._pick()

    def _fail(self, e: Exception):
        self._busy = False
        self.failed.emit(self._friendly(e))

    @staticmethod
    def _friendly(e: Exception) -> str:
        if isinstance(e, httpx.TimeoutException):
            return "连接 GitHub 超时"
        if isinstance(e, httpx.ConnectError):
            return "连不上 GitHub，检查网络"
        if isinstance(e, httpx.HTTPStatusError):
            return f"GitHub 返回 HTTP {e.response.status_code}"
        return str(e)[:80]
