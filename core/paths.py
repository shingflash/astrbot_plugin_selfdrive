# -*- coding: utf-8 -*-
"""路径口径：代码目录 HERE / 数据目录 SELF / 工作区 WS，全仓只在这里算一次（2.0.1）。

- `SELFDRIVE_HOME` 设了 → 运行数据（账本、池子快照、开关文件）放那儿；
  插件形态就是代码在 core/、数据在别处。
- 没设 → 数据跟代码放一起，和 2.0.0 的用法一样。
- `WS` = 数据目录的上一级（工作区根：memory/、alerts.jsonl、CHANGELOG.md 在那儿）。

2.0.0 里这套算法是每个模块各自写一遍的三行 header，漏写了 7 个模块
（introspect / majors / optimize / review / sim_guard / switchboard / alert_forward），
装成插件后它们把数据读写进了 core/。2.0.1 起一律 `from paths import ...`。
"""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent                       # 代码目录
SELF = Path(os.environ.get("SELFDRIVE_HOME") or HERE)         # 数据目录（可外置）
try:                                                          # 数据目录没建过就先建，不然第一个写账本/锁文件的脚本会 FileNotFoundError
    SELF.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
WS = Path(os.environ.get("SELFDRIVE_WS") or SELF.parent)      # 工作区根（memory/ tools/ 所在；插件形态可用 SELFDRIVE_WS 指到数据目录）
