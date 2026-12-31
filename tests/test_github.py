# -*- coding: utf-8 -*-
"""GitHub 服务里的纯逻辑：数字缩写、「简介本来就是中文」的判断、垃圾仓库过滤。"""
from datetime import date, timedelta

import pytest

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
