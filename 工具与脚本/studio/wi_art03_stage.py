# -*- coding: utf-8 -*-
"""wi_art03_stage.py —— ART_03 视觉证据渲染端（Blender/Cycles 无头）。

产出（`_temp_qc/ART_03/_tiles/`）：
  hero_<key>.png    三座新建筑独立高分辨率 3/4 预览（从正式 GLB 直接渲染）
  trio_new.png      三座新建筑同框（同机位、同光、同真实比例）
  family8.png       原版兵营 / 铁匠铺 / 农场 / 伐木场 / 靶场 + 三座新建筑同框
  group_meta.json   同框图的像素锚点（供 compose 叠标签）

不修改任何生产 GLB；全部只读导入。CLI：
  blender -b --factory-startup --python 工具与脚本/studio/wi_art03_stage.py -- --mode all
  --mode hero | trio | family8 | all
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "_temp_qc" / "ART_03" / "_tiles"
OUT.mkdir(parents=True, exist_ok=True)

ITEMS = {
    "barracks":   "建筑/联盟/兵营/兵营_手游_近.glb",
    "blacksmith": "建筑/联盟/铁匠铺/铁匠铺_手游_近.glb",
    "farm":       "建筑/联盟/农场/农场_手游_近.glb",
    "lumber":     "建筑/联盟/伐木场/伐木场_手游_近.glb",
    "archery":    "建筑/联盟/靶场/靶场_手游_近.glb",
    "militia":    "建筑/联盟/民兵营/民兵营_手游_近.glb",
    "knight":     "建筑/联盟/骑士营/骑士营_手游_近.glb",
    "chapel":     "建筑/联盟/礼拜堂/礼拜堂_手游_近.glb",
}
NEW3 = ["knight", "militia", "chapel"]
FAM8 = ["barracks", "blacksmith", "farm", "lumber", "archery", "militia", "knight", "chapel"]
FAM_LABELS = {
    "barracks": ("原版兵营", "BARRACKS · ORIGINAL"),
    "blacksmith": ("原版铁匠铺", "BLACKSMITH · ORIGINAL"),
    "farm": ("原版农场", "FARM · ORIGINAL"),
    "lumber": ("原版伐木场", "LUMBER MILL · ORIGINAL"),
    "archery": ("靶场", "ARCHERY RANGE · R1 保留"),
    "knight": ("新骑士营", "KNIGHT STABLES · ART_03"),
    "militia": ("新民兵营", "MILITIA CAMP · ART_03"),
    "chapel": ("新礼拜堂", "CHAPEL · ART_03"),
}


def srgb(hexstr):
    h = hexstr.lstrip("#")
    out = []
    for i in range(3):
        c = int(h[i * 2:i * 2 + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _mat(name, rgb, rough=0.9, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1.0)
    b.inputs["Roughness"].default_value = rough
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*emit, 1.0)
        b.inputs["Emission Strength"].default_value = emit_strength
    return m


def _area(sc, name, loc, energy, size, color, target=(0, 0, 2.0)):
    ld = bpy.data.lights.new(name, "AREA")
    ld.energy = energy
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    sc.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def setup_beauty(samples=30, exposure=0.30, ground="#6F6B64", world="#9AA1B0"):
    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = exposure
    w = bpy.data.worlds.new("WORLD")
    sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs[0].default_value = (*srgb(world), 1.0)
    bgn.inputs[1].default_value = 0.80
    # 展台地面（不写回任何资产）
    bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, 0))
    gp = bpy.context.object
    gp.name = "STAGE_GROUND"
    gp.data.materials.append(_mat("STAGE_GROUND_MAT", srgb(ground), 0.95))
    _area(sc, "KEY", (18, 22, 28), 4200, 14, (1.0, 0.90, 0.78), target=(0, 0, 2.0))
    _area(sc, "FILL", (-22, 8, 15), 1500, 16, (0.72, 0.83, 1.0), target=(0, 0, 2.0))
    _area(sc, "RIM", (2, -24, 19), 2000, 13, (0.90, 0.95, 1.0), target=(0, 0, 2.0))
    return sc


def import_at(glb, tx, ty, tz=0.0, yaw_deg=0.0):
    """只读导入 GLB 并把占地中心/落地面对齐到 (tx,ty,tz)，不缩放。"""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    new_all = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new_all if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("empty GLB: %s" % glb)
    # 计算落世界点云
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        mw = o.matrix_world
        for v in o.data.vertices:
            w = mw @ v.co
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
    cx, cy = (lo.x + hi.x) * 0.5, (lo.y + hi.y) * 0.5
    dz = tz - lo.z
    if abs(yaw_deg) > 1e-6:
        # 绕 (cx,cy) 旋转
        R = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        for o in new_all:
            if o.parent is None:
                p = Vector((o.location.x - cx, o.location.y - cy, o.location.z))
                p = R @ Vector((p.x, p.y, 0.0))
                o.location = (cx + p.x, cy + p.y, o.location.z)
    for o in new_all:
        if o.parent is None:
            o.location.x += tx - cx
            o.location.y += ty - cy
            o.location.z += dz
    bpy.context.view_layer.update()
    return meshes, new_all


def all_world_points(objs):
    pts = []
    for o in objs:
        if o.type != "MESH":
            continue
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    return pts


def fit_camera(sc, pts, res, az=24.0, el=28.0, margin=1.10, target_override=None):
    W, H = res
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (lo + hi) * 0.5
    if target_override is not None:
        ctr = Vector(target_override)
    cd = bpy.data.cameras.new("CAM")
    cd.type = "ORTHO"
    cam = bpy.data.objects.new("CAM", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    a, e = math.radians(az), math.radians(el)
    d = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    fwd = -d
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    xs = [(p - ctr).dot(right) for p in pts]
    ys = [(p - ctr).dot(up) for p in pts]
    wspan, hspan = max(xs) - min(xs), max(ys) - min(ys)
    cd.ortho_scale = max(wspan, hspan * W / float(H)) * margin
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = ctr + shift + d * 150.0
    cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    bpy.context.view_layer.update()
    return cam, ctr


def render_hero(key, samples=36, res=(1200, 1000)):
    glb = ROOT / ITEMS[key]
    sc = setup_beauty(samples=samples, exposure=0.32)
    meshes, _ = import_at(glb, 0.0, 0.0, 0.0)
    pts = all_world_points(meshes)
    # 3/4 英雄视角：az 32 / el 26（与 ART_02 机位口径一致）
    fit_camera(sc, pts, res, az=32.0, el=26.0, margin=1.12)
    out = OUT / ("hero_%s.png" % key)
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print("[ART03-STAGE] hero %s %.1fs -> %s" % (key, time.time() - t0, out), flush=True)


def render_group(keys, placements, out_name, res, az, el, margin, samples=32, exposure=0.30,
                 world="#9AA1B0", ground="#6F6B64", meta_name=None, anchor_z=0.5):
    sc = setup_beauty(samples=samples, exposure=exposure, world=world, ground=ground)
    all_meshes = []
    per_item = []
    meta = {"resolution": list(res), "camera": {"az": az, "el": el}, "items": []}
    for key, (tx, ty) in zip(keys, placements):
        glb = ROOT / ITEMS[key]
        meshes, _new = import_at(glb, tx, ty, 0.0)
        all_meshes += meshes
        per_item.append((key, tx, ty, meshes))
        meta["items"].append({"key": key, "world": [tx, ty, 0.0]})
    pts = all_world_points(all_meshes)
    cam, ctr = fit_camera(sc, pts, res, az=az, el=el, margin=margin)
    # 记录每个建筑的屏幕包围盒 / 底部标签锚点（供 compose 排版，不写回资产）
    W, H = res
    for it, (key, tx, ty, meshes) in zip(meta["items"], per_item):
        xs, ys = [], []
        for m in meshes:
            mw = m.matrix_world
            for v in m.data.vertices:
                ndc = world_to_camera_view(sc, cam, mw @ v.co)
                xs.append(ndc.x * W); ys.append((1.0 - ndc.y) * H)
        it["px_bbox"] = [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]
        it["px"] = [round((min(xs) + max(xs)) * 0.5, 1), round(max(ys), 1)]
    meta["ortho_scale"] = round(cam.data.ortho_scale, 3)
    out = OUT / out_name
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    if meta_name:
        (OUT / meta_name).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[ART03-STAGE] group %s %.1fs -> %s (ortho %.2f)" % (out_name, time.time() - t0, out, cam.data.ortho_scale), flush=True)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    mode = "all"
    i = 0
    while i < len(argv):
        if argv[i] == "--mode" and i + 1 < len(argv):
            mode = argv[i + 1]; i += 2
        else:
            i += 1
    t0 = time.time()
    if mode in ("all", "hero"):
        for k in NEW3:
            render_hero(k, samples=36, res=(1200, 1000))
    if mode in ("all", "trio"):
        # 环绕次序：画面左→右 = 骑士营 / 民兵营 / 礼拜堂（+X 在画面左）
        render_group(NEW3, [(16.6, 0.0), (0.0, 1.2), (-16.4, 0.2)], "trio_new.png", (2100, 1150),
                     az=22.0, el=27.0, margin=1.08, samples=36, exposure=0.30,
                     meta_name="trio_new_meta.json")
    if mode in ("all", "family8"):
        # 上排：原版四座；下排：靶场 + 新三座。机位略高，统一真实比例、统一光。
        placements = [
            (29.0, -18.6), (9.6, -18.6), (-10.2, -18.6), (-29.2, -18.6),
            (28.5, 17.2), (8.8, 17.0), (-10.2, 17.0), (-29.4, 17.2),
        ]
        render_group(FAM8, placements, "family8.png", (2300, 1260), az=16.0, el=35.0, margin=1.06,
                     samples=28, exposure=0.34, world="#8F97A6", ground="#66635D",
                     meta_name="family8_meta.json")
    print("[ART03-STAGE] DONE mode=%s %.1fs" % (mode, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
