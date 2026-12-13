# -*- coding: utf-8 -*-
"""hill_shot.py —— 42° 战斗俯视比例对照图（EEVEE，+Y 正面三点手办光）

一张图能不能 5 秒定稿，只看三件事：
    1. 相机是 **42° 战斗俯角 + 轻微偏轴（az = −16°）**，和战斗里看山谷的角度一致；
    2. 光是 **正面左上 key / 正面右下 fill / 背后 rim** 三点，模拟手办展台光；
    3. 前线并排站着 `方块人_联盟步兵.glb`（1.76 m）与 `兵营.glb`（11.75 m）当尺子。

导入标杆 GLB 时按"无材质且无顶点组"清掉 glTF 带进来的 80 面原点 Icosphere 探针
（蒙皮件导入时插件自动建的骨形）—— 这条是硬红线，写死在 clean_probe() 里。

坐标记忆：相机在 +Y 侧俯视，所以 **y 越大 = 越靠前（画面下沿）**，
山体在 y 负、叙事件与尺子在 y 正。别按"y 越大越靠后"想，会摆反。
"""
import math
import os

import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

# (文件, 中文名, x, y, 绕 Z 转角度)   —— 相机在 +Y，所以**世界 +X 落在画面左边**
LAYOUT = [
    # ---- 后排：山体 + 尺子
    ("hills_cliff_large", "大崖壁", 10.0, -6.2, 0.0),
    ("hills_cliff_medium", "中崖坡", -3.0, -6.4, -8.0),
    # ---- 前排：巨石 / 树 / 叙事件
    ("hills_rock_cluster_a", "巨石 A", 16.2, 3.6, 14.0),
    ("hills_rock_cluster_b", "巨石 B", 11.4, 3.4, -9.0),
    ("hills_tree_pine_a", "松树", 6.0, 3.6, 0.0),
    ("hills_tree_broadleaf_b", "阔叶树", 1.4, 3.5, -12.0),
    ("hills_ruin_milestone", "断碑路牌", -3.2, 3.5, 0.0),
    ("hills_bush_low", "矮灌木", -6.8, 3.6, 0.0),
]

# 标注微调 (dx, dy)：dy 两档错开，避免字压字
LABEL_NUDGE = {
    "大崖壁": (1.4, 1.2), "中崖坡": (0.0, 1.2),
    "巨石 A": (-0.6, 2.7), "巨石 B": (0.2, 2.2),
    "松树": (0.3, 2.0), "阔叶树": (0.2, 2.1),
    "断碑路牌": (0.0, 1.3), "矮灌木": (0.0, 2.2),
    "联盟步兵": (0.0, 1.0), "兵营": (0.0, 1.4),
}

# (键, 路径, 名, 高, x, y)
REFS = [
    ("unit", os.path.join(ROOT, "单位", "联盟", "联盟步兵", "方块人_联盟步兵.glb"),
     "联盟步兵", "1.76 m", -11.0, 3.9),
    ("barracks", os.path.join(ROOT, "建筑", "联盟", "兵营", "兵营.glb"),
     "兵营", "11.75 m", -18.2, -5.4),
]

EL, AZ = 42.0, -16.0
RES_X, RES_Y = 5600, 3360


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


def place(objs, x, y, rz):
    """只动根对象：用世界矩阵左乘，绝不碰导入器加的那层 Y-up→Z-up 旋转。"""
    M = (Matrix.Translation((x, y, 0.0)) @ Matrix.Rotation(math.radians(rz), 4, 'Z'))
    for o in objs:
        if o.parent is None:
            o.matrix_world = M @ o.matrix_world


def world_bbox(objs):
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


# ---------------------------------------------------------------- 场地 / 光

def make_ground():
    tex = os.path.join(ROOT, "纹理", "grass_muted.png")
    w, d, rep = 240.0, 170.0, 108.0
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
        img.name = "grass_muted"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        tn.extension = 'REPEAT'
        # 地面压到锚点的 ~0.74：同色系的草皮才分得出"资产"和"地"，
        # 不改锚点色，只在这里做一层衬底。
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs[7].default_value = (0.60, 0.64, 0.56, 1.0)
        nt.links.new(tn.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        bsdf.inputs["Base Color"].default_value = (0.30, 0.32, 0.22, 1)
    bsdf.inputs["Roughness"].default_value = 0.98
    bsdf.inputs["Metallic"].default_value = 0.0
    ob.data.materials.append(m)
    return ob


def make_world():
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.048, 0.056, 0.070, 1.0)
    bg.inputs[1].default_value = 1.0
    bpy.context.scene.world = w


def make_lights():
    """三点手办光：曝光按"主体 albedo 不被推到 1.0"反算。

    Standard 视图变换下，太阳 1 W/m² 打在 albedo 0.40 的水平面上，
    出射约 0.40/π ≈ 0.127 → sRGB ≈ 0.39。所以 key 只能给 1.7 左右；
    再高就整片泛白，草 #6D7C50 会被拍成米黄。
    """
    specs = [
        # (名字, 传播方向, 强度, 颜色, 角径) —— 方向是"光往哪走"
        ("key",  (-0.46, -0.62, -0.64), 3.55, (1.00, 0.96, 0.88), 0.05),
        ("fill", (0.58, -0.40, -0.34), 0.50, (0.80, 0.87, 1.00), 0.16),
        ("rim",  (-0.06, 0.86, -0.44), 1.70, (1.00, 0.92, 0.80), 0.09),
    ]
    for name, d, energy, col, ang in specs:
        lamp = bpy.data.lights.new(name, 'SUN')
        lamp.energy = energy
        lamp.color = col
        lamp.angle = ang
        ob = bpy.data.objects.new(name, lamp)
        bpy.context.scene.collection.objects.link(ob)
        ob.rotation_euler = Vector(d).normalized().to_track_quat('-Z', 'Y').to_euler()
        ob.location = (0, 0, 60)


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


