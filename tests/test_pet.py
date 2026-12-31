# -*- coding: utf-8 -*-
"""宠物服务：衰减、喂食、每日上限、进化、坏数据。"""
import json

import pytest

from wisland.services import pet as pet_mod

HOUR = 3600.0
NOW = 1_700_000_000.0          # 过去的固定时刻：测试不依赖真实时间，且不会让新宠物被算掉饱食度


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """把存盘路径指到临时文件，绝不碰真实的 data/pet.json。"""
    path = tmp_path / "pet.json"
    monkeypatch.setattr(pet_mod, "STORE_PATH", path)
    return path


def _write(path, **kw):
    path.write_text(json.dumps(kw, ensure_ascii=False), encoding="utf-8")


def test_new_pet_starts_full_and_young(store):
    s = pet_mod.PetService().snapshot(NOW)
    assert s["satiety"] == 100.0 and s["wilted"] is False
    assert s["stage"] == 0 and s["stage_name"] == "幼年"
    assert s["xp"] == 0 and s["from_xp"] == 0 and s["next_xp"] == 15


def test_satiety_decays_to_zero_in_40_hours(store):
    _write(store, satiety=100.0, fed_at=NOW - 40 * HOUR)
    s = pet_mod.PetService().snapshot(NOW)
    assert s["satiety"] == 0.0 and s["wilted"] is True


@pytest.mark.parametrize("hours, wilted", [(27, False), (29, True)])
def test_wilt_threshold(store, hours, wilted):
    _write(store, satiety=100.0, fed_at=NOW - hours * HOUR)
    assert pet_mod.PetService().snapshot(NOW)["wilted"] is wilted


def test_feed_restores_satiety_and_grows_xp(store):
    _write(store, satiety=0.0, fed_at=NOW - HOUR)
    svc = pet_mod.PetService()
    assert svc.feed("todo", NOW) is True
    s = svc.snapshot(NOW)
    assert s["satiety"] == 40.0 and s["wilted"] is False
    assert s["xp"] == 1 and s["log"][0]["src"] == "todo"


def test_daily_cap_stops_xp_but_still_feeds(store):
    svc = pet_mod.PetService()
    for _ in range(pet_mod.DAILY_CAP):
        assert svc.feed("todo", NOW) is True
    assert svc.feed("todo", NOW) is False, "今天到上限后不该再涨经验"
    s = svc.snapshot(NOW)
    assert s["xp"] == pet_mod.DAILY_CAP and s["satiety"] == 100.0


def test_cap_resets_next_day(store):
    svc = pet_mod.PetService()
    for _ in range(pet_mod.DAILY_CAP):
        svc.feed("todo", NOW)
    assert svc.feed("todo", NOW + 24 * HOUR) is True


@pytest.mark.parametrize("xp, stage, name", [
    (0, 0, "幼年"), (14, 0, "幼年"), (15, 1, "少年"), (44, 1, "少年"), (45, 2, "成年"),
])
def test_stage_of(xp, stage, name):
    assert pet_mod.stage_of(xp) == stage
    assert pet_mod.STAGE_NAMES[pet_mod.stage_of(xp)] == name


def test_log_keeps_five_newest(store):
    svc = pet_mod.PetService()
    for i in range(7):
        svc.feed("todo", NOW + i)
    log = svc.snapshot(NOW + 7)["log"]
    assert len(log) == pet_mod.LOG_MAX
    assert log[0]["at"] == NOW + 6, "最新的排在最前"


def test_corrupt_file_does_not_crash(store):
    store.write_text("{ 不是 JSON", encoding="utf-8")
    assert pet_mod.PetService().snapshot(NOW)["xp"] == 0
    store.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert pet_mod.PetService().snapshot(NOW)["satiety"] == 100.0


def test_bad_field_types_do_not_crash(store):
    _write(store, xp="不是数字", log=123)
    assert pet_mod.PetService().snapshot(NOW)["xp"] == 0


def test_bad_log_timestamp_is_dropped(store):
    _write(store, xp=5, log=[{"src": "todo", "at": "oops"}, {"src": "translate", "at": NOW}])
    s = pet_mod.PetService().snapshot(NOW)
    assert s["xp"] == 5
    assert s["log"] == [{"src": "translate", "at": NOW}]


@pytest.mark.parametrize("at", [1e15, 1e13])
def test_out_of_range_log_timestamp_is_dropped(store, at):
    _write(store, xp=5, log=[{"src": "todo", "at": at}, {"src": "translate", "at": NOW}])
    s = pet_mod.PetService().snapshot(NOW)
    assert s["xp"] == 5
    assert s["log"] == [{"src": "translate", "at": NOW}]


def test_save_roundtrip(store):
    svc = pet_mod.PetService()
    svc.feed("translate", NOW)
    assert pet_mod.PetService().snapshot(NOW)["xp"] == 1
