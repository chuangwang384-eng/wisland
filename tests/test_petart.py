# -*- coding: utf-8 -*-
"""小形象：三个阶段 × 是否变蔫都能画出来，且阶段 / 变蔫确实改变画面（离屏，不开窗口）。"""
import pytest
from PySide6 import QtCore, QtGui, QtWidgets

from wisland.ui.compact import PetFace


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _render(stage: int, wilt: bool) -> QtGui.QImage:
    img = QtGui.QImage(200, 60, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.transparent)      # 起始全透明，才能判断有没有画上去
    p = QtGui.QPainter(img)
    face = PetFace()
    face.stage, face.wilt = stage, wilt
    face.paint(p, 100, 30, 1.0, 1.0, QtCore.QPointF(0, 0), False)
    p.end()
    return img


def _has_ink(img: QtGui.QImage) -> bool:
    """画完至少有一个非透明像素：证明真的画上去了，而不是空跑一遍。"""
    return any(img.pixelColor(x, y).alpha() > 0
               for x in range(0, img.width(), 2) for y in range(0, img.height(), 2))


def _diff_pixels(a: QtGui.QImage, b: QtGui.QImage) -> int:
    """逐像素比较两张图的不同点数（RGBA 原值）。"""
    return sum(a.pixel(x, y) != b.pixel(x, y)
               for x in range(a.width()) for y in range(a.height()))


def _max_alpha(img: QtGui.QImage) -> int:
    return max(img.pixelColor(x, y).alpha()
               for x in range(img.width()) for y in range(img.height()))


@pytest.mark.parametrize("stage", [0, 1, 2])
@pytest.mark.parametrize("wilt", [False, True])
def test_pet_face_paints_every_stage(app, stage, wilt):
    assert _has_ink(_render(stage, wilt))


@pytest.mark.parametrize("stage", [0, 2])
def test_stage_changes_drawing(app, stage):
    # 幼年 / 成年与少年必须画出不同的东西，否则阶段参数只是摆设
    assert _diff_pixels(_render(stage, False), _render(1, False)) > 0


@pytest.mark.parametrize("stage", [0, 1, 2])
def test_wilt_dims_and_changes_drawing(app, stage):
    normal, wilted = _render(stage, False), _render(stage, True)
    assert _diff_pixels(wilted, normal) > 0
    assert _max_alpha(wilted) < _max_alpha(normal)


def test_stage_defaults_to_teen(app):
    face = PetFace()
    assert face.stage == 1 and face.wilt is False
