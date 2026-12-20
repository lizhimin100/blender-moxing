# -*- coding: utf-8 -*-
"""wi_building_parts.py —— Batch 3.1 联盟建筑零件库（低模骨架 → 倒角 / 曲面细分收形）。

设计原则
--------
1. 复用 `源码/blender/bs_v6/bslib.py` 的色卡、基元与 `finalize()`，以及
   `bs_atlas.py` 的 4 槽图集打包（主体 / team / team_trim / 自发光）。
2. 所有构件先以低模基元建立（盒 / 四坡板 / 回转体 / 管带 / 梁），
   记录「低模三角面」；`finalize()` 只对体量件叠加倒角 + 1 级 Catmull-Clark，
   随后塌成静态网格、全部平面着色（0 修改器 / 0 平滑面 / 0 骨骼）。
3. 建筑正面朝 Blender +Y（导出 glTF 后为 −Z），原点在占地中心，地面 z = 0。
4. 不修改原版 `bs_v6` 文件；本模块只做只读引用与扩展色卡注册。
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------
# 路径 / 原版库导入
# ---------------------------------------------------------------------------

LIB_DIR = Path(__file__).resolve().parent
TOOLS_DIR = LIB_DIR.parent
PROJECT_ROOT = TOOLS_DIR.parent
BS_V6_DIR = PROJECT_ROOT / "源码" / "blender" / "bs_v6"

if str(BS_V6_DIR) not in sys.path:
    sys.path.insert(0, str(BS_V6_DIR))

import bslib as L  # noqa: E402
import bs_atlas as ATLAS  # noqa: E402

# ---------------------------------------------------------------------------
# 扩展色卡（只追加到 6×9 图集布局，不改原版 ATLAS_ORDER 的前 43 格）
# ---------------------------------------------------------------------------

EXTRA_PALETTE = {
    # 名称            基色      粗糙  金属  自发光色   强度
    "target_red":   ("#A63D33", 0.82, 0.00, None, 0.0),     # 靶面：低饱和绯红
    "target_ivory": ("#E8DDC6", 0.86, 0.00, None, 0.0),     # 靶面：暖象牙
    "canvas_light": ("#E3D6BC", 0.96, 0.00, None, 0.0),     # 主帐篷受光帆布
    "straw":        ("#C8A35A", 0.95, 0.00, None, 0.0),     # 草垛 / 草垫
    "leather":      ("#7B4F30", 0.80, 0.00, None, 0.0),     # 鞍具 / 皮带
    "glass_amber":  ("#C0822A", 0.32, 0.05, "#FFC463", 1.05),
    "glass_teal":   ("#2D7882", 0.30, 0.05, "#63D3D8", 0.88),
    "glass_deep":   ("#345599", 0.30, 0.05, "#7BA5F0", 0.95),
    "glass_ivory":  ("#DCC68E", 0.28, 0.05, "#FFEBBE", 1.32),
    # Batch 3.1 R1：暖石灰岩 / 风化麻布 / 战马毛色与深色鬃尾（仍只进 主体 槽）
    "limestone":     ("#B3A58F", 0.88, 0.00, None, 0.0),
    "limestone_mid": ("#8C8170", 0.90, 0.00, None, 0.0),
    "canvas_flax":   ("#BFAE8C", 0.96, 0.00, None, 0.0),
    "horse_coat":    ("#B7AA96", 0.80, 0.00, None, 0.0),
    "horse_dark":    ("#4A3D34", 0.84, 0.00, None, 0.0),
    # Batch 3.1 R2：栗色战马（与米灰 / 深褐拉开三匹马在 48px 的距离）
    "horse_chestnut": ("#9A5632", 0.80, 0.00, None, 0.0),
    # ART_03：枣骝马（院中备鞍马，与灰马 / 栗马 / 深褐鬃尾区分）
    "horse_bay":      ("#7C4A2E", 0.80, 0.00, None, 0.0),
}

for _k, _v in EXTRA_PALETTE.items():
    L.PALETTE.setdefault(_k, _v)

for _k in EXTRA_PALETTE:
    if _k not in ATLAS.EMISSIVE_MATS and L.PALETTE[_k][3] is not None:
        ATLAS.EMISSIVE_MATS = tuple(ATLAS.EMISSIVE_MATS) + (_k,)

B31_ORDER = list(ATLAS.ATLAS_ORDER) + list(EXTRA_PALETTE.keys()) + ["site_rope", "canvas", "canvas_dark"]
B31_LAYOUT = ATLAS.Layout(7, 9, 512, 22, B31_ORDER, "Batch3.1")

TAU = math.tau

# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def V(*a):
    return Vector(a if len(a) > 1 else a[0])


def local_matrix(center, tilt_deg=0.0, yaw_deg=0.0, roll_deg=0.0):
    """先绕局部 X 后仰(tilt)，再绕 Z 偏航(yaw)，最后平移。局部 +Y 为正面。"""
    T = Matrix.Translation(Vector(center))
    R = (Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Rotation(math.radians(tilt_deg), 4, "X")
         @ Matrix.Rotation(math.radians(roll_deg), 4, "Y"))
    return T @ R


def n_offset(center, tilt_deg, yaw_deg, dy):
    """沿局部 +Y（正面法线）从 center 平移 dy 后的世界坐标。"""
    return tuple(local_matrix(center, tilt_deg, yaw_deg) @ Vector((0.0, dy, 0.0)))


def _mesh_obj_world(name, verts, faces, mat, M=None, recalc=True):
    if M is not None:
        verts = [tuple(M @ Vector(v)) for v in verts]
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.validate(verbose=False)
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    me.materials.append(mat)
    if recalc:
        L.recalc_normals(ob)
    return ob


def lowpoly_tris(ob):
    me = ob.data
    return sum(max(0, len(p.vertices) - 2) for p in me.polygons)


def quad_roof_mesh(name, corners, thick, mat, bottom=True):
    """四点屋面 → 有可见厚度的屋面板（沿法线向下挤出 thick）。bottom=False 省掉不可见底面。"""
    pts = [Vector(p) for p in corners]
    n = (pts[1] - pts[0]).cross(pts[2] - pts[0])
    if n.length < 1e-8:
        n = (pts[2] - pts[0]).cross(pts[3] - pts[0])
    n.normalize()
    if n.z < 0:
        n = -n
    top = pts
    bot = [p - n * thick for p in pts]
    verts = [tuple(p) for p in top] + [tuple(p) for p in bot]
    faces = [(0, 1, 2, 3)]
    if bottom:
        faces.append((7, 6, 5, 4))
    faces += [(0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    return L.mesh_obj(name, verts, faces, mat)


# ---------------------------------------------------------------------------
# 局部坐标几何（靶盘 / 盾牌 / 圆窗）
# ---------------------------------------------------------------------------


def disc_y(name, center, r, thick, segs, mat, tilt_deg=0.0, yaw_deg=0.0, phase=0.0,
           front_cap=True, back_cap=True):
    """沿局部 Y 轴的圆盘，中心在 center（局部原点），厚 thick，+Y 为正面。"""
    h = thick * 0.5
    verts = []
    for i in range(segs):
        a = phase + TAU * i / segs
        verts.append((r * math.cos(a), -h, r * math.sin(a)))
    for i in range(segs):
        a = phase + TAU * i / segs
        verts.append((r * math.cos(a), h, r * math.sin(a)))
    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        faces.append((i, j, segs + j, segs + i))
    if front_cap:
        faces.append(tuple(range(segs, 2 * segs)))
    if back_cap:
        faces.append(tuple(reversed(range(0, segs))))
    return _mesh_obj_world(name, verts, faces, mat, local_matrix(center, tilt_deg, yaw_deg), recalc=True)


def annulus_y(name, center, r_in, r_out, y0, y1, segs, mat, tilt_deg=0.0, yaw_deg=0.0, phase=0.0):
    """沿局部 Y 的厚圆环（法线 +Y 正面），用于花窗厚石框 / 圆形窗套。"""
    verts = []
    for i in range(segs):
        a = phase + TAU * i / segs
        ca, sa = math.cos(a), math.sin(a)
        verts += [(r_in * ca, y0, r_in * sa), (r_out * ca, y0, r_out * sa),
                  (r_out * ca, y1, r_out * sa), (r_in * ca, y1, r_in * sa)]
    faces = []
    for i in range(segs):
        b0, b1 = i * 4, ((i + 1) % segs) * 4
        faces += [(b0 + 3, b1 + 3, b1 + 2, b0 + 2),      # 前环面
                  (b0 + 0, b0 + 1, b1 + 1, b1 + 0),      # 后环面
                  (b0 + 1, b0 + 2, b1 + 2, b1 + 1),      # 外壁
                  (b0 + 3, b0 + 0, b1 + 0, b1 + 3)]      # 内壁
    return _mesh_obj_world(name, verts, faces, mat, local_matrix(center, tilt_deg, yaw_deg), recalc=True)


def flat_ring_y(name, center, r_in, r_out, y_plane, segs, mat, tilt_deg=0.0, yaw_deg=0.0, phase=0.0):
    """贴在正面的圆环面片（法线 +Y，无厚度）。"""
    verts = []
    for i in range(segs):
        a = phase + TAU * i / segs
        verts.append((r_in * math.cos(a), y_plane, r_in * math.sin(a)))
        verts.append((r_out * math.cos(a), y_plane, r_out * math.sin(a)))
    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        a0, b0 = 2 * i, 2 * i + 1
        a1, b1 = 2 * j, 2 * j + 1
        faces.append((a0, a1, b1, b0))
    return _mesh_obj_world(name, verts, faces, mat, local_matrix(center, tilt_deg, yaw_deg), recalc=False)


def flat_disc_y(name, center, r, y_plane, segs, mat, tilt_deg=0.0, yaw_deg=0.0, phase=0.0):
    """贴在正面的圆面片（法线 +Y，无厚度）。"""
    verts = [(0.0, y_plane, 0.0)]
    for i in range(segs):
        a = phase + TAU * i / segs
        verts.append((r * math.cos(a), y_plane, r * math.sin(a)))
    faces = []
    for i in range(segs):
        j = (i + 1) % segs
        faces.append((0, 1 + j, 1 + i))
    return _mesh_obj_world(name, verts, faces, mat, local_matrix(center, tilt_deg, yaw_deg), recalc=False)


def flat_rect_y(name, center, x0, x1, z0, z1, y_plane, mat, tilt_deg=0.0, yaw_deg=0.0):
    verts = [(x0, y_plane, z0), (x0, y_plane, z1), (x1, y_plane, z1), (x1, y_plane, z0)]
    return _mesh_obj_world(name, verts, [(0, 1, 2, 3)], mat, local_matrix(center, tilt_deg, yaw_deg), recalc=False)


def arch_band_x(name, cy, cz, r_in, r_out, x0, x1, mat, segs=6):
    """侧立面拱券（YZ 平面），沿 X 从 x0 到 x1。"""
    verts, faces = [], []
    for s in range(segs + 1):
        a = math.pi * s / segs
        ca, sa = math.cos(a), math.sin(a)
        verts += [(x0, cy + r_in * ca, cz + r_in * sa), (x0, cy + r_out * ca, cz + r_out * sa),
                  (x1, cy + r_out * ca, cz + r_out * sa), (x1, cy + r_in * ca, cz + r_in * sa)]
    for s in range(segs):
        b, b2 = s * 4, (s + 1) * 4
        faces += [(b + 0, b2 + 0, b2 + 1, b + 1), (b + 1, b2 + 1, b2 + 2, b + 2),
                  (b + 2, b2 + 2, b2 + 3, b + 3), (b + 3, b2 + 3, b2 + 0, b + 0)]
    faces += [(0, 1, 2, 3), (segs * 4 + 3, segs * 4 + 2, segs * 4 + 1, segs * 4 + 0)]
    return L.mesh_obj(name, verts, faces, mat)


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------


class ArchBuilder:
    """收集低模构件 → 选择性倒角/细分 → 图集打包 → 导出。"""

    def __init__(self, name, prefix):
        self.name = name
        self.prefix = prefix
        self.parts = []
        self._mats = {}
        self.base_tris = 0
        self.final_tris = 0
        self.refined_parts = 0
        # ART_03：只允许「低模基元 + 选择性倒角」；细分与倒角彻底分离并在源头禁用。
        self.bevel_parts = 0
        self.bevel_ops = 0
        self.subdivision_used = 0
        self.subdivision_level = 0
        # ART_04 / BUILDING_DELIVERY_V2.2：新建筑直接在游戏地形上落地，不再带展示院台。
        # 旧生成器若仍调用 build_grounded_courtyard()，该函数会把此标记置 True，策略如实记录。
        self.ground_platform = False

    # -- 材质 --
    def m(self, key):
        if key not in self._mats:
            if key not in L.PALETTE:
                raise KeyError("未知色卡材质: %s" % key)
            self._mats[key] = L.make_material(key)
        return self._mats[key]

    # -- 注册 --
    def add(self, ob, name=None, bevel=0.0, seg=1, sub=0):
        if ob is None:
            return None
        # ART_03 硬规：建筑禁用任何级别的曲面细分（Catmull-Clark / Subsurf）。
        # 倒角（bevel / seg）与细分（sub）是两条独立通道；倒角允许，sub 必须为 0。
        if int(sub) != 0:
            raise ValueError("ART_03 禁止曲面细分：构件 %s 请求 sub=%s" % (name or ob.name, sub))
        if name:
            ob.name = "%s_%s" % (self.prefix, name)
        self.parts.append({"ob": ob, "bevel": float(bevel), "seg": int(seg),
                           "sub": 0, "name": name or ob.name})
        return ob

    # -- 低模基元 --
    def box(self, name, center, size, mat, rot=None, **refine):
        ob = L.box("%s_%s" % (self.prefix, name), center, size, self.m(mat), rot=rot)
        return self.add(ob, name, **refine)

    def boxz(self, name, x, y, z0, z1, w, d, mat, rot=None, **refine):
        return self.box(name, (x, y, (z0 + z1) * 0.5), (w, d, z1 - z0), mat, rot=rot, **refine)

    def beam(self, name, p0, p1, w, t, mat, up=None, **refine):
        if up is None:
            d = (Vector(p1) - Vector(p0))
            up = "X" if d.length > 1e-9 and abs(d.normalized().z) > 0.88 else "Z"
        ob = L.beam("%s_%s" % (self.prefix, name), p0, p1, w, t, self.m(mat), up=up)
        return self.add(ob, name, **refine)

    def taper(self, name, p0, p1, w0, w1, t0, t1, mat, up=None, **refine):
        if up is None:
            d = (Vector(p1) - Vector(p0))
            up = "X" if d.length > 1e-9 and abs(d.normalized().z) > 0.88 else "Z"
        ob = L.taper_box("%s_%s" % (self.prefix, name), p0, p1, w0, w1, t0, t1, self.m(mat), up=up)
        return self.add(ob, name, **refine)

    def vcyl(self, name, x, y, z0, z1, r, segs, mat, phase=0.0, r_top=None, **refine):
        rt = r if r_top is None else r_top
        p0 = [(r * math.cos(phase + TAU * i / segs), r * math.sin(phase + TAU * i / segs))
              for i in range(segs)]
        p1 = [(rt * math.cos(phase + TAU * i / segs), rt * math.sin(phase + TAU * i / segs))
              for i in range(segs)]
        verts = [(x + px, y + py, z0) for px, py in p0] + [(x + px, y + py, z1) for px, py in p1]
        faces = []
        for i in range(segs):
            j = (i + 1) % segs
            faces.append((i, j, segs + j, segs + i))
        faces.append(tuple(reversed(range(0, segs))))
        faces.append(tuple(range(segs, 2 * segs)))
        ob = _mesh_obj_world("%s_%s" % (self.prefix, name), verts, faces, self.m(mat), recalc=True)
        return self.add(ob, name, **refine)

    def cyl_between(self, name, p0, p1, r, segs, mat, phase=0.0, **refine):
        """任意轴 n 棱柱（通过局部基）。"""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        ln = d.length
        if ln < 1e-6:
            return None
        n = d.normalized()
        up = Vector((0, 0, 1)) if abs(n.z) < 0.92 else Vector((1, 0, 0))
        u = n.cross(up).normalized()
        v = n.cross(u).normalized()
        verts = []
        for k in (0.0, 1.0):
            c = p0 + d * k
            for i in range(segs):
                a = phase + TAU * i / segs
                verts.append(tuple(c + u * (r * math.cos(a)) + v * (r * math.sin(a))))
        faces = []
        for i in range(segs):
            j = (i + 1) % segs
            faces.append((i, j, segs + j, segs + i))
        faces.append(tuple(reversed(range(0, segs))))
        faces.append(tuple(range(segs, 2 * segs)))
        ob = _mesh_obj_world("%s_%s" % (self.prefix, name), verts, faces, self.m(mat), recalc=True)
        return self.add(ob, name, **refine)

    def extrude(self, name, prof, axis, length, origin, mat, offset=0.0, **refine):
        ob = L.extrude("%s_%s" % (self.prefix, name), prof, axis, length, origin, self.m(mat), offset=offset)
        return self.add(ob, name, **refine)

    def prism_tri_y(self, name, cx, y, thick, z_base, w, gh, mat, **refine):
        prof = [(-w * 0.5, 0.0), (w * 0.5, 0.0), (0.0, gh)]
        return self.extrude(name, prof, "Y", thick, (cx, z_base), mat, offset=y, **refine)

    def prism_tri_x(self, name, x, thick, cy, z_base, w, gh, mat, **refine):
        prof = [(-w * 0.5, 0.0), (w * 0.5, 0.0), (0.0, gh)]
        return self.extrude(name, prof, "X", thick, (cy, z_base), mat, offset=x, **refine)

    def lathe(self, name, rings, segs, mat, phase=0.0, **refine):
        ob = L.lathe("%s_%s" % (self.prefix, name), rings, segs, self.m(mat), phase=phase)
        return self.add(ob, name, **refine)

    def tube_band_z(self, name, cx, cy, r_in, r_out, z0, z1, segs, mat, phase=0.0, **refine):
        ob = L.tube_band("%s_%s" % (self.prefix, name), (cx, cy), r_in, r_out, z0, z1, segs,
                         self.m(mat), phase=phase)
        return self.add(ob, name, **refine)

    # -- 屋面 --
    def roof_gable_x(self, name, x0, x1, y_front, y_back, ridge_y, z_eave, z_ridge,
                     thick, mat, overhang_ridge=0.0, bottom=True, **refine):
        yr = ridge_y
        front = [(x0, yr, z_ridge), (x1, yr, z_ridge), (x1, y_front, z_eave), (x0, y_front, z_eave)]
        back = [(x0, y_back, z_eave), (x1, y_back, z_eave), (x1, yr, z_ridge), (x0, yr, z_ridge)]
        a = quad_roof_mesh("%s_%s_f" % (self.prefix, name), front, thick, self.m(mat), bottom=bottom)
        b = quad_roof_mesh("%s_%s_b" % (self.prefix, name), back, thick, self.m(mat), bottom=bottom)
        self.add(a, name + "_f", **refine)
        self.add(b, name + "_b", **refine)
        return a, b

    def roof_gable_y(self, name, y0, y1, x_left, x_right, ridge_x, z_eave, z_ridge,
                     thick, mat, bottom=True, **refine):
        left = [(x_left, y0, z_eave), (x_left, y1, z_eave), (ridge_x, y1, z_ridge), (ridge_x, y0, z_ridge)]
        right = [(ridge_x, y0, z_ridge), (ridge_x, y1, z_ridge), (x_right, y1, z_eave), (x_right, y0, z_eave)]
        a = quad_roof_mesh("%s_%s_l" % (self.prefix, name), left, thick, self.m(mat), bottom=bottom)
        b = quad_roof_mesh("%s_%s_r" % (self.prefix, name), right, thick, self.m(mat), bottom=bottom)
        self.add(a, name + "_l", **refine)
        self.add(b, name + "_r", **refine)
        return a, b

    def roof_ridge(self, name, p0, p1, w=0.24, t=0.16, mat="roof_edge", **refine):
        return self.beam(name, p0, p1, w, t, mat, up="Z", **refine)

    # -- 局部圆件 --
    def disc(self, name, center, r, thick, segs, mat, tilt=0.0, yaw=0.0, phase=0.0, **refine):
        ob = disc_y("%s_%s" % (self.prefix, name), center, r, thick, segs, self.m(mat),
                    tilt_deg=tilt, yaw_deg=yaw, phase=phase)
        return self.add(ob, name, **refine)

    def annulus(self, name, center, r_in, r_out, y0, y1, segs, mat, tilt=0.0, yaw=0.0, phase=0.0, **refine):
        ob = annulus_y("%s_%s" % (self.prefix, name), center, r_in, r_out, y0, y1, segs,
                       self.m(mat), tilt_deg=tilt, yaw_deg=yaw, phase=phase)
        return self.add(ob, name, **refine)

    def flat_ring(self, name, center, r_in, r_out, y_plane, segs, mat, tilt=0.0, yaw=0.0, phase=0.0):
        ob = flat_ring_y("%s_%s" % (self.prefix, name), center, r_in, r_out, y_plane, segs,
                         self.m(mat), tilt_deg=tilt, yaw_deg=yaw, phase=phase)
        return self.add(ob, name)

    def flat_disc(self, name, center, r, y_plane, segs, mat, tilt=0.0, yaw=0.0, phase=0.0):
        ob = flat_disc_y("%s_%s" % (self.prefix, name), center, r, y_plane, segs,
                         self.m(mat), tilt_deg=tilt, yaw_deg=yaw, phase=phase)
        return self.add(ob, name)

    def flat_rect(self, name, center, x0, x1, z0, z1, y_plane, mat, tilt=0.0, yaw=0.0):
        ob = flat_rect_y("%s_%s" % (self.prefix, name), center, x0, x1, z0, z1, y_plane,
                         self.m(mat), tilt_deg=tilt, yaw_deg=yaw)
        return self.add(ob, name)

    # -- 收尾 --
    def finalize(self, verbose=True):
        self.base_tris = sum(lowpoly_tris(p["ob"]) for p in self.parts)
        self.refined_parts = 0
        self.bevel_parts = 0
        self.bevel_ops = 0
        for p in self.parts:
            ob = p["ob"]
            p["base_tris"] = lowpoly_tris(ob)
            if p["bevel"] > 0.0:
                # ART_03：只做低段数局部倒角（seg 默认 1），绝不追加 Subdivision Surface。
                # 倒角后塌成静态网格、强制平面着色；拓扑仍是低模手工面。
                L.finalize(ob, bevel=p["bevel"], seg=max(1, p["seg"]), sub=0,
                           angle=35.0, flat=True)
                self.refined_parts += 1
                self.bevel_parts += 1
                self.bevel_ops += 1
            me = ob.data
            me.polygons.foreach_set("use_smooth", [False] * len(me.polygons))
            for e in me.edges:
                e.use_edge_sharp = True
            me.update()
            p["final_tris"] = lowpoly_tris(ob)
        self.subdivision_used = 0
        self.subdivision_level = 0
        bpy.ops.object.select_all(action="DESELECT")
        for p in self.parts:
            p["ob"].select_set(True)
        bpy.context.view_layer.objects.active = self.parts[0]["ob"]
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bpy.ops.object.select_all(action="DESELECT")
        for p in self.parts:
            for mod in list(p["ob"].modifiers):
                p["ob"].modifiers.remove(mod)
        self.final_tris = sum(lowpoly_tris(p["ob"]) for p in self.parts)
        if verbose:
            print("[B31] %s 低模骨架 %d tris → 选择性倒角 %d 件 / %d 次 → 成品 %d tris"
                  "（%d 件；细分 0 次 / 0 级）"
                  % (self.name, self.base_tris, self.bevel_parts, self.bevel_ops,
                     self.final_tris, len(self.parts)), flush=True)
            top = sorted(self.parts, key=lambda q: q.get("final_tris", 0), reverse=True)[:12]
            print("[B31] 面数 TOP: " + " | ".join("%s %d→%d%s" % (
                q["name"][:24], q.get("base_tris", 0), q.get("final_tris", 0),
                " [bevel]" if q.get("bevel", 0) > 0 else "") for q in top), flush=True)
        return self.final_tris

    def export(self, out_glb, atlas_dir, extra_prefix=""):
        """图集钉 UV → 合并四槽 → 导出 GLB。返回统计 dict。"""
        objs = [p["ob"] for p in self.parts]
        ATLAS.pin_uv(objs, B31_LAYOUT)
        os.makedirs(atlas_dir, exist_ok=True)
        imgs = ATLAS.build_images(atlas_dir, label=self.name, layout=B31_LAYOUT, include_emit=True)
        packed = ATLAS.pack(objs, imgs, prefix=extra_prefix or self.prefix)
        for o in packed:
            for mod in list(o.modifiers):
                o.modifiers.remove(mod)
            # 导出前三角化（面数不变），并强制平面着色。
            # GLB 不写 NORMAL 属性：按 glTF 规范缺省即用面法线平面着色；
            # 回读器见「无 NORMAL」会判全部 sharp_face，STYLE_CLEAN 稳定通过，
            # 同时省掉法线 accessor 的体积。
            bm = bmesh.new()
            bm.from_mesh(o.data)
            # ART_03：先融掉倒角收口产生的极短边 / 针状退化（0.01 mm 内），
            # 再三角化并删除零面积面，避免导出 NORMAL 在退化面上出现零向量 / 角偏差。
            try:
                bmesh.ops.dissolve_degenerate(bm, dist=1e-5, edges=bm.edges[:])
            except Exception:
                pass
            bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method="BEAUTY", ngon_method="BEAUTY")
            degenerate = [f for f in bm.faces if f.calc_area() <= 1e-8]
            if degenerate:
                bmesh.ops.delete(bm, geom=degenerate, context="FACES")
                loose = [v for v in bm.verts if not v.link_faces]
                if loose:
                    bmesh.ops.delete(bm, geom=loose, context="VERTS")
            bm.to_mesh(o.data)
            bm.free()
            o.data.validate(clean_customdata=False)
            o.data.polygons.foreach_set("use_smooth", [False] * len(o.data.polygons))
            o.data.update()
        bpy.ops.object.select_all(action="DESELECT")
        for o in packed:
            o.select_set(True)
        bpy.context.view_layer.objects.active = packed[0]
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bpy.ops.object.select_all(action="DESELECT")

        # ART_04：把可复核的源工艺策略写进 GLB scene.extras（不改任何既有材质/UV契约）。
        policy = {
            "schema": "WAR_ISLAND_ART_04",
            "delivery_standard": "BUILDING_DELIVERY_V2.2",
            "workflow": "single-definitive-lowpoly-building",
            "subdivision_used": bool(self.subdivision_used),
            "subdivision_level": int(self.subdivision_level),
            "bevel_policy": "selective-low-segment",
            "bevel_ops": int(self.bevel_ops),
            "bevel_parts": int(self.bevel_parts),
            "base_tris": int(self.base_tris),
            "final_tris": int(self.final_tris),
            "normals_exported": True,
            "single_output": True,
            "ground_platform": bool(getattr(self, "ground_platform", False)),
            "triangle_budget": None,
        }
        bpy.context.scene["wi_art03_policy"] = json.dumps(policy, ensure_ascii=False)
        bpy.context.scene["wi_source"] = "工具与脚本/generators/gen_art04.py"
        stats = collect_stats(packed)
        stats["stage"] = {"lowpoly_tris": self.base_tris, "final_tris": self.final_tris,
                          "parts": len(self.parts), "refined_parts": self.refined_parts,
                          "bevel_parts": self.bevel_parts, "bevel_ops": self.bevel_ops,
                          "subdivision_used": 0, "subdivision_level": 0,
                          "normals_exported": True, "policy": policy}
        export_glb(packed, out_glb)
        stats["glb"] = str(out_glb)
        stats["glb_bytes"] = os.path.getsize(out_glb)
        return stats, packed


# ---------------------------------------------------------------------------
# 统计 / 导出
# ---------------------------------------------------------------------------


def collect_stats(objs):
    tris = 0
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    mats = set()
    areas = {}
    tris_by_mat = {}
    vtot = ftot = 0
    for o in objs:
        me = o.data
        me.calc_loop_triangles()
        tris += len(me.loop_triangles)
        vtot += len(me.vertices)
        ftot += len(me.polygons)
        mw = o.matrix_world
        names = [m.name if m else "<none>" for m in me.materials]
        for m in names:
            mats.add(m)
        for v in me.vertices:
            w = mw @ v.co
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
        for t in me.loop_triangles:
            idx = t.material_index
            nm = names[idx] if idx < len(names) else "<none>"
            p0 = mw @ me.vertices[t.vertices[0]].co
            p1 = mw @ me.vertices[t.vertices[1]].co
            p2 = mw @ me.vertices[t.vertices[2]].co
            areas[nm] = areas.get(nm, 0.0) + ((p1 - p0).cross(p2 - p0)).length * 0.5
            tris_by_mat[nm] = tris_by_mat.get(nm, 0) + 1
    total = sum(areas.values()) or 1e-9
    team = areas.get("team", 0.0) + areas.get("team_trim", 0.0)
    return {
        "tris": tris,
        "verts": vtot,
        "faces": ftot,
        "tri_materials": {k: int(v) for k, v in sorted(tris_by_mat.items())},
        "bbox_min": [round(v, 4) for v in lo],
        "bbox_max": [round(v, 4) for v in hi],
        "size": [round(hi[i] - lo[i], 3) for i in range(3)],
        "min_z": round(lo.z, 4),
        "materials": sorted(m for m in mats if m),
        "area_by_material": {k: round(v, 3) for k, v in sorted(areas.items())},
        "team_pct": round(team / total * 100.0, 2),
        "team_only_pct": round(areas.get("team", 0.0) / total * 100.0, 2),
        "trim_pct": round(areas.get("team_trim", 0.0) / total * 100.0, 2),
    }


def export_glb(objs, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    kw = dict(filepath=path, export_format="GLB", use_selection=True,
              export_yup=True, export_apply=False, export_materials="EXPORT",
              export_cameras=False, export_lights=False, export_extras=True,
              export_normals=True, export_tangents=False, export_texcoords=True)
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_extras", None)
        bpy.ops.export_scene.gltf(**kw)
    bpy.ops.object.select_all(action="DESELECT")
    return os.path.getsize(path)


# ---------------------------------------------------------------------------
# 通用建筑构件（供四座建筑调用）
# ---------------------------------------------------------------------------


def build_grounded_courtyard(b, x0, x1, y0, y1, top=0.20, thick=0.20,
                             earth_inset=0.22, earth_top=0.06, curb=0.14,
                             curb_mat="stone_mid", earth_mat="earth", base_mat="stone_dark",
                             base_bevel=0.035, base_sub=0):
    """[LEGACY / ART_03 及更早] 紧凑场地底座：四周深石裙边 + 单面夯土顶 + 四条石牙子。

    ★ ART_04 起新建筑禁止调用本函数（会把整座建筑变成独立展示沙盘）。
      新建筑请用结构基脚（stone plinth / 台阶 / 局部铺石 / 功能地面），直接落在 z=0 地形上。
      本函数仅为存量旧建筑生成器保留；调用即把 b.ground_platform 置 True 并写入 GLB 策略。
    """
    b.ground_platform = True
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    w, d = x1 - x0, y1 - y0
    # 深石裙边（仅 4 侧面）
    sk = [(x0, y0, 0.0), (x1, y0, 0.0), (x1, y1, 0.0), (x0, y1, 0.0)]
    sk += [(x0, y0, top), (x1, y0, top), (x1, y1, top), (x0, y1, top)]
    faces = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    ob = _mesh_obj_world("%s_yard_skirt" % b.prefix, sk, faces, b.m(base_mat), recalc=True)
    b.add(ob, "yard_skirt")
    # 夯土顶（单面，法线 +Z）
    ix0, ix1, iy0, iy1 = x0 + curb, x1 - curb, y0 + curb, y1 - curb
    top_v = [(ix0, iy0, top), (ix0, iy1, top), (ix1, iy1, top), (ix1, iy0, top)]
    ob2 = _mesh_obj_world("%s_yard_earth" % b.prefix, top_v, [(0, 1, 2, 3)], b.m(earth_mat), recalc=False)
    b.add(ob2, "yard_earth")
    # 四条石牙子（实体，略高于夯土 4.5 cm）
    zc0, zc1 = top - 0.10, top + 0.045
    for sx in (-1, 1):
        xx = cx + sx * (w * 0.5 - curb * 0.5)
        b.boxz("yard_curb_x", xx, cy, zc0, zc1, curb, d, curb_mat)
    for sy in (-1, 1):
        yy = cy + sy * (d * 0.5 - curb * 0.5)
        b.boxz("yard_curb_y", cx, yy, zc0, zc1, w - 2 * curb, curb, curb_mat)
    return top

def build_pitched_roof(b, name, axis, span0, span1, eave0, eave1, ridge_pos,
                       z_eave, z_ridge, thick, mat, ridge_mat="roof_edge",
                       ridge_w=0.26, ridge_t=0.16, bevel=0.02, seg=1, sub=0,
                       ridge: bool = True):
    """双坡屋顶 + 脊帽。axis='X' 时 ridge 沿 X；axis='Y' 时 ridge 沿 Y。"""
    common = dict(bevel=bevel, seg=seg, sub=sub)
    if axis == "X":
        b.roof_gable_x(name, span0, span1, eave0, eave1, ridge_pos, z_eave, z_ridge, thick, mat, **common)
        if ridge:
            b.roof_ridge(name + "_ridge", (span0 - 0.06, ridge_pos, z_ridge + 0.03),
                         (span1 + 0.06, ridge_pos, z_ridge + 0.03), w=ridge_w, t=ridge_t,
                         mat=ridge_mat, **({"bevel": min(bevel, 0.02), "seg": 1} if bevel > 0 else {}))
    else:
        b.roof_gable_y(name, span0, span1, eave0, eave1, ridge_pos, z_eave, z_ridge, thick, mat, **common)
        if ridge:
            b.roof_ridge(name + "_ridge", (ridge_pos, span0 - 0.06, z_ridge + 0.03),
                         (ridge_pos, span1 + 0.06, z_ridge + 0.03), w=ridge_w, t=ridge_t,
                         mat=ridge_mat, **({"bevel": min(bevel, 0.02), "seg": 1} if bevel > 0 else {}))


def shell_walls(b, name, x0, x1, y0, y1, z0, z1, mat, top=False, bottom=False):
    """开口墙壳：只保留可见的 4 个外立面（可选顶/底），删掉内部隐藏面。

    法线按原版 box 的面向顺序直接给出，不做 recalc（避免开放网格被翻面）。
    """
    verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    faces = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if top:
        faces.append((4, 5, 6, 7))
    if bottom:
        faces.append((0, 3, 2, 1))
    ob = _mesh_obj_world("%s_%s" % (b.prefix, name), verts, faces, b.m(mat), recalc=False)
    return b.add(ob, name)


def open_slab_top(b, name, corners, thick, mat):
    """只有顶面 + 四周厚边的屋面板（底面不可见时省掉，避免隐藏面拉低队色占比）。"""
    return quad_roof_mesh("%s_%s" % (b.prefix, name), corners, thick, b.m(mat))


def build_stone_plinth(b, name, x0, x1, y0, y1, z0, z1, mat="stone_mid",
                       cap=True, cap_mat="stone_light", cap_h=0.08, over=0.07, **refine):
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    if cap and cap_h > 0 and z1 - z0 > cap_h:
        b.boxz(name, cx, cy, z0, z1 - cap_h, x1 - x0, y1 - y0, mat, **refine)
        b.boxz(name + "_cap", cx, cy, z1 - cap_h, z1, x1 - x0 + 2 * over, y1 - y0 + 2 * over,
               cap_mat, bevel=0.025, seg=1)
    else:
        b.boxz(name, cx, cy, z0, z1, x1 - x0, y1 - y0, mat, **refine)


def build_archway_y(b, name, cx, y_back, y_front, width, z_bottom, z_spring, jamb_w,
                    mat="stone_mid", segs=6, keystone_mat="stone_light", **refine):
    """正面 (+Y) 半圆石拱门套：两侧门柱 + 半圆拱券 + 拱顶石。"""
    r_in = width * 0.5
    r_out = r_in + jamb_w
    yc = (y_back + y_front) * 0.5
    th = abs(y_front - y_back)
    for sx in (-1, 1):
        xj = cx + sx * (r_in + jamb_w * 0.5)
        b.boxz(name + "_jamb", xj, yc, z_bottom, z_spring, jamb_w, th, mat, **refine)
    band = L.arch_band("%s_%s_arch" % (b.prefix, name), cx, z_spring, r_in, r_out,
                       y_back, y_front, b.m(mat), segs=segs)
    b.add(band, name + "_arch", **refine)
    # 拱顶石
    b.boxz(name + "_key", cx, yc + 0.03, z_spring + r_in - 0.02, z_spring + r_in + jamb_w * 1.35,
           0.34, th + 0.10, keystone_mat)
    return r_out


def build_archway_x(b, name, cy_center, cz_spring, x_back, x_front, width, z_bottom, jamb_w,
                    mat="stone_mid", segs=6, **refine):
    """侧立面半圆石拱窗套（法线朝 ±X），给定窗中心 y=cy 与窗宽 width。"""
    r_in = width * 0.5
    r_out = r_in + jamb_w
    xc = (x_back + x_front) * 0.5
    th = abs(x_front - x_back)
    for sy in (-1, 1):
        yj = cy_center + sy * (r_in + jamb_w * 0.5)
        b.boxz(name + "_jamb", xc, yj, z_bottom, cz_spring, th, jamb_w, mat, **refine)
    band = arch_band_x("%s_%s_arch" % (b.prefix, name), cy_center, cz_spring, r_in, r_out,
                       x_back, x_front, b.m(mat), segs=segs)
    b.add(band, name + "_arch", **refine)
    return r_out


def build_faction_banner(b, name, x, y, z_top, w, h, cloth="team", trim="team_trim",
                         yaw=0.0, point=True, emblem=True, thickness=0.06, tilt=0.0):
    """正面朝 +Y 的垂旗：尖底蓝旗 + 金边 + 金色日轮纹。"""
    hw = w * 0.5
    body_h = h * 0.84 if point else h
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -body_h)]
    if point:
        prof.append((0.0, -h))
    prof.append((-hw, -body_h))
    # 若带 yaw，把旗面放在局部坐标再转；简化：仅支持 yaw=0 或 180→用 rot z 的局部建模
    if abs(yaw) < 1e-6:
        b.extrude(name + "_cloth", prof, "Y", thickness, (x, z_top), cloth, offset=y)
        yf = y + thickness * 0.5
        # 顶部 / 侧边金边
        b.boxz(name + "_trim_top", x, y + 0.02, z_top - 0.13, z_top + 0.01, w + 0.06, thickness + 0.05, trim)
        for sx in (-1, 1):
            b.boxz(name + "_trim_side", x + sx * (hw - 0.045), y + 0.02, z_top - body_h + 0.04, z_top - 0.10,
                   0.09, thickness + 0.04, trim)
        if emblem:
            zmid = z_top - body_h * 0.52
            # flat_disc_y 的 y_plane 是相对 center 的局部偏移（正面再凸 5 cm）
            ob = flat_disc_y("%s_%s_emb" % (b.prefix, name), (x, y, zmid), w * 0.24,
                             thickness * 0.5 + 0.05, 12, b.m(trim))
            b.add(ob, name + "_emb")
            ob2 = flat_disc_y("%s_%s_emb_in" % (b.prefix, name), (x, y, zmid), w * 0.13,
                              thickness * 0.5 + 0.066, 10, b.m(cloth))
            b.add(ob2, name + "_emb_in")
    else:
        # 侧向 / 任意偏航：用对象旋转后应用（低模 extrude 在原点建）
        raise NotImplementedError("banner yaw not needed in this batch")
    return


def build_fence_segment(b, name, p0, p1, z0, h=0.9, n_posts=3, post=0.14,
                        mat="wood_mid", rail_mat="wood_warm", rails=(0.34, 0.72),
                        rail_w=0.08, rail_t=0.065, bevel_post=0.0):
    x0, y0 = p0
    x1, y1 = p1
    for i in range(n_posts):
        t = i / float(max(1, n_posts - 1))
        px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        kw = dict(bevel=bevel_post, seg=1) if bevel_post > 0 else {}
        b.boxz(name + "_post", px, py, z0, z0 + h, post, post, mat, **kw)
    for k, f in enumerate(rails):
        b.beam(name + "_rail%d" % k, (x0, y0, z0 + h * f), (x1, y1, z0 + h * f),
               rail_w, rail_t, rail_mat, up="Z")


def build_lantern(b, name, x, y, z0, size=0.24, h=0.32, frame="iron", glow_mat="glow", finial="gold"):
    s = size * 0.5
    b.boxz(name + "_glow", x, y, z0, z0 + h, size, size, glow_mat)
    b.boxz(name + "_cap", x, y, z0 + h, z0 + h + 0.055, size + 0.08, size + 0.08, frame)
    b.boxz(name + "_foot", x, y, z0 - 0.05, z0, size + 0.06, size + 0.06, frame)
    b.boxz(name + "_finial", x, y, z0 + h + 0.055, z0 + h + 0.13, size * 0.35, size * 0.35, finial)


def build_barrel(b, name, x, y, z0, h=1.05, r=0.42, segs=10, mat="wood_warm",
                 band="iron", phase=0.0):
    rings = [(r * 0.82, z0, x, y), (r, z0 + h * 0.18, x, y),
             (r * 1.04, z0 + h * 0.5, x, y), (r, z0 + h * 0.82, x, y),
             (r * 0.82, z0 + h, x, y)]
    b.lathe(name + "_body", rings, segs, mat, phase=phase)
    for zf in (0.2, 0.75):
        zz0 = z0 + h * zf
        b.tube_band_z(name + "_hoop", x, y, r * 0.99, r * 1.07, zz0, zz0 + 0.085, segs, band, phase=phase)


def build_round_shield(b, name, center, r, face_mat, rim_mat="wood_dark", boss_mat="iron",
                       trim_mat=None, segs=10, tilt=10.0, yaw=0.0, planks=False, cross_band=None,
                       thick=0.12):
    """圆盾：底盘（rim_mat）+ 面盘（face_mat）+ 铁盾脐 + 可选漆环 / 木板条。"""
    cx, cy, cz = center
    b.disc(name + "_rim", center, r, thick, segs, rim_mat, tilt=tilt, yaw=yaw)
    fc = n_offset(center, tilt, yaw, thick * 0.5 + 0.035)
    b.disc(name + "_face", fc, r * 0.84, 0.07, segs, face_mat, tilt=tilt, yaw=yaw)
    face_front = thick * 0.5 + 0.07
    fplane = face_front + 0.008
    if trim_mat:
        b.flat_ring(name + "_ring", center, r * 0.40, r * 0.63, fplane, segs, trim_mat, tilt=tilt, yaw=yaw)
    if cross_band:
        for sx in (-1, 1):
            b.flat_rect(name + "_plank", center, sx * r * 0.24, sx * r * 0.24 + r * 0.11,
                        -r * 0.70, r * 0.70, fplane, cross_band, tilt=tilt, yaw=yaw)
    # 铁盾脐（单个圆盘，前凸 0.10，足够读出金属圆心）
    bc = n_offset(center, tilt, yaw, thick * 0.5 + 0.035)
    b.disc(name + "_boss", bc, r * 0.26, 0.20, 6, boss_mat, tilt=tilt, yaw=yaw)


def build_horseshoe(b, name, cx, y, cz, r=0.34, thick=0.08, mat="gold", segs=5,
                    start_deg=196.0, end_deg=344.0, width=0.11):
    """开口朝上的马蹄铁（位于 XZ 平面，法线 +Y）。"""
    pts = []
    for i in range(segs + 1):
        a = math.radians(start_deg + (end_deg - start_deg) * i / segs)
        pts.append((cx + r * math.cos(a), cz + r * math.sin(a), a))
    for i in range(segs):
        x0, z0, a0 = pts[i]
        x1, z1, a1 = pts[i + 1]
        am = 0.5 * (a0 + a1)
        xm, zm = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
        seg_len = math.hypot(x1 - x0, z1 - z0) * 1.08
        # 绕 Y 轴旋转：局部 X 对齐切线
        b.box(name + "_seg", (xm, y, zm), (seg_len, thick, width), mat,
              rot=(0.0, -(am + math.pi * 0.5), 0.0))
    # 蹄尖小方块
    for (xx, zz, aa) in pts[::segs]:
        b.box(name + "_tip", (xx, y, zz), (width * 1.25, thick * 1.05, width * 1.25), mat,
              rot=(0.0, -(aa + math.pi * 0.5), 0.0))


def build_arrow_in_target(b, name, p_face, normal_dir, length=0.80, shaft_mat="wood_warm",
                          fletch_mat="team", shaft=0.045, fletch_len=0.24):
    """嵌在靶面上的箭：箭杆 + 两片十字尾羽（尾部清晰可见）。"""
    p = Vector(p_face)
    n = Vector(normal_dir).normalized()
    p0 = p - n * 0.06
    p1 = p + n * length
    b.beam(name + "_shaft", p0, p1, shaft, shaft, shaft_mat, up="Z")
    q0 = p + n * (length - fletch_len)
    q1 = p + n * (length - 0.025)
    b.beam(name + "_f1", q0, q1, 0.018, 0.155, fletch_mat, up="Z")
    b.beam(name + "_f2", q0, q1, 0.155, 0.018, fletch_mat, up="Z")


# ---------------------------------------------------------------------------
# Batch 3.1 R1 专用构件：张拉帆布 / 开放马厩 / 静态战马 / 挡箭墙 / 十字翼 / 多边形后殿
# ---------------------------------------------------------------------------


def _loft_rings(name, rings, mat, xform=None, caps=True):
    """等顶点数截面环放样成闭合网格（平面着色低模体量）。"""
    if not rings:
        return None
    n = len(rings[0])
    m = len(rings)
    verts = []
    for ring in rings:
        for p in ring:
            v = Vector(p)
            verts.append(tuple(xform @ v if xform is not None else v))
    faces = []
    for k in range(m - 1):
        for i in range(n):
            j = (i + 1) % n
            faces.append((k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i))
    if caps:
        faces.append(tuple(range(n)))
        faces.append(tuple(reversed(range((m - 1) * n, m * n))))
    return _mesh_obj_world(name, verts, faces, mat, recalc=True)


def build_canvas_slope(b, name, edge0, edge1, mat, cols=2, rows=3, sag=0.10, thick=0.035,
                       ridge_sag=0.0, wave=0.018, phase=0.0,
                       seams_u=(), seams_v=(), seam_mat="canvas_dark", seam_w=0.050, seam_t=0.030,
                       hems=(), hem_mat="canvas_flax", hem_w=0.13, hem_t=0.045):
    """两张拉帆布：edge0 / edge1 各为沿 v 的两端点，u 从 edge0 跨到 edge1；带垂度与厚度。

    R2 追加（全部可选，旧调用零改动）：
      * ``seams_u`` / ``seams_v``：拼幅压条（u 常数＝顺坡缝；v 常数＝横坡缝），
        沿真实曲面采样，带 3 cm 厚，读作「缝出来的布」而不是平板。
      * ``hems``：折边卷边，支持 ``"u0"``（脊）/ ``"u1"``（檐）/ ``"v0"`` / ``"v1"``（山墙边），
        沿真实边界走向铺 13 cm 宽、4.5 cm 厚的卷边。
    """
    A0, A1 = Vector(edge0[0]), Vector(edge0[1])
    B0, B1 = Vector(edge1[0]), Vector(edge1[1])

    def surf(u, v):
        p = A0.lerp(A1, v).lerp(B0.lerp(B1, v), u)
        p.z -= sag * math.sin(math.pi * u) * math.sin(math.pi * v)
        p.z -= ridge_sag * (1.0 - u) * math.sin(math.pi * v)
        p.z -= wave * (u ** 2) * math.sin(math.pi * 2.0 * v + phase)
        return p

    def nrm_at(u, v):
        e = 1e-3
        u0, u1 = max(0.0, u - e), min(1.0, u + e)
        v0, v1 = max(0.0, v - e), min(1.0, v + e)
        du = surf(u1, (v0 + v1) * 0.5) - surf(u0, (v0 + v1) * 0.5)
        dv = surf((u0 + u1) * 0.5, v1) - surf((u0 + u1) * 0.5, v0)
        n = du.cross(dv)
        if n.length < 1e-8:
            n = Vector((0.0, 0.0, 1.0))
        n.normalize()
        if n.z < 0.0:
            n = -n
        return n

    grid = [[surf(i / float(cols), j / float(rows)) for j in range(rows + 1)]
            for i in range(cols + 1)]
    nrm = nrm_at(0.5, 0.5)
    off = nrm * (thick * 0.5)
    verts = []
    it = [[0] * (rows + 1) for _ in range(cols + 1)]
    ib = [[0] * (rows + 1) for _ in range(cols + 1)]
    for i in range(cols + 1):
        for j in range(rows + 1):
            it[i][j] = len(verts)
            verts.append(tuple(grid[i][j] + off))
    for i in range(cols + 1):
        for j in range(rows + 1):
            ib[i][j] = len(verts)
            verts.append(tuple(grid[i][j] - off))
    faces = []
    for i in range(cols):
        for j in range(rows):
            faces.append((it[i][j], it[i + 1][j], it[i + 1][j + 1], it[i][j + 1]))
            faces.append((ib[i][j], ib[i][j + 1], ib[i + 1][j + 1], ib[i + 1][j]))
    for j in range(rows):
        faces.append((it[0][j], it[0][j + 1], ib[0][j + 1], ib[0][j]))
        faces.append((it[cols][j], ib[cols][j], ib[cols][j + 1], it[cols][j + 1]))
    for i in range(cols):
        faces.append((it[i][0], ib[i][0], ib[i + 1][0], it[i + 1][0]))
        faces.append((it[i][rows], it[i + 1][rows], ib[i + 1][rows], ib[i][rows]))
    ob = _mesh_obj_world("%s_%s" % (b.prefix, name), verts, faces, b.m(mat), recalc=True)
    b.add(ob, name)

    # ---- R2：拼幅压条（沿真实曲面走，不另建平面） ----
    def _strip(pts, label, w, t, m):
        for k in range(len(pts) - 1):
            p0, p1 = pts[k], pts[k + 1]
            if (p1 - p0).length < 1e-4:
                continue
            b.beam("%s_%s_%d" % (name, label, k), tuple(p0), tuple(p1), w, t, m, up="Z")

    top_off = lambda u, v: thick * 0.5 + seam_t * 0.22
    for iu, uf in enumerate(seams_u or ()):
        if not (0.02 < float(uf) < 0.98):
            continue
        pts = []
        for j in range(rows + 1):
            v = j / float(rows)
            pts.append(surf(float(uf), v) + nrm_at(float(uf), v) * top_off(float(uf), v))
        _strip(pts, "seamu%d" % iu, seam_w, seam_t, seam_mat)
    for iv, vf in enumerate(seams_v or ()):
        if not (0.02 < float(vf) < 0.98):
            continue
        nseg = max(cols, 3)
        pts = []
        for i in range(nseg + 1):
            u = i / float(nseg)
            pts.append(surf(u, float(vf)) + nrm_at(u, float(vf)) * top_off(u, float(vf)))
        _strip(pts, "seamv%d" % iv, seam_w, seam_t, seam_mat)

    # ---- R2：折边卷边（檐口 / 山墙 / 脊边） ----
    if isinstance(hems, str):
        hems = (hems,)
    hmats = hem_mat if isinstance(hem_mat, dict) else {}
    for hk in (hems or ()):
        if hk == "u0":
            pts = [surf(0.0, j / float(rows)) + nrm_at(0.0, j / float(rows)) * (thick * 0.5 + hem_t * 0.30)
                   for j in range(rows + 1)]
        elif hk == "u1":
            pts = [surf(1.0, j / float(rows)) + nrm_at(1.0, j / float(rows)) * (thick * 0.5 + hem_t * 0.30)
                   for j in range(rows + 1)]
        elif hk == "v0":
            pts = [surf(i / float(cols), 0.0) + nrm_at(i / float(cols), 0.0) * (thick * 0.5 + hem_t * 0.30)
                   for i in range(cols + 1)]
        elif hk == "v1":
            pts = [surf(i / float(cols), 1.0) + nrm_at(i / float(cols), 1.0) * (thick * 0.5 + hem_t * 0.30)
                   for i in range(cols + 1)]
        else:
            continue
        _strip(pts, "hem_" + hk, hem_w, hem_t, hmats.get(hk, hem_mat if isinstance(hem_mat, str) else "canvas_flax"))
    return ob


def build_tensioned_canvas_tent(b, name, ridge0, ridge1, eave_l0, eave_l1, eave_r0, eave_r1,
                                mat="canvas_light", thick=0.04, sag=0.10, ridge_sag=0.06,
                                cols=2, rows=3, wave=0.02, phase=0.0,
                                mat_l=None, mat_r=None, seams_u=(), seams_v=(),
                                seam_mat="canvas_dark", seam_w=0.050, seam_t=0.030,
                                hems=(), hem_mat="canvas_flax", hem_w=0.13, hem_t=0.045):
    """双坡张拉帆布帐：给脊线两端与左右檐线两端，生成两片带厚度的垂坠帆布。

    R2 起左右坡可独立指定布色，并可把拼缝 / 折边参数直接传给两片坡面。
    """
    l = build_canvas_slope(b, name + "_l", (ridge0, ridge1), (eave_l0, eave_l1), mat_l or mat,
                           cols=cols, rows=rows, sag=sag, thick=thick, ridge_sag=ridge_sag,
                           wave=wave, phase=phase, seams_u=seams_u, seams_v=seams_v,
                           seam_mat=seam_mat, seam_w=seam_w, seam_t=seam_t,
                           hems=hems, hem_mat=hem_mat, hem_w=hem_w, hem_t=hem_t)
    r = build_canvas_slope(b, name + "_r", (ridge0, ridge1), (eave_r0, eave_r1), mat_r or mat,
                           cols=cols, rows=rows, sag=sag, thick=thick, ridge_sag=ridge_sag,
                           wave=wave, phase=phase + 1.7, seams_u=seams_u, seams_v=seams_v,
                           seam_mat=seam_mat, seam_w=seam_w, seam_t=seam_t,
                           hems=hems, hem_mat=hem_mat, hem_w=hem_w, hem_t=hem_t)
    return l, r


def _slab_from_quad(name, pts, thick, mat):
    """任意四点厚板：沿曲面法线反方向挤出 thick。用于掀开的门帘 / 折布。"""
    p = [Vector(q) for q in pts]
    n = (p[1] - p[0]).cross(p[2] - p[0])
    if n.length < 1e-8:
        n = (p[2] - p[0]).cross(p[3] - p[0])
    if n.length < 1e-8:
        return None
    n.normalize()
    bot = [q - n * thick for q in p]
    verts = [tuple(q) for q in p] + [tuple(q) for q in bot]
    faces = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    return _mesh_obj_world(name, verts, faces, mat, recalc=True)


def build_canvas_wall(b, name, axis, pos, s0, s1, z0, z1, mat, thick=0.055,
                      outer_sign=1.0, hem_mat=None, hem_w=0.10, hem_h=0.028,
                      seams=(), seam_mat="canvas_dark", seam_w=0.045, seam_t=0.022):
    """带厚度的帆布墙片 + 竖/顶折边 + 竖向拼缝。axis='X' 沿 X 在 y=pos；'Y' 沿 Y 在 x=pos。"""
    mid = (s0 + s1) * 0.5
    ln = abs(s1 - s0)
    off = pos + outer_sign * (thick * 0.5 + 0.004)
    if axis == "X":
        b.boxz(name, mid, pos, z0, z1, ln, thick, mat)
        if hem_mat:
            b.boxz(name + "_hem_top", mid, off + outer_sign * hem_h * 0.25, z1 - hem_w, z1 + 0.006,
                   ln + 0.025, hem_h, hem_mat)
            for k, se in enumerate((s0, s1)):
                b.boxz("%s_hem_end_%d" % (name, k), se, off + outer_sign * hem_h * 0.25, z0, z1 + 0.004,
                       hem_w * 0.70, hem_h, hem_mat)
        for k, f in enumerate(seams or ()):
            xs = s0 + (s1 - s0) * float(f)
            b.boxz("%s_seam_%d" % (name, k), xs, off + outer_sign * seam_t * 0.30, z0 + 0.04, z1 - hem_w * 0.6,
                   seam_w, seam_t, seam_mat)
    else:
        b.boxz(name, pos, mid, z0, z1, thick, ln, mat)
        if hem_mat:
            b.boxz(name + "_hem_top", off + outer_sign * hem_h * 0.25, mid, z1 - hem_w, z1 + 0.006,
                   hem_h, ln + 0.025, hem_mat)
            for k, se in enumerate((s0, s1)):
                b.boxz("%s_hem_end_%d" % (name, k), off + outer_sign * hem_h * 0.25, se, z0, z1 + 0.004,
                       hem_h, hem_w * 0.70, hem_mat)
        for k, f in enumerate(seams or ()):
            ys = s0 + (s1 - s0) * float(f)
            b.boxz("%s_seam_%d" % (name, k), off + outer_sign * seam_t * 0.30, ys, z0 + 0.04, z1 - hem_w * 0.6,
                   seam_t, seam_w, seam_mat)


def build_framed_canvas_tent(b, name, cx, cy, w, d, wall_h, roof_rise, base_z, yaw_deg=0.0,
                             roof_mat_l="canvas_light", roof_mat_r="canvas_light",
                             wall_mat="canvas_light", gable_mat=None,
                             ridge_band_mat=None, ridge_band_frac=0.25, ridge_cap_mat="canvas_flax",
                             eave_hem_mat="canvas_flax", hem_w=0.15, hem_t=0.055,
                             roof_thick=0.060, wall_thick=0.055,
                             seams_u=(), seams_v=(), seam_mat="canvas_dark",
                             sag=0.10, ridge_sag=0.06, wave=0.022, phase=0.0,
                             cols=3, rows=4, roof_over=0.12,
                             door_w=1.6, door_h=2.05, door_open=True, gable_door=False,
                             flap_mat="canvas_light", flap_trim="team_trim", flap_tie="team",
                             skirt_mat=None, skirt_h=0.32, skirt_trim="team_trim",
                             wall_seams=(),
                             ridge_poles=True, corner_poles=True, mid_poles=False,
                             pole_ext=0.28, guys=6, interior=True, valance_mat=None,
                             foot_stones=True, wall_hems=True, roof_hems=("u1", "v0", "v1"),
                             interior_sides=True):
    """R2 参数化张拉帆布帐（同一构造系统生成指挥帐 / 睡帐 / 壁帐）。

    局部坐标：脊沿 Y、门朝 +Y，占地居中；建完整体绕 Z 旋转 yaw_deg 并平移到 (cx, cy)。
    可调：跨度 w、进深 d、墙高 wall_h、脊升 roof_rise（含纯三角脊帐 wall_h=0 的退化情形由调用方给矮墙高）、
    左右坡布色、蓝/象牙拼色、脊带、折边、拼缝、门帘、裙边、杆位、拉绳 / 地钉。
    """
    n0 = len(b.parts)
    hw, hd = w * 0.5, d * 0.5
    zb = float(base_z)
    ze = zb + float(wall_h)
    zr = ze + float(roof_rise)
    rhw = hw + 0.12
    rez = ze - 0.04
    wth = float(wall_thick)
    rth = float(roof_thick)
    gmat = gable_mat or wall_mat
    # 门洞高度：普通壁帐开在檐下；gable_door=True 时允许切入山墙（低矮三角睡帐仍保留 1.3 m 门洞）
    gable_front_open = False
    if door_open:
        dw2 = door_w * 0.5
        zdt = min(zb + float(door_h), (zr - 0.22) if gable_door else (ze - 0.18))
        gable_front_open = bool(gable_door and zdt > ze - 0.02)
    else:
        dw2 = 0.0
        zdt = zb

    # ---------------- 屋面 ----------------
    r0, r1 = (0.0, -hd, zr), (0.0, hd, zr)
    el0, el1 = (-rhw, -hd, rez), (-rhw, hd, rez)
    er0, er1 = (rhw, -hd, rez), (rhw, hd, rez)
    build_canvas_slope(b, name + "_roof_l", (r0, r1), (el0, el1), roof_mat_l, cols=cols, rows=rows,
                       sag=sag, thick=rth, ridge_sag=ridge_sag, wave=wave, phase=phase,
                       seams_u=seams_u, seams_v=seams_v, seam_mat=seam_mat,
                       hems=roof_hems, hem_mat=eave_hem_mat, hem_w=hem_w, hem_t=hem_t)
    build_canvas_slope(b, name + "_roof_r", (r0, r1), (er0, er1), roof_mat_r, cols=cols, rows=rows,
                       sag=sag, thick=rth, ridge_sag=ridge_sag, wave=wave, phase=phase + 1.35,
                       seams_u=seams_u, seams_v=seams_v, seam_mat=seam_mat,
                       hems=roof_hems, hem_mat=eave_hem_mat, hem_w=hem_w, hem_t=hem_t)
    if ridge_band_mat:
        bf = min(0.55, max(0.10, float(ridge_band_frac)))
        dl = (el0[0] * bf, -hd, zr + (rez - zr) * bf)
        dl1 = (el0[0] * bf, hd, zr + (rez - zr) * bf)
        dr = (er0[0] * bf, -hd, zr + (rez - zr) * bf)
        dr1 = (er0[0] * bf, hd, zr + (rez - zr) * bf)
        build_canvas_slope(b, name + "_ridgeband_l", (r0, r1), (dl, dl1), ridge_band_mat,
                           cols=1, rows=rows, sag=sag * 0.14, thick=rth + 0.016,
                           ridge_sag=ridge_sag * 0.90, wave=0.0, seams_u=(), seams_v=(),
                           seam_mat=seam_mat, hems=())
        build_canvas_slope(b, name + "_ridgeband_r", (r0, r1), (dr, dr1), ridge_band_mat,
                           cols=1, rows=rows, sag=sag * 0.14, thick=rth + 0.016,
                           ridge_sag=ridge_sag * 0.90, wave=0.0, seams_u=(), seams_v=(),
                           seam_mat=seam_mat, hems=())
    b.beam(name + "_ridge_cap", (0.0, -hd - 0.03, zr - ridge_sag * 0.50 + 0.03),
           (0.0, hd + 0.03, zr - ridge_sag * 0.50 + 0.03), 0.15, 0.10, ridge_cap_mat, up="Z")

    # ---------------- 墙片 + 山墙 ----------------
    whm = eave_hem_mat if wall_hems else None
    build_canvas_wall(b, name + "_wall_l", "Y", -hw, -hd, hd, zb, ze, wall_mat, thick=wth, outer_sign=-1.0,
                      hem_mat=whm, hem_w=0.11, hem_h=0.030, seams=wall_seams, seam_mat=seam_mat)
    build_canvas_wall(b, name + "_wall_r", "Y", hw, -hd, hd, zb, ze, wall_mat, thick=wth, outer_sign=1.0,
                      hem_mat=whm, hem_w=0.11, hem_h=0.030, seams=wall_seams, seam_mat=seam_mat)
    build_canvas_wall(b, name + "_wall_b", "X", -hd, -hw, hw, zb, ze, wall_mat, thick=wth, outer_sign=-1.0,
                      hem_mat=whm, hem_w=0.11, hem_h=0.030, seams=wall_seams, seam_mat=seam_mat)
    b.prism_tri_y(name + "_gable_b", 0.0, -hd, wth, ze, w, roof_rise, gmat)
    if gable_front_open:
        # 山墙门洞：门顶 zdt 以上留三角山墙，两侧留斜边帆布片（延续屋面斜线）
        xr = hw * (zr - zdt) / max(1e-6, (zr - ze))
        top_tri = [(-xr - 0.03, zdt - 0.03), (xr + 0.03, zdt - 0.03), (0.0, zr - 0.02)]
        ob = _face_prism("%s_%s_gable_ftop" % (b.prefix, name), 0.0, 0.0, math.pi * 0.5, top_tri,
                         wth, hd, b.m(gmat))
        b.add(ob, name + "_gable_ftop")
        for sign, tag in ((-1, "l"), (1, "r")):
            prof = [(sign * hw, ze - 0.03), (sign * (xr + 0.03), zdt - 0.03),
                    (sign * (dw2 - 0.01), zdt - 0.03), (sign * (dw2 - 0.01), ze - 0.03)]
            if abs(prof[1][0] - prof[2][0]) > 0.02:
                ob = _face_prism("%s_%s_gable_fside_%s" % (b.prefix, name, tag), 0.0, 0.0,
                                 math.pi * 0.5, prof, wth, hd, b.m(gmat))
                b.add(ob, "%s_gable_fside_%s" % (name, tag))
    else:
        b.prism_tri_y(name + "_gable_f", 0.0, hd, wth, ze, w, roof_rise, gmat)
    if door_open:
        for sign, tag in ((-1, "l"), (1, "r")):
            xs0, xs1 = (-hw, -dw2) if sign < 0 else (dw2, hw)
            build_canvas_wall(b, "%s_wall_f_%s" % (name, tag), "X", hd, xs0, xs1, zb, ze, wall_mat,
                              thick=wth, outer_sign=1.0, hem_mat=whm, hem_w=0.10, hem_h=0.030,
                              seams=wall_seams, seam_mat=seam_mat)
        if zdt < ze - 0.02:
            b.boxz(name + "_door_lintel", 0.0, hd, zdt, ze, door_w, wth, wall_mat)
    else:
        build_canvas_wall(b, name + "_wall_f", "X", hd, -hw, hw, zb, ze, wall_mat, thick=wth,
                          outer_sign=1.0, hem_mat=whm, hem_w=0.10, hem_h=0.030,
                          seams=wall_seams, seam_mat=seam_mat)

    # ---------------- 蓝 / 金墙裙（可关） ----------------
    if skirt_mat:
        sk0, sk1 = zb + 0.015, zb + float(skirt_h)
        trim0, trim1 = sk1, sk1 + 0.060
        zt = zb + (door_h if door_open else 0.0)
        ext = wth * 0.5 + 0.016
        for sign, tag in ((-1, "l"), (1, "r")):
            xo = sign * (hw + ext)
            b.boxz("%s_skirt_side_%s" % (name, tag), xo, 0.0, sk0, sk1, 0.034, d + 0.03, skirt_mat)
            if skirt_trim:
                b.boxz("%s_skirt_trim_%s" % (name, tag), xo + sign * 0.006, 0.0, trim0, trim1,
                       0.038, d + 0.035, skirt_trim)
        b.boxz(name + "_skirt_back", 0.0, -(hd + ext), sk0, sk1, w + 0.03, 0.034, skirt_mat)
        if skirt_trim:
            b.boxz(name + "_skirt_trim_back", 0.0, -(hd + ext + 0.006), trim0, trim1, w + 0.035, 0.038, skirt_trim)
        if door_open:
            dw2 = door_w * 0.5
            for sign, tag in ((-1, "l"), (1, "r")):
                xs0, xs1 = (-hw, -dw2) if sign < 0 else (dw2, hw)
                cx_ = (xs0 + xs1) * 0.5
                ww_ = (xs1 - xs0) - 0.02
                if ww_ > 0.08:
                    b.boxz("%s_skirt_front_%s" % (name, tag), cx_, hd + ext, sk0, sk1, ww_, 0.034, skirt_mat)
                    if skirt_trim:
                        b.boxz("%s_skirt_trim_front_%s" % (name, tag), cx_, hd + ext + 0.006, trim0, trim1,
                               ww_ + 0.006, 0.038, skirt_trim)
        else:
            b.boxz(name + "_skirt_front", 0.0, hd + ext, sk0, sk1, w + 0.03, 0.034, skirt_mat)
            if skirt_trim:
                b.boxz(name + "_skirt_trim_front", 0.0, hd + ext + 0.006, trim0, trim1, w + 0.035, 0.038, skirt_trim)

    # ---------------- 门帘 / 内部暗腔 ----------------
    yF = hd + wth * 0.5 + 0.022
    if door_open:
        dw = float(door_w)
        for sign, tag in ((-1, "l"), (1, "r")):
            hinge = sign * dw2
            A = (hinge - sign * 0.012, yF - 0.030, zb + 0.045)
            B = (hinge + sign * 0.24, yF + dw * 0.56, zb + 0.055)
            C = (hinge + sign * 0.31, yF + dw * 0.46, zdt - 0.045)
            D = (hinge - sign * 0.010, yF - 0.028, zdt - 0.010)
            ob = _slab_from_quad("%s_%s_flap_%s" % (b.prefix, name, tag), [A, B, C, D], 0.042, b.m(flap_mat))
            if ob is not None:
                b.add(ob, "%s_flap_%s" % (name, tag))
            b.beam("%s_flap_trim_v_%s" % (name, tag), B, C, 0.065, 0.052, flap_trim, up="Z")
            b.beam("%s_flap_trim_t_%s" % (name, tag), C, D, 0.046, 0.052, flap_trim, up="Z")
            jp = Vector(A).lerp(Vector(D), 0.52)
            fp = Vector(B).lerp(Vector(C), 0.52)
            b.beam("%s_flap_tie_%s" % (name, tag), tuple(jp), tuple(fp), 0.115, 0.052, flap_tie, up="Z")
        if valance_mat:
            hwv = dw2 + 0.12
            hv = 0.27
            prof = [(-hwv, 0.0), (hwv, 0.0), (hwv, -hv * 0.68), (hwv * 0.34, -hv), (0.0, -hv * 0.66),
                    (-hwv * 0.34, -hv), (-hwv, -hv * 0.68)]
            b.extrude(name + "_valance", prof, "Y", 0.042, (0.0, zdt + 0.06), valance_mat, offset=yF + 0.012)
            b.beam(name + "_valance_trim", (-hwv - 0.02, yF + 0.040, zdt + 0.052),
                   (hwv + 0.02, yF + 0.040, zdt + 0.052), 0.050, 0.060, flap_trim, up="Z")

    if interior:
        z_in = max(ze, zdt) - 0.07 if gable_front_open else ze - 0.06
        w_in = max(w - 0.72, door_w + 0.25) if gable_front_open else max(0.5, w - 0.72)
        b.boxz(name + "_inner_back", 0.0, -hd + 0.20, zb + 0.035, z_in, w_in, 0.055, "earth_dark")
        b.boxz(name + "_inner_floor", 0.0, 0.05, zb + 0.018, zb + 0.048, max(0.5, w - 0.80), max(0.6, d - 0.36),
               "earth_dark")
        if interior_sides:
            for sign, tag in ((-1, "l"), (1, "r")):
                b.boxz("%s_inner_side_%s" % (name, tag), sign * (hw - 0.38), 0.0, zb + 0.04, ze - 0.10,
                       0.045, max(0.5, d - 0.55), "earth_dark")

    # ---------------- 木杆 / 石杆础 / 金顶 ----------------
    if corner_poles:
        for sx in (-1, 1):
            for sy in (-1, 1):
                px, py = sx * (hw + 0.015), sy * (hd + 0.015)
                b.boxz("%s_pole_c_%d%d" % (name, sx + 1, sy + 1), px, py, zb, ze + 0.10, 0.155, 0.155, "wood_dark")
                if foot_stones:
                    b.boxz("%s_pole_cf_%d%d" % (name, sx + 1, sy + 1), px, py, zb, zb + 0.15, 0.31, 0.31, "stone_mid")
    if mid_poles:
        for sx in (-1, 1):
            px = sx * (hw + 0.015)
            b.boxz("%s_pole_m_%d" % (name, sx + 1), px, 0.0, zb, ze + 0.06, 0.145, 0.145, "wood_dark")
    if ridge_poles:
        for sy, tag in ((-1, "b"), (1, "f")):
            py = sy * (hd + 0.035)
            b.boxz("%s_ridgepole_%s" % (name, tag), 0.0, py, zb, zr + pole_ext, 0.155, 0.155, "wood_dark")
            b.box("%s_ridgecap_%s" % (name, tag), (0.0, py, zr + pole_ext + 0.08), (0.20, 0.20, 0.20), "gold",
                  rot=(math.radians(45), 0.0, math.radians(45)))
            if foot_stones:
                b.boxz("%s_ridgefoot_%s" % (name, tag), 0.0, py, zb, zb + 0.17, 0.36, 0.36, "stone_mid")

    # ---------------- 拉绳 / 地钉 ----------------
    if guys:
        n_g = 6 if guys is True else int(guys)
        cand = [
            # (p0, p1) — 绳从杆身/檐角到地钉，地钉顶在 base+0.30
            ((0.0, hd + 0.10, zr + pole_ext - 0.20), (0.0, hd + 0.88, zb + 0.13)),
            ((-rhw + 0.02, hd + 0.05, rez + 0.08), (-rhw - 0.46, hd + 0.56, zb + 0.12)),
            ((rhw - 0.02, hd + 0.05, rez + 0.08), (rhw + 0.46, hd + 0.56, zb + 0.12)),
            ((0.0, -hd - 0.10, zr + pole_ext - 0.20), (0.0, -hd - 0.84, zb + 0.13)),
            ((-rhw + 0.02, -hd - 0.05, rez + 0.08), (-rhw - 0.46, -hd - 0.52, zb + 0.12)),
            ((rhw - 0.02, -hd - 0.05, rez + 0.08), (rhw + 0.46, -hd - 0.52, zb + 0.12)),
        ]
        for gi, (p0, p1) in enumerate(cand[:n_g]):
            b.beam("%s_guy_%d" % (name, gi), p0, p1, 0.034, 0.034, "site_rope", up="Z")
            b.boxz("%s_stake_%d" % (name, gi), p1[0], p1[1], zb, zb + 0.30, 0.105, 0.105, "wood_dark",
                   rot=(math.radians(6.0 if gi % 2 else -6.0), 0.0, 0.0))

    # ---------------- 绕 Z 旋转 + 平移 ----------------
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
    if cx != 0.0 or cy != 0.0 or abs(yaw_deg) > 1e-6:
        bpy.context.view_layer.update()
        for pp in b.parts[n0:]:
            ob = pp["ob"]
            ob.matrix_world = M @ ob.matrix_world.copy()
        bpy.context.view_layer.update()
    return {"matrix": M, "ridge_z": zr, "eave_z": ze, "front": tuple(M @ Vector((0.0, hd, zb))),
            "center": (cx, cy, zb)}


def build_earthen_target_backstop(b, name, x0, x1, y_front, y_back, z0,
                                  h_center=3.35, h_side=2.55, post_top=4.35):
    """靶场后挡：阶梯形夯土主墙 + 错缝草捆墙 + 不等高粗木桩/断开的横档。"""
    xc = (x0 + x1) * 0.5
    w = x1 - x0
    cw = w * 0.215
    # 夯土墙三段（中段更高、略前凸）
    yf = y_front + 0.05
    prof_c = [(0.0, 0.0), (y_back - yf, 0.0), (y_back - yf, h_center), (-0.56, h_center)]
    b.extrude(name + "_berm_c", prof_c, "X", 2.0 * cw, (yf, z0), "earth_dark", offset=xc)
    prof_s = [(0.0, 0.0), (y_back - y_front + 0.12, 0.0), (y_back - y_front + 0.12, h_side),
              (-0.52, h_side)]
    b.extrude(name + "_berm_l", prof_s, "X", w * 0.5 - cw, (y_front, z0), "earth_dark",
              offset=xc - (w * 0.25 + cw * 0.5))
    b.extrude(name + "_berm_r", prof_s, "X", w * 0.5 - cw, (y_front, z0), "earth_dark",
              offset=xc + (w * 0.25 + cw * 0.5))

    # 草捆错缝墙：底排通长、二排收肩、三排仅中央
    rows = [(z0 + 0.06, z0 + 0.94, w * 0.445), (z0 + 0.92, z0 + 1.80, w * 0.36),
            (z0 + 1.78, z0 + 2.64, cw - 0.18)]
    nb = 0
    for ri, (za, zb, half_lim) in enumerate(rows):
        step = 1.18
        n = int((w - 0.90) / step) + 1
        for k in range(n):
            x = x0 + 0.58 + (w - 1.16) * k / float(max(1, n - 1))
            if abs(x - xc) > half_lim:
                continue
            yy = y_front + 0.34 + (0.05 if (k + ri) % 2 else -0.02)
            bw = 1.12 + (0.04 if (k + ri) % 3 == 0 else 0.0)
            b.boxz("%s_bale_%d" % (name, nb), x, yy, za, zb, bw, 0.56, "straw",
                   rot=(0.0, 0.0, math.radians((-2.5, 1.8, -1.2, 2.8)[(k + ri) % 4])))
            # 草绳（正面薄片，2 tri）
            yf2 = yy + 0.286
            vv = [(x - 0.045, yf2, za + 0.05), (x + 0.045, yf2, za + 0.05),
                  (x + 0.045, yf2, zb - 0.05), (x - 0.045, yf2, zb - 0.05)]
            ob = _mesh_obj_world("%s_%s_rope_%d" % (b.prefix, name, nb), vv, [(0, 1, 2, 3)],
                                 b.m("leather"), recalc=False)
            b.add(ob, "%s_rope_%d" % (name, nb))
            nb += 1

    # 不等高粗木桩 + 断开的横档（不是连续额枋，避免住宅立面）
    n_post = 9
    heights = (0.20, 0.72, 0.38, 1.02, 0.58, 0.92, 0.34, 0.82, 0.12)
    for i in range(n_post):
        px = x0 + 0.45 + (w - 0.90) * i / float(n_post - 1)
        top = z0 + h_center + heights[i] * (post_top - z0 - h_center)
        lean = (-0.06, 0.05, -0.03, 0.07, -0.04, 0.05, -0.06, 0.03, -0.04)[i]
        b.beam("%s_post_%d" % (name, i), (px, y_front + 0.84, z0), (px + lean, y_front + 0.68, top),
               0.23, 0.25, "wood_dark")
    b.beam(name + "_rail_top", (xc - cw - 0.26, y_front + 0.81, z0 + h_center + 0.16),
           (xc + cw + 0.26, y_front + 0.81, z0 + h_center + 0.16), 0.24, 0.20, "wood_dark", up="Z")
    b.beam(name + "_rail_l", (x0 + 0.50, y_front + 0.80, z0 + h_side * 0.64),
           (xc - cw - 0.45, y_front + 0.80, z0 + h_side * 0.64), 0.20, 0.17, "wood_mid", up="Z")
    b.beam(name + "_rail_r", (xc + cw + 0.38, y_front + 0.80, z0 + h_side * 0.82),
           (x1 - 0.50, y_front + 0.80, z0 + h_side * 0.82), 0.20, 0.17, "wood_mid", up="Z")
    b.beam(name + "_brace_l", (x0 + 0.82, y_front + 0.80, z0 + 0.56),
           (x0 + 2.25, y_front + 0.80, z0 + h_side * 0.66), 0.13, 0.13, "wood_warm")
    b.beam(name + "_brace_r", (x1 - 0.82, y_front + 0.80, z0 + 0.56),
           (x1 - 2.25, y_front + 0.80, z0 + h_side * 0.82), 0.13, 0.13, "wood_warm")
    return {"center_x": xc, "central_half": cw, "top_center": z0 + h_center, "y_front": y_front}


def build_open_stable_bay(b, name, axis, center, front, span, depth, z0, z_eave,
                          gate_h=1.02, open_top=3.00, gate_mat="team", post_mat="wood_dark",
                          rail_mat="wood_warm", iron_mat="iron", recess_mat="void",
                          stall_mat="wood_dark", post_size=0.25, trim_mat="team_trim"):
    """开放马厩开间：深色内腔 + 厚立柱 + 半高木门（上段通透可见）。axis='Y' 朝 +Y，'X' 朝 +X。"""
    def P(u, w):
        return (center + u, front - w) if axis == "Y" else (front - w, center + u)

    def lbox(lname, u, w, za, zb, su, sw, mat, rot=None):
        px, py = P(u, w)
        if axis == "Y":
            return b.boxz(name + "_" + lname, px, py, za, zb, su, sw, mat, rot=rot)
        return b.boxz(name + "_" + lname, px, py, za, zb, sw, su, mat, rot=rot)

    def lbeam(lname, u0, w0, za, u1, w1, zb, bw, bt, mat, up="Z"):
        p0x, p0y = P(u0, w0)
        p1x, p1y = P(u1, w1)
        return b.beam(name + "_" + lname, (p0x, p0y, za), (p1x, p1y, zb), bw, bt, mat, up=up)

    # 内腔：后壁 / 侧壁 / 干草（顶棚与地板在门后不可见，省略以省面）
    lbox("back", 0.0, depth - 0.05, z0 + 0.04, open_top + 0.16, span + 0.26, 0.10, recess_mat)
    for su in (-1, 1):
        lbox("side_%d" % (su + 1), su * (span * 0.5 + 0.02), depth * 0.5, z0, open_top + 0.10,
             0.10, depth, stall_mat)
    lbox("hay", 0.0, depth * 0.70, z0 + 0.08, z0 + 0.36, span * 0.62, depth * 0.38, "straw",
         rot=(0.0, 0.0, math.radians(2.0 if axis == "Y" else -2.0)))

    # 石柱础 + 粗立柱 + 顶额枋
    pu = span * 0.5 + post_size * 0.54
    for su in (-1, 1):
        lbox("plinth_%d" % (su + 1), su * pu, 0.02, z0, z0 + 0.23, post_size + 0.16,
             post_size + 0.18, "stone_mid")
        lbox("post_%d" % (su + 1), su * pu, 0.02, z0 + 0.20, z_eave + 0.04, post_size,
             post_size * 0.92, post_mat)
    lbox("lintel", 0.0, 0.02, open_top + 0.08, z_eave - 0.02, span + post_size * 2.0 + 0.24,
         0.28, post_mat)

    # 半高门：蓝漆木板 + 暖木横档/竖压条 + 铁带 + 金门扣
    gw = span - 0.06
    lbox("gate", 0.0, -0.03, z0 + 0.06, z0 + gate_h, gw, 0.08, gate_mat)
    for k, (za, zb) in enumerate(((z0 + 0.08, z0 + 0.19), (z0 + gate_h * 0.50, z0 + gate_h * 0.50 + 0.11),
                                   (z0 + gate_h - 0.11, z0 + gate_h))):
        lbox("gate_rail_%d" % k, 0.0, -0.095, za, zb, gw + 0.05, 0.07, rail_mat)
    for k, uu in enumerate((-gw * 0.27, gw * 0.27)):
        lbox("gate_batten_%d" % k, uu, -0.09, z0 + 0.12, z0 + gate_h - 0.10, 0.055, 0.035,
             "wood_dark")
    for k, zz in enumerate((z0 + gate_h * 0.27, z0 + gate_h * 0.73)):
        lbox("gate_strap_%d" % k, 0.0, -0.122, zz, zz + 0.075, gw * 0.72, 0.035, iron_mat)
    lbox("gate_latch", 0.0, -0.145, z0 + gate_h * 0.44, z0 + gate_h * 0.44 + 0.11, 0.12, 0.04,
         "gold")
    return {"center": center, "front": front, "span": span, "open_top": open_top, "depth": depth}


def ngon_pts(cx, cy, radius, n_facets, phase_deg=22.5):
    """正 n 边形顶点（平面 XY，单位 m）。phase_deg=22.5 时 8 边形有一张平面正对 +Y。"""
    return [(cx + radius * math.cos(math.radians(phase_deg + 360.0 * k / n_facets)),
             cy + radius * math.sin(math.radians(phase_deg + 360.0 * k / n_facets)))
            for k in range(n_facets)]


def build_ngon_wall_ring(b, name, cx, cy, radius, n_facets, z0, z1, mat, phase_deg=22.5, thick=0.46):
    """正 n 边形石墙环：每边一根竖向厚梁（外法线由多边形半径决定），平面着色。"""
    pts = ngon_pts(cx, cy, radius, n_facets, phase_deg)
    for k in range(n_facets):
        p0, p1 = pts[k], pts[(k + 1) % n_facets]
        mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5, (z0 + z1) * 0.5)
        b.beam("%s_%d" % (name, k), (p0[0], p0[1], mid[2]), (p1[0], p1[1], mid[2]), thick, z1 - z0, mat, up="Z")
    return pts


def build_ngon_roof(b, name, cx, cy, r_eave, r_top, z_eave, z_top, n_facets, mat,
                    phase_deg=22.5, thick=0.15, bottom=False,
                    rib_mat="bronze_dark", rib_w=0.11, rib_t=0.09,
                    eave_band=True, eave_mat=None, eave_w=0.20, eave_t=0.16,
                    mid_band_frac=None, mid_mat=None, mid_w=0.15, mid_t=0.075):
    """正 n 边形攒尖 / 截顶分面屋面 + 8 条戗脊 + 檐口封边 + 可选腰环。"""
    outer = ngon_pts(cx, cy, r_eave, n_facets, phase_deg)
    inner = ngon_pts(cx, cy, r_top, n_facets, phase_deg)
    for k in range(n_facets):
        j = (k + 1) % n_facets
        corners = [(outer[k][0], outer[k][1], z_eave), (outer[j][0], outer[j][1], z_eave),
                   (inner[j][0], inner[j][1], z_top), (inner[k][0], inner[k][1], z_top)]
        ob = quad_roof_mesh("%s_%s_f%d" % (b.prefix, name, k), corners, thick, b.m(mat), bottom=bottom)
        b.add(ob, "%s_f%d" % (name, k))
        if rib_mat:
            b.beam("%s_rib_%d" % (name, k),
                   (outer[k][0], outer[k][1], z_eave + 0.035),
                   (inner[k][0], inner[k][1], z_top + 0.035), rib_w, rib_t, rib_mat, up="Z")
    if eave_band:
        em = eave_mat or rib_mat
        zc = z_eave - eave_t * 0.45
        for k in range(n_facets):
            j = (k + 1) % n_facets
            b.beam("%s_eave_%d" % (name, k), (outer[k][0], outer[k][1], zc),
                   (outer[j][0], outer[j][1], zc), eave_w, eave_t, em, up="Z")
    if mid_band_frac is not None:
        f = float(mid_band_frac)
        mr = r_eave + (r_top - r_eave) * f
        mz = z_eave + (z_top - z_eave) * f + mid_t * 0.20
        mids = ngon_pts(cx, cy, mr, n_facets, phase_deg)
        for k in range(n_facets):
            j = (k + 1) % n_facets
            b.beam("%s_mid_%d" % (name, k), (mids[k][0], mids[k][1], mz),
                   (mids[j][0], mids[j][1], mz), mid_w, mid_t, mid_mat or rib_mat, up="Z")
    return outer, inner


def _face_prism(name, cx, cy, normal_angle_rad, profile_uz, thick, offset, mat):
    """竖直 n 边形墙面上的一块有厚度异形板。profile_uz=[(切向u, 世界z)]；offset=沿外法线离中心距离。"""
    n = Vector((math.cos(normal_angle_rad), math.sin(normal_angle_rad), 0.0))
    t = Vector((-math.sin(normal_angle_rad), math.cos(normal_angle_rad), 0.0))
    base = Vector((cx, cy, 0.0)) + n * offset
    m = len(profile_uz)
    front = [tuple(base + n * (thick * 0.5) + t * u + Vector((0.0, 0.0, z))) for u, z in profile_uz]
    back = [tuple(base - n * (thick * 0.5) + t * u + Vector((0.0, 0.0, z))) for u, z in profile_uz]
    verts = front + back
    faces = [tuple(range(m)), tuple(reversed(range(m, 2 * m)))]
    for i in range(m):
        j = (i + 1) % m
        faces.append((i, j, m + j, m + i))
    return _mesh_obj_world(name, verts, faces, mat, recalc=True)


def build_ngon_lancet(b, name, cx, cy, apothem, face_deg, z_base, width, height, glass_mat,
                      frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.46,
                      mullion=True, sill=True):
    """正 n 边形某一张平面上的尖拱彩窗：深色尖洞 + 内嵌自发光玻璃 + 可选石中梃/窗台。"""
    a = math.radians(face_deg)
    n = Vector((math.cos(a), math.sin(a), 0.0))
    t = Vector((-math.sin(a), math.cos(a), 0.0))
    outer_off = apothem + wall_thick * 0.5
    w = width
    h = height
    rec = [(-w * 0.5, z_base), (w * 0.5, z_base), (w * 0.5, z_base + h * 0.68),
           (0.0, z_base + h), (-w * 0.5, z_base + h * 0.68)]
    gl = [(-w * 0.29, z_base + 0.07), (w * 0.29, z_base + 0.07), (w * 0.29, z_base + h * 0.64),
          (0.0, z_base + h * 0.88), (-w * 0.29, z_base + h * 0.64)]
    ob1 = _face_prism("%s_%s_recess" % (b.prefix, name), cx, cy, a, rec, 0.10, outer_off + 0.005, b.m(recess_mat))
    b.add(ob1, name + "_recess")
    ob2 = _face_prism("%s_%s_glass" % (b.prefix, name), cx, cy, a, gl, 0.045, outer_off + 0.070, b.m(glass_mat))
    b.add(ob2, name + "_glass")
    if sill:
        p_mid = Vector((cx, cy, 0.0)) + n * (outer_off + 0.045) + Vector((0.0, 0.0, z_base - 0.055))
        p0 = p_mid - t * (w * 0.5 + 0.14)
        p1 = p_mid + t * (w * 0.5 + 0.14)
        b.beam(name + "_sill", tuple(p0), tuple(p1), 0.22, 0.13, frame_mat, up="Z")
    if mullion:
        c_m = Vector((cx, cy, 0.0)) + n * (outer_off + 0.085) + Vector((0.0, 0.0, z_base + h * 0.48))
        b.beam(name + "_mullion", tuple(c_m - Vector((0, 0, h * 0.48))), tuple(c_m + Vector((0, 0, h * 0.48))),
               0.060, 0.060, frame_mat, up="X")


def build_static_stabled_horse_r1(b, name, origin, yaw_deg, scale=1.0,
                               coat="horse_coat", dark="horse_dark", blanket="team",
                               trim="team_trim", tack="leather", iron_mat="iron"):
    """R1 旧版静态马（保留为参考实现；R2 起由下方新版覆盖）。"""
    s = float(scale)
    T = (Matrix.Translation(Vector(origin)) @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Diagonal((s, s, s, 1.0)))

    def W(p):
        return T @ Vector(p)

    def hbox(lname, c, size, mat, rot=None):
        vv = []
        sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        loc = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
               (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
        if rot:
            from mathutils import Euler
            rm = Euler(rot, "XYZ").to_matrix()
            loc = [rm @ Vector(p) for p in loc]
        for p in loc:
            vv.append(tuple(T @ (Vector(p) + Vector(c))))
        ff = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        ob = _mesh_obj_world("%s_%s_%s" % (b.prefix, name, lname), vv, ff, b.m(mat), recalc=True)
        return b.add(ob, "%s_%s" % (name, lname))

    def hbeam(lname, p0, p1, w, t, mat, up="Z"):
        return b.beam("%s_%s" % (name, lname), tuple(W(p0)), tuple(W(p1)), w * s, t * s, mat, up=up)

    def htaper(lname, p0, p1, w0, w1, t0, t1, mat, up="Z"):
        return b.taper("%s_%s" % (name, lname), tuple(W(p0)), tuple(W(p1)), w0 * s, w1 * s,
                       t0 * s, t1 * s, mat, up=up)

    # ---- 躯干：沿 Y 的 5 环 8 边桶身 ----
    def body_ring(y, zc, hw, hh):
        out = []
        for ang in (90, 45, 0, -45, -90, -135, 180, 135):
            a = math.radians(ang)
            out.append((hw * math.cos(a), y, zc + hh * math.sin(a)))
        return out

    body = [body_ring(-0.92, 1.30, 0.24, 0.24), body_ring(-0.64, 1.29, 0.33, 0.34),
            body_ring(-0.10, 1.24, 0.315, 0.31), body_ring(0.44, 1.27, 0.32, 0.34),
            body_ring(0.82, 1.31, 0.245, 0.27)]
    ob = _loft_rings("%s_%s_body" % (b.prefix, name), body, b.m(coat), xform=T)
    b.add(ob, name + "_body")

    # ---- 颈：4 环 6 边 ----
    neck_axis = Vector((0.0, 0.52, 0.85)).normalized()
    side = Vector((1.0, 0.0, 0.0))
    sec = neck_axis.cross(side)  # 前下方向
    def tube_ring(center, axis, hw, ht, n=6, phase=0.0):
        side_l = Vector((1.0, 0.0, 0.0))
        sec_l = axis.cross(side_l)
        if sec_l.length < 1e-6:
            sec_l = Vector((0.0, 0.0, 1.0))
        sec_l.normalize()
        out = []
        for k in range(n):
            a = phase + TAU * k / n
            out.append(Vector(center) + side_l * (hw * math.cos(a)) + sec_l * (ht * math.sin(a)))
        return out
    neck_axis = Vector((0.0, 0.50, 0.87)).normalized()
    neck = [tube_ring((0.0, 0.66, 1.39), neck_axis, 0.225, 0.29),
            tube_ring((0.0, 0.80, 1.61), neck_axis, 0.185, 0.245),
            tube_ring((0.0, 0.94, 1.83), neck_axis, 0.145, 0.195),
            tube_ring((0.0, 1.04, 1.98), neck_axis, 0.115, 0.16)]
    ob = _loft_rings("%s_%s_neck" % (b.prefix, name), neck, b.m(coat), xform=T)
    b.add(ob, name + "_neck")

    # ---- 头：4 环 6 边 + 下颌 + 口鼻深色块 ----
    head_axis = Vector((0.0, 0.76, -0.65)).normalized()
    head = [tube_ring((0.0, 1.07, 1.98), head_axis, 0.135, 0.165),
            tube_ring((0.0, 1.19, 1.89), head_axis, 0.160, 0.145),
            tube_ring((0.0, 1.34, 1.77), head_axis, 0.128, 0.115),
            tube_ring((0.0, 1.47, 1.64), head_axis, 0.095, 0.082)]
    ob = _loft_rings("%s_%s_head" % (b.prefix, name), head, b.m(coat), xform=T)
    b.add(ob, name + "_head")
    # 颊 / 下颌体量
    htaper(name + "_jaw", (0.0, 1.10, 1.80), (0.0, 1.35, 1.71), 0.25, 0.15, 0.20, 0.11, coat)
    # 深色口鼻
    hbox(name + "_muzzle", (0.0, 1.495, 1.615), (0.185, 0.10, 0.135), dark, rot=(math.radians(-38), 0, 0))
    # 双眼 / 鼻孔
    for sx in (-1, 1):
        hbox(name + "_eye_%d" % (sx + 1), (sx * 0.146, 1.175, 1.925), (0.035, 0.055, 0.05), "void")
        hbox(name + "_brow_%d" % (sx + 1), (sx * 0.140, 1.185, 1.965), (0.040, 0.085, 0.035), dark,
             rot=(math.radians(-20), 0, 0))
        hbox(name + "_nostril_%d" % (sx + 1), (sx * 0.056, 1.492, 1.642), (0.034, 0.045, 0.032), "void")
    # 额白（马脸识别条）
    hbox(name + "_blaze", (0.0, 1.26, 1.915), (0.050, 0.30, 0.034), "target_ivory",
         rot=(math.radians(-38), 0, 0))
    # 双耳（锥形方料）
    for sx in (-1, 1):
        htaper(name + "_ear_%d" % (sx + 1), (sx * 0.078, 1.045, 2.045),
               (sx * 0.105, 1.005, 2.255), 0.095, 0.020, 0.080, 0.020, coat)

    # ---- 鬃毛：5 片深色楔形披在近侧颈脊 ----
    mane_centers = ((0.58, 1.69), (0.70, 1.85), (0.82, 1.99), (0.93, 2.10), (1.03, 2.16))
    for i, (my, mz) in enumerate(mane_centers):
        prof = [(-0.075, 0.035), (0.075, 0.020), (0.070, -0.140), (-0.015, -0.090), (-0.085, -0.045)]
        ob = b.extrude("%s_mane_%d" % (name, i), prof, "X", 0.105, (my, mz),
                       "horse_dark", offset=0.0)
        # extrude 是局部坐标：把对象整体变换到 T（缩放只吃一次）
        ob.matrix_world = T @ ob.matrix_world
    # 额发
    hbox(name + "_forelock", (0.025, 1.035, 2.09), (0.10, 0.13, 0.18), dark,
         rot=(math.radians(25), math.radians(-12), 0))

    # ---- 尾：5 环菱形截面向下收尖 ----
    tail = []
    tail_def = [(-0.90, 1.50, 0.075, 0.075), (-1.035, 1.36, 0.085, 0.090), (-1.08, 1.08, 0.105, 0.095),
                (-1.06, 0.78, 0.135, 0.085), (-1.00, 0.48, 0.035, 0.035)]
    for tx, tz, hw, hd in tail_def:
        # 沿尾曲线给 y：上段后翘，下段略回
        yy = -0.92 if tz > 1.45 else (-1.12 if tz > 1.25 else -1.18 + (1.08 - tz) * 0.18)
        tail.append([(tx + hw, yy, tz), (tx, yy + hd, tz), (tx - hw, yy, tz), (tx, yy - hd, tz)])
    ob = _loft_rings("%s_%s_tail" % (b.prefix, name), tail, b.m(dark), xform=T)
    b.add(ob, name + "_tail")

    # ---- 四肢：上段 / 下段（深色袜）/ 蹄，错步站立 ----
    legs = [
        # (x, shoulder y,z, knee y,z, fetlock y,z, hoof y, hind?)
        (-0.215, 0.50, 1.12, 0.52, 0.63, 0.53, 0.19, 0.54, False),
        (0.225, 0.54, 1.12, 0.59, 0.63, 0.61, 0.19, 0.63, False),
        (-0.245, -0.58, 1.16, -0.82, 0.60, -0.75, 0.19, -0.74, True),
        (0.245, -0.56, 1.16, -0.69, 0.60, -0.62, 0.19, -0.61, True),
    ]
    for li, (lx, sy, sz, ky, kz, fy, fz, hoof_y, hind) in enumerate(legs):
        top_y = sy
        if hind:
            htaper(name + "_leg_up_%d" % li, (lx, sy, sz), (lx, ky, kz), 0.26, 0.14, 0.38, 0.16, coat)
            hbox(name + "_hock_%d" % li, (lx, ky, kz), (0.145, 0.18, 0.17), coat)
        else:
            htaper(name + "_leg_up_%d" % li, (lx, sy, sz), (lx, ky, kz), 0.22, 0.135, 0.30, 0.145, coat)
            hbox(name + "_knee_%d" % li, (lx, ky, kz), (0.14, 0.15, 0.15), coat)
        # 掌骨（深色袜）
        htaper(name + "_cannon_%d" % li, (lx, ky, kz - 0.03), (lx, fy, fz + 0.10), 0.105, 0.090,
               0.115, 0.098, dark)
        hbox(name + "_fetlock_%d" % li, (lx, fy, fz + 0.06), (0.125, 0.135, 0.13), dark)
        # 蹄（上窄下宽）
        htaper(name + "_hoof_%d" % li, (lx, fy, fz - 0.02), (lx, hoof_y, 0.0), 0.12, 0.155,
               0.13, 0.165, "iron")

    # ---- 鞍毯（蓝 + 金边 + 圆形纹章）----
    hbox(name + "_blanket_top", (0.0, 0.02, 1.600), (0.70, 0.64, 0.055), blanket)
    for sx in (-1, 1):
        hbox(name + "_blanket_side_%d" % (sx + 1), (sx * 0.338, 0.02, 1.375), (0.058, 0.64, 0.46), blanket)
        hbox(name + "_blanket_hem_%d" % (sx + 1), (sx * 0.362, 0.02, 1.168), (0.040, 0.66, 0.070), trim)
        for sy in (-1, 1):
            hbox(name + "_blanket_edge_%d_%d" % (sx + 1, sy + 1),
                 (sx * 0.362, 0.02 + sy * 0.315, 1.375), (0.040, 0.060, 0.46), trim)
        # 鞍毯侧面金圆徽（朝 ±X）
        c_w = W((sx * 0.372, 0.02, 1.40))
        b.disc("%s_blanket_roundel_%d" % (name, sx + 1), tuple(c_w), 0.125 * s, 0.035 * s, 8, trim,
               tilt=0.0, yaw=(yaw_deg - 90.0 if sx > 0 else yaw_deg + 90.0))
    # 毯前胸带（蓝金小垂边）
    hbox(name + "_blanket_breast", (0.0, 0.56, 1.49), (0.36, 0.05, 0.20), blanket,
         rot=(math.radians(22), 0, 0))
    hbox(name + "_blanket_breast_trim", (0.0, 0.585, 1.405), (0.38, 0.045, 0.045), trim,
         rot=(math.radians(22), 0, 0))

    # ---- 皮革鞍座 / 鞍裙 / 肚带 / 马镫 ----
    hbox(name + "_saddle_seat", (0.0, 0.01, 1.70), (0.44, 0.56, 0.09), tack)
    hbox(name + "_saddle_pommel", (0.0, 0.255, 1.79), (0.40, 0.10, 0.19), tack, rot=(math.radians(-12), 0, 0))
    hbox(name + "_saddle_cantle", (0.0, -0.255, 1.80), (0.44, 0.11, 0.22), tack, rot=(math.radians(12), 0, 0))
    hbox(name + "_saddle_pommel_tip", (0.0, 0.275, 1.875), (0.24, 0.055, 0.05), "gold")
    hbox(name + "_saddle_cantle_tip", (0.0, -0.28, 1.915), (0.28, 0.06, 0.05), "gold")
    for sx in (-1, 1):
        hbox(name + "_saddle_skirt_%d" % (sx + 1), (sx * 0.372, 0.02, 1.455), (0.050, 0.38, 0.34), tack)
        hbox(name + "_saddle_skirt_trim_%d" % (sx + 1), (sx * 0.398, 0.02, 1.30), (0.028, 0.39, 0.055), trim)
        # 镫带 + 铁镫
        hbeam(name + "_stirrup_strap_%d" % (sx + 1), (sx * 0.392, 0.10, 1.50), (sx * 0.405, 0.10, 1.04),
              0.045, 0.036, tack)
        hbox(name + "_stirrup_%d" % (sx + 1), (sx * 0.405, 0.10, 0.99), (0.12, 0.065, 0.15), iron_mat)
        hbox(name + "_stirrup_tread_%d" % (sx + 1), (sx * 0.405, 0.10, 0.945), (0.16, 0.10, 0.035), iron_mat)
        # 肚带侧段
        hbox(name + "_girth_side_%d" % (sx + 1), (sx * 0.326, 0.10, 1.28), (0.055, 0.085, 0.52), dark)
    hbox(name + "_girth_belly", (0.0, 0.10, 0.975), (0.66, 0.085, 0.055), dark)

    # ---- 笼头 / 鼻带 / 额带 / 缰绳 / 胸带 ----
    for sx in (-1, 1):
        hbeam(name + "_cheek_%d" % (sx + 1), (sx * 0.132, 1.075, 1.985), (sx * 0.108, 1.405, 1.675),
              0.040, 0.028, tack)
        hbox(name + "_noseband_%d" % (sx + 1), (sx * 0.108, 1.395, 1.675), (0.030, 0.075, 0.115), tack,
             rot=(math.radians(-38), 0, 0))
        # 缰绳两段（从口衔回到鞍桥，略微下垂）
        hbeam(name + "_rein_a_%d" % (sx + 1), (sx * 0.108, 1.425, 1.665), (sx * 0.205, 0.88, 1.54),
              0.032, 0.024, tack)
        hbeam(name + "_rein_b_%d" % (sx + 1), (sx * 0.205, 0.88, 1.54), (sx * 0.205, 0.36, 1.68),
              0.032, 0.024, tack)
        # 胸带
        hbeam(name + "_breast_%d" % (sx + 1), (sx * 0.305, 0.52, 1.48), (0.0, 0.86, 1.39),
              0.075, 0.045, tack)
    hbox(name + "_noseband_top", (0.0, 1.395, 1.735), (0.22, 0.075, 0.032), tack,
         rot=(math.radians(-38), 0, 0))
    hbox(name + "_browband", (0.0, 1.095, 2.055), (0.295, 0.055, 0.055), tack)
    c_chest = W((0.0, 0.865, 1.39))
    b.disc("%s_chest_medallion" % name, tuple(c_chest), 0.105 * s, 0.045 * s, 8, trim,
           tilt=0.0, yaw=yaw_deg)
    return {"origin": origin, "yaw_deg": yaw_deg, "scale": scale}


def build_static_stabled_horse(b, name, origin, yaw_deg, scale=1.0,
                               coat="horse_coat", dark="horse_dark", blanket="team",
                               trim="team_trim", tack="leather", iron_mat="iron",
                               pose="stand", kit="full", partial=False, mane_mat=None):
    """R2 静态战马（约 600–900 tri，按 kit 增减）：八边桶身 + 六边颈/头 + 落蹄四腿 + 鬃尾。

    参数
    ----
    pose : "stand"（昂首警戒）｜"feed"（伸颈低头到槽口，口鼻落在本地 z≈0.84 m）
    kit  : "full"（鞍 + 蓝金鞍毯 + 笼头缰绳）｜"blanket"（仅鞍毯 + 笼头）｜"halter"（仅笼头）
    partial : True = 仅保留躯干 / 颈 / 头 / 鬃，无腿无尾；仅供永久隔栏遮住下半身的第三匹马使用。
    局部 +Y 为马头，地面 z=0；origin 必须是落蹄地面点。尾根接在臀后正中（修正 R1 偏左悬尾）。
    """
    s = float(scale)
    T = (Matrix.Translation(Vector(origin)) @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Diagonal((s, s, s, 1.0)))
    mane_m = mane_mat or dark

    def W(p):
        return T @ Vector(p)

    def hbox(lname, c, size, mat, rot=None):
        sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        loc = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
               (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
        if rot:
            from mathutils import Euler
            rm = Euler(rot, "XYZ").to_matrix()
            loc = [rm @ Vector(p) for p in loc]
        vv = [tuple(T @ (Vector(p) + Vector(c))) for p in loc]
        ff = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        ob = _mesh_obj_world("%s_%s_%s" % (b.prefix, name, lname), vv, ff, b.m(mat), recalc=True)
        return b.add(ob, "%s_%s" % (name, lname))

    def _auto_up(p0, p1):
        d = Vector(p1) - Vector(p0)
        return "X" if d.length > 1e-9 and abs(d.normalized().z) > 0.82 else "Z"

    def hbeam(lname, p0, p1, w, t, mat, up=None):
        return b.beam("%s_%s" % (name, lname), tuple(W(p0)), tuple(W(p1)), w * s, t * s, mat,
                      up=up or _auto_up(p0, p1))

    def htaper(lname, p0, p1, w0, w1, t0, t1, mat, up=None):
        return b.taper("%s_%s" % (name, lname), tuple(W(p0)), tuple(W(p1)), w0 * s, w1 * s,
                       t0 * s, t1 * s, mat, up=up or _auto_up(p0, p1))

    def hloft(lname, rings, mat):
        ob = _loft_rings("%s_%s_%s" % (b.prefix, name, lname), rings, b.m(mat), xform=T)
        return b.add(ob, "%s_%s" % (name, lname))

    # ---------------- 躯干：6 环 8 边桶身 ----------------
    def body_ring(y, zc, hw, hh):
        out = []
        for ang in (90, 45, 0, -45, -90, -135, 180, 135):
            a = math.radians(ang)
            out.append((hw * math.cos(a), y, zc + hh * math.sin(a)))
        return out

    body = [body_ring(-0.94, 1.28, 0.21, 0.23), body_ring(-0.68, 1.29, 0.30, 0.33),
            body_ring(-0.25, 1.255, 0.335, 0.335), body_ring(0.24, 1.27, 0.33, 0.35),
            body_ring(0.64, 1.31, 0.27, 0.305), body_ring(0.87, 1.335, 0.195, 0.245)]
    hloft("body", body, coat)

    # ---------------- 颈 / 头路径 ----------------
    if pose == "feed":
        neck_c = [(0.0, 0.63, 1.385), (0.0, 0.92, 1.29), (0.0, 1.20, 1.165), (0.0, 1.45, 1.055)]
        neck_hw = [0.23, 0.20, 0.155, 0.125]
        neck_ht = [0.285, 0.245, 0.19, 0.15]
        head_c = [(0.0, 1.49, 1.04), (0.0, 1.61, 0.99), (0.0, 1.78, 0.905), (0.0, 1.94, 0.83)]
        head_hw = [0.135, 0.16, 0.128, 0.092]
        head_ht = [0.155, 0.145, 0.112, 0.078]
    else:
        neck_c = [(0.0, 0.63, 1.385), (0.0, 0.78, 1.60), (0.0, 0.915, 1.82), (0.0, 1.005, 1.995)]
        neck_hw = [0.23, 0.195, 0.158, 0.122]
        neck_ht = [0.285, 0.245, 0.20, 0.155]
        head_c = [(0.0, 1.05, 2.015), (0.0, 1.175, 1.935), (0.0, 1.335, 1.80), (0.0, 1.485, 1.675)]
        head_hw = [0.135, 0.16, 0.128, 0.092]
        head_ht = [0.158, 0.148, 0.112, 0.08]

    def ring_along(center, axis, hw, ht, n=6, phase=0.0):
        ax = Vector(axis).normalized()
        side = Vector((1.0, 0.0, 0.0))
        sec = ax.cross(side)
        if sec.length < 1e-6:
            sec = Vector((0.0, 0.0, 1.0))
        sec.normalize()
        out = []
        for k in range(n):
            a = phase + TAU * k / n
            out.append(Vector(center) + side * (hw * math.cos(a)) + sec * (ht * math.sin(a)))
        return out

    def chain_rings(centers, hws, hts, n=6):
        rings = []
        for i, c in enumerate(centers):
            if i == 0:
                ax = Vector(centers[1]) - Vector(c)
            elif i == len(centers) - 1:
                ax = Vector(c) - Vector(centers[i - 1])
            else:
                ax = Vector(centers[i + 1]) - Vector(centers[i - 1])
            rings.append(ring_along(c, ax, hws[i], hts[i], n))
        return rings

    hloft("neck", chain_rings(neck_c, neck_hw, neck_ht), coat)
    hloft("head", chain_rings(head_c, head_hw, head_ht), coat)

    # 深色口鼻（沿头轴的最后一段收口）
    hd = (Vector(head_c[-1]) - Vector(head_c[-2])).normalized()
    htaper("muzzle", tuple(Vector(head_c[-1]) - hd * 0.085), tuple(Vector(head_c[-1]) + hd * 0.055),
           0.185, 0.150, 0.14, 0.105, dark)

    # 头部上法线（用于额白 / 额发）
    def up_n(centers, i):
        a = Vector(centers[max(0, i - 1)])
        b = Vector(centers[min(len(centers) - 1, i + 1)])
        d = (b - a).normalized()
        n = Vector((0.0, -d.z, d.y))
        if n.length < 1e-6:
            n = Vector((0.0, 0.0, 1.0))
        n.normalize()
        if n.z < 0:
            n = -n
        return n

    # 额白（马脸识别条）：头环 1 → 头环 3 顶部
    hu1, hu2 = up_n(head_c, 1), up_n(head_c, 3)
    p_b1 = Vector(head_c[1]) + hu1 * (head_ht[1] + 0.010)
    p_b2 = Vector(head_c[3]) + hu2 * (head_ht[3] + 0.010)
    hbeam("blaze", tuple(p_b1), tuple(p_b2), 0.060, 0.032, "target_ivory", up="Z")

    # 眼 / 鼻孔
    for sx in (-1, 1):
        he = Vector(head_c[1]) + Vector((sx * (head_hw[1] * 0.97), 0.0, 0.045))
        hbox("eye_%d" % (sx + 1), tuple(he), (0.038, 0.072, 0.058), "void")

    # 耳（锥形方料，姿势决定后掠角）
    poll = Vector(head_c[0])
    for sx in (-1, 1):
        if pose == "feed":
            base = poll + Vector((sx * 0.075, -0.015, 0.085))
            tip = base + Vector((sx * 0.050, -0.12, 0.17))
        else:
            base = poll + Vector((sx * 0.075, -0.005, 0.085))
            tip = base + Vector((sx * 0.050, -0.055, 0.245))
        htaper("ear_%d" % (sx + 1), tuple(base), tuple(tip), 0.082, 0.020, 0.075, 0.020, coat)

    # ---------------- 鬃毛：沿颈脊的 4 段深色楔条 + 额发 ----------------
    for i in range(len(neck_c) - 1):
        c0, c1 = Vector(neck_c[i]), Vector(neck_c[i + 1])
        d = (c1 - c0).normalized()
        n = Vector((0.0, -d.z, d.y))
        if n.z < 0:
            n = -n
        p0 = c0 + n * (neck_ht[i] + 0.028) + Vector((0.0, -0.018, 0.0))
        p1 = c1 + n * (neck_ht[i + 1] + 0.028) + Vector((0.0, -0.018, 0.0))
        htaper("mane_%d" % i, tuple(p0), tuple(p1), 0.105, 0.085, 0.125, 0.085, mane_m)
    # ---------------- 尾（臀后正中）与四肢 ----------------
    if not partial:
        tail_def = [(0.0, -0.93, 1.44, 0.070, 0.065), (0.0, -1.10, 1.30, 0.085, 0.075),
                    (0.0, -1.17, 1.06, 0.105, 0.080), (0.0, -1.13, 0.80, 0.120, 0.080),
                    (0.0, -1.03, 0.53, 0.040, 0.040)]
        rings = [[(x + hw, y, z), (x, y + hd, z), (x - hw, y, z), (x, y - hd, z)]
                 for x, y, z, hw, hd in tail_def]
        hloft("tail", rings, mane_m)

        legs = [
            # (x, shoulder y,z, knee y,z, fetlock y, hoof z, hind)
            (0.212, 0.52, 1.13, 0.55, 0.64, 0.57, 0.0, False),
            (-0.212, 0.47, 1.13, 0.48, 0.64, 0.50, 0.0, False),
            (0.238, -0.62, 1.17, -0.84, 0.62, -0.77, 0.0, True),
            (-0.238, -0.58, 1.17, -0.72, 0.62, -0.65, 0.0, True),
        ]
        for li, (lx, sy, sz, ky, kz, fy, hz, hind) in enumerate(legs):
            if hind:
                htaper("leg_up_%d" % li, (lx, sy, sz), (lx, ky, kz), 0.27, 0.145, 0.40, 0.17, coat)
                hbox("hock_%d" % li, (lx, ky, kz), (0.150, 0.185, 0.175), coat)
            else:
                htaper("leg_up_%d" % li, (lx, sy, sz), (lx, ky, kz), 0.235, 0.135, 0.32, 0.15, coat)
                hbox("knee_%d" % li, (lx, ky, kz), (0.145, 0.155, 0.155), coat)
            htaper("cannon_%d" % li, (lx, ky, kz - 0.025), (lx, fy, 0.205), 0.108, 0.09, 0.122, 0.098, dark)
            hbox("fetlock_%d" % li, (lx, fy, 0.195), (0.130, 0.145, 0.135), dark)
            htaper("hoof_%d" % li, (lx, fy, 0.155), (lx, fy, 0.0), 0.115, 0.160, 0.125, 0.170, iron_mat)

    # ---------------- 马具：按 kit 分级 ----------------
    kit = None if partial else (kit or "full")
    bridle_mat = tack
    if kit in ("full", "blanket", "halter"):
        # 笼头：鼻带（左右侧带 + 顶带）+ 颊带
        hc2 = Vector(head_c[2])
        u2 = up_n(head_c, 2)
        hbeam("noseband_top", tuple(hc2 - Vector((head_hw[2] + 0.02, 0.0, 0.0)) + u2 * (head_ht[2] + 0.012)),
              tuple(hc2 + Vector((head_hw[2] + 0.02, 0.0, 0.0)) + u2 * (head_ht[2] + 0.012)),
              0.065, 0.040, bridle_mat, up="Z")

    if kit == "full":
        # 蓝金鞍毯：顶 + 两侧 + 下摆 + 侧徽
        hbox("blanket_top", (0.0, 0.015, 1.600), (0.72, 0.66, 0.060), blanket)
        for sx in (-1, 1):
            hbox("blanket_side_%d" % (sx + 1), (sx * 0.338, 0.015, 1.365), (0.058, 0.68, 0.46), blanket)
            hbox("blanket_hem_%d" % (sx + 1), (sx * 0.364, 0.015, 1.125), (0.044, 0.72, 0.075), trim)
            hbox("blanket_roundel_%d" % (sx + 1), (sx * 0.372, 0.015, 1.40), (0.032, 0.155, 0.155), trim,
                 rot=(math.radians(45.0), 0.0, 0.0))
        # 皮革鞍：座 / 鞍桥 / 鞍尾 / 两侧鞍裙
        hbox("saddle_seat", (0.0, 0.00, 1.70), (0.46, 0.58, 0.09), tack)
        hbox("saddle_pommel", (0.0, 0.255, 1.795), (0.42, 0.10, 0.20), tack, rot=(math.radians(-12.0), 0.0, 0.0))
        hbox("saddle_cantle", (0.0, -0.255, 1.805), (0.44, 0.11, 0.22), tack, rot=(math.radians(12.0), 0.0, 0.0))
        for sx in (-1, 1):
            hbox("saddle_skirt_%d" % (sx + 1), (sx * 0.370, 0.015, 1.47), (0.046, 0.40, 0.31), tack)
        # 缰绳：口衔 → 鞍桥
        for sx in (-1, 1):
            hbeam("rein_a_%d" % (sx + 1), (sx * 0.108, 1.36, 1.82), (sx * 0.205, 0.86, 1.60),
                  0.032, 0.026, tack)
            hbeam("rein_b_%d" % (sx + 1), (sx * 0.205, 0.86, 1.60), (sx * 0.205, 0.34, 1.72),
                  0.032, 0.026, tack)
    elif kit == "blanket":
        hbox("blanket_top", (0.0, 0.015, 1.600), (0.70, 0.64, 0.055), blanket)
        for sx in (-1, 1):
            hbox("blanket_side_%d" % (sx + 1), (sx * 0.338, 0.015, 1.385), (0.052, 0.62, 0.36), blanket)
            hbox("blanket_hem_%d" % (sx + 1), (sx * 0.356, 0.015, 1.20), (0.038, 0.64, 0.060), trim)

    return {"origin": origin, "yaw_deg": yaw_deg, "scale": scale, "pose": pose, "kit": kit, "partial": partial}


def build_crossing_transept(b, name, x_left, x_right, y_front, y_back, z0, z_eave, z_ridge,
                            nave_half, z_plinth0=0.22, wall_mat="limestone",
                            plinth_mat="limestone_mid", roof_mat="roof_pale",
                            roof_edge="roof_edge", overhang=0.26, thick=0.22):
    """十字翼：中殿两侧各伸一翼，横脊沿 X 与中殿屋脊正交。"""
    cy = (y_front + y_back) * 0.5
    yw = y_front - y_back
    # 两翼墙壳（中段由中殿墙壳占据）
    shell_walls(b, name + "_wall_l", x_left, -nave_half, y_back, y_front, z0, z_eave, wall_mat)
    shell_walls(b, name + "_wall_r", nave_half, x_right, y_back, y_front, z0, z_eave, wall_mat)
    for tag, xa, xb in (("l", x_left - 0.10, -nave_half + 0.10), ("r", nave_half - 0.10, x_right + 0.10)):
        shell_walls(b, name + "_plinth_" + tag, xa, xb, y_back - 0.10, y_front + 0.10,
                    z_plinth0, z0 + 0.06, plinth_mat)
    # 两端山墙三角
    b.prism_tri_x(name + "_gable_l", x_left + 0.12, 0.24, cy, z_eave, yw, z_ridge - z_eave, wall_mat)
    b.prism_tri_x(name + "_gable_r", x_right - 0.12, 0.24, cy, z_eave, yw, z_ridge - z_eave, wall_mat)
    # 横脊双坡屋面（略低于中殿脊，相交形成十字）
    b.roof_gable_x(name + "_roof", x_left - overhang, x_right + overhang, y_front + overhang,
                   y_back - overhang, cy, z_eave, z_ridge, thick, roof_mat, bottom=False)
    b.roof_ridge(name + "_ridge", (x_left - overhang + 0.05, cy, z_ridge + 0.035),
                 (x_right + overhang - 0.05, cy, z_ridge + 0.035), w=0.25, t=0.17, mat=roof_edge)
    return {"cy": cy, "y_front": y_front, "y_back": y_back, "x_left": x_left, "x_right": x_right,
            "z_eave": z_eave, "z_ridge": z_ridge}


def build_polygonal_apse(b, name, cx, cy, radius, n_facets, z0, z_plinth0, z_eave, z_apex,
                         wall_mat="limestone", plinth_mat="limestone_mid", roof_mat="roof",
                         roof_edge="roof_edge", rib_mat="roof_edge"):
    """后殿：向后凸出的多面石墙 + 独立低屋面（扇形分面），默认朝 -Y 凸出。"""
    pts = []
    for k in range(n_facets + 1):
        a = math.pi + math.pi * k / float(n_facets)
        pts.append(Vector((cx + radius * math.cos(a), cy + radius * math.sin(a), 0.0)))
    n = len(pts)
    zmid = (z0 + z_eave) * 0.5
    for i in range(n_facets):
        p0, p1 = pts[i], pts[i + 1]
        b.beam("%s_wall_%d" % (name, i), (p0.x, p0.y, zmid), (p1.x, p1.y, zmid), 0.36,
               z_eave - z0, wall_mat)
        zp = (z_plinth0 + z0 + 0.08) * 0.5
        b.beam("%s_plinth_%d" % (name, i), (p0.x, p0.y, zp), (p1.x, p1.y, zp), 0.50,
               (z0 + 0.08) - z_plinth0, plinth_mat)
        b.beam("%s_eave_%d" % (name, i), (p0.x, p0.y, z_eave + 0.06), (p1.x, p1.y, z_eave + 0.06),
               0.24, 0.15, roof_edge)
    # 屋面：檐口环外推 0.12，收向顶点（闭合锥便于法线正确）
    zv = z_eave + 0.12
    ring = []
    for p in pts:
        d = Vector((p.x - cx, p.y - cy, 0.0))
        if d.length > 1e-6:
            d.normalize()
        q = p + d * 0.14
        ring.append(Vector((q.x, q.y, zv)))
    apex = Vector((cx, cy + 0.10, z_apex))
    verts = [tuple(p) for p in ring] + [tuple(apex)]
    faces = []
    for i in range(n_facets):
        faces.append((i, i + 1, n))
    faces.append(tuple(reversed(range(n_facets + 1))))
    ob = _mesh_obj_world("%s_%s_roof" % (b.prefix, name), verts, faces, b.m(roof_mat), recalc=True)
    b.add(ob, name + "_roof")
    for i in range(n_facets):
        j = (i + 1) % (n_facets + 1)
        p0, p1 = ring[i], ring[j]
        mid = (p0 + p1) * 0.5
        b.beam("%s_rib_%d" % (name, i), tuple(mid + Vector((0, 0, 0.02))),
               tuple(apex + Vector((0, 0, 0.02))), 0.085, 0.075, rib_mat)
    b.box("%s_finial" % name, (apex.x, apex.y, z_apex + 0.06), (0.16, 0.16, 0.16), "gold",
          rot=(math.radians(45), math.radians(45), 0.0))
    return {"pts": pts, "ring": ring, "apex": apex}


def clear_scene():
    """清空场景数据块（用于生成器入口）。"""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for blk in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.images,
                bpy.data.armatures, bpy.data.actions, bpy.data.cameras, bpy.data.lights,
                bpy.data.collections):
        for it in list(blk):
            try:
                blk.remove(it)
            except Exception:
                pass
