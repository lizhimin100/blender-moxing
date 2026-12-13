# -*- coding: utf-8 -*-
"""camp_shot.py —— 58° 俯视比例对照图（EEVEE，+Y 正面三点手办光）

一张图要能 5 秒定稿，只需要三件事成立：
    1. 相机是 **58° 俯视 + 轻微偏轴（az = −9°）**，和游戏里看棋盘的角度一致；
    2. 光是从 **正面左上 / 正面左下 / 背后** 来的三点，模拟微缩手办的展台光；
    3. 右边并排站着 `方块人_联盟步兵.glb`（1.76 m）与 `兵营.glb`（11.75 m）当尺子。

8 件摆件排两行（后排 4 件 / 前排 4 件）：一行排开会把画面拉到 37 m 宽，
每件只剩 130 px；两行后画幅收窄到 25 m，摆件大一倍，而且前后排互不遮挡。

导入标杆 GLB 时按"无材质且无顶点组"清掉 glTF 带进来的探针球（蒙皮件导入时
自动生成的 80 面 Icosphere 骨形）—— 这条是硬红线，写死在 clean_probe() 里。
"""
import math
import os

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "装饰品", "夯土棋盘")

# (文件名, 中文, 高度, 画面 x 中心, 行 y)
# 相机在 +Y 正面，世界 +X 落在画面**左边**：想让瞭望哨出现在最左边，它就得拿最大 X。
# 行 y：+5.6 是靠近相机的一排（画面下沿），0 是后排；后排高，前排矮，互不遮挡。
LAYOUT = [
    ("camp_watchtower", "瞭望哨", "14.10 m", 9.9, 0.0),
    ("camp_faction_banner", "军旗", "5.72 m", 4.9, 0.0),
    ("camp_training_dummy", "训练假人", "2.08 m", 2.95, 0.0),
    ("camp_armor_rack", "盔甲架", "2.25 m", 0.60, 0.0),
    ("camp_low_edge_props", "碎石草簇", "0.36 m", 9.9, 5.6),
    ("camp_campfire", "营火", "0.46 m", 6.9, 5.6),
    ("camp_supplies_cluster", "补给堆", "1.14 m", 4.2, 5.6),
    ("camp_wooden_fence", "木栅栏", "1.10 m", 0.9, 5.6),
]

REFS = [
    ("unit", os.path.join(ROOT, "单位", "联盟", "联盟步兵", "方块人_联盟步兵.glb"),
     "联盟步兵", "1.76 m", -1.5, 9.2),
    ("barracks", os.path.join(ROOT, "建筑", "联盟", "兵营", "兵营.glb"),
     "兵营", "11.75 m", -8.10, 0.3),
]

EL, AZ = 58.0, -9.0
RES_X, RES_Y = 5200, 3600


# ---------------------------------------------------------------- 导入 / 清理

def import_glb(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [o for o in bpy.data.objects if o not in before]


def clean_probe(objs):
    """glTF 导入附带的探针球：无材质 + 无顶点组 —— 一律清掉。

    实测是蒙皮件（联盟步兵）导入时插件给骨架建的 80 面 Icosphere 骨形，
    它落在原点且会被渲出来，不清掉画面正中就多一颗球。
    返回 (存活对象, 清理记录)。
    """
    killed, alive = [], []
    for o in list(objs):
        if o.type != 'MESH':
            alive.append(o)
            continue
        if len(o.material_slots) == 0 and len(o.vertex_groups) == 0:
            killed.append("%s(%d 面)" % (o.name, len(o.data.polygons)))
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me.users == 0:
                bpy.data.meshes.remove(me)
        else:
            alive.append(o)
    return alive, killed


def world_bbox(objs):
    bpy.context.view_layer.update()
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    dg = bpy.context.evaluated_depsgraph_get()
    for o in objs:
        if o.type != 'MESH':
            continue
        oe = o.evaluated_get(dg)
        for c in oe.bound_box:
            p = oe.matrix_world @ Vector(c)
            for i in range(3):
                lo[i] = min(lo[i], p[i])
                hi[i] = max(hi[i], p[i])
    return lo, hi


def move_roots(objs, dx, dy):
    for o in objs:
        if o.parent is None:
            o.location.x += dx
            o.location.y += dy


# ---------------------------------------------------------------- 场地 / 光

def make_ground():
    tex = os.path.join(ROOT, "纹理", "dirt_base.png")
    w, d, rep = 190.0, 140.0, 26.0
    me = bpy.data.meshes.new("ground")
    me.from_pydata([(-w / 2, -d / 2, 0), (w / 2, -d / 2, 0),
                    (w / 2, d / 2, 0), (-w / 2, d / 2, 0)], [], [(0, 1, 2, 3)])
    me.update()
    uv = me.uv_layers.new(name="UVMap")
    for loop, co in zip(uv.data, [(0, 0), (rep, 0), (rep, rep), (0, rep)]):
        loop.uv = co
    ob = bpy.data.objects.new("ground", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location.z = -0.02

    m = bpy.data.materials.new("ground_mat")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    if os.path.exists(tex):
        img = bpy.data.images.load(tex)
        img.name = "dirt_base"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        tn.extension = 'REPEAT'
        nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.35, 0.29, 0.21, 1)
    bsdf.inputs["Roughness"].default_value = 0.98
    bsdf.inputs["Metallic"].default_value = 0.0
    ob.data.materials.append(m)
    return ob


def make_world():
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.085, 0.094, 0.118, 1.0)
    bg.inputs[1].default_value = 1.15
    bpy.context.scene.world = w


