# -*- coding: utf-8 -*-
"""小形象：三个阶段 × 是否变蔫都能画出来（离屏，不开窗口）。"""
import pytest
from PySide6 import QtCore, QtGui, QtWidgets

from wisland.ui.compact import PetFace


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _has_ink(img: QtGui.QImage) -> bool:
    """画完至少有一个非透明像素：证明真的画上去了，而不是空跑一遍。"""
    return any(img.pixelColor(x, y).alpha() > 0
               for x in range(0, img.width(), 2) for y in range(0, img.height(), 2))


@pytest.mark.parametrize("stage", [0, 1, 2])
@pytest.mark.parametrize("wilt", [False, True])
def test_pet_face_paints_every_stage(app, stage, wilt):
    img = QtGui.QImage(200, 60, QtGui.QImage.Format.Format_ARGB32)
    img.fill(QtCore.Qt.GlobalColor.transparent)      # 起始全透明，才能判断有没有画上去
    p = QtGui.QPainter(img)
    face = PetFace()
    face.stage, face.wilt = stage, wilt
    face.paint(p, 100, 30, 1.0, 1.0, QtCore.QPointF(0, 0), False)
    p.end()
    assert _has_ink(img)


def test_stage_defaults_to_teen(app):
    face = PetFace()
    assert face.stage == 1 and face.wilt is False
