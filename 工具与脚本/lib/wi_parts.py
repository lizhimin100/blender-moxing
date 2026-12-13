# -*- coding: utf-8 -*-
"""wi_parts.py —— 战争原岛 低多边形零件库（几何原语 + 顶点色 + 队色分槽）。

定位
----
`wi_rig_utils` 管"骨头、材质、绑定、导出"；本模块管"长出来的东西"。
两者都跑在 Blender 内置 Python 里，互不依赖对方的内部实现，
只共享材质槽名常量（主体 / team / team_trim / 自发光）。

为什么要有它
------------
方块人这一路造型的判据只有两条：**截面是直角多边形** + **着色是平面**。
于是绝大多数零件都能用 6 个原语拼出来（盒 / 棱柱 / 锥 / 楔 / 板 / 弧带）。
手搓 bpy.ops.mesh.primitive_* 有三个老问题，这里一次性解决：
  1. `primitive_cube_add` 之后到处 `bpy.context.object` —— 一进循环就错位；
  2. 每个零件一个 object，几百个 object 让 join 变成 O(n²)；
  3. 顶点色没法按"零件"批量刷。
所以采用 **单 Builder 累积 → 一次成网格** 的模式：几何先进内存列表，
最后 `build()` 一次性产出一个带顶点色和四槽材质的网格。

坐标约定
--------
* 1 unit = 1 m，原点在占地中心，z=0 是地面。
* 建模期正面朝 **+Y**（导出 `export_yup=True` 后落到引擎 -Z）。
* 所有原语的 z 默认**居中**，需要落地时用 `Builder.on_ground()` 或自己给 z0/z1。

用法示例
--------
>>> b = Builder("demo")
>>> b.box(0.4, 0.3, 0.9, at=(0, 0, 0.45), zone="主体", color=(0.42, 0.36, 0.30))
>>> b.prism(6, 0.18, 0.9, 1.25, at=(0, 0, 0), zone="team")
>>> obj = b.build()
"""

from __future__ import annotations

import math

import bpy
import bmesh
from mathutils import Matrix, Vector

from wi_rig_utils import (CANON_MATS, MAT_MAIN, MAT_TEAM, MAT_TRIM, MAT_GLOW,
                          MAT_JELLY, SLIME_SLOTS,
                          hex_to_rgba, ensure_object_mode)

TAU = math.pi * 2.0
D2R = math.pi / 180.0

#: 默认顶点色（中性暖灰石），主体材质靠它出体积
C_STONE = (0.44, 0.41, 0.37)
C_WOOD = (0.36, 0.25, 0.16)
C_IRON = (0.30, 0.31, 0.33)
C_TEAM = (1.0, 1.0, 1.0)   # 队色件顶点色必须纯白，颜色只走材质 baseColorFactor
C_DARK = (0.16, 0.14, 0.12)


# ---------------------------------------------------------------------------
# 变换
# ---------------------------------------------------------------------------

def mat_trs(loc=(0, 0, 0), rot_deg=(0, 0, 0), scale=(1, 1, 1)) -> Matrix:
    """位移 + 欧拉角(度) + 缩放 的 4x4 矩阵。顺序：S → R → T。"""
    return (Matrix.Translation(Vector(loc))
            @ Matrix.Rotation(rot_deg[2] * D2R, 4, "Z")
            @ Matrix.Rotation(rot_deg[1] * D2R, 4, "Y")
            @ Matrix.Rotation(rot_deg[0] * D2R, 4, "X")
            @ Matrix.Diagonal(Vector(scale).to_4d()))


# ---------------------------------------------------------------------------
# 几何原语：全部返回 (verts, faces)，局部坐标，面为逆时针外法线
# ---------------------------------------------------------------------------

def p_box(sx, sy, sz, center=(0, 0, 0)):
    """素盒：8 顶点 / 6 四边形（12 tri）。"""
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    cx, cy, cz = center
    v = [(cx - hx, cy - hy, cz - hz), (cx + hx, cy - hy, cz - hz),
         (cx + hx, cy + hy, cz - hz), (cx - hx, cy + hy, cz - hz),
         (cx - hx, cy - hy, cz + hz), (cx + hx, cy - hy, cz + hz),
         (cx + hx, cy + hy, cz + hz), (cx - hx, cy + hy, cz + hz)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, f


def p_box_z(sx, sy, z0, z1, center_xy=(0, 0)):
    """按 z 区间给盒（做"落地件"最常用）。"""
    return p_box(sx, sy, z1 - z0, (center_xy[0], center_xy[1], (z0 + z1) * 0.5))


def p_prism(n, r, z0, z1, phase=0.0, r_top=None):
    """n 边棱柱 / 棱台。r_top 给值时是棱台（锥台）。"""
    r_top = r if r_top is None else r_top
    verts, faces = [], []
    for k in range(n):
        a = phase + TAU * k / n
        verts.append((math.cos(a) * r, math.sin(a) * r, z0))
    for k in range(n):
        a = phase + TAU * k / n
        verts.append((math.cos(a) * r_top, math.sin(a) * r_top, z1))
    # 侧壁
    for k in range(n):
        k2 = (k + 1) % n
        faces.append((k, k2, n + k2, n + k))
    # 底（法线朝下 → 反转）
    faces.append(tuple(range(n - 1, -1, -1)))
    # 顶
    faces.append(tuple(range(n, 2 * n)))
    return verts, faces


def p_wedge(sx, sy, z0, h, ridge_axis="Y"):
    """三角楔（单坡 / 双坡屋顶的剖面块）。

    ridge_axis="Y"：屋脊沿 Y，坡面朝 ±X。
    ridge_axis="X"：屋脊沿 X，坡面朝 ±Y。
    """
    hx, hy = sx * 0.5, sy * 0.5
    z1 = z0 + h
    if ridge_axis == "Y":
        v = [(-hx, -hy, z0), (hx, -hy, z0), (hx, hy, z0), (-hx, hy, z0),
             (0.0, -hy, z1), (0.0, hy, z1)]
        f = [(0, 3, 2, 1), (0, 1, 4), (2, 3, 5), (1, 2, 5, 4), (3, 0, 4, 5)]
    else:
        v = [(-hx, -hy, z0), (hx, -hy, z0), (hx, hy, z0), (-hx, hy, z0),
             (-hx, 0.0, z1), (hx, 0.0, z1)]
        f = [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (1, 2, 5), (3, 0, 4)]
    return v, f


def p_plate(sx, sy, z, thick=0.0):
    """薄板/地坪。thick=0 时是单面四边形（2 tri），否则是薄盒。"""
    if thick <= 0.0:
        hx, hy = sx * 0.5, sy * 0.5
        return ([(-hx, -hy, z), (hx, -hy, z), (hx, hy, z), (-hx, hy, z)],
                [(0, 1, 2, 3)])
    return p_box_z(sx, sy, z, z + thick)


def p_arc_band(r_in, r_out, z0, z1, a0_deg, a1_deg, seg=8, cap=True):
    """弧形墙带（城墙转角、圆堡护墙、拱圈都用它）。

    a0→a1 沿逆时针。seg 是象限分段数，控制弧面精细度（方块风格 seg 取 3~5）。
    """
    a0, a1 = a0_deg * D2R, a1_deg * D2R
    verts, faces = [], []
    for i in range(seg + 1):
        a = a0 + (a1 - a0) * i / seg
        ca, sa = math.cos(a), math.sin(a)
        verts.append((ca * r_in, sa * r_in, z0))
        verts.append((ca * r_out, sa * r_out, z0))
    base = len(verts)
    for i in range(seg + 1):
        a = a0 + (a1 - a0) * i / seg
        ca, sa = math.cos(a), math.sin(a)
        verts.append((ca * r_in, sa * r_in, z1))
        verts.append((ca * r_out, sa * r_out, z1))
    # 内侧壁 / 外侧壁 / 顶 / 底
    for i in range(seg):
        i0, i1 = i * 2, (i + 1) * 2
        faces.append((i0, i1, i1 + 1, i0 + 1))                       # 底
        faces.append((base + i0 + 1, base + i1 + 1, base + i1, base + i0))  # 顶
        faces.append((base + i0, base + i1, i1, i0))                 # 内壁
        faces.append((base + i0 + 1, i0 + 1, i1 + 1, base + i1 + 1))  # 外壁
    if cap:
        faces.append((0, base + 0, base + 1, 1))
        e = seg * 2
        faces.append((e, e + 1, base + e + 1, base + e))
    return verts, faces


def p_cone(n, r, z0, z1, phase=0.0):
    """正 n 角锥（尖顶）。"""
    verts = [(math.cos(phase + TAU * k / n) * r,
              math.sin(phase + TAU * k / n) * r, z0) for k in range(n)]
    verts.append((0.0, 0.0, z1))
    faces = [tuple(range(n - 1, -1, -1))]
    for k in range(n):
        faces.append((k, (k + 1) % n, n))
    return verts, faces


def p_frustum(n, r0, r1, z0, z1, phase=0.0):
    return p_prism(n, r0, z0, z1, phase=phase, r_top=r1)


def p_mercator_ladder(sx, sy, z0, h, merlon_w=0.0):
    """垛口墙：返回**箱体主体**的顶点/面一列表（垛口另用 p_box 逐块加）。

    这里只算"墙身"，垛口由调用方用 `merlons()` 铺，宽度建议取段长的 44%
    （取 56% 会跟转角件共面，项目里的老坑）。
    """
    return p_box_z(sx, sy, z0, z0 + h)


def merlons(b, length, height, depth, count, axis="X", origin=(0, 0, 0),
            zone=MAT_MAIN, color=C_STONE, pitch_ratio=0.44):
    """在一条直线上铺垛口。

    `pitch_ratio` 是**垛口宽 / 段长**。0.44 是实测安全值：
    56% 时相邻垛口在中轴共面，5.x 的 z-fighting 会直接闪成锯齿。
    """
    if count <= 0:
        return
    seg = length / count
    w = seg * pitch_ratio
    for i in range(count):
        c = -length * 0.5 + seg * (i + 0.5)
        loc = list(origin)
        if axis == "X":
            loc[0] += c
        else:
            loc[1] += c
        loc[2] += height * 0.5
        size = (w, depth, height) if axis == "X" else (depth, w, height)
        b.add(*p_box(size[0], size[1], size[2], (0, 0, 0)),
              zone=zone, color=color, matrix=Matrix.Translation(Vector(loc)))


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------

class Builder:
    """累积几何 → 一次产出带顶点色 + 四槽材质的网格。

    内部所有数据都在**世界（物体）空间**，因为每个零件进来时就已经乘完矩阵。
    这样 join 之后不会有"每个零件一套局部坐标"的错位问题。

    `slots` 默认是工程四槽（主体/team/team_trim/自发光）。
    Batch 2.3 的史莱姆改用三槽（主体/主体_透明/自发光）—— 只换槽表，
    不改任何几何逻辑，所以同一条 `add()` 路径两边都成立。
    """

    def __init__(self, name: str = "part", mats: dict = None,
                 vcol_name: str = "Col", slots=CANON_MATS):
        self.name = name
        self.vcol_name = vcol_name
        self.slots = tuple(slots)
        self._verts: list = []
        self._faces: list = []
        self._face_zone: list = []
        self._face_color: list = []
        self._face_smooth: list = []
        self._mats = mats or {}
        self._xform: Matrix = Matrix.Identity(4)
        self.notes: list = []

    # -- 变换栈 -------------------------------------------------------------
    def push(self, matrix: Matrix):
        self._xform = self._xform @ matrix
        return self

    def pop(self, matrix: Matrix):
        self._xform = self._xform @ matrix.inverted()
        return self

    def reset(self):
        self._xform = Matrix.Identity(4)
        return self

    # -- 核心 ---------------------------------------------------------------
    def add(self, verts, faces, zone: str = MAT_MAIN,
            color=None, matrix: Matrix = None, smooth: bool = False):
        """把一组局部几何塞进累积器。"""
        m = self._xform
        if matrix is not None:
            m = m @ matrix
        base = len(self._verts)
        for v in verts:
            w = m @ Vector(v)
            self._verts.append((w.x, w.y, w.z))
        col = color
        if col is None:
            col = C_TEAM if zone in (MAT_TEAM, MAT_TRIM) else C_STONE
        # ★ 胶体外壳的顶点色必须纯白：glTF 里 COLOR_0 会**无条件**乘进
        #   baseColorFactor，壳色已经在材质里给了（#3AA8E8 之类），
        #   再乘一次 0.04/0.39/0.81 就变成近黑 —— 这一条和队色件同理，只是更容易忘。
        if zone == MAT_JELLY:
            col = C_TEAM
        if isinstance(col, str):
            col = hex_to_rgba(col)[:3]
        if len(col) == 3:
            col = (col[0], col[1], col[2])
        for f in faces:
            self._faces.append(tuple(base + i for i in f))
            self._face_zone.append(zone)
            self._face_color.append(col)
            self._face_smooth.append(bool(smooth))
        return self

    # -- 便捷原语（全部走 add）---------------------------------------------
    def box(self, sx, sy, sz, at=(0, 0, 0), zone=MAT_MAIN, color=None,
            rot=(0, 0, 0)):
        return self.add(*p_box(sx, sy, sz),
                        zone=zone, color=color, matrix=mat_trs(at, rot))

    def box_z(self, sx, sy, z0, z1, center_xy=(0, 0), zone=MAT_MAIN, color=None):
        return self.add(*p_box_z(sx, sy, z0, z1, center_xy), zone=zone, color=color)

    def prism(self, n, r, z0, z1, at=(0, 0, 0), phase=0.0, r_top=None,
              zone=MAT_MAIN, color=None):
        return self.add(*p_prism(n, r, z0, z1, phase, r_top),
                        zone=zone, color=color, matrix=mat_trs(at))

    def wedge(self, sx, sy, z0, h, at=(0, 0, 0), ridge_axis="Y",
              zone=MAT_MAIN, color=None):
        return self.add(*p_wedge(sx, sy, z0, h, ridge_axis),
                        zone=zone, color=color, matrix=mat_trs(at))

    def plate(self, sx, sy, z, thick=0.0, at=(0, 0, 0), zone=MAT_MAIN, color=None):
        return self.add(*p_plate(sx, sy, z, thick),
                        zone=zone, color=color, matrix=mat_trs(at))

    def arc(self, r_in, r_out, z0, z1, a0, a1, seg=8, at=(0, 0, 0),
            zone=MAT_MAIN, color=None, cap=True):
        return self.add(*p_arc_band(r_in, r_out, z0, z1, a0, a1, seg, cap),
                        zone=zone, color=color, matrix=mat_trs(at))

    def band(self, sx, sy, z0, z1, thick=0.006, at=(0, 0, 0),
             zone=MAT_TEAM, color=None):
        """沿一个 sx×sy 截面的外圈贴一条**薄壁**色带。

        为什么不直接用 `box(sx+2t, sy+2t, h)`：实心盒的顶面会按整块面积计入
        "可见面积"，队色统计直接被撑爆（实测同一组绑带，实心盒算出来 0.278 m²，
        薄壁只有 0.097 m²，差 2.9 倍）。队色件一律走这条薄壁路径。
        """
        h = z1 - z0
        cz = (z0 + z1) * 0.5
        t = float(thick)
        # 前后两片（沿 Y 法向）
        for sy_ in (-1, 1):
            self.box(sx + 2 * t, t, h,
                     at=(at[0], at[1] + sy_ * (sy * 0.5 + t * 0.5), at[2] + cz),
                     zone=zone, color=color)
        # 左右两片（沿 X 法向），深度取 sy，避免和前后片在角上重复算面积
        for sx_ in (-1, 1):
            self.box(t, sy, h,
                     at=(at[0] + sx_ * (sx * 0.5 + t * 0.5), at[1], at[2] + cz),
                     zone=zone, color=color)
        return self

    def cone(self, n, r, z0, z1, at=(0, 0, 0), phase=0.0,
             zone=MAT_MAIN, color=None):
        return self.add(*p_cone(n, r, z0, z1, phase),
                        zone=zone, color=color, matrix=mat_trs(at))

    def mir(self, fn, **kw):
        """沿 X 镜像调用一次（左右腿/双肩）。"""
        fn(**kw)
        kw2 = dict(kw)
        at = list(kw2.get("at", (0, 0, 0)))
        at[0] = -at[0]
        kw2["at"] = tuple(at)
        rot = kw2.get("rot", None)
        if rot is not None:
            kw2["rot"] = (rot[0], -rot[1], -rot[2])
        fn(**kw2)
        return self

    # -- 出件 ---------------------------------------------------------------
    def build(self, flat: bool = True, merge_dist: float = 0.0):
        """产出网格对象。

        `merge_dist > 0` 时会做一次按距离焊接（跨零件共点焊掉）。
        默认 0：**不焊**。因为低模方块人的零件本来就是分离的体块，
        强行焊接会把不同材质的分界边缝吃掉，队色面积统计跟着不对。
        """
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self._verts, [], self._faces)
        me.update()

        # 材质槽（按实例槽表，缺的留空）
        me.materials.clear()
        for mname in self.slots:
            me.materials.append(self._mats.get(mname))
        slot_of = {n: i for i, n in enumerate(self.slots)}

        for i, poly in enumerate(me.polygons):
            zone = self._face_zone[i]
            poly.material_index = slot_of.get(zone, 0)
            poly.use_smooth = False if flat else self._face_smooth[i]

        # 顶点色（CORNER / FLOAT_COLOR，线性空间，glTF 读得懂）
        ca = me.color_attributes.new(name=self.vcol_name,
                                     type="FLOAT_COLOR", domain="CORNER")
        for i, poly in enumerate(me.polygons):
            c = self._face_color[i]
            rgba = (c[0], c[1], c[2], 1.0)
            for li in poly.loop_indices:
                ca.data[li].color = rgba

        obj = bpy.data.objects.new(self.name, me)
        bpy.context.collection.objects.link(obj)

        if merge_dist and merge_dist > 0.0:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_dist)
            bm.to_mesh(me)
            bm.free()
            me.update()

        me.validate(verbose=False)
        me.calc_loop_triangles()
        return obj

    # -- 体检 ---------------------------------------------------------------
    def stats(self) -> dict:
        tris = 0
        for f in self._faces:
            tris += max(0, len(f) - 2)
        zones = {}
        for z in self._face_zone:
            zones[z] = zones.get(z, 0) + 1
        return {"verts": len(self._verts), "faces": len(self._faces),
                "tris": tris, "faces_per_zone": zones}


# ---------------------------------------------------------------------------
# 网格侧工具
# ---------------------------------------------------------------------------

def set_all_flat(obj) -> None:
    for p in obj.data.polygons:
        p.use_smooth = False


def flip_faces(obj, indices) -> None:
    """翻转指定面（法线朝内时救场）。"""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    for i in indices:
        if 0 <= i < len(bm.faces):
            bm.faces[i].normal_flip()
    bm.to_mesh(me)
    bm.free()


def recalc_normals(obj, inside: bool = False) -> None:
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()


def tri_count(obj) -> int:
    if obj.type != "MESH":
        return 0
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def report(obj) -> str:
    return ("%s: v=%d f=%d tris=%d mats=%s"
            % (obj.name, len(obj.data.vertices), len(obj.data.polygons),
               tri_count(obj),
               [ms.material.name if ms.material else None
                for ms in obj.material_slots]))


# ---------------------------------------------------------------------------
# 自检（`python wi_parts.py` 在 Blender 里跑）
# ---------------------------------------------------------------------------

