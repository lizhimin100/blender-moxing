# -*- coding: utf-8 -*-
"""build_camp.py —— 规划校场 8 件道具：一键重跑

    D:\\blender\\blender.exe --background --factory-startup --python 源码\\规划校场\\build_camp.py

流程：重建 → 导出 8 个 .glb → 实测自检表 → 58° 对照图。

落盘纪律：交付件只进 `装饰品/夯土棋盘/`（只有 8 个 `.glb`）；
图集 / 自检表 / 对照图全部出到系统 `%TEMP%`。
加 `-- --no-shot` 只出模型和表，跳过渲染。
"""
import os
import sys
import tempfile
import time

sys.dont_write_bytecode = True      # 别在仓库里留 __pycache__

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))       # 源码/规划校场/ → 仓库根
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402

import camp_check  # noqa: E402
import camp_items  # noqa: E402
import camp_kit  # noqa: E402
from camp_kit import Kit  # noqa: E402

OUT = os.path.join(ROOT, "装饰品", "夯土棋盘")      # 交付目录：只有 .glb
TMP = tempfile.gettempdir()
BUILD = os.path.join(TMP, "camp_build")             # 图集等中间件：%TEMP%


def log(msg):
    print("[校场] " + msg, flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    do_shot = "--no-shot" not in argv

    t0 = time.time()
    camp_kit.reset_scene()
    os.makedirs(BUILD, exist_ok=True)

    main_png = os.path.join(BUILD, "camp_atlas_main.png")
    emit_png = os.path.join(BUILD, "camp_atlas_emit.png")
    camp_kit.write_atlas(main_png, [hx for _, hx in camp_kit.PALETTE])
    camp_kit.write_atlas(emit_png, [hx for _, hx in camp_kit.EMIT_TONES])
    mats, img_main, img_emit = camp_kit.build_materials(main_png, emit_png)
    log("图集 %d 色 + 自发光 %d 阶；槽：%s" % (
        len(camp_kit.PALETTE), len(camp_kit.EMIT_TONES), camp_kit.SLOT_NAMES))

    made = []
    for name, fn, cap, desc in camp_items.ITEMS:
        path = os.path.join(OUT, name + ".glb")
        if name == "camp_faction_banner":
            # 军旗要两个节点：杆一件、旗布一件（BannerCloth 供 Godot 飘动）
            K = Kit(name)
            C = Kit("BannerCloth")
            fn(K, C)
            pole = K.finish(name, mats, img_main, img_emit)
            cloth = C.finish("BannerCloth", mats, img_main, img_emit,
                             ground_snap=False)
            cloth.parent = pole
            camp_kit.export_glb(path, [pole, cloth])
            objs = [pole, cloth]
            kit_tri = K.tri_count() + C.tri_count()
        else:
            K = Kit(name)
            fn(K)
            ob = K.finish(name, mats, img_main, img_emit)
            camp_kit.export_glb(path, [ob])
            objs = [ob]
            kit_tri = K.tri_count()
        made.append((name, path, cap, kit_tri, desc))
        log("%-24s 建模 %5d tri（上限 %d）" % (name, kit_tri, cap))
        for ob in objs:
            me = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            if me.users == 0:
                bpy.data.meshes.remove(me)

    # ---------------------------------------------------------------- 体检
    # 自检表写 %TEMP%，不进仓库
    rows, sat = camp_check.run([p for _, p, _, _, _ in made], TMP,
                               palette=camp_kit.PALETTE)
    log("实测自检表：\n" + camp_check.table(rows))
    if sat:
        log("主体饱和度 %.4f vs 作战单位 %.4f → %s（目标 %s）%s" % (
            sat["主体S"], sat["作战单位S"], sat["相对单位"], sat["目标区间"], sat["判定"]))
    fails = [r for r in rows if r["errors"]]
    if fails:
        log("!! %d 件不合格" % len(fails))
    else:
        log("8 / 8 PASS（面数 / 包围盒 / min_z / Scale / 槽位 / 骨骼）")

    # 表里放不下的三条细节，逐条打出来
    dets = dict((n, camp_check.details(p)) for n, p, _, _, _ in made)
    flat = sum(d["flat"] for d in dets.values())
    tri = sum(d["tri"] for d in dets.values())
    log("平面着色：%d/%d 面 = 顶点法线即面法线（全硬边，无平滑组）" % (flat, tri))
    log("BannerCloth：父节点 = %s（旗布独立子节点，Godot 可单独挂飘动）"
        % dets["camp_faction_banner"]["banner_parent"])
    log("自发光：emission_strength = %.2f（需求区间 2.2 ~ 3.5，KHR_materials_emissive_strength）"
        % dets["camp_campfire"]["emissive_strength"])

    # ---------------------------------------------------------------- 出图
    if do_shot:
        import camp_shot
        camp_shot.render(os.path.join(TMP, "camp_preview.png"))
    log("总耗时 %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
