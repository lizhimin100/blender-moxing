# -*- coding: utf-8 -*-
"""wi_batch31_stage.py —— Batch 3.1 评审图 Blender 渲染端（由 DSH 无头插件驱动）。

产物全部落在 `_temp_qc/_b31_tiles/`：
  lineup_<key>.png     四座修订建筑同机位同光 tile
  family_<key>.png     联盟九建筑（5 原版 + 4 修订）同机位同光 tile
  sil_<key>.png        轮廓识别用 RGBA alpha 图（含场地底座，纯黑体剪影素材）
  sil_arch_<key>.png   诊断用：内存剔除 z<0.30 m 公共底座后的纯建筑剪影（不改 GLB）
  clay_<key>.png       中性泥模 3/4（az 32° / el 26°，内置阴影）
  clay_plan_<key>.png  中性泥模 58° 规划俯视（az 0° / el 58°）
  ninegrid_raw.png     九格玩法构图近似（7×7 m 格 / 8.3 m 间距 / 58° / 占地 41% / 限高 42%）
  ninegrid_meta.json   九格标签像素坐标与缩放实测

CLI：`-- --keys archery,knight --modes beauty,clay,sil_arch,nine`（缺省 = 全量渲染）。

不把任何预览地面、网格、灯光或诊断剔除写回生产 GLB；生产文件只读导入。
"""

import json
import math
import os
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path.cwd()
OUT = ROOT / "_temp_qc" / "_b31_tiles"
OUT.mkdir(parents=True, exist_ok=True)

ITEMS = {
    "archery":   ("建筑/联盟/靶场/靶场_手游_近.glb", "靶场", "ARCHERY RANGE"),
    "militia":   ("建筑/联盟/民兵营/民兵营_手游_近.glb", "民兵营", "MILITIA CAMP"),
    "knight":    ("建筑/联盟/骑士营/骑士营_手游_近.glb", "骑士营", "KNIGHT STABLES"),
    "chapel":    ("建筑/联盟/礼拜堂/礼拜堂_手游_近.glb", "礼拜堂", "CHAPEL"),
    "barracks":  ("建筑/联盟/兵营/兵营_手游_近.glb", "原版兵营", "BARRACKS (ORIGINAL)"),
    "farm":      ("建筑/联盟/农场/农场_手游_近.glb", "原版农场", "FARM (ORIGINAL)"),
    "blacksmith": ("建筑/联盟/铁匠铺/铁匠铺_手游_近.glb", "原版铁匠铺", "BLACKSMITH (ORIGINAL)"),
    "watchtower": ("建筑/联盟/哨塔/哨塔_手游_近.glb", "原版哨塔", "WATCHTOWER (ORIGINAL)"),
    "lumber":    ("建筑/联盟/伐木场/伐木场_手游_近.glb", "原版伐木场", "LUMBER MILL (ORIGINAL)"),
}

LINEUP = ["archery", "militia", "knight", "chapel"]
FAMILY = ["barracks", "farm", "blacksmith", "watchtower", "lumber", "archery", "militia", "knight", "chapel"]
SILHOUETTES = ["barracks", "farm", "archery", "militia", "knight", "chapel"]

NINE_ROWS = [
    ("A", -8.3 * 0.5, [("archery", "A1"), ("barracks", "A2"), ("knight", "A3"), ("watchtower", "A4"), ("chapel", "A5")]),
    ("B",  8.3 * 0.5, [("farm", "B1"), ("militia", "B2"), ("blacksmith", "B3"), ("lumber", "B4")]),
]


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


def setup_beauty(bg_ground=None, exposure=0.28, samples=26):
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
    bgn.inputs[0].default_value = (0.60, 0.64, 0.71, 1.0)
    bgn.inputs[1].default_value = 0.82
    bpy.ops.mesh.primitive_plane_add(size=300, location=(0, 0, 0))
    gp = bpy.context.object
    gp.name = "STAGE_GROUND"
    gp.data.materials.append(_mat("STAGE_GROUND_MAT", srgb("#77726A"), 0.95))
    _area(sc, "KEY", (15, 19, 26), 3600, 12, (1.0, 0.90, 0.78))
    _area(sc, "FILL", (-19, 7, 13), 1300, 14, (0.72, 0.83, 1.0))
    _area(sc, "RIM", (2, -21, 17), 1700, 11, (0.90, 0.95, 1.0))
    return sc


