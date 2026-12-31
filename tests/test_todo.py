# -*- coding: utf-8 -*-
"""待办服务：排序、拖拽重排、增删改、存盘与坏数据。"""
import json

import pytest

from wisland.services import todo as todo_mod


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """把存盘路径指到临时文件，绝不碰真实的 data/todos.json。"""
    path = tmp_path / "todos.json"
    monkeypatch.setattr(todo_mod, "STORE_PATH", path)
    return path


def _write(path, items):
    path.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")


def test_undone_first_then_done_by_done_at_desc(store):
    _write(store, [
        {"id": 1, "title": "甲", "done": True, "created": 1.0, "done_at": 100.0},
        {"id": 2, "title": "乙", "done": False, "created": 2.0, "done_at": None},
        {"id": 3, "title": "丙", "done": True, "created": 3.0, "done_at": 200.0},
    ])
    svc = todo_mod.TodoService()
    # 未完成按清单顺序在前，已完成按完成时间倒序在后
    assert [i["title"] for i in svc.items()] == ["乙", "丙", "甲"]
    assert svc.undone_count() == 1


def test_reorder_moves_only_undone(store):
    _write(store, [
        {"id": 1, "title": "甲", "done": False, "created": 1.0, "done_at": None},
        {"id": 2, "title": "乙", "done": False, "created": 2.0, "done_at": None},
        {"id": 3, "title": "丙", "done": False, "created": 3.0, "done_at": None},
        {"id": 4, "title": "丁", "done": True, "created": 4.0, "done_at": 50.0},
    ])
    svc = todo_mod.TodoService()
    svc.reorder([3, 1, 2])
    assert [i["title"] for i in svc.items()] == ["丙", "甲", "乙", "丁"]


def test_reorder_ignores_unknown_and_done_ids(store):
    _write(store, [
        {"id": 1, "title": "甲", "done": False, "created": 1.0, "done_at": None},
        {"id": 2, "title": "乙", "done": False, "created": 2.0, "done_at": None},
        {"id": 3, "title": "丙", "done": True, "created": 3.0, "done_at": 9.0},
    ])
    svc = todo_mod.TodoService()
    svc.reorder([2, 999, 3])
    assert [i["title"] for i in svc.items()] == ["乙", "甲", "丙"]


def test_add_toggle_update_remove_clear(store):
    svc = todo_mod.TodoService()
    assert svc.add("  写   细则  ") is True
    assert svc.add("   ") is False, "空标题不该加进去"
    assert svc.items()[0]["title"] == "写 细则", "首尾空白要清掉、中间空白要压成一个"

    iid = svc.items()[0]["id"]
    svc.toggle(iid)
    assert svc.items()[0]["done"] is True and svc.items()[0]["done_at"]
    svc.toggle(iid)
    assert svc.items()[0]["done"] is False and svc.items()[0]["done_at"] is None

    assert svc.update_title(iid, "改过的") is True
    assert svc.items()[0]["title"] == "改过的"
    assert svc.update_title(iid, "  ") is False
    assert svc.update_title(999, "不存在") is False

    svc.add("第二条")
    svc.toggle(svc.items()[1]["id"])
    svc.clear_done()
    assert [i["title"] for i in svc.items()] == ["改过的"]

    svc.remove(svc.items()[0]["id"])
    assert svc.items() == []


def test_title_is_truncated(store):
    svc = todo_mod.TodoService()
    svc.add("字" * (todo_mod.TITLE_MAX + 50))
    assert len(svc.items()[0]["title"]) == todo_mod.TITLE_MAX


def test_ids_are_preserved_and_next_id_follows(store):
    _write(store, [
        {"id": 7, "title": "甲", "done": False, "created": 1.0, "done_at": None},
        {"id": 3, "title": "乙", "done": False, "created": 2.0, "done_at": None},
        {"id": 9, "title": "丙", "done": True, "created": 3.0, "done_at": 4.0},
    ])
    svc = todo_mod.TodoService()
    assert [i["id"] for i in svc.items()] == [7, 3, 9]
    svc.add("丁")
    assert [i["id"] for i in svc.items() if i["title"] == "丁"] == [10], "新条目接着最大 id 往后排"


def test_bad_or_duplicate_ids_are_reassigned_unique(store):
    _write(store, [
        {"id": 0, "title": "坏 id", "done": False, "created": 1.0, "done_at": None},
        {"id": 1, "title": "撞号", "done": False, "created": 2.0, "done_at": None},
        {"id": 1, "title": "再撞", "done": False, "created": 3.0, "done_at": None},
    ])
    svc = todo_mod.TodoService()
    ids = [i["id"] for i in svc.items()]
    assert len(set(ids)) == 3, ids


def test_corrupt_file_does_not_crash(store):
    store.write_text(json.dumps([{"id": 1, "title": "顶层不是 dict"}]), encoding="utf-8")
    assert todo_mod.TodoService().items() == []
    store.write_text("{ 不是 JSON", encoding="utf-8")
    assert todo_mod.TodoService().items() == []
    store.write_text(json.dumps({"items": [{"title": "  "}, "不是 dict"]}), encoding="utf-8")
    assert todo_mod.TodoService().items() == [], "空标题与非 dict 条目都要丢掉"


def test_save_roundtrip(store):
    svc = todo_mod.TodoService()
    svc.add("甲")
    svc.add("乙")
    svc.reorder([svc.items()[1]["id"], svc.items()[0]["id"]])
    again = todo_mod.TodoService()
    assert [i["title"] for i in again.items()] == [i["title"] for i in svc.items()]


def test_completed_fires_only_on_checking(store):
    svc = todo_mod.TodoService()
    svc.add("甲")
    hits = []
    svc.completed.connect(lambda: hits.append(1))
    iid = svc.items()[0]["id"]

    svc.toggle(iid)                 # 勾掉：发一次
    assert len(hits) == 1
    svc.toggle(iid)                 # 取消勾选：不发
    assert len(hits) == 1
    svc.toggle(iid)                 # 再勾一次：再发一次
    assert len(hits) == 2
    svc.remove(iid)                 # 删除：不发
    assert len(hits) == 2
