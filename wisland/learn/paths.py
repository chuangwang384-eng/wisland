# -*- coding: utf-8 -*-
"""模型与词典所在目录：config.json → learn.models_dir（相对路径以项目根目录为准，默认 models）。"""
from __future__ import annotations

from pathlib import Path

from ..core.config import ROOT, cfg, expand


def models_dir() -> Path:
    p = Path(expand(cfg.get("learn.models_dir") or "models"))
    return p if p.is_absolute() else ROOT / p


MODELS = models_dir()
