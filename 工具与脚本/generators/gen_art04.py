# -*- coding: utf-8 -*-
"""gen_art04.py —— ART_04 联盟建筑统一生成入口（BUILDING_DELIVERY_V2.2）。

用法（工程根目录）：
    blender -b --factory-startup --python 工具与脚本/generators/gen_art04.py -- --asset all
    blender -b --factory-startup --python 工具与脚本/generators/gen_art04.py -- --asset 骑士营
    blender -b --factory-startup --python 工具与脚本/generators/gen_art04.py -- --asset 靶场,民兵营,礼拜堂

产出（唯一正式模型，无 LOD / 无 _手游_ 后缀）：
    建筑/联盟/<建筑名>/<建筑名>.glb
统计写入 `_temp_qc/ART_04/meta/gen_<建筑名>.json`。
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gen_batch_3_1 as G  # noqa: E402

if __name__ == "__main__":
    G.main()