def make_label(text, at, font, cam_rot, size=0.60, color=(0.92, 0.92, 0.86),
               align='CENTER'):
    cu = bpy.data.curves.new(text, 'FONT')
    cu.body = text
    cu.align_x = align
    cu.align_y = 'CENTER'
    cu.size = size
    if font:
        cu.font = font
    ob = bpy.data.objects.new("label_" + text[:12], cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = at
    ob.rotation_euler = cam_rot.to_euler()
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
    try:
        ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")
        ng.interface.new_socket(name="Image", in_out='OUTPUT', socket_type='NodeSocketColor')
        sc.compositing_node_group = ng
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        for k, v in (("Type", 'Fog Glow'), ("Quality", 'High'),
                     ("Threshold", 0.92), ("Size", 0.5), ("Strength", 1.2)):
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
    for name, cn, x, y, rz in LAYOUT:
        objs = import_glb(os.path.join(HERE, name + ".glb"))
        objs, killed = clean_probe(objs)
        if killed:
            print("[shot] 清探针：%s -> %s" % (name, killed))
        place(objs, x, y, rz)
        lo, hi = world_bbox(objs)
        groups.append({"cn": cn, "x": (lo.x + hi.x) / 2, "y0": lo.y, "y1": hi.y,
                       "z1": hi.z, "w": hi.x - lo.x, "kind": "item",
                       "h": "%.2f m" % hi.z})
    for kind, path, cn, htxt, x, y in REFS:
        objs = import_glb(path)
        objs, killed = clean_probe(objs)
        if killed:
            print("[shot] 清探针：%s -> %s" % (cn, killed))
        place(objs, x, y, 0.0)
        lo, hi = world_bbox(objs)
        groups.append({"cn": cn, "x": (lo.x + hi.x) / 2, "y0": lo.y, "y1": hi.y,
                       "z1": hi.z, "w": hi.x - lo.x, "kind": kind,
                       "h": htxt})

    make_ground()
    make_world()
    make_lights()

    # ---- 相机：42° 战斗俯角，正交（比例尺必须无透视畸变）
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = 'ORTHO'
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    el, az = math.radians(EL), math.radians(AZ)
    d = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)))
    target = Vector((0.0, 0.0, 4.0))
    cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.view_layer.update()
    rot = cam.matrix_world.to_3x3()
    inv = rot.transposed()

    pts = []
    for g in groups:
        for sx in (-1, 1):
            for yy in (g["y0"], g["y1"]):
                for zz in (0.0, g["z1"]):
                    pts.append(Vector((g["x"] + sx * g["w"] / 2, yy, zz)))
        pts.append(Vector((g["x"], g["y1"] + 2.8, 0.0)))      # 标注行

    for _ in range(2):
        xs, ys = [], []
        for p in pts:
            v = inv @ (p - target)
            xs.append(v.x)
            ys.append(v.y)
        target = target + rot @ Vector(((min(xs) + max(xs)) / 2,
                                        (min(ys) + max(ys)) / 2, 0.0))
    cam.location = target + d * 300.0
    cam_data.clip_start = 1.0
    cam_data.clip_end = 800.0

    aspect = RES_X / float(RES_Y)
    need_w = (max(xs) - min(xs)) * 1.045
    need_h = (max(ys) - min(ys)) * 1.045 * aspect
    cam_data.ortho_scale = max(need_w, need_h, 10.0)
    px_per_m = RES_X / cam_data.ortho_scale

    # ---- 标注：每件正前方（+Y）一行，前后错开，防止字压字
    font = load_font()
    for g in groups:
        dx, dy = LABEL_NUDGE.get(g["cn"], (0.0, 1.2))
        make_label("%s  %s" % (g["cn"], g["h"]),
                   (g["x"] + dx, g["y1"] + dy, 0.42), font, rot,
                   0.66 if g["kind"] == "item" else 0.72,
                   color=(0.93, 0.92, 0.85) if g["kind"] == "item" else (0.96, 0.87, 0.62))
    half_w = cam_data.ortho_scale / 2
    half_h = cam_data.ortho_scale / aspect / 2
    tpos = target + rot @ Vector((-half_w * 0.95, half_h * 0.90, 0.0))
    make_label("青绿丘陵 · 42° 战斗俯视 · 1 unit = 1 m ｜ 尺子：联盟步兵 1.76 m / 兵营 11.75 m",
               tuple(tpos), font, rot, 0.80, color=(0.70, 0.74, 0.64),
               align='LEFT')
    tpos2 = target + rot @ Vector((-half_w * 0.95, half_h * 0.845, 0.0))
    make_label("山体 3 层退台 + 0.18 m 草皮挑檐 ｜ 底裙斜切至 z = −0.30 m ｜ 静态 0 骨 · 单槽 主体",
               tuple(tpos2), font, rot, 0.55, color=(0.56, 0.60, 0.52),
               align='LEFT')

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
        for k, v in (("taa_render_samples", 64), ("use_shadows", True),
                     ("use_raytracing", True), ("use_fast_gi", True)):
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
    render(os.path.join(tempfile.gettempdir(), "丘陵_42度比例对照.png"))