def make_lights(fire_x, fire_y):
    specs = [
        # (名字, 传播方向, 强度, 颜色, 角径)  —— 传播方向 -Y = 从正面（+Y）打过来
        # key 从画面左前方来，阴影落向画面右侧 —— 11.75 m 的兵营才不会把 8 件摆件
        # 全扣在一条 7 m 长的黑影里（第一版就是这个毛病）
        ("key",  (-0.44, -0.60, -0.67), 3.4, (1.00, 0.96, 0.90), 0.040),
        ("fill", (0.62, -0.52, -0.32), 1.05, (0.80, 0.87, 1.00), 0.160),
        ("rim",  (0.06, 0.88, -0.34), 2.1, (1.00, 0.92, 0.80), 0.070),
    ]
    for name, d, energy, col, ang in specs:
        lamp = bpy.data.lights.new(name, 'SUN')
        lamp.energy = energy
        lamp.color = col
        lamp.angle = ang
        ob = bpy.data.objects.new(name, lamp)
        bpy.context.scene.collection.objects.link(ob)
        ob.rotation_euler = Vector(d).normalized().to_track_quat('-Z', 'Y').to_euler()
        ob.location = (0, 0, 40)
    # 火塘暖光：让营火在地面上有一小片暖色，不然那块自发光像贴纸
    pl = bpy.data.lights.new("fire", 'POINT')
    pl.energy = 55.0
    pl.color = (1.0, 0.55, 0.22)
    pl.shadow_soft_size = 0.45
    ob = bpy.data.objects.new("fire", pl)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = (fire_x, fire_y, 0.45)


# ---------------------------------------------------------------- 标注

def load_font():
    for p in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc",
              r"C:\Windows\Fonts\simhei.ttf"):
        if os.path.exists(p):
            try:
                return bpy.data.fonts.load(p)
            except Exception:
                continue
    return None


def make_label(text, at, font, size=0.42, color=(0.93, 0.92, 0.85)):
    """平贴地面的字：不 billboard、不悬空，字本身不会挡住任何一件摆件。"""
    cu = bpy.data.curves.new(text, 'FONT')
    cu.body = text
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.size = size
    if font:
        cu.font = font
    ob = bpy.data.objects.new("label_" + text[:12], cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = at
    # 平贴地面的字：相机在 +Y，字的 +Y 是画面下方 —— 绕 Z 转 180° 才正着读
    ob.rotation_euler = (0.0, 0.0, math.pi)
    m = bpy.data.materials.new("label_mat")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = (color[0], color[1], color[2], 1.0)
    em.inputs[1].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs[0])
    cu.materials.append(m)
    return ob


def setup_glow(sc):
    """EEVEE 已无 bloom：辉光只能走合成。5.x 的 Glare 改为 socket 输入。"""
    try:
        ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
        ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
        sc.compositing_node_group = ng
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        for k, v in (("Type", 'Fog Glow'), ("Quality", 'High'),
                     ("Threshold", 0.90), ("Size", 0.55), ("Strength", 1.5)):
            if k in gl.inputs:
                gl.inputs[k].default_value = v
        gout = ng.nodes.new("NodeGroupOutput")
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs["Image"], gout.inputs[0])
        return True
    except Exception as e:
        print("[shot] 辉光合成不可用（不影响主体）：%s" % e)
        return False


# ---------------------------------------------------------------- 主流程

