# -*- coding: utf-8 -*-
"""wi_art04_metrics.py —— 队色可见覆盖率实测（渲染材质掩码，不是网格表面积）。

掩码编码（Standard 视图变换、无灯光、纯自发光、透明底）：
  R = team        G = team_trim        B = 其他主体材质        A = 覆盖
统计口径：A>0.5 的可见像素为分母；按通道占优分类。透明背景不计入。
支持同一机位按 512 / 64 / 48 分辨率直接渲染，量 48px/64px 图标上的真实可读队色。

用法：
  blender -b --factory-startup --python 工具与脚本/studio/wi_art04_metrics.py -- \
      --glb 建筑/联盟/骑士营/骑士营.glb --mask _temp_qc/ART_04/_masks/knight_icon.png \
      --az 34 --el 28 --res 512 --stats _temp_qc/ART_04/_masks/knight_icon.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]


def emission_mat(name, rgb):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rgb, 1.0)
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return m


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--mask", required=True)
    ap.add_argument("--stats", default=None)
    ap.add_argument("--az", type=float, default=34.0)
    ap.add_argument("--el", type=float, default=28.0)
    ap.add_argument("--res", type=int, default=512)
    ap.add_argument("--margin", type=float, default=1.085)
    opt = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 4
    sc.cycles.use_denoising = False
    sc.render.film_transparent = True
    sc.render.resolution_x = opt.res
    sc.render.resolution_y = opt.res
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.view_settings.view_transform = "Standard"
    try:
        sc.view_settings.look = "None"
    except Exception:
        pass
    sc.view_settings.exposure = 0.0
    sc.view_settings.gamma = 1.0
    w = bpy.data.worlds.new("MASK_WORLD")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.0

    glb = (ROOT / opt.glb).resolve()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    meshes = [o for o in sc.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("empty GLB")
    m_team = emission_mat("MASK_TEAM", (1, 0, 0))
    m_trim = emission_mat("MASK_TRIM", (0, 1, 0))
    m_other = emission_mat("MASK_OTHER", (0, 0, 1))
    for o in meshes:
        for i, mat in enumerate(o.data.materials):
            nm = (mat.name if mat else "").lower()
            if nm == "team" or nm.endswith("_team") or nm.startswith("team."):
                o.data.materials[i] = m_team
            elif nm == "team_trim" or "team_trim" in nm:
                o.data.materials[i] = m_trim
            else:
                o.data.materials[i] = m_other

    pts = []
    for o in meshes:
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (lo + hi) * 0.5
    cd = bpy.data.cameras.new("MASK_CAM")
    cd.type = "ORTHO"
    cam = bpy.data.objects.new("MASK_CAM", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    a, e = math.radians(opt.az), math.radians(opt.el)
    d = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    fwd = -d
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    xs = [(p - ctr).dot(right) for p in pts]
    ys = [(p - ctr).dot(up) for p in pts]
    wspan, hspan = max(xs) - min(xs), max(ys) - min(ys)
    cd.ortho_scale = max(wspan, hspan) * opt.margin
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = ctr + shift + d * 200.0
    cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()

    out = (ROOT / opt.mask).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)

    # 统计：用 Blender 自带图像像素读回（避免依赖 PIL）
    img = bpy.data.images.load(str(out))
    px = list(img.pixels)
    n = opt.res * opt.res
    total = team = trim = other = 0
    for i in range(n):
        r, g, b, a = px[4 * i:4 * i + 4]
        if a <= 0.5:
            continue
        total += 1
        if r > g + 0.20 and r > b + 0.20:
            team += 1
        elif g > r + 0.20 and g > b + 0.20:
            trim += 1
        else:
            other += 1
    stats = {
        "glb": opt.glb,
        "az": opt.az, "el": opt.el, "res": opt.res,
        "visible_px": total,
        "team_px": team, "trim_px": trim, "other_px": other,
        "team_pct": round(100.0 * team / max(1, total), 2),
        "trim_pct": round(100.0 * trim / max(1, total), 2),
        "team_plus_trim_pct": round(100.0 * (team + trim) / max(1, total), 2),
        "mask": opt.mask,
    }
    if opt.stats:
        sp = (ROOT / opt.stats).resolve()
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[MASK] %s res=%d team=%.2f%% trim=%.2f%% both=%.2f%% visible=%d"
          % (opt.glb, opt.res, stats["team_pct"], stats["trim_pct"], stats["team_plus_trim_pct"], total), flush=True)


if __name__ == "__main__":
    main()
