# -*- coding: utf-8 -*-
"""wi_art04_icon.py —— ART_04 正式透明图标渲染（Blender/Cycles，只读 GLB）。

每座建筑：干净场景 → 导入正式 GLB → 统一三点棚光 + 正交 3/4 机位（az 34°, el 28°）
→ 透明底渲染 512×512 RGBA（不写回模型、不加底座/文字/边框）。
再由 wi_art04_icon_post.py 以预乘 alpha 的 Lanczos 降到 256×256，保证边缘无黑/白边。

用法：
  blender -b --factory-startup --python 工具与脚本/studio/wi_art04_icon.py -- \
      --glb 建筑/联盟/兵营/兵营.glb --out _temp_qc/ART_04/_icons_raw/兵营_512.png
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]


def srgb(h):
    h = h.lstrip("#")
    out = []
    for i in range(3):
        c = int(h[i * 2:i * 2 + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def area(sc, name, loc, energy, size, color, target):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    sc.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--az", type=float, default=34.0)
    ap.add_argument("--el", type=float, default=28.0)
    ap.add_argument("--margin", type=float, default=1.085)
    ap.add_argument("--exposure", type=float, default=0.28)
    opt = ap.parse_args(argv)

    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = opt.samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = True
    sc.render.resolution_x = opt.size
    sc.render.resolution_y = opt.size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = opt.exposure
    w = bpy.data.worlds.new("ICON_WORLD")
    sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs[0].default_value = (*srgb("#B9C2D2"), 1.0)
    bgn.inputs[1].default_value = 0.68

    glb = (ROOT / opt.glb).resolve()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    meshes = [o for o in sc.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("empty GLB: %s" % glb)
    pts = []
    for o in meshes:
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (lo + hi) * 0.5
    r = max((hi - lo).length * 0.5, 1.0)

    # 三点棚光（按模型半径缩放能量与尺寸，保证 18 座曝光一致）
    k = (r / 8.0) ** 2
    area(sc, "KEY", ctr + Vector((1.05 * r, 1.35 * r, 1.75 * r)), 4200 * k, 1.7 * r, (1.0, 0.90, 0.78), ctr)
    area(sc, "FILL", ctr + Vector((-1.35 * r, 0.75 * r, 0.95 * r)), 1500 * k, 2.0 * r, (0.72, 0.83, 1.0), ctr)
    area(sc, "RIM", ctr + Vector((0.10 * r, -1.55 * r, 1.35 * r)), 2100 * k, 1.6 * r, (0.90, 0.95, 1.0), ctr)

    cd = bpy.data.cameras.new("ICON_CAM")
    cd.type = "ORTHO"
    cam = bpy.data.objects.new("ICON_CAM", cd)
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

    out = (ROOT / opt.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print("[ICON] %.1fs %s -> %s" % (time.time() - t0, opt.glb, out), flush=True)


if __name__ == "__main__":
    main()
