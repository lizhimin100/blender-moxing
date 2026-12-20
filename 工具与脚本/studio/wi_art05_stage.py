# -*- coding: utf-8 -*-
"""wi_art05_stage.py —— ART_05 视觉证据渲染端（Blender/Cycles，只读 GLB）。

产出落在 `_temp_qc/ART_05/_tiles/`：
  old_<key>.png / new_<key>.png     同机位旧/新（同一正交取景按两者并集取景）
  strip_<key>_<i>.png               每座 4 机位（400×480；合成 1600×480 检查条）
  sil_<key>.png                     纯黑剪影（透明底）
  wt_*.png                          哨塔：单座、1+伐木场、3+伐木场、5 座+5 步兵（规划/对战）
  comboA.png / comboB.png           58° 交错 5 建筑 + 4 哨塔规划组合
  lineup_true.png                   城镇大厅/驻军堡/兵营/骑士营/礼拜堂 同光同机位真实比例
  meta.json                         各图屏幕锚点（供 compose 叠放标签 / 血条 / 星标）

用法：blender -b --factory-startup --python 工具与脚本/studio/wi_art05_stage.py -- [--only key,key]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from bpy_extras.object_utils import world_to_camera_view

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "_temp_qc" / "ART_05" / "_tiles"
OUT.mkdir(parents=True, exist_ok=True)
A = "建筑/联盟/"

BUILDINGS = [
    ("watchtower", "哨塔"),
    ("lumber", "伐木场"),
    ("farm", "农场"),
    ("blacksmith", "铁匠铺"),
    ("townhall", "城镇大厅"),
    ("garrison", "驻军堡"),
    ("barracks", "兵营"),
]
GLB = {k: A + n + "/" + n + ".glb" for k, n in BUILDINGS}
OLD = {k: A + n + "/_历史版本/" + ("城镇大厅二本_手游_近.glb" if k == "garrison" else n + "_手游_近.glb")
       for k, n in BUILDINGS}
CN = dict(BUILDINGS)
UNIT = "单位/联盟/联盟步兵/方块人_联盟步兵.glb"
REF_KNIGHT = A + "骑士营/骑士营.glb"
REF_CHAPEL = A + "礼拜堂/礼拜堂.glb"

META = {}


# ---------------------------------------------------------------------------
def srgb(h):
    h = h.lstrip("#")
    out = []
    for i in range(3):
        c = int(h[i * 2:i * 2 + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


def reset(samples=20, silhouette=False, transparent=False, ground=True, exposure=0.30,
          world="#8E9AA6", ground_col="#6E7A5B", res=(400, 400)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = transparent or silhouette
    sc.render.resolution_x = res[0]
    sc.render.resolution_y = res[1]
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard" if silhouette else "AgX"
    try:
        sc.view_settings.look = "None" if silhouette else "AgX - Medium High Contrast"
    except Exception:
        pass
    sc.view_settings.exposure = exposure
    w = bpy.data.worlds.new("W")
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (*srgb(world), 1.0)
    bg.inputs[1].default_value = 0.0 if silhouette else 0.74
    if ground and not silhouette:
        bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, -0.002))
        g = bpy.context.object
        g.name = "STAGE_GROUND"
        m = bpy.data.materials.new("G")
        m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*srgb(ground_col), 1)
        m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
        g.data.materials.append(m)
    # lights (fixed directions; energy scaled later by bbox radius)
    return sc


def add_lights(sc, ctr, r):
    def area(name, loc, energy, size, color):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        ob = bpy.data.objects.new(name, ld)
        sc.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = (ctr - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    k = (r / 8.0) ** 2
    area("KEY", ctr + Vector((1.05 * r, 1.35 * r, 1.75 * r)), 4200 * k, 1.7 * r, (1.0, 0.90, 0.78))
    area("FILL", ctr + Vector((-1.35 * r, 0.75 * r, 0.95 * r)), 1500 * k, 2.0 * r, (0.72, 0.83, 1.0))
    area("RIM", ctr + Vector((0.10 * r, -1.55 * r, 1.35 * r)), 2100 * k, 1.6 * r, (0.90, 0.95, 1.0))


def load_items(sc, items, silhouette=False):
    """items: list of (relpath, x, y, z, yaw_deg, scale)"""
    objs = []
    for it in items:
        rel, x, y, z = it[0], it[1], it[2], it[3]
        yaw = it[4] if len(it) > 4 else 0.0
        scl = it[5] if len(it) > 5 else 1.0
        before = set(sc.objects)
        bpy.ops.import_scene.gltf(filepath=str((ROOT / rel).resolve()))
        new = [o for o in sc.objects if o not in before]
        meshes = [o for o in new if o.type == "MESH"]
        # recenter imported group to origin, rotate yaw, then place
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
        dz = -lo.z
        for o in new:
            if o.parent is None:
                o.location.x += -cx
                o.location.y += -cy
                o.location.z += dz
        bpy.context.view_layer.update()
        if abs(yaw) > 1e-6 or abs(scl - 1.0) > 1e-6:
            M = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(yaw), 4, "Z") @ Matrix.Scale(scl, 4)
            for o in new:
                if o.parent is None:
                    o.matrix_world = M @ o.matrix_world
        else:
            for o in new:
                if o.parent is None:
                    o.location.x += x
                    o.location.y += y
                    o.location.z += z
        bpy.context.view_layer.update()
        if silhouette:
            cm = bpy.data.materials.new("SIL_BLACK_%d" % len(objs))
            cm.use_nodes = True
            nt = cm.node_tree
            for n in list(nt.nodes):
                nt.nodes.remove(n)
            out = nt.nodes.new("ShaderNodeOutputMaterial")
            em = nt.nodes.new("ShaderNodeEmission")
            em.inputs["Color"].default_value = (0, 0, 0, 1)
            em.inputs["Strength"].default_value = 0.0
            nt.links.new(em.outputs[0], out.inputs["Surface"])
            for o in meshes:
                for i in range(len(o.data.materials)):
                    o.data.materials[i] = cm
        objs.extend(meshes)
    return objs


def world_pts(objs, ground_obj=None):
    pts = []
    for o in objs:
        mw = o.matrix_world
        for v in o.data.vertices:
            pts.append(mw @ v.co)
    return pts


def fit_view(pts, az, el, margin=1.12):
    a, e = math.radians(az), math.radians(el)
    d = Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))
    fwd = -d
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    # 用 bbox 8 角投影，保证各机位同一尺度/中心稳定（非逐顶点重心）
    corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
    xs = [p.dot(right) for p in corners]
    ys = [p.dot(up) for p in corners]
    zs = [p.dot(d) for p in corners]
    cx = (max(xs) + min(xs)) * 0.5
    cy = (max(ys) + min(ys)) * 0.5
    cz = (max(zs) + min(zs)) * 0.5
    ctr = right * cx + up * cy + d * cz
    span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
    return {"ctr": ctr, "span_x": span_x, "span_y": span_y, "d": d, "fwd": fwd, "right": right, "up": up}


def render(sc, out_png, az, el, fit, ortho_scale=None, margin=1.12, res=None, anchors=None):
    if res:
        sc.render.resolution_x, sc.render.resolution_y = res
    W, H = sc.render.resolution_x, sc.render.resolution_y
    aspect = W / float(H)
    need = max(fit["span_x"] / aspect if aspect >= 1 else fit["span_x"], fit["span_y"] if aspect >= 1 else fit["span_y"] * aspect) * margin
    scale = ortho_scale or need
    cd = bpy.data.cameras.new("CAM")
    cd.type = "ORTHO"
    cd.ortho_scale = scale
    cam = bpy.data.objects.new("CAM", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.location = fit["ctr"] + fit["d"] * 220.0
    cam.rotation_euler = fit["fwd"].to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    out = OUT / out_png
    sc.render.filepath = str(out)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    # anchors: dict name -> world (x,y,z) -> pixel
    anc_px = {}
    if anchors:
        for k, p in anchors.items():
            ndc = world_to_camera_view(sc, cam, Vector(p))
            anc_px[k] = [round(ndc.x * W, 1), round((1.0 - ndc.y) * H, 1)]
    if anchors is not None:
        META.setdefault(out_png, {})["anchors"] = anc_px
        META[out_png]["size"] = [W, H]
        META[out_png]["scale"] = round(scale, 3)
    sc.collection.objects.unlink(cam)
    bpy.data.objects.remove(cam)
    print("[STAGE] %-26s %dx%d %.1fs" % (out_png, W, H, time.time() - t0), flush=True)
    return anc_px


def render_items(items, out_png, az, el, res=(400, 400), margin=1.12, ortho_scale=None,
                 anchors_world=None, silhouette=False, samples=20, transparent=False, ground=True):
    sc = reset(samples=samples, silhouette=silhouette, transparent=transparent, ground=ground, res=res)
    objs = load_items(sc, items, silhouette=silhouette)
    pts = world_pts(objs)
    fit = fit_view(pts, az, el)
    r = max(fit["span_x"], fit["span_y"], 1.0) * 0.45
    if not silhouette:
        add_lights(sc, fit["ctr"], r)
    anc = render(sc, out_png, az, el, fit, ortho_scale=ortho_scale, margin=margin, res=res,
                 anchors=anchors_world)
    return fit, anc


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    opt = ap.parse_args(argv)
    only = set(x for x in opt.only.replace(",", " ").split() if x)
    def want(k):
        return (not only) or (k in only)

    t_all = time.time()
    # ---------- 1) old/new + strips + silhouettes (per building) ----------
    for key, cn in BUILDINGS:
        if not (want("oldnew") or want(key)):
            continue
        # compute union box
        sc = reset(samples=4)
        old_o = load_items(sc, [(OLD[key], 0, 0, 0)])
        pts_old = world_pts(old_o)
        sc = reset(samples=4)
        new_o = load_items(sc, [(GLB[key], 0, 0, 0)])
        pts_new = world_pts(new_o)
        union = pts_old + pts_new
        fit_u = fit_view(union, 34, 26)
        # use unified helper: fit from union points (manual camera)
        def render_union(items, out_png, fit, ground_col="#6E7A5B"):
            sc2 = reset(samples=24, res=(600, 600), ground_col=ground_col)
            load_items(sc2, items)
            add_lights(sc2, fit["ctr"], max(fit["span_x"], fit["span_y"]) * 0.32)
            # ground plane is at z=0 already; shift camera
            W, H = 600, 600
            cd = bpy.data.cameras.new("CAM"); cd.type = "ORTHO"
            cd.ortho_scale = max(fit["span_x"], fit["span_y"]) * 1.10
            cam = bpy.data.objects.new("CAM", cd); sc2.collection.objects.link(cam); sc2.camera = cam
            cam.location = fit["ctr"] + fit["d"] * 220.0
            cam.rotation_euler = fit["fwd"].to_track_quat("-Z", "Y").to_euler()
            sc2.render.filepath = str(OUT / out_png)
            bpy.ops.render.render(write_still=True)
            print("[STAGE] %-26s 600x600" % out_png, flush=True)
        render_union([(OLD[key], 0, 0, 0)], "old_%s.png" % key, fit_u)
        render_union([(GLB[key], 0, 0, 0)], "new_%s.png" % key, fit_u)
        META["old_%s.png" % key] = {"size": [600, 600], "ortho_scale": round(max(fit_u["span_x"], fit_u["span_y"]) * 1.10, 3)}
        META["new_%s.png" % key] = META["old_%s.png" % key]

        # strips 400x480 x4 with same scale for the building
        views = [(34, 26), (0, 14), (90, 22), (0, 58)]
        sc = reset(samples=4)
        objs = load_items(sc, [(GLB[key], 0, 0, 0)])
        pts = world_pts(objs)
        fits = [fit_view(pts, az, el) for az, el in views]
        # common ortho scale for 400x480 (aspect .8333)
        asp = 400 / 480.0
        need = []
        for f in fits:
            need.append(max(f["span_x"] / asp, f["span_y"]) * 1.12)
        sc_common = max(need)
        for i, ((az, el), f) in enumerate(zip(views, fits)):
            render_items([(GLB[key], 0, 0, 0)], "strip_%s_%d.png" % (key, i), az, el, res=(400, 480),
                         ortho_scale=sc_common, margin=1.12)
        META["strip_%s" % key] = {"ortho_scale": round(sc_common, 3), "views": views}

        # silhouette
        render_items([(GLB[key], 0, 0, 0)], "sil_%s.png" % key, 34, 26, res=(360, 360), margin=1.08,
                     silhouette=True, ground=False, transparent=True)
        # single watchtower hero
        if key == "watchtower":
            render_items([(GLB[key], 0, 0, 0)], "wt_single_icon.png", 34, 28, res=(560, 560))
            render_items([(GLB[key], 0, 0, 0)], "wt_single_plan.png", 0, 58, res=(560, 560))

    # ---------- 2) watchtower with producer & infantry ----------
    if not only or "wt" in only:
        # 1 + mill
        render_items([(GLB["lumber"], 0, 0, 0), (GLB["watchtower"], 5.4, 0.7, 0)], "wt_mill_1_plan.png", 0, 58, res=(720, 560))
        # 3 + mill
        items3 = [(GLB["lumber"], 0, 0, 0), (GLB["watchtower"], 5.2, 0.8, 0),
                  (GLB["watchtower"], 9.0, -0.1, 0), (GLB["watchtower"], 12.8, 0.8, 0)]
        render_items(items3, "wt_mill_3_plan.png", 0, 58, res=(900, 560))
        # 5 towers + 5 infantry
        tx = [-10.6, -5.3, 0.0, 5.3, 10.6]
        ux = [-5.6, -2.8, 0.0, 2.8, 5.6]
        items_row = [(GLB["watchtower"], x, 0.0, 0) for x in tx]
        items_row += [(UNIT, x, 3.2, 0, 0) for x in ux]
        anchors = {}
        for i, x in enumerate(ux):
            anchors["head_%d" % i] = (x, 3.2, 2.05)
        for i, x in enumerate(tx):
            anchors["top_%d" % i] = (x, 0.0, 8.15)
        fit, anc = render_items(items_row, "wt_row5_plan.png", 0, 58, res=(1040, 600), anchors_world=anchors)
        fit, anc = render_items(items_row, "wt_row5_battle.png", 6, 33, res=(1040, 560), anchors_world=anchors)
        META["wt_row5_battle.png"]["heads"] = [anc.get("head_%d" % i) for i in range(5)]
        META["wt_row5_battle.png"]["tops"] = [anc.get("top_%d" % i) for i in range(5)]

    # ---------- 3) support combos at 58° ----------
    if not only or "combo" in only:
        # A: 农场—兵营—铁匠铺 (+ 驻军堡 / 城镇大厅) + 4 towers staggered
        itemsA = [
            (GLB["farm"], -19.0, 0.0, 0), (GLB["barracks"], -5.0, 0.0, 0), (GLB["blacksmith"], 9.0, 0.0, 0),
            (GLB["garrison"], 6.0, 12.5, 0), (GLB["townhall"], 20.5, 12.0, 0),
            (GLB["watchtower"], -16.5, 9.0, 0), (GLB["watchtower"], -11.0, 9.4, 0),
            (GLB["watchtower"], -5.5, 9.0, 0), (GLB["watchtower"], 0.0, 9.4, 0),
        ]
        anchors = {}
        for i, it in enumerate(itemsA[:5]):
            anchors["b_%d" % i] = (it[1], it[2], 3.0 + 0.3 * i)
        fitA, _ = render_items(itemsA, "comboA.png", 0, 58, res=(1120, 760), anchors_world=anchors)
        META["comboA.png"]["labels"] = {k: v for k, v in META["comboA.png"]["anchors"].items()}
        # B: 伐木场—兵营 (+ 农场 / 驻军堡 / 城镇大厅) + 3 towers by mill + 1 tower
        itemsB = [
            (GLB["lumber"], -16.0, 0.0, 0), (GLB["barracks"], -2.5, 0.0, 0), (GLB["farm"], 11.5, 0.0, 0),
            (GLB["garrison"], 6.0, 12.5, 0), (GLB["townhall"], 20.5, 12.0, 0),
            (GLB["watchtower"], -22.2, 3.6, 0), (GLB["watchtower"], -21.6, 8.6, 0),
            (GLB["watchtower"], -16.6, 8.4, 0), (GLB["watchtower"], -7.2, 9.4, 0),
        ]
        anchors = {}
        for i, it in enumerate(itemsB[:5]):
            anchors["b_%d" % i] = (it[1], it[2], 3.0 + 0.3 * i)
        anchors["star"] = (-16.0 + 0.72, 2.55, 1.0)
        fitB, _ = render_items(itemsB, "comboB.png", 0, 58, res=(1120, 760), anchors_world=anchors)
        META["comboB.png"]["labels"] = {k: v for k, v in META["comboB.png"]["anchors"].items() if k.startswith("b_")}
        META["comboB.png"]["star"] = META["comboB.png"]["anchors"].get("star")

    # ---------- 4) civic/military comparison true scale ----------
    if not only or "lineup" in only:
        items = [
            (GLB["townhall"], -30.0, 0.0, 0), (GLB["garrison"], -15.0, 0.0, 0),
            (GLB["barracks"], 0.0, 0.0, 0), (REF_KNIGHT, 15.0, 0.0, 0), (REF_CHAPEL, 30.0, 0.0, 0),
        ]
        anchors = {"townhall": (-30.0, 0.0, 8.0), "garrison": (-15.0, 0.0, 5.0), "barracks": (0.0, 0.0, 4.0),
                   "knight": (15.0, 0.0, 9.0), "chapel": (30.0, 0.0, 8.0)}
        render_items(items, "lineup_true.png", 6, 24, res=(1500, 520), anchors_world=anchors)

    META["_generated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    p = OUT.parent / "stage_meta.json"
    old = {}
    if p.exists():
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    old.update(META)
    p.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[STAGE] DONE %.1fs" % (time.time() - t_all), flush=True)


if __name__ == "__main__":
    main()
