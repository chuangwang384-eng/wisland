# -*- coding: utf-8 -*-
"""让测试能直接 import wisland：pytest 只会把 tests/ 放进 sys.path。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
