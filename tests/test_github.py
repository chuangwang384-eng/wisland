# -*- coding: utf-8 -*-
"""GitHub 服务里的纯逻辑：数字缩写与「简介本来就是中文」的判断。"""
import pytest

from wisland.services.github import fmt_count, mostly_cjk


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
