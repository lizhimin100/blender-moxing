# -*- coding: utf-8 -*-
"""wi_art04_stage.py —— ART_04 视觉证据渲染端（Blender/Cycles，只读 GLB）。

产出全部落在 `_temp_qc/ART_04/_tiles/`：
  hero_<key>.png          四座修订建筑独立 3/4 预览（az 32 / el 26，草地临时地面）
  old_<key>.png/new_<key>.png  新旧同机位同尺度对照（union 取景，草地临时地面）
  pair_barracks_knight.png     兵营 + 骑士营同框（真实比例、同机位）
  clay_<key>.png          中性泥模（az 32 / el 26）
  sil_<key>.png           纯黑剪影 RGBA（无地面）
  lineup8.png             8 座核心联盟建筑同框（4 旧 + 4 新，真实比例）
  all18.png               联盟 18 座建筑总览（真实比例）
  ninegrid_raw.png + ninegrid_meta.json   58° 玩法镜头九格（7×7 m 地块 / 8.3 m 间距）
  group_meta.json         同框图中每座建筑的屏幕锚点（供 compose 叠标签）

CLI：
  blender -b --factory-startup --python 工具与脚本/studio/wi_art04_stage.py -- --mode all
  --mode hero|pairs|pair_bk|clay|sil|lineup|all18|nine|all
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
OUT = ROOT / "_temp_qc" / "ART_04" / "_tiles"
OUT.mkdir(parents=True, exist_ok=True)

A = "建筑/联盟/"
ITEMS = {
    "knight": A + "骑士营/骑士营.glb",
    "militia": A + "民兵营/民兵营.glb",
    "archery": A + "靶场/靶场.glb",
    "chapel": A + "礼拜堂/礼拜堂.glb",
    "barracks": A + "兵营/兵营.glb",
    "farm": A + "农场/农场.glb",
    "blacksmith": A + "铁匠铺/铁匠铺.glb",
    "lumber": A + "伐木场/伐木场.glb",
    "watchtower": A + "哨塔/哨塔.glb",
    "arrowtower": A + "箭塔/箭塔.glb",
    "townhall": A + "城镇大厅/城镇大厅.glb",
    "townhall2": A + "驻军堡/驻军堡.glb",
    "sanctum": A + "神秘圣地/神秘圣地.glb",
    "workshop": A + "蒸汽车坊/蒸汽车坊.glb",
    "tavern": A + "酒馆内部/酒馆内部.glb",
    "tent1": A + "初级帐篷/初级帐篷.glb",
    "tent2": A + "中等帐篷/中等帐篷.glb",
    "tent3": A + "豪华帐篷/豪华帐篷.glb",
}
OLD = {
    "knight": A + "骑士营/_历史版本/骑士营_ART03.glb",
    "militia": A + "民兵营/_历史版本/民兵营_ART03.glb",
    "archery": A + "靶场/_历史版本/靶场_R1.glb",
    "chapel": A + "礼拜堂/_历史版本/礼拜堂_ART03.glb",
}
NEW4 = ["knight", "militia", "archery", "chapel"]
CN = {
    "knight": "骑士营", "militia": "民兵营", "archery": "靶场", "chapel": "礼拜堂",
    "barracks": "兵营", "farm": "农场", "blacksmith": "铁匠铺", "lumber": "伐木场",
    "watchtower": "哨塔", "arrowtower": "箭塔", "townhall": "城镇大厅",
    "townhall2": "驻军堡", "sanctum": "神秘圣地", "workshop": "蒸汽车坊",
    "tavern": "酒馆内部", "tent1": "初级帐篷", "tent2": "中等帐篷", "tent3": "豪华帐篷",
}


# ---------------------------------------------------------------------------
# 场景 / 材质 / 灯光 / 相机
# ---------------------------------------------------------------------------

def srgb(h):
    h = h.lstrip("#")
    out = []
    for i in range(3):
        c = int(h[i * 2:i * 2 + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _mat(name, rgb, rough=0.92, emit=None, emit_strength=0.0):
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


def setup_beauty(samples=28, exposure=0.32, ground="#6E7A5B", world="#9AA1B0", clay=False):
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
    bgn.inputs[1].default_value = 0.74
    bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, 0))
    gp = bpy.context.object
    gp.name = "STAGE_GROUND"
    gp.data.materials.append(_mat("STAGE_GROUND_MAT", srgb(ground), 0.95))
    _area(sc, "KEY", (18, 22, 28), 4200, 14, (1.0, 0.90, 0.78), target=(0, 0, 3.0))
    _area(sc, "FILL", (-22, 8, 15), 1500, 16, (0.72, 0.83, 1.0), target=(0, 0, 3.0))
    _area(sc, "RIM", (2, -24, 19), 2000, 13, (0.90, 0.95, 1.0), target=(0, 0, 3.0))
    return sc


def import_glb(glb, tx=0.0, ty=0.0, tz=0.0, yaw_deg=0.0, clay=False):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str((ROOT / glb).resolve()))
    new_all = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new_all if o.type == "MESH"]
    if clay:
        cm = _mat("CLAY_OVERRIDE_%d" % len(bpy.data.objects), srgb("#BDB6A8"), 0.90)
        for o in meshes:
            for i in range(len(o.data.materials)):
                o.data.materials[i] = cm
    # 对齐到 (tx,ty,tz) 并以占地中心为基准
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
        R = Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
        for o in new_all:
            if o.parent is None:
                p = R @ Vector((o.location.x - cx, o.location.y - cy, 0.0))
                o.location = (cx + p.x, cy + p.y, o.location.z)
    for o in new_all:
        if o.parent is None:
            o.location.x += tx - cx
            o.location.y += ty - cy
            o.location.z += dz
    bpy.context.view_layer.update()
    return meshes, new_all


def all_points(objs):
    pts = []
    for o in objs:
        if o.type != "MESH":
            continue
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    return pts


def fit_camera(sc, pts, res, az=32.0, el=26.0, margin=1.10, center=None):
    W, H = res
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    ctr = (lo + hi) * 0.5 if center is None else Vector(center)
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
    cam.location = ctr + shift + d * 180.0
    cam.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    bpy.context.view_layer.update()
    return cam, ctr


def render_single(glb, out, az=32.0, el=26.0, res=(1200, 1000), margin=1.10, samples=28,
                  exposure=0.32, ground="#6E7A5B", world="#9AA1B0", clay=False, fit_pts=None):
    sc = setup_beauty(samples=samples, exposure=exposure, ground=ground, world=world, clay=clay)
    meshes, _ = import_glb(glb, clay=clay)
    pts = all_points(meshes)
    fit_pts = pts if fit_pts is None else fit_pts
    fit_camera(sc, fit_pts, res, az=az, el=el, margin=margin)
    out = OUT / out
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print("[ART04-STAGE] %s %.1fs -> %s" % (out.name, time.time() - t0, out), flush=True)


def glb_points(glb):
    reset()
    meshes, _ = import_glb(glb)
    return all_points(meshes)


def render_pair(old_glb, new_glb, out_old, out_new, az=32.0, el=26.0, res=(1000, 840), margin=1.10,
                samples=26, exposure=0.32, ground="#6E7A5B", world="#9AA1B0"):
    pts_old = glb_points(old_glb)
    pts_new = glb_points(new_glb)
    union = pts_old + pts_new
    # 用 union 的 bbox 与投影范围构造同一相机
    for glb, out in ((old_glb, out_old), (new_glb, out_new)):
        sc = setup_beauty(samples=samples, exposure=exposure, ground=ground, world=world)
        meshes, _ = import_glb(glb)
        fit_camera(sc, union, res, az=az, el=el, margin=margin)
        p = OUT / out
        sc.render.filepath = str(p)
        t0 = time.time()
        bpy.ops.render.render(write_still=True)
        print("[ART04-STAGE] pair %s %.1fs -> %s" % (out, time.time() - t0, p), flush=True)


def render_group(items, out_name, res, az, el, margin, samples=28, exposure=0.32, ground="#6B6F66",
                 world="#9AA1B0", meta_name="group_meta.json", anchor_z=0.25):
    sc = setup_beauty(samples=samples, exposure=exposure, ground=ground, world=world)
    # 大场景太阳主光：避免面光源在 ±30m 外衰减导致边缘建筑发黑
    sd = bpy.data.lights.new("GROUP_SUN", "SUN")
    sd.energy = 3.1
    sd.angle = math.radians(11.0)
    sd.color = (1.0, 0.93, 0.82)
    so = bpy.data.objects.new("GROUP_SUN", sd)
    sc.collection.objects.link(so)
    so.rotation_euler = Vector((-0.45, -0.55, -0.95)).normalized().to_track_quat("-Z", "Y").to_euler()
    sc.world.node_tree.nodes["Background"].inputs[1].default_value = 0.88
    all_meshes = []
    per_item = []
    for it in items:
        key, glb, tx, ty = it[0], it[1], it[2], it[3]
        yaw = it[4] if len(it) > 4 else 0.0
        meshes, _ = import_glb(glb, tx=tx, ty=ty, yaw_deg=yaw)
        all_meshes += meshes
        per_item.append((key, tx, ty, meshes))
    pts = all_points(all_meshes)
    cam, ctr = fit_camera(sc, pts, res, az=az, el=el, margin=margin)
    W, H = res
    meta = {"resolution": list(res), "camera": {"az": az, "el": el}, "ortho_scale": round(cam.data.ortho_scale, 3),
            "items": []}
    for key, tx, ty, meshes in per_item:
        xs, ys = [], []
        for m in meshes:
            mw = m.matrix_world
            for v in m.data.vertices:
                ndc = world_to_camera_view(sc, cam, mw @ v.co)
                xs.append(ndc.x * W)
                ys.append((1.0 - ndc.y) * H)
        meta["items"].append({
            "key": key, "cn": CN.get(key, key),
            "world": [tx, ty],
            "px_bbox": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)],
            "anchor_bottom": [round((min(xs) + max(xs)) * 0.5, 1), round(max(ys), 1)],
        })
    out = OUT / out_name
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    (OUT / meta_name).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[ART04-STAGE] group %s %.1fs -> %s (ortho %.2f)" % (out_name, time.time() - t0, out, cam.data.ortho_scale), flush=True)


def render_clay(key):
    glb = ITEMS[key]
    sc = setup_beauty(samples=26, exposure=0.28, ground="#8E8A82", world="#B7B3AA", clay=True)
    meshes, _ = import_glb(glb, clay=True)
    pts = all_points(meshes)
    fit_camera(sc, pts, (900, 760), az=32.0, el=26.0, margin=1.12)
    out = OUT / ("clay_%s.png" % key)
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    print("[ART04-STAGE] clay_%s %.1fs" % (key, time.time() - t0), flush=True)


def render_sil(key):
    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 8
    sc.cycles.use_denoising = False
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.world = bpy.data.worlds.new("SIL_WORLD")
    sc.world.use_nodes = True
    sc.world.node_tree.nodes["Background"].inputs[1].default_value = 0.0
    bpy.ops.import_scene.gltf(filepath=str((ROOT / ITEMS[key]).resolve()))
    meshes = [o for o in sc.objects if o.type == "MESH"]
    black = bpy.data.materials.new("SIL_BLACK")
    black.use_nodes = True
    nt = black.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (0, 0, 0, 1)
    em.inputs["Strength"].default_value = 0.0
    nt.links.new(em.outputs[0], outn.inputs["Surface"])
    # 用 holdout 更可靠：纯遮挡 → alpha=0? 改用 diffuse black + 透明底需要可见黑色：用 emission 黑色不够（强度0=黑但 alpha 由透明底决定）
    # 直接给所有面一个黑色自发光（强度 1 但颜色为 0 → 仍输出 alpha=1 黑）
    em.inputs["Strength"].default_value = 1.0
    for o in meshes:
        for i in range(len(o.data.materials)):
            o.data.materials[i] = black
    pts = all_points(meshes)
    fit_camera(sc, pts, (900, 760), az=32.0, el=26.0, margin=1.12)
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.film_transparent = True
    out = OUT / ("sil_%s.png" % key)
    sc.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print("[ART04-STAGE] sil_%s" % key, flush=True)


# ---------------------------------------------------------------------------
# 九格玩法镜头（58° 俯视 / 7×7 m 地块 / 8.3 m 间距）
# ---------------------------------------------------------------------------

NINE_ROWS = [
    ("A", -8.3 * 0.5, [("archery", "A1"), ("barracks", "A2"), ("knight", "A3"), ("watchtower", "A4"), ("chapel", "A5")]),
    ("B", 8.3 * 0.5, [("farm", "B1"), ("militia", "B2"), ("blacksmith", "B3"), ("lumber", "B4")]),
]


def _bar(sc, name, x, y, sx, sy, z, mat):
    v = [(x - sx / 2, y - sy / 2, z), (x + sx / 2, y - sy / 2, z),
         (x + sx / 2, y + sy / 2, z), (x - sx / 2, y + sy / 2, z)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(v, [], [(0, 1, 2, 3)])
    me.update()
    ob = bpy.data.objects.new(name, me)
    sc.collection.objects.link(ob)
    me.materials.append(mat)


def _tile_plot(sc, cx, cy, idx, mats, edge_mat):
    w = h = 7.0
    v = [(cx - w / 2, cy - h / 2, 0.012), (cx + w / 2, cy - h / 2, 0.012),
         (cx + w / 2, cy + h / 2, 0.012), (cx - w / 2, cy + h / 2, 0.012)]
    me = bpy.data.meshes.new("PLOT_%02d" % idx)
    me.from_pydata(v, [], [(0, 1, 2, 3)])
    me.update()
    ob = bpy.data.objects.new("PLOT_%02d" % idx, me)
    sc.collection.objects.link(ob)
    me.materials.append(mats[idx % len(mats)])
    e = 0.09
    _bar(sc, "EDGE_T", cx, cy - h / 2, w + e * 2, e * 2, 0.020, edge_mat)
    _bar(sc, "EDGE_B", cx, cy + h / 2, w + e * 2, e * 2, 0.020, edge_mat)
    _bar(sc, "EDGE_L", cx - w / 2, cy, e * 2, h, 0.020, edge_mat)
    _bar(sc, "EDGE_R", cx + w / 2, cy, e * 2, h, 0.020, edge_mat)


def _scaled_import(glb_path):
    meshes, new_all = import_glb(str(glb_path.relative_to(ROOT)))
    pts = all_points(meshes)
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    size = hi - lo
    foot = max(size.x, size.y)
    scale = min(2.87 / foot, 2.94 / max(size.z, 1e-6))
    root = bpy.data.objects.new("INST_" + glb_path.stem, None)
    bpy.context.scene.collection.objects.link(root)
    for o in new_all:
        if o.parent is None:
            mw = o.matrix_world.copy()
            o.parent = root
            o.matrix_world = mw
    root.scale = (scale, scale, scale)
    bpy.context.view_layer.update()
    pts2 = all_points(meshes)
    lo2 = Vector((min(p.x for p in pts2), min(p.y for p in pts2), min(p.z for p in pts2)))
    hi2 = Vector((max(p.x for p in pts2), max(p.y for p in pts2), max(p.z for p in pts2)))
    c_s = (lo2 + hi2) * 0.5
    return root, meshes, size, scale, Vector((c_s.x, c_s.y, lo2.z))


def render_ninegrid():
    t0 = time.time()
    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 40
    sc.cycles.use_denoising = True
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = 0.36
    w = bpy.data.worlds.new("NINE_WORLD")
    sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs[0].default_value = (*srgb("#8C9AA8"), 1.0)
    bgn.inputs[1].default_value = 0.74

    # 大草地（临时预览地形，不写入 GLB）
    bpy.ops.mesh.primitive_plane_add(size=260, location=(0, 0, 0.0))
    grass = bpy.context.object
    grass.name = "STAGE_GRASS"
    grass.data.materials.append(_mat("STAGE_GRASS_MAT", srgb("#506446"), 0.96))
    sd = bpy.data.lights.new("SUN", "SUN")
    sd.energy = 2.2
    sd.angle = math.radians(10.0)
    sd.color = (1.0, 0.95, 0.86)
    so = bpy.data.objects.new("SUN", sd)
    sc.collection.objects.link(so)
    so.rotation_euler = Vector((-0.45, -0.55, -0.95)).normalized().to_track_quat("-Z", "Y").to_euler()
    _area(sc, "K1", (20, 26, 38), 4200, 22, (1.0, 0.91, 0.80), target=(0, 0, 0.5))
    _area(sc, "K2", (-22, 10, 26), 1800, 22, (0.78, 0.86, 1.0), target=(0, 0, 0.5))
    _area(sc, "K3", (0, -26, 24), 1600, 18, (0.88, 0.94, 1.0), target=(0, 0, 0.5))

    mats = [_mat("PLOT_A", srgb("#60744F"), 0.96), _mat("PLOT_B", srgb("#5A6E4A"), 0.96)]
    edge_mat = _mat("PLOT_EDGE", srgb("#4B4032"), 0.96)
    mark_mat = _mat("PLOT_MARK", srgb("#9A8F72"), 0.96)

    pitch = 8.3
    meta = {"pitch": pitch, "plot": 7.0, "foot_target": 2.87, "height_cap": 2.94,
            "camera_az": 0.0, "camera_el": 58.0, "plots": [], "resolution": [1800, 920],
            "terrain": "neutral game-like grass + 9 light plots (temporary preview only)"}
    all_pts = []
    for sx in (-24.2, 24.2):
        for sy in (-8.2, 8.2):
            all_pts.append(Vector((sx, sy, 0.0)))
            all_pts.append(Vector((sx, sy, 2.2)))
    idx = 0
    for row_name, row_y, cells in NINE_ROWS:
        n = len(cells)
        for i, (key, label) in enumerate(cells):
            cx = (2 - i) * pitch if n == 5 else -(i - 1.5) * pitch
            cy = row_y
            _tile_plot(sc, cx, cy, idx, mats, edge_mat)
            # 部署区参考线（留给部队列阵的淡色短标）
            for k in range(3):
                _bar(sc, "MARK_%02d_%d" % (idx, k), cx - 2.2 + k * 1.0, cy - 2.55, 0.52, 0.05, 0.022, mark_mat)
            idx += 1
            anchor = Vector((cx + 0.80, cy - 0.80, 0.0))
            root, meshes, size, scale, c_s = _scaled_import(ROOT / ITEMS[key])
            root.location = (anchor.x - c_s.x, anchor.y - c_s.y, -c_s.z + 0.012)
            bpy.context.view_layer.update()
            pts = all_points(meshes)
            all_pts.extend(pts)
            lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
            hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
            meta["plots"].append({
                "label": label, "key": key, "cn": CN[key], "row": row_name,
                "plot_center": [cx, cy], "anchor": [anchor.x, anchor.y],
                "scale": round(scale, 4),
                "display_size": [round(size.x * scale, 3), round(size.y * scale, 3), round(size.z * scale, 3)],
                "world_min": [round(lo.x, 3), round(lo.y, 3), round(lo.z, 3)],
                "world_max": [round(hi.x, 3), round(hi.y, 3), round(hi.z, 3)],
            })
            print("[NINE] %s %s scale=%.4f display=%.2fx%.2fx%.2f" % (label, key, scale, size.x * scale, size.y * scale, size.z * scale), flush=True)

    W, H = meta["resolution"]
    cd = bpy.data.cameras.new("NINE_CAM")
    cd.type = "ORTHO"
    cam = bpy.data.objects.new("NINE_CAM", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    az, el = 0.0, 58.0
    a, e = math.radians(az), math.radians(el)
    d = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    fwd = -d
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    base_target = Vector((0.0, 0.0, 0.6))
    xs = [(p - base_target).dot(right) for p in all_pts]
    ys = [(p - base_target).dot(up) for p in all_pts]
    wspan, hspan = max(xs) - min(xs), max(ys) - min(ys)
    cd.ortho_scale = max(wspan, hspan * W / float(H)) * 1.055
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = base_target + shift + d * 140.0
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    bpy.context.view_layer.update()
    for p in meta["plots"]:
        cx, cy = p["plot_center"]
        for tag, z in (("center", 0.05), ("front_label", 0.05)):
            ndc = world_to_camera_view(sc, cam, Vector((cx, cy - 3.1 if tag == "front_label" else cy, z)))
            p[tag + "_px"] = [round(ndc.x * W, 1), round((1.0 - ndc.y) * H, 1)]
    meta["ortho_scale"] = round(cd.ortho_scale, 3)
    (OUT / "ninegrid_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sc.render.filepath = str(OUT / "ninegrid_raw.png")
    bpy.ops.render.render(write_still=True)
    print("[ART04-STAGE] ninegrid %.1fs ortho=%.2f" % (time.time() - t0, cd.ortho_scale), flush=True)


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    mode = "all"
    i = 0
    while i < len(argv):
        if argv[i] == "--mode" and i + 1 < len(argv):
            mode = argv[i + 1]
            i += 2
        else:
            i += 1
    t0 = time.time()
    if mode in ("all", "hero"):
        for k in NEW4:
            render_single(ITEMS[k], "hero_%s.png" % k, az=32.0, el=26.0, res=(1200, 1000), margin=1.10, samples=34)
    if mode in ("all", "pairs"):
        for k in NEW4:
            render_pair(OLD[k], ITEMS[k], "old_%s.png" % k, "new_%s.png" % k, az=32.0, el=26.0, res=(1000, 840), margin=1.10)
    if mode in ("all", "pair_bk"):
        render_group([
            ("barracks", ITEMS["barracks"], 8.2, 0.0),
            ("knight", ITEMS["knight"], -8.4, 0.6),
        ], "pair_barracks_knight.png", (1800, 980), az=26.0, el=27.0, margin=1.10, samples=30,
            ground="#6E7A5B", world="#9AA1B0", meta_name="pair_bk_meta.json")
    if mode in ("all", "clay"):
        for k in NEW4:
            render_clay(k)
    if mode in ("all", "sil"):
        for k in NEW4:
            render_sil(k)
    if mode in ("all", "lineup"):
        render_group([
            ("barracks", ITEMS["barracks"], 31.2, -12.6),
            ("farm", ITEMS["farm"], 10.4, -12.6),
            ("blacksmith", ITEMS["blacksmith"], -10.4, -12.6),
            ("lumber", ITEMS["lumber"], -31.2, -12.6),
            ("archery", ITEMS["archery"], 31.0, 12.6),
            ("militia", ITEMS["militia"], 10.4, 12.4),
            ("knight", ITEMS["knight"], -10.4, 12.4),
            ("chapel", ITEMS["chapel"], -31.2, 12.6),
        ], "lineup8.png", (2400, 1200), az=18.0, el=32.0, margin=1.05, samples=30, exposure=0.42,
            ground="#77756C", world="#9AA1B0", meta_name="lineup8_meta.json")
    if mode in ("all", "all18"):
        render_group([
            ("townhall", ITEMS["townhall"], 65.0, -30.0), ("townhall2", ITEMS["townhall2"], 39.0, -30.0),
            ("sanctum", ITEMS["sanctum"], 13.0, -30.0), ("barracks", ITEMS["barracks"], -13.0, -30.0),
            ("knight", ITEMS["knight"], -39.0, -30.0), ("chapel", ITEMS["chapel"], -65.0, -30.0),
            ("farm", ITEMS["farm"], 65.0, 0.0), ("blacksmith", ITEMS["blacksmith"], 39.0, 0.0),
            ("lumber", ITEMS["lumber"], 13.0, 0.0), ("watchtower", ITEMS["watchtower"], -13.0, 0.0),
            ("arrowtower", ITEMS["arrowtower"], -39.0, 0.0), ("workshop", ITEMS["workshop"], -65.0, 0.0),
            ("archery", ITEMS["archery"], 65.0, 30.0), ("militia", ITEMS["militia"], 39.0, 30.0),
            ("tavern", ITEMS["tavern"], 13.0, 30.0), ("tent1", ITEMS["tent1"], -13.0, 30.0),
            ("tent2", ITEMS["tent2"], -39.0, 30.0), ("tent3", ITEMS["tent3"], -65.0, 30.0),
        ], "all18.png", (4000, 2000), az=0.0, el=38.0, margin=1.04, samples=24, exposure=0.44,
            ground="#74766C", world="#9AA1B0", meta_name="all18_meta.json")
    if mode in ("all", "nine"):
        render_ninegrid()
    print("[ART04-STAGE] DONE mode=%s %.1fs" % (mode, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
