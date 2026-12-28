# -*- coding: utf-8 -*-
"""下载单词本用的离线词典到 models/dict/（导入一次后完全离线）。

用法：.venv\\Scripts\\python.exe scripts\\download_models.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from wisland.learn import dictionary
    from wisland.learn.dict_download import download_recommended

    print("下载词典 …")
    d = dictionary.get()
    for z in download_recommended(print):
        print("导入", z.name)
        d.import_yomitan(z)
    print("完成")
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main())
