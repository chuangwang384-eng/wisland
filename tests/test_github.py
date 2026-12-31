# -*- coding: utf-8 -*-
"""GitHub 服务：数字缩写、「简介本来就是中文」的判断、垃圾仓库过滤、屏蔽名单与池内过滤。"""
import json
from datetime import date, timedelta

import pytest
from PySide6 import QtWidgets

from wisland.services import github as github_mod
from wisland.services.github import acceptable, fmt_count, mostly_cjk


@pytest.mark.parametrize("n, want", [
    (None, "0"),
    (0, "0"),
    (999, "999"),
    (9999, "9999"),
    (10000, "10k"),
    (10001, "10k"),
    (10500, "10.5k"),
    (12345, "12.3k"),
    (123000, "123k"),
])
def test_fmt_count(n, want):
    assert fmt_count(n) == want


@pytest.mark.parametrize("text, want", [
    ("", False),
    (None, False),
    ("这是一个中文简介", True),
    ("中", True),
    ("A Python project for Windows", False),
    ("Python 中文", False),          # 汉字占比不够，不算本来就是中文
    ("中文中文中文 abc", True),
])
def test_mostly_cjk(text, want):
    assert mostly_cjk(text) is want


def _repo(**kw) -> dict:
    base = {"full_name": "a/b", "owner": "a", "fork": False, "archived": False,
            "size": 500, "created": "2020-01-01"}
    base.update(kw)
    return base


@pytest.mark.parametrize("kw, want", [
    ({}, True),
    ({"fork": True}, False),
    ({"archived": True}, False),
    ({"size": 10}, False),                                   # 空壳仓库
    ({"size": None}, False),
    ({"created": ""}, False),
    ({"created": date.today().isoformat()}, False),           # 今天新建的：账龄不够
    ({"created": (date.today() - timedelta(days=179)).isoformat()}, False),
    ({"created": (date.today() - timedelta(days=200)).isoformat()}, True),
])
def test_acceptable(kw, want):
    assert acceptable(_repo(**kw)) is want


# ---------- 屏蔽名单 / 候选池（离屏，不联网） ----------
@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture()
def svc(tmp_path, monkeypatch, app):
    """屏蔽名单与收藏夹都指到临时目录，绝不碰真实 data/。"""
    monkeypatch.setattr(github_mod, "BLOCK_PATH", tmp_path / "github_blocklist.json")
    monkeypatch.setattr(github_mod, "FAV_PATH", tmp_path / "github_favorites.json")
    return github_mod.GitHubService()


def test_block_persists_and_loads_back(svc):
    repo = _repo(full_name="spam/repo", owner="spam")
    svc.toggle_block(repo)
    assert svc.is_blocked(repo)
    assert json.loads(github_mod.BLOCK_PATH.read_text(encoding="utf-8")) == {"owners": ["spam"]}
    assert github_mod.GitHubService().is_blocked(repo), "重新构造服务要从文件读回屏蔽名单"
    svc.toggle_block(repo)
    assert not svc.is_blocked(repo)
    assert not github_mod.GitHubService().is_blocked(repo)


@pytest.mark.parametrize("raw", ['{"owners": ["spam"]}', '["spam"]'])
def test_load_blocked_accepts_dict_and_list(svc, raw):
    github_mod.BLOCK_PATH.write_text(raw, encoding="utf-8")
    assert github_mod.GitHubService().is_blocked({"owner": "spam"})


def test_unseen_excludes_blocked_owner(svc):
    svc._pool = [_repo(full_name="spam/one", owner="spam"), _repo(full_name="good/one", owner="good")]
    svc.toggle_block({"owner": "spam"})
    assert [r["full_name"] for r in svc._unseen()] == ["good/one"]


def test_pick_all_blocked_emits_failed_and_keeps_current(svc):
    cur = {"full_name": "prev/repo", "owner": "prev"}
    svc._cur = cur
    svc._pool = [_repo(full_name="spam/one", owner="spam")]
    svc.toggle_block({"owner": "spam"})
    failed, updated = [], []
    svc.failed.connect(failed.append)
    svc.updated.connect(updated.append)
    svc._pick()
    assert failed and "屏蔽" in failed[0]
    assert updated == []
    assert svc._cur is cur


def test_fetch_pool_drops_repos_rejected_by_acceptable(svc):
    def raw(name, fork):
        return {"full_name": name, "owner": {"login": name.split("/")[0]}, "html_url": "https://x/" + name,
                "description": "d", "stargazers_count": 1000, "forks_count": 10, "language": "Python",
                "pushed_at": "2024-01-01T00:00:00Z", "created_at": "2020-01-01T00:00:00Z",
                "size": 500, "fork": fork, "archived": False, "topics": []}

    class _Resp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"items": [raw("lucky/good", False), raw("lucky/fork", True)]}

    class _Client:
        def get(self, *a, **kw):
            return _Resp()

    svc._http = lambda: _Client()
    assert [r["full_name"] for r in svc._fetch_pool()] == ["lucky/good"]
