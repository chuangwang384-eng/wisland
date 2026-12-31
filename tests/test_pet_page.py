# -*- coding: utf-8 -*-
"""宠物页面：能建起来、能显示状态、喂食后能刷新（离屏，不开窗口）。"""
import json
from types import SimpleNamespace

import pytest
from PySide6 import QtWidgets

from wisland.services import pet as pet_mod
from wisland.ui.pages.pet import PetPage


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture()
def ctx(tmp_path, monkeypatch, app):
    """宠物存盘指到临时文件，绝不碰真实的 data/pet.json。"""
    monkeypatch.setattr(pet_mod, "STORE_PATH", tmp_path / "pet.json")
    return SimpleNamespace(pet=pet_mod.PetService())


def test_page_shows_initial_state(ctx):
    page = PetPage(ctx)
    assert page.name.text() == "小岛"
    assert page.stage.text() == "幼年"
    assert page.xp_label.text() == "经验 0 / 15"
    assert page.sat_label.text() == "饱食度 100"
    assert [r.text() for r in page.log_rows] == [""] * 5


def test_page_refreshes_after_feed(ctx):
    page = PetPage(ctx)
    ctx.pet.feed("todo")
    page.refresh()
    assert page.xp_label.text() == "经验 1 / 15"
    assert page.log_rows[0].text().startswith("完成待办")


def test_page_survives_bad_log_timestamp(ctx, tmp_path):
    (tmp_path / "pet.json").write_text(json.dumps({"xp": 5, "log": [{"src": "todo", "at": "oops"}]}),
                                       encoding="utf-8")
    page = PetPage(SimpleNamespace(pet=pet_mod.PetService()))
    assert page.xp_label.text() == "经验 5 / 15"
    assert [r.text() for r in page.log_rows] == [""] * 5


def test_page_survives_out_of_range_log_timestamp(ctx, tmp_path):
    (tmp_path / "pet.json").write_text(
        json.dumps({"xp": 5, "log": [{"src": "todo", "at": 1e15}]}), encoding="utf-8")
    page = PetPage(SimpleNamespace(pet=pet_mod.PetService()))
    assert page.xp_label.text() == "经验 5 / 15"
    assert [r.text() for r in page.log_rows] == [""] * 5