def _selftest():
    import wi_rig_utils as R
    R.clean_scene()
    mats = R.create_palette_materials()

    b = Builder("selftest", mats=mats)
    # 素盒 12 tri
    b.box(0.4, 0.3, 0.8, at=(0, 0, 0.4), color=C_STONE)
    # 六棱柱 6*2 + 2 = 14 面 → 侧 12 tri + 上下 8 tri = 20 tri
    b.prism(6, 0.16, 0.8, 1.1, zone=MAT_TEAM)
    # 楔 8 tri
    b.wedge(0.5, 0.5, 1.1, 0.25, ridge_axis="Y", color=C_WOOD)
    # 弧墙 seg=4 → 4*(4 面) + 2 帽 = 18 面
    b.arc(0.5, 0.6, 0.0, 0.3, 0, 90, seg=4, zone=MAT_TRIM)
    # 垛口
    merlons(b, 0.6, 0.12, 0.08, 3, axis="X", origin=(0, 0.4, 0.3))

    obj = b.build()
    st = b.stats()
    print("--- Builder ---")
    print(st)
    print(report(obj))

    # 期望：盒 12 + 棱柱 20 + 楔 8 + 弧 4*4+2帽=18 面→ tri = 4*2+4*2+4(内)+4(外)... 直接看实测
    assert st["tris"] > 0, "空几何"
    assert obj.data.color_attributes.get("Col") is not None, "缺顶点色"
    assert len(obj.data.materials) == 4, "材质槽数应为 4"
    assert all(not p.use_smooth for p in obj.data.polygons), "未平面着色"

    # 边界盒
    info = R.bounds_info([obj])
    print("bounds min_z=%.4f dims=%s" % (info["min_z"],
                                         [round(d, 3) for d in info["dims"]]))
    assert abs(info["min_z"]) < 0.02 or info["min_z"] > 0, "自检件不该沉到地下"

    # 队色面积
    print("team_ratio=%.1f%%" % (R.team_ratio([obj]) * 100))

    # 刚性绑定冒烟：造两根骨的骨架，绑上去，查权重
    arm_data = bpy.data.armatures.new("t_arm")
    arm = bpy.data.objects.new("t_arm", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    b1 = arm_data.edit_bones.new("root")
    b1.head = (0, 0, 0)
    b1.tail = (0, 0, 0.9)
    b2 = arm_data.edit_bones.new("top")
    b2.head = (0, 0, 0.9)
    b2.tail = (0, 0, 1.4)
    b2.parent = b1
    bpy.ops.object.mode_set(mode="OBJECT")

    R.bind_part_rigid(obj, arm, "root")
    rep = R.rigid_weight_report([obj])
    print("rigid:", rep)
    assert rep["multi"] == 0 and rep["blended"] == 0 and rep["nonunit"] == 0
    assert rep["unskinned"] == 0

    print("SELFTEST OK")


# ===========================================================================
# Batch 2.1 · 模块化零件库（人形底座 / 头盔 / 护肩 / 盾 / 兵器）
# ===========================================================================
#
# 定位：这一层只负责"长成什么样"，不碰骨骼与导出（那是 wi_rig_utils 的事）。
# 所有零件都返回 **Builder**，调用方用 `bind_part_rigid(obj, arm, 骨名)` 一块一骨，
# 所以每个函数都带一个 `bone` 键或在文档里写明该绑哪根骨。
#
# 坐标系沿用全项目约定：1 unit = 1 m，原点在占地中心，z=0 地面，**正面 +Y**。
# 左右以 Blender 为准：`L` = -X，`R` = +X（与 Donor 25 骨一致）。
#
# ---- Donor 25 骨真值（2026-12 实测 `方块人_联盟步兵.glb`，单位 m）----
#   root        0.000 → 0.674
#   hips        0.674 → 0.799
#   spine       0.807 → 0.968
#   chest       0.968 → 1.106
#   neck        1.106 → 1.187
#   head        1.187 → 1.268（头顶几何 1.755）
#   shoulder_L/R  (±0.060, 0, 1.095) → (±0.312, 0, 1.154)
#   upperarm_L/R  x=∓0.3134   z 1.043 → 0.864   y 0.007 → 0.025
#   forearm_L/R   z 0.864 → 0.687   y 0.025 → 0.081
#   hand_L/R      z 0.687 → 0.512   y 0.081 → 0.143
#   weapon_L/R    head=(±0.3134, 0.0807, 0.6868) tail=(±0.3644, 0.1001, 0.8645)
#   shield        head=(-0.3664, 0.1383, 0.9219) tail=(-0.3664, 0.1383, 0.7836)
#   thigh_L/R     x=∓0.1245   z 0.674 → 0.496
#   shin_L/R      z 0.496 → 0.115
#   foot_L/R      z 0.115 → (y 0.145, z 0.036)
#   toe_L/R       y 0.145 → 0.311
#
# 硬规矩（踩过才知道）：
#   * **不许**为了让零件"好看"去改骨节高度。刚性件一旦离开自己的骨节，
#     动画一开始就会脱节（腿和髋错开、护肩飘在空中）。高度只能靠"头顶/帽顶"调。
#   * 护肩一律绑 upperarm，不绑 chest（SPEC 硬契约）。
#   * 裙甲/披风离腿 ≥ 4 cm，靠外扩而不是靠缩小腿。

#: 骨节真值（只读，别改）
SKEL = {
    "hips_head": 0.674, "hips_tail": 0.7986,
    "spine_head": 0.8066, "spine_tail": 0.968,
    "chest_head": 0.968, "chest_tail": 1.1062,
    "neck_head": 1.1062, "neck_tail": 1.1869,
    "head_head": 1.1869, "head_tail": 1.2676,
    "shoulder_x": 0.0599, "shoulder_tip_x": 0.3118, "shoulder_tip_z": 1.1543,
    "arm_x": 0.3134,
    "arm_z": (1.0429, 0.8642, 0.6868, 0.5117),
    "leg_x": 0.1245,
    "leg_z": (0.6741, 0.4955, 0.1152),
    "foot_z": 0.0357, "foot_y": 0.1452, "toe_y": 0.3107,
    "grip": (0.3134, 0.1300, 0.6200),   # 右手握点（实测手部几何中心附近）
}

#: 12 个动作（Donor 原样继承，改名即违约）
ANIMS_12 = ("attack", "death", "guard_attack", "guard_death", "guard_hurt",
            "guard_idle", "guard_lower", "guard_raise", "guard_walk", "hurt",
            "idle", "walk")


# ---------------------------------------------------------------------------
# 新原语：倒角盒 / 棱台盒 / 圆环 / 锥面盘 / 任意轴向梁
# ---------------------------------------------------------------------------

_BEVEL_CACHE: dict = {}


def p_bevel_box(sx, sy, sz, bevel=0.010):
    """1 段倒角盒：24 顶点 / 26 面 = **44 tri**。

    为什么不用 BEVEL 修改器逐件跑：一是慢（几百个零件要几百次 depsgraph 求值），
    二是 `clamp_overlap` 在薄板上会把面吃掉、倒角宽度变得不可预期。
    这里直接解析出"切角盒"：6 个内缩面 + 12 条棱上的斜面 + 8 个角上的三角面。

    绕向**不靠手推**：切角盒是凸体，每个面的外法线必然背离中心，
    所以统一按"面形心 - 盒心"点乘面法线，负数就翻。
    （手推 12 条棱的绕向时正负号随 (j,k) 组合跳，实测出错率 100%，才改用这条。）
    """
    t = float(bevel)
    t = min(t, sx * 0.45, sy * 0.45, sz * 0.45)
    if t <= 1e-5:
        return p_box(sx, sy, sz)
    key = (round(sx, 6), round(sy, 6), round(sz, 6), round(t, 6))
    hit = _BEVEL_CACHE.get(key)
    if hit is not None:
        return hit

    a, b, c = sx * 0.5, sy * 0.5, sz * 0.5
    verts = []
    px, py, pz = {}, {}, {}     # (i,j,k) -> 顶点下标

    for i in (-1, 1):
        for j in (-1, 1):
            for k in (-1, 1):
                px[(i, j, k)] = len(verts)
                verts.append((i * a, j * (b - t), k * (c - t)))
                py[(i, j, k)] = len(verts)
                verts.append((i * (a - t), j * b, k * (c - t)))
                pz[(i, j, k)] = len(verts)
                verts.append((i * (a - t), j * (b - t), k * c))

    faces = []
    # 6 个内缩面
    for i in (-1, 1):
        faces.append(tuple(px[(i, j, k)]
                           for j, k in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
    for j in (-1, 1):
        faces.append(tuple(py[(i, j, k)]
                           for i, k in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
    for k in (-1, 1):
        faces.append(tuple(pz[(i, j, k)]
                           for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
    # 12 条棱上的斜面：沿 X 的棱用 py/pz 两端点，沿 Y 用 px/pz，沿 Z 用 px/py
    for j in (-1, 1):
        for k in (-1, 1):
            faces.append((py[(-1, j, k)], py[(1, j, k)],
                          pz[(1, j, k)], pz[(-1, j, k)]))
    for i in (-1, 1):
        for k in (-1, 1):
            faces.append((px[(i, -1, k)], px[(i, 1, k)],
                          pz[(i, 1, k)], pz[(i, -1, k)]))
    for i in (-1, 1):
        for j in (-1, 1):
            faces.append((px[(i, j, -1)], px[(i, j, 1)],
                          py[(i, j, 1)], py[(i, j, -1)]))
    # 8 个角上的三角面
    for i in (-1, 1):
        for j in (-1, 1):
            for k in (-1, 1):
                faces.append((px[(i, j, k)], py[(i, j, k)], pz[(i, j, k)]))

    # 统一朝外：凸体，面形心点乘面法线为负就翻
    fixed = []
    for f in faces:
        n = Vector((0.0, 0.0, 0.0))
        cen = Vector((0.0, 0.0, 0.0))
        for idx_v in f:
            cen += Vector(verts[idx_v])
        cen /= float(len(f))
        for ii in range(len(f)):
            v0 = Vector(verts[f[ii]])
            v1 = Vector(verts[f[(ii + 1) % len(f)]])
            n += v0.cross(v1)
        if n.dot(cen) < 0.0:
            f = tuple(reversed(f))
        fixed.append(f)

    _BEVEL_CACHE[key] = (verts, fixed)
    return verts, fixed


def p_taper_box(sx0, sy0, sx1, sy1, z0, z1):
    """棱台盒（上下两个不同截面的矩形柱）：8 顶点 / 12 tri。

    躯干、裙摆、护腿这种"上窄下宽"全靠它，比缩放盒安全（不产生非均匀缩放的法线问题）。
    """
    a0, b0, a1, b1 = sx0 * 0.5, sy0 * 0.5, sx1 * 0.5, sy1 * 0.5
    v = [(-a0, -b0, z0), (a0, -b0, z0), (a0, b0, z0), (-a0, b0, z0),
         (-a1, -b1, z1), (a1, -b1, z1), (a1, b1, z1), (-a1, b1, z1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, f


def p_ngon_ring(n, r_in, r_out, z0, z1, phase=0.0):
    """闭合圆环（帽箍、盾缘、腰带箍）：4n 顶点 / 4n 四边面 = **8n tri**。

    比"实心棱柱挖洞"便宜，也比四个贴片盒更贴合八边形截面。
    """
    verts, faces = [], []
    for k in range(n):
        a = phase + TAU * k / n
        ca, sa = math.cos(a), math.sin(a)
        verts += [(ca * r_in, sa * r_in, z0), (ca * r_out, sa * r_out, z0)]
    base = n * 2
    for k in range(n):
        a = phase + TAU * k / n
        ca, sa = math.cos(a), math.sin(a)
        verts += [(ca * r_in, sa * r_in, z1), (ca * r_out, sa * r_out, z1)]
    for k in range(n):
        k1 = (k + 1) % n
        ib, ob = k * 2, k * 2 + 1
        ib1, ob1 = k1 * 2, k1 * 2 + 1
        it, ot = base + ib, base + ob
        it1, ot1 = base + ib1, base + ob1
        faces.append((ob, ob1, ot1, ot))     # 外壁
        faces.append((ib, it, it1, ib1))     # 内壁（朝内）
        faces.append((it, ot, ot1, it1))     # 顶
        faces.append((ib, ib1, ob1, ob))     # 底
    return verts, faces


def p_blade(sx, sy, z0, edge_len, tip_h, belly=0.72):
    """菱形刃（长矛头/箭头）：根环 → 最宽环 → 收尖。**14 tri**。

    sx/sy 是最宽处的宽/厚；belly 是根部相对最宽处的比例（<1 才有"刃身收腰"）。
    截面是菱形（4 点），符合方块人"截面 4 点"的判据。
    """
    hx, hy = sx * 0.5, sy * 0.5
    z1 = z0 + edge_len
    z2 = z1 + tip_h
    bx, by = hx * belly, hy * belly
    v = [(-bx, 0.0, z0), (0.0, -by, z0), (bx, 0.0, z0), (0.0, by, z0),
         (-hx, 0.0, z1), (0.0, -hy, z1), (hx, 0.0, z1), (0.0, hy, z1),
         (0.0, 0.0, z2)]
    f = [(0, 3, 2, 1),
         (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
         (4, 5, 8), (5, 6, 8), (6, 7, 8), (7, 4, 8)]
    return v, f


def p_flag_local(thick, height, depth, drop=0.20):
    """三角战旗（厚布实体，不是单面片），**局部坐标**：挂点在原点，
    沿 +Y 展开、沿 -Z 垂落。调用方自己决定绕旗杆转到哪个方位。

    thick >= 0.035 —— 低于这个厚度，45° 俯角下就只剩一条线（读成纸片）。
    """
    t = thick * 0.5
    v = [(t, 0.0, 0.0), (t, depth, -height * drop), (t, 0.0, -height),
         (-t, 0.0, 0.0), (-t, depth, -height * drop), (-t, 0.0, -height)]
    f = [(0, 2, 1),           # +X 面
         (3, 4, 5),           # -X 面
         (0, 1, 4, 3),        # 上斜边
         (1, 2, 5, 4),        # 下斜边
         (2, 0, 3, 5)]        # 旗根竖边
    return v, f


def beam_matrix(p0, p1):
    """把局部 +Z（0..L）映射到 p0→p1 的矩阵 + 长度。"""
    a, b = Vector(p0), Vector(p1)
    v = b - a
    L = v.length
    if L < 1e-9:
        return Matrix.Translation(a), 1e-6
    q = Vector((0.0, 0.0, 1.0)).rotation_difference(v.normalized())
    return Matrix.Translation(a) @ q.to_matrix().to_4x4(), L


#: 下面五个方法是给已有 `Builder` 类**追加**的（模块级 monkey-patch）。
#: 不要重新定义 `class Builder` —— 那会把上面的实现整个替换成空类，
#: 所有 build 函数都会在运行期拿到一个没有 add()/build() 的壳（本文件踩过一次）。
_BUILDER_METHODS = ("bvbox", "taper", "ring", "beam", "beambox", "blade")


def _b_bvbox(self, sx, sy, sz, at=(0, 0, 0), bevel=0.010, zone=MAT_MAIN,
             color=None, rot=(0, 0, 0)):
    """倒角盒（44 tri）。silhouette 边缘用它，内部结构用普通 box 省面。"""
    return self.add(*p_bevel_box(sx, sy, sz, bevel), zone=zone, color=color,
                    matrix=mat_trs(at, rot))


def _b_taper(self, sx0, sy0, sx1, sy1, z0, z1, at=(0, 0, 0),
             zone=MAT_MAIN, color=None):
    return self.add(*p_taper_box(sx0, sy0, sx1, sy1, z0, z1),
                    zone=zone, color=color, matrix=mat_trs(at))


def _b_ring(self, n, r_in, r_out, z0, z1, at=(0, 0, 0), phase=0.0,
            zone=MAT_MAIN, color=None):
    return self.add(*p_ngon_ring(n, r_in, r_out, z0, z1, phase),
                    zone=zone, color=color, matrix=mat_trs(at))


def _b_beam(self, p0, p1, r, n=6, phase=0.0, r_top=None, zone=MAT_MAIN,
            color=None):
    """任意轴向的 n 边柱/柱台（枪杆、斧柄、旗杆）。"""
    m, L = beam_matrix(p0, p1)
    return self.add(*p_prism(n, r, 0.0, L, phase, r_top),
                    zone=zone, color=color, matrix=m)


def _b_beambox(self, p0, p1, sx, sy, zone=MAT_MAIN, color=None, bevel=0.0):
    """任意轴向的方梁（矛杆上的箍、门闩、横档）。"""
    m, L = beam_matrix(p0, p1)
    geo = p_bevel_box(sx, sy, L, bevel) if bevel > 0 else p_box(sx, sy, L)
    # 局部 z 居中 → 抬到 0..L
    return self.add(*geo, zone=zone, color=color,
                    matrix=m @ Matrix.Translation(Vector((0, 0, L * 0.5))))


def _b_blade(self, p0, p1, sx, sy, tip_frac=0.35, belly=0.72,
             zone=MAT_MAIN, color=None):
    """菱形刃：p0=刃根 p1=收尖点；tip_frac 是收尖段占全长的比例。"""
    m, L = beam_matrix(p0, p1)
    tip = L * float(tip_frac)
    edge = L - tip
    return self.add(*p_blade(sx, sy, 0.0, edge, tip, belly),
                    zone=zone, color=color, matrix=m)


Builder.bvbox = _b_bvbox
Builder.taper = _b_taper
Builder.ring = _b_ring
Builder.beam = _b_beam
Builder.beambox = _b_beambox
Builder.blade = _b_blade


# ---------------------------------------------------------------------------
# 调色板
# ---------------------------------------------------------------------------

PAL_BASE = {
    "skin": "#C9A17B", "skin_dark": "#9C7550",
    "body": "#C8BCA6", "body_dark": "#9E9078",
    "leather": "#4E3726", "leather_dark": "#3A2818",
    "metal": "#8D949E", "metal_dark": "#585E66",
    "boot": "#6B4B2E", "boot_dark": "#4A3320",
    "wood": "#7D5A3C", "wood_dark": "#5A4028",
    "dark": "#2A2422",
}


def make_palette(**overrides) -> dict:
    """调色板 = PAL_BASE 覆盖指定键。值一律 #RRGGBB（sRGB），内部转线性。"""
    p = dict(PAL_BASE)
    p.update({k: v for k, v in overrides.items() if v})
    return p


def _c(pal: dict, key: str, fallback: str = "#808080") -> tuple:
    return hex_to_rgba(pal.get(key, fallback))[:3]


# ---------------------------------------------------------------------------
# 人形底座
# ---------------------------------------------------------------------------

def build_mc_humanoid_base(height_scale: float = 1.0,
                           shoulder_width_scale: float = 1.0,
                           torso_depth_scale: float = 1.0,
                           palette: dict = None, mats: dict = None,
                           opts: dict = None):
    """25 骨方块人底座。返回 {骨名: Builder}。

    参数
    ----
    height_scale : 体量系数。**不缩放骨节高度**（刚性件必须咬住自己的骨节），
        只放大截面与"头顶以上的部分"（头/帽/盔）。要改总高请改头顶几何高度。
    shoulder_width_scale : 胸/肩宽度系数（黑铁战士 1.22~1.28 用）。
    torso_depth_scale : 胸/腰深度系数。
    palette : `make_palette()` 的产物。
    mats : `create_palette_materials()` 的四槽材质。
    opts : dict
        tunic_skirt : True 时生成布裙（民兵/枪兵），False 时只留骨盆（重甲靠裙甲另加）
        skirt_flare : 裙摆外扩（m）
        sleeve      : "full" 布袖 / "none" 光膀
        boot        : "low" / "tall"
        head_w/head_d/head_h : 头块尺寸覆盖
        foot_len    : 靴长
        trouser     : 裤色键名（默认 body_dark）

    返回的 Builder 都还没 build()，调用方可以把盔甲、兵器追加进同一个 Builder，
    这样同一根骨上的零件天然共享一次 join，导出成本最低。
    """
    pal = palette or make_palette()
    opts = opts or {}
    hs = float(height_scale)
    sw = float(shoulder_width_scale)
    td = float(torso_depth_scale)

    c_body = _c(pal, "body")
    c_body_d = _c(pal, "body_dark")
    c_skin = _c(pal, "skin")
    c_skin_d = _c(pal, "skin_dark")
    c_leather = _c(pal, "leather")
    c_metal = _c(pal, "metal")
    c_metal_d = _c(pal, "metal_dark")
    c_boot = _c(pal, "boot")
    c_boot_d = _c(pal, "boot_dark")
    c_trouser = _c(pal, opts.get("trouser", "body_dark"))
    c_dark = _c(pal, "dark")

    out = {}

    def mk(bone):
        b = Builder("part_" + bone, mats=mats)
        out[bone] = b
        return b

    # ---------------- hips：骨盆 + 裙 + 腰带 ----------------
    b = mk("hips")
    # 骨盆（上窄下宽，坐在两条腿之间）
    b.taper(0.335 * sw, 0.245 * td, 0.365 * sw, 0.265 * td, 0.595, 0.855,
            color=c_body_d)
    if opts.get("tunic_skirt", True):
        # 布裙：两段，上段贴身、下段外扩。
        # 外扩是**硬要求**不是审美：大腿几何外沿 = 0.1245 + 0.098 = 0.222，
        # 裙摆半宽必须 ≥ 0.255 才有 3cm 以上间隙（走路/受击时腿才不会顶穿裙子）。
        sw_b = float(opts.get("skirt_w", 0.520)) * sw
        sd_b = float(opts.get("skirt_d", 0.445)) * td
        b.taper(sw_b, sd_b, 0.430 * sw, 0.360 * td, 0.545, 0.700, color=c_body)
        b.taper(0.430 * sw, 0.360 * td, 0.376 * sw, 0.286 * td, 0.700, 0.820,
                color=c_body_d)
        # 裙摆压边（一道深色窄条，避免下缘读成"被切断"）
        b.taper(sw_b + 0.006, sd_b + 0.006, sw_b, sd_b, 0.545, 0.575,
                color=c_body_d)
    # 腰带（厚皮，倒角吃高光）
    b.bvbox(0.385 * sw + 0.022, 0.280 * td + 0.022, 0.088,
            at=(0, 0, 0.902), bevel=0.010, color=c_leather)
    # 铜扣（法线朝 +Y，压在腰带前表面外 4mm）
    b.bvbox(0.098, 0.028, 0.072, at=(0, 0.150 * td + 0.020, 0.902),
            bevel=0.006, color=_c(pal, "brass", "#C89F48"))
    # 腰带扣舌（下挂一条短皮舌，让扣子有"扣住"的因果）
    b.box(0.030, 0.010, 0.060, at=(0, 0.150 * td + 0.030, 0.856),
          color=c_leather)

    # ---------------- spine：腰腹 ----------------
    b = mk("spine")
    b.taper(0.340 * sw, 0.240 * td, 0.352 * sw, 0.248 * td, 0.845, 0.995,
            color=c_body)
    # 前后中缝压条（让腰腹不平板）
    b.box(0.030, 0.008, 0.140, at=(0, 0.124 * td + 0.004, 0.920),
          color=c_body_d)

    # ---------------- chest：胸腔 + 领口 ----------------
    b = mk("chest")
    b.taper(0.352 * sw, 0.248 * td, 0.392 * sw, 0.272 * td, 0.980, 1.135,
            color=c_body)
    # 领口（一圈略深的布领，托住脖子）
    b.ring(8, 0.075, 0.105, 1.125, 1.160, at=(0, 0, 0), phase=0.3927,
           color=c_body_d)

    # ---------------- neck ----------------
    b = mk("neck")
    b.box(0.108, 0.108, 0.070, at=(0, 0.004, 1.192), color=c_skin_d)

    # ---------------- head ----------------
    b = mk("head")
    hw = float(opts.get("head_w", 0.290)) * hs
    hd = float(opts.get("head_d", 0.268)) * hs
    hh = float(opts.get("head_h", 0.215)) * hs
    z0 = 1.222
    b.bvbox(hw, hd, hh, at=(0, 0.006, z0 + hh * 0.5), bevel=0.012,
            color=c_skin)
    # 下颌暗部（只占下沿 16%，做"头有体积"的明度分离）
    b.bvbox(hw * 0.99, hd * 1.004, hh * 0.16,
            at=(0, 0.006, z0 + hh * 0.10), bevel=0.008, color=c_skin_d)
    # ★ 面板：宽檐帽必然把整张脸罩进阴影里（这是光的物理，不是配色问题）。
    #   所以在脸前贴一块**比肤色亮一档**的薄板，把眼鼻托在亮面上；
    #   没有它，256 px 图标上脸就是一坨均匀的暗褐，眼睛直接消失（实测）。
    if opts.get("face", "open") == "open":
        c_face = _c(pal, "skin_light", "#EBCFAC")
        b.bvbox(hw * 0.78, 0.018, hh * 0.56,
                at=(0, 0.006 + hd * 0.5 + 0.004, z0 + hh * 0.44),
                bevel=0.006, color=c_face)
        # 两枚眼窝（压暗块；不用自发光，图标尺度会糊成一条亮线）
        for s in (-1, 1):
            b.box(0.052, 0.014, 0.030,
                  at=(s * hw * 0.215, 0.006 + hd * 0.5 + 0.014,
                      z0 + hh * 0.56), color=c_dark)
        # 鼻梁（一小块凸起，3/4 视角才看得出脸）
        b.box(0.032, 0.024, 0.040,
              at=(0, 0.006 + hd * 0.5 + 0.011, z0 + hh * 0.40),
              color=c_skin_d)
        # ★ 眉毛（内端压低的斜块）：256 px 半身头像上，「眼睛+眉」两笔决定这张脸
        #   是不是有性格。没有眉，眼窝就是两个对称的洞，读成"没画完"。
        if opts.get("brows", False):
            for s in (-1, 1):
                b.add(*p_bevel_box(hw * 0.19, 0.016, hh * 0.040, 0.004),
                      color=c_dark,
                      matrix=mat_trs((s * hw * 0.225,
                                      0.006 + hd * 0.5 + 0.018,
                                      z0 + hh * 0.735),
                                     (0.0, -s * 17.0, 0.0)))
    else:
        # 全遮面（铁桶盔/重甲）：不画眼鼻，只把露在盔外的那截下颌压暗。
        # 留一块亮面板会让"盔下露出一条亮下巴"，256 px 上像穿帮。
        b.bvbox(hw * 1.00, hd * 1.006, hh * 0.34,
                at=(0, 0.006, z0 + hh * 0.16), bevel=0.006, color=c_dark)

    # ---------------- shoulder：肩球（填胸与上臂之间的空洞） ----------------
    # ★ 用 body_dark 而不是 body：半身像的下缘正好切在肩/上臂上，
    #   这两块如果和脸一样亮，整张图就"上下一片米白"、没有明度秩序。
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("shoulder_" + sfx)
        b.bvbox(0.192, 0.196, 0.152, at=(s * 0.243, 0.006, 1.092),
                bevel=0.014, color=c_body_d)

    # ---------------- upperarm ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("upperarm_" + sfx)
        if opts.get("sleeve", "full") == "full":
            b.bvbox(0.150, 0.168, 0.200, at=(s * 0.3134, 0.014, 0.955),
                    bevel=0.012, color=c_body_d)
            # 袖口压边
            b.box(0.156, 0.174, 0.020, at=(s * 0.3134, 0.018, 0.860),
                  color=c_body)
        else:
            b.bvbox(0.148, 0.164, 0.198, at=(s * 0.3134, 0.014, 0.955),
                    bevel=0.012, color=c_body)

    # ---------------- forearm ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("forearm_" + sfx)
        sleeve = opts.get("sleeve", "full")
        if sleeve == "full":
            # 布料挽到手肘下 → 露出小臂
            b.bvbox(0.142, 0.158, 0.075, at=(s * 0.3134, 0.055, 0.830),
                    bevel=0.012, color=c_body)
            b.bvbox(0.128, 0.145, 0.115, at=(s * 0.3134, 0.062, 0.735),
                    bevel=0.010, color=c_skin)
        elif sleeve == "armor":
            # 全身覆甲：小臂也是铁（黑铁战士），露出一截皮肤就破功了
            b.bvbox(0.140, 0.156, 0.180, at=(s * 0.3134, 0.058, 0.775),
                    bevel=0.012, color=c_body)
            b.bvbox(0.150, 0.166, 0.048, at=(s * 0.3134, 0.062, 0.706),
                    bevel=0.008, color=c_metal)
        else:
            b.bvbox(0.132, 0.150, 0.180, at=(s * 0.3134, 0.058, 0.775),
                    bevel=0.012, color=c_skin)

    # ---------------- hand ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("hand_" + sfx)
        b.bvbox(0.126, 0.150, 0.125, at=(s * 0.3134, 0.108, 0.630),
                bevel=0.012, color=c_skin_d)

    # ---------------- thigh / shin / foot ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("thigh_" + sfx)
        b.taper(0.180, 0.205, 0.196, 0.224, 0.500, 0.672,
                at=(s * 0.1245, 0.0, 0.0), color=c_trouser)
        b = mk("shin_" + sfx)
        b.taper(0.166, 0.190, 0.176, 0.202, 0.150, 0.510,
                at=(s * 0.1245, 0.0, 0.0), color=c_trouser)
        # 护腿/皮绑腿（上缘露在裙外，下缘接靴口）
        b.bvbox(0.186, 0.212, 0.170, at=(s * 0.1245, 0.010, 0.245),
                bevel=0.012, color=c_boot_d)
        b = mk("foot_" + sfx)
        fl = float(opts.get("foot_len", 0.300))
        b.bvbox(0.190, fl, 0.115, at=(s * 0.1245, 0.070, 0.058),
                bevel=0.012, color=c_boot)
        # 靴头（前掌抬高一点，脚不被读成一块砖）
        b.bvbox(0.176, 0.100, 0.086, at=(s * 0.1245, 0.070 + fl * 0.44, 0.048),
                bevel=0.010, color=c_boot)
        # 鞋底（一圈更深的薄板，接地感）
        b.box(0.196, fl + 0.006, 0.014, at=(s * 0.1245, 0.070, 0.008),
              color=c_dark)

    # ---------------- 空 Builder 占位（不用骨头也要有槽位，便于调用方追加）----
    for bone in ("root", "shield", "weapon_L", "weapon_R", "toe_L", "toe_R"):
        if bone not in out:
            out[bone] = Builder("part_" + bone, mats=mats)

    return out


# ---------------------------------------------------------------------------
# 头盔
# ---------------------------------------------------------------------------

def build_helmet(style: str, palette: dict = None, mats: dict = None,
                 team_mat: str = MAT_TEAM, head_z: float = 1.222,
                 head_w: float = 0.290, head_h: float = 0.215,
                 height: float = 0.0, tilt_deg: float = 0.0):
    """头盔 / 帽子。返回 Builder（绑 head 骨）。

    `tilt_deg > 0` = 帽檐前缘抬起（"往后仰"）。宽檐帽必须给正角度：
    檐口一旦压到眉毛以下，整张脸就落进檐影里，256 px 上直接读成一个黑洞。

    style
    -----
    'straw_hat'        草帽：双层宽檐 + 八边帽冠 + 队色帽箍 + 金结（民兵）
    'pointed_sallet'   尖顶铁盔：八边盔体收尖 + 护鼻 + 颊甲 + 金缘（长枪兵）
    'iron_bucket_visor' 平顶铁桶盔：盔檐 + 眉脊 + 侧铆钉 + 内凹发光目缝（黑铁）
    """
    pal = palette or make_palette()
    b = Builder("helmet_" + style, mats=mats)
    top = head_z + head_h

    if style == "straw_hat":
        c_straw = _c(pal, "straw", "#D4B26A")
        c_straw_d = _c(pal, "straw_dark", "#9E7C3E")
        tilt = float(tilt_deg)
        pivot = Vector((0.0, 0.006, top - 0.010))
        m = (Matrix.Translation(pivot)
             @ Matrix.Rotation(math.radians(tilt), 4, "X")
             @ Matrix.Translation(-pivot))
        b.push(m)
        # 帽冠总高：给了 height 就按「倾斜后帽顶仍落在 height」反解，
        # 否则用默认 0.274（1.444 + 0.274 ≈ 1.718）。倾斜会把帽顶压低
        # (1-cos)·h，不补偿的话 12° 就矮 1.6cm，SPEC 的 1.72 立刻失守。
        if height and height > 0.0:
            # 帽顶不是"一个点"，是一圈 r=0.048 的八边形；倾斜后**后缘**才是最高点
            # （+r·sin67.5°·sinθ ≈ 9mm）。漏掉这一项，1.72 会量成 1.729。
            top_y = 0.048 * math.sin(math.radians(67.5)) * math.sin(math.radians(tilt))
            crown_h = ((float(height) - pivot.z - top_y)
                       / max(math.cos(math.radians(tilt)), 1e-3) - 0.012)
            crown_h = max(0.18, min(0.36, crown_h))
        else:
            crown_h = 0.274
        H = crown_h
        # 帽檐：**檐口抬到头顶之上**（top+2mm）。原版把檐压在头顶下方 2cm，
        # 结果整张脸都躲在檐影里 —— 256 px 图标上读成"一个黑洞"，实测返工两次。
        # 檐半径 0.268：肩宽 0.55/2=0.275，檐再大就从 42°~58° 俯视把肩整个盖掉
        # （这是"俯视可读"和"帽子夸张"之间的硬矛盾，实测取 0.268 最平衡）。
        b.prism(8, 0.268, top + 0.002, top + 0.018, at=(0, 0.006, 0),
                phase=0.3927, color=c_straw_d)
        b.prism(8, 0.254, top + 0.016, top + 0.034, at=(0, 0.006, 0),
                phase=0.3927, color=c_straw)
        # 帽冠：两段收分（斗笠的"尖"是它在 42° 俯角下的识别点）
        b.prism(8, 0.190, top + 0.002 + 0.095 * H, top + 0.002 + 0.577 * H,
                at=(0, 0.006, 0), phase=0.3927, r_top=0.150, color=c_straw)
        b.prism(8, 0.150, top + 0.002 + 0.577 * H, top + 0.002 + 0.883 * H,
                at=(0, 0.006, 0), phase=0.3927, r_top=0.086, color=c_straw)
        # 帽顶收口
        b.prism(8, 0.090, top + 0.002 + 0.883 * H, top + 0.002 + H,
                at=(0, 0.006, 0), phase=0.3927, r_top=0.048, color=c_straw_d)
        # 队色帽箍（薄环，贴冠体；用 ring 不用实心柱，否则顶面会把队色面积撑爆）
        b.ring(8, 0.198, 0.216, top + 0.002 + 0.212 * H,
               top + 0.002 + 0.358 * H, at=(0, 0.006, 0),
               phase=0.3927, zone=team_mat)
        # 金结（team_trim）：箍前一个倒角小方块 + 两条垂带。
        # 头像里帽箍是"蓝带"，金结是"这一营的记号" —— 没有它，帽子只是一顶帽子。
        b.add(*p_bevel_box(0.062, 0.030, 0.052, 0.006),
              zone=MAT_TRIM,
              matrix=mat_trs((0.0, 0.006 + 0.206,
                              top + 0.002 + 0.286 * H)))
        for s in (-1, 1):
            b.add(*p_bevel_box(0.020, 0.016, 0.066, 0.004), zone=MAT_TRIM,
                  matrix=mat_trs((s * 0.022, 0.006 + 0.204,
                                  top + 0.002 + 0.112 * H)))
        b.pop(m)

    elif style == "pointed_sallet":
        c_m = _c(pal, "metal", "#98A0AA")
        c_md = _c(pal, "metal_dark", "#58606B")
        # z0 抬到头顶下 6cm：压到 7.5cm 时盔檐正好切在眼线上，
        # 主光（仰角 34°）打不进脸，整张脸沉在檐影里 —— 头盔必须"戴在头上"，
        # 不是"罩在脸上"。
        z0 = top - 0.060
        H = float(height) if height > 0.0 else 0.330
        # ★ 上一版是"三段收尖的针"：0.15H 就开始收，收到 0.02 —— 256 px 上
        #   读成巫婆帽，脸只剩一条缝。真正的中世纪步兵盔是**鼓肩 + 短尖**：
        #   0~0.07H 外翻檐，0.07~0.42H 鼓肩，0.42~0.74H 收分，之后才是短尖。
        b.prism(8, 0.200, z0, z0 + 0.060, at=(0, 0.006, 0), phase=0.3927,
                r_top=0.196, color=c_md)
        # 盔身"鼓"起来：0.06H~0.46H 几乎直筒，0.46H 之后才收 —— 收得太早
        # 就是圆锥（巫婆帽），收得晚才是"铁盔"。
        b.prism(8, 0.196, z0 + 0.060, z0 + 0.46 * H, at=(0, 0.006, 0),
                phase=0.3927, r_top=0.186, color=c_m)
        b.prism(8, 0.186, z0 + 0.46 * H, z0 + 0.70 * H, at=(0, 0.006, 0),
                phase=0.3927, r_top=0.120, color=c_m)
        b.prism(8, 0.120, z0 + 0.70 * H, z0 + 0.88 * H, at=(0, 0.006, 0),
                phase=0.3927, r_top=0.058, color=c_m)
        b.cone(8, 0.058, z0 + 0.88 * H, z0 + H, at=(0, 0.006, 0),
               phase=0.3927, color=c_md)
        # 金色盔缘（team_trim）
        b.ring(8, 0.194, 0.216, z0 + 0.006, z0 + 0.042, at=(0, 0.006, 0),
               phase=0.3927, zone=MAT_TRIM)
        # 护鼻（从盔缘垂到眉心的窄铁片）
        b.bvbox(0.046, 0.038, 0.172, at=(0, 0.006 + 0.156, z0 - 0.062),
                bevel=0.008, color=c_m)
        # 眉脊（压在护鼻根上的一道横梁）：正面看是「一字眉」，3/4 视角出高光。
        # 高度必须压在眼窝**上方**（z0+0.012），压低了就是把眼睛焊死。
        b.bvbox(0.196, 0.042, 0.030, at=(0, 0.006 + 0.156, z0 + 0.012),
                bevel=0.006, color=c_md)
        # 两侧颊甲（护耳，略外张）
        for s in (-1, 1):
            b.bvbox(0.044, 0.164, 0.156, at=(s * 0.166, 0.012, z0 - 0.014),
                    bevel=0.008, color=c_md)

    elif style == "iron_bucket_visor":
        c_m = _c(pal, "metal", "#2F3238")
        c_md = _c(pal, "metal_dark", "#1E2024")
        c_me = _c(pal, "metal_edge", "#4A4F59")
        z0 = top - 0.085
        H = float(height) if height > 0.0 else 0.250
        body_h = H * 0.86
        # 盔体（平顶铁桶：直上直下，比头块大一圈）
        b.prism(8, 0.196, z0, z0 + body_h, at=(0, 0.006, 0), phase=0.3927,
                color=c_m)
        # 平顶盖
        b.prism(8, 0.186, z0 + body_h, z0 + H, at=(0, 0.006, 0),
                phase=0.3927, r_top=0.180, color=c_me)
        # 顶脊（俯视角下头盔是个灰色圆盘，没有这道脊就没有"朝哪边"）
        b.bvbox(0.056, 0.300, 0.030, at=(0.0, 0.006, z0 + H + 0.006),
                bevel=0.008, color=c_m)
        b.box(0.058, 0.036, 0.026, at=(0.0, 0.006 + 0.150, z0 + H + 0.010),
              color=c_me)
        # 眉脊（压在目缝上缘的一道外挑横梁）
        b.bvbox(0.300, 0.046, 0.036, at=(0, 0.006 + 0.170, z0 + H * 0.47),
                bevel=0.008, color=c_me)
        # 目缝：**暗匣凸出盔面 1cm** 再塞发光条 —— 真正的"凹"没法布尔挖，
        # 只能靠"外凸的匣子 + 里缩的亮条"做出同一层读感（外凸 4mm 的裸亮条会读成贴纸）。
        b.bvbox(0.250, 0.034, 0.074, at=(0, 0.006 + 0.196, z0 + H * 0.34),
                bevel=0.006, color=c_md)
        b.box(0.206, 0.010, 0.028, at=(0, 0.006 + 0.214, z0 + H * 0.34),
              zone=MAT_GLOW)
        # 竖栅（两根压暗细肋，把亮缝切碎 → 一眼是"铁面罩"不是"发光条"）
        for sx in (-0.062, 0.062):
            b.box(0.014, 0.012, 0.030, at=(sx, 0.006 + 0.217, z0 + H * 0.34),
                  color=c_m)
        # 侧铆钉
        for s in (-1, 1):
            for k in (-1, 1):
                b.box(0.024, 0.024, 0.024,
                      at=(s * 0.186, 0.006, z0 + body_h * (0.5 + 0.28 * k)),
                      color=c_me)
        # 盔檐（下沿外翻一圈，把脸压进阴影里）
        b.prism(8, 0.212, z0 - 0.030, z0 + 0.004, at=(0, 0.006, 0),
                phase=0.3927, r_top=0.204, color=c_md)
        # 双角（剪影最强的一笔；只往上外挑 12cm，多了就变成"牛头人"）
        for sx in (-1, 1):
            b.beam((sx * 0.150, 0.006, z0 + body_h * 0.74),
                   (sx * 0.262, 0.006, z0 + body_h * 0.74 + 0.115),
                   0.032, n=4, phase=0.7854, r_top=0.006, color=c_me)

    else:
        raise ValueError("未知头盔样式：%r" % (style,))

    return b


# ---------------------------------------------------------------------------
# 护肩
# ---------------------------------------------------------------------------

def build_pauldron(style: str, side: str = "R", palette: dict = None,
                   mats: dict = None, layers: int = 2, scale: float = 1.0):
    """护肩。返回 Builder —— **必须绑 upperarm_L/R，不许绑 chest**。

    style
    -----
    'cloth_pad'         布护肩（民兵/枪兵内层）
    'layered_plate'     叠层钢片（长枪兵，3 片逐级外扩下压）
    'spiked_blackiron'  带尖刺的整块铁肩（黑铁战士，3 尖 + 缘板）
    """
    pal = palette or make_palette()
    s = -1.0 if side == "L" else 1.0
    sfx = side if side in ("L", "R") else "R"
    b = Builder("pauldron_%s_%s" % (style, sfx), mats=mats)
    sc = float(scale)
    x0 = s * 0.3134

    if style == "cloth_pad":
        c = _c(pal, "body")
        b.bvbox(0.230 * sc, 0.235 * sc, 0.095 * sc,
                at=(x0 + s * 0.012, 0.010, 1.098), bevel=0.014, color=c)
        b.ring(6, 0.098 * sc, 0.122 * sc, 1.038, 1.060,
               at=(x0 + s * 0.012, 0.010, 0), color=_c(pal, "body_dark"))

    elif style == "layered_plate":
        c_m = _c(pal, "metal", "#98A0AA")
        c_md = _c(pal, "metal_dark", "#58606B")
        # 三片，逐片更低更外扩 —— 叠层的"层次"来自错位，不来自厚度
        for i in range(max(1, layers)):
            w = (0.250 - 0.020 * i) * sc
            d = (0.255 - 0.014 * i) * sc
            h = 0.058
            z = 1.146 - i * 0.048
            b.bvbox(w, d, h, at=(x0 + s * (0.006 + 0.012 * i), 0.008, z),
                    bevel=0.010, color=c_m if i % 2 == 0 else c_md)
        # 肩顶浮雕脊（一条 team_trim 细带压在最上一片）
        b.bvbox(0.248 * sc, 0.030, 0.024,
                at=(x0 + s * 0.006, 0.008, 1.176), bevel=0.006,
                zone=MAT_TRIM)
        # 外侧收口片
        b.bvbox(0.030, 0.250 * sc, 0.070, at=(x0 + s * 0.150 * sc, 0.008, 1.110),
                bevel=0.008, color=c_md)

    elif style == "spiked_blackiron":
        c_m = _c(pal, "metal", "#2F3238")
        c_md = _c(pal, "metal_dark", "#1E2024")
        c_me = _c(pal, "metal_edge", "#4A4F59")
        # 主肩壳（一整块，比分片更"铁"，黑铁战士的体量靠它撑）
        b.bvbox(0.290 * sc, 0.300 * sc, 0.150 * sc,
                at=(x0 + s * 0.020, 0.006, 1.108), bevel=0.016, color=c_m)
        # 下缘第二层（外扩下压，接住上臂）—— 整片走队色：
        # 黑铁阵营的队色就是"深绯铁 #9E2A22"，红甲片不属于"涂装"，属于材质语言。
        b.bvbox(0.310 * sc, 0.280 * sc, 0.082 * sc,
                at=(x0 + s * 0.030, 0.006, 1.020), bevel=0.012,
                zone=MAT_TEAM)
        # 缘板（倒角条，出高光）
        b.bvbox(0.300 * sc, 0.040, 0.030 * sc,
                at=(x0 + s * 0.020, 0.006 + 0.150 * sc, 1.120), bevel=0.008,
                color=c_me)
        # 锻铜包边（team_trim）：压在铁壳与绯色下缘之间的"锻造收口"。
        # 黑铁的队色是深绯铁 + 锻铜，两色必须**挨着**才读得出"锻打过的红铁"。
        b.bvbox(0.318 * sc, 0.292 * sc, 0.022 * sc,
                at=(x0 + s * 0.030, 0.006, 1.062), bevel=0.005,
                zone=MAT_TRIM)
        # 三根尖刺（向外向上，剪影最强的一笔）
        for k, (dz, ln) in enumerate(((0.056, 0.115), (0.000, 0.140),
                                      (-0.056, 0.110))):
            base = Vector((x0 + s * 0.128 * sc, 0.006 + dz * 1.9, 1.118 + dz))
            tip = base + Vector((s * ln * 0.80, dz * 0.9, ln * 0.72))
            b.cone(4, 0.030 * sc, 0.0, 0.0) if False else None
            b.beam(base, tip, 0.030 * sc, n=4, phase=0.7854,
                   r_top=0.004, color=c_me)
        # 队色缘条（铁肩外缘一条窄带，不抢尖刺）
        b.box(0.024, 0.290 * sc, 0.026 * sc,
              at=(x0 + s * 0.168 * sc, 0.006, 1.150), zone=MAT_TEAM)

    else:
        raise ValueError("未知护肩样式：%r" % (style,))

    return b


# ---------------------------------------------------------------------------
# 盾
# ---------------------------------------------------------------------------

def shield_world_matrix(pos, normal, up=(0.0, 0.0, 1.0)) -> Matrix:
    """盾的**世界空间**摆位：局部 +Z = 盾面法线（正面朝外），局部 +Y = 盾的「上」。

    为什么盾必须按世界空间摆：零件是在 rest 姿态下建好、再刚绑到骨上的，
    而 idle 第 0 帧的骨骼自带旋转。直接按 rest 摆，动画一播盾就翻成"端盘子"。
    正确做法是量出 idle 第 0 帧的骨骼增量 D（`wi_rig_utils.bone_pose_delta`），
    再把世界目标矩阵左乘 D⁻¹ 得到 rest 空间的摆放矩阵。
    """
    z = Vector(normal)
    if z.length < 1e-9:
        z = Vector((0.0, 1.0, 0.0))
    z.normalize()
    x = Vector(up).cross(z)
    if x.length < 1e-6:
        x = Vector((1.0, 0.0, 0.0))
    x.normalize()
    y = z.cross(x)
    return Matrix.Translation(Vector(pos)) @ Matrix((x, y, z)).transposed().to_4x4()


def build_shield(style: str, size: float = 0.40, palette: dict = None,
                 mats: dict = None, thickness: float = None,
                 matrix: Matrix = None, at=None, yaw_deg: float = 0.0):
    """盾。返回 Builder（绑 `shield` 骨）。

    **坐标契约（三种盾统一，别各写一套）**：
      局部 +Z = 盾面法线（正面朝外）、局部 +Y = 盾的「上」、原点 = 盾心。
    想按世界空间摆（idle 里必须立着），用 `shield_world_matrix()` 生成 matrix 传进来；
    `at`/`yaw_deg` 只是旧的 rest 空间入口，留给纯静态对照件用。

    style
    -----
    'wood_round_buckler'  木圆盾：八边木板面 + 铁缘 + 队色盾心（民兵）
    'heavy_iron_tower'    铁塔盾：厚倒角矩形 + 铆钉框 + 队色竖带（黑铁战士）
    'iron_parry_buckler'  小型铁副手盾（备用）
    """
    pal = palette or make_palette()
    b = Builder("shield_" + style, mats=mats)
    if matrix is None:
        pos = Vector(at if at else (-0.395, 0.235, 0.960))
        matrix = (Matrix.Translation(pos)
                  @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z"))
    b.push(matrix)
    r = float(size) * 0.5

    if style == "wood_round_buckler":
        c_w = _c(pal, "wood", "#8C6239")
        c_wd = _c(pal, "wood_dark", "#5E4226")
        c_iron = _c(pal, "metal_dark", "#585E66")
        t = float(thickness if thickness else 0.055)
        ht = t * 0.5
        # 盾面（八边木板，厚 5.5cm —— 低于 3.5cm 就从"盾"变"纸片"）
        b.prism(8, r, -ht, ht, phase=0.3927, color=c_w)
        # 铁缘（外圈薄环，略大一圈，前后都包住板边）
        b.ring(8, r - 0.006, r + 0.022, -ht - 0.004, ht + 0.004, phase=0.3927,
               color=c_iron)
        # 四道木板拼缝：**贴在正面**（z = ht + 1mm）沿 Y 走。上一版把它们埋进板体里，
        # 正面一片死平，256 px 上分不出"木盾"和"铁饼"。
        for dx in (-r * 0.52, -r * 0.17, r * 0.17, r * 0.52):
            b.box(0.009, r * 1.62, 0.006, at=(dx, 0.0, ht + 0.001), color=c_wd)
        # 队色盾心（凸起的圆台）
        b.prism(8, r * 0.34, ht, ht + 0.030, phase=0.3927, r_top=r * 0.29,
                zone=MAT_TEAM)
        # 盾心铁脐
        b.prism(6, 0.024, ht + 0.028, ht + 0.044, phase=0.5236, color=c_iron)
        # 背面握把（看不见，但没有它盾就没"挂"在手上）
        b.box(0.058, 0.300, 0.034, at=(0.0, 0.0, -ht - 0.015), color=c_wd)

    elif style == "heavy_iron_tower":
        c_m = _c(pal, "metal", "#2F3238")
        c_md = _c(pal, "metal_dark", "#1E2024")
        c_me = _c(pal, "metal_edge", "#4A4F59")
        t = float(thickness if thickness else 0.052)
        w, h = r * 1.26, r * 2.10
        # 盾体（厚倒角板；x=宽 y=高 z=厚 —— 与 +Z 法线契约一致）
        b.bvbox(w, h, t, at=(0, 0, 0), bevel=0.014, color=c_m)
        # 内部凹板（压暗一层，读成"双层铁"）
        b.bvbox(w * 0.84, h * 0.86, t * 0.55, at=(0, 0, -t * 0.30),
                bevel=0.010, color=c_md)
        # 边缘包铁框（上下左右四条）
        for dy in (-h * 0.5 + 0.020, h * 0.5 - 0.020):
            b.bvbox(w * 0.99, 0.040, t + 0.020, at=(0, dy, 0), bevel=0.008,
                    color=c_me)
        for dx in (-w * 0.5 + 0.020, w * 0.5 - 0.020):
            b.bvbox(0.040, h * 0.95, t + 0.020, at=(dx, 0, 0), bevel=0.008,
                    color=c_me)
        # 铆钉（四角 + 中线各一，全部凸在正面）
        for dx, dy in ((-w * 0.32, h * 0.40), (w * 0.32, h * 0.40),
                       (-w * 0.32, -h * 0.40), (w * 0.32, -h * 0.40),
                       (0, 0)):
            b.prism(6, 0.020, t * 0.5 - 0.004, t * 0.5 + 0.014, at=(dx, dy, 0),
                    phase=0.5236, color=c_me)
        # 队色竖带（穿过盾心的大条 —— 256 px 下这是"这是哪一营"的唯一信息）
        b.bvbox(w * 0.54, h * 0.90, 0.022, at=(0, 0, t * 0.46), bevel=0.008,
                zone=MAT_TEAM)
        # 队色带上的锻铜铆（trim）
        for dy in (-h * 0.28, 0.0, h * 0.28):
            b.prism(6, 0.026, t * 0.46 + 0.010, t * 0.46 + 0.026, at=(0, dy, 0),
                    phase=0.5236, zone=MAT_TRIM)

    elif style == "iron_parry_buckler":
        c_m = _c(pal, "metal", "#98A0AA")
        c_md = _c(pal, "metal_dark", "#58606B")
        t = float(thickness if thickness else 0.040)
        ht = t * 0.5
        b.prism(8, r, -ht, ht, phase=0.3927, color=c_m)
        b.ring(8, r - 0.004, r + 0.018, -ht - 0.004, ht + 0.004, phase=0.3927,
               color=c_md)
        b.prism(6, r * 0.30, ht, ht + 0.024, phase=0.5236, color=c_md)
        b.box(0.050, 0.130, 0.030, at=(0, 0, -ht - 0.014), color=c_md)

    else:
        raise ValueError("未知盾样式：%r" % (style,))

    b.pop(matrix)
    return b


# ---------------------------------------------------------------------------
# 兵器
# ---------------------------------------------------------------------------

def build_weapon(style: str, length: float = 1.90, palette: dict = None,
                 mats: dict = None, grip=None, tilt_deg: float = 0.0,
                 yaw_deg: float = 0.0, roll_deg: float = 0.0,
                 grip_frac: float = 0.32, hand: str = "R"):
    """兵器。返回 Builder（绑 `weapon_R` / `weapon_L`）。

    兵器一律以**握点为锚**：握点落在手心里（Donor 右手 ≈ (0.313, 0.130, 0.620)），
    再按 tilt（绕 X，正=向后倒）/ yaw（绕 Z）把整根兵器转到想要的角度。
    这样动画一转，兵器跟着手走，握点始终在掌心。

    style
    -----
    'pitchfork'      三齿草叉（备用）
    'farm_hatchet'   短柄农用斧（民兵）
    'flagged_spear'  战旗长矛（长枪兵）
    'bearded_axe'    黑铁胡须战斧（黑铁战士）
    """
    pal = palette or make_palette()
    b = Builder("weapon_" + style, mats=mats)
    g = Vector(grip if grip else (SKEL["grip"] if hand == "R"
                                  else (-SKEL["grip"][0], SKEL["grip"][1],
                                        SKEL["grip"][2])))
    m = (Matrix.Translation(g)
         @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Rotation(math.radians(roll_deg), 4, "Y")
         @ Matrix.Rotation(math.radians(tilt_deg), 4, "X"))
    b.push(m)
    #: 握点把兵器分成"握点以下 dn / 以上 up"两段。dn 由 grip_frac 定，
    #: 因为"叉子拄地"和"长矛举旗"的握法完全不同，不能靠一个固定比例糊过去。

    c_wood = _c(pal, "wood", "#7D5A3C")
    c_wood_d = _c(pal, "wood_dark", "#5A4028")
    c_steel = _c(pal, "metal", "#8D949E")
    c_steel_d = _c(pal, "metal_dark", "#585E66")
    c_iron = _c(pal, "metal_edge", "#4A4F59")
    L = float(length)

    if style == "pitchfork":
        up = L * (1.0 - grip_frac)
        dn = L * grip_frac
        b.beam((0, 0, -dn), (0, 0, up), 0.030, n=6, zone=MAT_MAIN, color=c_wood)
        # 握把缠绳（两道，压暗）
        for dz in (-0.06, 0.10):
            b.ring(6, 0.030, 0.038, dz - 0.018, dz + 0.018,
                   at=(0, 0, 0), color=c_wood_d)
        # 铁包尾
        b.prism(6, 0.034, -dn - 0.004, -dn + 0.070, color=c_steel_d)
        # 横担
        b.bvbox(0.180, 0.036, 0.038, at=(0, 0, up - 0.012), bevel=0.006,
                color=c_steel_d)
        # 三齿（中间那根略高）
        for k, dx in enumerate((-0.072, 0.0, 0.072)):
            h = 0.235 if k == 1 else 0.200
            b.beam((dx, 0, up), (dx, 0, up + h), 0.024, n=4, phase=0.7854,
                   r_top=0.005, color=c_steel)
        # 齿根套管
        b.bvbox(0.190, 0.044, 0.030, at=(0, 0, up + 0.030), bevel=0.006,
                color=c_steel_d)

    elif style == "flagged_spear":
        up = L * (1.0 - grip_frac)
        dn = L * grip_frac
        # 杆：**直径 7cm 的八棱硬木**。细杆在 42° 俯角下会直接消失，
        # 粗杆是"微缩模型"和"真实长矛"的差别 —— 这一版不许再退回 3.6cm 半径。
        b.beam((0, 0, -dn), (0, 0, up), 0.035, n=8, phase=0.3927, color=c_wood)
        # 皮质握把（两段，压暗一圈）
        for dz in (-0.10, 0.16):
            b.ring(8, 0.035, 0.043, dz - 0.030, dz + 0.030, phase=0.3927,
                   color=c_wood_d)
        # 钢包尾（拄地端）
        b.prism(8, 0.040, -dn - 0.008, -dn + 0.070, phase=0.3927,
                color=c_steel_d)
        # 矛头：宽厚菱形钢刃 0.36 × 0.13 × 0.045，插在八棱套筒上
        b.prism(8, 0.052, up - 0.014, up + 0.056, phase=0.3927, color=c_steel_d)
        b.blade((0, 0, up + 0.052), (0, 0, up + 0.412), 0.130, 0.045,
                tip_frac=0.40, belly=0.78, color=c_steel)
        # 横挡（cross-lugs）：左右各一小片，防"光杆"
        for s in (-1, 1):
            b.bvbox(0.078, 0.032, 0.028, at=(s * 0.050, 0, up + 0.034),
                    bevel=0.006, color=c_steel_d)
        # 战旗：三角厚布（team）+ trim 镶边，紧贴在横挡之下。
        # 绕杆转到 +X 侧 —— 旗面朝外，正拍/俯拍都能看见整块三角，
        # 朝 +Y 会被相机自己挡住（实测第一版）。
        pen_z0 = up + 0.020
        pen_h = 0.200
        pen_d = 0.280
        fM = (Matrix.Translation(Vector((0.0, 0.0, pen_z0)))
              @ Matrix.Rotation(-100.0 * D2R, 4, "Z"))
        v, f = p_flag_local(0.035, pen_h, pen_d, drop=0.24)
        b.add(v, f, zone=MAT_TEAM, color=(1.0, 1.0, 1.0), matrix=fM)
        # 旗边镶金：上斜边 + 下斜边各一条 3cm 窄梁
        for a, c in (((0.0, 0.0, 0.0), (0.0, pen_d, -pen_h * 0.24)),
                     ((0.0, 0.0, -pen_h), (0.0, pen_d, -pen_h * 0.24))):
            bm, EL = beam_matrix(Vector(a), Vector(c))
            b.add(*p_box(0.042, 0.014, EL), zone=MAT_TRIM,
                  matrix=fM @ bm @ Matrix.Translation(Vector((0, 0, EL * 0.5))))
        # 旗杆上的两道系带
        for dz in (-0.024, -pen_h * 0.24):
            b.ring(8, 0.035, 0.043, pen_z0 + dz - 0.010, pen_z0 + dz + 0.010,
                   phase=0.3927, color=c_steel_d)

    elif style == "farm_hatchet":
        """短柄农用斧（民兵右手）：全长 0.52m，斧头外挑 0.16m。

        判据：斧头必须"厚、短、钝" —— 刃口再薄一点就成战斧，柄再长一点就成双手斧，
        两样都会把"农民"读成"战士"。铁件一律压暗，只有刃口一条亮钢。
        """
        up = L * (1.0 - grip_frac)
        dn = L * grip_frac
        b.beam((0, 0, -dn), (0, 0, up), 0.024, n=6, phase=0.5236, color=c_wood)
        # 柄尾铁箍 + 握把缠绳
        b.prism(6, 0.028, -dn - 0.006, -dn + 0.036, phase=0.5236, color=c_steel_d)
        for dz in (-0.05, 0.09):
            b.ring(6, 0.024, 0.031, dz - 0.016, dz + 0.016, phase=0.5236,
                   color=c_wood_d)
        hz = up - 0.020
        # 斧銎（套柄的方箍）
        b.bvbox(0.062, 0.078, 0.128, at=(0.004, 0, hz), bevel=0.008,
                color=c_steel_d)
        # 斧身：内端窄高、外端宽矮（外张的"扇"），下缘略垂成小胡须
        x0, x1 = 0.030, 0.168
        v = [(x0, -0.030, hz - 0.056), (x0, 0.030, hz - 0.056),
             (x0, 0.030, hz + 0.056), (x0, -0.030, hz + 0.056),
             (x1, -0.013, hz - 0.082), (x1, 0.013, hz - 0.082),
             (x1, 0.013, hz + 0.070), (x1, -0.013, hz + 0.070)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7),
             (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        b.add(v, f, color=c_steel)
        # 刃口亮钢条
        b.bvbox(0.024, 0.030, 0.158, at=(x1 - 0.010, 0, hz - 0.006),
                bevel=0.005,
                color=_c(pal, "steel_bright", _c(pal, "metal_edge", "#B5BDC7")))
        # 背面小锤头（短方头，不是尖锤 —— 尖的就变战斧了）
        b.bvbox(0.070, 0.056, 0.072, at=(-0.046, 0, hz + 0.020), bevel=0.008,
                color=c_iron)

    elif style == "bearded_axe":
        up = L * (1.0 - grip_frac)
        dn = L * grip_frac
        # 斧柄（粗，铁箍两道）
        b.beam((0, 0, -dn), (0, 0, up), 0.034, n=6, color=c_wood)
        b.prism(6, 0.038, -dn - 0.008, -dn + 0.055, color=c_iron)
        for dz in (-0.12, 0.16):
            b.ring(6, 0.034, 0.044, dz - 0.020, dz + 0.020, color=c_iron)
        # 斧头：套筒 + 向外展开的"胡须"斧身（刃口在 +X，胡须朝下）
        head_z = up + 0.020
        b.bvbox(0.080, 0.100, 0.190, at=(0, 0, head_z), bevel=0.010,
                color=c_iron)
        # 斧身：内端（贴柄）y ±0.052 / z -0.075..+0.085；外端 y ±0.016 /
        # z -0.190..+0.135 —— 外端更高更长，下缘就是"胡须"
        x0, x1 = 0.036, 0.238
        v = [(x0, -0.052, head_z - 0.075), (x0, 0.052, head_z - 0.075),
             (x0, 0.052, head_z + 0.085), (x0, -0.052, head_z + 0.085),
             (x1, -0.016, head_z - 0.190), (x1, 0.016, head_z - 0.190),
             (x1, 0.016, head_z + 0.135), (x1, -0.016, head_z + 0.135)]
        f = [(0, 3, 2, 1), (4, 5, 6, 7),
             (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        b.add(v, f, color=c_steel)
        # 刃口压钢条（外端一条更亮的窄面，让"刃"读出来）
        b.bvbox(0.034, 0.034, 0.336, at=(x1 - 0.014, 0, head_z - 0.026),
                bevel=0.006,
                color=_c(pal, "steel_bright", _c(pal, "metal_edge", "#B5BDC7")))
        # 背面尖锤（向外 -X 收尖，剪影左右不对称才像"战"斧）
        b.beam((-0.030, 0, head_z + 0.030), (-0.150, 0, head_z - 0.034),
               0.044, n=4, phase=0.7854, r_top=0.008, color=c_iron)

    else:
        raise ValueError("未知兵器样式：%r" % (style,))

    b.pop(m)
    return b


# ===========================================================================
# Batch 2.2 · 豺狼人（Gnoll）—— 26/27 骨借壳 · 方块化鬣狗
# ===========================================================================
#
# 造型判据（方块人两条 + 豺狼人两条）
# ---------------------------------------------------------------------------
#   1. 截面是直角多边形、着色是平面（同方块人）；
#   2. 头是「长吻 + 斜坡眉脊 + 立耳」的鬣狗头，**不是**方块人的方头 ——
#      方头 + 兽耳会读成「戴了耳朵帽子的人」；
#   3. 腿是趾行：thigh → shin 后折 → pastern 竖 → paw 前伸，四段缺一不可，
#      少一段就退回「直立柱 + 大脚」；
#   4. 尾是两段蓬松块（tail_01/tail_02），不是一根棍。
#
# ★ 尺度策略（这条决定了 4 件能不能同高不同型）
# ---------------------------------------------------------------------------
# 几何一律在 **Donor 原尺度** 下建，导出前对「骨架 rest + 顶点」同步乘 k，
# 使总高命中 SPEC。等比缩放是**相似变换**：骨骼动画只有旋转（无量纲）+ 绝对位移，
# 所以缩放后的姿势与原件几何完全相似，动画依然成立。
# 单独挪某一根骨（改比例）才会脱节 —— 这两件事不是一回事。
#
# ★ 头部位移（SPEC 硬指标）
# ---------------------------------------------------------------------------
# 整颗头相对 head 骨 pivot 偏移 **+0.04 m（+Y 前）/+0.03 m（+Z 上）**，
# 并把下颚底面收窄成倒角，保证 idle / attack / roar 时吻部不插进胸口。

#: SPEC 硬指标：头部相对 head 骨 pivot 的偏移（米）
GNOLL_HEAD_OFFSET = (0.0, 0.04, 0.03)


def _orient_out(verts, faces):
    """把凸体的面统一朝外（面形心 − 体心 点乘 法线 < 0 就翻）。"""
    c0 = Vector((0.0, 0.0, 0.0))
    for v in verts:
        c0 += Vector(v)
    c0 /= float(max(len(verts), 1))
    out = []
    for f in faces:
        n = Vector((0.0, 0.0, 0.0))
        c = Vector((0.0, 0.0, 0.0))
        for i, idx in enumerate(f):
            a = Vector(verts[idx])
            bb = Vector(verts[f[(i + 1) % len(f)]])
            n += a.cross(bb)
            c += a
        c /= float(len(f))
        if n.dot(c - c0) < 0.0:
            f = tuple(reversed(f))
        out.append(tuple(f))
    return out


def p_frustum_y(w0, h0, w1, h1, y0, y1, cz0=0.0, cz1=0.0, open0=False):
    """沿 **+Y** 的矩形棱台（吻部 / 披风 / 爪掌 / 嘴腔）。8 顶点 / 12 tri。

    `cz0/cz1` 是两端截面的**绝对中心高度** —— 吻部要往下压、爪要往前探，
    都靠这两个数给"斜着长"的读感；用旋转矩阵去凑会把宽度一起转歪。

    `open0=True` 时**不封 y0 端**（只剩 4 面侧壁 + 后盖）：
    嘴腔必须这么做 —— 封上就是一块贴在脸上的黑板，里面的舌头和獠牙全被挡住
    （实测：老大那张嘴最后只剩一条黑缝）。
    """
    hw0, hh0, hw1, hh1 = w0 * 0.5, h0 * 0.5, w1 * 0.5, h1 * 0.5
    v = [(-hw0, y0, cz0 - hh0), (hw0, y0, cz0 - hh0),
         (hw0, y0, cz0 + hh0), (-hw0, y0, cz0 + hh0),
         (-hw1, y1, cz1 - hh1), (hw1, y1, cz1 - hh1),
         (hw1, y1, cz1 + hh1), (-hw1, y1, cz1 + hh1)]
    f = [(4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    if not open0:
        f.insert(0, (0, 3, 2, 1))
    return v, f


def p_extrude_xz(pts, y0, y1):
    """把 XZ 平面的**简单多边形**沿 Y 挤出（刀身 / 骨刃 / 战旗缺口）。

    `pts` 按 (x, z) 给；内部自动统一成逆时针，绕向**不靠手推** ——
    带缺口的刃口一定是凹多边形，靠"体心点乘"那种凸体判据会翻错面。
    """
    pts = list(pts)
    area = 0.0
    for i in range(len(pts)):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % len(pts)]
        area += x0 * z1 - x1 * z0
    if area < 0.0:
        pts.reverse()
    n = len(pts)
    v = [(x, y0, z) for (x, z) in pts] + [(x, y1, z) for (x, z) in pts]
    f = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    for i in range(n):
        j = (i + 1) % n
        f.append((i, n + i, n + j, j))
    return v, f


def beam_frame(p0, p1, up=(0.0, 1.0, 0.0)):
    """局部 +Z → p0→p1 的正交基矩阵 + 长度（**不用 rotation_difference**）。

    为什么不用 `beam_matrix`：`rotation_difference` 给的是"最小旋转"，
    对近似竖直向下的肢体会绕出一个不可预期的 roll —— 方块肢体是矩形截面，
    roll 一歪，四个角就转到正面，读成"被拧过的毛巾"。
    这里显式给 up，横轴 = up × 轴向，永远水平。
    """
    a, bb = Vector(p0), Vector(p1)
    d = bb - a
    L = d.length
    if L < 1e-9:
        return Matrix.Translation(a), 1e-6
    z = d / L
    x = Vector(up).cross(z)
    if x.length < 1e-6:
        x = Vector((1.0, 0.0, 0.0)).cross(z)
        if x.length < 1e-6:
            x = Vector((0.0, 0.0, 1.0)).cross(z)
    x.normalize()
    y = z.cross(x)
    m = Matrix.Translation(a) @ Matrix((x, y, z)).transposed().to_4x4()
    return m, L


def rig_points(arm) -> dict:
    """骨架 rest 真值：{骨名: {"head": V, "tail": V, "len": float}}。

    零件一律按**实测骨节**摆，不写死数字 —— Donor 换版本时脚本不会悄悄错位。
    """
    out = {}
    for bn in arm.data.bones:
        out[bn.name] = {"head": bn.head_local.copy(),
                        "tail": bn.tail_local.copy(),
                        "len": float(bn.length)}
    return out


def scale_armature_rest(arm, k: float) -> None:
    """把骨架 rest **整体等比**缩放 k（head/tail 同乘）。

    先摘 `use_connect`：连着父骨的子骨在 EDIT 模式下会把 head 强行吸回父骨 tail，
    按任意顺序写 head/tail 会得到"只缩了部分骨"的错骨架。
    """
    if arm is None or arm.type != "ARMATURE":
        return
    k = float(k)
    if abs(k - 1.0) < 1e-9:
        return
    ensure_object_mode()
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    ebs = list(arm.data.edit_bones)
    conn = [(eb.name, eb.use_connect) for eb in ebs]
    for eb in ebs:
        eb.use_connect = False
    for eb in ebs:
        eb.head = eb.head * k
        eb.tail = eb.tail * k
    for name, c in conn:
        eb = arm.data.edit_bones.get(name)
        if eb is not None:
            eb.use_connect = c
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()


def scale_mesh_verts(objs, k: float) -> None:
    """顶点同乘 k（物体变换保持恒等，SCALE_CLEAN 不破）。"""
    k = float(k)
    if abs(k - 1.0) < 1e-9:
        return
    for o in objs:
        if o.type != "MESH":
            continue
        for v in o.data.vertices:
            v.co = v.co * k
        o.data.update()


# ---- Builder 追加方法（同样只 monkey-patch，不重定义类）----

def _b_frustum_y(self, w0, h0, w1, h1, y0, y1, cz0=0.0, cz1=0.0,
                 at=(0, 0, 0), zone=MAT_MAIN, color=None):
    return self.add(*p_frustum_y(w0, h0, w1, h1, y0, y1, cz0, cz1),
                    zone=zone, color=color, matrix=mat_trs(at))


def _b_extrude(self, pts, y0, y1, at=(0, 0, 0), zone=MAT_MAIN, color=None):
    return self.add(*p_extrude_xz(pts, y0, y1), zone=zone, color=color,
                    matrix=mat_trs(at))


def _b_btaper(self, p0, p1, w0, d0, w1=None, d1=None, up=(0.0, 1.0, 0.0),
              zone=MAT_MAIN, color=None, ext0=0.0, ext1=0.0):
    """沿 p0→p1 的矩形棱台（肢体/尾/杆）。ext* 让件两端越出骨节一点，
    盖住关节缝 —— 但**不许**越出到别的骨节上去（那就成软蒙皮了）。"""
    a, bb = Vector(p0), Vector(p1)
    d = bb - a
    L = d.length
    if L < 1e-9:
        return self
    u = d / L
    m, _ = beam_frame(a - u * float(ext0), bb + u * float(ext1), up)
    L2 = L + float(ext0) + float(ext1)
    w1 = w0 if w1 is None else w1
    d1 = d0 if d1 is None else d1
    return self.add(*p_taper_box(w0, d0, w1, d1, 0.0, L2),
                    zone=zone, color=color, matrix=m)


Builder.frustum_y = _b_frustum_y
Builder.extrude = _b_extrude
Builder.btaper = _b_btaper


# ---- Builder 追加：YZ 挤出（刃口朝局部 +Y 的刃身专用）----

def p_extrude_yz(pts, x0, x1):
    """把 **YZ** 平面的简单多边形沿 X 挤出（刃身 / 骨刃 / 战旗缺口）。

    与 `p_extrude_xz` 同一套绕向推导：这里 `pts` 按 (y, z) 给、沿 X 挤出，
    所以"逆时针"= 面法线朝 **+X**，x0 端盖反向。
    ★ 兵器一律"**刃口朝局部 +Y**"，所以刃身剖面必须在 YZ 平面里画。
    """
    pts = list(pts)
    area = 0.0
    for i in range(len(pts)):
        y0, z0 = pts[i]
        y1, z1 = pts[(i + 1) % len(pts)]
        area += y0 * z1 - y1 * z0
    if area < 0.0:
        pts.reverse()
    n = len(pts)
    v = [(x0, y, z) for (y, z) in pts] + [(x1, y, z) for (y, z) in pts]
    f = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        f.append((i, j, n + j, n + i))
    return v, f


def _b_extrude_yz(self, pts, x0, x1, at=(0, 0, 0), rot=(0, 0, 0),
                  zone=MAT_MAIN, color=None):
    return self.add(*p_extrude_yz(pts, x0, x1), zone=zone, color=color,
                    matrix=mat_trs(at, rot))


Builder.extrude_yz = _b_extrude_yz


# ===========================================================================
# Batch 2.2-R · 豺狼人（Gnoll）—— 26/27 骨借壳 · 骨对齐方块鬣狗
# ===========================================================================
#
# 造型判据（方块人两条 + 豺狼人两条）
# ---------------------------------------------------------------------------
#   1. 截面是直角多边形、着色是平面（同方块人）；
#   2. 头是「长吻 + 斜坡眉脊 + 立耳」的鬣狗头，**不是**方块人的方头；
#   3. 腿是趾行：thigh → shin 后折 → pastern 竖 → paw 前伸，四段缺一不可；
#   4. 尾是两段蓬松块（tail_01/tail_02），不是一根棍。
#
# ★ 这一版唯一的架构改动（也是上一版翻车的地方）
# ---------------------------------------------------------------------------
# 躯干/四肢/尾**全部**走 `wi_rig_utils.build_bone_aligned_box()`：截面沿**真实骨轴**
# 生长，滚转取骨自带矩阵再朝水平归一。上一版躯干是按 z 值摆的轴对齐方盒，
# 四肢走 `beam_frame(up=+Y)`，shin 的后折把矩形截面拧成了菱形 —— 于是
# "驼背一块砖 + 四条拧过的毛巾"。骨对齐之后，idle 第 0 帧自然就是弓背猛兽。
#
# ★ 兵器（WEAPON_GRIP_LOCK）
# ---------------------------------------------------------------------------
# 每把兵器的局部原点 = **握把中心**，局部 +Z = 杆/刃走向，局部 +Y = 刃口。
# 握点平面上**必有一圈半径 ≤ 3.4cm 的顶点**（`_grip_collar`），
# 这是 `WEAPON_GRIP_LOCK ≤ 0.04m` 的几何保证 —— 不是靠"看着像握着"。
#
# ★ 尺度策略
# ---------------------------------------------------------------------------
# 几何一律在 Donor 原尺度下建，导出前对「骨架 rest + 顶点」同步乘 k（相似变换）。

import wi_rig_utils as R  # noqa: E402  （本文件已在顶部从它导入常量，无循环风险）

#: SPEC 硬指标：头部相对 head 骨 pivot 的偏移（米）—— +4cm 前 / +3cm 上
GNOLL_HEAD_OFFSET = (0.0, 0.04, 0.03)

#: 头骨几何顶端相对 oz 的高度（含立耳尖）；头饰在此之上叠加
GNOLL_SKULL_TOP = 0.344


# ---------------------------------------------------------------------------
# 骨对齐体块：Builder 侧的唯一入口
# ---------------------------------------------------------------------------

def bone_box(b, arm, bone: str, w: float, d: float, pad_head: float = 0.03,
             pad_tail: float = 0.02, taper_tail: float = 0.9,
             taper_head: float = 1.0, shift=(0.0, 0.0, 0.0),
             zone: str = MAT_MAIN, color=None):
    """把一段"严格沿骨轴"的矩形棱台画进 Builder `b`。

    `shift` 在**骨局部空间**里给：+X 宽度方向、+Y 骨轴方向、+Z 深度方向。
    对竖直骨（脊柱），局部 +Z ≈ **世界 −Y（背后）** —— 背部隆起就往 +Z 推。
    """
    if arm is None:
        raise ValueError("bone_box 需要 Donor 骨架对象（读骨滚转）")
    g = R.build_bone_aligned_box(arm, bone, w, d, pad_head=pad_head,
                                 pad_tail=pad_tail, taper_tail=taper_tail,
                                 taper_head=taper_head, shift=shift)
    return b.add(g["verts"], g["faces"], zone=zone, color=color,
                 matrix=g["matrix"])


def _head_top_z(hb) -> float:
    """头骨几何最高点（含耳尖），供头饰对照。"""
    return hb.z + GNOLL_HEAD_OFFSET[2] + GNOLL_SKULL_TOP


# ---------------------------------------------------------------------------
# 发光兽眼（6 件全部必装）
# ---------------------------------------------------------------------------

def build_gnoll_glowing_eyes(head_ref, eye_hex: str, emission_strength: float = 2.8,
                             hide_left: bool = False, hide_right: bool = False,
                             mats: dict = None, bulk: float = 1.0,
                             socket_color: str = "#160E0A",
                             glow_color: str = "#FFFFFF",
                             at=None, size=None):
    """深陷眼窝 + **3D 倒角兽眼块**（自发光槽）。

    参数
    ----
    head_ref : head 骨 head 的世界坐标（Vector）。**不要**传已经加过偏移的点。
    eye_hex  : 自发光颜色（材质由 `create_palette_materials(emission_hex=...)` 给；
        这里只决定**顶点色**，用来在没装发光材质时也能读出色相）。
    hide_left / hide_right : 遮住 **−X**（角色左）/ **+X**（角色右）那只眼 ——
        斥候的独眼靠它。注意"镜头面对哪一侧"由 `--facing` 决定：
        `--facing left` 时相机在 −X，**近侧是 −X**，所以要遮的是 +X（hide_right）。
    at / size : 头饰把眼窝整体挪走/改大时用（骷髅面罩、铁半盔）。

    返回 Builder（绑 head 骨）。眼块**故意比眼窝小 1cm、并往前探 1.2cm**：
    在 256 px 上这条亮线就是这张脸唯一的活气。
    """
    pal_bulk = float(bulk)
    b = Builder("glow_eyes", mats=mats)
    hb = Vector(head_ref)
    oy = hb.y + GNOLL_HEAD_OFFSET[1]
    oz = hb.z + GNOLL_HEAD_OFFSET[2]
    B = pal_bulk
    if at is not None:
        oy += float(at[0])
        oz += float(at[1])
    sw, sh, sd = (0.076 * B, 0.048, 0.032) if size is None else tuple(size)
    ew, eh, ed = sw * 0.74, sh * 0.72, sd * 0.80
    c_socket = hex_to_rgba(socket_color)[:3]
    try:
        c_eye = hex_to_rgba(eye_hex)[:3]
    except Exception:
        c_eye = hex_to_rgba(glow_color)[:3]
    # ★ 眼块必须比眉脊前脸**再往前**探 2cm：眉脊的厚度是 0.078*B，
    #   体型系数一大（酋长 B=1.30）眉脊前脸就盖住固定的眼块位置，
    #   "3.8 强度熔红眼"在渲染里一个像素都不剩（实测踩过）。所以眼睛的 y
    #   由眉脊前脸**算出来**，不是写死的。
    y_brow_front = oy + 0.132 + 0.039 * B
    sd = sd * B
    for s, hide in ((-1.0, hide_left), (1.0, hide_right)):
        if hide:
            continue
        x = s * 0.078 * B
        y_socket = y_brow_front + 0.004
        y_eye = y_brow_front + 0.022
        b.box(sw, sd, sh, at=(x, y_socket, oz + 0.170), color=c_socket)
        # 眼上沿亮边（眉脊下缘高光，把深眼窝托出来）
        b.box(sw * 1.05, 0.016 * B, 0.010, at=(x, y_socket - 0.004, oz + 0.196),
              color=hex_to_rgba("#B98A5E")[:3])
        # 3D 倒角眼块（自发光）—— 斜切 = 凶
        b.add(*p_bevel_box(ew, ed, eh, 0.005), zone=MAT_GLOW, color=c_eye,
              matrix=mat_trs((x, y_eye, oz + 0.169), (0.0, s * 9.0, 0.0)))
        # 眉骨内侧的暗三角（把"怒"钉在眼内角）
        b.box(0.016 * B, 0.014, 0.020,
              at=(s * 0.046 * B, y_socket - 0.002, oz + 0.198), color=c_socket)
    # 鼻梁暗条（连起两只眼，读成"眼罩"而不是"两个洞"）
    b.box(0.032 * B, 0.018 * B, 0.032,
          at=(0.0, y_brow_front + 0.004, oz + 0.168), color=c_socket)
    return b


# ---------------------------------------------------------------------------
# 鬣狗头
# ---------------------------------------------------------------------------

def _gnoll_head(b, hb, pal, B: float = 1.0, opts: dict = None, mats=None):
    """方块鬣狗头（绑 head 骨）：颅骨 / 斜坡眉脊 / 长吻 / 下颚 / 立耳 / 发光眼。

    ★ 竖向秩序（从 head pivot 起算，已含 +3cm 抬头）：
        颅骨 0.054~0.222 ｜ 眼窝 0.144~0.192 ｜ 眉脊 0.191~0.241
        上吻顶 0.132（**必须低于眼窝底**）｜ 下颚 −0.016~0.033 ｜ 耳尖 0.334
      第一版把眼放在 0.134、吻顶 0.166 —— 眼窝被吻部整个包住，256 px 上
      就是"一张没有眼睛的狗脸"。这条秩序是硬约束，不是审美微调。
    """
    opts = opts or {}
    c_fur = _c(pal, "fur", "#7A4E2E")
    c_hi = _c(pal, "fur_hi", "#9C6B42")
    c_dk = _c(pal, "fur_dark", "#452818")
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_dark = hex_to_rgba("#160E0A")[:3]
    oy = hb.y + GNOLL_HEAD_OFFSET[1]
    oz = hb.z + GNOLL_HEAD_OFFSET[2]

    # ---- 颅骨（窄、深：宽 0.236 / 深 0.250；宽了读成"熊"）----
    b.bvbox(0.262 * B, 0.276 * B, 0.180, at=(0.0, oy + 0.014, oz + 0.140),
            bevel=0.012, color=c_fur)
    # 枕部（后脑压暗一档）
    b.bvbox(0.222 * B, 0.086 * B, 0.162, at=(0.0, oy - 0.126, oz + 0.120),
            bevel=0.010, color=c_dk)
    # ---- 颊部（撑住下颌关节）+ 颊侧鬃 ----
    for s in (-1, 1):
        b.bvbox(0.092 * B, 0.168 * B, 0.114, at=(s * 0.094 * B, oy + 0.050,
                                               oz + 0.084), bevel=0.008,
                color=c_fur)
        b.beam((s * 0.104 * B, oy + 0.056, oz + 0.074),
               (s * 0.146 * B, oy + 0.014, oz + 0.030),
               0.040 * B, n=4, phase=0.7854, r_top=0.008, color=c_dk)
    # ---- 眉脊：前伸的横梁（"凶"的唯一来源）----
    b.bvbox(0.270 * B, 0.078 * B, 0.054, at=(0.0, oy + 0.132, oz + 0.222),
            bevel=0.008, color=c_hi)
    # ---- 上吻（前伸 0.29 m，宽 0.152→0.098，顶 0.132 低于眼窝底）----
    b.frustum_y(0.168 * B, 0.098 * B, 0.106 * B, 0.074 * B,
                oy + 0.118, oy + 0.372, oz + 0.090, oz + 0.078, color=c_hi)
    # 吻部下沿（压暗，把上吻与下颚分成两层）
    b.frustum_y(0.160 * B, 0.020 * B, 0.102 * B, 0.016 * B,
                oy + 0.124, oy + 0.364, oz + 0.042, oz + 0.040, color=c_fur)
    # 鼻梁亮面（正面看是"这条鼻梁把它读成狗而不是猪"）
    b.frustum_y(0.058 * B, 0.016 * B, 0.044 * B, 0.012 * B,
                oy + 0.126, oy + 0.358, oz + 0.142, oz + 0.126, color=c_hi)
    # ---- 鼻头 ----
    b.bvbox(0.086 * B, 0.048 * B, 0.050, at=(0.0, oy + 0.386, oz + 0.082),
            bevel=0.008, color=c_dark)
    # ---- 下颚：上宽下窄（SPEC：下颚底面必须收窄，否则一低头就插胸）----
    b.frustum_y(0.146 * B, 0.048 * B, 0.098 * B, 0.030 * B,
                oy + 0.092, oy + 0.336, oz + 0.010, oz + 0.002, color=c_dk)
    b.frustum_y(0.100 * B, 0.018 * B, 0.066 * B, 0.012 * B,
                oy + 0.102, oy + 0.316, oz - 0.018, oz - 0.018, color=c_dk)
    # ---- 獠牙：上 2 下 2，粗短（"4 chunky white fangs"）----
    fang_r = float(opts.get("fang_r", 0.024))
    for s in (-1, 1):
        b.cone(4, fang_r * B, 0.0, -0.062 * B,
               at=(s * 0.050 * B, oy + 0.268, oz + 0.040), phase=0.7854,
               color=c_bone)
        b.cone(4, fang_r * 0.72 * B, 0.0, 0.050 * B,
               at=(s * 0.042 * B, oy + 0.278, oz - 0.006), phase=0.7854,
               color=c_bone)
    # ---- 立耳：三角薄板（锥子会读成角）----
    # `ear_scale = 0` → 不画（兜帽把耳朵包进去；耳朵从布上戳出来就成"戴耳朵帽子"）
    ear_s = float(opts.get("ear_scale", 1.0))
    if ear_s > 0.05:
        for s in (-1, 1):
            x_in, x_out = s * 0.062 * B, s * 0.160 * B * ear_s
            x_tip = s * 0.132 * B * ear_s
            prof = [(x_in, oz + 0.196), (x_out, oz + 0.204),
                    (x_tip, oz + 0.196 + 0.148 * ear_s)]
            b.extrude(prof, oy - 0.052, oy + 0.010, color=c_fur)
            prof2 = [(x_in * 0.94, oz + 0.206), (x_out * 0.90, oz + 0.212),
                     (x_tip * 0.94, oz + 0.196 + 0.130 * ear_s)]
            b.extrude(prof2, oy + 0.012, oy + 0.022, color=c_dk)
    # ---- 颈背鬃毛（3 丛，往后下方倒）----
    mane_n = int(opts.get("mane", 3))
    for i in range(mane_n):
        y0 = oy - 0.072 - 0.030 * i
        z0 = oz + 0.198 - 0.050 * i
        b.beam((0.0, y0, z0), (0.0, y0 - 0.082, z0 - 0.072),
               0.078 * B - 0.008 * i, n=4, phase=0.7854, r_top=0.010 * B,
               color=c_dk if i % 2 else c_fur)
    # ---- 发光兽眼（3D 倒角块 + 深眼窝）----
    eye_hex = opts.get("eye_hex") or "#FFB82E"
    eyes = build_gnoll_glowing_eyes(
        hb, eye_hex, emission_strength=float(opts.get("eye_emission", 2.6)),
        hide_left=bool(opts.get("hide_left", False)),
        hide_right=bool(opts.get("hide_right", False)),
        mats=mats, bulk=B,
        at=None if opts.get("eye_at") is None else opts.get("eye_at"),
        size=opts.get("eye_size"))
    b.merge(eyes)
    return b


# ---- Builder 追加：合并另一个 Builder（眼的子件并进头）----
def _b_merge(self, other):
    """把 `other` 的几何/材质分槽/顶点色并进 self（几何都在物体空间，无变换栈时安全）。"""
    base = len(self._verts)
    self._verts.extend(other._verts)
    for f in other._faces:
        self._faces.append(tuple(base + i for i in f))
    self._face_zone.extend(other._face_zone)
    self._face_color.extend(other._face_color)
    self._face_smooth.extend(other._face_smooth)
    return self


Builder.merge = _b_merge


# ---------------------------------------------------------------------------
# 底座：躯干 / 四肢 / 尾 / 爪（全部骨对齐）
# ---------------------------------------------------------------------------

def build_mc_gnoll_base(height_target: float, bulk_scale: float = 1.0,
                        palette: dict = None, donor_bones: dict = None,
                        mats: dict = None, opts: dict = None, arm=None):
    """26/27 骨豺狼人底座。返回 **{骨名: Builder}**（未 build、未绑定）。

    参数
    ----
    height_target : 目标总高（m）。只用来核对，真正缩放在导出前统一施加。
    bulk_scale    : 横向体量系数（斥候 0.86 / 掠夺者 1.22 / 酋长 1.30）。
    donor_bones   : `rig_points(armature)` 的产物。
    arm           : **Donor 骨架对象**（本版必需：骨对齐要读骨滚转）。
    opts
        mane       颈背鬃毛丛数（默认 3）
        paw_wraps  脚踝绑带（默认 True）
        back_hump  背部脊鬃（默认 True）
        eye_hex / eye_emission / hide_left / hide_right  发光兽眼
    """
    if arm is None:
        raise ValueError("build_mc_gnoll_base 需要 arm（Donor 骨架对象，读骨滚转用）")
    pal = palette or make_palette(fur="#7A4E2E", fur_hi="#9C6B42",
                                  fur_dark="#452818", bone="#D8CEB8")
    opts = opts or {}
    B = float(bulk_scale)
    rig = donor_bones or rig_points(arm)

    def g(name, which="head"):
        return rig[name][which]

    c_fur = _c(pal, "fur", "#7A4E2E")
    c_hi = _c(pal, "fur_hi", "#9C6B42")
    c_dk = _c(pal, "fur_dark", "#452818")
    c_iron = _c(pal, "iron", "#6E5142")
    c_steel = _c(pal, "steel", "#7C8188")
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_leather = _c(pal, "leather", "#4A3A2C")
    c_leather_d = _c(pal, "leather_dark", "#2A2018")
    c_dark = (0.028, 0.022, 0.018)

    z_hips = g("hips").z
    z_waist = g("spine").z
    z_chest = g("chest").z
    z_ctop = g("chest", "tail").z
    z_head = g("head").z
    hips_d = 0.300 * B

    out = {}

    def mk(bone):
        b = Builder("part_" + bone, mats=mats)
        out[bone] = b
        return b

    def bb(b, bone, w, d, ph=0.030, pt=0.020, tt=0.90, th=1.0, shift=None,
           zone=MAT_MAIN, color=None):
        return bone_box(b, arm, bone, w, d, pad_head=ph, pad_tail=pt,
                        taper_tail=tt, taper_head=th,
                        shift=shift or (0.0, 0.0, 0.0), zone=zone, color=color)

    # ---------------- hips：骨盆 + 腰带 + 缠腰布 ----------------
    b = mk("hips")
    bb(b, "hips", 0.412 * B, hips_d, ph=0.062, pt=0.010, tt=0.98, color=c_fur)
    # 胯下填充（两条腿之间不能透空）
    b.box(0.164 * B, 0.204 * B, 0.112 * B, at=(0, 0.0, z_hips - 0.034), color=c_dk)
    # 腰带：厚皮带 + 铁扣 + 铆钉
    b.bvbox(0.436 * B, 0.312 * B, 0.084, at=(0, 0.0, z_waist + 0.004),
            bevel=0.010, color=c_leather)
    b.bvbox(0.100, 0.028, 0.066, at=(0, 0.172 * B, z_waist + 0.004),
            bevel=0.006, color=c_iron)
    for s in (-1, 1):
        b.box(0.022, 0.016, 0.022, at=(s * 0.134, 0.168 * B, z_waist + 0.004),
              color=c_steel)
    # 缠腰布：前后两片（team 主承载），下缘 trim。★ 离体 +4cm（walk 21° 不顶穿）
    for sy in (-1, 1):
        y_out = sy * (hips_d * 0.5 + 0.046)
        mt = mat_trs((0.0, y_out, z_hips - 0.048), (sy * -5.0, 0.0, 0.0))
        b.add(*p_taper_box(0.316 * B, 0.030, 0.362 * B, 0.030, -0.184, 0.128),
              zone=MAT_TEAM, matrix=mt)
        mt2 = mat_trs((0.0, y_out + sy * 0.010, z_hips - 0.216),
                      (sy * -5.0, 0.0, 0.0))
        b.add(*p_taper_box(0.366 * B, 0.026, 0.358 * B, 0.026, -0.014, 0.014),
              zone=MAT_TRIM, matrix=mt2)
    # 侧片（3/4 视角才不是两片纸）
    for s in (-1, 1):
        b.box(0.028, 0.220 * B, 0.310, at=(s * 0.208 * B, 0.0, z_hips - 0.104),
              zone=MAT_TEAM)
    # 胯侧兽牙挂饰
    for s in (-1, 1):
        b.cone(4, 0.019, 0.0, -0.066, at=(s * 0.190 * B, 0.138 * B, z_waist - 0.030),
               phase=0.7854, color=c_bone)
    # 队色腰带衬（薄壁带，实心盒会把队色统计撑成 2.9 倍）
    b.band(0.444 * B, 0.320 * B, z_waist + 0.048, z_waist + 0.082,
           thick=0.008, zone=MAT_TEAM)

    # ---------------- spine：腰腹 ----------------
    b = mk("spine")
    bb(b, "spine", 0.360 * B, 0.276 * B, ph=0.020, pt=0.020, tt=1.16, color=c_fur)
    b.box(0.024, 0.014, 0.150, at=(0, 0.148 * B, (z_waist + z_chest) * 0.5),
          color=c_dk)

    # ---------------- chest：胸廓 + 肩轭 + 脊鬃 + 鬃领 ----------------
    b = mk("chest")
    bb(b, "chest", 0.420 * B, 0.298 * B, ph=0.010, pt=0.010, tt=1.10, color=c_fur)
    # 肩轭：上缘往内收（斜方肌坡），这是"驼背猛兽"的轮廓来源
    bb(b, "chest", 0.498 * B, 0.326 * B, ph=-0.148, pt=0.026, tt=0.86,
       color=c_dk)
    if opts.get("back_hump", True):
        # 脊鬃：沿背线三丛往下倒的硬毛（"前高后低"靠这三丛读出来；
        # 用一整块盒会在侧视图里变成"背后伸出来的一块砖"）
        for i, (dz, dy, ln) in enumerate(((0.052, -0.140, 0.150),
                                          (-0.026, -0.150, 0.165),
                                          (-0.104, -0.156, 0.150))):
            b.beam((0.0, dy * B, z_ctop + dz),
                   (0.0, (dy - ln) * B, z_ctop + dz - 0.052),
                   0.086 * B - 0.008 * i, n=4, phase=0.7854,
                   r_top=0.010, color=c_dk if i % 2 else c_fur)
    # 胸毛（前胸一片亮毛，把"胸"和"腹"分开）
    b.bvbox(0.222 * B, 0.038, 0.164 * B, at=(0.0, 0.170 * B, z_ctop - 0.104),
            bevel=0.010, color=c_hi)
    # 鬃领：围绕脖子根的一圈硬毛（绑 chest，不动头）
    for i in range(9):
        a = math.radians(-168.0 + 42.0 * i)
        bx = math.sin(a) * 0.134 * B
        by = math.cos(a) * 0.124 * B + 0.010
        b.beam((bx * 0.72, by * 0.72, z_ctop - 0.056),
               (bx * 1.14, by * 1.14, z_ctop + 0.014),
               0.050 * B, n=4, phase=0.7854, r_top=0.012 * B,
               color=c_dk if i % 2 else c_fur)
    # 皮甲束带（team + trim，交叉在胸口）
    b.box(0.066, 0.034, 0.286, at=(-0.116 * B, 0.166 * B, z_ctop - 0.150),
          rot=(0, 0, 16), zone=MAT_TEAM)
    b.box(0.066, 0.034, 0.286, at=(0.116 * B, 0.166 * B, z_ctop - 0.150),
          rot=(0, 0, -16), zone=MAT_TEAM)
    b.bvbox(0.090, 0.034, 0.068, at=(0.0, 0.186 * B, z_ctop - 0.236),
            bevel=0.006, zone=MAT_TRIM)

    # ---------------- neck：颈块 + 毛颈圈（头与胸的过渡体）----------------
    b = mk("neck")
    bb(b, "neck", 0.198 * B, 0.202 * B, ph=-0.004, pt=0.028, tt=0.96, color=c_fur)
    for i in range(3):
        zz = z_ctop + 0.004 + 0.042 * i
        b.beam((0.0, -0.096 - 0.010 * i, zz),
               (0.0, -0.170 - 0.012 * i, zz + 0.034),
               0.070 - 0.008 * i, n=4, phase=0.7854, r_top=0.012, color=c_dk)

    # ---------------- head ----------------
    b = mk("head")
    _gnoll_head(b, g("head"), pal, B=B, opts=opts, mats=mats)

    # ---------------- shoulder：肩毛垫 ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("shoulder_" + sfx)
        sh = g("shoulder_" + sfx)
        # 肩头帽：轴对齐（这块是"盖在肩上"，不是"长在骨头上"，
        # 用骨对齐会把 25cm 高的板竖到下颌以上，头就被吞掉了）
        b.bvbox(0.232 * B, 0.286 * B, 0.124, at=(s * 0.196 * B, -0.004,
                                               sh.z - 0.040),
                bevel=0.012, color=c_fur)
        # 肩头一撮往外挑的毛（不是往上扎 —— 往上扎会顶到耳线）
        for k in (-1, 0, 1):
            b.beam((s * (0.206 + 0.026 * k) * B, 0.0, sh.z - 0.014),
                   (s * (0.300 + 0.030 * k) * B, -0.024, sh.z - 0.052),
                   0.042 * B, n=4, phase=0.7854, r_top=0.007, color=c_dk)

    # ---------------- 上肢 ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("upperarm_" + sfx)
        bb(b, "upperarm_" + sfx, 0.176 * B, 0.190 * B, ph=0.030, pt=0.020,
           tt=0.88, color=c_fur)
        bb(b, "upperarm_" + sfx, 0.188 * B, 0.198 * B, ph=0.006, pt=-0.190,
           tt=1.0, color=c_dk)
        b = mk("forearm_" + sfx)
        bb(b, "forearm_" + sfx, 0.158 * B, 0.172 * B, ph=0.020, pt=0.010,
           tt=0.88, color=c_fur)
        # 皮护腕（team 细带 + 皮革主体）
        bb(b, "forearm_" + sfx, 0.164 * B, 0.178 * B, ph=-0.150, pt=0.010,
           tt=0.94, color=c_leather)
        bb(b, "forearm_" + sfx, 0.168 * B, 0.182 * B, ph=-0.126, pt=-0.156,
           tt=1.0, zone=MAT_TEAM)
        b = mk("hand_" + sfx)
        bb(b, "hand_" + sfx, 0.140 * B, 0.156 * B, ph=-0.010, pt=0.062,
           tt=0.94, color=c_dk)
        fr = R.bone_rest_frame(arm, "hand_" + sfx)
        hl = fr["length"]
        for k in (-1, 0, 1):
            b.add(*p_box(0.042 * B, 0.034, 0.040), color=c_dk,
                  matrix=fr["matrix"] @ Matrix.Translation(
                      Vector((k * 0.048 * B, hl * 0.62, 0.086 * B))))

    # ---------------- 下肢 ----------------
    for s, sfx in ((-1, "L"), (1, "R")):
        b = mk("thigh_" + sfx)
        bb(b, "thigh_" + sfx, 0.244 * B, 0.278 * B, ph=0.040, pt=0.020,
           tt=0.84, color=c_fur)
        # 大腿毛（一整块蓬松，盖住髋关节缝）
        bb(b, "thigh_" + sfx, 0.248 * B, 0.286 * B, ph=-0.072, pt=-0.250,
           tt=0.92, color=c_hi)
        b = mk("shin_" + sfx)
        bb(b, "shin_" + sfx, 0.186 * B, 0.202 * B, ph=0.020, pt=0.010,
           tt=0.72, color=c_fur)
        # 小腿毛箍（压在膝下）
        bb(b, "shin_" + sfx, 0.182 * B, 0.202 * B, ph=0.004, pt=-0.430,
           tt=1.0, color=c_dk)
        b = mk("foot_" + sfx)
        bb(b, "foot_" + sfx, 0.140 * B, 0.160 * B, ph=0.012, pt=-0.010,
           tt=0.92, color=c_dk)
        if opts.get("paw_wraps", True):
            bb(b, "foot_" + sfx, 0.162 * B, 0.182 * B, ph=-0.020, pt=-0.150,
               tt=1.0, color=c_leather)
            bb(b, "foot_" + sfx, 0.166 * B, 0.186 * B, ph=-0.018, pt=-0.070,
               tt=1.0, zone=MAT_TEAM)
        # ---- 爪掌（toe）：骨对齐横板 + 轴对齐掌垫（min_z 正好 0）----
        b = mk("toe_" + sfx)
        t0 = g("toe_" + sfx)
        t1 = g("toe_" + sfx, "tail")
        bb(b, "toe_" + sfx, 0.178 * B, 0.100 * B, ph=-0.030, pt=0.026,
           tt=1.0, shift=(0.0, 0.0, 0.021), color=c_dk)
        cx, cy = t0.x, (t0.y + t1.y) * 0.5 + 0.012
        b.box(0.154 * B, abs(t1.y - t0.y) + 0.070, 0.030,
              at=(cx, cy, 0.015), color=(0.018, 0.014, 0.011))
        for k in (-1, 0, 1):
            b.beam((cx + k * 0.058 * B, cy + 0.100, 0.050),
                   (cx + k * 0.066 * B, cy + 0.186, 0.018),
                   0.030, n=4, phase=0.7854, r_top=0.006, color=c_bone)
        b.beam((cx, cy - 0.128, 0.060), (cx, cy - 0.176, 0.026),
               0.024, n=4, phase=0.7854, r_top=0.005, color=c_bone)

    # ---------------- 尾（两段蓬松块）----------------
    for i, (bn, w0, w1, col) in enumerate((
            ("tail_01", 0.180, 0.156, c_fur),
            ("tail_02", 0.156, 0.070, c_dk))):
        b = mk(bn)
        bb(b, bn, w0 * B, w0 * B, ph=0.020, pt=0.020, tt=w1 / w0, color=col)
        t0 = g(bn)
        t1 = g(bn, "tail")
        for k in (-1, 1):
            mid = t0 + (t1 - t0) * (0.45 if i == 0 else 0.35)
            b.beam((mid.x, mid.y, mid.z),
                   (mid.x + k * 0.078, mid.y - 0.046, mid.z - 0.074),
                   w0 * 0.34 * B, n=4, phase=0.7854, r_top=0.006,
                   color=c_hi if i == 0 else col)

    # 空占位（导出前统一 bind，缺骨会 KeyError）
    for bone in ("root", "weapon_R", "weapon_L", "shield_L", "shield",
                 "cape", "toe_L", "toe_R"):
        if bone in rig and bone not in out:
            out[bone] = Builder("part_" + bone, mats=mats)

    out["__head_top__"] = _head_top_z(g("head"))
    return out


# ---------------------------------------------------------------------------
# 头饰（6 式，全部绑 head 骨）
# ---------------------------------------------------------------------------

def build_gnoll_headgear(style: str, palette: dict = None, mats: dict = None,
                         hb=None, bulk: float = 1.0, top_z: float = 0.0):
    """头饰 / 面罩 / 兜帽 / 王冠。返回 Builder（绑 head 骨）。

    `hb` = head 骨 head 的世界坐标；`top_z` 给了就把"最高的那件"顶到该高度，
    生成器用它把总高精确对到 SPEC（不靠手调）。
    """
    pal = palette or make_palette()
    b = Builder("helmet_" + style, mats=mats)
    B = float(bulk)
    c_fur = _c(pal, "fur", "#7A4E2E")
    c_hi = _c(pal, "fur_hi", "#9C6B42")
    c_dk = _c(pal, "fur_dark", "#452818")
    c_iron = _c(pal, "iron", "#6E5142")
    c_steel = _c(pal, "steel", "#7C8188")
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_leather = _c(pal, "leather", "#4A3A2C")
    c_leather_d = _c(pal, "leather_dark", "#2A2018")
    c_cloth = _c(pal, "cloth", "#4A4238")
    c_bronze = hex_to_rgba("#B0813C")[:3]
    c_dark = hex_to_rgba("#160E0A")[:3]
    oy = hb.y + GNOLL_HEAD_OFFSET[1]
    oz = hb.z + GNOLL_HEAD_OFFSET[2]
    cap = (top_z - oz) if top_z > 0.0 else 0.0

    def clamp(h):
        return min(h, cap - 0.002) if cap > 0.0 else h

    if style == "war_mohawk_ring":
        # ① 冠脊基座（一小条，让尖鬃"长在头上"而不是浮着）
        b.bvbox(0.070 * B, 0.320 * B, 0.028, at=(0.0, oy - 0.020, oz + 0.212),
                bevel=0.006, color=c_dk)
        # ② 莫西干尖鬃：沿颅顶中线 6 根，越高越靠前（剪影最强的一笔）
        for i, (dy, h) in enumerate(((0.106, 0.286), (0.044, 0.330),
                                     (-0.020, 0.352), (-0.084, 0.336),
                                     (-0.146, 0.306), (-0.204, 0.262))):
            hh = clamp(h)
            b.beam((0.0, oy + dy, oz + 0.198),
                   (0.0, oy + dy - 0.026, oz + hh),
                   0.052 - 0.004 * abs(i - 2), n=4, phase=0.7854,
                   r_top=0.007, color=c_hi if i % 2 else c_dk)
        # ③ 铜鼻环：横穿鼻中隔的环（挂在鼻头下，正面/侧面都读得出来）
        b.add(*p_ngon_ring(6, 0.028, 0.036, -0.006, 0.006),
              matrix=mat_trs((0.0, oy + 0.372, oz + 0.014), (90.0, 0.0, 0.0)),
              color=c_bronze)
        b.box(0.020, 0.026, 0.026, at=(0.0, oy + 0.358, oz + 0.050), color=c_bronze)
        # ④ 额中铁箍（压在眉脊上一道锈铁，正面一条横铁 = 军阶）
        b.bvbox(0.250 * B, 0.086 * B, 0.030, at=(0.0, oy + 0.130, oz + 0.238),
                bevel=0.006, color=c_iron)
        for s in (-1, 1):
            b.box(0.020, 0.018, 0.020, at=(s * 0.092 * B, oy + 0.170,
                                          oz + 0.238), color=c_steel)

    elif style == "scout_hood_patch":
        # ① 帽箍：一圈**厚布**包住整个颅骨（含耳根）—— 耳朵已由 ear_scale=0 关掉
        b.bvbox(0.296 * B, 0.316 * B, 0.132, at=(0, oy + 0.002, oz + 0.202),
                bevel=0.014, color=c_cloth)
        # ② 帽体：往后倒的四棱锥（兜帽的"尖"是剪影唯一的识别点）
        peak = clamp(0.344) if cap > 0.0 else 0.344
        # 帽尖往后倒（往后 9cm 才有"风帽尖"的侧影；正上方一个圆锥读成"尖顶头盔"）
        b.cone(4, 0.178 * B, oz + 0.232, oz + peak, at=(0, oy - 0.090, 0),
               phase=0.7854, color=c_cloth)
        # ③ 侧帘：两片布从帽箍垂到下颌（把脸"框"进兜帽里）
        for s in (-1, 1):
            b.bvbox(0.038, 0.226 * B, 0.196,
                    at=(s * 0.148 * B, oy + 0.010, oz + 0.116),
                    bevel=0.008, rot=(0, s * -6.0, 0), color=c_cloth)
        # ④ 前檐：压在眉脊上方，别把眼窝罩进阴影
        b.bvbox(0.268 * B, 0.070 * B, 0.026,
                at=(0, oy + 0.120, oz + 0.272), bevel=0.006, rot=(12, 0, 0),
                color=c_cloth)
        # ⑤ 队色缝线：帽箍下缘薄壁色带（压在眼睛**上方** 0.208~0.232）
        b.band(0.300 * B, 0.320 * B, oz + 0.208, oz + 0.232, thick=0.006,
               at=(0.0, oy + 0.002, 0.0), zone=MAT_TEAM)
        # ⑤b 帽口毛边（亮一档，把脸框出来）
        b.bvbox(0.272 * B, 0.032, 0.028, at=(0, oy + 0.126, oz + 0.256),
                bevel=0.005, color=c_hi)
        # ⑥ 帽尖后垂的破布尾
        b.beam((0.0, oy - 0.150, oz + 0.264), (0.0, oy - 0.226, oz + 0.176),
               0.070 * B, n=4, phase=0.7854, r_top=0.010, color=c_cloth)
        # ⑦ 眼罩：盖 **+X** 那只（--facing left 时相机在 −X，近侧 −X 留下发光独眼）
        b.bvbox(0.076 * B, 0.032, 0.070, at=(0.064 * B, oy + 0.154, oz + 0.168),
                bevel=0.006, rot=(0, 0, -7), color=c_leather_d)
        b.bvbox(0.026, 0.024, 0.026, at=(0.064 * B, oy + 0.174, oz + 0.204),
                bevel=0.004, color=c_bone)
        # ⑧ 斜绑带：从眼罩上缘绕到对侧颅顶
        b.beambox((0.088 * B, oy + 0.154, oz + 0.198),
                  (-0.100 * B, oy + 0.026, oz + 0.290),
                  0.038, 0.016, color=c_leather_d)
        b.beambox((0.088 * B, oy + 0.156, oz + 0.130),
                  (0.020 * B, oy + 0.184, oz + 0.046),
                  0.032, 0.014, color=c_leather_d)
        # ⑨ 颈后兜帽下摆（盖住后颈鬃）
        b.frustum_y(0.240 * B, 0.030, 0.300 * B, 0.026,
                    oy - 0.232, oy - 0.158, oz + 0.088, oz + 0.188,
                    color=c_cloth)

    elif style == "sentry_skull_mask":
        # ① 漂白颅骨面罩：罩住额头 + 眉 + 吻根（比头宽 3cm）
        b.bvbox(0.266 * B, 0.176 * B, 0.174, at=(0, oy + 0.092, oz + 0.214),
                bevel=0.012, color=c_bone)
        # ② 面罩下缘（压一条更暗的骨色，读"厚骨板"）
        b.bvbox(0.250 * B, 0.150 * B, 0.030, at=(0, oy + 0.086, oz + 0.132),
                bevel=0.006, color=c_bone)
        # ③ 鼻腔（两眼之间往下的黑三角位）
        b.box(0.046 * B, 0.030 * B, 0.052 * B,
              at=(0.0, oy + 0.182, oz + 0.146), color=c_dark)
        # ④ 骨鼻脊
        b.box(0.038 * B, 0.032 * B, 0.040 * B,
              at=(0.0, oy + 0.180, oz + 0.190), color=c_bone)
        # ⑥ 侧骨角：短、向上外挑（剪影的"尖"，不是"翅膀"）
        for s in (-1, 1):
            b.beam((s * 0.124 * B, oy + 0.020, oz + 0.250),
                   (s * 0.182 * B, oy - 0.038, oz + 0.300),
                   0.042 * B, n=4, phase=0.7854, r_top=0.008, color=c_bone)
        # ⑦ 绑带：一道深皮横带绕颅 + 额前窄带（把面罩"绑"在头上）
        b.box(0.272 * B, 0.244 * B, 0.026, at=(0, oy + 0.010, oz + 0.146),
              color=c_leather_d)
        b.beambox((-0.140 * B, oy + 0.166, oz + 0.252),
                  (0.140 * B, oy + 0.166, oz + 0.252),
                  0.028, 0.022, color=c_leather)
        # ⑧ 骨面裂纹
        b.box(0.010, 0.014, 0.066, at=(0.040, oy + 0.186, oz + 0.264),
              rot=(0, 14, 0), color=c_dark)

    elif style == "raider_iron_helm":
        # ① 锈铁半盔：扣在颅顶（宽 0.27，只到眉线）
        b.bvbox(0.272 * B, 0.280 * B, 0.128, at=(0, oy + 0.004, oz + 0.256),
                bevel=0.012, color=c_iron)
        # ② 眉板：比额头宽一截的前檐（俯视看是"一道铁眉"）
        b.bvbox(0.288 * B, 0.078 * B, 0.046, at=(0, oy + 0.116, oz + 0.214),
                bevel=0.008, color=c_iron)
        # ③ 铆钉（4 枚，凸在正面）
        for s in (-1, 1):
            for dz in (0.196, 0.238):
                b.box(0.022, 0.020, 0.022, at=(s * 0.104 * B, oy + 0.150, oz + dz),
                      color=c_steel)
        # ④ 中脊（盔顶一条锻铁脊，把"深色块"读成"铁盔"）
        b.bvbox(0.040 * B, 0.300 * B, 0.030, at=(0, oy - 0.010, oz + 0.320),
                bevel=0.006, color=c_steel)
        # ⑤ 双短铁角（向上外挑）
        for s in (-1, 1):
            b.beam((s * 0.112 * B, oy + 0.010, oz + 0.292),
                   (s * 0.178 * B, oy - 0.030, oz + 0.374),
                   0.040 * B, n=4, phase=0.7854, r_top=0.006, color=c_iron)
        # ⑥ 盔侧骨钉耳饰
        for s in (-1, 1):
            b.beam((s * 0.156 * B, oy + 0.004, oz + 0.180),
                   (s * 0.090 * B, oy + 0.004, oz + 0.180),
                   0.017, n=4, phase=0.7854, color=c_bone)

    elif style == "shaman_antler_crown":
        # ① 骨冠箍（压在眉脊上的一圈骨环，绑着羽毛）
        b.band(0.252 * B, 0.266 * B, oz + 0.196, oz + 0.228, thick=0.010,
               at=(0.0, oy + 0.004, 0.0), color=c_bone)
        # ② 鹿角：两根主枝 + 各两根分叉（宽、高、 unmistakable）
        for s in (-1, 1):
            base = (s * 0.096 * B, oy - 0.030, oz + 0.228)
            mid = (s * 0.152 * B, oy - 0.062, oz + 0.360)
            tip = (s * 0.186 * B, oy - 0.070, oz + clamp(0.470))
            b.beam(base, mid, 0.036 * B, n=4, phase=0.7854, r_top=0.026 * B,
                   color=c_bone)
            b.beam(mid, tip, 0.026 * B, n=4, phase=0.7854, r_top=0.008,
                   color=c_bone)
            # 前叉
            b.beam(mid, (s * 0.084 * B, oy + 0.030, oz + 0.444),
                   0.020 * B, n=4, phase=0.7854, r_top=0.006, color=c_bone)
            # 后叉
            b.beam(base, (s * 0.196 * B, oy - 0.120, oz + 0.300),
                   0.022 * B, n=4, phase=0.7854, r_top=0.006, color=c_bone)
        # ③ 分层部落羽：左右各 3 片，向后扇形张开（team 与 trim 交替）
        for s in (-1, 1):
            for k, (dz, ang, wdt) in enumerate(((0.238, 26.0, 0.070),
                                                (0.300, 42.0, 0.062),
                                                (0.356, 58.0, 0.054))):
                mt = mat_trs((s * 0.150 * B, oy - 0.108, oz + dz),
                             (0.0, s * ang, s * 18.0))
                b.add(*p_taper_box(wdt * 0.42, 0.016, wdt, 0.014, 0.0, 0.190),
                      zone=MAT_TEAM if k % 2 == 0 else MAT_TRIM, matrix=mt)
        # ④ 额前骨钉 + 战纹（把"萨满"钉在正面）
        for k in (-1, 0, 1):
            b.box(0.020, 0.020, 0.036, at=(k * 0.052 * B, oy + 0.168, oz + 0.232),
                  color=c_bone)

    elif style == "chieftain_warlord_crown":
        # ① 锻铁王冠：一圈厚铁箍 + 正面 V 形额板
        b.bvbox(0.300 * B, 0.300 * B, 0.078, at=(0, oy + 0.004, oz + 0.252),
                bevel=0.010, color=c_iron)
        # ★ 额板必须**整块在眼线以上**：放在 z+0.238 时它的下缘正好压住
        #   0.151~0.185 的发光眼，酋长头像变成"没有眼睛"（实测踩过）。
        b.add(*p_taper_box(0.116 * B, 0.040, 0.026 * B, 0.034, -0.040, 0.062),
              color=c_steel,
              matrix=mat_trs((0.0, oy + 0.162, oz + 0.292), (10.0, 0.0, 0.0)))
        for k in (-2, -1, 0, 1, 2):
            b.box(0.022, 0.022, 0.022, at=(k * 0.058 * B, oy + 0.166, oz + 0.288),
                  color=c_steel)
        # ② 巨型弯骨角：从冠侧向上外弯（三段，越往上越细）
        for s in (-1, 1):
            p0 = (s * 0.132 * B, oy + 0.010, oz + 0.276)
            p1 = (s * 0.212 * B, oy - 0.040, oz + 0.360)
            p2 = (s * 0.246 * B, oy - 0.126, oz + clamp(0.470))
            b.beam(p0, p1, 0.048 * B, n=4, phase=0.7854, r_top=0.034 * B,
                   color=c_bone)
            b.beam(p1, p2, 0.034 * B, n=4, phase=0.7854, r_top=0.006,
                   color=c_bone)
            # 角根铁箍
            b.ring(4, 0.042 * B, 0.054 * B, -0.014, 0.014,
                   at=p0, phase=0.7854, color=c_iron)
        # ③ 冠顶中脊骨刺（俯视也能读出"王"）
        b.beam((0.0, oy - 0.020, oz + 0.286),
               (0.0, oy - 0.060, oz + clamp(0.404)),
               0.040 * B, n=4, phase=0.7854, r_top=0.006, color=c_bone)

    else:
        raise ValueError("未知头饰样式：%r" % (style,))
    return b


# ---------------------------------------------------------------------------
# 颈披 / 肩披（绑 chest，不跟头转）
# ---------------------------------------------------------------------------

def build_gnoll_mantle(style: str, palette: dict = None, mats: dict = None,
                       rp=None, bulk: float = 1.0):
    """颈披 / 部落披肩 / 破布围巾。返回 Builder（绑 **chest** 骨）。

    为什么单独一层：披肩围的是**脖子根**，它属于躯干。绑 head 的话，
    idle 一转头整圈狼皮披肩就跟着甩 —— 上一版把鬃领绑 chest 是对的，
    这一版把"狼皮披肩 + 队色战披"也钉在 chest 上。
    """
    pal = palette or make_palette()
    b = Builder("mantle_" + style, mats=mats)
    B = float(bulk)
    c_fur = _c(pal, "fur", "#7A4E2E")
    c_hi = _c(pal, "fur_hi", "#9C6B42")
    c_dk = _c(pal, "fur_dark", "#452818")
    c_leather = _c(pal, "leather", "#4A3A2C")
    c_cloth = _c(pal, "cloth", "#4A4238")
    c_bone = _c(pal, "bone", "#D8CEB8")
    z_ctop = rp["chest"]["tail"].z
    z_neck = rp["neck"]["head"].z

    if style == "wolf_pelt_crimson":
        # ① 狼皮披肩：一圈厚毛（9 丛），从肩线一直铺到颈根
        for i in range(9):
            a = math.radians(-172.0 + 43.0 * i)
            bx = math.sin(a) * 0.196 * B
            by = math.cos(a) * 0.176 * B + 0.010
            b.beam((bx * 0.78, by * 0.78, z_ctop - 0.048),
                   (bx * 1.22, by * 1.22, z_ctop + 0.106),
                   0.086 * B, n=4, phase=0.7854, r_top=0.018,
                   color=c_dk if i % 2 else c_hi)
        # ② 队色战披：后颈一片垂布（离体 +4cm），下缘 trim
        mt = mat_trs((0.0, -0.256 * B, z_ctop - 0.120), (-6.0, 0.0, 0.0))
        b.add(*p_taper_box(0.400 * B, 0.030, 0.452 * B, 0.030, -0.240, 0.096),
              zone=MAT_TEAM, matrix=mt)
        mt2 = mat_trs((0.0, -0.262 * B, z_ctop - 0.372), (-6.0, 0.0, 0.0))
        b.add(*p_taper_box(0.456 * B, 0.026, 0.436 * B, 0.026, -0.016, 0.016),
              zone=MAT_TRIM, matrix=mt2)
        # ③ 前胸两片狼皮（交叠，露出下面的胸毛）
        for s in (-1, 1):
            mt = mat_trs((s * 0.140 * B, 0.208 * B, z_ctop - 0.128),
                         (6.0, 0.0, s * -8.0))
            b.add(*p_taper_box(0.220 * B, 0.030, 0.180 * B, 0.026, -0.146, 0.072),
                  color=c_dk if s < 0 else c_hi, matrix=mt)
        # ④ 肩扣（两枚铁扣）
        for s in (-1, 1):
            b.bvbox(0.070, 0.040, 0.062, at=(s * 0.172 * B, 0.070, z_ctop + 0.030),
                    bevel=0.006, zone=MAT_TRIM)

    elif style == "tribal_shawl":
        # ① 皮布披肩：斜搭在左肩（萨满的"不整齐"）
        mt = mat_trs((0.0, 0.004, z_ctop - 0.010), (0.0, 0.0, 0.0))
        b.add(*p_taper_box(0.560 * B, 0.420 * B, 0.600 * B, 0.440 * B,
                           -0.058, 0.020), color=c_leather, matrix=mt)
        # ② 队色滚边（下缘一圈薄壁带，+4cm 外扩）
        b.band(0.588 * B, 0.448 * B, z_ctop - 0.086, z_ctop - 0.058,
               thick=0.010, zone=MAT_TEAM)
        # ③ trim 流苏（前缘 5 段，长短不一）
        for k in (-2, -1, 0, 1, 2):
            mt = mat_trs((k * 0.098 * B, 0.226 * B, z_ctop - 0.092),
                         (8.0, 0.0, 0.0))
            b.add(*p_taper_box(0.048, 0.014, 0.028, 0.012, -0.150 - 0.02 * (k % 2),
                               0.010), zone=MAT_TRIM, matrix=mt)
        # ④ 骨饰项链（5 枚，挂在胸前）
        for k in (-2, -1, 0, 1, 2):
            b.cone(4, 0.018, 0.0, -0.062 - 0.014 * (2 - abs(k)),
                   at=(k * 0.056 * B, 0.212 * B, z_ctop - 0.048), phase=0.7854,
                   color=c_bone)
            b.box(0.012, 0.012, 0.020, at=(k * 0.056 * B, 0.208 * B,
                                          z_ctop - 0.034), color=c_dk)
        # ⑤ 肩头两撮羽（team/trim，跟头饰呼应）
        for s in (-1, 1):
            b.beam((s * 0.196 * B, 0.040, z_ctop + 0.020),
                   (s * 0.236 * B, -0.070, z_ctop + 0.196),
                   0.030, n=4, phase=0.7854, r_top=0.006,
                   color=c_hi if s > 0 else c_dk)

    elif style == "ragged_scarf":
        # ① 高领破围巾：绕颈一圈（team 主承载），前片下垂
        b.band(0.300 * B, 0.300 * B, z_ctop - 0.012, z_ctop + 0.086,
               thick=0.022, at=(0.0, 0.004, 0.0), zone=MAT_TEAM)
        mt = mat_trs((0.0, 0.196 * B, z_ctop - 0.156), (-8.0, 0.0, 0.0))
        b.add(*p_taper_box(0.196, 0.028, 0.150, 0.026, -0.190, 0.096),
              zone=MAT_TEAM, matrix=mt)
        b.add(*p_taper_box(0.152, 0.024, 0.146, 0.022, -0.206, -0.190),
              zone=MAT_TRIM, matrix=mt)
        # ② 骨珠项链（6 枚）
        for k in range(6):
            x = -0.132 + 0.053 * k
            b.box(0.022, 0.020, 0.022, at=(x, 0.192 * B,
                                          z_ctop - 0.096 - 0.008 * abs(k - 2.5)),
                  color=c_bone)
    else:
        raise ValueError("未知披肩样式：%r" % (style,))
    return b


# ---------------------------------------------------------------------------
# 护肩（绑 upperarm_L / upperarm_R）
# ---------------------------------------------------------------------------

def build_gnoll_pauldron(style: str, side: str = "L", palette: dict = None,
                         mats: dict = None, arm_pt=None, scale: float = 1.0):
    """护肩。返回 Builder —— **必须绑 upperarm_L/R，不许绑 chest**。

    `arm_pt` = upperarm 骨 head 的世界坐标（护肩的重量中心就在这个肩点）。
    """
    pal = palette or make_palette()
    s = -1.0 if side == "L" else 1.0
    sfx = "L" if s < 0 else "R"
    b = Builder("pauldron_%s_%s" % (style, sfx), mats=mats)
    sc = float(scale)
    c_iron = _c(pal, "iron", "#6E5142")
    c_steel = _c(pal, "steel", "#7C8188")
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_fur = _c(pal, "fur", "#7A4E2E")
    c_hi = _c(pal, "fur_hi", "#9C6B42")
    c_dk = _c(pal, "fur_dark", "#452818")
    c_leather_d = _c(pal, "leather_dark", "#2A2018")
    c_dark = hex_to_rgba("#160E0A")[:3]
    cx, cy, cz = arm_pt.x, arm_pt.y, arm_pt.z

    if style == "asym_bone_iron":
        # ★ 整块护肩往下压 5cm：肩点在 z=1.658、下颌底在 1.702 ——
        #   护肩一旦顶过下颌，侧视图里就变成"脸后面又长了一张带牙的嘴"（实测踩过）。
        # ① 主铁片（向外倾 10°，贴住肩头）
        b.bvbox(0.300 * sc, 0.322 * sc, 0.094 * sc,
                at=(cx + s * 0.058, cy + 0.006, cz - 0.028),
                bevel=0.012, rot=(0, s * 10.0, 0), color=c_iron)
        # ② 第二层（更外更低，叠层感来自错位）
        b.bvbox(0.262 * sc, 0.284 * sc, 0.066 * sc,
                at=(cx + s * 0.088, cy + 0.004, cz - 0.100),
                bevel=0.010, rot=(0, s * 18.0, 0), color=c_steel)
        # ③ 骨肋尖（三根往外**下**挑，"骨头当铆钉"）
        for k in (-1, 0, 1):
            b.beam((cx + s * 0.128 * sc, cy + k * 0.070 * sc, cz + 0.006),
                   (cx + s * 0.250 * sc, cy + k * 0.096 * sc, cz - 0.062),
                   0.028, n=4, phase=0.7854, r_top=0.006, color=c_bone)
        # ④ 皮带（把护肩"绑"在胳膊上）
        b.bvbox(0.034, 0.300 * sc, 0.056 * sc,
                at=(cx + s * 0.014, cy + 0.006, cz + 0.026),
                bevel=0.005, color=c_leather_d)
        b.box(0.038, 0.038, 0.038, at=(cx + s * 0.012, cy + 0.146 * sc,
                                      cz + 0.026), zone=MAT_TRIM)

    elif style == "dualspiked_fur_iron":
        # ① 蓬毛基座（宽到盖住肩窝）
        b.bvbox(0.420 * sc, 0.420 * sc, 0.230 * sc,
                at=(cx + s * 0.042, cy + 0.004, cz + 0.036),
                bevel=0.018, color=c_fur)
        # ② 毛尖（5 撮，往外挑）
        for k in (-2, -1, 0, 1, 2):
            b.beam((cx + s * 0.094 * sc, cy + k * 0.078 * sc, cz + 0.090),
                   (cx + s * (0.238 + 0.020 * abs(k)) * sc,
                    cy + k * 0.102 * sc, cz + 0.056 - 0.022 * abs(k)),
                   0.054, n=4, phase=0.7854, r_top=0.008,
                   color=c_hi if k % 2 else c_dk)
        # ③ 铁尖刺（3 根，向上外挑 —— 掠夺者的剪影就靠这三根）
        for k in (-1, 0, 1):
            b.beam((cx + s * 0.114 * sc, cy + k * 0.086 * sc, cz + 0.106),
                   (cx + s * 0.222 * sc, cy + k * 0.112 * sc, cz + 0.352),
                   0.038, n=4, phase=0.7854, r_top=0.005, color=c_steel)
        # ④ 队色战旗（两条垂布，挂在护肩后缘）
        for k in (-1, 1):
            mt = mat_trs((cx + s * 0.152 * sc, cy - 0.144 * sc, cz - 0.064),
                         (0, s * 6.0, 0))
            b.add(*p_taper_box(0.092, 0.026, 0.072, 0.026, -0.190, 0.040),
                  zone=MAT_TEAM, matrix=mt)
        # ⑤ trim 骨饰边
        b.bvbox(0.430 * sc, 0.430 * sc, 0.026 * sc,
                at=(cx + s * 0.042, cy + 0.004, cz - 0.090),
                bevel=0.005, zone=MAT_TRIM)

    elif style == "beast_skull":
        # ① 兽颅壳（正面朝外）：颧骨 + 吻 + 两只黑眼窝 + 双角
        b.bvbox(0.380 * sc, 0.344 * sc, 0.178 * sc,
                at=(cx + s * 0.058, cy + 0.010, cz + 0.014),
                bevel=0.016, color=c_bone)
        # 兽吻（沿 +Y 前伸；用 beam 走世界轴更稳）
        b.beam((cx + s * 0.052, cy + 0.150 * sc, cz + 0.052),
               (cx + s * 0.052, cy + 0.330 * sc, cz + 0.006),
               0.110 * sc, n=4, phase=0.7854, r_top=0.070 * sc, color=c_bone)
        for k in (-1, 1):
            b.box(0.070 * sc, 0.040, 0.060 * sc,
                  at=(cx + s * 0.052 + k * 0.096 * sc, cy + 0.196 * sc,
                      cz + 0.086), color=c_dark)
        # 双角（向后上弯）
        for k in (-1, 1):
            b.beam((cx + s * 0.052 + k * 0.150 * sc, cy + 0.010, cz + 0.146),
                   (cx + s * 0.052 + k * 0.226 * sc, cy - 0.150, cz + 0.268),
                   0.048 * sc, n=4, phase=0.7854, r_top=0.008, color=c_bone)
        # 绑带 + 铆钉
        b.bvbox(0.036, 0.360 * sc, 0.080 * sc,
                at=(cx + s * 0.010, cy + 0.010, cz + 0.150),
                bevel=0.005, color=c_leather_d)

    elif style == "tiered_spiked_iron":
        # ① 三层阶梯铁板（越往下越大）
        b.bvbox(0.320 * sc, 0.340 * sc, 0.090 * sc,
                at=(cx + s * 0.058, cy + 0.006, cz + 0.096),
                bevel=0.010, rot=(0, s * 10.0, 0), color=c_steel)
        b.bvbox(0.360 * sc, 0.380 * sc, 0.086 * sc,
                at=(cx + s * 0.040, cy + 0.006, cz + 0.016),
                bevel=0.010, rot=(0, s * 6.0, 0), color=c_iron)
        # ② 五根尖刺（阶梯边缘，越外越长）
        for k in (-2, -1, 0, 1, 2):
            b.beam((cx + s * 0.118 * sc, cy + k * 0.082 * sc, cz + 0.060),
                   (cx + s * 0.268 * sc, cy + k * 0.122 * sc,
                    cz + 0.150 - 0.030 * abs(k)),
                   0.034, n=4, phase=0.7854, r_top=0.005, color=c_steel)
        # ③ trim 缘条 + 队色小旗
        b.bvbox(0.372 * sc, 0.392 * sc, 0.022 * sc,
                at=(cx + s * 0.040, cy + 0.006, cz - 0.108),
                bevel=0.004, zone=MAT_TRIM)
        for k in (-1, 1):
            mt = mat_trs((cx + s * 0.170 * sc, cy - 0.150 * sc, cz - 0.060),
                         (0, s * 8.0, 0))
            b.add(*p_taper_box(0.080, 0.024, 0.062, 0.024, -0.170, 0.030),
                  zone=MAT_TEAM, matrix=mt)

    else:
        raise ValueError("未知护肩样式：%r" % (style,))
    return b


# ---------------------------------------------------------------------------
# 兵器（局部：原点 = 握把中心，+Z = 杆/刃走向，+Y = 刃口）
# ---------------------------------------------------------------------------

def _grip_collar(b, c_leather, c_leather_d, r: float = 0.032):
    """握把缠绳 + **握点平面上的一圈顶点**。

    ★ 这圈环是 `WEAPON_GRIP_LOCK ≤ 0.04m` 的几何保证：内圈半径 0.020、
      纵向只占 ±0.018，最近顶点到原点的距离 ≈ 0.027 m。
      没有它，六棱杆的顶点只在两端，量出来是"离手 0.72 m"（实测踩过）。
    """
    b.ring(6, 0.020, r, -0.016, 0.014, phase=0.5236, color=c_leather)
    b.ring(4, 0.022, r + 0.006, 0.014, 0.044, phase=0.7854, color=c_leather_d)


def build_gnoll_weapon(style: str, palette: dict = None, mats: dict = None,
                       matrix=None, total: float = 0.0, hand: str = "R"):
    """豺狼人兵器。返回 Builder。

    **坐标契约（6 式统一）**：
      原点 = 握把中心（落在拳心）｜局部 +Z = 杆/刃走向｜局部 +Y = 刃口方向。
      `matrix` 由 `wi_rig_utils.weapon_world_matrix()` 给 —— 世界空间摆位，
      所以 idle 第 0 帧里握点必然在手上、朝向也必然是我们想要的。

    `total` 是**成品全长**（最远两点距离，米），不是杆长。
    """
    pal = palette or make_palette()
    b = Builder("wep_" + style, mats=mats)
    c_iron = _c(pal, "iron", "#6E5142")
    c_steel = _c(pal, "steel", "#7C8188")
    c_bright = _c(pal, "steel_bright", "#B5BDC7")
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_wood = _c(pal, "wood", "#5A4028")
    c_wood_d = _c(pal, "wood_dark", "#3A2618")
    c_leather = _c(pal, "leather", "#4A3A2C")
    c_leather_d = _c(pal, "leather_dark", "#2A2018")
    c_dark = hex_to_rgba("#160E0A")[:3]
    m = matrix if matrix is not None else Matrix.Identity(4)
    b.push(m)

    if style == "notched_cleaver":
        # 0.92 m = 柄 0.26 + 刃 0.66
        up = 0.664
        dn = 0.212
        # 柄：六棱硬木 + 三道缠绳（缠绳含握点环）
        b.beam((0, 0, -dn), (0, 0, 0.108), 0.026, n=6, phase=0.5236,
               color=c_wood_d)
        _grip_collar(b, c_leather, c_leather_d, r=0.032)
        # 柄头（铁球 + 皮革尾穗）
        b.prism(6, 0.036, -dn - 0.022, -dn + 0.018, phase=0.5236, color=c_iron)
        for dz in (-0.118, -0.058):
            b.ring(6, 0.026, 0.034, dz - 0.014, dz + 0.014, phase=0.5236,
                   color=c_leather)
        # 护手：横档沿 Y 张开（刃身平面在 YZ 内，所以护手要挡住 Y 向）
        b.bvbox(0.078, 0.184, 0.052, at=(0.0, 0.010, 0.104), bevel=0.008,
                color=c_iron)
        b.bvbox(0.062, 0.040, 0.040, at=(0.0, 0.086, 0.104), bevel=0.005,
                color=c_steel)
        # 刃身：宽背厚砍刀，刃口在 +Y，两道大 V 缺口
        prof = [(-0.040, 0.098), (-0.046, 0.520), (-0.010, 0.664),
                (0.132, 0.586), (0.094, 0.528), (0.182, 0.462),
                (0.124, 0.402), (0.196, 0.324), (0.096, 0.100)]
        b.extrude_yz(prof, -0.021, 0.021, color=c_steel)
        # 刃根加厚块（砍刀要"厚"，薄板读成菜刀）
        b.bvbox(0.052, 0.090, 0.170, at=(0.0, 0.020, 0.196), bevel=0.008,
                color=c_iron)
        # 亮刃口（沿外缘一条窄梁）+ 厚背脊
        b.beam((0.0, 0.150, 0.330), (0.0, 0.118, 0.560), 0.024, n=4,
               phase=0.7854, color=c_bright)
        b.beam((0.0, -0.040, 0.130), (0.0, -0.030, 0.600), 0.026, n=4,
               phase=0.7854, color=c_iron)
        # 背齿（两枚，缺口读成"野蛮"）
        for dz in (0.250, 0.430):
            b.cone(4, 0.028, 0.0, 0.052, at=(-0.010, -0.052, dz),
                   phase=0.7854, color=c_iron)

    elif style == "serrated_daggers":
        # 0.54 m = 柄 0.13 + 刃 0.41
        up = 0.410
        dn = 0.130
        b.beam((0, 0, -dn), (0, 0, 0.060), 0.022, n=6, phase=0.5236,
               color=c_bone)
        _grip_collar(b, c_leather_d, c_leather, r=0.026)
        b.prism(6, 0.030, -dn - 0.012, -dn + 0.018, phase=0.5236, color=c_iron)
        b.prism(6, 0.030, 0.058, 0.086, phase=0.5236, color=c_iron)
        # 刃：弯曲缺齿（刃口在 +Y，越往上越往外弯）
        prof = [(-0.014, 0.086), (-0.016, 0.250), (0.010, 0.410),
                (0.076, 0.326), (0.046, 0.286), (0.092, 0.230),
                (0.052, 0.186), (0.086, 0.130), (0.040, 0.086)]
        b.extrude_yz(prof, -0.017, 0.017, color=c_steel)
        b.beam((0.0, 0.058, 0.160), (0.0, 0.058, 0.330), 0.016, n=4,
               phase=0.7854, color=c_bright)
        b.box(0.040, 0.052, 0.030, at=(0.0, 0.0, 0.092), color=c_iron)

    elif style == "bone_war_spear":
        # 2.35 m = 柄 0.70 + 头 1.65（轴向严格 2.35，横向 < 0.18）
        up = 1.650
        dn = 0.700
        b.beam((0, 0, -dn), (0, 0, up - 0.170), 0.033, n=6, phase=0.5236,
               color=c_wood)
        _grip_collar(b, c_leather, c_leather_d, r=0.040)
        # 杆节（三处木瘤，读"手工削的"）
        for dz in (-0.420, -0.180, 0.320):
            b.prism(6, 0.040, dz - 0.024, dz + 0.024, phase=0.5236,
                    color=c_wood_d)
        # 钢包尾
        b.prism(6, 0.038, -dn - 0.030, -dn + 0.070, phase=0.5236, color=c_iron)
        # 绑扎（三道皮革）
        for dz in (up - 0.330, up - 0.262, up - 0.194):
            b.ring(6, 0.034, 0.046, dz - 0.014, dz + 0.014, phase=0.5236,
                   color=c_leather)
        # 矛头：绑上去的骨+铁拼接刃（不规则轮廓，刃口在 +Y）
        prof = [(-0.020, up - 0.300), (0.086, up - 0.222), (0.128, up - 0.100),
                (0.096, up + 0.016), (0.046, up - 0.002), (0.000, up),
                (-0.048, up - 0.002), (-0.098, up - 0.020),
                (-0.128, up - 0.100), (-0.086, up - 0.222),
                (-0.020, up - 0.300)]
        b.extrude_yz(prof, -0.024, 0.024, color=c_bone)
        # 铁脊（压在骨刃中线）
        b.beam((0.0, 0.004, up - 0.280), (0.0, 0.004, up + 0.010), 0.020, n=4,
               phase=0.7854, color=c_steel)
        # 倒钩（两侧，向上外挑）
        for s in (-1, 1):
            b.beam((0.0, s * 0.058, up - 0.164), (0.0, s * 0.166, up - 0.026),
                   0.024, n=4, phase=0.7854, r_top=0.005, color=c_bone)
        # 队色战布（垂在矛头下）
        for dz, wdt in ((up - 0.392, 0.056), (up - 0.512, 0.042)):
            mt = Matrix.Translation(Vector((0.0, 0.030, dz)))
            b.add(*p_taper_box(0.020, wdt, 0.020, wdt * 0.7, -0.230, 0.010),
                  zone=MAT_TEAM, matrix=mt)
        # 骨符（挂在杆上，trim）
        b.box(0.036, 0.030, 0.070, at=(0.0, 0.048, up - 0.610), zone=MAT_TRIM)

    elif style == "savage_greatsword":
        # 1.45 m = 柄 0.32 + 刃 1.13
        up = 1.128
        dn = 0.322
        b.beam((0, 0, -dn), (0, 0, 0.090), 0.032, n=6, phase=0.5236,
               color=c_wood_d)
        _grip_collar(b, c_leather, c_leather_d, r=0.038)
        b.prism(6, 0.042, -dn - 0.022, -dn + 0.020, phase=0.5236, color=c_iron)
        for dz in (-0.220, -0.140, -0.060):
            b.ring(6, 0.032, 0.042, dz - 0.016, dz + 0.016, phase=0.5236,
                   color=c_leather)
        # 护手：横贯 Y 的大铁条（两端上翘）
        b.bvbox(0.086, 0.300, 0.062, at=(0.0, 0.010, 0.096), bevel=0.010,
                color=c_iron)
        for s in (-1, 1):
            b.cone(4, 0.030, 0.0, 0.070, at=(0.0, s * 0.150, 0.096),
                   phase=0.7854, color=c_steel)
        # 巨刃：宽厚弯刃（脊在 −Y，刃口在 +Y），四道缺齿
        prof = [(-0.036, 0.150), (-0.048, 0.560), (-0.028, 0.960),
                (0.120, up), (0.300, 0.900), (0.210, 0.800),
                (0.318, 0.700), (0.222, 0.612), (0.310, 0.520),
                (0.208, 0.440), (0.286, 0.350), (0.180, 0.286),
                (0.230, 0.210), (0.070, 0.150)]
        b.extrude_yz(prof, -0.036, 0.036, color=c_steel)
        b.bvbox(0.100, 0.120, 0.300, at=(0.0, 0.040, 0.300), bevel=0.010,
                color=c_iron)
        b.beam((0.0, 0.226, 0.480), (0.0, 0.250, 0.920), 0.026, n=4,
               phase=0.7854, color=c_bright)
        # 背侧骨钩（三枚）
        for dz in (0.300, 0.560, 0.800):
            b.cone(4, 0.032, 0.0, 0.074, at=(0.0, -0.058, dz), phase=0.7854,
                   color=c_bone)

    elif style == "skull_totem_staff":
        # 1.98 m = 柄 0.66 + 骷髅头 1.32（横向 < 0.12）
        up = 1.320
        dn = 0.660
        b.beam((0, 0, -dn), (0, 0, up - 0.300), 0.030, n=6, phase=0.5236,
               color=c_wood)
        _grip_collar(b, c_leather, c_leather_d, r=0.036)
        # 杆节（四处木瘤 + 骨环）
        for dz in (-0.400, -0.180, 0.240, 0.640):
            b.prism(6, 0.038, dz - 0.022, dz + 0.022, phase=0.5236,
                    color=c_wood_d)
        for dz in (0.720, 0.780):
            b.ring(6, 0.030, 0.042, dz - 0.012, dz + 0.012, phase=0.5236,
                   color=c_bone)
        b.prism(6, 0.034, -dn - 0.028, -dn + 0.062, phase=0.5236, color=c_iron)
        # 兽颅（方块颅骨 + 黑眼窝 + 上下牙）
        skull_z = up - 0.150
        b.bvbox(0.190, 0.176, 0.180, at=(0.0, 0.010, skull_z), bevel=0.014,
                color=c_bone)
        b.beam((0.0, 0.094, skull_z - 0.020), (0.0, 0.196, skull_z - 0.052),
               0.086, n=4, phase=0.7854, r_top=0.058, color=c_bone)
        for s in (-1, 1):
            b.box(0.056, 0.036, 0.052, at=(s * 0.046, 0.096, skull_z + 0.024),
                  color=c_dark)
            # 角（向后上挑）
            b.beam((s * 0.080, 0.010, skull_z + 0.078),
                   (s * 0.128, -0.086, skull_z + 0.150),
                   0.030, n=4, phase=0.7854, r_top=0.006, color=c_bone)
        for k in (-2, -1, 0, 1, 2):
            b.box(0.024, 0.026, 0.030, at=(k * 0.030, 0.120, skull_z - 0.096),
                  color=c_bone)
        # **发光晶体**（同一枚"自发光"槽 —— 萨满的招牌）
        b.add(*p_bevel_box(0.086, 0.070, 0.086, 0.012), zone=MAT_GLOW,
              color=hex_to_rgba("#38F29C")[:3],
              matrix=mat_trs((0.0, 0.088, skull_z + 0.112), (0.0, 0.0, 45.0)))
        b.beam((0.0, 0.020, skull_z + 0.070), (0.0, 0.062, skull_z + 0.106),
               0.028, n=4, phase=0.7854, color=c_iron)
        # 垂羽符（三片，team / trim 交替）
        for k, dz in enumerate((0.560, 0.480, 0.400)):
            mt = mat_trs((0.024 * (k - 1), 0.060, dz), (0.0, 0.0, 0.0))
            b.add(*p_taper_box(0.030, 0.014, 0.016, 0.012, -0.150, 0.0),
                  zone=MAT_TEAM if k % 2 == 0 else MAT_TRIM, matrix=mt)
        # 杆上队色布条
        mt = Matrix.Translation(Vector((0.0, 0.030, 0.300)))
        b.add(*p_taper_box(0.020, 0.070, 0.020, 0.048, -0.220, 0.010),
              zone=MAT_TEAM, matrix=mt)

    elif style == "warlord_great_axe":
        # 1.68 m = 柄 0.42 + 头 1.26
        up = 1.258
        dn = 0.420
        b.beam((0, 0, -dn), (0, 0, up - 0.130), 0.040, n=6, phase=0.5236,
               color=c_wood_d)
        _grip_collar(b, c_leather, c_leather_d, r=0.044)
        b.prism(6, 0.050, -dn - 0.026, -dn + 0.026, phase=0.5236, color=c_iron)
        for dz in (-0.260, -0.160, -0.060, 0.520):
            b.ring(6, 0.040, 0.050, dz - 0.018, dz + 0.018, phase=0.5236,
                   color=c_iron)
        hz = up - 0.140
        # 斧銎（套柄的厚铁箍）
        b.bvbox(0.086, 0.104, 0.180, at=(0.0, 0.0, hz), bevel=0.010,
                color=c_iron)
        # 双面斧头：刃口在 ±Y 各一片（"double-beveled"）
        for s in (-1, 1):
            prof = [(s * 0.052, hz - 0.112), (s * 0.196, hz - 0.140),
                    (s * 0.268, hz + 0.004), (s * 0.196, hz + 0.146),
                    (s * 0.052, hz + 0.116)]
            b.extrude_yz(prof, -0.028, 0.028, color=c_steel)
            # 刃口亮钢（沿外弧）
            b.beam((0.0, s * 0.212, hz - 0.070), (0.0, s * 0.252, hz + 0.004),
                   0.022, n=4, phase=0.7854, color=c_bright)
            # 骨尖刺（从斧背扎出去）
            b.beam((0.0, s * 0.120, hz + 0.120), (0.0, s * 0.196, hz + 0.246),
                   0.030, n=4, phase=0.7854, r_top=0.006, color=c_bone)
        # 队色战布（挂在斧颈下）
        for s in (-1, 1):
            mt = Matrix.Translation(Vector((0.0, s * 0.030, hz - 0.180)))
            b.add(*p_taper_box(0.020, 0.062, 0.020, 0.042, -0.200, 0.010),
                  zone=MAT_TEAM, matrix=mt)

    elif style == "gnoll_wood_buckler":
        r = float(total or 0.58) * 0.5
        t = 0.062
        ht = t * 0.5
        # 八边木板面（正面 +Z）
        b.prism(8, r, -ht, ht, phase=0.3927, color=c_wood)
        b.ring(8, r - 0.014, r + 0.028, -ht - 0.006, ht + 0.006, phase=0.3927,
               color=c_iron)
        # 铁缘锯齿（5 枚朝外）
        for k in range(5):
            a = math.radians(18.0 + 72.0 * k)
            b.beam((math.cos(a) * r * 0.98, math.sin(a) * r * 0.98, 0.0),
                   (math.cos(a) * (r + 0.070), math.sin(a) * (r + 0.070), -0.012),
                   0.030, n=4, phase=0.7854, r_top=0.006, color=c_iron)
        # 木板拼缝（正面四道）
        for dx in (-r * 0.52, -r * 0.18, r * 0.18, r * 0.52):
            b.box(0.010, r * 1.70, 0.006, at=(dx, 0, ht + 0.002), color=c_wood_d)
        # 队色战漆（正面两笔，不规则）
        b.box(0.150, 0.036, 0.006, at=(-0.060, 0.086, ht + 0.004),
              rot=(0, 0, 24), zone=MAT_TEAM)
        b.box(0.040, 0.210, 0.006, at=(-0.060, 0.010, ht + 0.004),
              rot=(0, 0, 8), zone=MAT_TEAM)
        b.box(0.090, 0.028, 0.006, at=(0.120, -0.130, ht + 0.004),
              rot=(0, 0, -28), zone=MAT_TRIM)
        # 骨盾心 + 铁脐
        b.prism(6, r * 0.26, ht, ht + 0.040, phase=0.5236, r_top=r * 0.20,
                color=c_bone)
        b.prism(6, 0.026, ht + 0.038, ht + 0.056, phase=0.5236, color=c_iron)
        # 背面握把
        b.box(0.060, 0.300, 0.036, at=(0.0, 0.0, -ht - 0.018),
              color=c_leather_d)

    else:
        raise ValueError("未知豺狼人兵器样式：%r" % (style,))
    b.pop(m)
    return b


# ---------------------------------------------------------------------------
# 挂件（腰挂 / 背挂 / 手甲）
# ---------------------------------------------------------------------------

def build_gnoll_prop(style: str, palette: dict = None, mats: dict = None,
                     at=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0),
                     scale: float = 1.0, side: str = "L"):
    """腰挂件 / 战利品 / 背旗 / 手甲。返回 Builder。

    'war_horn'       弯角号（哨兵，腰挂，离体 +4cm）
    'trophy_skull'   战利品头骨（掠夺者 / 酋长，腰挂）
    'leather_pouch'  皮袋（斥候）
    'war_banner'     双面部落战旗（酋长，**绑 chest**，从背后升起）
    'claw_gauntlet'  尖刺铁爪手甲（酋长左手，**绑 hand_L**）
    """
    pal = palette or make_palette()
    b = Builder("prop_" + style, mats=mats)
    sc = float(scale)
    s = -1.0 if side == "L" else 1.0
    c_bone = _c(pal, "bone", "#D8CEB8")
    c_leather = _c(pal, "leather", "#4A3A2C")
    c_leather_d = _c(pal, "leather_dark", "#2A2018")
    c_iron = _c(pal, "iron", "#6E5142")
    c_steel = _c(pal, "steel", "#7C8188")
    c_wood_d = _c(pal, "wood_dark", "#3A2618")
    c_dark = (0.026, 0.020, 0.016)
    m = mat_trs(at, rot, (sc, sc, sc))
    b.push(m)

    if style == "war_horn":
        pts = [(0.0, 0.0, 0.0), (0.045, -0.020, -0.110),
               (0.108, -0.040, -0.204), (0.186, -0.052, -0.266)]
        for i in range(3):
            b.beam(pts[i], pts[i + 1], 0.048 - 0.010 * i, n=4, phase=0.7854,
                   r_top=0.040 - 0.010 * i,
                   color=c_bone if i < 2 else c_dark)
            b.ring(4, 0.040 - 0.010 * i, 0.052 - 0.010 * i, -0.010, 0.010,
                   at=pts[i + 1], phase=0.7854, color=c_iron)
        b.prism(4, 0.052, 0.006, 0.040, phase=0.7854, color=c_iron)
        b.box(0.022, 0.070, 0.014, at=(0.0, 0.010, 0.052), color=c_leather_d)

    elif style == "trophy_skull":
        b.bvbox(0.140, 0.130, 0.118, at=(0, 0, 0.060), bevel=0.010, color=c_bone)
        b.frustum_y(0.096, 0.070, 0.064, 0.052, 0.062, 0.150, 0.052, 0.040,
                    color=c_bone)
        for sgn in (-1, 1):
            b.box(0.038, 0.024, 0.034, at=(sgn * 0.036, 0.062, 0.074),
                  color=c_dark)
            b.beam((sgn * 0.060, -0.020, 0.112), (sgn * 0.128, -0.062, 0.170),
                   0.026, n=4, phase=0.7854, r_top=0.005, color=c_bone)
        b.beambox((-0.080, -0.030, 0.126), (0.080, -0.030, 0.126),
                  0.024, 0.016, color=c_leather_d)

    elif style == "leather_pouch":
        b.bvbox(0.150, 0.110, 0.140, at=(0, 0, -0.070), bevel=0.010,
                color=c_leather)
        b.bvbox(0.158, 0.118, 0.040, at=(0, 0, 0.008), bevel=0.006,
                color=c_leather_d)
        b.box(0.030, 0.020, 0.050, at=(0, 0.062, -0.020), zone=MAT_TRIM)
        b.box(0.022, 0.016, 0.120, at=(0, -0.002, 0.070), color=c_leather_d)

    elif style == "war_banner":
        # 双旗：杆从背后斜插上来、**高过肩线**（俯视/俯角 58° 时就是两条硬尖，
        # 50 个单位里一眼认出"这是首领"）。旗面朝 ±X，正拍/侧拍都看得见。
        for sgn in (-1, 1):
            p0 = (sgn * 0.150, 0.010, -0.040)
            p1 = (sgn * 0.320, -0.090, 0.620)
            b.beam(p0, p1, 0.030, n=6, phase=0.5236, color=c_wood_d)
            # 杆顶骨矛尖
            b.beam(p1, (sgn * 0.344, -0.104, 0.712), 0.026, n=4, phase=0.7854,
                   r_top=0.004, color=c_bone)
            # 旗面：从杆顶往下垂的一片布（team），下缘 trim
            mt = mat_trs((sgn * 0.322, -0.096, 0.580), (0.0, sgn * 8.0, 0.0))
            b.add(*p_taper_box(0.026, 0.250, 0.022, 0.196, -0.330, -0.010),
                  zone=MAT_TEAM, matrix=mt)
            b.add(*p_taper_box(0.030, 0.200, 0.026, 0.196, -0.358, -0.330),
                  zone=MAT_TRIM, matrix=mt)
            # 皮绑（把杆钉在背上；用一块薄皮代替整圈铁箍，省 48 tri）
            b.box(0.074, 0.074, 0.034, at=(sgn * 0.168, 0.004, 0.010),
                  color=c_leather_d)

    elif style == "claw_gauntlet":
        # 厚重铁手甲：腕箍 + 拳背板 + 三根尖爪
        b.bvbox(0.150, 0.166, 0.128, at=(0.0, 0.010, 0.0), bevel=0.012,
                color=c_iron)
        b.bvbox(0.164, 0.180, 0.048, at=(0.0, 0.010, 0.070), bevel=0.008,
                color=c_steel)
        for k in (-1, 0, 1):
            b.beam((0.0, 0.010 + 0.052 * k, 0.058),
                   (0.0, 0.030 + 0.062 * k, 0.196),
                   0.030, n=4, phase=0.7854, r_top=0.005, color=c_steel)
        # 铆钉 + 队色缠带
        b.box(0.168, 0.032, 0.030, at=(0.0, 0.010, -0.060), zone=MAT_TEAM)

    else:
        raise ValueError("未知挂件样式：%r" % (style,))
    b.pop(m)
    return b


# ---------------------------------------------------------------------------
# 披风（斥候，绑 cape 骨）
# ---------------------------------------------------------------------------

def build_gnoll_cape(palette: dict = None, mats: dict = None, arm=None,
                     cape_head=None, bulk: float = 1.0, bottom_z: float = 0.60):
    """破布披风。返回 Builder（绑 `cape` 骨）。

    ★ 沿 cape 骨自身轴向建（骨局部 +Y），并往后偏 13cm：
      cape 骨 head 在 y≈−0.09，而胸背外表面在 y≈−0.18 —— 布料必须再往后
      才不穿背（SPEC 的 +4cm 间隙）。骨局部 +Z 对这根下斜的骨 ≈ 世界 +Y（前），
      所以"往后"要用 **负** 的局部 Z。
    """
    pal = palette or make_palette()
    b = Builder("cape_tattered", mats=mats)
    B = float(bulk)
    # 披风布色**写死深一档**：跟着 pal["cloth"] 走会和毛皮同明度，
    # 侧视图里整件披风直接"消失"在身体里（实测）。
    c_cloth = hex_to_rgba("#3E362E")[:3]
    c_cloth_d = hex_to_rgba("#2A241C")[:3]
    c_iron = _c(pal, "iron", "#6E5142")
    fr = R.bone_rest_frame(arm, "cape")
    L = fr["length"]
    drop = max(0.12, (fr["head"].z - float(bottom_z)) / max(L, 1e-6))
    yaw_only = mat_trs((0.0, 0.0, 0.0), (-90.0, 0.0, 0.0))   # 局部 +Z → 骨局部 +Y

    def put(w0, d0, w1, d1, seg, zc, dy, zone=MAT_MAIN, color=None):
        b.add(*p_taper_box(w0, d0, w1, d1, -seg * 0.5, seg * 0.5),
              zone=zone, color=color,
              matrix=fr["matrix"] @ mat_trs((0.0, zc, dy)) @ yaw_only)

    # 三段布片：越往下越外扩、越薄
    rows = ((0.00, 0.34, c_cloth), (0.30, 0.205, c_cloth_d),
            (0.58, 0.165, c_cloth))
    for i, (t0, wdt, col) in enumerate(rows):
        t1 = drop if i == len(rows) - 1 else rows[i + 1][0] * drop
        seg = max((t1 - t0) * L, 0.02)
        put(wdt * B, 0.030, (wdt + 0.018 + 0.020 * i) * B, 0.028,
            seg, L * (t0 + t1) * 0.5, -0.132 - 0.012 * i, color=col)
    # 下缘三角破口（4 片，长短不一）
    for k in range(4):
        x0 = -0.170 + 0.115 * k
        h = 0.090 + 0.055 * ((k + 1) % 3)
        b.add(*p_taper_box(0.105, 0.022, 0.012, 0.020, -h, 0.0),
              color=c_cloth_d,
              matrix=fr["matrix"] @ mat_trs((x0, L * drop, -0.152)) @ yaw_only)
    # 队色下摆（一道 6cm 的破布条）
    b.add(*p_taper_box(0.320, 0.024, 0.296, 0.024, -0.030, 0.030),
          zone=MAT_TEAM,
          matrix=fr["matrix"] @ mat_trs((0.0, L * drop, -0.158)) @ yaw_only)
    # 肩扣（两枚铁扣，把披风"挂"在肩上）
    sh_z = fr["head"].z
    for s in (-1, 1):
        b.bvbox(0.070, 0.044, 0.060, at=(s * 0.156 * B, -0.196, sh_z - 0.006),
                bevel=0.006, color=c_iron)
    return b


# ===========================================================================
# Batch 2.3 · 史莱姆（Slime）—— 3 骨弹性挤压 · 10 件元素变体
# ===========================================================================
#
# 造型判据（在方块人两条之外，史莱姆多一条"必须有一张脸"）
# ---------------------------------------------------------------------------
#   1. 体块是**八边形平面 + 多环剖面**旋成的"圆润宝石"，不是球（0 SUBSURF）；
#   2. 脸是**贴在 +Y 前壁上的立体件**：眼在最亮的面、嘴是真的凹腔 + 唇沿；
#   3. 元素差异必须长在**几何**上（水＝水裙/水滴，叶＝体内悬浮叶/顶芽，
#      岩＝表面岩刺/晶簇），不是换色；
#   4. 内部件全部绑 `core_float`（悬浮、会呼吸），外部件绑 `body_squash`。
#
# ★ 面片槽位（这是本批唯一新增的机制）
# ---------------------------------------------------------------------------
# 史莱姆用三槽 `主体 / 主体_透明 / 自发光`：
#   * 外壳（八边旋体、水裙、表面水珠）→ `主体_透明`（alpha 0.65，BLEND，背面剔除）；
#   * 眼/嘴/唇沿/牙/顶芽/岩刺/王冠/体内实心叶 → `主体`（alpha 1.0，不透光）；
#   * 气泡/内核/大号瞳孔 → `自发光`。
# 混槽是这一批最容易犯的错：把眼珠放进透明槽，它会被壳体 alpha 再削 35%，
# 256 px 上就是"一张没有眼睛的脸"。
#
# ★ 命名对照（生成器与门禁共用）
# ---------------------------------------------------------------------------
# 三槽表在 `wi_rig_utils.SLIME_SLOTS` 里（主体 / 主体_透明 / 自发光），
# 这里直接引用同一个元组，避免出现第二份常量。

#: 元素色板（sRGB 原文，逐条对应 SPEC，别改成"更顺眼"的值）
SLIME_PAL = {
    "water": dict(
        jelly="#3AA8E8", jelly_hi="#66C8FF", deep="#1E6FA8",
        glow="#A8F2FF", emit=3.0, rim="#6CE6FF",
        lip="#2E86B8", cavity="#181014", eye="#151A24", shine="#F2F7FF",
        tongue="#7FD8F2",
    ),
    "leaf": dict(
        jelly="#4E9E3C", jelly_hi="#78C846", deep="#256B24",
        glow="#9BFF5E", emit=3.2, rim="#8BFF6E",
        lip="#2F6B26", cavity="#181014", eye="#151A24", shine="#F2F7FF",
        tongue="#A6CC62", leaf_dark="#256B24", leaf_hi="#78C846", twig="#5C4028",
    ),
    "rock": dict(
        jelly="#7D8288", jelly_hi="#B4BCC4", deep="#4C5158",
        glow="#FF9D3B", emit=3.2, rim="#FFB45C",
        lip="#565D65", cavity="#181014", eye="#151A24", shine="#F2F7FF",
        tongue="#C08A62", rock_d="#4C5158", rock_m="#8E959E", rock_l="#B4BCC4",
    ),
    "boss": dict(
        jelly="#2BA668", jelly_hi="#4FD08A", deep="#145138",
        glow="#FFE047", emit=4.0, rim="#FFE169",
        lip="#1E7A4C", cavity="#181014", eye="#151A24", shine="#F2F7FF",
        tongue="#D9586E",
        gold="#F1CD79", gold_d="#B88628", gem="#B0203A", fang="#EFE6C8",
    ),
}

#: 岩石大号的壳体色（SPEC：Large 用 #5E646B）
ROCK_JELLY_LARGE = "#5E646B"

#: 档位参数（宽/高比例全部相对主体，不含顶芽）
TIER = {
    "small":  dict(eye_w=0.175, eye_h=0.122, eye_x=0.165, eye_slant=5.0,
                   brow=0.0, pupil=0.0, mouth_w=0.175, mouth_h=0.130,
                   teeth=0, lip=0.010, shine=1.00),
    "medium": dict(eye_w=0.178, eye_h=0.106, eye_x=0.172, eye_slant=11.0,
                   brow=0.90, pupil=0.0, mouth_w=0.285, mouth_h=0.135,
                   teeth=0, lip=0.013, shine=1.00),
    "large":  dict(eye_w=0.182, eye_h=0.098, eye_x=0.180, eye_slant=18.0,
                   brow=1.20, pupil=0.55, mouth_w=0.400, mouth_h=0.150,
                   teeth=5, lip=0.016, shine=0.75),
    "boss":   dict(eye_w=0.192, eye_h=0.092, eye_x=0.186, eye_slant=22.0,
                   brow=1.60, pupil=0.62, mouth_w=0.460, mouth_h=0.170,
                   teeth=4, lip=0.019, shine=0.65),
}


# ---------------------------------------------------------------------------
# 新原语：多环旋转体（八边形"圆润"体块的唯一来源）
# ---------------------------------------------------------------------------

def p_lathe(profile, n: int = 8, phase: float = math.pi / 8.0,
            cap_bottom: bool = True, cap_top: bool = True):
    """把 [(z, r), ...] 剖面绕 Z 旋成 n 边多环锥台堆。

    与 `p_prism` 的区别：prism 只有上下两环且每次都封两个盖，叠 9 段就是 9 套
    内部封盖（白送 100+ tri 还制造共面 z-fighting）。这里一次出完整旋体：
    侧面 (环数−1)×n×2 tri + 上下两个盖。
    """
    verts, faces = [], []
    for (z, r) in profile:
        for k in range(n):
            a = phase + TAU * k / n
            verts.append((math.cos(a) * r, math.sin(a) * r, z))
    rings = len(profile)
    for i in range(rings - 1):
        b0, b1 = i * n, (i + 1) * n
        for k in range(n):
            k2 = (k + 1) % n
            # ★ 直接出**三角**而不是四边：旋体的侧面四边在 r0≠r1 时是**翘曲**的，
            #   导出器会自己三角化并把那几个面标成平滑着色（实测 8/664 面漏网），
            #   这里显式切开，三角数与四边完全一样（1 面 = 2 tri），但保证共面。
            faces.append((b0 + k, b0 + k2, b1 + k2))
            faces.append((b0 + k, b1 + k2, b1 + k))
    if cap_bottom:
        faces.append(tuple(range(n - 1, -1, -1)))
    if cap_top:
        base = (rings - 1) * n
        faces.append(tuple(base + k for k in range(n)))
    return verts, faces


def _b_lathe(self, profile, n=8, phase=math.pi / 8.0, at=(0, 0, 0),
             zone=MAT_MAIN, color=None, cap_bottom=True, cap_top=True):
    return self.add(*p_lathe(profile, n, phase, cap_bottom, cap_top),
                    zone=zone, color=color, matrix=mat_trs(at))


Builder.lathe = _b_lathe


# ---------------------------------------------------------------------------
# 小工具：剖面取样 / 旋转体水滴 / 叶片
# ---------------------------------------------------------------------------

def _prof_r(profile, zf: float) -> float:
    """在 [(z_frac, r_frac)] 剖面上按 z 线性插值半径（越界钳到端值）。"""
    if zf <= profile[0][0]:
        return profile[0][1]
    for i in range(len(profile) - 1):
        z0, r0 = profile[i]
        z1, r1 = profile[i + 1]
        if z0 <= zf <= z1:
            t = 0.0 if z1 - z0 < 1e-9 else (zf - z0) / (z1 - z0)
            return r0 + (r1 - r0) * t
    return profile[-1][1]


def _oct_r(W: float) -> float:
    """八边形平面：让"平面"正好落在 ±W/2 所需的外接半径（cos22.5° = 0.92388）。"""
    return (W * 0.5) / math.cos(math.pi / 8.0)


def _slime_builder(name: str, mats: dict) -> Builder:
    return Builder(name, mats=mats, slots=SLIME_SLOTS)


def _droplet(b, at, r, h, color, zone=MAT_JELLY, n=6, rot=(0, 0, 0)):
    """水滴（下鼓上收、尖端小平面）：6 边四环旋体 = 44 tri。"""
    prof = [(0.0, r), (0.55 * h, r * 0.92), (0.86 * h, r * 0.46),
            (h, r * 0.10)]
    b.add(*p_lathe(prof, n=n), zone=zone, color=color,
          matrix=mat_trs(at, rot))
    return b


def _leaf_blade(b, base, length, width, yaw, tilt, color, thick, zone=MAT_MAIN):
    """方块叶片：XZ 平面叶形剖面沿 Y 挤出（10 面 = 16 tri）。

    叶形剖面故意给 5 点（根宽→腰最宽→尖），因为 4 点会让叶子读成"菱形贴片"。
    """
    pts = [(-0.50 * width, 0.0), (0.50 * width, 0.0),
           (0.44 * width, 0.40 * length), (0.06 * width, 1.00 * length),
           (-0.40 * width, 0.34 * length)]
    b.add(*p_extrude_xz(pts, -0.5 * thick, 0.5 * thick), zone=zone,
          color=color, matrix=mat_trs(base, (tilt, 0.0, yaw)))
    return b


# ---------------------------------------------------------------------------
# 壳体（每个元素一种"长得不一样"的体块）
# ---------------------------------------------------------------------------

def _body_water(b, W, H, D, pal, tier):
    """水的"圆润"：八边旋体 + 外扩水裙 + 底部水洼。"""
    R = _oct_r(W)
    prof = [(0.000, 0.975), (0.055, 1.000), (0.150, 0.962),
            (0.380, 0.950), (0.600, 0.912), (0.762, 0.818),
            (0.878, 0.636), (0.950, 0.398), (1.000, 0.170)]
    if tier == "large":
        # 大号多一道腰线（"massive rounded wave-skirt dome"）
        prof = [(0.000, 0.968), (0.050, 1.000), (0.120, 0.978),
                (0.180, 0.996), (0.420, 0.960), (0.640, 0.912),
                (0.800, 0.812), (0.900, 0.606), (0.960, 0.360),
                (1.000, 0.150)]
    b.add(*p_lathe([(z * H, r * R) for z, r in prof], n=8),
          zone=MAT_JELLY, color=pal["jelly"])
    # ★ 不再单独铺"水洼盘"：两块胶体在 z=0 共面会闪成一片砂纸（实测）。
    #   外扩水裙已经在剖面里（0.000→0.055 从 0.975 撑到 1.000）。
    return {"front": lambda zf: _prof_r(prof, zf) * D * 0.5,
            "half_w": lambda zf: _prof_r(prof, zf) * W * 0.5,
            "top": H}


def _body_leaf(b, W, H, D, pal, tier):
    """叶的"脆"：方正台阶 + 顶部收口；大号是三层厚台阶。

    ★ 顶台阶必须收得够狠（0.70~0.78）。收少了就是一面"绿墙"：
      半身特写只有 0.22H~1.18H 这一段，墙没有任何轮廓可读（实测第一版
      整张头像是一片纯绿，只剩眼睛和嘴浮在上面）。
    """
    if tier == "large":
        rows = ((0.00, 0.56, 1.000), (0.56, 0.86, 0.880), (0.86, 1.00, 0.700))
    elif tier == "medium":
        rows = ((0.00, 0.80, 1.000), (0.80, 1.00, 0.760))
    else:
        rows = ((0.00, 0.84, 1.000), (0.84, 1.00, 0.780))
    for (z0, z1, k) in rows:
        h = (z1 - z0) * H
        b.add(*p_bevel_box(W * k, D * k, h, 0.020 * W * k), zone=MAT_JELLY,
              color=pal["jelly"], matrix=mat_trs((0, 0, (z0 + z1) * 0.5 * H)))
    # ★ 不要用"正面竖棱"当叶脉：256 px 上它读成两根电线杆（实测第一版）。
    #   叶片要长在**轮廓**上 —— 见 _surface_leaf_plates()。

    def _k(zf):
        for (z0, z1, k) in rows:
            if z0 <= zf <= z1:
                return k
        return rows[-1][2]
    return {"front": lambda zf: 0.5 * D * _k(zf),
            "half_w": lambda zf: 0.5 * W * _k(zf),
            "top": H}


def _surface_leaf_plates(b, W, H, D, pal, tier):
    """叶的"外披叶"：围着上身挂一圈厚叶，专供半身特写读轮廓。

    位置在 0.66~0.90H（正好是头像里眼睛到顶台阶那一段），
    尖端朝上外斜 —— 与岩刺同一套逻辑：细节要长在剪影上，不要贴在正面。
    """
    n = {"small": 4, "medium": 6, "large": 8, "boss": 6}[tier]
    for i in range(n):
        a = math.radians(30.0 + 360.0 * i / float(n))
        ca, sa = math.cos(a), math.sin(a)
        zf = 0.66 + 0.20 * ((i * 43) % 100) / 100.0
        px = 0.5 * W * 0.88 * sa
        py = 0.5 * D * 0.88 * ca
        yaw = math.degrees(a)
        col = pal["leaf_dark"] if i % 2 == 0 else pal["leaf_hi"]
        # 叶片挂在体表：根部朝内、叶尖朝上外（宽度收到 0.095W，否则 ±X 那两片
        # 会把包围盒撑到 1.06 倍 —— 实测）
        _leaf_blade(b, (px, py, zf * H), 0.135 * H, 0.095 * W,
                    yaw - 90.0, -34.0, col, 0.045 * D)


def _body_rock(b, W, H, D, pal, tier):
    """岩的"凿"：上窄下宽的棱台 + 顶盖收口 + 两块削面。

    ★ 主体只有 0.88W：岩刺要**戳出轮廓**才有"粗粝"感，主体自己就得先让出 12%。
    """
    jc = ROCK_JELLY_LARGE if tier == "large" else pal["jelly"]
    cw, cd = 0.880 * W, 0.880 * D
    hc = 0.940 * H
    b.add(*p_taper_box(cw, cd, 0.905 * cw, 0.905 * cd, 0.0, hc),
          zone=MAT_JELLY, color=jc)
    b.add(*p_taper_box(0.905 * cw, 0.905 * cd, 0.680 * cw, 0.680 * cd,
                       hc, H), zone=MAT_JELLY, color=jc)
    # 顶部斜削块（让它读成"被凿出来的"而不是"拉伸的盒子"）
    b.add(*p_wedge(0.52 * cw, 0.30 * cd, H * 0.985, 0.030 * H,
                   ridge_axis="X"), zone=MAT_JELLY, color=jc,
          matrix=mat_trs((0.16 * cw, -0.10 * cd, 0)))

    def _k(zf):
        if zf <= 0.94:
            return 1.0 - 0.095 * (zf / 0.94)
        return 0.905 - (0.905 - 0.680) * ((zf - 0.94) / 0.06)
    return {"front": lambda zf: 0.5 * cd * _k(zf),
            "half_w": lambda zf: 0.5 * cw * _k(zf),
            "top": H}


def _body_boss(b, W, H, D, pal, tier):
    """老大的"王"：鼓形八边体 + 双道裙边（皇家果冻的体量感）。"""
    R = _oct_r(W)
    prof = [(0.000, 0.975), (0.045, 1.000), (0.110, 0.985),
            (0.320, 0.968), (0.600, 0.946), (0.780, 0.876),
            (0.900, 0.700), (0.960, 0.470), (1.000, 0.300)]
    b.add(*p_lathe([(z * H, r * R) for z, r in prof], n=8),
          zone=MAT_JELLY, color=pal["jelly"])
    return {"front": lambda zf: _prof_r(prof, zf) * D * 0.5,
            "half_w": lambda zf: _prof_r(prof, zf) * W * 0.5,
            "top": H}


BODY_BUILDERS = {"water": _body_water, "leaf": _body_leaf,
                 "rock": _body_rock, "boss": _body_boss}


# ---------------------------------------------------------------------------
# 脸：眼（含瞳/高光/眉）+ 嘴（真凹腔 + 唇沿 + 牙）
# ---------------------------------------------------------------------------

def _slime_eyes(b, b_glow, W, H, D, pal, tier, body):
    """两只眼：深色眼块（主体）+ 白色高光点 + 可选发光瞳（自发光）+ 可选眉。

    ★ 三条尺寸纪律（第一版全踩过）：
      1. **不许凸出成抽屉**：眼块厚度压到 0.030D，前脸只在体表外 1cm；
      2. 眼要"宽扁"而不是"圆方块"：宽 0.17W、高 0.10H，倒角 0.42 取圆；
      3. 高光是一枚**小方点**（0.26 眼宽），不是横条 —— 横条会读成"眯眼"。
    """
    t = TIER[tier]
    ez = 0.615 * H
    fy = body["front"](ez / H)
    ew, eh = t["eye_w"] * W, t["eye_h"] * H
    ed = 0.026 * D
    ex = t["eye_x"] * W
    y_front = fy + 0.006 * D          # 眼块前脸：体表外 6mm（超过 1cm 就读成"戴风镜"）
    for s in (-1, 1):
        x = s * ex
        rot = (0.0, -s * t["eye_slant"], 0.0)
        # 眼块（大倒角 = 圆润的"果冻眼"）
        b.add(*p_bevel_box(ew, ed, eh, 0.42 * min(ew, eh)), zone=MAT_MAIN,
              color=pal["eye"], matrix=mat_trs((x, y_front - ed * 0.5, ez), rot))
        # 白色高光点：**上内侧**、小方点 —— 放中间会读成"猪鼻子"，放外侧会读成"眯眼"。
        # ★ 必须压在**瞳孔之前**（+0.012D）：和瞳孔同层时高光会被瞳块整个盖住，
        #   大号/老大的眼就只剩两块死黄（实测）。
        sw = ew * 0.24 * max(t["shine"], 0.45)
        b.add(*p_box(sw, 0.010 * D, eh * 0.26), zone=MAT_MAIN,
              color=pal["shine"],
              matrix=mat_trs((x - s * ew * 0.24, y_front + 0.012 * D,
                              ez + eh * 0.26), rot))
        # 发光瞳（大号/老大）：压在眼块前，比眼块小一圈（留一圈黑眼白，否则读成"黄方块"）
        if t["pupil"] > 0.0:
            pw = ew * 0.34
            ph = eh * (0.56 if tier == "large" else 0.52)
            b_glow.add(*p_bevel_box(pw, 0.016 * D, ph, 0.3 * min(pw, ph)),
                       zone=MAT_GLOW, color=(1.0, 1.0, 1.0),
                       matrix=mat_trs((x, y_front + 0.006 * D,
                                       ez - eh * 0.02), rot))
        # 眉毛（中/大/老大）：内端压低的斜梁 —— "凶"靠它，不靠眼睛。
        # ★ 必须**压住眼块上沿**（不是浮在眼睛上方）：256 px 上悬空的横条
        #   只会读成"贴了两条黑胶布"。
        if t["brow"] > 0.0:
            bw = ew * (1.02 + 0.35 * (t["brow"] - 0.8))
            bh = eh * 0.34 * t["brow"]
            bz = ez + eh * 0.44 + bh * 0.35
            b.add(*p_bevel_box(bw, 0.026 * D, bh, 0.3 * bh), zone=MAT_MAIN,
                  color="#14100C",
                  matrix=mat_trs((x + s * ew * 0.05, y_front - 0.002 * D, bz),
                                 (0.0, -s * (t["eye_slant"] + 9.0), 0.0)))


def _slime_mouth(b, W, H, D, pal, tier, body, element):
    """3D 雕刻嘴：凹腔（后小前大的棱台）+ 唇沿 +（大号/老大）牙。

    凹腔为什么用 `p_frustum_y` 而不是贴一块黑片：
      前壁对齐体表、后壁缩到 0.62 宽 —— 30° 方位角下能看到一侧内壁，
      这 12 tri 就是"这张嘴是凹进去的"全部证据。

    ★ 唇沿的明度是这张脸"假不假"的分水岭：第一版用了比壳体更亮的颜色 +
      0.02W 的粗梁，结果读成"一块电视屏幕"。现在唇沿**比壳体暗**、上半圈细、
      下颌那一道粗 —— 暗框把黑腔围住，才是"嘴"。
    """
    t = TIER[tier]
    mz = 0.425 * H
    fy = body["front"](mz / H)
    mw, mh = t["mouth_w"] * W, t["mouth_h"] * H
    tilt = 0.0 if tier in ("small", "boss") else (5.0 if tier == "medium" else 7.0)
    base = mat_trs((0.0, fy, mz), (0.0, tilt, 0.0))

    # 凹腔：前壁在体表外 8mm（盖住壳体），后壁缩进去 0.12D 并下沉（下颌）。
    # ★ open0=True：**不封腔口**，否则里面的舌头/獠牙全被那块黑板挡住。
    b.add(*p_frustum_y(mw, mh, mw * 0.60, mh * 0.50,
                       0.008 * D, -0.120 * D, 0.0, -0.030 * H,
                       open0=True),
          zone=MAT_MAIN, color=pal["cavity"], matrix=base)
    # 唇沿：上唇细、下唇（下颌）粗，左右各一小段
    lw = t["lip"] * W
    ld = 0.024 * D
    b.add(*p_box(mw + 1.4 * lw, ld, lw * 0.70), zone=MAT_MAIN,
          color=pal["lip"], matrix=base @ mat_trs((0.0, ld * 0.34,
                                                  mh * 0.5 + lw * 0.30)))
    b.add(*p_bevel_box(mw + 1.9 * lw, ld, lw * 1.55, 0.3 * lw), zone=MAT_MAIN,
          color=pal["lip"], matrix=base @ mat_trs((0.0, ld * 0.34,
                                                   -mh * 0.5 - lw * 0.62)))
    for s in (-1, 1):
        b.add(*p_box(lw * 0.72, ld, mh * 0.92), zone=MAT_MAIN, color=pal["lip"],
              matrix=base @ mat_trs((s * (mw * 0.5 + lw * 0.30), ld * 0.34,
                                     0.0)))
    # 舌头（压在腔底、比腔口窄一圈）：256 px 上"黑腔里有一块亮色"就是嘴，
    # 没有它，唇沿 + 黑块永远读成"一块电视屏幕"。
    b.add(*p_bevel_box(mw * 0.70, 0.070 * D, mh * 0.34, 0.020 * W),
          zone=MAT_MAIN, color=pal.get("tongue", "#C4586B"),
          matrix=base @ mat_trs((0.0, -0.026 * D, -mh * 0.32)))

    # 牙：岩=灰岩棱牙 / 叶=藤刺 / 水=涌浪齿 / 老大=4 颗象牙獠牙
    n = t["teeth"]
    if element == "boss":
        # 老大：4 颗粗短方块獠牙（上两颗朝下、下两颗朝上），象牙白
        fw, fd, fh = mw * 0.115, 0.070 * D, mh * 0.60
        for s in (-1, 1):
            for zz, down in ((mh * 0.30, True), (-mh * 0.30, False)):
                m = base @ mat_trs((s * mw * 0.28, -0.030 * D, zz),
                                   (180.0 if down else 0.0, 0.0, 0.0))
                b.add(*p_taper_box(fw, fd, fw * 0.18, fd * 0.32, 0.0, fh),
                      zone=MAT_MAIN, color=pal["fang"], matrix=m)
    elif n > 0:
        tw = mw / (n * 1.9)
        th = mh * 0.34
        col = {"rock": pal.get("rock_l", "#B4BCC4"),
               "leaf": pal.get("leaf_hi", "#78C846"),
               "water": pal.get("jelly_hi", "#66C8FF")}.get(
                   element, pal.get("jelly_hi", "#FFFFFF"))
        for i in range(n):
            u = (i + 0.5) / n - 0.5
            for zz, down in ((mh * 0.40, True), (-mh * 0.40, False)):
                m = base @ mat_trs((u * mw * 0.86, -0.018 * D, zz),
                                   (180.0 if down else 0.0, 0.0, 0.0))
                b.add(*p_taper_box(tw, 0.050 * D, tw * 0.18, 0.030 * D,
                                   0.0, th), zone=MAT_MAIN, color=col,
                      matrix=m)


# ---------------------------------------------------------------------------
# 顶元素签名（水：水滴冠 / 叶：顶芽 / 岩：晶棱 / 老大：金冠）
# ---------------------------------------------------------------------------

def _top_water(b, W, H, D, pal, tier):
    n = {"small": 1, "medium": 2, "large": 3, "boss": 3}[tier]
    base_z = H * 0.985
    _droplet(b, (0.0, 0.0, base_z), 0.105 * W, 0.075 * H, pal["jelly_hi"],
             n=6)
    if n >= 2:
        for s in (-1, 1):
            _droplet(b, (s * 0.215 * W, s * 0.06 * D, base_z - 0.010 * H),
                     0.062 * W, 0.048 * H, pal["jelly_hi"], n=6,
                     rot=(0.0, s * 18.0, 0.0))
    if n >= 3:
        for s in (-1, 1):
            _droplet(b, (s * 0.330 * W, -s * 0.10 * D, base_z - 0.020 * H),
                     0.044 * W, 0.032 * H, pal["jelly_hi"], n=6,
                     rot=(0.0, s * 30.0, 0.0))


def _top_leaf(b, W, H, D, pal, tier):
    """顶芽：2 / 3 / 5 片叶子（大号是"mini canopy"）。"""
    sets = {"small": ((-30.0, 30.0),), "medium": ((-40.0, 0.0, 40.0),),
            "large": ((-62.0, -32.0, 0.0, 32.0, 62.0),),
            "boss": ((-62.0, -32.0, 0.0, 32.0, 62.0),)}
    yaws = sets[tier][0]
    L = {"small": 0.150, "medium": 0.190, "large": 0.230,
         "boss": 0.190}[tier] * H
    wd = 0.22 * W
    for i, yaw in enumerate(yaws):
        up = 1.0 if i % 2 == 0 else 0.86
        _leaf_blade(b, (0.04 * W * math.sin(math.radians(yaw * 1.7)), 0.0,
                        H * 0.975), L * up, wd, yaw, -22.0 - 6.0 * (i % 2),
                    pal["leaf_hi"] if i % 2 == 0 else pal["leaf_dark"],
                    0.052 * D)


def _top_rock(b, W, H, D, pal, tier):
    """晶棱：从顶盖斜着戳上去的 3 / 5 根棱柱。"""
    n = {"small": 3, "medium": 4, "large": 6, "boss": 6}[tier]
    for i in range(n):
        a = -70.0 + 140.0 * (i / float(max(n - 1, 1)))
        rad = math.radians(a)
        base = (0.16 * W * math.sin(rad), 0.12 * D * math.cos(rad), H * 0.985)
        tip = (base[0] + 0.30 * W * math.sin(rad),
               base[1] + 0.26 * D * math.cos(rad), H + (0.10 + 0.05 * (i % 2)) * H * 0.22)
        b.beam(base, tip, 0.052 * W, n=4, phase=math.pi / 4, r_top=0.006 * W,
               color=pal["rock_l"] if i % 2 else pal["rock_m"])


def _top_boss(b, W, H, D, pal):
    """金铁王冠：8 边冠箍 + 8 根长短相间的冠齿 + 前额赤晶。

    总高占比：0.950（起）+ 0.100（箍）+ 0.100（齿）+ 0.015（齿尖球）= 1.161H，
    所以老大的主体占比是 1/1.161 = 0.861（生成器里按这个数核对）。
    """
    R = _oct_r(W)
    z0 = H * 0.950
    band_h = 0.100 * H
    b.ring(8, 0.300 * R, 0.372 * R, z0, z0 + band_h, phase=math.pi / 8,
           zone=MAT_MAIN, color=pal["gold"])
    # 冠箍下缘的暗金压条
    b.ring(8, 0.296 * R, 0.380 * R, z0 - 0.020 * H, z0,
           phase=math.pi / 8, zone=MAT_MAIN, color=pal["gold_d"])
    for k in range(8):
        a = math.pi / 8 + TAU * k / 8
        px, py = math.cos(a), math.sin(a)
        tall = 1.0 if k % 2 == 0 else 0.62
        hh = (0.100 * tall) * H
        wd = 0.105 * W
        # 冠齿：从箍顶往外上方戳
        c = (px * 0.335 * R, py * 0.335 * R, z0 + band_h)
        b.add(*p_taper_box(wd, 0.070 * D, wd * 0.42, 0.040 * D, 0.0, hh),
              zone=MAT_MAIN, color=pal["gold"],
              matrix=mat_trs(c, (-14.0 * py, 14.0 * px, 0.0)))
        # 齿尖小金球
        b.bvbox(0.030 * W, 0.030 * D, 0.030 * W, bevel=0.006,
                at=(c[0] + px * 0.008 * W, c[1] + py * 0.008 * W,
                    c[2] + hh * 0.96), color=pal["gold_d"])
    # 前额赤晶（朝 +Y）
    b.add(*p_cone(4, 0.052 * W, 0.0, 0.040 * D), zone=MAT_MAIN,
          color=pal["gem"],
          matrix=mat_trs((0.0, 0.345 * R, z0 + band_h * 0.5), (90.0, 0.0, 45.0)))


# ---------------------------------------------------------------------------
# 体内悬浮件（core_float）
# ---------------------------------------------------------------------------

def _core_water(b, W, H, D, pal, tier):
    """体内气泡群 + 中央水核。

    ★ 气泡一律收在 |x| ≤ 0.14W 的**中轴带**里。理由不是审美：
      半身特写的"保护区"要求气泡完整在画内，一颗跑到 0.23W 的气泡
      会把 fill 从 0.96 顶到 0.79（实测），整张头像跟着缩水 18%。
    """
    n = {"small": 3, "medium": 6, "large": 9, "boss": 6}[tier]
    if tier in ("medium", "large"):
        b.add(*p_bevel_box(0.26 * W, 0.20 * D, 0.26 * H, 0.045 * W),
              zone=MAT_GLOW, color=(1.0, 1.0, 1.0),
              matrix=mat_trs((0.0, 0.02 * D, 0.50 * H), (0.0, 22.0, 0.0)))
    spots = [(0.00, 0.02, 0.58, 0.115), (-0.10, 0.10, 0.44, 0.088),
             (0.09, -0.06, 0.66, 0.078), (0.05, 0.14, 0.38, 0.060),
             (-0.07, -0.12, 0.72, 0.066), (0.12, 0.06, 0.52, 0.058),
             (-0.13, 0.00, 0.60, 0.050), (0.02, -0.14, 0.80, 0.046),
             (-0.04, 0.16, 0.30, 0.042)]
    for i in range(min(n, len(spots))):
        (fx, fy, fz, fs) = spots[i]
        sz = fs * W
        # 方块气泡（12 tri）而不是倒角盒（44 tri）：大号 9 颗港式差 290 tri，
        # 而 256 px 上"倒角"根本看不见 —— 面数的钱要花在脸和岩刺上。
        b.add(*p_box(sz, sz * 0.9, sz), zone=MAT_GLOW,
              color=(1.0, 1.0, 1.0),
              matrix=mat_trs((fx * W, fy * D, fz * H),
                             (0.0, 18.0 + 11.0 * i, 12.0 * i)))


def _core_leaf(b, W, H, D, pal, tier):
    """体内悬浮叶 + 小枝 + 生物微光心（全部收在中轴带，见 _core_water 的注释）。"""
    n = {"small": 3, "medium": 5, "large": 8, "boss": 8}[tier]
    spots = [(-0.07, 0.06, 0.52, 20.0), (0.08, 0.02, 0.63, -28.0),
             (0.02, -0.10, 0.74, 12.0), (-0.11, -0.04, 0.66, 40.0),
             (0.10, 0.10, 0.46, -16.0), (-0.03, 0.12, 0.58, 32.0),
             (0.12, -0.06, 0.70, -38.0), (-0.09, 0.08, 0.80, 8.0)]
    for i in range(min(n, len(spots))):
        (fx, fy, fz, tilt) = spots[i]
        _leaf_blade(b, (fx * W, fy * D, fz * H), 0.17 * H, 0.13 * W,
                    18.0 * (i % 3) - 18.0, tilt,
                    pal["leaf_dark"] if i % 2 == 0 else pal["leaf_hi"],
                    0.045 * D, zone=MAT_MAIN)
    # 小枝（两根，斜穿体内）
    for (x0, y0, z0, x1, y1, z1) in ((-0.09, 0.04, 0.44, 0.06, -0.02, 0.66),
                                     (0.04, -0.08, 0.58, 0.10, 0.06, 0.44)):
        b.beam((x0 * W, y0 * D, z0 * H), (x1 * W, y1 * D, z1 * H),
               0.022 * W, n=4, phase=math.pi / 4, r_top=0.012 * W,
               color=pal["twig"])
    # 生物微光心（在体内正中，尺寸随档位）
    hs = {"small": 0.16, "medium": 0.20, "large": 0.24, "boss": 0.24}[tier]
    b.add(*p_bevel_box(hs * W, hs * D * 0.8, hs * W * 1.1, 0.03 * W),
          zone=MAT_GLOW, color=(1.0, 1.0, 1.0),
          matrix=mat_trs((0.0, 0.0, 0.52 * H), (0.0, 18.0, 0.0)))


def _core_rock(b, W, H, D, pal, tier):
    """琥珀矿核：八面体（两个四棱锥对拼）+ 碎晶。"""
    s = {"small": 0.17, "medium": 0.22, "large": 0.26, "boss": 0.26}[tier]
    h = s * W
    cz = 0.50 * H
    for k in (-1, 1):
        b.add(*p_cone(4, 0.62 * h, 0.0, k * 0.85 * h), zone=MAT_GLOW,
              color=(1.0, 1.0, 1.0),
              matrix=mat_trs((0.0, 0.0, cz), (0.0, 0.0, 45.0)))
    # 内核外面挂 3 块不发光碎晶（把"矿"读出来）
    for i, (fx, fy, fz, fs) in enumerate(((-0.10, 0.08, 0.62, 0.055),
                                          (0.11, -0.05, 0.44, 0.048),
                                          (0.02, 0.10, 0.72, 0.040))):
        b.add(*p_cone(4, fs * W, 0.0, 0.11 * W), zone=MAT_MAIN,
              color=pal["rock_l"] if i % 2 else pal["rock_m"],
              matrix=mat_trs((fx * W, fy * D, fz * H), (24.0 * i, 18.0, 30.0 * i)))


def _core_boss(b, W, H, D, pal, tier=None):
    """双生核 + 皇家藤蔓。"""
    for s in (-1, 1):
        b.add(*p_bevel_box(0.18 * W, 0.15 * D, 0.24 * H, 0.032 * W),
              zone=MAT_GLOW, color=(1.0, 1.0, 1.0),
              matrix=mat_trs((s * 0.15 * W, 0.02 * D, 0.48 * H),
                             (0.0, s * 24.0, 0.0)))
    for (x0, y0, z0, x1, y1, z1) in (
            (-0.16, 0.08, 0.30, 0.07, -0.04, 0.62),
            (0.15, -0.06, 0.66, -0.04, 0.08, 0.40),
            (0.0, 0.12, 0.36, 0.0, -0.10, 0.70)):
        b.beam((x0 * W, y0 * D, z0 * H), (x1 * W, y1 * D, z1 * H),
               0.024 * W, n=4, phase=math.pi / 4, r_top=0.010 * W,
               color=pal["gold_d"])


# ---------------------------------------------------------------------------
# 表面件（水珠 / 岩刺）
# ---------------------------------------------------------------------------

def _surface_water_beads(b, W, H, D, pal, tier, body):
    """贴着壳体上部的几颗水珠（绑 body_squash，跟着壳一起挤）。

    ★ 水珠必须在**上半个身子**且比壳体最大的地方收进来一点：
      放在腰最宽处 + 朝外一伸，包围盒立刻胖 5%（实测 0.88 → 0.9265）。
    """
    n = {"small": 3, "medium": 5, "large": 6, "boss": 6}[tier]
    ln = 0.052 * W
    for i in range(n):
        u = i / float(max(n - 1, 1))
        a = -52.0 + 104.0 * u
        rad = math.radians(a)
        zf = 0.50 + 0.22 * ((i * 41) % 100) / 100.0
        hw = body["half_w"](zf) * 0.94
        fd = body["front"](zf) * 0.94
        _droplet(b, (hw * math.sin(rad), fd * math.cos(rad), zf * H),
                 0.030 * W, ln, pal["jelly_hi"], n=6,
                 rot=(90.0, 0.0, 180.0 - a))


def _surface_rock_spikes(b, W, H, D, pal, tier):
    """表面岩刺：从体表斜着扎出去，构成"粗粝"的剪影。

    ★ 三条尺寸纪律（每条都是量出来的）
      1. **四根正方位主刺**（+X/−X/+Y/−Y）尖端正好落在 0.5W/0.5D ——
         SPEC 表里岩石比同档水/叶大 2%，那 2% 就是留给岩刺的余量；
         只按均分角度铺时，n=4 恰好没有一根落在 ±Y 上，包围盒被量短 12%。
      2. 其余斜刺尖端收到 0.47，不参与撑包围盒。
      3. 起点 0.40 半径（壳面 0.44）：刺根埋在壳里，只有尖端才读得到。
    """
    n = {"small": 4, "medium": 7, "large": 11, "boss": 11}[tier]
    card = ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))
    dirs = [(ux, uy, 0.500) for (ux, uy) in card]
    extra = max(0, n - 4)
    for k in range(extra):
        a = math.radians(45.0 + 360.0 * k / float(max(extra, 1)))
        dirs.append((math.sin(a), math.cos(a), 0.470))
    for i, (ux, uy, reach) in enumerate(dirs):
        zf = 0.30 + 0.52 * ((i * 37) % 100) / 100.0
        # 系数是**全宽的分数**：起点 0.40W（壳面在 0.44W 内侧），
        # 尖端 reach×W（reach=0.50 → 正好半宽 = 包围盒边缘）
        bx, by = 0.40 * W * ux, 0.40 * D * uy
        tx, ty = reach * W * ux, reach * D * uy
        lift = 0.62 * (math.hypot(tx - bx, ty - by))
        col = (pal["rock_l"], pal["rock_m"], pal["rock_d"])[i % 3]
        b.beam((bx, by, zf * H), (tx, ty, zf * H + lift),
               (0.050 + 0.012 * (i % 3)) * W, n=4, phase=math.pi / 4,
               r_top=0.006 * W, color=col)


# ---------------------------------------------------------------------------
# 总装：一件史莱姆 = body_squash 一个 Builder + core_float 一个 Builder
# ---------------------------------------------------------------------------

def build_slime(element: str, tier: str, W: float, H_total: float, D: float,
                mats: dict, opts: dict = None) -> dict:
    """建一件史莱姆的几何。**不建骨架、不绑定、不导出**。

    参数
    ----
    element  : "water" / "leaf" / "rock" / "boss"
    tier     : "small" / "medium" / "large" / "boss"
    W, D     : 成品包围盒宽 / 深（m）
    H_total  : 成品总高（含顶芽/王冠）；胶体主体高度由元素的高占比反算
    mats     : `create_slime_materials()` 的三槽
    opts     : body_frac（胶体占总高比例）等覆盖项

    返回
    ----
    {"body_squash": Builder, "core_float": Builder,
     "info": {"H_body", "front", "half_w", "top_z"}}
    """
    opts = opts or {}
    pal = SLIME_PAL[element]
    # 主体高度占比 = 1 / (1 + 顶元素签名在主体之上的"净高比")，见各 _top_* 的几何
    body_frac = float(opts.get("body_frac", {
        "water": 0.943, "leaf": 0.869, "rock": 0.968, "boss": 0.861}[element]))
    H = H_total * body_frac

    bo = _slime_builder("slime_body", mats)
    co = _slime_builder("slime_core", mats)

    body = BODY_BUILDERS[element](bo, W, H, D, pal, tier)

    # 表面件（水珠 / 岩刺 / 外披叶）—— 全部绑 body_squash
    if element == "water":
        _surface_water_beads(bo, W, H, D, pal, tier, body)
    elif element == "rock":
        _surface_rock_spikes(bo, W, H, D, pal, tier)
    elif element == "leaf":
        _surface_leaf_plates(bo, W, H, D, pal, tier)

    # 脸（每件都有眼 + 嘴，没有例外）
    _slime_eyes(bo, co, W, H, D, pal, tier, body)
    _slime_mouth(bo, W, H, D, pal, tier, body, element)

    # 顶元素签名
    if element == "water":
        _top_water(bo, W, H, D, pal, tier)
    elif element == "leaf":
        _top_leaf(bo, W, H, D, pal, tier)
    elif element == "rock":
        _top_rock(bo, W, H, D, pal, tier)
    else:
        _top_boss(bo, W, H, D, pal)

    # 体内悬浮件（绑 core_float）
    CORE_BUILDERS = {"water": _core_water, "leaf": _core_leaf,
                     "rock": _core_rock, "boss": _core_boss}
    CORE_BUILDERS[element](co, W, H, D, pal, tier)

    return {"body_squash": bo, "core_float": co,
            "info": {"H_body": H, "H_total": H_total,
                     "front": body["front"], "top_z": H}}


if __name__ == "__main__":
    _selftest()
