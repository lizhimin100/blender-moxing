# -*- coding: utf-8 -*-
"""wi_art03_parts.py —— ART_03 共享低模构件家族（倒角与细分彻底分离）。

本模块只产出**低模手工面**：
  * 曲面细分（Subdivision Surface / Catmull-Clark）使用数恒为 0；
  * 局部倒角只在 `ArchBuilder.finalize()` 里以低段数选择性执行；
  * 全平面着色，GLB 显式导出 NORMAL（由 `wi_building_parts.export_glb` 负责）。

坐标约定与全仓库一致：X 右 / Y 前（导出后 −Z）/ Z 上，地面 z = 0，原点在占地中心。
构件家族：
  · 通用局部坐标几何 / 尖拱窗 / 玫瑰窗 / 拱券石套 / 台阶
  · 布面、脊帐、钟形帐、披檐与营火
  · 骑士营战马（八边桶身 + 颈脊鬃 + 关节腿 + 马具）
  · 石塔 / 尖顶 / 海楼 / 料槽 / 干草 / 枪架等
"""

from __future__ import annotations

import math

import bpy
from mathutils import Euler, Matrix, Vector

import wi_building_parts as BP
import bslib as L

TAU = math.tau
D = math.radians

# 墙面朝向（局部 +Y = 外法线）→ local_matrix yaw
FACE_Y = 0.0
FACE_X = -90.0
FACE_NEG_X = 90.0
FACE_NEG_Y = 180.0


# ===========================================================================
# 1. 基础几何辅助（全部以局部坐标建模，再乘 M 落到世界）
# ===========================================================================

def M_at(center, yaw=0.0, tilt=0.0, roll=0.0):
    return BP.local_matrix(center, tilt, yaw, roll)


def _add_ob(b, ob, name, bevel=0.0, seg=1):
    return b.add(ob, name, bevel=bevel, seg=seg)


def mesh(b, name, verts, faces, mat, M=None, recalc=True, bevel=0.0, seg=1):
    if M is not None:
        verts = [tuple(M @ Vector(v)) for v in verts]
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), verts, faces, b.m(mat), recalc=recalc)
    return _add_ob(b, ob, name, bevel, seg)


def poly_local(b, name, pts_xz, y, mat, M=None, outward=1.0):
    """局部 XZ 平面单面多边形（外法线沿局部 ±Y）。"""
    pts = [tuple(p) for p in pts_xz]
    a2 = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
             for i in range(len(pts)))
    # 法线 +Y 时 signed area(x,z) 为负
    if (a2 > 0 and outward > 0) or (a2 < 0 and outward < 0):
        pts.reverse()
    verts = [(x, y, z) for x, z in pts]
    return mesh(b, name, verts, [tuple(range(len(verts)))], mat, M=M, recalc=False)


