# -*- coding: utf-8 -*-
"""wi_art04_preview.py —— ART_04 快速单件预览（只读 GLB，不写回资产）。

用法：
  blender -b --factory-startup --python 工具与脚本/studio/wi_art04_preview.py -- \
      --glb 建筑/联盟/骑士营/骑士营.glb --out _temp_qc/ART_04/_iter/knight_v1.png \
      [--az 32 --el 26 --samples 20] [--clay] [--res 1000x840] [--ground "#6F7A5E"]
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


def mat(name, rgb, rough=0.92):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    return m


def area(sc, name, loc, energy, size, color, target=(0, 0, 2.0)):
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
    ap.add_argument("--az", type=float, default=32.0)
    ap.add_argument("--el", type=float, default=26.0)
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--res", default="1000x840")
    ap.add_argument("--margin", type=float, default=1.10)
    ap.add_argument("--clay", action="store_true")
    ap.add_argument("--ground", default="#6E7A5B")
    ap.add_argument("--exposure", type=float, default=0.35)
    opt = ap.parse_args(argv)
    W, H = [int(x) for x in opt.res.lower().split("x")]

    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = opt.samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = False
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = opt.exposure
    w = bpy.data.worlds.new("WORLD")
    sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs[0].default_value = (*srgb("#9AA1B0"), 1.0)
    bgn.inputs[1].default_value = 0.72

    # 临时地形（只用于预览，不写入 GLB）
    bpy.ops.mesh.primitive_plane_add(size=400, location=(0, 0, 0))
    gp = bpy.context.object
    gp.name = "STAGE_GROUND"
    gp.data.materials.append(mat("STAGE_GROUND_MAT", srgb(opt.ground), 0.95))
    area(sc, "KEY", (18, 22, 28), 4200, 14, (1.0, 0.90, 0.78), target=(0, 0, 3.0))
    area(sc, "FILL", (-22, 8, 15), 1500, 16, (0.72, 0.83, 1.0), target=(0, 0, 3.0))
    area(sc, "RIM", (2, -24, 19), 2000, 13, (0.90, 0.95, 1.0), target=(0, 0, 3.0))

    bpy.ops.import_scene.gltf(filepath=str((ROOT / opt.glb).resolve()))
    meshes = [o for o in sc.objects if o.type == "MESH" and o.name != "STAGE_GROUND"]
    if opt.clay:
        cm = mat("CLAY_OVERRIDE", srgb("#B9B2A4"), 0.90)
        for o in meshes:
            for i in range(len(o.data.materials)):
                o.data.materials[i] = cm

    pts = []
    for o in meshes:
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (lo + hi) * 0.5
    cd = bpy.data.cameras.new("CAM")
    cd.type = "ORTHO"
    cam = bpy.data.objects.new("CAM", cd)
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
    cd.ortho_scale = max(wspan, hspan * W / float(H)) * opt.margin
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = ctr + shift + d * 150.0
    cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()

    out = (ROOT / opt.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print("[PREVIEW] %.1fs %s -> %s" % (time.time() - t0, opt.glb, out), flush=True)


if __name__ == "__main__":
    main()