def import_glb(glb_path):
    before = set(o.name for o in bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    return [o for o in bpy.data.objects if o.type == "MESH" and o.name not in before]


def mesh_points(objs):
    pts = []
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        mw = o.matrix_world
        for v in o.data.vertices:
            w = mw @ v.co
            pts.append(w)
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
    return pts, lo, hi


def fit_camera(sc, pts, center, az, el, res, margin=1.13):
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
    xs = [(p - center).dot(right) for p in pts]
    ys = [(p - center).dot(up) for p in pts]
    w = max(xs) - min(xs)
    h = max(ys) - min(ys)
    W, H = res
    cd.ortho_scale = max(w, h * W / float(H)) * margin
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = center + shift + d * 120.0
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    return cam


def _strip_base_for_diagnostic(objs, z_cut=0.30):
    """诊断用：仅在内存里剔除公共场地底座（z 低于切面），不改生产 GLB。"""
    total = 0
    for o in objs:
        if o.type != "MESH":
            continue
        me = o.data
        bm = bmesh.new()
        bm.from_mesh(me)
        mw = o.matrix_world
        kill = [f for f in bm.faces if (mw @ f.calc_center_median()).z < z_cut]
        total += len(kill)
        if kill:
            bmesh.ops.delete(bm, geom=kill, context="FACES")
            bm.to_mesh(me)
            me.update()
        bm.free()
    return total


def _clay_material():
    m = bpy.data.materials.new("CLAY_NEUTRAL")
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.56, 0.55, 0.52, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.88
    bsdf.inputs["Specular IOR Level"].default_value = 0.22
    return m


def render_tile(key, res, mode="beauty"):
    rel, cn, en = ITEMS[key]
    glb = ROOT / rel
    t0 = time.time()
    if mode in ("sil", "sil_arch"):
        reset()
        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = 8
        sc.cycles.use_denoising = False
        sc.render.film_transparent = True
        sc.view_settings.view_transform = "Standard"
        w = bpy.data.worlds.new("W0")
        sc.world = w
        w.use_nodes = True
        w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
        w.node_tree.nodes["Background"].inputs[1].default_value = 0.0
        objs = import_glb(glb)
        if mode == "sil_arch":
            _strip_base_for_diagnostic(objs, 0.30)
        black = bpy.data.materials.new("SIL_BLACK")
        black.use_nodes = True
        nt = black.node_tree
        nt.nodes.clear()
        em = nt.nodes.new("ShaderNodeEmission")
        em.inputs["Color"].default_value = (0, 0, 0, 1)
        em.inputs["Strength"].default_value = 0.0
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        nt.links.new(em.outputs[0], out.inputs[0])
        for o in objs:
            o.data.materials.clear()
            o.data.materials.append(black)
        pts, lo, hi = mesh_points(objs)
        if not pts:
            raise RuntimeError("stripped silhouette has no geometry: %s" % key)
        ctr = (lo + hi) * 0.5
        target = Vector((ctr.x, ctr.y, lo.z + (hi.z - lo.z) * 0.46))
        cam = fit_camera(sc, pts, target, 32.0, 28.0, res, margin=1.12)
        sc.render.resolution_x, sc.render.resolution_y = res
        sc.render.resolution_percentage = 100
        sc.render.image_settings.file_format = "PNG"
        sc.render.image_settings.color_mode = "RGBA"
        fname = "sil_arch_%s.png" % key if mode == "sil_arch" else "sil_%s.png" % key
        sc.render.filepath = str(OUT / fname)
        bpy.ops.render.render(write_still=True)
        print("[STAGE] %s %s %.1fs" % (mode, key, time.time() - t0), flush=True)
        return

    use_clay = mode in ("clay", "clay_plan")
    samples = 36 if use_clay else (34 if mode == "family" else 28)
    sc = setup_beauty(samples=samples)
    if use_clay:
        wbg = sc.world.node_tree.nodes["Background"]
        wbg.inputs[0].default_value = (0.115, 0.120, 0.128, 1.0)
        wbg.inputs[1].default_value = 0.85
        gp = bpy.data.objects.get("STAGE_GROUND")
        if gp:
            gp.data.materials.clear()
            gm = bpy.data.materials.new("CLAY_GROUND")
            gm.use_nodes = True
            gb = gm.node_tree.nodes.get("Principled BSDF")
            gb.inputs["Base Color"].default_value = (0.185, 0.188, 0.195, 1.0)
            gb.inputs["Roughness"].default_value = 0.95
            gp.data.materials.append(gm)
            gp.location.z = 0.004
    objs = import_glb(glb)
    if use_clay:
        clay = _clay_material()
        for o in objs:
            o.data.materials.clear()
            o.data.materials.append(clay)
    pts, lo, hi = mesh_points(objs)
    ctr = (lo + hi) * 0.5
    target = Vector((ctr.x, ctr.y, lo.z + (hi.z - lo.z) * 0.45))
    if mode == "clay_plan":
        cam = fit_camera(sc, pts, target, 0.0, 58.0, res, margin=1.08)
        fname = "clay_plan_%s.png" % key
    else:
        cam = fit_camera(sc, pts, target, 32.0, 26.0, res, margin=1.10)
        fname = ("clay_%s.png" % key) if use_clay else ("%s_%s.png" % (mode, key))
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.filepath = str(OUT / fname)
    bpy.ops.render.render(write_still=True)
    print("[STAGE] %s %s %.1fs" % (mode, key, time.time() - t0), flush=True)


def _tile_plot(sc, cx, cy, idx, mats):
    """7 m × 7 m 战术地块：浅灰绿石板 + 深色细边框 + 极淡的部署区参考线。"""
    w = 7.0
    h = 7.0
    # 顶面
    verts = [(cx - w * 0.5, cy - h * 0.5, 0.012), (cx + w * 0.5, cy - h * 0.5, 0.012),
             (cx + w * 0.5, cy + h * 0.5, 0.012), (cx - w * 0.5, cy + h * 0.5, 0.012)]
    me = bpy.data.meshes.new("PLOT_%02d" % idx)
    me.from_pydata(verts, [], [(0, 1, 2, 3)])
    me.update()
    ob = bpy.data.objects.new("PLOT_%02d" % idx, me)
    sc.collection.objects.link(ob)
    me.materials.append(mats[idx % 2])
    # 边框四条细带（略高于地块 6 mm，不共面）
    bm = _mat("PLOT_EDGE_%02d" % idx, srgb("#3B4448"), 0.95)
    e = 0.085
    for (px, py, sx, sy) in ((cx, cy, w + e * 2, e), (cx, cy, w + e * 2, e),
                             (cx - w * 0.5, cy, e, h), (cx + w * 0.5, cy, e, h)):
        pass
    # 四边用薄盒
    def bar(x, y, sx, sy, z=0.020, mat=bm):
        v = [(x - sx / 2, y - sy / 2, z), (x + sx / 2, y - sy / 2, z),
             (x + sx / 2, y + sy / 2, z), (x - sx / 2, y + sy / 2, z)]
        m2 = bpy.data.meshes.new("PLOTBAR")
        m2.from_pydata(v, [], [(0, 1, 2, 3)])
        m2.update()
        o2 = bpy.data.objects.new("PLOTBAR", m2)
        sc.collection.objects.link(o2)
        m2.materials.append(mat)
    bar(cx, cy - h * 0.5, w + e * 2, e * 2)
    bar(cx, cy + h * 0.5, w + e * 2, e * 2)
    bar(cx - w * 0.5, cy, e * 2, h)
    bar(cx + w * 0.5, cy, e * 2, h)
    # 兵线展示区参考：右下角一个极淡的虚线方框（3 段短条），提示留给部队
    lm = mats[2]
    for k in range(3):
        bar(cx - 2.2 + k * 1.0, cy - 2.55, 0.52, 0.05, 0.022, lm)
    bar(cx - 2.2, cy - 2.3, 0.05, 0.55, 0.022, lm)
    bar(cx + 0.2, cy - 2.3, 0.05, 0.55, 0.022, lm)


def _scaled_import(glb_path):
    """读入 GLB 并包进 Empty；返回 (empty, bbox_size, scale, center_before_offset)。"""
    objs = import_glb(glb_path)
    pts, lo, hi = mesh_points(objs)
    size = hi - lo
    foot = max(size.x, size.y)
    scale = min(2.87 / foot, 2.94 / max(size.z, 1e-6))
    root = bpy.data.objects.new("INST_" + glb_path.stem, None)
    bpy.context.scene.collection.objects.link(root)
    for o in objs:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw
    root.scale = (scale, scale, scale)
    bpy.context.view_layer.update()
    pts2, lo2, hi2 = mesh_points(objs)
    c_s = (lo2 + hi2) * 0.5
    return root, objs, size, scale, Vector((c_s.x, c_s.y, lo2.z))


def render_ninegrid():
    t0 = time.time()
    reset()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 44
    sc.cycles.use_denoising = True
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = 0.58
    w = bpy.data.worlds.new("NINE_WORLD")
    sc.world = w
    w.use_nodes = True
    bgn = w.node_tree.nodes["Background"]
    bgn.inputs[0].default_value = (0.13, 0.16, 0.20, 1.0)
    bgn.inputs[1].default_value = 0.85

    # 大台面（不写入任何资产）
    bpy.ops.mesh.primitive_plane_add(size=240, location=(0, 0, 0.0))
    desk = bpy.context.object
    desk.name = "STAGE_DESK"
    desk.data.materials.append(_mat("STAGE_DESK_MAT", srgb("#2A3139"), 0.95))

    # 灯光：太阳主光（左前上方，投影统一向右后落）+ 两盏大面积柔光补光
    sd = bpy.data.lights.new("SUN", "SUN")
    sd.energy = 2.3
    sd.angle = math.radians(11.0)
    sd.color = (1.0, 0.95, 0.86)
    so = bpy.data.objects.new("SUN", sd)
    sc.collection.objects.link(so)
    so.rotation_euler = Vector((-0.45, -0.55, -0.95)).normalized().to_track_quat("-Z", "Y").to_euler()
    _area(sc, "K1", (20, 26, 38), 6500, 22, (1.0, 0.91, 0.80), target=(0, 0, 0.5))
    _area(sc, "K2", (-22, 10, 26), 2600, 22, (0.78, 0.86, 1.0), target=(0, 0, 0.5))
    _area(sc, "K3", (0, -26, 24), 2200, 18, (0.88, 0.94, 1.0), target=(0, 0, 0.5))

    mats = [_mat("PLOT_A", srgb("#667568"), 0.96), _mat("PLOT_B", srgb("#5F6D62"), 0.96),
            _mat("PLOT_MARK", srgb("#8B998C"), 0.96)]

    pitch = 8.3
    meta = {"pitch": pitch, "plot": 7.0, "foot_target": 2.87, "height_cap": 2.94,
            "camera_az": 0.0, "camera_el": 58.0, "plots": [], "resolution": [1600, 760]}
    all_pts = []
    # 地块底板占用（相机取景用）
    for sx in (-24.2, 24.2):
        for sy in (-8.2, 8.2):
            all_pts.append(Vector((sx, sy, 0.0)))
            all_pts.append(Vector((sx, sy, 2.2)))

    idx = 0
    for row_name, row_y, cells in NINE_ROWS:
        n = len(cells)
        for i, (key, label) in enumerate(cells):
            if n == 5:
                cx = (2 - i) * pitch          # 相机屏幕左 = +X：A1 排在最左
            else:
                cx = -(i - 1.5) * pitch       # 下排 4 格，相对上排整体错半格
            cy = row_y
            _tile_plot(sc, cx, cy, idx, mats)
            idx += 1
            # 建筑：朝屏幕左上（+X 左 / −Y 上）偏移，余下给部队列阵
            anchor = Vector((cx + 0.80, cy - 0.80, 0.0))
            rel = ITEMS[key][0]
            root, objs, size, scale, c_s = _scaled_import(ROOT / rel)
            root.location = (anchor.x - c_s.x, anchor.y - c_s.y, -c_s.z + 0.012)
            bpy.context.view_layer.update()
            pts, lo, hi = mesh_points(objs)
            all_pts.extend(pts)
            meta["plots"].append({
                "label": label, "key": key, "cn": ITEMS[key][1], "row": row_name,
                "plot_center": [cx, cy], "anchor": [anchor.x, anchor.y],
                "scale": round(scale, 4), "display_size": [round(size.x * scale, 3),
                                                          round(size.y * scale, 3),
                                                          round(size.z * scale, 3)],
                "world_min": [round(lo.x, 3), round(lo.y, 3), round(lo.z, 3)],
                "world_max": [round(hi.x, 3), round(hi.y, 3), round(hi.z, 3)],
            })
            print("[NINE] %s %s scale=%.4f display=%.2fx%.2fx%.2f" % (label, key, scale, size.x * scale, size.y * scale, size.z * scale), flush=True)

    # 58° 俯视正交机位（相机在前方 +Y，朝 -Y 俯视）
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
    wspan = max(xs) - min(xs)
    hspan = max(ys) - min(ys)
    cd.ortho_scale = max(wspan, hspan * W / float(H)) * 1.045
    shift = right * ((max(xs) + min(xs)) * 0.5) + up * ((max(ys) + min(ys)) * 0.5)
    cam.location = base_target + shift + d * 140.0
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()

    # 先设置输出分辨率，world_to_camera_view 的像素换算才与最终画幅一致
    sc.render.resolution_x = W
    sc.render.resolution_y = H
    sc.render.resolution_percentage = 100
    # 投影各地块中心与前方标签位，供 PIL 叠加标签
    for p in meta["plots"]:
        cx, cy = p["plot_center"]
        for tag, z in (("center", 0.05), ("front_label", 0.05)):
            v = Vector((cx, cy + 3.55, z)) if tag == "front_label" else Vector((cx, cy, z))
            ndc = world_to_camera_view(sc, cam, v)
            p["px_" + tag] = [round(ndc.x * W, 1), round((1.0 - ndc.y) * H, 1)]
    meta["camera"] = {"ortho_scale": round(cd.ortho_scale, 3), "location": [round(v, 3) for v in cam.location]}
    (OUT / "ninegrid_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.filepath = str(OUT / "ninegrid_raw.png")
    bpy.ops.render.render(write_still=True)
    print("[STAGE] ninegrid %.1fs ortho=%.2f" % (time.time() - t0, cd.ortho_scale), flush=True)


def main():
    t0 = time.time()
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if any(a == "onlynine" for a in argv):
        render_ninegrid()
        print("[STAGE] ONLY-NINE DONE %.1fs" % (time.time() - t0), flush=True)
        return
    keys_filter, modes = None, None
    out_dir_arg = None
    i = 0
    while i < len(argv):
        if argv[i] == "--outdir" and i + 1 < len(argv):
            out_dir_arg = argv[i + 1]
            i += 2
        elif argv[i].startswith("--outdir="):
            out_dir_arg = argv[i].split("=", 1)[1]
            i += 1
        elif argv[i] == "--keys" and i + 1 < len(argv):
            keys_filter = set(x.strip() for x in argv[i + 1].split(",") if x.strip())
            i += 2
        elif argv[i].startswith("--keys="):
            keys_filter = set(x.strip() for x in argv[i].split("=", 1)[1].split(",") if x.strip())
            i += 1
        elif argv[i] == "--modes" and i + 1 < len(argv):
            modes = set(x.strip() for x in argv[i + 1].split(",") if x.strip())
            i += 2
        elif argv[i].startswith("--modes="):
            modes = set(x.strip() for x in argv[i].split("=", 1)[1].split(",") if x.strip())
            i += 1
        else:
            i += 1
    if out_dir_arg:
        global OUT
        p = Path(out_dir_arg)
        OUT = p if p.is_absolute() else (ROOT / p)
        OUT.mkdir(parents=True, exist_ok=True)
    if modes is None:
        modes = {"beauty", "sil", "sil_arch", "clay", "clay_plan", "nine"}
    NEW4 = ["archery", "militia", "knight", "chapel"]

    def wanted(k):
        return keys_filter is None or k in keys_filter

    if "beauty" in modes:
        for k in LINEUP:
            if wanted(k):
                render_tile(k, (560, 500), "lineup")
        for k in FAMILY:
            if wanted(k):
                render_tile(k, (520, 470), "family")
    if "sil" in modes:
        for k in SILHOUETTES:
            if wanted(k):
                render_tile(k, (480, 420), "sil")
    if "sil_arch" in modes:
        for k in NEW4:
            if wanted(k):
                render_tile(k, (480, 420), "sil_arch")
    if "clay" in modes:
        for k in NEW4:
            if wanted(k):
                render_tile(k, (520, 470), "clay")
    if "clay_plan" in modes:
        for k in NEW4:
            if wanted(k):
                render_tile(k, (520, 470), "clay_plan")
    if "nine" in modes:
        render_ninegrid()
    print("[STAGE] DONE modes=%s %.1fs" % (",".join(sorted(modes)), time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
