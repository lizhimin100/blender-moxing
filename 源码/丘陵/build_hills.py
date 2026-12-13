# -*- coding: utf-8 -*-
"""build_hills.py —— 青绿丘陵 8 件地形套件：一键重跑

    D:\\blender\\blender.exe --background --factory-startup --python 源码\\丘陵\\build_hills.py

流程：重建 → 导出 8 个 .glb → 实测自检表（面数 / 包围盒 / min_z / Scale / 槽位 /
骨骼 / Flat / 色彩锁）→ 42° 比例对照图。

落盘纪律（本仓库的红线）
------------------------
  · **交付件只进 `装饰品/丘陵/`，且只有 8 个 `.glb`** —— 这里不写字号表、不写图；
  · 图集、自检表、对照图全部出到系统 `%TEMP%`，验收完就扔；
  · 脚本自己也在 `源码/丘陵/`，资产目录里不许出现任何 `.py`。

加 `-- --no-shot` 只出模型和表，跳过渲染。
"""
import os
import sys
import tempfile
import time

sys.dont_write_bytecode = True      # 别在仓库里留 __pycache__

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))       # 源码/丘陵/ → 仓库根
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402

import hill_check  # noqa: E402
import hill_items  # noqa: E402
import hill_kit  # noqa: E402
from hill_kit import Kit  # noqa: E402

OUT = os.path.join(ROOT, "装饰品", "丘陵")          # 交付目录：只有 .glb
TMP = tempfile.gettempdir()
BUILD = os.path.join(TMP, "hill_build")             # 图集等中间件：%TEMP%


def log(msg):
    print("[丘陵] " + msg, flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    do_shot = "--no-shot" not in argv

    t0 = time.time()
    hill_kit.reset_scene()
    os.makedirs(BUILD, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)

    png = os.path.join(BUILD, "hill_atlas_main.png")
    hill_kit.write_atlas(png)
    mat, _img = hill_kit.build_material(png)
    log("图集 %d 色 / 单槽 %s" % (len(hill_kit.PALETTE), hill_kit.SLOT_NAMES))

    made = []
    for name, fn, cap, desc in hill_items.ITEMS:
        K = Kit(name)
        fn(K)
        ob = K.finish(name, mat, min_z=hill_items.MIN_Z[name])
        path = os.path.join(OUT, name + ".glb")
        hill_kit.export_glb(path, ob)
        tri = K.tri_count()
        made.append((name, path, cap, tri, desc))
        top = sorted(K.stats.items(), key=lambda kv: -kv[1])[:6]
        log("%-24s 建模 %5d tri（上限 %d）｜%s" % (
            name, tri, cap, " ".join("%s×%d" % kv for kv in top)))
        me = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if me.users == 0:
            bpy.data.meshes.remove(me)

    # ---------------------------------------------------------------- 体检
    # 自检表写 %TEMP%，不进仓库
    rows, audit = hill_check.run([p for _, p, _, _, _ in made], TMP)
    log("实测自检表：\n" + hill_check.table(rows, audit))
    fails = [r for r in rows if r["errors"]]
    if fails:
        log("!! %d 件不合格" % len(fails))
    else:
        log("8 / 8 PASS（面数 / 包围盒 / min_z / Scale / 单槽 / 0 骨 / Flat）")

    # ---------------------------------------------------------------- 出图
    if do_shot:
        import hill_shot
        hill_shot.render(os.path.join(TMP, "丘陵_42度比例对照.png"))
    log("总耗时 %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