def render(out_png):
    sc = bpy.context.scene
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)

    groups = []
    for name, cn, htxt, tx, ty in LAYOUT:
        objs = import_glb(os.path.join(OUT, name + ".glb"))
        objs, killed = clean_probe(objs)
        if killed:
            print("[shot] 清探针：%s -> %s" % (name, killed))
        lo, hi = world_bbox(objs)
        move_roots(objs, tx - (lo.x + hi.x) / 2, ty - (lo.y + hi.y) / 2)
        lo, hi = world_bbox(objs)
        groups.append({"lo": lo, "hi": hi, "cn": cn, "h": htxt, "kind": "item"})

    for kind, path, cn, htxt, tx, ty in REFS:
        objs = import_glb(path)
        objs, killed = clean_probe(objs)
        if killed:
            print("[shot] 清探针：%s -> %s" % (cn, killed))
        lo, hi = world_bbox(objs)
        move_roots(objs, tx - (lo.x + hi.x) / 2, ty - (lo.y + hi.y) / 2)
        lo, hi = world_bbox(objs)
        groups.append({"lo": lo, "hi": hi, "cn": cn, "h": htxt, "kind": kind})

    make_ground()
    make_world()
    fire = [g for g in groups if g["cn"] == "营火"]
    make_lights(fire[0]["lo"].x + 0.1 if fire else 0.0,
                fire[0]["lo"].y + 0.2 if fire else 0.0)

    # ---- 相机：58° 俯视，正交（比例尺必须无透视畸变）
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = 'ORTHO'
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    el, az = math.radians(EL), math.radians(AZ)
    d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.view_layer.update()
    rot = cam.matrix_world.to_3x3()
    inv = rot.transposed()

    # ---- 字：每件脚下一行，平贴地面（往相机方向让 0.48 m，落在画面下方）
    font = load_font()
    for i, g in enumerate(groups):
        cx = (g["lo"].x + g["hi"].x) / 2
        # 相邻两件的字错开 0.85 m 落点：2 m 间距放 2.4 m 宽的字必然叠字
        y = g["hi"].y + (0.48 if g["kind"] == "item" else 0.95) + (0.85 if i % 2 else 0.0)
        make_label("%s  %s" % (g["cn"], g["h"]), (cx, y, 0.035), font,
                   0.34 if g["kind"] == "item" else 0.46,
                   color=(0.86, 0.87, 0.80) if g["kind"] == "item" else (0.96, 0.94, 0.85))
    make_label("规划校场 · 8 件摆件 · 58° 俯视", (5.8, 9.8, 0.035), font, 0.46,
               color=(0.70, 0.73, 0.64))
    make_label("1 unit = 1 m · 尺子：联盟步兵 1.76 m / 兵营 11.75 m", (5.8, 10.6, 0.035),
               font, 0.38, color=(0.58, 0.62, 0.54))

    # ---- 取景：把 10 件 + 字的落点全塞进画面
    pts = []
    for g in groups:
        lo, hi = g["lo"], g["hi"]
        for x in (lo.x, hi.x):
            for y in (lo.y, hi.y):
                for z in (lo.z, hi.z):
                    pts.append(Vector((x, y, z)))
    for g in groups:
        cx = (g["lo"].x + g["hi"].x) / 2
        pts.append(Vector((cx, g["hi"].y + 1.3, 0.0)))
    pts.append(Vector((1.4, 10.9, 0.0)))
    pts.append(Vector((10.2, 10.9, 0.0)))

    target = Vector((0.0, 0.0, 0.0))
    for _ in range(3):
        us, vs = [], []
        for p in pts:
            v = inv @ (p - target)
            us.append(v.x)
            vs.append(v.y)
        target = target + rot @ Vector(((min(us) + max(us)) / 2,
                                        (min(vs) + max(vs)) / 2, 0.0))
    cam.location = target + d * 300.0
    cam_data.clip_start = 1.0
    cam_data.clip_end = 800.0

    aspect = RES_X / float(RES_Y)
    need_w = (max(us) - min(us)) * 1.035
    need_h = (max(vs) - min(vs)) * 1.045 * aspect
    cam_data.ortho_scale = max(need_w, need_h, 8.0)
    px_per_m = RES_X / cam_data.ortho_scale

    # ---- 渲染设置
    sc.render.engine = 'BLENDER_EEVEE'
    sc.render.resolution_x = RES_X
    sc.render.resolution_y = RES_Y
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.compression = 100
    sc.render.filepath = out_png
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0.0
    if hasattr(sc, "eevee"):
        for k, v in (("taa_render_samples", 64), ("use_gtao", True),
                     ("use_shadows", True), ("use_raytracing", True)):
            if hasattr(sc.eevee, k):
                try:
                    setattr(sc.eevee, k, v)
                except Exception:
                    pass
    setup_glow(sc)

    bpy.ops.render.render(write_still=True)
    print("[shot] 写入 %s" % out_png)
    print("[shot] ortho=%.2f m，%.1f px/m，中心 (%.1f, %.1f, %.1f)，方位 %.0f° 俯角 %.0f°" % (
        cam_data.ortho_scale, px_per_m, target.x, target.y, target.z, AZ, EL))
    return out_png


if __name__ == "__main__":
    import tempfile
    # 验收预览图永久红线：只出到系统 %TEMP%，绝不落进资产仓
    render(os.path.join(tempfile.gettempdir(), "camp_preview.png"))