def thick_poly(b, name, pts_xz, y0, y1, mat, M=None, bevel=0.0, seg=1):
    """局部 XZ 多边形沿 Y 从 y0 拉伸到 y1（闭合体）。"""
    pts = [tuple(p) for p in pts_xz]
    n = len(pts)
    verts = [(x, y0, z) for x, z in pts] + [(x, y1, z) for x, z in pts]
    faces = [tuple(reversed(range(0, n))), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    return mesh(b, name, verts, faces, mat, M=M, recalc=True, bevel=bevel, seg=seg)


def sloped_poly(b, name, pts_xz, y_fn, thick, mat, M=None, bevel=0.0, seg=1):
    """贴合外张墙面的多边形厚片：每个 (x,z) 的 y 由 y_fn(z) 决定（门洞暗面 / 贴墙板）。"""
    m = len(pts_xz)
    front = [(x, y_fn(z) + thick * 0.5, z) for x, z in pts_xz]
    back = [(x, y_fn(z) - thick * 0.5, z) for x, z in pts_xz]
    verts = front + back
    faces = [tuple(range(m)), tuple(reversed(range(m, 2 * m)))]
    for i in range(m):
        j = (i + 1) % m
        faces.append((i, j, m + j, m + i))
    return mesh(b, name, verts, faces, mat, M=M, recalc=True, bevel=bevel, seg=seg)


def lbox(b, name, center, size, mat, M=None, rot=None, bevel=0.0, seg=1):
    """局部坐标盒；rot=(rx,ry,rz) 弧度，先绕自身中心旋转再乘 M。"""
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    vv = [Vector(p) for p in ((-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
                              (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz))]
    if rot:
        R = Euler(rot, "XYZ").to_matrix()
        vv = [R @ v for v in vv]
    c = Vector(center)
    vv = [tuple(v + c) for v in vv]
    ff = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return mesh(b, name, vv, ff, mat, M=M, recalc=True, bevel=bevel, seg=seg)


def lbeam(b, name, p0, p1, w, t, mat, M=None, up="Z", bevel=0.0, seg=1):
    """局部空间两点梁：先生成局部盒，再乘 M。p0/p1 为局部坐标。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    if d.length < 1e-8:
        return None
    c = (p0 + p1) * 0.5
    # 用 track quat 求朝向矩阵；up 与梁轴平行时自动换一根安全参考轴
    dn = d.normalized()
    axes = {"X": Vector((1, 0, 0)), "Z": Vector((0, 0, 1))}
    # to_track_quat("Y", up) 的 up 不能也是 "Y"；在 X/Z 里挑与梁轴夹角足够大的那根
    safe_up = "Z" if abs(dn.z) < 0.92 else "X"
    q = dn.to_track_quat("Y", safe_up)
    R = q.to_matrix().to_4x4()
    ob = L.box("%s_%s" % (b.prefix, name), (0, 0, 0), (w, d.length, t), b.m(mat))
    # 手工把局部顶点转到 (c + R)，避免依赖 bpy 变换状态
    me = ob.data
    for v in me.vertices:
        p = (R @ v.co) + c
        v.co = (M @ p) if M is not None else p
    _add_ob(b, ob, name, bevel, seg)
    return ob


def thick_shell(b, name, grid, thick, mat, M=None, edge_mat=None, edge_cols=(0, -1),
                edge_halfw=0.045, edge_thick=0.032, inward_center=None):
    """把 [(y, [(x,z), ...]), ...] 的曲面网格加厚成壳（披毯 / 鞍垫）。

    grid: 沿 y 的若干行，每行是沿截面从左到右的 (x,z) 点列。
    inward_center: (y, z_ref) 用于把内层朝中心收 thick；缺省按每行平均 x/z 收。
    """
    rows = len(grid)
    cols = len(grid[0][1])
    outer, inner = [], []
    for y, pts in grid:
        if inward_center is not None:
            xc, zc = inward_center
        else:
            xc = sum(p[0] for p in pts) / len(pts)
            zc = sum(p[1] for p in pts) / len(pts) - 0.15
        row_o, row_i = [], []
        for (x, z) in pts:
            d = Vector((x - xc, 0.0, z - zc))
            if d.length < 1e-6:
                d = Vector((0, 0, 1))
            d.normalize()
            row_o.append(Vector((x, y, z)))
            row_i.append(Vector((x, y, z)) - d * thick)
        outer.append(row_o)
        inner.append(row_i)
    verts = []
    for row in outer:
        verts += [tuple(p) for p in row]
    for row in inner:
        verts += [tuple(p) for p in row]
    n = rows * cols
    faces = []
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = r * cols + c
            b_ = (r + 1) * cols + c
            faces.append((a, a + 1, b_ + 1, b_))                 # outer
            faces.append((n + a, n + b_, n + b_ + 1, n + a + 1))  # inner
    # 四条边
    for r in range(rows - 1):
        for c in (0, cols - 1):
            a, b_ = r * cols + c, (r + 1) * cols + c
            faces.append((a, b_, n + b_, n + a))
    for c in range(cols - 1):
        for r in (0, rows - 1):
            a, b_ = r * cols + c, r * cols + c + 1
            faces.append((a, b_, n + b_, n + a))
    ob = mesh(b, name, verts, faces, mat, M=M, recalc=True)
    # 沿指定列铺金边（贴着外层外表面略凸）
    if edge_mat:
        for c in list(edge_cols):
            pts = []
            for r in range(rows):
                p = outer[r][c]
                q = inner[r][c]
                nrm = (p - q).normalized() if (p - q).length > 1e-6 else Vector((0, 0, 1))
                pts.append(p + nrm * (edge_thick * 0.42))
            ribbon_strip(b, "%s_edge_%d" % (name, c if c >= 0 else cols + c), pts, edge_halfw,
                         edge_thick, edge_mat, M=M, axis=Vector((0, 1, 0)))
    return ob


def lcylinder(b, name, c, r, depth, mat, M=None, axis="X", segs=8, phase=0.0, bevel=0.0):
    """局部坐标短圆柱（徽章 / 桶轴 / 轮毂）。axis ∈ X/Y/Z，居中于 c。"""
    c = Vector(c)
    h = depth * 0.5
    verts, faces = [], []
    for s in range(segs):
        a = phase + TAU * s / segs
        ca, sa = math.cos(a), math.sin(a)
        if axis == "X":
            ring = [(c.x - h, c.y + r * ca, c.z + r * sa), (c.x + h, c.y + r * ca, c.z + r * sa)]
        elif axis == "Y":
            ring = [(c.x + r * ca, c.y - h, c.z + r * sa), (c.x + r * ca, c.y + h, c.z + r * sa)]
        else:
            ring = [(c.x + r * ca, c.y + r * sa, c.z - h), (c.x + r * ca, c.y + r * sa, c.z + h)]
        verts += ring
    for s in range(segs):
        j = (s + 1) % segs
        a0, a1, b0, b1 = 2 * s, 2 * j, 2 * s + 1, 2 * j + 1
        faces.append((a0, a1, b1, b0))
    faces.append(tuple(2 * s for s in range(segs)))
    faces.append(tuple(2 * s + 1 for s in reversed(range(segs))))
    return mesh(b, name, verts, faces, mat, M=M, recalc=True, bevel=bevel)


def diamond(b, name, c, size, mat, M=None, rot=None):
    """八面体小块（眼 / 鼻孔 / 饰钉）。"""
    c = Vector(c)
    sx, sy, sz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    vv = [Vector((sx, 0, 0)), Vector((0, sy, 0)), Vector((-sx, 0, 0)), Vector((0, -sy, 0)),
          Vector((0, 0, sz)), Vector((0, 0, -sz))]
    if rot:
        R = Euler(rot, "XYZ").to_matrix()
        vv = [R @ v for v in vv]
    vv = [tuple(v + c) for v in vv]
    ff = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (1, 0, 5), (2, 1, 5), (3, 2, 5), (0, 3, 5)]
    return mesh(b, name, vv, ff, mat, M=M, recalc=True)


def loft(b, name, rings, mat, M=None, caps=True, bevel=0.0, seg=1):
    ob = BP._loft_rings("%s_%s" % (b.prefix, name), rings, b.m(mat), xform=M, caps=caps)
    return _add_ob(b, ob, name, bevel, seg)


def ribbon_strip(b, name, pts, half_w, thick, mat, M=None, axis=Vector((1, 0, 0)), normal=None):
    """沿一条空间折线铺一条矩形截面的带（额白 / 鬃脊 / 引带）。"""
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if n < 2:
        return None
    verts = []
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - p).normalized()
        elif i == n - 1:
            t = (p - pts[i - 1]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        if normal is None:
            u = Vector(axis)
            u = (u - t * u.dot(t))
            if u.length < 1e-6:
                u = t.cross(Vector((0, 0, 1)))
            u.normalize()
            v = t.cross(u).normalized()
        else:
            v = Vector(normal)
            v = (v - t * v.dot(t))
            if v.length < 1e-6:
                v = t.cross(axis)
            v.normalize()
            u = v.cross(t).normalized()
        # 截面 4 角：底左 / 底右 / 顶右 / 顶左
        verts += [tuple(p - u * half_w - v * (thick * 0.5)),
                  tuple(p + u * half_w - v * (thick * 0.5)),
                  tuple(p + u * half_w + v * (thick * 0.5)),
                  tuple(p - u * half_w + v * (thick * 0.5))]
    faces = [(3, 2, 1, 0)]
    for i in range(n - 1):
        a, b2 = i * 4, (i + 1) * 4
        faces += [(a, a + 1, b2 + 1, b2), (a + 1, a + 2, b2 + 2, b2 + 1),
                  (a + 2, a + 3, b2 + 3, b2 + 2), (a + 3, a, b2, b2 + 3)]
    e = (n - 1) * 4
    faces.append((e, e + 1, e + 2, e + 3))
    return mesh(b, name, verts, faces, mat, M=M, recalc=True)


# ---------------------------------------------------------------------------
# 拱形 / 窗 / 门套
# ---------------------------------------------------------------------------

def arch_pts(w, z0, z_spring, rise, n=4, pointed=0.0):
    """闭合尖拱/圆拱轮廓（XZ，左下→左上→拱顶→右下）。w 为半宽。"""
    p = 1.0 + 0.9 * max(0.0, pointed)
    q = 1.0 - 0.28 * max(0.0, pointed)
    left = [(-w, z0), (-w, z_spring)]
    for k in range(1, n + 1):
        t = k / float(n)
        a = t * math.pi * 0.5
        x = -w * (max(0.0, math.cos(a)) ** p)
        z = z_spring + rise * (max(0.0, math.sin(a)) ** q)
        left.append((x, z))
    right = [(-x, z) for x, z in reversed(left[2:-1])] + [(w, z_spring), (w, z0)]
    return left + right


def arch_band(b, name, w, z0, z_spring, rise, band, depth, mat, M=None,
              pointed=0.0, n=4, y_back=0.0, y_front=None, bevel=0.0):
    """尖/圆拱石套环：内轮廓 arch_pts(w)，外轮廓外扩 band，沿局部 Y 拉伸 depth。"""
    if y_front is None:
        y_front = y_back + depth
    inner = arch_pts(w, z0, z_spring, rise, n, pointed)
    outer = arch_pts(w + band, z0, z_spring - 0.0, rise + band * 1.12, n, pointed)
    # 外轮廓底部略下压，形成拱脚压边
    outer[0] = (outer[0][0], z0)
    outer[-1] = (outer[-1][0], z0)
    m = len(inner)
    verts = []
    for y in (y_back, y_front):
        verts += [(x, y, z) for x, z in inner]
        verts += [(x, y, z) for x, z in outer]
    ob0, ob1 = 0, m * 2
    faces = []
    for i in range(m - 1):
        j = i + 1
        # front ring (y_front): inner_i, inner_j, outer_j, outer_i
        faces.append((ob1 + m + i, ob1 + m + j, ob1 + j, ob1 + i))
        # back ring
        faces.append((ob0 + i, ob0 + j, ob0 + m + j, ob0 + m + i))
        # outer wall
        faces.append((ob0 + m + i, ob0 + m + j, ob1 + m + j, ob1 + m + i))
        # inner reveal
        faces.append((ob0 + i, ob1 + i, ob1 + j, ob0 + j))
    # 左右拱脚封口
    for idx in (0, m - 1):
        faces.append((ob0 + idx, ob0 + m + idx, ob1 + m + idx, ob1 + idx))
    return mesh(b, name, verts, faces, mat, M=M, recalc=True, bevel=bevel)


def gothic_window(b, name, center, w, h, yaw=FACE_Y, glass="blue_amber", double=False,
                  frame_mat="limestone", frame_band=0.16, recess_mat="void",
                  sill=True, t=None, depth=0.14, pointed=0.42):
    """墙面尖拱彩窗：深洞 + 石套 + 彩色玻璃 + 可选双联 / 石中梃。

    center = 窗底中心（世界坐标），局部 +Y 为外法线，yaw 控制朝向。
    玻璃与窗框略凸出墙面 depth，避免与墙共面闪烁。
    """
    M = M_at(center, yaw=yaw)
    z0, zs, rise = 0.0, h * 0.68, h * 0.32
    ww = w * 0.5
    win = arch_pts(ww, z0, zs, rise, 4, pointed)
    # 深色窗洞（比石框略靠里）
    thick_poly(b, name + "_recess", win, -0.06, depth * 0.40, recess_mat, M=M)
    # 石套
    arch_band(b, name + "_frame", ww, z0, zs, rise, frame_band, depth, frame_mat, M=M,
              pointed=pointed, n=4, y_back=-0.06, y_front=depth)
    # 玻璃面（比石框正面略退 3.5 cm）
    gy = depth - 0.035
    gl = arch_pts(ww * 0.985, z0 + 0.02, zs, rise, 4, pointed)
    poly_local(b, name + "_glass_field", gl, gy, "glass_deep" if glass != "amber_ivory" else "glass_amber", M=M)
    # 色块组合：蓝底 + 金色尖叶 + 象牙顶 / 琥珀底
    if double:
        # 双联：两扇窄窗并排
        for sx in (-1, 1):
            gx = sx * ww * 0.48
            wsub = ww * 0.36
            sub = [(-wsub, z0 + 0.06), (wsub, z0 + 0.06), (wsub, zs + 0.02),
                   (0.0, zs + rise * 0.86), (-wsub, zs + 0.02)]
            sub = [(x + gx, z) for x, z in sub]
            poly_local(b, "%s_glass_sub_%d" % (name, sx + 1), sub, gy + 0.008,
                       "glass_deep", M=M)
            inner = [(-wsub * 0.48, z0 + 0.18), (wsub * 0.48, z0 + 0.18),
                     (wsub * 0.48, zs + 0.08), (0.0, zs + rise * 0.64), (-wsub * 0.48, zs + 0.08)]
            inner = [(x + gx, z) for x, z in inner]
            poly_local(b, "%s_glass_core_%d" % (name, sx + 1), inner, gy + 0.016,
                       "glass_amber" if sx < 0 else "glass_ivory", M=M)
        # 双联中间石梃 + 底部横档
        lbox(b, name + "_mullion", (0.0, depth + 0.02, z0 + h * 0.42), (0.105, depth * 0.75, h * 0.78),
             frame_mat, M=M)
        lbox(b, name + "_transom", (0.0, depth + 0.01, zs - 0.02), (w + 0.04, depth * 0.6, 0.085),
             frame_mat, M=M)
        # 顶部圆玫瑰玻璃
        for k in range(6):
            a0 = TAU * k / 6 + 0.2
            a1 = TAU * (k + 1) / 6 + 0.2
            p0 = (math.cos(a0) * ww * 0.36, zs + rise * 0.55 + math.sin(a0) * ww * 0.36)
            p1 = (math.cos(a1) * ww * 0.36, zs + rise * 0.55 + math.sin(a1) * ww * 0.36)
            poly_local(b, "%s_rose_%d" % (name, k), [(0.0, zs + rise * 0.55), p0, p1], gy + 0.018,
                       "glass_amber" if k % 2 else "glass_deep", M=M)
    else:
        # 单扇：蓝底 + 琥珀尖叶 + 象牙心
        body = [(-ww * 0.58, z0 + 0.10), (ww * 0.58, z0 + 0.10), (ww * 0.58, zs + 0.02),
                (0.0, zs + rise * 0.74), (-ww * 0.58, zs + 0.02)]
        poly_local(b, name + "_glass_body", body, gy + 0.010, "glass_amber", M=M)
        core = [(-ww * 0.26, z0 + 0.22), (ww * 0.26, z0 + 0.22), (ww * 0.26, zs + 0.08),
                (0.33 * ww, zs + 0.20), (0.0, zs + rise * 0.50), (-0.33 * ww, zs + 0.20),
                (-ww * 0.26, zs + 0.08)]
        poly_local(b, name + "_glass_core", core, gy + 0.018, "glass_ivory", M=M)
        # 中梃细石条
        lbox(b, name + "_mullion", (0.0, depth + 0.008, z0 + h * 0.40), (0.055, depth * 0.6, h * 0.70),
             frame_mat, M=M)
        lbox(b, name + "_transom", (0.0, depth + 0.008, zs - 0.08), (w * 0.96, depth * 0.5, 0.050),
             frame_mat, M=M)
    # 窗台
    if sill:
        lbox(b, name + "_sill", (0.0, depth * 0.55, -0.095), (w + frame_band * 2.0 + 0.14, depth + 0.18, 0.16),
             frame_mat, M=M, bevel=0.02)
    return M


def rose_window(b, name, center, r, yaw=FACE_Y, frame_mat="limestone", outer_band=0.22, petals=8,
                depth=0.16, recess_mat="roof_edge", trim_mat="gold"):
    """玫瑰窗：圆形深洞 + 石环 + 8 瓣彩玻 + 石辐 + 金心。center 为窗心。"""
    M = M_at(center, yaw=yaw)
    # 深色圆洞
    cy = lcylinder(b, name + "_recess", (0, -0.02, 0), r + 0.015, depth * 0.55, recess_mat, M=M, axis="Y", segs=16)
    # 外石环（前后两片环 + 外壁，用 16 边）
    ring_in, ring_out = r, r + outer_band
    verts, faces = [], []
    segs = 16
    for s in range(segs):
        a = TAU * s / segs
        ca, sa = math.cos(a), math.sin(a)
        # 4 rings at y=-0.02 (back) and depth (front), inner/outer
        verts += [(ring_in * ca, -0.05, ring_in * sa), (ring_out * ca, -0.05, ring_out * sa),
                  (ring_out * ca, depth, ring_out * sa), (ring_in * ca, depth, ring_in * sa)]
    for s in range(segs):
        b0, b1 = 4 * s, 4 * ((s + 1) % segs)
        faces += [(b0, b0 + 1, b0 + 2, b0 + 3),
                  (b0 + 3, b0 + 2, b1 + 2, b1 + 3),
                  (b0 + 1, b1 + 1, b1 + 2, b0 + 2),
                  (b0, b0 + 3, b1 + 3, b1)]
    mesh(b, name + "_stone_ring", verts, faces, frame_mat, M=M, recalc=True, bevel=0.02)
    # 玻璃花瓣
    gy = depth * 0.54
    for k in range(petals):
        a0 = TAU * (k - 0.34) / petals
        a1 = TAU * (k + 0.34) / petals
        am = TAU * k / petals
        r_in = r * 0.20
        r_mid = r * 0.57
        r_out = r * 0.955
        p = [(r_in * math.cos(am), r_in * math.sin(am)),
             (r_mid * math.cos(a0), r_mid * math.sin(a0)),
             (r_out * math.cos(am), r_out * math.sin(am)),
             (r_mid * math.cos(a1), r_mid * math.sin(a1))]
        gmat = "glass_amber" if k % 2 == 0 else "glass_deep"
        poly_local(b, "%s_petal_%d" % (name, k), p, gy + 0.006, gmat, M=M)
        # 内侧小瓣
        p2 = [(r_in * 0.9 * math.cos(am), r_in * 0.9 * math.sin(am)),
              (r_mid * 0.72 * math.cos(a0 * 0.5 + am * 0.5), r_mid * 0.72 * math.sin(a0 * 0.5 + am * 0.5)),
              (r_out * 0.56 * math.cos(am), r_out * 0.56 * math.sin(am)),
              (r_mid * 0.72 * math.cos(a1 * 0.5 + am * 0.5), r_mid * 0.72 * math.sin(a1 * 0.5 + am * 0.5))]
        poly_local(b, "%s_petal_core_%d" % (name, k), p2, gy + 0.014,
                   "glass_ivory" if k % 2 == 0 else "glass_amber", M=M)
    # 石辐（从中心到环）
    for k in range(petals):
        a = TAU * k / petals
        p0 = (r_in * 0.85 * math.cos(a), gy + 0.055, r_in * 0.85 * math.sin(a))
        p1 = ((r + outer_band * 0.25) * math.cos(a), gy + 0.055, (r + outer_band * 0.25) * math.sin(a))
        lbeam(b, "%s_spoke_%d" % (name, k), p0, p1, 0.085, depth * 0.55, frame_mat, M=M, up="Y")
    # 中心金盘 + 象牙心
    lcylinder(b, name + "_boss", (0, gy + 0.055, 0), r * 0.225, depth * 0.62, trim_mat, M=M, axis="Y", segs=10)
    lcylinder(b, name + "_boss_core", (0, gy + 0.10, 0), r * 0.115, depth * 0.35, "glass_ivory", M=M, axis="Y", segs=8)
    # 环上四颗金色饰钉
    for k in range(4):
        a = TAU * k / 4 + TAU / 8
        lcylinder(b, "%s_stud_%d" % (name, k), ((r + outer_band * 0.5) * math.cos(a), depth + 0.02,
                                               (r + outer_band * 0.5) * math.sin(a)), 0.055, 0.07, trim_mat,
                  M=M, axis="Y", segs=6)
    return M


# ===========================================================================
# 2. 战马（Art.03 重制解剖 + 马具）
# ===========================================================================

def _ellipse_ring_y(y, zc, hw, hh, n=8):
    ring = []
    for k in range(n):
        a = math.pi * 0.5 + TAU * k / n
        ring.append((hw * math.cos(a), y, zc + hh * math.sin(a)))
    return ring


def _oriented_ring(center, tangent, hw, hh, n=8, phase=0.0):
    c = Vector(center)
    t = Vector(tangent).normalized()
    right = Vector((1.0, 0.0, 0.0))
    up = right.cross(t).normalized()
    out = []
    for k in range(n):
        a = phase + TAU * k / n
        out.append(tuple(c + right * (hw * math.cos(a)) + up * (hh * math.sin(a))))
    return out


def _limb_chain(center, tangents, widths, depths, n=6):
    return [_oriented_ring(c, t, w, d, n) for c, t, w, d in zip(center, tangents, widths, depths)]


def _tangents(points):
    pts = [Vector(p) for p in points]
    out = []
    for i in range(len(pts)):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == len(pts) - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        out.append(t.normalized())
    return out


def _up_of(t):
    t = Vector(t).normalized()
    u = Vector((0.0, -t.z, t.y))
    if u.length < 1e-6:
        u = Vector((0, 0, 1))
    u.normalize()
    if u.z < 0:
        u = -u
    return u


def build_cavalry_horse(b, name, origin, yaw_deg=0.0, scale=1.0, coat="horse_coat",
                        dark="horse_dark", mane=None, muzzle=None, pose="stand", kit="full",
                        blanket="team", trim="team_trim", tack="leather", metal="gold",
                        blaze=True, socks="front"):
    """低模战马（全部手工环放样 + 平面着色，无细分、无球体）。

    pose: "stand"（昂首站立）｜"feed"（低头至槽口，口鼻本地高度约 0.69 m）
    kit : "full"（鞍 + 蓝金鞍毯 + 笼头缰绳）｜"blanket"（鞍毯 + 笼头）｜"halter"（仅笼头）
    socks: "front"｜"hind"｜"all"｜None（浅色袜标记，深色马自动跳过）
    """
    s = float(scale)
    T = (Matrix.Translation(Vector(origin)) @ Matrix.Rotation(math.radians(yaw_deg), 4, "Z")
         @ Matrix.Diagonal((s, s, s, 1.0)))
    mane_mat = mane or dark
    muzzle_mat = muzzle or dark

    def ring_t(c, hw, hh):
        return _oriented_ring(c, (0, 0.0, 1.0), hw, hh, 8)

    # ---------------- 躯干：8 环 × 8 边桶身 ----------------
    body = [
        _ellipse_ring_y(-0.92, 1.34, 0.22, 0.25),
        _ellipse_ring_y(-0.72, 1.35, 0.295, 0.325),
        _ellipse_ring_y(-0.42, 1.30, 0.345, 0.365),
        _ellipse_ring_y(-0.10, 1.265, 0.36, 0.375),
        _ellipse_ring_y(0.22, 1.265, 0.35, 0.375),
        _ellipse_ring_y(0.48, 1.29, 0.31, 0.355),
        _ellipse_ring_y(0.68, 1.34, 0.255, 0.315),
        _ellipse_ring_y(0.84, 1.40, 0.185, 0.255),
    ]
    loft(b, name + "_body", body, coat, M=T)

    # ---------------- 颈 / 头路径 ----------------
    if pose == "feed":
        neck_c = [Vector((0, 0.64, 1.43)), Vector((0, 0.85, 1.32)), Vector((0, 1.06, 1.19)),
                  Vector((0, 1.25, 1.07)), Vector((0, 1.40, 0.965))]
        neck_w = [0.245, 0.205, 0.168, 0.135, 0.115]
        neck_h = [0.31, 0.26, 0.215, 0.17, 0.142]
        head_c = [Vector((0, 1.42, 0.955)), Vector((0, 1.55, 0.89)), Vector((0, 1.69, 0.805)),
                  Vector((0, 1.80, 0.74)), Vector((0, 1.885, 0.69))]
        head_w = [0.142, 0.166, 0.145, 0.115, 0.090]
        head_h = [0.152, 0.165, 0.140, 0.112, 0.085]
    elif pose == "graze":
        neck_c = [Vector((0, 0.64, 1.43)), Vector((0, 0.86, 1.30)), Vector((0, 1.02, 1.05)),
                  Vector((0, 1.12, 0.82)), Vector((0, 1.20, 0.64))]
        neck_w = [0.245, 0.205, 0.165, 0.135, 0.112]
        neck_h = [0.31, 0.26, 0.21, 0.17, 0.14]
        head_c = [Vector((0, 1.22, 0.60)), Vector((0, 1.30, 0.50)), Vector((0, 1.39, 0.39)),
                  Vector((0, 1.45, 0.31)), Vector((0, 1.50, 0.25))]
        head_w = [0.142, 0.164, 0.145, 0.115, 0.09]
        head_h = [0.152, 0.162, 0.138, 0.112, 0.085]
    else:
        neck_c = [Vector((0, 0.64, 1.43)), Vector((0, 0.77, 1.62)), Vector((0, 0.89, 1.81)),
                  Vector((0, 0.99, 1.98)), Vector((0, 1.055, 2.085))]
        neck_w = [0.245, 0.205, 0.165, 0.127, 0.110]
        neck_h = [0.31, 0.26, 0.21, 0.165, 0.140]
        head_c = [Vector((0, 1.07, 2.075)), Vector((0, 1.175, 1.975)), Vector((0, 1.295, 1.855)),
                  Vector((0, 1.405, 1.755)), Vector((0, 1.495, 1.675))]
        head_w = [0.145, 0.166, 0.146, 0.115, 0.090]
        head_h = [0.155, 0.165, 0.140, 0.112, 0.086]

    nt = _tangents(neck_c)
    neck_rings = [_oriented_ring(c, t, w, h, 8) for c, t, w, h in zip(neck_c, nt, neck_w, neck_h)]
    loft(b, name + "_neck", neck_rings, coat, M=T)

    ht = _tangents(head_c)
    head_rings = [_oriented_ring(c, t, w, h, 8) for c, t, w, h in zip(head_c, ht, head_w, head_h)]
    loft(b, name + "_head", head_rings, coat, M=T)

    # 深色口鼻袖（最后 30% 头部）
    mz_c = [head_c[3].lerp(head_c[4], 0.55), head_c[4].lerp(head_c[4] + ht[4] * 0.09, 0.5),
            head_c[4] + ht[4] * 0.105]
    mz_t = [ht[3], ht[4], ht[4]]
    mz_rings = [_oriented_ring(c, t, w, h, 8) for c, t, w, h in zip(
        mz_c, mz_t, [head_w[3] * 0.93, head_w[4] * 0.98, head_w[4] * 0.70],
        [head_h[3] * 0.93, head_h[4] * 0.99, head_h[4] * 0.72])]
    loft(b, name + "_muzzle", mz_rings, muzzle_mat, M=T)

    # 双耳（四边锥）
    poll = head_c[0]
    poll_t = ht[0]
    poll_u = _up_of(poll_t)
    for sx in (-1, 1):
        base = poll + Vector((sx * 0.072, -0.012, 0.0)) + poll_u * (head_h[0] * 0.84) - poll_t * 0.03
        tip = base + Vector((sx * 0.035, -0.060, 0.215))
        axis = (tip - base).normalized()
        r0 = _oriented_ring(base, axis, 0.046, 0.040, 4, phase=math.pi / 4)
        r1 = _oriented_ring(base.lerp(tip, 0.55), axis, 0.036, 0.030, 4, phase=math.pi / 4)
        r2 = _oriented_ring(tip, axis, 0.009, 0.009, 4, phase=math.pi / 4)
        loft(b, "%s_ear_%d" % (name, sx + 1), [r0, r1, r2], coat, M=T)
        # 内耳深色小片
        in_base = base + Vector((0.0, 0.030, 0.0)) - Vector((sx * 0.014, 0.0, 0.0)) + axis * 0.022
        in_tip = tip + Vector((0.0, 0.038, 0.0)) - Vector((sx * 0.010, 0.0, 0.0))
        ribbon_strip(b, "%s_ear_in_%d" % (name, sx + 1), [in_base, in_base.lerp(in_tip, 0.56), in_tip],
                     0.021, 0.014, muzzle_mat, M=T, axis=Vector((1, 0, 0)))

    # 眼 / 鼻孔
    for sx in (-1, 1):
        eye_c = head_c[1] + Vector((sx * (head_w[1] * 0.965), 0.0, 0.0)) + Vector((0.0, 0.015, 0.045))
        diamond(b, "%s_eye_%d" % (name, sx + 1), eye_c, (0.040, 0.095, 0.068), "void", M=T)
        # 眉骨小亮块（增强表情）
        brow_c = eye_c + Vector((sx * 0.004, -0.005, 0.075))
        diamond(b, "%s_brow_%d" % (name, sx + 1), brow_c, (0.045, 0.14, 0.038), mane_mat, M=T)
        nos_c = head_c[4] + Vector((sx * (head_w[4] * 0.62), 0.0, 0.0)) + ht[4] * 0.01 + Vector((0, 0.0, 0.015))
        diamond(b, "%s_nostril_%d" % (name, sx + 1), nos_c, (0.036, 0.060, 0.050), "void", M=T)

    # 额白
    if blaze and coat != "horse_dark":
        pts = []
        for k in (1, 2, 3, 4):
            up = _up_of(ht[k])
            pts.append(head_c[k] + up * (head_h[k] * 0.985 + 0.012))
        ribbon_strip(b, name + "_blaze", pts, 0.045, 0.030, "target_ivory", M=T)


    # ---------------- 鬃脊（贴颈脊的连续薄鳍 + 三处起伏，不做锯齿板） ----------------
    crest_base, crest_mid, crest_top = [], [], []
    for k in range(len(neck_c)):
        t = nt[k]
        up = _up_of(t)
        base = neck_c[k] + up * (neck_h[k] * 0.955) - t * 0.015
        jag = (0.050, 0.092, 0.118, 0.100, 0.070)[k % 5]
        top = neck_c[k] + up * (neck_h[k] + jag) - t * (0.085 + 0.015 * (k % 2))
        crest_base.append(base)
        crest_top.append(top)
        crest_mid.append(base.lerp(top, 0.66) + Vector((0.018, 0.0, 0.0)))
    # 主鳍（薄）
    ribbon_strip(b, name + "_mane_crest", crest_mid, 0.034, 0.105, mane_mat, M=T, axis=Vector((1, 0, 0)))
    # 侧披鬃绺（4 片短斜片，贴向右侧颈面，不再垂直立起）
    for k in range(len(neck_c) - 1):
        p0 = crest_base[k].lerp(crest_top[k], 0.72)
        p1 = crest_base[k + 1].lerp(crest_top[k + 1], 0.72)
        c = (p0 + p1) * 0.5
        seg = (p1 - p0)
        # 顺颈方向的一小片深色鬓发（厚 0.05，宽 0.075，沿颈脊向后下掠）
        lbox(b, "%s_mane_lock_%d" % (name, k), tuple(c + Vector((0.020, 0.006, -0.055))),
             (0.060, max(0.10, seg.length * 0.92), 0.15), mane_mat, M=T,
             rot=(math.atan2(seg.z, seg.y) - 0.26, D(-7), D(-14)))
    # 额发（窄小一缕）
    poll_up = _up_of(ht[0])
    fl0 = head_c[0] + poll_up * (head_h[0] + 0.012) + ht[0] * 0.005
    fl1 = head_c[1] + _up_of(ht[1]) * (head_h[1] + 0.050) + ht[1] * 0.006
    fl2 = head_c[2] + _up_of(ht[2]) * (head_h[2] + 0.020) + ht[2] * 0.004
    ribbon_strip(b, name + "_forelock", [fl0, fl0.lerp(fl1, 0.58) + Vector((0.015, 0, 0.012)), fl2],
                 0.038, 0.045, mane_mat, M=T, axis=Vector((1, 0, 0)))

    # ---------------- 尾 ----------------
    if pose == "feed":
        tail_path = [(0, -0.84, 1.50), (0, -1.00, 1.42), (0, -1.10, 1.26), (0, -1.13, 1.02),
                     (0, -1.10, 0.78), (0, -1.03, 0.55)]
    else:
        tail_path = [(0, -0.84, 1.52), (0, -1.00, 1.44), (0, -1.10, 1.30), (0, -1.15, 1.07),
                     (0, -1.14, 0.82), (0, -1.08, 0.56)]
    tail_w = [0.070, 0.085, 0.10, 0.115, 0.105, 0.032]
    tail_h = [0.080, 0.09, 0.095, 0.105, 0.095, 0.030]
    tt = _tangents(tail_path)
    tail_rings = [_oriented_ring(c, t, w, h, 6, phase=0.0) for c, t, w, h in zip(tail_path, tt, tail_w, tail_h)]
    loft(b, name + "_tail", tail_rings, mane_mat, M=T)

    # ---------------- 四肢 ----------------
    def build_leg(tag, pts, radii, front=True, sock=False, xfor=None):
        ts = _tangents(pts)
        # 上段：前 3 环（coat），下段：后 3 环（dark）
        rw = [r[0] for r in radii]
        rd = [r[1] for r in radii]
        split = 3 if front else 3
        if front:
            up_rings = [_oriented_ring(c, t, w, d, 6) for c, t, w, d in zip(pts[:split], ts[:split], rw[:split], rd[:split])]
            loft(b, "%s_%s_up" % (name, tag), up_rings, coat, M=T)
        else:
            up_rings = [_oriented_ring(c, t, w, d, 6) for c, t, w, d in zip(pts[:split], ts[:split], rw[:split], rd[:split])]
            loft(b, "%s_%s_up" % (name, tag), up_rings, coat, M=T)
        # 下段：连续拓扑，白袜只换材质不叠壳（避免球节处出现浮白块）
        r_a = _oriented_ring(pts[split - 1], ts[split - 1], rw[split - 1], rd[split - 1], 6)
        r_b = _oriented_ring(pts[split], ts[split], rw[split] * 1.02, rd[split] * 1.02, 6)
        r_c = _oriented_ring(pts[split + 1], ts[split + 1], rw[split + 1] * 0.96, rd[split + 1] * 0.96, 6)
        if sock and coat != "horse_dark":
            loft(b, "%s_%s_lo" % (name, tag), [r_a, r_b], dark, M=T)
            loft(b, "%s_%s_sock" % (name, tag), [r_b, r_c], "target_ivory", M=T)
        else:
            loft(b, "%s_%s_lo" % (name, tag), [r_a, r_b, r_c], dark, M=T)
        # 球节（略鼓的小八边体）
        fc = Vector(pts[-1])
        diamond(b, "%s_%s_fetlock" % (name, tag), fc, (0.175, 0.21, 0.17), dark, M=T)
        # 蹄：上窄下宽 6 边
        hx, hy = fc.x, fc.y + (0.018 if front else -0.012)
        hoof_t = Vector((0, 0, -1))
        hr0 = _oriented_ring((hx, hy, 0.165), hoof_t, 0.105, 0.125, 6, phase=math.pi / 6)
        hr1 = _oriented_ring((hx, hy - 0.006, 0.075), hoof_t, 0.135, 0.155, 6, phase=math.pi / 6)
        hr2 = _oriented_ring((hx, hy - 0.018, 0.0), hoof_t, 0.152, 0.185, 6, phase=math.pi / 6)
        loft(b, "%s_%s_hoof" % (name, tag), [hr0, hr1, hr2], "iron", M=T)

    front_x, hind_x = 0.205, 0.238
    yf = 0.47 if pose != "feed" else 0.46
    # 右前（近侧，向前半跨） / 左前（稍后）
    for sx, dy, sock in ((1, 0.075, socks in ("front", "all")), (-1, -0.035, socks in ("front", "all"))):
        x = sx * front_x
        y = yf + dy
        pts = [Vector((x, y, 1.30)), Vector((x, y - 0.015, 1.03)), Vector((x, y + 0.02, 0.80)),
               Vector((x, y + 0.018, 0.54)), Vector((x, y + 0.010, 0.215))]
        radii = [(0.165, 0.235), (0.115, 0.155), (0.096, 0.124), (0.064, 0.078), (0.084, 0.10)]
        build_leg("leg_fr" if sx > 0 else "leg_fl", pts, radii, True, sock)
    # 右后（近侧稍后） / 左后（稍前）
    for sx, dy, sock in ((1, -0.065, socks in ("hind", "all")), (-1, 0.050, socks in ("hind", "all"))):
        x = sx * hind_x
        y = -0.60 + dy
        pts = [Vector((x, y, 1.29)), Vector((x, y + 0.055, 0.99)), Vector((x, y - 0.14, 0.71)),
               Vector((x, y - 0.105, 0.54)), Vector((x, y - 0.065, 0.215))]
        radii = [(0.178, 0.270), (0.132, 0.198), (0.104, 0.150), (0.066, 0.084), (0.084, 0.102)]
        build_leg("leg_hr" if sx > 0 else "leg_hl", pts, radii, False, sock)

    # ---------------- 马具 ----------------
    if kit in ("full", "blanket"):
        # 蓝金鞍毯：顺着马背曲面披下的厚布壳（顶面顺着背弧，两侧自然垂落）
        ys = (-0.39, -0.33, -0.14, 0.06, 0.24, 0.35, 0.40)
        # 每个 y 截面的背部隆起与下摆高度略随位置变化（前短后长）
        def pad_row(y):
            k = (y + 0.39) / 0.79
            top_z = 1.615 - 0.015 * abs(k - 0.5) * 2.0
            shoulder_z = 1.50 - 0.02 * abs(k - 0.5)
            hem_z = 1.205 + 0.10 * (abs(k - 0.5) * 2.0) ** 1.6
            hw_top = 0.255
            hw_sh = 0.345
            hw_hem = 0.385 + 0.012 * abs(k - 0.5)
            return [
                (-hw_hem, hem_z), (-hw_sh * 0.97, shoulder_z), (-hw_top, top_z - 0.01),
                (-hw_top * 0.48, top_z + 0.040), (0.0, top_z + 0.052),
                (hw_top * 0.48, top_z + 0.040), (hw_top, top_z - 0.01),
                (hw_sh * 0.97, shoulder_z), (hw_hem, hem_z),
            ]
        grid = [(y, pad_row(y)) for y in ys]
        thick_shell(b, name + "_saddle_pad", grid, 0.045, blanket, M=T, edge_mat=trim,
                    edge_cols=(0, 8), edge_halfw=0.042, edge_thick=0.034,
                    inward_center=(0.0, 1.38))
        # 前后缘金边（沿顶/肩的两条短边）
        for yi, tag in ((0, "rear"), (-1, "front")):
            y = ys[yi]
            row = pad_row(y)
            pts = [Vector((x, y - (0.03 if tag == "rear" else -0.03), z))
                   for x, z in row[1:-1]]
            ribbon_strip(b, "%s_pad_edge_%s" % (name, tag), pts, 0.031, 0.036, trim, M=T, axis=Vector((0, 1, 0)))
        for sx in (-1, 1):
            # 侧面纹章圆盘（右侧 +X 正对镜头）
            lcylinder(b, "%s_pad_roundel_%d" % (name, sx + 1), (sx * 0.392, -0.01, 1.405),
                      0.112, 0.034, trim, M=T, axis="X", segs=8)
            lcylinder(b, "%s_pad_roundel_in_%d" % (name, sx + 1), (sx * 0.410, -0.01, 1.405),
                      0.062, 0.028, blanket, M=T, axis="X", segs=8)
            # 胸前小垂边
            lbox(b, "%s_pad_breast_%d" % (name, sx + 1), (sx * 0.165, 0.57, 1.515),
                 (0.24, 0.055, 0.22), blanket, M=T, rot=(D(18), 0, 0))
            lbox(b, "%s_pad_breast_t_%d" % (name, sx + 1), (sx * 0.165, 0.595, 1.425),
                 (0.25, 0.048, 0.050), trim, M=T, rot=(D(18), 0, 0))

    if kit == "full":
        # 皮革马鞍：座 + 鞍桥 + 鞍尾 + 侧裙 + 镫
        lbox(b, name + "_saddle_seat", (0.0, -0.02, 1.725), (0.44, 0.58, 0.090), tack, M=T, bevel=0.025)
        lbox(b, name + "_saddle_pommel", (0.0, 0.26, 1.805), (0.35, 0.115, 0.21), tack, M=T,
             rot=(D(-16), 0, 0), bevel=0.025)
        lbox(b, name + "_saddle_pommel_tip", (0.0, 0.292, 1.912), (0.16, 0.075, 0.060), trim, M=T,
             rot=(D(-16), 0, 0), bevel=0.015)
        lbox(b, name + "_saddle_cantle", (0.0, -0.295, 1.82), (0.43, 0.115, 0.235), tack, M=T,
             rot=(D(15), 0, 0), bevel=0.025)
        lbox(b, name + "_saddle_cantle_tip", (0.0, -0.332, 1.935), (0.24, 0.075, 0.060), trim, M=T,
             rot=(D(15), 0, 0), bevel=0.015)
        for sx in (-1, 1):
            lbox(b, "%s_saddle_skirt_%d" % (name, sx + 1), (sx * 0.405, -0.02, 1.53),
                 (0.048, 0.38, 0.30), tack, M=T, bevel=0.015)
            lbox(b, "%s_stirrup_strap_%d" % (name, sx + 1), (sx * 0.418, 0.05, 1.29),
                 (0.040, 0.060, 0.45), tack, M=T)
            # 镫：简化 U 形（两侧 + 底）
            lbox(b, "%s_stirrup_s1_%d" % (name, sx + 1), (sx * 0.455, 0.05, 1.06),
                 (0.045, 0.065, 0.15), "iron", M=T)
            lbox(b, "%s_stirrup_s2_%d" % (name, sx + 1), (sx * 0.372, 0.05, 1.06),
                 (0.045, 0.065, 0.15), "iron", M=T)
            lbox(b, "%s_stirrup_b_%d" % (name, sx + 1), (sx * 0.414, 0.05, 0.985),
                 (0.175, 0.075, 0.050), "iron", M=T)
            # 肚带
            lbox(b, "%s_girth_side_%d" % (name, sx + 1), (sx * 0.372, 0.02, 1.38),
                 (0.040, 0.090, 0.40), tack, M=T)
        lbox(b, name + "_girth_belly", (0.0, 0.02, 1.06), (0.70, 0.10, 0.045), tack, M=T)
        # 缰绳（口衔 -> 鞍桥，两段略垂）
        for sx in (-1, 1):
            bit = head_c[4] + Vector((sx * (head_w[4] * 0.95), -0.02, -0.03))
            mid = Vector((sx * 0.25, 0.72, 1.62))
            end = Vector((sx * 0.17, 0.31, 1.80))
            lbeam(b, "%s_rein_a_%d" % (name, sx + 1), bit, mid, 0.030, 0.024, tack, M=T)
            lbeam(b, "%s_rein_b_%d" % (name, sx + 1), mid, end, 0.030, 0.024, tack, M=T)
            # 胸带
            lbeam(b, "%s_breast_strap_%d" % (name, sx + 1), (sx * 0.30, 0.60, 1.48),
                  (sx * 0.09, 0.875, 1.385), 0.065, 0.040, tack, M=T)

    if kit in ("full", "blanket", "halter"):
        # 笼头：颊带 + 鼻带 + 额带 + 衔铁环
        for sx in (-1, 1):
            cheek_a = head_c[0] + Vector((sx * (head_w[0] * 0.98), 0.0, -0.01))
            cheek_b = head_c[3] + Vector((sx * (head_w[3] * 0.98), 0.01, 0.0))
            lbeam(b, "%s_bridle_cheek_%d" % (name, sx + 1), cheek_a, cheek_b, 0.038, 0.030, tack, M=T)
            nose_a = head_c[4] + Vector((sx * (head_w[4] * 0.96), -0.035, 0.0))
            nose_b = head_c[4] + Vector((sx * (head_w[4] * 0.96), 0.035, 0.0))
            lbeam(b, "%s_bridle_nose_%d" % (name, sx + 1), nose_a, nose_b, 0.045, 0.035, tack, M=T)
            lcylinder(b, "%s_bit_ring_%d" % (name, sx + 1),
                      tuple(head_c[4] + Vector((sx * (head_w[4] * 1.04), -0.015, -0.03))),
                      0.052, 0.032, metal, M=T, axis="X", segs=8)
        # 额带 / 鼻梁带
        up0 = _up_of(ht[0])
        br0 = head_c[0] + up0 * (head_h[0] + 0.012)
        br1 = head_c[0] + up0 * (head_h[0] + 0.012)
        lbox(b, name + "_browband", tuple(head_c[0] + up0 * (head_h[0] * 0.48) + Vector((0, -0.02, 0.0))),
             (0.285, 0.060, 0.050), tack, M=T)
        up4 = _up_of(ht[4])
        lbox(b, name + "_noseband_top", tuple(head_c[4] + up4 * (head_h[4] * 0.52)),
             (0.205, 0.080, 0.045), tack, M=T)

    return {"origin": origin, "yaw_deg": yaw_deg, "scale": scale, "pose": pose, "kit": kit}


# ===========================================================================
# 3. 布面 / 帐篷构件家族（低模折面，无细分）
# ===========================================================================

def _row_normals(grid, hint=(0.0, 0.0, 1.0)):
    """按网格偏导求顶点法线，并统一朝向 hint 一侧。"""
    R, C = len(grid), len(grid[0])
    out = []
    for r in range(R):
        row = []
        for c in range(C):
            r0, r1 = max(0, r - 1), min(R - 1, r + 1)
            c0, c1 = max(0, c - 1), min(C - 1, c + 1)
            dr = grid[r1][c] - grid[r0][c]
            dc = grid[r][c1] - grid[r][c0]
            n = dc.cross(dr)
            if n.length < 1e-8:
                n = Vector(hint)
            n.normalize()
            if n.dot(Vector(hint)) < 0:
                n = -n
            row.append(n)
        out.append(row)
    return out


def grid_shell(b, name, grid, thick, mat, hint=(0.0, 0.0, 1.0), M=None,
               bottom_mat=None, bevel=0.0):
    """把 R×C 网格（rows 沿 v，cols 沿 u）做成有厚度的低模布壳，可叠深色内衬。"""
    R, C = len(grid), len(grid[0])
    nr = _row_normals(grid, hint)
    outer, inner = [], []
    for r in range(R):
        for c in range(C):
            p = Vector(grid[r][c])
            n = nr[r][c]
            if M is not None:
                # 网格点先转到世界再算法线会破坏局部偏移，统一在局部偏移后再乘 M
                pass
            outer.append(p)
            inner.append(p - n * thick)
    verts = [tuple(p) for p in outer] + [tuple(p) for p in inner]
    N = R * C
    faces = []
    for r in range(R - 1):
        for c in range(C - 1):
            a = r * C + c
            b_ = (r + 1) * C + c
            # 顶面按局部法线朝向 hint 排列
            if (Vector(grid[r + 1][c + 1]) - Vector(grid[r][c])).length >= 0:
                ntest = (Vector(grid[r][c + 1]) - Vector(grid[r][c])).cross(Vector(grid[r + 1][c]) - Vector(grid[r][c]))
            else:
                ntest = nr[r][c]
            if ntest.length < 1e-9:
                ntest = nr[r][c]
            flip = ntest.dot(Vector(hint)) < 0
            top = (a, a + 1, b_ + 1, b_)
            if flip:
                top = tuple(reversed(top))
            faces.append(top)
            faces.append(tuple(N + i for i in reversed(top)))
    # 四周封边
    def edge_quad(r0, c0, r1, c1):
        a, c_ = r0 * C + c0, r1 * C + c1
        faces.append((a, c_, N + c_, N + a))
    for c in range(C - 1):
        edge_quad(0, c, 0, c + 1)
        edge_quad(R - 1, c + 1, R - 1, c)
    for r in range(R - 1):
        edge_quad(r + 1, 0, r, 0)
        edge_quad(r, C - 1, r + 1, C - 1)
    ob = mesh(b, name, verts, faces, mat, M=M, recalc=True, bevel=bevel)
    # 深色内衬（朝内单面）
    if bottom_mat:
        bverts = []
        for r in range(R):
            for c in range(C):
                p = Vector(grid[r][c]) - nr[r][c] * (thick + 0.005)
                bverts.append(tuple(p))
        bfaces = []
        for r in range(R - 1):
            for c in range(C - 1):
                a = r * C + c
                b_ = (r + 1) * C + c
                ntest = (Vector(grid[r][c + 1]) - Vector(grid[r][c])).cross(Vector(grid[r + 1][c]) - Vector(grid[r][c]))
                flip = ntest.dot(Vector(hint)) < 0
                f = (a, a + 1, b_ + 1, b_)
                if flip:
                    f = tuple(reversed(f))
                # 内衬法线与外层相反
                bfaces.append(tuple(reversed(f)))
        mesh(b, name + "_lining", bverts, bfaces, bottom_mat, M=M, recalc=False)
    return nr


def grid_strip(b, name, pts, normals, mat, half_w, thick, M=None):
    """沿网格边界/流线贴一条有厚度的窄带（卷边、拼缝、压条）。"""
    pts = [Vector(p) for p in pts]
    normals = [Vector(n).normalized() for n in normals]
    n = len(pts)
    verts = []
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - p).normalized()
        elif i == n - 1:
            t = (p - pts[i - 1]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        nn = normals[i]
        side = nn.cross(t)
        if side.length < 1e-7:
            side = Vector((1, 0, 0))
        side.normalize()
        verts += [tuple(p - side * half_w - nn * (thick * 0.5)),
                  tuple(p + side * half_w - nn * (thick * 0.5)),
                  tuple(p + side * half_w + nn * (thick * 0.5)),
                  tuple(p - side * half_w + nn * (thick * 0.5))]
    faces = []
    for i in range(n - 1):
        a, b_ = i * 4, (i + 1) * 4
        faces += [(a, a + 1, b_ + 1, b_), (a + 1, a + 2, b_ + 2, b_ + 1),
                  (a + 2, a + 3, b_ + 3, b_ + 2), (a + 3, a, b_, b_ + 3)]
    faces += [(3, 2, 1, 0), ((n - 1) * 4, (n - 1) * 4 + 1, (n - 1) * 4 + 2, (n - 1) * 4 + 3)]
    return mesh(b, name, verts, faces, mat, M=M, recalc=True)


def build_pennant(b, name, pole_top, length, height, mat="team", trim="team_trim",
                  M=None, dir_vec=(1.0, -0.15, 0.0), notch=0.26, droop=0.10, thick=0.040):
    """系在杆顶的燕尾小旗（沿 dir_vec 展开，略下垂）。"""
    p = Vector(pole_top)
    d = Vector(dir_vec).normalized()
    side = d * length
    p2 = p + side
    # 在由 d 与 Z 张成的竖向平面里建旗，法线取 d×Z 方向；用独立局部坐标系
    up = Vector((0, 0, 1))
    n = d.cross(up)
    if n.length < 1e-8:
        n = Vector((0, 1, 0))
    n.normalize()
    # 5 点燕尾轮廓（相对杆顶）
    prof = [(0.0, 0.0), (length, -droop * height), (length * (1 - notch), -0.52 * height),
            (length, -(0.92 + droop) * height), (0.0, -height)]
    verts = []
    for sgn in (-1, 1):
        for (u, v) in prof:
            verts.append(tuple(p + d * u + up * v + n * (thick * 0.5 * sgn)))
    m = len(prof)
    faces = [tuple(range(m)), tuple(reversed(range(m, 2 * m)))]
    for i in range(m):
        j = (i + 1) % m
        faces.append((i, j, m + j, m + i))
    mesh(b, name, verts, faces, mat, M=M, recalc=True)
    # 顶部金边短杆
    g0 = p + d * 0.01 + n * (thick * 0.5 + 0.012)
    g1 = p + d * (length * 0.97) + up * (-droop * height) + n * (thick * 0.5 + 0.012)
    ribbon_strip(b, name + "_trim", [g0, g1], 0.038, 0.030, trim, M=M, axis=n)
    return p2


def build_banner_y(b, name, x, y, z_top, w, h, mat="team", trim="team_trim", thickness=0.060,
                   M=None, emblem=True, pointed=True, tilt_deg=0.0):
    """挂在墙前（局部 +Y 法线）的尖底垂旗 + 顶/侧金边 + 金环旗徽。"""
    hw = w * 0.5
    bh = h * (0.84 if pointed else 1.0)
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -bh)]
    if pointed:
        prof += [(0.0, -h), (-hw, -bh)]
    else:
        prof += [(-hw, -bh)]
    # 布面轮廓是相对 (x,z_top) 的偏移；thick_poly 的 (x,z) 是平面坐标，需补上挂点
    wprof = [(x + u, z_top + v) for u, v in prof]
    thick_poly(b, name + "_cloth", wprof, y - thickness * 0.5, y + thickness * 0.5, mat,
               M=M, bevel=0.0)
    # 顶边木/金横杆与两侧窄边
    lbox(b, name + "_bar", (x, y + 0.01, z_top + 0.03), (w + 0.14, thickness + 0.05, 0.065), trim, M=M, bevel=0.012)
    for sx in (-1, 1):
        lbox(b, "%s_side_%d" % (name, sx + 1), (x + sx * (hw - 0.026), y + 0.012, z_top - bh * 0.50),
             (0.052, thickness + 0.03, bh * 0.96), trim, M=M)
    if pointed:
        l0 = Vector((x - 0.03, y + 0.012, z_top - bh + 0.01))
        l1 = Vector((x, y + 0.012, z_top - h + 0.02))
        l2 = Vector((x + 0.03, y + 0.012, z_top - bh + 0.01))
        ribbon_strip(b, name + "_tip_trim_l", [l0, l1], 0.025, 0.030, trim, M=M, axis=Vector((0, 1, 0)))
        ribbon_strip(b, name + "_tip_trim_r", [l1, l2], 0.025, 0.030, trim, M=M, axis=Vector((0, 1, 0)))
    if emblem:
        zm = z_top - bh * 0.48
        lcylinder(b, name + "_emb", (x, y + thickness * 0.5 + 0.03, zm), w * 0.25, 0.045, trim, M=M, axis="Y", segs=10)
        lcylinder(b, name + "_emb_in", (x, y + thickness * 0.5 + 0.054, zm), w * 0.125, 0.035, mat, M=M, axis="Y", segs=8)
        # 四道金芒
        for k in range(4):
            a = TAU * k / 4
            p0 = Vector((x + math.cos(a) * w * 0.27, y + thickness * 0.5 + 0.036, zm + math.sin(a) * w * 0.27))
            p1 = Vector((x + math.cos(a) * w * 0.40, y + thickness * 0.5 + 0.036, zm + math.sin(a) * w * 0.40))
            lbeam(b, "%s_emb_ray_%d" % (name, k), p0, p1, 0.045, 0.030, trim, M=M, up="Y")
    return prof


def build_flagpole(b, name, base, height, faction_mat="team", trim="team_trim", M=None,
                   pole_mat="wood_dark", stone_mat="stone_mid"):
    """石础 + 木旗杆 + 金顶 + 大燕尾联盟旗。base=(x,y,z0)。"""
    x, y, z0 = base
    lcylinder(b, name + "_foot", (x, y, z0 + 0.12), 0.36, 0.24, stone_mat, M=M, axis="Z", segs=8, bevel=0.025)
    lcylinder(b, name + "_foot2", (x, y, z0 + 0.33), 0.24, 0.20, "limestone", M=M, axis="Z", segs=8, bevel=0.02)
    lcylinder(b, name + "_pole", (x, y, z0 + 0.32 + (height - 0.32) * 0.5), 0.070,
              height - 0.32, pole_mat, M=M, axis="Z", segs=6)
    # 金顶球 + 尖
    diamond(b, name + "_finial", (x, y, z0 + height + 0.03), (0.20, 0.20, 0.24), "gold", M=M)
    lcylinder(b, name + "_tip", (x, y, z0 + height + 0.22), 0.036, 0.24, "gold", M=M, axis="Z", segs=6)
    # 旗杆横臂（挂旗）
    lbeam(b, name + "_arm", (x, y, z0 + height - 0.34), (x + 0.86, y, z0 + height - 0.34),
          0.060, 0.060, pole_mat, M=M, up="Z")
    # 大燕尾旗：从横臂外端垂下并向 +X 飘出
    p_top = Vector((x + 0.05, y, z0 + height - 0.36))
    # 旗面放 XZ 平面，法线 +Y
    prof = [(-0.28, 0.0), (0.72, -0.06), (0.50, -0.44), (0.86, -0.88), (0.56, -0.74),
            (-0.28, -0.88)]
    # 旗面直接用世界坐标（补 M 时整体再乘 M），避免与顶部金边错位或落到别处
    wprof = [(x + u, z0 + height - 0.36 + v) for u, v in prof]
    thick_poly(b, name + "_flag", wprof, y - 0.032, y + 0.032, faction_mat, M=M)
    # 金边（上沿 / 尾缘）
    lbeam(b, name + "_flag_trim_top", (p_top.x - 0.27, y + 0.04, p_top.z - 0.02),
          (p_top.x + 0.71, y + 0.04, p_top.z - 0.08), 0.050, 0.040, trim, M=M, up="Z")
    # 旗心徽章（金环 + 蓝心）
    cy = y + 0.05
    cz = z0 + height - 0.80
    lcylinder(b, name + "_flag_emb", (x + 0.18, cy, cz), 0.20, 0.040, trim, M=M, axis="Y", segs=10)
    lcylinder(b, name + "_flag_emb_in", (x + 0.18, cy + 0.02, cz), 0.105, 0.030, faction_mat, M=M, axis="Y", segs=8)
    # 小飘带（杆顶）
    build_pennant(b, name + "_pennant", (x, y, z0 + height + 0.26), 0.72, 0.30, mat=faction_mat, trim=trim, M=M,
                  dir_vec=(1.0, -0.15, 0.0), droop=0.08)


def scallop_valance(b, name, x0, x1, z_top, drop, y0, y1, mat="team", trim="team_trim",
                    tabs=5, M=None, emblem=True):
    """檐口垂幔：顶部平直，下缘连续尖弧垂角（方料挤出，有厚度）。"""
    w = x1 - x0
    step = w / float(tabs)
    pts = [(x0, z_top), (x1, z_top)]
    # 从右往左下缘：每格一个尖垂
    for k in range(tabs - 1, -1, -1):
        xr = x0 + step * (k + 1)
        xl = x0 + step * k
        xm = (xl + xr) * 0.5
        pts += [(xr, z_top - drop * 0.50), (xm, z_top - drop), (xl, z_top - drop * 0.50)]
    # 去重底角，闭合成条带轮廓（从右下到左下，再接回左上）
    clean = []
    for p in pts:
        if not clean or (abs(p[0] - clean[-1][0]) + abs(p[1] - clean[-1][1])) > 1e-6:
            clean.append(p)
    thick_poly(b, name, clean, y0, y1, mat, M=M, bevel=0.0)
    # 顶部金压条
    lbox(b, name + "_trim", ((x0 + x1) * 0.5, (y0 + y1) * 0.5 + 0.005, z_top - 0.035),
         (w + 0.05, (y1 - y0) + 0.045, 0.060), trim, M=M, bevel=0.012)
    if emblem:
        xm = (x0 + x1) * 0.5
        lcylinder(b, name + "_emb", (xm, y1 + 0.022, z_top - drop * 0.50), 0.095, 0.04, trim, M=M, axis="Y", segs=8)


def _tent_stake(b, name, p_base, p_top, mat="wood_dark", M=None):
    p0, p1 = Vector(p_base), Vector(p_top)
    d = p1 - p0
    lbeam(b, name, p0, p1, 0.070, 0.070, mat, M=M, up="Z")


def _guy_rope(b, name, p_top, p_stake_top, M=None):
    lbeam(b, name, p_top, p_stake_top, 0.032, 0.032, "site_rope", M=M, up="Z")


def build_ridge_pavilion(b, name, cx, cy, w, d, wall_h, ridge_h, base_z,
                         yaw_deg=0.0, overhang=0.30, ridge_sag=0.20, sag=0.14,
                         wave=0.030, pole_ext=0.62, door_w=1.72,
                         ridge_stripe=True, skirt_h=0.30, roof_mat="canvas_light",
                         wall_mat="canvas_light", gable_mat="canvas_flax",
                         roof_blue_frac=0.0, roof_blue_mat="team",
                         roof_blue_trim="team_trim", pennant=True):
    """张拉脊帐 / 民兵指挥帐：主脊沿局部 Y、门朝 +Y，有脊下垂、檐口波浪、蓝金垂幔与掀帘。

    ART_04：`roof_blue_frac` > 0 时，在双坡靠近屋脊的上段（u=0..frac）叠一层蓝帆布大面，
    下缘保留自然帆布檐口，形成「蓝顶 + 米白檐」的主帐识别色，而不是靠加旗子凑队色。
    `pennant=False` 可关闭脊杆小旗，用于降低次级帐篷的旗帜密度。
    """
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    hw, hd = w * 0.5, d * 0.5
    zb = float(base_z)
    ze = zb + float(wall_h)
    zr = zb + float(ridge_h)
    ov = float(overhang)
    # 沿进深的参数 v：0=后檐，1=前檐（含前后出挑）
    ys = [-hd - ov * 0.55, -hd, -hd * 0.72, -hd * 0.36, 0.0, hd * 0.36, hd * 0.72, hd, hd + ov * 0.85]
    NV = len(ys)

    def ridge_z(v):
        v = min(1.0, max(0.0, v))
        return zr - ridge_sag * (max(0.0, math.sin(math.pi * v)) ** 1.35) - 0.02 * math.sin(3.1 * v) * (1 - v * 0.2)

    def eave_z(v, side):
        v = min(1.0, max(0.0, v))
        return ze - 0.05 + 0.025 * math.sin(TAU * v + (0.7 if side > 0 else 0.0)) - 0.055 * (1 - math.sin(math.pi * v))

    def slope_grid(side):
        grid = []
        cu = 5
        for i, y in enumerate(ys):
            v = (y + hd + ov * 0.55) / (d + ov * 1.40)
            v = min(1.0, max(0.0, v))
            rz = ridge_z(v)
            ez = eave_z(v, side)
            eg = hw + ov * (0.80 + 0.15 * math.sin(math.pi * v))
            row = []
            for c in range(cu + 1):
                u = c / float(cu)
                x = side * eg * u
                z = rz + (ez - rz) * (u ** 1.04)
                z -= sag * (math.sin(math.pi * u) ** 1.2) * (0.42 + 0.58 * math.sin(math.pi * v))
                # 檐口波浪与纵向拉痕（低模大折面，不靠细分）
                z -= wave * (u ** 2.2) * (0.55 + 0.45 * math.sin(3.0 * math.pi * v + (0.8 if side > 0 else 0.0)))
                yy = y + 0.03 * math.sin(2.0 * math.pi * u + side) * u
                row.append(Vector((x, yy, z)))
            grid.append(row)
        return grid

    gl, gr = slope_grid(-1), slope_grid(1)
    hint_up = Vector((0, 0, 1))
    nrl = grid_shell(b, name + "_roof_l", gl, 0.055, roof_mat, hint=hint_up, M=M, bottom_mat="canvas_dark")
    nrr = grid_shell(b, name + "_roof_r", gr, 0.055, roof_mat, hint=hint_up, M=M, bottom_mat="canvas_dark")
    # ART_04：主帐上段蓝帆布大面（沿坡面贴合，略抬 1.8cm 防共面），下缘留米白檐口。
    if roof_blue_frac and roof_blue_frac > 0.02:
        frac = min(0.88, float(roof_blue_frac))
        cu = 5
        cols = [c / float(cu) for c in range(cu + 1) if c / float(cu) < frac - 1e-4] + [frac]
        for side, g, nr, tag in ((-1, gl, nrl, "l"), (1, gr, nrr, "r")):
            bg = []
            for r in range(NV):
                row = []
                for u in cols:
                    # 与 slope_grid 相同的 u→列插值（含下垂/波浪项），再沿法线抬 1.8cm
                    f = u * cu
                    c0 = min(cu - 1, int(f))
                    w = f - c0
                    base = Vector(g[r][c0]).lerp(Vector(g[r][c0 + 1]), w)
                    n = Vector(nr[r][c0]).lerp(Vector(nr[r][c0 + 1]), w).normalized()
                    row.append(base + n * 0.018)
                bg.append(row)
            grid_shell(b, "%s_blue_panel_%s" % (name, tag), bg, 0.026, roof_blue_mat,
                       hint=hint_up, M=M)
            # ART_04：蓝帆布拼缝压条（深色细缝，给大面蓝布读出手工分片与暗部层次）
            for ci in range(1, len(cols) - 1):
                csrc = min(cu - 1, int(cols[ci] * cu))
                seam_pts = [bg[r][ci] + Vector(nr[r][csrc]) * 0.030 for r in range(NV)]
                grid_strip(b, "%s_blue_seam_%s_%d" % (name, tag, ci), seam_pts,
                           [Vector(nr[r][csrc]) for r in range(NV)], "leather", 0.024, 0.020, M=M)
            # 蓝色大面下缘金线
            edge_pts = [bg[r][-1] + Vector(nr[r][-1]) * 0.018 for r in range(NV)]
            grid_strip(b, "%s_blue_trim_%s" % (name, tag), edge_pts,
                       [Vector(nr[r][-1]) for r in range(NV)], roof_blue_trim, 0.032, 0.026, M=M)
    # 檐口卷边与山墙边卷边
    for side, g, nr, tag in ((-1, gl, nrl, "l"), (1, gr, nrr, "r")):
        pts = [g[r][-1] + nr[r][-1] * 0.012 for r in range(NV)]
        grid_strip(b, "%s_eave_hem_%s" % (name, tag), pts, [nr[r][-1] for r in range(NV)],
                   "canvas_flax", 0.085, 0.045, M=M)
        for r, rtag in ((0, "b"), (NV - 1, "f")):
            pts2 = [g[r][c] + nr[r][c] * 0.010 for c in range(5)] if False else [g[r][c] + nr[r][c] * 0.010 for c in range(len(g[r]))]
            grid_strip(b, "%s_gable_hem_%s_%s" % (name, tag, rtag), pts2,
                       [nr[r][c] for c in range(len(g[r]))], "canvas_flax", 0.065, 0.038, M=M)
    # 脊部窄蓝带 + 金线（顺着下垂的主脊）
    if ridge_stripe:
        for side, g, nr, tag in ((-1, gl, nrl, "l"), (1, gr, nrr, "r")):
            band = []
            for r in range(NV):
                row = []
                for c in (0, 1):
                    p = Vector(g[r][c]) + nr[r][c] * 0.022
                    row.append(p)
                band.append(row)
            # 让蓝带外缘略向坡面下移，形成有宽度的条带
            bw = 0.24
            for r in range(NV):
                v = r / float(NV - 1)
                p0 = Vector(g[r][0]) + Vector((0, 0, 0.025))
                p1 = Vector(g[r][1])
                p1 = p0.lerp(p1, bw / max(0.15, (hw + ov) * 0.25))
                band[r] = [p0, p1]
            grid_shell(b, "%s_ridge_band_%s" % (name, tag), band, 0.024, "team",
                       hint=hint_up, M=M, bevel=0.0)
            # 金线在蓝带外缘
            edge_pts, edge_nr = [], []
            for r in range(NV):
                # 取 band 外缘中点
                p = Vector(band[r][1]) + Vector((0, 0, 0.014))
                edge_pts.append(p)
                edge_nr.append(Vector((side * 0.18, 0, 1)).normalized())
            grid_strip(b, "%s_ridge_trim_%s" % (name, tag), edge_pts, edge_nr,
                       "team_trim", 0.030, 0.026, M=M)
    # 主脊压条（顺脊线）
    ridge_pts = [Vector((0.0, ys[r], ridge_z((ys[r] + hd + ov * 0.55) / (d + ov * 1.40)) + 0.035)) for r in range(NV)]
    ridge_nr = [Vector((0, 0, 1))] * NV
    grid_strip(b, name + "_ridge_cap", ridge_pts, ridge_nr, "canvas_flax", 0.075, 0.055, M=M)

    # ---------------- 前后山墙帆布（三角） ----------------
    yb, yf = ys[0], ys[-1]
    # 前山墙在 y=hd（门上方），后山墙在 y=-hd
    for sy, tag in ((1, "front"), (-1, "back")):
        yy = sy * hd
        vv = (yy + hd + ov * 0.55) / (d + ov * 1.40)
        rz = ridge_z(vv) - 0.05
        # 三角帆布：上到脊下，下到檐口
        Mloc = M @ Matrix.Translation((0.0, yy + sy * 0.02, 0.0))
        tri = [(-hw * 0.94, ze + 0.02), (hw * 0.94, ze + 0.02), (0.0, rz - 0.02)]
        thick_poly(b, name + "_gable_" + tag, tri, -0.030, 0.030, gable_mat, M=Mloc, bevel=0.0)
        # 山墙木脊小柱 & 横档
        lbox(b, "%s_gable_post_%s" % (name, tag), (0.0, sy * 0.055, (ze + rz) * 0.5),
             (0.085, 0.060, rz - ze - 0.05), "wood_dark", M=Mloc)
        lbox(b, "%s_gable_bar_%s" % (name, tag), (0.0, sy * 0.060, ze + 0.20),
             (hw * 1.78, 0.055, 0.075), "wood_mid", M=Mloc)
        if sy > 0:
            # 前山墙纹章：金环 + 蓝心 + 四芒（民兵营徽）
            lcylinder(b, name + "_gable_emb", (0.0, 0.045, ze + (rz - ze) * 0.50), 0.30, 0.050,
                      "team_trim", M=Mloc, axis="Y", segs=10)
            lcylinder(b, name + "_gable_emb_in", (0.0, 0.075, ze + (rz - ze) * 0.50), 0.17, 0.040,
                      "team", M=Mloc, axis="Y", segs=10)
            for k in range(4):
                a = TAU * k / 4 + math.pi / 4
                lbeam(b, "%s_gable_ray_%d" % (name, k),
                      (math.cos(a) * 0.18, 0.083, ze + (rz - ze) * 0.50 + math.sin(a) * 0.18),
                      (math.cos(a) * 0.27, 0.083, ze + (rz - ze) * 0.50 + math.sin(a) * 0.27),
                      0.050, 0.030, "team_trim", M=Mloc, up="Y")
        else:
            # 后山墙透气圆窗
            lcylinder(b, name + "_back_oculus", (0.0, -0.045, ze + (rz - ze) * 0.48), 0.18, 0.045,
                      "canvas_dark", M=Mloc, axis="Y", segs=8)
            for k in range(2):
                lbox(b, "%s_back_oculus_bar_%d" % (name, k), (0.0, -0.075, ze + (rz - ze) * 0.48),
                     (0.34 if k == 0 else 0.045, 0.030, 0.045 if k == 0 else 0.34), "wood_mid", M=Mloc)

    # ---------------- 侧墙（帆布垂到地面，略外张 + 折痕 + 蓝裙 + 卷边） ----------------
    wall_nr = {}
    for side, tag in ((-1, "l"), (1, "r")):
        stations = [(-hd - 0.02), (-hd * 0.68), (-hd * 0.34), 0.0, hd * 0.34, hd * 0.68, (hd + 0.02)]
        R = len(stations)
        C = 4
        grid = []
        for i, y0 in enumerate(stations):
            v = (y0 + hd) / (2 * hd)
            eh = eave_z(0.48 + 0.52 * v * 0 + 0.04, side) if False else (ze - 0.03)
            # 墙顶收在檐下，墙脚略外张并带不均匀折角
            top_x = side * (hw - 0.015)
            fold = 0.050 * math.sin(math.pi * 2.35 * v + (0.55 if side > 0 else 0.0)) + 0.020 * math.sin(math.pi * 5.0 * v)
            bot_x = side * (hw + 0.10 + 0.045 * math.sin(3.2 * math.pi * v + side * 0.8))
            row = []
            for c in range(C):
                u = c / float(C - 1)
                x = top_x + (bot_x - top_x) * (u ** 1.15) + side * fold * (u ** 1.65)
                z = (ze + 0.01) + (zb + 0.035 - (ze + 0.01)) * u + 0.022 * math.sin(2.7 * math.pi * v + side) * u
                yy = y0 + 0.025 * math.sin(1.6 * math.pi * u + v * 3.0)
                row.append(Vector((x, yy, z)))
            grid.append(row)
        nr = grid_shell(b, name + "_wall_" + tag, grid, 0.050, wall_mat, hint=(side, 0, 0),
                        M=M, bottom_mat="canvas_dark")
        wall_nr[tag] = (grid, nr, stations)
        # 墙脚卷边
        pts = [grid[r][-1] + nr[r][-1] * 0.010 for r in range(R)]
        # ART_04 接地修正：墙脚卷边不得穿过 z=0 地形
        pts = [Vector((p.x, p.y, max(p.z, zb + 0.086))) for p in pts]
        grid_strip(b, "%s_wall_hem_%s" % (name, tag), pts, [nr[r][-1] for r in range(R)],
                   "canvas_flax", 0.070, 0.040, M=M)
        # 蓝裙带（贴外墙下段）
        R2 = 8
        C2 = 2
        bgrid = []
        for ri in range(R2):
            v = ri / float(R2 - 1)
            y0 = (-hd + 0.03) + (2 * hd - 0.06) * v
            fold = 0.050 * math.sin(math.pi * 2.35 * v + (0.55 if side > 0 else 0.0)) + 0.020 * math.sin(math.pi * 5.0 * v)
            top_x = side * (hw - 0.015)
            bot_x = side * (hw + 0.10 + 0.045 * math.sin(3.2 * math.pi * v + side * 0.8))
            row = []
            for c, u in enumerate((0.76, 1.0)):
                x = top_x + (bot_x - top_x) * u + side * (fold * (u ** 1.65) + 0.028)
                z = (ze + 0.01) + (zb + 0.03 - (ze + 0.01)) * u
                yy = y0 + 0.025 * math.sin(1.6 * math.pi * u + v * 3.0)
                row.append(Vector((x, yy, z)))
            bgrid.append(row)
        grid_shell(b, "%s_skirt_%s" % (name, tag), bgrid, 0.030, "team", hint=(side, 0, 0), M=M)
        # 蓝裙上沿金线
        trim_pts = [row[0] + Vector((side * 0.030, 0, 0)) for row in bgrid]
        grid_strip(b, "%s_skirt_trim_%s" % (name, tag), trim_pts, [Vector((side, 0, 0))] * R2,
                   "team_trim", 0.034, 0.032, M=M)

    # ---------------- 前墙（门两侧）+ 深色内腔 + 掀帘 ----------------
    dw = float(door_w) * 0.5
    door_top = min(ze - 0.10, zb + 2.02)
    for side, tag in ((-1, "l"), (1, "r")):
        stations = [(-hw + 0.01, -dw), (-hw * 0.72, -dw * 0.98), (-hw * 0.44, -dw * 0.99), (-dw, -dw)]
        # 用 2 列 x 5 行的曲面板：外缘在 hw，内缘在门边 dw
        grid = []
        x_out = side * (hw - 0.02)
        x_in = side * dw
        for r in range(6):
            u = r / 5.0
            z = door_top + (zb + 0.035 - door_top) * u
            fold = 0.042 * math.sin(math.pi * 2.6 * u + (0.4 if side > 0 else 1.2)) * (0.25 + u)
            row = []
            for c in range(3):
                v = c / 2.0
                x = x_out + (x_in - x_out) * v + side * fold * math.sin(math.pi * v)
                yy = hd + 0.012 - 0.030 * u + 0.028 * math.sin(1.8 * math.pi * u + v * 2.2 + side)
                row.append(Vector((x, yy, z)))
            grid.append(row)
        grid_shell(b, name + "_front_" + tag, grid, 0.050, wall_mat, hint=(0, 1, 0), M=M,
                   bottom_mat="canvas_dark")
        # 门边卷边
        pts = [grid[r][-1] + Vector((0, 0.010, 0)) for r in range(6)]
        grid_strip(b, "%s_door_edge_%s" % (name, tag), pts, [Vector((0, 1, 0))] * 6,
                   "canvas_flax", 0.060, 0.040, M=M)
        # 裙角（蓝）
        sk = [grid[-1][0] + Vector((0, 0.016, 0)), grid[-1][1] + Vector((0, 0.016, 0)),
              grid[-1][2] + Vector((0, 0.016, 0))]
        # 用厚度薄片补底边蓝裙
        bp = [(grid[-3][0].x, grid[-1][0].z - 0.02), (grid[-3][2].x, grid[-1][2].z - 0.02),
              (grid[-1][2].x, grid[-1][2].z + skirt_h), (grid[-1][0].x, grid[-1][0].z + skirt_h)]
        thick_poly(b, "%s_front_skirt_%s" % (name, tag), bp, hd - 0.035, hd + 0.045, "team", M=M)
        lbox(b, "%s_front_skirt_trim_%s" % (name, tag),
             ((bp[0][0] + bp[1][0]) * 0.5, hd + 0.050, bp[2][1] + 0.008),
             (abs(bp[0][0] - bp[1][0]) + 0.03, 0.036, 0.050), "team_trim", M=M)

    # 门内腔：暗后壁 / 侧壁 / 地台 / 一张指挥桌 + 暖灯（从门洞可见）
    ix = dw - 0.02
    iy0, iy1 = hd - 0.10, hd - 1.15
    thick_poly(b, name + "_inner_back", [(-ix + 0.06, zb + 0.03), (ix - 0.06, zb + 0.03),
                                         (ix - 0.06, ze - 0.05), (-ix + 0.06, ze - 0.05)],
               iy1, iy1 + 0.06, "earth_dark", M=M)
    lbox(b, name + "_inner_floor", (0.0, (hd - 0.90), zb + 0.055), (dw * 2.0 - 0.06, 1.55, 0.07), "earth_dark", M=M)
    for sx in (-1, 1):
        lbox(b, "%s_inner_side_%d" % (name, sx + 1), (sx * (dw - 0.05), hd - 0.62, zb + 1.02),
             (0.060, 1.10, 1.94), "earth_dark", M=M)
    # 指挥桌：木桌 + 蓝桌布 + 地图卷 + 小灯
    lbox(b, name + "_table_top", (0.0, hd - 0.62, zb + 0.80), (1.08, 0.62, 0.075), "wood_mid", M=M, bevel=0.015)
    for sx in (-1, 1):
        for sy in (-1, 1):
            lbox(b, "%s_table_leg_%d_%d" % (name, sx + 1, sy + 1),
                 (sx * 0.42, hd - 0.62 + sy * 0.22, zb + 0.42), (0.07, 0.07, 0.76), "wood_dark", M=M)
    lbox(b, name + "_table_cloth", (0.0, hd - 0.62, zb + 0.845), (0.62, 0.52, 0.028), "team", M=M)
    lbox(b, name + "_table_map", (0.05, hd - 0.59, zb + 0.865), (0.34, 0.26, 0.022), "target_ivory", M=M,
         rot=(0, 0, D(9)))
    lcylinder(b, name + "_table_candle", (-0.37, hd - 0.56, zb + 0.94), 0.050, 0.15, "glow", M=M, axis="Z", segs=6)
    lbox(b, name + "_table_roll", (0.27, hd - 0.80, zb + 0.885), (0.08, 0.25, 0.055), "leather", M=M, rot=(0, 0, D(18)))

    # 束在门柱两侧的垂帘：内缘固定在门边，外缘在腰高收拢（gathered curtain），门洞保持通透
    for side, tag in ((-1, "l"), (1, "r")):
        hinge_x = side * dw
        ztie = zb + 1.08
        zlist = [door_top - 0.02, door_top - 0.26, ztie + 0.24, ztie + 0.04, ztie - 0.16, zb + 0.56, zb + 0.055]
        grid = []
        for r, z in enumerate(zlist):
            u = r / float(len(zlist) - 1)
            pull = math.exp(-((z - ztie) / 0.36) ** 2)
            outer_x = hinge_x + side * (0.56 - 0.34 * pull - 0.05 * (u ** 2))
            outer_y = hd + 0.075 + 0.115 * pull + 0.018 * math.sin(2.4 * z + side)
            row = []
            for c in range(4):
                v = c / 3.0
                x = hinge_x + (outer_x - hinge_x) * v
                yy = hd + 0.048 + (outer_y - (hd + 0.048)) * (v ** 1.20)
                yy += 0.022 * math.sin(math.pi * 2.0 * u + c * 0.9 + side) * v
                zz = z + 0.030 * math.sin(math.pi * v) * (0.35 + 0.65 * pull)
                row.append(Vector((x, yy, zz)))
            grid.append(row)
        nr = grid_shell(b, "%s_flap_%s" % (name, tag), grid, 0.040, wall_mat, hint=(0, 1, 0), M=M,
                        bottom_mat="canvas_dark")
        # 外缘蓝边（自由边）
        pts = [grid[r][-1] + Vector((0, 0.011, 0)) for r in range(len(zlist))]
        grid_strip(b, "%s_flap_edge_%s" % (name, tag), pts, [Vector((0, 1, 0))] * len(zlist),
                   "team", 0.040, 0.032, M=M)
        # 束带：横束在收腰处
        tie_x = hinge_x + side * 0.30
        tie_p = Vector((tie_x, hd + 0.165, ztie))
        lbox(b, "%s_flap_tie_%s" % (name, tag), tuple(tie_p), (0.21, 0.105, 0.080), "team_trim", M=M,
             rot=(0, 0, D(side * 7)), bevel=0.012)
        lbox(b, "%s_flap_tie_tail_%s" % (name, tag), tuple(tie_p + Vector((side * 0.085, 0.012, -0.075))),
             (0.050, 0.060, 0.20), "team_trim", M=M, rot=(D(8), 0, D(side * 8)))

    # ---------------- 檐口蓝金垂幔（前檐） ----------------
    # 垂幔挂在檐口正面 y=hd+0.05，略向外不遮住门洞上部
    scallop_valance(b, name + "_valance", -(hw + 0.12), (hw + 0.12), ze + 0.05, 0.33,
                    hd + 0.03, hd + 0.085, mat="team", trim="team_trim", tabs=7, M=M, emblem=True)

    # ---------------- 木杆 / 石础 / 金顶 / 小旗 ----------------
    def pole(x, y, ztop, r=0.068, mat="wood_dark", foot=True):
        lcylinder(b, name + "_pole", (x, y, zb + (ztop - zb) * 0.5), r, ztop - zb, mat, M=M, axis="Z", segs=6)
        if foot:
            lcylinder(b, name + "_polefoot", (x, y, zb + 0.045), r + 0.13, 0.11, "stone_mid", M=M, axis="Z", segs=8)

    for sx in (-1, 1):
        for sy in (-1, 1):
            pole(sx * (hw - 0.015), sy * (hd - 0.015), ze + 0.10, r=0.072, mat="wood_dark")
        # 侧面中柱
        pole(sx * (hw - 0.015), 0.0, ze + 0.04, r=0.064, mat="wood_mid")
    # 两根主脊杆（前后），伸出屋脊并带金球 + 蓝燕尾小旗
    ridge_front = None
    for sy, tag in ((1, "f"), (-1, "b")):
        py = sy * (hd - 0.02)
        top = zr + pole_ext
        pole(0.0, py, top, r=0.080, mat="wood_dark")
        # 金球 + 尖
        diamond(b, "%s_ridgecap_%s" % (name, tag), (0.0, py, top + 0.03), (0.19, 0.19, 0.22), "gold", M=M)
        lcylinder(b, "%s_ridgecap_tip_%s" % (name, tag), (0.0, py, top + 0.20), 0.030, 0.20, "gold", M=M, axis="Z", segs=6)
        if tag == "f":
            ridge_front = (0.0, py, top + 0.18)
            if pennant:
                build_pennant(b, name + "_pennant_f", ridge_front, 0.86, 0.34, mat="team", trim="team_trim", M=M,
                              dir_vec=(1.0, -0.20, 0.0), droop=0.10)
        else:
            if pennant:
                build_pennant(b, name + "_pennant_b", (0.0, py, top + 0.16), 0.62, 0.28, mat="team", trim="team_trim", M=M,
                              dir_vec=(-1.0, 0.12, 0.0), droop=0.10)

    # ---------------- 拉绳与地钉 ----------------
    guy_pts = [
        ((0.0, hd - 0.02, zr + 0.34), (0.0, hd + 1.05, zb + 0.14)),
        ((-hw + 0.08, hd + 0.02, ze + 0.03), (-hw - 0.72, hd + 0.58, zb + 0.12)),
        ((hw - 0.08, hd + 0.02, ze + 0.03), (hw + 0.72, hd + 0.58, zb + 0.12)),
        ((-hw + 0.08, -hd - 0.02, ze + 0.03), (-hw - 0.72, -hd - 0.56, zb + 0.12)),
        ((hw - 0.08, -hd - 0.02, ze + 0.03), (hw + 0.72, -hd - 0.56, zb + 0.12)),
        ((0.0, -hd + 0.02, zr + 0.34), (0.0, -hd - 1.02, zb + 0.14)),
    ]
    for gi, (a, c) in enumerate(guy_pts):
        _guy_rope(b, "%s_guy_%d" % (name, gi), a, c, M=M)
        # 地钉：斜插，顶部略偏外
        st = Vector(c)
        _tent_stake(b, "%s_stake_%d" % (name, gi), (st.x, st.y, zb), (st.x + 0.10 * (1 if st.x >= 0 else -1), st.y + 0.04, zb + 0.32), M=M)
    return {"M": M, "ze": ze, "zr": zr, "ridge_front": ridge_front, "door": (0.0, hd, zb)}


def build_wedge_tent(b, name, cx, cy, w, d, height, base_z, yaw_deg=0.0, eave_h=0.09,
                     sag=0.095, ridge_sag=0.115, wave=0.022, door_w=1.06,
                     roof_mat="canvas_light", stripe_mat="team", trim_mat="team_trim",
                     pennant=True, stripe_frac=0.62):
    """低模 A 字脊帐：布坡落地成三角剪影，前后三角山墙，前门双帘束起，蓝脊带 + 金边。"""
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    hd = d * 0.5
    hw = w * 0.5 + 0.07
    zb = float(base_z)
    ze = zb + float(eave_h)
    zr = zb + float(height)
    ys = [-hd - 0.08, -hd, -hd * 0.62, -hd * 0.25, hd * 0.12, hd * 0.50, hd, hd + 0.10]
    NV = len(ys)

    def v_of(y):
        return min(1.0, max(0.0, (y + hd + 0.08) / (d + 0.18)))

    def rz(v):
        v = min(1.0, max(0.0, v))
        return zr - ridge_sag * max(0.0, math.sin(math.pi * v)) - 0.025 * v

    def slope_grid(side):
        grid = []
        for y in ys:
            v = v_of(y)
            ridge = Vector((0.0, y, rz(v)))
            ez = ze + 0.020 * math.sin(2.6 * math.pi * v + side * 0.7)
            ex = side * hw + side * 0.035 * math.sin(2.1 * math.pi * v + 0.6)
            eave = Vector((ex, y - side * 0.015, ez))
            row = []
            for c in range(5):
                u = c / 4.0
                p = ridge.lerp(eave, u)
                p.z -= sag * (math.sin(math.pi * u) ** 0.95) * (0.42 + 0.58 * math.sin(math.pi * v))
                p.z -= wave * (u ** 2.2) * (0.50 + 0.50 * math.sin(3.0 * math.pi * v + (0.5 if side > 0 else 0.0)))
                p.x += side * 0.045 * (u ** 2.2) * math.sin(2.3 * math.pi * v + 0.3)
                row.append(p)
            grid.append(row)
        return grid

    gl, gr = slope_grid(-1), slope_grid(1)
    nl = grid_shell(b, name + "_roof_l", gl, 0.050, roof_mat, hint=(0, 0, 1), M=M, bottom_mat="canvas_dark")
    nr = grid_shell(b, name + "_roof_r", gr, 0.050, roof_mat, hint=(0, 0, 1), M=M, bottom_mat="canvas_dark")
    # 檐口/山墙边卷边 + 蓝脊带 + 金线
    for side, g, n, tag in ((-1, gl, nl, "l"), (1, gr, nr, "r")):
        pts = [g[r][-1] + n[r][-1] * 0.010 for r in range(NV)]
        grid_strip(b, "%s_eave_hem_%s" % (name, tag), pts, [n[r][-1] for r in range(NV)],
                   "canvas_flax", 0.070, 0.040, M=M)
        for r, rt in ((0, "b"), (NV - 1, "f")):
            pts2 = [g[r][c] + n[r][c] * 0.008 for c in range(5)]
            grid_strip(b, "%s_gable_hem_%s_%s" % (name, tag, rt), pts2,
                       [n[r][c] for c in range(5)], "canvas_flax", 0.050, 0.034, M=M)
        band = []
        for r in range(NV):
            p0 = g[r][0] + Vector((0, 0, 0.024))
            p1 = g[r][0].lerp(g[r][1], float(stripe_frac)) + Vector((0, 0, 0.024))
            band.append([p0, p1])
        grid_shell(b, "%s_ridge_band_%s" % (name, tag), band, 0.022, stripe_mat, hint=(0, 0, 1), M=M)
        edge_pts = [band[r][1] + Vector((0, 0, 0.014)) for r in range(NV)]
        grid_strip(b, "%s_ridge_trim_%s" % (name, tag), edge_pts,
                   [Vector((side * 0.22, 0, 1)).normalized()] * NV, trim_mat, 0.028, 0.024, M=M)
    ridge_pts = [Vector((0.0, ys[r], rz(v_of(ys[r])) + 0.036)) for r in range(NV)]
    grid_strip(b, name + "_ridge_cap", ridge_pts, [Vector((0, 0, 1))] * NV, "canvas_flax", 0.064, 0.050, M=M)

    # ---------------- 前后山墙 ----------------
    dw2 = door_w * 0.5
    dwt = zb + min(height - 0.32, 1.60)
    for sy, tag in ((1, "f"), (-1, "b")):
        yy = sy * (hd - 0.012)
        apex = rz(v_of(sy * hd)) - 0.045
        ze_g = ze + 0.0
        Mloc = M @ Matrix.Translation((0.0, yy, 0.0))
        if sy < 0:
            prof = [(-hw, zb + 0.035), (-hw, ze_g), (0.0, apex), (hw, ze_g), (hw, zb + 0.035)]
            thick_poly(b, name + "_gable_b", prof, -0.028, 0.028, "canvas_flax", M=Mloc)
            lcylinder(b, name + "_back_vent", (0.0, -0.048, zb + (apex - zb) * 0.52), 0.14, 0.040,
                      "canvas_dark", M=Mloc, axis="Y", segs=8)
            for k in range(2):
                lbox(b, "%s_back_vent_bar_%d" % (name, k), (0.0, -0.075, zb + (apex - zb) * 0.52),
                     (0.28 if k == 0 else 0.040, 0.028, 0.040 if k == 0 else 0.28), "wood_mid", M=Mloc)
        else:
            z_edge = apex - (apex - ze_g) * (dw2 / hw)
            # 左/右山墙片：从地面到屋脊斜边，在门洞处让开
            for side, tg in ((-1, "l"), (1, "r")):
                prof = [(side * hw, zb + 0.035), (side * hw, ze_g), (0.0, apex),
                        (side * dw2, z_edge), (side * dw2, dwt), (side * dw2, zb + 0.035)]
                thick_poly(b, "%s_gable_f_%s" % (name, tg), prof, -0.028, 0.028, "canvas_flax", M=Mloc)
                # 门框边立木（细）
                lbox(b, "%s_door_jamb_%s" % (name, tg), (side * (dw2 + 0.025), 0.050, (zb + dwt) * 0.5),
                     (0.055, 0.045, dwt - zb - 0.04), "wood_mid", M=Mloc)
            lbox(b, name + "_door_lintel", (0.0, 0.052, dwt + 0.035), (door_w + 0.17, 0.060, 0.075),
                 "wood_mid", M=Mloc)

    # 前门内腔（暗后壁 + 地台 + 铺盖卷）
    thick_poly(b, name + "_inner_back", [(-hw * 0.78, zb + 0.04), (hw * 0.78, zb + 0.04),
                                         (hw * 0.78, ze), (0.0, rz(v_of(-hd * 0.35)) - 0.10), (-hw * 0.78, ze)],
               -hd + 0.42, -hd + 0.48, "earth_dark", M=M)
    lbox(b, name + "_inner_floor", (0.0, -hd * 0.10, zb + 0.055), (w * 0.66, d * 0.74, 0.060), "earth_dark", M=M)
    lbox(b, name + "_bedroll_a", (-0.36, -hd * 0.28, zb + 0.175), (0.60, 1.12, 0.20), "canvas_flax", M=M,
         rot=(0, 0, D(3)), bevel=0.03)
    lbox(b, name + "_bedroll_trim", (-0.36, -hd * 0.28, zb + 0.282), (0.63, 0.15, 0.050), "team", M=M,
         rot=(0, 0, D(3)))
    lcylinder(b, name + "_pillow", (0.34, -hd * 0.48, zb + 0.16), 0.16, 0.38, "canvas_flax", M=M, axis="X", segs=6)
    # 靠在暗后壁的圆盾（蓝金）
    lcylinder(b, name + "_inner_shield", (0.25, -hd + 0.50, zb + 0.72), 0.30, 0.065, "team", M=M, axis="Y", segs=10)
    lcylinder(b, name + "_inner_shield_rim", (0.25, -hd + 0.492, zb + 0.72), 0.345, 0.060, "team_trim", M=M, axis="Y", segs=10)
    lcylinder(b, name + "_inner_shield_boss", (0.25, -hd + 0.452, zb + 0.72), 0.085, 0.055, "gold", M=M, axis="Y", segs=8)

    # ---------------- 前门双帘：束起在两侧 ----------------
    ztie = zb + min(1.06, height * 0.54)
    zlist = [dwt - 0.025, dwt - 0.22, ztie + 0.20, ztie, ztie - 0.20, zb + 0.50, zb + 0.055]
    for side, tag in ((-1, "l"), (1, "r")):
        hinge_x = side * dw2
        grid = []
        for r, z in enumerate(zlist):
            u = r / float(len(zlist) - 1)
            pull = math.exp(-((z - ztie) / 0.31) ** 2)
            free_x = hinge_x - side * (0.27 - 0.43 * pull - 0.02 * u)
            row = []
            for c in range(4):
                v = c / 3.0
                x = hinge_x + (free_x - hinge_x) * (v ** 0.86)
                yy = hd + 0.060 + (0.075 + 0.175 * pull) * (v ** 1.25)
                yy += 0.022 * math.sin(2.2 * math.pi * u + c * 0.8 + side) * v
                zz = z + 0.035 * math.sin(math.pi * v) * (0.35 + 0.65 * pull)
                row.append(Vector((x, yy, zz)))
            grid.append(row)
        grid_shell(b, "%s_door_flap_%s" % (name, tag), grid, 0.038, roof_mat, hint=(0, 1, 0), M=M,
                   bottom_mat="canvas_dark")
        pts = [grid[r][-1] + Vector((0, 0.011, 0)) for r in range(len(zlist))]
        grid_strip(b, "%s_door_flap_edge_%s" % (name, tag), pts, [Vector((0, 1, 0))] * len(zlist),
                   stripe_mat, 0.040, 0.032, M=M)
        tp = Vector((hinge_x + side * 0.075, hd + 0.205, ztie))
        lbox(b, "%s_door_tie_%s" % (name, tag), tuple(tp), (0.15, 0.085, 0.075), trim_mat, M=M,
             rot=(0, 0, D(side * 8)), bevel=0.010)
        lbox(b, "%s_door_tie_tail_%s" % (name, tag), tuple(tp + Vector((side * 0.045, 0.010, -0.075))),
             (0.050, 0.055, 0.19), trim_mat, M=M, rot=(D(8), 0, D(side * 6)))

    # ---------------- 前后脊杆 / 金顶 / 小旗 ----------------
    for sy, tag in ((1, "f"), (-1, "b")):
        py = sy * (hd + 0.09)
        top = rz(v_of(sy * hd)) + ((0.56 if sy > 0 else 0.46) if pennant else (0.22 if sy > 0 else 0.16))
        lcylinder(b, "%s_ridgepole_%s" % (name, tag), (0.0, py, (zb + top) * 0.5), 0.060, top - zb,
                  "wood_dark", M=M, axis="Z", segs=6)
        lcylinder(b, "%s_ridgepole_foot_%s" % (name, tag), (0.0, py, zb + 0.045), 0.15, 0.09, "stone_mid",
                  M=M, axis="Z", segs=8)
        diamond(b, "%s_ridgepole_cap_%s" % (name, tag), (0.0, py, top + 0.03), (0.15, 0.15, 0.18), "gold", M=M)
        if tag == "f" and pennant:
            build_pennant(b, name + "_pennant", (0.0, py, top + 0.14), 0.62, 0.26, mat=stripe_mat, trim=trim_mat,
                          M=M, dir_vec=(1.0, -0.15, 0.0), droop=0.10)

    # ---------------- 拉绳与地钉 ----------------
    guys = [
        ((0.0, hd + 0.09, zr + 0.28), (0.0, hd + 1.08, zb + 0.12)),
        ((0.0, -hd - 0.09, zr + 0.24), (0.0, -hd - 1.06, zb + 0.12)),
        ((-hw * 0.86, hd * 0.55, ze + 0.07), (-hw - 0.58, hd * 0.66 + 0.36, zb + 0.11)),
        ((hw * 0.86, hd * 0.55, ze + 0.07), (hw + 0.58, hd * 0.66 + 0.36, zb + 0.11)),
        ((-hw * 0.86, -hd * 0.55, ze + 0.07), (-hw - 0.58, -hd * 0.66 - 0.36, zb + 0.11)),
        ((hw * 0.86, -hd * 0.55, ze + 0.07), (hw + 0.58, -hd * 0.66 - 0.36, zb + 0.11)),
    ]
    for gi, (a, c) in enumerate(guys):
        _guy_rope(b, "%s_guy_%d" % (name, gi), a, c, M=M)
        st = Vector(c)
        _tent_stake(b, "%s_stake_%d" % (name, gi), (st.x, st.y, zb),
                    (st.x + 0.07 * (1 if st.x >= 0.1 else (-1 if st.x <= -0.1 else 0.15)),
                     st.y + 0.04, zb + 0.28), M=M)
    return {"M": M, "zr": zr, "ze": ze}


def build_bell_tent(b, name, cx, cy, radius, wall_h, roof_h, base_z, yaw_deg=0.0,
                    sides=10, sag=0.085, roof_mat="canvas_light", stripe_mat="team", trim_mat="team_trim",
                    pennant=True, roof_band_mat=None, roof_band_u=(0.0, 0.36)):
    """低模钟形帐：多边形鼓座墙 + 逐瓣下垂的辐射布顶 + 蓝金垂幔 + 系带门帘 + 中柱小旗。

    ART_04：`roof_band_mat` 不为空时，在屋顶上段（u∈roof_band_u）叠一圈蓝色帆布帽，
    让次级帐篷也有克制的队色呼应；`pennant=False` 关闭中柱小旗。
    """
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    zb = float(base_z)
    ze = zb + float(wall_h)
    zr = zb + float(wall_h) + float(roof_h)
    R = float(radius)
    over = 0.17
    apot = math.cos(math.pi / sides)
    # 顶点相位：一条边的中点正对 +Y（门面）
    phase = math.pi * 0.5 - math.pi / sides
    re = (R + over) / math.cos(math.pi / sides)

    def polar(a, r, z):
        return Vector((r * math.cos(a), r * math.sin(a), z))

    # ---------------- 屋顶：每瓣一片独立网格（接缝处无下垂，瓣中自然下坠） ----------------
    us = (0.0, 0.25, 0.52, 0.78, 1.0)
    vs = (0.0, 0.34, 0.67, 1.0)
    for k in range(sides):
        a0 = phase + TAU * k / sides
        a1 = phase + TAU * (k + 1) / sides
        grid = []
        for u in us:
            row = []
            for v in vs:
                a = a0 + (a1 - a0) * v
                r = 0.085 + (re - 0.085) * (u ** 0.98)
                r += 0.050 * math.sin(math.pi * u) * math.sin(math.pi * v)
                z = ze + 0.025 + (zr - (ze + 0.025)) * (1.0 - u)
                z -= sag * (math.sin(math.pi * u) ** 0.9) * math.sin(math.pi * v)
                z -= 0.030 * u * math.sin(math.pi * v)
                # 檐口外角略起翘，保留布边张力
                z += 0.020 * (u ** 3) * (math.cos(TAU * v) * 0.5 + 0.5)
                row.append(polar(a, r, z))
            grid.append(row)
        grid_shell(b, "%s_roof_%d" % (name, k), grid, 0.050, roof_mat, hint=(0, 0, 1), M=M,
                   bottom_mat="canvas_dark")
        # ART_04：可选屋顶上段蓝帽（贴瓣面抬 1.6cm，不遮垂幔与檐口）
        if roof_band_mat:
            u0, u1 = roof_band_u
            bg = []
            for u in (u0, u1):
                row = []
                for v in vs:
                    a = a0 + (a1 - a0) * v
                    r = 0.085 + (re - 0.085) * (u ** 0.98)
                    r += 0.050 * math.sin(math.pi * u) * math.sin(math.pi * v) + 0.018
                    z = ze + 0.025 + (zr - (ze + 0.025)) * (1.0 - u)
                    z -= sag * (math.sin(math.pi * u) ** 0.9) * math.sin(math.pi * v)
                    z -= 0.030 * u * math.sin(math.pi * v)
                    z += 0.020 * (u ** 3) * (math.cos(TAU * v) * 0.5 + 0.5) + 0.016
                    row.append(polar(a, r, z))
                bg.append(row)
            grid_shell(b, "%s_roof_band_%d" % (name, k), bg, 0.026, roof_band_mat, hint=(0, 0, 1), M=M)
            # 蓝帽下缘金线
            trim_pts = [p + Vector((p.x, p.y, 0.0)).normalized() * 0.018 + Vector((0, 0, 0.010)) for p in bg[-1]]
            trim_nr = [Vector((p.x, p.y, 0.55)).normalized() for p in bg[-1]]
            grid_strip(b, "%s_roof_band_trim_%d" % (name, k), trim_pts, trim_nr, trim_mat, 0.026, 0.024, M=M)
        # 蓝金垂幔：每瓣一个尖垂三角布片 + 金边
        p0 = polar(a0, re * 0.992, ze + 0.045)
        p1 = polar(a1, re * 0.992, ze + 0.045)
        mid = (p0 + p1) * 0.5
        outv = Vector((mid.x, mid.y, 0.0)).normalized()
        tip = Vector((mid.x, mid.y, ze - 0.29)) + outv * 0.055
        a0p, a1p = p0 + outv * 0.030, p1 + outv * 0.030
        front = [a0p, a1p, tip]
        back = [p - outv * 0.040 for p in front]
        mesh(b, "%s_valance_%d" % (name, k), [tuple(p) for p in front + back],
             [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)],
             stripe_mat, M=M, recalc=True)
        # 金边：两斜边到尖
        grid_strip(b, "%s_valance_trim_a_%d" % (name, k), [a0p + Vector((0, 0, 0.012)), tip + Vector((0, 0, 0.022))],
                   [outv, outv], trim_mat, 0.027, 0.032, M=M)
        grid_strip(b, "%s_valance_trim_b_%d" % (name, k), [tip + Vector((0, 0, 0.022)), a1p + Vector((0, 0, 0.012))],
                   [outv, outv], trim_mat, 0.027, 0.032, M=M)
    # 屋顶斜缝压条（每瓣交界，从近顶到檐口）
    seam_us = (0.12, 0.38, 0.66, 0.88, 1.0)
    for k in range(sides):
        a = phase + TAU * k / sides
        pts, nrs = [], []
        for u in seam_us:
            r = 0.085 + (re - 0.085) * (u ** 0.98)
            z = ze + 0.025 + (zr - (ze + 0.025)) * (1.0 - u) + 0.020 * (u ** 3) + 0.010
            pts.append(polar(a, r, z))
            nrs.append(Vector((math.cos(a) * 0.62, math.sin(a) * 0.62, 0.80)).normalized())
        grid_strip(b, "%s_roof_seam_%d" % (name, k), pts, nrs, "canvas_dark", 0.034, 0.032, M=M)
    # 檐口卷边环
    ring_pts = []
    for k in range(sides + 1):
        a = phase + TAU * (k % sides) / sides
        ring_pts.append(polar(a, re * 1.005, ze + 0.035))
    ring_nr = [Vector((p.x, p.y, 0.55)).normalized() for p in ring_pts]
    grid_strip(b, name + "_eave_hem", ring_pts, ring_nr, "canvas_flax", 0.065, 0.048, M=M)
    # 顶孔收口环（木/布箍）
    lcylinder(b, name + "_top_collar", (0, 0, zr - 0.0), 0.16, 0.12, "canvas_dark", M=M, axis="Z", segs=8)

    # ---------------- 鼓座墙：每瓣帆布微鼓 + 蓝金底边 ----------------
    w_us = (0.0, 0.36, 0.70, 0.88, 1.0)
    for k in range(sides):
        a0 = phase + TAU * k / sides
        a1 = phase + TAU * (k + 1) / sides
        grid = []
        for u in w_us:
            row = []
            for v in (0.0, 0.34, 0.67, 1.0):
                a = a0 + (a1 - a0) * v
                rad = (R - 0.02) + (0.115 + 0.035 * math.sin(math.pi * v)) * (u ** 1.15)
                rad -= 0.032 * math.sin(math.pi * v) * math.sin(math.pi * u)
                rad += 0.000 * u
                z = ze + (zb + 0.040 - ze) * u
                z += 0.020 * math.sin(math.pi * v) * u
                row.append(polar(a, rad, z))
            grid.append(row)
        hint = Vector((math.cos((a0 + a1) * 0.5), math.sin((a0 + a1) * 0.5), 0.05)).normalized()
        nr = grid_shell(b, "%s_wall_%d" % (name, k), grid, 0.048, roof_mat, hint=hint, M=M,
                        bottom_mat="canvas_dark")
        # 底边卷边
        pts = [grid[-1][c] + nr[-1][c] * 0.010 for c in range(4)]
        # ART_04 接地修正：钟形帐墙脚卷边不得穿过 z=0 地形
        pts = [Vector((p.x, p.y, max(p.z, zb + 0.062))) for p in pts]
        grid_strip(b, "%s_wall_hem_%d" % (name, k), pts, [nr[-1][c] for c in range(4)],
                   "canvas_flax", 0.060, 0.040, M=M)
        # 蓝底带（贴外层，从 0.78 行到地）
        bgrid = []
        for u in (0.76, 1.0):
            row = []
            for c in range(4):
                p = grid[-2][c].lerp(grid[-1][c], (u - 0.70) / 0.30 if u > 0.70 else 0.0)
                # 更稳妥：直接在该瓣参数下重算
                v = (0.0, 0.34, 0.67, 1.0)[c]
                a = a0 + (a1 - a0) * v
                rad = (R - 0.02) + (0.115 + 0.035 * math.sin(math.pi * v)) * (u ** 1.15)
                rad -= 0.032 * math.sin(math.pi * v) * math.sin(math.pi * u)
                rad += 0.028
                z = ze + (zb + 0.040 - ze) * u
                z += 0.020 * math.sin(math.pi * v) * u
                row.append(polar(a, rad, z))
            bgrid.append(row)
        grid_shell(b, "%s_skirt_%d" % (name, k), bgrid, 0.026, stripe_mat, hint=hint, M=M)
        # 金线（蓝带上沿）
        grid_strip(b, "%s_skirt_trim_%d" % (name, k),
                   [p + hint * 0.026 for p in bgrid[0]], [hint] * 4, trim_mat, 0.028, 0.030, M=M)

    # ---------------- 门：贴外张鼓壁的暗拱洞 + 金边 + 两片束起的蓝边门帘 ----------------
    def y_wall(z):
        u = min(1.0, max(0.0, (ze - z) / max(0.2, ze - zb)))
        return apot * (R - 0.02 + 0.156 * (u ** 1.15)) + 0.040

    dw2 = 0.60
    dh = min(wall_h - 0.03, 1.08)
    z_apex = zb + dh
    door_prof = [(-dw2, zb + 0.04), (-dw2, zb + dh * 0.58), (-dw2 * 0.58, zb + dh * 0.84),
                 (0.0, z_apex), (dw2 * 0.58, zb + dh * 0.84), (dw2, zb + dh * 0.58), (dw2, zb + 0.04)]
    sloped_poly(b, name + "_door_dark", door_prof, y_wall, 0.040, "earth_dark", M=M)
    # 门框金边（贴墙的尖拱线）
    frame_prof = [(-dw2 - 0.055, zb + 0.06), (-dw2 - 0.055, zb + dh * 0.58), (-dw2 * 0.58 - 0.045, zb + dh * 0.86),
                  (0.0, z_apex + 0.060), (dw2 * 0.58 + 0.045, zb + dh * 0.86), (dw2 + 0.055, zb + dh * 0.58),
                  (dw2 + 0.055, zb + 0.06)]
    frame_pts = [(x, y_wall(z) + 0.035, z) for x, z in frame_prof]
    grid_strip(b, name + "_door_frame", frame_pts, [Vector((0, 1, 0))] * len(frame_pts), trim_mat, 0.032, 0.036, M=M)
    # 两片门帘：贴墙下垂，中段向外拉束
    ztie = zb + dh * 0.48
    for side, tag in ((-1, "l"), (1, "r")):
        hinge_x = side * dw2
        zlist = [z_apex - 0.04, zb + dh * 0.76, zb + dh * 0.62, ztie + 0.06, ztie, ztie - 0.10, zb + 0.06]
        grid = []
        for r, z in enumerate(zlist):
            u = r / float(len(zlist) - 1)
            pull = math.exp(-((z - ztie) / 0.22) ** 2)
            free_x = hinge_x - side * (0.34 - 0.30 * pull)
            row = []
            for c in range(4):
                v = c / 3.0
                x = hinge_x + (free_x - hinge_x) * (v ** 0.86)
                yy = y_wall(z) + 0.030 + (0.105 * pull + 0.015) * (v ** 1.25)
                yy += 0.014 * math.sin(math.pi * 2.0 * u + c * 0.8 + side) * v
                zz = z + 0.026 * math.sin(math.pi * v) * (0.35 + 0.65 * pull)
                row.append(Vector((x, yy, zz)))
            grid.append(row)
        grid_shell(b, "%s_door_flap_%s" % (name, tag), grid, 0.034, roof_mat, hint=(0, 1, 0), M=M,
                   bottom_mat="canvas_dark")
        pts = [grid[r][-1] + Vector((0, 0.010, 0)) for r in range(len(zlist))]
        grid_strip(b, "%s_door_flap_edge_%s" % (name, tag), pts, [Vector((0, 1, 0))] * len(zlist),
                   stripe_mat, 0.036, 0.030, M=M)
        tp = Vector((hinge_x + side * 0.015, y_wall(ztie) + 0.130, ztie))
        lbox(b, "%s_door_tie_%s" % (name, tag), tuple(tp), (0.14, 0.085, 0.070), trim_mat, M=M,
             rot=(0, 0, D(side * 8)), bevel=0.010)

    # 帐内：暗色地台 + 铺盖卷 + 小木箱暖灯（从门帘间可见，避免门洞像黑洞）
    lcylinder(b, name + "_inner_floor", (0.0, 0.15, zb + 0.055), R * 0.80, 0.06, "earth_dark", M=M, axis="Z", segs=10)
    lbox(b, name + "_inner_bedroll", (-0.38, 0.22, zb + 0.17), (0.60, 1.02, 0.18), "canvas_flax", M=M,
         rot=(0, 0, D(-7)), bevel=0.028)
    lbox(b, name + "_inner_bedroll_trim", (-0.38, 0.22, zb + 0.275), (0.63, 0.14, 0.045), "team", M=M, rot=(0, 0, D(-7)))
    lcylinder(b, name + "_inner_pillow", (0.28, 0.56, zb + 0.16), 0.14, 0.34, "canvas_flax", M=M, axis="X", segs=6)
    lbox(b, name + "_inner_crate", (0.34, 0.96, zb + 0.19), (0.36, 0.34, 0.30), "wood_mid", M=M, rot=(0, 0, D(10)), bevel=0.022)
    lbox(b, name + "_inner_lamp", (0.34, 0.92, zb + 0.42), (0.14, 0.14, 0.18), "glow", M=M)
    lbox(b, name + "_inner_lamp_cap", (0.34, 0.92, zb + 0.525), (0.19, 0.19, 0.035), "iron", M=M)

    # ---------------- 中柱 + 金顶 + 小旗 ----------------
    top = zr + (0.66 if pennant else 0.24)
    lcylinder(b, name + "_center_pole", (0.0, 0.0, (zb + top) * 0.5), 0.068, top - zb, "wood_dark", M=M, axis="Z", segs=6)
    diamond(b, name + "_center_cap", (0.0, 0.0, top + 0.025), (0.17, 0.17, 0.19), "gold", M=M)
    if pennant:
        build_pennant(b, name + "_pennant", (0.0, 0.0, top + 0.13), 0.66, 0.27, mat=stripe_mat, trim=trim_mat, M=M,
                      dir_vec=(1.0, -0.15, 0.0), droop=0.10)
    # 地钉与拉绳（6 根，避开正门）
    for k in (1, 2, 3, 6, 7, 8):
        a = phase + TAU * (k + 0.5) / sides
        p_e = polar(a, re, ze + 0.015)
        p_s = polar(a, re + 0.92, zb + 0.12)
        _guy_rope(b, "%s_guy_%d" % (name, k), p_e, p_s, M=M)
        _tent_stake(b, "%s_stake_%d" % (name, k), (p_s.x, p_s.y, zb),
                    (p_s.x + 0.07 * math.cos(a), p_s.y + 0.07 * math.sin(a), zb + 0.29), M=M)
    return {"M": M, "zr": zr, "ze": ze}


# ===========================================================================
# 4. 营地 / 马厩道具构件（干草、木箱、麻袋、桶、火塘、披檐、枪架、板车）
# ===========================================================================

def _basis_along(p0, p1):
    t = (Vector(p1) - Vector(p0)).normalized()
    ref = Vector((0, 0, 1)) if abs(t.z) < 0.90 else Vector((1, 0, 0))
    side = t.cross(ref).normalized()
    up = t.cross(side).normalized()
    return t, side, up


def cyl_between(b, name, p0, p1, r, mat, n=6, M=None, bevel=0.0):
    """任意方向低边数圆柱（原木 / 旗杆 / 矛杆 / 火塘三脚架）。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    if d.length < 1e-6:
        return None
    t, side, up = _basis_along(p0, p1)
    rings = []
    for c, rr in ((p0, r), (p1, r * 0.94)):
        rings.append([tuple(c + side * (rr * math.cos(TAU * k / n)) + up * (rr * math.sin(TAU * k / n))) for k in range(n)])
    return loft(b, name, rings, mat, M=M, caps=True, bevel=bevel)


def taper_between(b, name, p0, p1, r0, r1, mat, n=6, M=None):
    p0, p1 = Vector(p0), Vector(p1)
    if (p1 - p0).length < 1e-6:
        return None
    t, side, up = _basis_along(p0, p1)
    rings = []
    for c, rr in ((p0, r0), (p1, r1)):
        rings.append([tuple(c + side * (rr * math.cos(TAU * k / n)) + up * (rr * math.sin(TAU * k / n))) for k in range(n)])
    return loft(b, name, rings, mat, M=M, caps=True)


def build_hay_bale(b, name, center, size=(0.95, 0.60, 0.52), rot_z=0.0, mat="straw",
                   rope="leather", M=None, bevel=0.025):
    """草捆：圆角方捆 + 两道草绳（中心为几何中心）。"""
    c = Vector(center)
    R = Matrix.Rotation(D(rot_z), 4, "Z")
    Mc = Matrix.Translation(c) @ R
    if M is not None:
        Mc = M @ Mc
    lbox(b, name, (0, 0, 0), size, mat, M=Mc, bevel=bevel, seg=1)
    for sx in (-0.24, 0.24):
        lbox(b, "%s_rope_%d" % (name, 0 if sx < 0 else 1), (sx * size[0], 0, 0),
             (0.050, size[1] + 0.035, size[2] + 0.035), rope, M=Mc)
    return c


def build_crate(b, name, center, size=(0.72, 0.62, 0.58), rot_z=0.0, mat="wood_warm",
                trim="wood_dark", M=None, lid_open=False):
    """板条箱：倒角箱体 + 四角压条 + 横档；中心为几何中心。"""
    c = Vector(center)
    Mc = Matrix.Translation(c) @ Matrix.Rotation(D(rot_z), 4, "Z")
    if M is not None:
        Mc = M @ Mc
    sx, sy, sz = size
    lbox(b, name, (0, 0, 0), size, mat, M=Mc, bevel=0.022)
    # 四条竖角条 + 上下横档（只做能看见的外层，低模体积小）
    for ax in (-1, 1):
        for ay in (-1, 1):
            lbox(b, "%s_post_%d_%d" % (name, ax + 1, ay + 1),
                 (ax * (sx * 0.5 - 0.02), ay * (sy * 0.5 - 0.02), 0),
                 (0.085, 0.085, sz + 0.025), trim, M=Mc)
    for az in (-1, 1):
        lbox(b, "%s_rail_x_%d" % (name, az + 1), (0, sy * 0.5, az * (sz * 0.5 - 0.06)),
             (sx + 0.02, 0.045, 0.075), trim, M=Mc)
        lbox(b, "%s_rail_y_%d" % (name, az + 1), (sx * 0.5, 0, az * (sz * 0.5 - 0.06)),
             (0.045, sy + 0.02, 0.075), trim, M=Mc)
    # 正面斜撑
    lbox(b, name + "_brace", (0, sy * 0.5 + 0.010, 0.0), (sx * 0.78, 0.035, 0.065), trim, M=Mc,
         rot=(0, D(26), 0))
    return c


def build_sack(b, name, center, s=0.50, rot_z=0.0, mat="canvas_flax", rope="leather", M=None):
    """低模麻袋：六边鼓腹 + 收口束带。center 为袋底中心。"""
    Mc = Matrix.Translation(Vector(center)) @ Matrix.Rotation(D(rot_z), 4, "Z")
    if M is not None:
        Mc = M @ Mc
    profile = [(0.19, 0.00, 0.24, 0.20), (0.29, 0.10, 0.28, 0.24), (0.32, 0.28, 0.26, 0.23),
               (0.27, 0.44, 0.23, 0.21), (0.12, 0.55, 0.20, 0.18), (0.10, 0.62, 0.10, 0.10)]
    rings = []
    for k, (r, z, ox, oy) in enumerate(profile):
        ring = []
        for i in range(6):
            a = TAU * i / 6 + 0.26
            rr = r * s * (1.0 + 0.08 * math.sin(i * 1.7 + k))
            ring.append(tuple(Vector((ox * s * 0.6 + rr * math.cos(a), oy * s * 0.6 + rr * math.sin(a), z * s))))
        rings.append(ring)
    loft(b, name + "_body", rings, mat, M=Mc)
    # 束带
    rings2 = []
    for z, r in ((0.535, 0.125), (0.585, 0.125)):
        rings2.append([tuple(Vector((0.10 * s * 0.6 + r * s * math.cos(TAU * i / 6 + 0.26),
                                     0.10 * s * 0.6 + r * s * math.sin(TAU * i / 6 + 0.26), z * s))) for i in range(6)])
    loft(b, name + "_tie", rings2, rope, M=Mc, caps=True)
    # 顶部小布角
    loft(b, name + "_top", [
        [tuple(Vector((0.10 * s * 0.6 + 0.105 * s * math.cos(TAU * i / 5), 0.10 * s * 0.6 + 0.105 * s * math.sin(TAU * i / 5), 0.60 * s))) for i in range(5)],
        [tuple(Vector((0.15 * s * 0.6 + 0.075 * s * math.cos(TAU * i / 5 + 0.5), 0.15 * s * 0.6 + 0.075 * s * math.sin(TAU * i / 5 + 0.5), 0.76 * s))) for i in range(5)]],
        mat, M=Mc)
    return center


def build_bucket(b, name, center, r=0.17, h=0.28, mat="wood_mid", band="iron", M=None, segs=8):
    """木桶/水桶：中心为桶底中心。"""
    Mc = Matrix.Translation(Vector(center))
    if M is not None:
        Mc = M @ Mc
    prof = [(r * 0.84, 0.0, 0, 0), (r, h * 0.25, 0, 0), (r * 0.98, h * 0.78, 0, 0), (r * 0.88, h, 0, 0)]
    rings = [[tuple(Vector((dx + rr * math.cos(TAU * i / segs), dy + rr * math.sin(TAU * i / segs), z))) for i in range(segs)]
             for rr, z, dx, dy in prof]
    loft(b, name + "_body", rings, mat, M=Mc)
    # 两道铁箍
    for zf in (0.24, 0.74):
        rr = r * 1.03
        rings_b = []
        for z in (h * zf, h * zf + 0.045):
            rings_b.append([tuple(Vector((rr * math.cos(TAU * i / segs), rr * math.sin(TAU * i / segs), z))) for i in range(segs)])
        loft(b, "%s_band_%d" % (name, 0 if zf < 0.5 else 1), rings_b, band, M=Mc, caps=True)
    # 提手（低模折线）
    hpts = []
    for k in range(7):
        a = math.pi * k / 6
        hpts.append(tuple(Vector((r * 0.95 * math.cos(a), 0.0, h + 0.02 + 0.20 * math.sin(a)))))
    for k in range(6):
        lbeam(b, "%s_handle_%d" % (name, k), hpts[k], hpts[k + 1], 0.032, 0.028, band, M=Mc)
    return center


def build_log_seat(b, name, p0, p1, r=0.17, mat="wood_mid", M=None, n=7):
    """圆木坐凳：两端截面的六/七边形原木，架在地面上。"""
    return cyl_between(b, name, p0, p1, r, mat, n=n, M=M, bevel=0.025)


def build_campfire(b, name, cx, cy, z0, radius=0.72, M=None, pot=True, flame_scale=1.0):
    """火塘：石圈 + 交叉柴 + 余烬 + 火焰 + 三脚架吊锅。返回火焰/锅的坐标（局部）。"""
    # 灰烬床
    lcylinder(b, name + "_ash", (cx, cy, z0 + 0.035), radius * 0.72, 0.070, "ash", M=M, axis="Z", segs=10)
    lcylinder(b, name + "_coalbed", (cx, cy, z0 + 0.085), radius * 0.46, 0.060, "coal", M=M, axis="Z", segs=8)
    # 石圈：10 块不规则低模石（六边短柱 + 不同高度/转角）
    n_st = 10
    for k in range(n_st):
        a = TAU * k / n_st + 0.15
        rr = radius * (0.98 + 0.05 * math.sin(k * 2.3))
        px, py = cx + rr * math.cos(a), cy + rr * math.sin(a)
        h = 0.17 + 0.055 * math.sin(k * 1.9 + 0.7)
        sz = 0.30 + 0.06 * math.cos(k * 1.4)
        mat = "stone_mid" if k % 3 else "limestone_mid"
        ob = lcylinder(b, "%s_stone_%d" % (name, k), (px, py, z0 + h * 0.5), sz * 0.50, h, mat,
                       M=M, axis="Z", segs=6, phase=0.4 + k * 0.7)
        # 旋转一下让石圈不是正多边形排列
        if ob is not None:
            # 顶点绕自身竖轴稍微扭转（通过矩阵变换直接改已生成顶点）
            pass
    # 交叉柴
    logs = [((-0.38, -0.22, 0.17), (0.34, 0.20, 0.24), 0.085),
            ((0.36, -0.20, 0.18), (-0.34, 0.22, 0.25), 0.075),
            ((-0.08, -0.40, 0.20), (0.10, 0.38, 0.28), 0.070)]
    for i, (a, c, r) in enumerate(logs):
        p0 = tuple(Vector((cx, cy, z0)) + Vector(a))
        p1 = tuple(Vector((cx, cy, z0)) + Vector(c))
        cyl_between(b, "%s_log_%d" % (name, i), p0, p1, r, "wood_dark", n=6, M=M)
    # 柴端余烬
    for i, (dx, dy) in enumerate(((0.32, 0.20), (0.38, -0.20), (0.08, 0.36))):
        diamond(b, "%s_ember_%d" % (name, i), (cx + dx, cy + dy, z0 + 0.245), (0.11, 0.11, 0.09), "glow", M=M)
    # 火焰：三片不同高度、轻微偏斜的低模火舌
    flames = [(-0.10, -0.04, 0.48, 0.19, "glow"), (0.10, 0.05, 0.64, 0.21, "flame_in"),
              (0.00, -0.02, 0.78, 0.20, "glow"), (-0.12, 0.09, 0.40, 0.15, "flame_in")]
    for i, (dx, dy, h, rr, mat) in enumerate(flames):
        hh = h * flame_scale
        rings = [
            [tuple(Vector((cx + dx * 0.65 + rr * 0.72 * math.cos(TAU * k / 5), cy + dy * 0.65 + rr * 0.72 * math.sin(TAU * k / 5), z0 + 0.14))) for k in range(5)],
            [tuple(Vector((cx + dx + rr * math.cos(TAU * k / 5 + 0.3), cy + dy + rr * math.sin(TAU * k / 5 + 0.3), z0 + 0.14 + hh * 0.46))) for k in range(5)],
            [tuple(Vector((cx + dx * 1.15 + rr * 0.56 * math.cos(TAU * k / 5 + 0.4), cy + dy * 1.15 + rr * 0.56 * math.sin(TAU * k / 5 + 0.4), z0 + 0.14 + hh * 0.80))) for k in range(5)],
        ]
        loft(b, "%s_flame_%d" % (name, i), rings, mat, M=M)
        diamond(b, "%s_tip_%d" % (name, i), (cx + dx * 1.28, cy + dy * 1.28, z0 + 0.14 + hh), (0.07, 0.07, 0.16), mat, M=M)
    # 三脚架 + 吊锅
    apex = Vector((cx, cy, z0 + 2.18))
    if pot:
        for i in range(3):
            a = TAU * i / 3 + 0.45
            bp = Vector((cx + radius * 0.92 * math.cos(a), cy + radius * 0.92 * math.sin(a), z0 + 0.03))
            cyl_between(b, "%s_tripod_%d" % (name, i), tuple(bp), tuple(apex), 0.042, "wood_dark", n=5, M=M)
        # 吊钩 / 链
        pot_c = (cx, cy, z0 + 1.06)
        lcylinder(b, name + "_chain", (cx, cy, z0 + 1.55), 0.028, 0.92, "iron", M=M, axis="Z", segs=5)
        lcylinder(b, name + "_pot_hook", (cx, cy, z0 + 1.98), 0.050, 0.14, "iron", M=M, axis="Z", segs=6)
        # 吊锅：圆腹 + 外翻锅沿 + 铁提梁
        pr = [(0.17, 0.00), (0.27, 0.06), (0.31, 0.18), (0.29, 0.30), (0.335, 0.345), (0.30, 0.36)]
        rings = [[tuple(Vector((cx + rr * math.cos(TAU * i / 8), cy + rr * math.sin(TAU * i / 8), z0 + 1.06 + z))) for i in range(8)]
                 for rr, z in pr]
        loft(b, name + "_pot", rings, "iron", M=M)
        # 锅口汤面（微光/暖色）
        lcylinder(b, name + "_stew", (cx, cy, z0 + 1.425), 0.25, 0.025, "ember", M=M, axis="Z", segs=8)
        # 提梁
        for k in range(6):
            a0 = math.pi * k / 6
            a1 = math.pi * (k + 1) / 6
            p0 = (cx + 0.31 * math.cos(a0), cy, z0 + 1.42 + 0.29 * math.sin(a0))
            p1 = (cx + 0.31 * math.cos(a1), cy, z0 + 1.42 + 0.29 * math.sin(a1))
            lbeam(b, "%s_pot_handle_%d" % (name, k), p0, p1, 0.034, 0.030, "iron", M=M)
    return {"center": (cx, cy, z0), "apex": tuple(apex)}


def build_round_shield(b, name, center, r=0.36, yaw_deg=0.0, tilt_deg=0.0,
                       face_mat="team", rim_mat="team_trim", boss_mat="gold", wood_mat="wood_mid",
                       M=None):
    """立盾/挂盾：木底 + 金环 + 蓝面 + 金脐 + 八颗铆钉（局部 +Y 为正面）。"""
    ML = M_at(center, tilt=tilt_deg, yaw=yaw_deg)
    if M is not None:
        ML = M @ ML
    segs = 10
    lcylinder(b, name + "_wood", (0, 0.00, 0), r, 0.085, wood_mat, M=ML, axis="Y", segs=segs)
    lcylinder(b, name + "_rim", (0, 0.045, 0), r * 0.985, 0.045, rim_mat, M=ML, axis="Y", segs=segs)
    lcylinder(b, name + "_face", (0, 0.078, 0), r * 0.80, 0.035, face_mat, M=ML, axis="Y", segs=segs)
    lcylinder(b, name + "_boss", (0, 0.115, 0), r * 0.29, 0.100, boss_mat, M=ML, axis="Y", segs=8)
    for sx in (-1, 1):
        lbox(b, "%s_plank_%d" % (name, sx + 1), (sx * r * 0.34, 0.102, 0.0),
             (0.030, 0.030, r * 1.22), wood_mat, M=ML)
    for k in range(8):
        a = TAU * k / 8 + 0.22
        lcylinder(b, "%s_stud_%d" % (name, k), (r * 0.88 * math.cos(a), 0.105, r * 0.88 * math.sin(a)),
                  0.036, 0.045, boss_mat, M=ML, axis="Y", segs=6)
    return ML


def build_fly_shelter(b, name, cx, cy, w, d, front_h, back_h, base_z, yaw_deg=0.0,
                      overhang=0.34, sag=0.11, wave=0.028, roof_mat="canvas_light",
                      stripe_mat="team", trim_mat="team_trim"):
    """单坡飞布棚：前后四根粗杆撑起，前高后低、下垂带褶，前沿蓝金垂幔，完全敞开。"""
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    hw = w * 0.5 + overhang
    yb, yf = -d * 0.5 - 0.10, d * 0.5 + overhang
    zb = float(base_z)
    zf = zb + float(front_h)
    zbb = zb + float(back_h)
    ys = [yb, yb + (yf - yb) * 0.24, yb + (yf - yb) * 0.50, yb + (yf - yb) * 0.76, yf]
    xs = [-hw, -hw * 0.50, 0.0, hw * 0.50, hw]
    grid = []
    for r, y in enumerate(ys):
        v = (y - yb) / (yf - yb)
        # 前檐高、后檐低，后侧中点略沉
        base_z_row = zbb + (zf - zbb) * v
        row = []
        for c, x in enumerate(xs):
            u = (x + hw) / (2 * hw)  # 0..1
            z = base_z_row
            # 布面横向波浪 + 纵向垂度 + 局部褶皱
            z -= sag * (math.sin(math.pi * u) ** 1.15) * (0.55 + 0.45 * v)
            z -= wave * (v ** 1.4) * (0.55 + 0.45 * math.sin(2.6 * math.pi * u + 0.4))
            z += 0.030 * math.sin(2.2 * math.pi * u + 0.7) * (1 - v) * 0.4
            yy = y + 0.035 * math.sin(2.1 * math.pi * u + 0.5) * v
            row.append(Vector((x, yy, z)))
        grid.append(row)
    nr = grid_shell(b, name + "_roof", grid, 0.050, roof_mat, hint=(0, 0, 1), M=M, bottom_mat="canvas_dark")
    # 四条边卷边
    edges = ([(0, c) for c in range(5)], [(4, c) for c in range(5)],
             [(r, 0) for r in range(5)], [(r, 4) for r in range(5)])
    for ei, ed in enumerate(edges):
        pts = [grid[r][c] + nr[r][c] * 0.010 for r, c in ed]
        grid_strip(b, "%s_hem_%d" % (name, ei), pts, [nr[r][c] for r, c in ed],
                   "canvas_flax", 0.060, 0.040, M=M)
    # 三条纵向拼缝（深色帆布压条）
    for c in (1, 2, 3):
        pts = [grid[r][c] + nr[r][c] * 0.016 for r in range(5)]
        grid_strip(b, "%s_seam_%d" % (name, c), pts, [nr[r][c] for r in range(5)],
                   "canvas_dark", 0.034, 0.032, M=M)
    # 前沿蓝金垂幔（前檐正面），略短于大帐
    p_f = [grid[4][c] for c in (0, 4)]
    zt = (p_f[0].z + p_f[1].z) * 0.5 + 0.030
    scallop_valance(b, name + "_valance", -hw + 0.04, hw - 0.04, zt, 0.25, yf + 0.025, yf + 0.070,
                    mat=stripe_mat, trim=trim_mat, tabs=5, M=M, emblem=False)
    # 立杆（四角）+ 石础 + 顶横杆
    pole_top = {}
    for sx, tag in ((-1, "l"), (1, "r")):
        for sy, st in ((-1, "b"), (1, "f")):
            px = sx * (w * 0.5 - 0.02)
            py = sy * (d * 0.5 - 0.02)
            top = (zbb if st == "b" else zf) - 0.02
            lcylinder(b, "%s_pole_%s%s" % (name, tag, st), (px, py, zb + (top - zb) * 0.5), 0.072, top - zb,
                      "wood_dark", M=M, axis="Z", segs=6)
            lcylinder(b, "%s_polefoot_%s%s" % (name, tag, st), (px, py, zb + 0.045), 0.17, 0.10,
                      "stone_mid", M=M, axis="Z", segs=8)
            pole_top[tag + st] = (px, py, top)
            diamond(b, "%s_polecap_%s%s" % (name, tag, st), (px, py, top + 0.06), (0.13, 0.13, 0.15), "gold", M=M)
    # 前后横杆（深木色）
    lbeam(b, name + "_beam_f", (-w * 0.5 - 0.10, d * 0.5 - 0.02, zf - 0.07),
          (w * 0.5 + 0.10, d * 0.5 - 0.02, zf - 0.07), 0.11, 0.11, "wood_dark", M=M)
    lbeam(b, name + "_beam_b", (-w * 0.5 - 0.10, -d * 0.5 + 0.02, zbb - 0.07),
          (w * 0.5 + 0.10, -d * 0.5 + 0.02, zbb - 0.07), 0.11, 0.11, "wood_dark", M=M)
    # 斜撑（前杆内侧）
    for sx, tag in ((-1, "l"), (1, "r")):
        p0 = (sx * (w * 0.5 - 0.02), d * 0.5 - 0.02, zf - 0.55)
        p1 = (sx * (w * 0.5 - 0.52), d * 0.5 - 0.02, zf - 0.11)
        lbeam(b, "%s_brace_f_%s" % (name, tag), p0, p1, 0.075, 0.070, "wood_mid", M=M)
    # 拉绳 / 地钉
    for tag, (px, py, top) in (("lf", pole_top["lf"]), ("rf", pole_top["rf"]), ("lb", pole_top["lb"]), ("rb", pole_top["rb"])):
        dx = 1 if px > 0 else -1
        dy = 1 if py > 0 else -1
        st = (px + dx * 0.85, py + dy * 0.65, zb + 0.11)
        _guy_rope(b, "%s_guy_%s" % (name, tag), (px, py, top + 0.04), st, M=M)
        _tent_stake(b, "%s_stake_%s" % (name, tag), (st[0], st[1], zb), (st[0] + dx * 0.07, st[1] + dy * 0.04, zb + 0.28), M=M)
    return {"M": M, "zf": zf, "zbb": zbb, "hw": hw, "yf": yf}


def build_spear(b, name, p0, p1, shaft_mat="wood_warm", shaft_r=0.036, head_len=0.34,
                head_w=0.14, tip_mat="iron", band_mat="gold", M=None):
    """民兵长矛：六边木杆 + 金箍 + 扁叶形铁矛头。"""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    if L < 0.2:
        return
    t = d.normalized()
    tip_base = p1 - t * head_len
    cyl_between(b, name + "_shaft", tuple(p0), tuple(tip_base + t * 0.03), shaft_r, shaft_mat, n=6, M=M)
    # 金箍
    cyl_between(b, name + "_band", tuple(tip_base - t * 0.085), tuple(tip_base + t * 0.025), shaft_r * 1.38, band_mat, n=6, M=M)
    # 矛头：四边双锥扁叶
    t2, side, up = _basis_along(p0, p1)
    # side/up 是横向；让宽面沿 side，薄面沿 up
    r0 = [tuple(tip_base + side * (head_w * 0.30 * math.cos(math.pi / 4 + TAU * k / 4)) + up * (head_w * 0.16 * math.sin(math.pi / 4 + TAU * k / 4))) for k in range(4)]
    rm = [tuple(tip_base + t * (head_len * 0.30) + side * (head_w * 0.52 * math.cos(TAU * k / 4)) + up * (head_w * 0.17 * math.sin(TAU * k / 4))) for k in range(4)]
    rt = [tuple(p1 - t * 0.015 + side * (0.016 * math.cos(TAU * k / 4)) + up * (0.012 * math.sin(TAU * k / 4))) for k in range(4)]
    loft(b, name + "_head", [r0, rm, rt], tip_mat, M=M, caps=True)


def build_spear_rack(b, name, cx, cy, base_z, yaw_deg=0.0, width=1.45, n_spears=5,
                     lean_deg=12.0, height=2.55, M=None, shields=True):
    """民兵枪架：两根 A 字木脚 + 上下横档 + 斜靠长矛（蓝金小旗）+ 两面圆盾。"""
    Mloc = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    if M is not None:
        Mloc = M @ Mloc
    zb = float(base_z)
    hw = width * 0.5
    # 两侧 A 字脚
    for sx in (-1, 1):
        x = sx * hw
        for sy in (-1, 1):
            lbeam(b, "%s_leg_%d_%d" % (name, sx + 1, sy + 1),
                  (x, sy * 0.34, zb), (x, sy * 0.06, zb + 1.48), 0.085, 0.085, "wood_dark", M=Mloc)
        lbox(b, "%s_foot_%d" % (name, sx + 1), (x, 0, zb + 0.10), (0.13, 0.86, 0.11), "wood_dark", M=Mloc)
    # 横档（上、下）
    lbox(b, name + "_rail_top", (0, 0, zb + 1.40), (width + 0.24, 0.095, 0.105), "wood_warm", M=Mloc, bevel=0.018)
    lbox(b, name + "_rail_low", (0, 0, zb + 0.47), (width + 0.10, 0.085, 0.090), "wood_warm", M=Mloc, bevel=0.015)
    # 长矛：底部靠在后横档，杆身斜靠上横档，顶部略向前/侧散开
    for k in range(n_spears):
        u = (k / float(max(1, n_spears - 1)) - 0.5)
        x = u * width * 0.84
        butt = (x + 0.07 * math.sin(k * 1.9), -0.20, zb + 0.02)
        tip = (x + 0.10 * u + 0.05 * math.sin(k * 1.3), 0.13 + 0.05 * math.cos(k * 1.7), zb + height + 0.12 * ((k % 3) - 1))
        build_spear(b, "%s_spear_%d" % (name, k), butt, tip, M=Mloc)
        # 矛头下小蓝燕尾
        if k in (1, 3, 4):
            p = Vector(butt).lerp(Vector(tip), 0.86)
            build_pennant(b, "%s_spear_flag_%d" % (name, k), tuple(p), 0.36, 0.17,
                          mat="team" if k != 3 else "team_trim", trim="team_trim",
                          M=Mloc, dir_vec=(1.0 if k != 4 else -1.0, -0.2, 0.0), droop=0.08, thick=0.036)
    # 两面圆盾靠在枪架前
    if shields:
        build_round_shield(b, name + "_shield_l", (-hw - 0.30, 0.10, zb + 0.46), r=0.36, yaw_deg=-24, tilt_deg=-18, M=Mloc)
        build_round_shield(b, name + "_shield_r", (hw + 0.26, 0.06, zb + 0.43), r=0.33, yaw_deg=22, tilt_deg=-20, M=Mloc)
    return Mloc


def build_handcart(b, name, cx, cy, base_z, yaw_deg=0.0, loaded=True, M=None):
    """低模双轮板车：八边木轮 + 铁箍 + 辐条 + 车板 + 车把 + 货物。"""
    Mloc = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    if M is not None:
        Mloc = M @ Mloc
    zb = float(base_z)
    # 车板略前倾，两根车把着地
    bed_z = zb + 0.76
    bed_len, bed_w = 1.55, 0.98
    bed_tilt = D(-7.0)
    lbox(b, name + "_bed", (0.0, -0.10, bed_z), (bed_w, bed_len, 0.09), "wood_warm", M=Mloc,
         rot=(bed_tilt, 0, 0), bevel=0.02)
    # 车板边框 / 板缝压条
    for sx in (-1, 1):
        lbox(b, "%s_bed_side_%d" % (name, sx + 1), (sx * (bed_w * 0.5 - 0.035), -0.10, bed_z + 0.10),
             (0.075, bed_len + 0.04, 0.14), "wood_dark", M=Mloc, rot=(bed_tilt, 0, 0), bevel=0.015)
    lbox(b, name + "_bed_rear", (0.0, -0.10 - bed_len * 0.5 + 0.035, bed_z + 0.125),
         (bed_w + 0.03, 0.075, 0.19), "wood_dark", M=Mloc, rot=(bed_tilt, 0, 0), bevel=0.015)
    lbox(b, name + "_bed_front", (0.0, -0.10 + bed_len * 0.5 - 0.02, bed_z + 0.055),
         (bed_w + 0.03, 0.075, 0.105), "wood_dark", M=Mloc, rot=(bed_tilt, 0, 0), bevel=0.015)
    # 两根车把（从车板前端伸向 +Y 着地）
    for sx in (-1, 1):
        p0 = (sx * 0.36, -0.10 + bed_len * 0.5 - 0.16, bed_z + 0.11)
        p1 = (sx * 0.43, -0.10 + bed_len * 0.5 + 0.88, zb + 0.11)
        lbeam(b, "%s_shaft_%d" % (name, sx + 1), p0, p1, 0.085, 0.080, "wood_dark", M=Mloc, bevel=0.012)
    # 横握把
    cyl_between(b, name + "_grip", (-0.44, -0.10 + bed_len * 0.5 + 0.86, zb + 0.12),
                (0.44, -0.10 + bed_len * 0.5 + 0.86, zb + 0.12), 0.055, "wood_warm", n=6, M=Mloc)
    # 车轴
    axle_y = -0.20
    cyl_between(b, name + "_axle", (-0.63, axle_y, zb + 0.44), (0.63, axle_y, zb + 0.44), 0.070, "wood_dark", n=6, M=Mloc)
    # 两只八边轮：外木圈 + 铁箍 + 内毂 + 8 辐条
    for sx in (-1, 1):
        wx = sx * 0.60
        wc = Vector((wx, axle_y, zb + 0.47))
        r_w = 0.47
        # 外轮圈（用 8 边短圆柱，轴沿 X）
        lcylinder(b, "%s_wheel_rim_%d" % (name, sx + 1), tuple(wc), r_w, 0.105, "wood_dark", M=Mloc, axis="X", segs=8)
        lcylinder(b, "%s_wheel_tire_%d" % (name, sx + 1), (wx + sx * 0.010, axle_y, zb + 0.47), r_w * 0.99, 0.045,
                  "iron", M=Mloc, axis="X", segs=8)
        lcylinder(b, "%s_wheel_dish_%d" % (name, sx + 1), (wx - sx * 0.035, axle_y, zb + 0.47), r_w * 0.74, 0.04,
                  "wood_mid", M=Mloc, axis="X", segs=8)
        lcylinder(b, "%s_wheel_hub_%d" % (name, sx + 1), (wx + sx * 0.030, axle_y, zb + 0.47), 0.135, 0.15,
                  "wood_warm", M=Mloc, axis="X", segs=8)
        lcylinder(b, "%s_wheel_hubcap_%d" % (name, sx + 1), (wx + sx * 0.115, axle_y, zb + 0.47), 0.066, 0.055,
                  "iron", M=Mloc, axis="X", segs=6)
        # 八根辐条（细木条，从毂到圈）
        for k in range(8):
            a = TAU * k / 8 + 0.2
            p0 = (wx + sx * 0.072, axle_y + 0.06 * math.cos(a), zb + 0.47 + 0.06 * math.sin(a))
            p1 = (wx + sx * 0.072, axle_y + r_w * 0.68 * math.cos(a), zb + 0.47 + r_w * 0.68 * math.sin(a))
            lbeam(b, "%s_wheel_spoke_%d_%d" % (name, sx + 1, k), p0, p1, 0.050, 0.040, "wood_warm", M=Mloc)
    # 车上的草料/麻袋/木箱（低配版，只在 loaded 时）
    if loaded:
        lbox(b, name + "_load_hay", (0.0, -0.14, bed_z + 0.35), (0.92, 1.05, 0.48), "straw", M=Mloc,
             rot=(bed_tilt, 0, D(-3)), bevel=0.035)
        lbox(b, name + "_load_rope", (0.0, -0.14, bed_z + 0.35), (0.96, 0.09, 0.50), "leather", M=Mloc,
             rot=(bed_tilt, 0, D(-3)))
        build_sack(b, name + "_load_sack", (-0.10, -0.34, bed_z + 0.55), s=0.45, rot_z=18, mat="canvas_flax", M=Mloc)
        lbox(b, name + "_load_cloth", (0.38, 0.34, bed_z + 0.28), (0.32, 0.50, 0.24), "team", M=Mloc,
             rot=(bed_tilt, 0, D(6)), bevel=0.03)
    return {"M": Mloc, "bed_z": bed_z}
