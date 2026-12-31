# -*- coding: utf-8 -*-
"""翻译服务里的语种粗判。"""
import pytest

from wisland.services.translate import detect_lang


@pytest.mark.parametrize("text, want", [
    ("hello world", "en"),
    ("Hello", "en"),
    ("你好", "zh"),
    ("こんにちは", "zh"),            # 假名按中日韩算
    ("안녕하세요", "zh"),            # 谚文也算
    ("hello 你好", "mixed"),
    ("中英 mixed 混排", "mixed"),
    ("123 !!", "none"),
    ("", "none"),
    (None, "none"),
])
def test_detect_lang(text, want):
    assert detect_lang(text) == want


def test_fullwidth_punctuation_counts_as_cjk():
    # 全角标点（０xFF00 区）算汉字类：单独出现不判成英文
    assert detect_lang("（）") == "zh"
