# -*- coding: utf-8 -*-
"""wi_art05_parts.py —— ART_05 联盟建筑（哨塔/伐木场/农场/铁匠铺/城镇大厅/驻军堡/兵营）
低模手工构件库。只使用既有色卡与 ArchBuilder 的平直低模基元 + 选择性倒角；
0 曲面细分。所有坐标：Z 向上、正面 +Y、单位米、地面 z=0。
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from mathutils import Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wi_building_parts as BP  # noqa: E402
import wi_art03_parts as AP  # noqa: E402

D = math.radians
TAU = math.tau


# ---------------------------------------------------------------------------
# 基本体块
# ---------------------------------------------------------------------------

def bx(b, name, x0, x1, y0, y1, z0, z1, mat, bevel=0.0, seg=1):
    """由边界给定的轴对齐盒。"""
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    if z1 < z0:
        z0, z1 = z1, z0
    return b.boxz(name, (x0 + x1) * 0.5, (y0 + y1) * 0.5, z0, z1,
                  x1 - x0, y1 - y0, mat, bevel=bevel, seg=seg)


def cbox(b, name, cx, cy, cz, w, d, h, mat, bevel=0.0, rot=None, seg=1):
    return b.box(name, (cx, cy, cz), (w, d, h), mat, rot=rot, bevel=bevel, seg=seg)


def beam(b, name, p0, p1, w, t, mat, up="Z", bevel=0.0, seg=1):
    return b.beam(name, p0, p1, w, t, mat, up=up, bevel=bevel, seg=seg)


def ground_slab(b, name, pts_xy, top_z, thick, mat="earth"):
    """地面薄层：只生成顶面 + 四周侧壁（无隐藏底面，减少无效面/面积）。pts_xy 逆时针或顺时针均可。"""
    P = [(float(x), float(y)) for x, y in pts_xy]
    n = len(P)
    area2 = sum(P[i][0] * P[(i + 1) % n][1] - P[(i + 1) % n][0] * P[i][1] for i in range(n))
    if area2 < 0:
        P.reverse()
    top = [(x, y, top_z) for x, y in P]
    bot = [(x, y, top_z - thick) for x, y in P]
    verts = top + bot
    faces = [tuple(range(n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, n + i, n + j, j))
    return AP.mesh(b, name, verts, faces, mat, recalc=False)


def frustum_box(b, name, cx, cy, z0, z1, w0, d0, w1, d1, mat, bevel=0.0, seg=1):
    """四棱台/收分方体（烟罩、收口）：下口 w0×d0 @z0，上口 w1×d1 @z1。"""
    hw0, hd0, hw1, hd1 = w0 * 0.5, d0 * 0.5, w1 * 0.5, d1 * 0.5
    verts = [(cx - hw0, cy - hd0, z0), (cx + hw0, cy - hd0, z0), (cx + hw0, cy + hd0, z0), (cx - hw0, cy + hd0, z0),
             (cx - hw1, cy - hd1, z1), (cx + hw1, cy - hd1, z1), (cx + hw1, cy + hd1, z1), (cx - hw1, cy + hd1, z1)]
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return AP.mesh(b, name, verts, faces, mat, recalc=True, bevel=bevel, seg=seg)


def arch_ring_y(b, name, cx, span, z_spring, rise, ring, y0, y1, mat, n=4, bevel=0.012):
    """正立面拱券环（XZ 平面，沿 Y 拉伸 y0→y1）：n 块楔形拱石。"""
    hw = span * 0.5
    for k in range(n):
        t0, t1 = math.pi * k / n, math.pi * (k + 1) / n
        def P(t, rr, rz):
            return (cx + rr * math.cos(t), z_spring + rz * math.sin(t))
        a0, a1 = P(t0, hw, rise), P(t1, hw, rise)
        b0, b1 = P(t0, hw + ring, rise + ring), P(t1, hw + ring, rise + ring)
        poly_y(b, "%s_%d" % (name, k), [a0, a1, b1, b0], y0, y1, mat, bevel=bevel, seg=1)


def window_x(b, name, x_face, cy, cz, w, h, side=1, frame_mat="limestone", glass_mat="glass", mullion=True):
    """侧立面（法线 ±X）窗：石台/过梁/边框 + 玻璃 + 竖梃。side=+1 朝 +X。"""
    xa, xb = (x_face - 0.02, x_face + 0.025) if side > 0 else (x_face - 0.025, x_face + 0.02)
    xf = x_face + side * 0.03
    y0, y1, z0, z1 = cy - w * 0.5, cy + w * 0.5, cz - h * 0.5, cz + h * 0.5
    bx(b, name + "_glass", xa, xb, y0, y1, z0, z1, glass_mat)
    def _slab(nm, ya, yb_, za, zb_, proud, t=0.10, mat=frame_mat, bevel=0.016):
        if side > 0:
            bx(b, nm, xf - 0.02, xf - 0.02 + t + proud, ya, yb_, za, zb_, mat, bevel=bevel)
        else:
            bx(b, nm, xf + 0.02 - t - proud, xf + 0.02, ya, yb_, za, zb_, mat, bevel=bevel)
    _slab(name + "_sill", y0 - 0.10, y1 + 0.10, z0 - 0.12, z0, 0.04)
    _slab(name + "_lintel", y0 - 0.12, y1 + 0.12, z1, z1 + 0.16, 0.05)
    _slab(name + "_jamb_a", y0 - 0.10, y0, z0, z1, 0.02)
    _slab(name + "_jamb_b", y1, y1 + 0.10, z0, z1, 0.02)
    if mullion:
        _slab(name + "_mull", cy - 0.035, cy + 0.035, z0, z1, 0.0, t=0.06)
        _slab(name + "_transom", y0, y1, cz - 0.03, cz + 0.03, 0.0, t=0.055)


def slab(b, name, pts, thick, mat, bevel=0.0, seg=1):
    """给定顶面多边形（任意平面，自动把法线翻到 +Z），向下加厚 thick 的板。"""
    P = [Vector(p) for p in pts]
    n = (P[1] - P[0]).cross(P[2] - P[0])
    if n.length < 1e-9:
        return None
    n.normalize()
    if n.z < 0:
        P = list(reversed(P))
        n = -n
    k = len(P)
    top = [tuple(p) for p in P]
    bot = [tuple(p - n * thick) for p in P]
    verts = top + bot
    faces = [tuple(range(k)), tuple(reversed(range(k, 2 * k)))]
    for i in range(k):
        j = (i + 1) % k
        faces.append((i, j, k + j, k + i))
    return AP.mesh(b, name, verts, faces, mat, bevel=bevel, seg=seg)


def poly_y(b, name, pts_xz, y0, y1, mat, bevel=0.0, seg=1):
    """XZ 平面多边形沿 Y 拉伸（y0→y1）。"""
    prof = [(x, z) for (x, z) in pts_xz]
    # AP.thick_poly 以 (x,z) 轮廓建，y0..y1
    return AP.thick_poly(b, name, prof, y0, y1, mat, bevel=bevel, seg=seg)


def poly_x(b, name, pts_yz, x0, x1, mat, bevel=0.0, seg=1):
    """YZ 平面多边形沿 X 拉伸（x0→x1）。"""
    prof = [(y, z) for (y, z) in pts_yz]
    # b.extrude 的 axis='X' 对应 (y,z) 平面
    return b.extrude(name, prof, "X", abs(x1 - x0), (0.0, 0.0), mat,
                     offset=(x0 + x1) * 0.5, bevel=bevel, seg=seg)


# ---------------------------------------------------------------------------
# 屋面
# ---------------------------------------------------------------------------

def gable_x(b, name, x0, x1, y_front, y_back, ridge_y, z_eave, z_ridge,
            thick=0.18, mat="roof", ridge_mat="roof_edge", over=0.28,
            eave_x_over=0.22, ridge=True, bevel=0.018):
    """屋脊沿 X 的双坡屋面（正面 +Y 出檐 over）。"""
    xa, xb = x0 - eave_x_over, x1 + eave_x_over
    yf, yb = y_front + over, y_back - over
    a = slab(b, name + "_front", [(xa, yf, z_eave), (xb, yf, z_eave),
                                   (xb, ridge_y, z_ridge), (xa, ridge_y, z_ridge)],
             thick, mat, bevel=bevel)
    c = slab(b, name + "_back", [(xb, yb, z_eave), (xa, yb, z_eave),
                                  (xa, ridge_y, z_ridge), (xb, ridge_y, z_ridge)],
             thick, mat, bevel=bevel)
    if ridge:
        b.beam(name + "_ridge", (xa - 0.04, ridge_y, z_ridge + 0.035),
               (xb + 0.04, ridge_y, z_ridge + 0.035), 0.26, 0.15, ridge_mat, up="Z",
               bevel=0.016)
    return a, c


def gable_y(b, name, y0, y1, x_left, x_right, ridge_x, z_eave, z_ridge,
            thick=0.18, mat="roof", ridge_mat="roof_edge", over=0.26,
            ridge=True, bevel=0.018):
    """屋脊沿 Y 的双坡屋面（X 两侧出檐 over）。"""
    xl, xr = x_left - over, x_right + over
    ya, yb = y0 - 0.18, y1 + 0.18
    slab(b, name + "_l", [(xl, ya, z_eave), (ridge_x, ya, z_ridge),
                          (ridge_x, yb, z_ridge), (xl, yb, z_eave)],
         thick, mat, bevel=bevel)
    slab(b, name + "_r", [(xr, ya, z_eave), (xr, yb, z_eave),
                          (ridge_x, yb, z_ridge), (ridge_x, ya, z_ridge)],
         thick, mat, bevel=bevel)
    if ridge:
        b.beam(name + "_ridge", (ridge_x, ya - 0.04, z_ridge + 0.035),
               (ridge_x, yb + 0.04, z_ridge + 0.035), 0.26, 0.15, ridge_mat, up="Z",
               bevel=0.016)


def hip_roof(b, name, x0, x1, y0, y1, z_eave, z_ridge, ridge_half,
             axis="X", over=0.26, thick=0.18, mat="roof", ridge_mat="roof_edge",
             ridge=True, bevel=0.018):
    """四坡（庑殿）屋面：axis='X' 时正脊沿 X。"""
    xa, xb, ya, yb = x0 - over, x1 + over, y0 - over, y1 + over
    if axis == "X":
        cx, cy = (xa + xb) * 0.5, (ya + yb) * 0.5
        rh = min(ridge_half, (xb - xa) * 0.5 - 0.02)
        r0, r1 = (cx - rh, cy, z_ridge), (cx + rh, cy, z_ridge)
        # 前后坡（梯形）
        slab(b, name + "_front", [(xa, yb, z_eave), (xb, yb, z_eave), r1, r0], thick, mat, bevel=bevel)
        slab(b, name + "_back", [(xb, ya, z_eave), (xa, ya, z_eave), r0, r1], thick, mat, bevel=bevel)
        # 左右坡（三角）
        slab(b, name + "_left", [(xa, ya, z_eave), (xa, yb, z_eave), r0], thick, mat, bevel=bevel)
        slab(b, name + "_right", [(xb, yb, z_eave), (xb, ya, z_eave), r1], thick, mat, bevel=bevel)
        if ridge:
            b.beam(name + "_ridge", (r0[0] - 0.02, cy, z_ridge + 0.04),
                   (r1[0] + 0.02, cy, z_ridge + 0.04), 0.24, 0.14, ridge_mat, up="Z", bevel=0.014)
    else:
        cx, cy = (xa + xb) * 0.5, (ya + yb) * 0.5
        rh = min(ridge_half, (yb - ya) * 0.5 - 0.02)
        r0, r1 = (cx, cy - rh, z_ridge), (cx, cy + rh, z_ridge)
        slab(b, name + "_left", [(xa, yb, z_eave), (xa, ya, z_eave), r0, r1], thick, mat, bevel=bevel)
        slab(b, name + "_right", [(xb, ya, z_eave), (xb, yb, z_eave), r1, r0], thick, mat, bevel=bevel)
        slab(b, name + "_front", [(xa, yb, z_eave), (xb, yb, z_eave), r1], thick, mat, bevel=bevel)
        slab(b, name + "_back", [(xb, ya, z_eave), (xa, ya, z_eave), r0], thick, mat, bevel=bevel)
        if ridge:
            b.beam(name + "_ridge", (cx, r0[1] - 0.02, z_ridge + 0.04),
                   (cx, r1[1] + 0.02, z_ridge + 0.04), 0.24, 0.14, ridge_mat, up="Z", bevel=0.014)


def mono_roof(b, name, x0, x1, y0, y1, z_front, z_back, thick=0.14, mat="roof",
              over_x=0.24, over_y=0.24, bevel=0.016, edge_mat="roof_edge", edge=True):
    """单坡屋面：y1 为正面（z_front），y0 为背面（z_back）。"""
    xa, xb, ya, yb = x0 - over_x, x1 + over_x, y0 - over_y, y1 + over_y
    slab(b, name, [(xa, ya, z_back), (xb, ya, z_back), (xb, yb, z_front), (xa, yb, z_front)],
         thick, mat, bevel=bevel)
    if edge:
        # 正面封檐板
        b.beam(name + "_fascia", (xa, yb + 0.01, z_front - thick * 0.45),
               (xb, yb + 0.01, z_front - thick * 0.45), 0.055, thick * 1.15, edge_mat, up="Z")


# ---------------------------------------------------------------------------
# 墙、窗、门洞
# ---------------------------------------------------------------------------

def wall_block(b, name, x0, x1, y0, y1, z0, z1, mat, bevel=0.035, plinth=0.0, plinth_mat="stone_mid"):
    """带收分石裙的墙体块。"""
    if plinth > 0:
        bx(b, name + "_plinth", x0 - 0.08, x1 + 0.08, y0 - 0.08, y1 + 0.08, z0, z0 + plinth,
           plinth_mat, bevel=bevel)
        bx(b, name, x0, x1, y0, y1, z0 + plinth - 0.02, z1, mat, bevel=bevel)
    else:
        bx(b, name, x0, x1, y0, y1, z0, z1, mat, bevel=bevel)


def opening_y(b, name, x0, x1, y_face, z0, z1, wall_t=0.30, mat="limestone",
              frame_mat="limestone_mid", header=True, header_mat=None, sill=True):
    """在 +Y 墙面上贴出的石框门/窗洞：外侧石套 + 内缩深色洞。y_face 为墙面。"""
    fw = 0.15
    # 两侧边框
    bx(b, name + "_jamb_l", x0 - fw, x0, y_face - 0.02, y_face + 0.075, z0, z1 + (fw if header else 0), frame_mat, bevel=0.016)
    bx(b, name + "_jamb_r", x1, x1 + fw, y_face - 0.02, y_face + 0.075, z0, z1 + (fw if header else 0), frame_mat, bevel=0.016)
    if header:
        hm = header_mat or frame_mat
        bx(b, name + "_head", x0 - fw - 0.05, x1 + fw + 0.05, y_face - 0.02, y_face + 0.105,
           z1, z1 + 0.20, hm, bevel=0.02)
    if sill:
        bx(b, name + "_sill", x0 - fw - 0.04, x1 + fw + 0.04, y_face - 0.02, y_face + 0.10,
           z0 - 0.10, z0, frame_mat, bevel=0.016)
    # 洞内深色背板（比墙面凹 0.02，避免与墙体共面）
    bx(b, name + "_void", x0, x1, y_face - 0.04, y_face + 0.010, z0, z1, "void")
    return


def window_y(b, name, cx, y_face, cz, w, h, frame_mat="limestone_mid", glass_mat="glass",
             warm=False, mullion=True, shutters=False):
    """正立面窗：石窗台 + 两侧石套 + 石过梁 + 玻璃（可暖）+ 竖梃。"""
    x0, x1 = cx - w * 0.5, cx + w * 0.5
    z0, z1 = cz - h * 0.5, cz + h * 0.5
    bx(b, name + "_glass", x0, x1, y_face - 0.02, y_face + 0.02, z0, z1, glass_mat)
    bx(b, name + "_sill", x0 - 0.10, x1 + 0.10, y_face - 0.02, y_face + 0.105, z0 - 0.12, z0, frame_mat, bevel=0.016)
    bx(b, name + "_lintel", x0 - 0.12, x1 + 0.12, y_face - 0.02, y_face + 0.115, z1, z1 + 0.16, frame_mat, bevel=0.016)
    bx(b, name + "_jamb_l", x0 - 0.10, x0, y_face - 0.02, y_face + 0.070, z0, z1, frame_mat, bevel=0.012)
    bx(b, name + "_jamb_r", x1, x1 + 0.10, y_face - 0.02, y_face + 0.070, z0, z1, frame_mat, bevel=0.012)
    if mullion:
        bx(b, name + "_mull", cx - 0.035, cx + 0.035, y_face + 0.015, y_face + 0.060, z0, z1, frame_mat)
        bx(b, name + "_transom", x0, x1, y_face + 0.015, y_face + 0.055, cz - 0.03, cz + 0.03, frame_mat)
    if shutters:
        for sx in (-1, 1):
            xx0 = x0 - 0.11 if sx < 0 else x1 + 0.09
            bx(b, "%s_shutter_%d" % (name, sx + 1), xx0, xx0 + 0.40, y_face + 0.02, y_face + 0.075,
               z0, z1, "wood_mid", bevel=0.012)
    return


def arch_door_y(b, name, cx, y_face, w, h_rect, rise, frame_mat="limestone_mid",
                door_mat="wood_dark", door_t=0.12, recess=0.35, base_z=0.0,
                glass_mat=None, surround=0.18, keystone="limestone"):
    """正立面拱门：石套（两侧门柱 + 半圆拱券 + 拱顶石）+ 内凹门板/门洞。
    y_face 为墙面，门板退到 y_face - recess。"""
    hw = w * 0.5
    z_spring = base_z + h_rect
    # 石套柱
    for sx in (-1, 1):
        xa = cx + sx * hw
        xb = cx + sx * (hw + surround)
        bx(b, "%s_jamb_%d" % (name, sx + 1), xa, xb, y_face - 0.03, y_face + 0.12,
           base_z, z_spring, frame_mat, bevel=0.022)
    # 半圆拱券环（厚壁）
    segs = 6
    r_in, r_out = hw, hw + surround
    for k in range(segs):
        a0 = math.pi * k / segs
        a1 = math.pi * (k + 1) / segs
        am = (a0 + a1) * 0.5
        # 用四边形截面绕 Y 拉伸成楔块（近似拱券，保留平面）
        p0i = (cx + r_in * math.cos(a0), z_spring + r_in * math.sin(a0))
        p1i = (cx + r_in * math.cos(a1), z_spring + r_in * math.sin(a1))
        p0o = (cx + r_out * math.cos(a0), z_spring + r_out * math.sin(a0))
        p1o = (cx + r_out * math.cos(a1), z_spring + r_out * math.sin(a1))
        poly_y(b, "%s_arch_%d" % (name, k), [p0i, p1i, p1o, p0o],
               y_face - 0.03, y_face + 0.12, frame_mat)
    # 拱顶石
    bx(b, name + "_key", cx - 0.14, cx + 0.14, y_face - 0.03, y_face + 0.17,
       z_spring + r_in - 0.04, z_spring + r_out + 0.20, keystone, bevel=0.02)
    # 拱上三角/半圆墙填充（避免拱内上方露空）：用背板补在墙前
    poly_y(b, name + "_infill", [(cx - hw, z_spring), (cx + hw, z_spring),
                                 (cx + hw * 0.72, z_spring + hw * 0.70), (cx, z_spring + hw),
                                 (cx - hw * 0.72, z_spring + hw * 0.70)],
           y_face - 0.05, y_face - 0.03, "void")
    # 门板（内凹）
    y_d = y_face - recess
    bx(b, name + "_door", cx - hw + 0.06, cx + hw - 0.06, y_d - door_t, y_d, base_z + 0.02, z_spring + hw - 0.06, door_mat)
    # 门楣石 / 门框内沿
    bx(b, name + "_lintel_in", cx - hw, cx + hw, y_face - 0.05, y_face + 0.06, z_spring - 0.06, z_spring + 0.04, frame_mat)
    # 门槛
    bx(b, name + "_threshold", cx - hw - 0.10, cx + hw + 0.10, y_face - recess - 0.06, y_face + 0.22,
       base_z, base_z + 0.13, "limestone", bevel=0.025)
    return y_d


# ---------------------------------------------------------------------------
# 垛口、栏杆、梯子
# ---------------------------------------------------------------------------

def battlements_y(b, name, x0, x1, y, z0, h=0.52, merlon=0.62, gap=0.34, thick=0.26,
                  mat="limestone_mid", cap_mat="limestone", cap=True):
    """沿 X 的城齿（垛口），位于 y 平面。"""
    total = x1 - x0
    pitch = merlon + gap
    n = max(1, int((total + gap) // pitch))
    used = n * merlon + (n - 1) * gap
    start = x0 + (total - used) * 0.5
    for i in range(n):
        xa = start + i * pitch
        xb = xa + merlon
        bx(b, "%s_%d" % (name, i), xa, xb, y - thick * 0.5, y + thick * 0.5, z0, z0 + h, mat, bevel=0.02)
        if cap:
            bx(b, "%s_cap_%d" % (name, i), xa - 0.03, xb + 0.03, y - thick * 0.5 - 0.035,
               y + thick * 0.5 + 0.035, z0 + h, z0 + h + 0.09, cap_mat, bevel=0.016)


def battlements_x(b, name, y0, y1, x, z0, h=0.52, merlon=0.62, gap=0.34, thick=0.26,
                  mat="limestone_mid", cap_mat="limestone", cap=True):
    total = y1 - y0
    pitch = merlon + gap
    n = max(1, int((total + gap) // pitch))
    used = n * merlon + (n - 1) * gap
    start = y0 + (total - used) * 0.5
    for i in range(n):
        ya = start + i * pitch
        yb = ya + merlon
        bx(b, "%s_%d" % (name, i), x - thick * 0.5, x + thick * 0.5, ya, yb, z0, z0 + h, mat, bevel=0.02)
        if cap:
            bx(b, "%s_cap_%d" % (name, i), x - thick * 0.5 - 0.035, x + thick * 0.5 + 0.035,
               ya - 0.03, yb + 0.03, z0 + h, z0 + h + 0.09, cap_mat, bevel=0.016)


def deck_rail_x(b, name, x0, x1, y, z0, h=0.92, mat="wood_mid", rail_mat="wood_warm",
                n_posts=4, post=0.11, thick=0.09, panel_mat=None):
    """沿 X 的木栏板：立柱 + 上下横档 + 可选栏板。"""
    for i in range(n_posts):
        t = i / float(max(1, n_posts - 1))
        x = x0 + (x1 - x0) * t
        bx(b, "%s_post_%d" % (name, i), x - post * 0.5, x + post * 0.5, y - post * 0.5, y + post * 0.5,
           z0, z0 + h + 0.06, mat, bevel=0.012)
    bx(b, name + "_top", x0 - 0.04, x1 + 0.04, y - thick * 0.5, y + thick * 0.5,
       z0 + h - 0.02, z0 + h + 0.07, rail_mat, bevel=0.014)
    bx(b, name + "_mid", x0, x1, y - thick * 0.42, y + thick * 0.42,
       z0 + h * 0.45, z0 + h * 0.45 + 0.08, rail_mat, bevel=0.01)
    if panel_mat:
        bx(b, name + "_panel", x0 + 0.06, x1 - 0.06, y - 0.028, y + 0.028,
           z0 + 0.10, z0 + h * 0.45 - 0.05, panel_mat)


def deck_rail_y(b, name, y0, y1, x, z0, h=0.92, mat="wood_mid", rail_mat="wood_warm",
                n_posts=3, post=0.11, thick=0.09, panel_mat=None):
    for i in range(n_posts):
        t = i / float(max(1, n_posts - 1))
        y = y0 + (y1 - y0) * t
        bx(b, "%s_post_%d" % (name, i), x - post * 0.5, x + post * 0.5, y - post * 0.5, y + post * 0.5,
           z0, z0 + h + 0.06, mat, bevel=0.012)
    bx(b, name + "_top", x - thick * 0.5, x + thick * 0.5, y0 - 0.04, y1 + 0.04,
       z0 + h - 0.02, z0 + h + 0.07, rail_mat, bevel=0.014)
    if panel_mat:
        bx(b, name + "_panel", x - 0.028, x + 0.028, y0 + 0.06, y1 - 0.06,
           z0 + 0.10, z0 + h - 0.08, panel_mat)


def ladder_y(b, name, x, y, z0, z1, width=0.62, rail=0.075, rung=0.055, step=0.33,
             mat="wood_warm", lean=0.0):
    """竖直/略倾的梯子：两轨 + 横档。lean>0 顶部向 -Y 退。"""
    hw = width * 0.5
    for sx in (-1, 1):
        xx = x + sx * hw
        b.beam("%s_rail_%d" % (name, sx + 1), (xx, y, z0), (xx, y - lean, z1),
               rail, rail, mat, up="X", bevel=0.01)
    n = max(2, int((z1 - z0) / step))
    for i in range(1, n + 1):
        z = z0 + (z1 - z0) * i / float(n + 0.4)
        yy = y - lean * (z - z0) / max(1e-6, (z1 - z0))
        b.beam("%s_rung_%d" % (name, i), (x - hw, yy + 0.005, z), (x + hw, yy + 0.005, z),
               rung, rung * 0.72, "wood_mid", up="Z")


def ladder_x(b, name, x, y, z0, z1, width=0.62, rail=0.075, rung=0.055, step=0.33,
             mat="wood_warm", lean=0.0):
    hw = width * 0.5
    for sx in (-1, 1):
        yy = y + sx * hw
        b.beam("%s_rail_%d" % (name, sx + 1), (x, yy, z0), (x - lean, yy, z1),
               rail, rail, mat, up="Y", bevel=0.01)
    n = max(2, int((z1 - z0) / step))
    for i in range(1, n + 1):
        z = z0 + (z1 - z0) * i / float(n + 0.4)
        xx = x - lean * (z - z0) / max(1e-6, (z1 - z0))
        b.beam("%s_rung_%d" % (name, i), (xx + 0.005, y - hw, z), (xx + 0.005, y + hw, z),
               rung, rung * 0.72, "wood_mid", up="Z")


# ---------------------------------------------------------------------------
# 道具：盾 / 头盔 / 铁砧 / 谷捆 / 窑火
# ---------------------------------------------------------------------------

def heater_shield(b, name, cx, y, cz, w=0.72, h=0.92, face="team", rim="wood_dark",
                  boss="iron", thick=0.085, emblem="chevron", rim_over=0.075):
    """正面朝 +Y 的鸢形/骑士团盾：木板底 + 描边 + 彩漆面 + 铁脐 + 可选金人字纹。"""
    hw = w * 0.5
    prof = [(-hw, h * 0.42), (hw, h * 0.42), (hw, h * 0.04), (hw * 0.80, -h * 0.24),
            (0.0, -h * 0.50), (-hw * 0.80, -h * 0.24), (-hw, h * 0.04)]
    P = [(cx + u, cz + v) for u, v in prof]
    # 木底（略大）
    B = [(cx + u * (1 + rim_over * 1.5 / hw), cz + v * (1 + rim_over / (h * 0.5))) for u, v in prof]
    poly_y(b, name + "_board", B, y - thick * 0.5, y + thick * 0.5, rim, bevel=0.0)
    poly_y(b, name + "_face", P, y + thick * 0.5, y + thick * 0.5 + 0.035, face)
    # 铁脐
    b.disc(name + "_boss", (cx, y + thick * 0.5 + 0.052, cz + h * 0.08), w * 0.17, 0.07, 8, boss)
    if emblem == "chevron":
        ys = y + thick * 0.5 + 0.060
        for sx in (-1, 1):
            p0 = Vector((cx + sx * hw * 0.70, ys, cz - h * 0.04))
            p1 = Vector((cx, ys, cz + h * 0.28))
            d = p1 - p0
            ang = math.atan2(d.z, d.x)
            cbox(b, "%s_chev_%d" % (name, sx + 1), *((p0 + p1) * 0.5), d.length, 0.035, h * 0.145,
                 "team_trim", rot=(0, -ang, 0))
    elif emblem == "bar":
        ys = y + thick * 0.5 + 0.060
        bx(b, name + "_bar", cx - hw * 0.66, cx + hw * 0.66, ys - 0.018, ys + 0.018,
           cz + h * 0.10, cz + h * 0.24, "team_trim")
        bx(b, name + "_bar2", cx - hw * 0.18, cx + hw * 0.18, ys - 0.018, ys + 0.018,
           cz - h * 0.20, cz + h * 0.28, "team_trim")
    return


def round_shield_face(b, name, cx, y, cz, r=0.38, face="team", rim="wood_dark",
                      boss="iron", trim="team_trim", thick=0.09):
    """正面朝 +Y 的圆盾：木背 + 金环 + 蓝面 + 铁脐 + 四钉。"""
    b.disc(name + "_wood", (cx, y, cz), r, thick, 10, rim)
    b.disc(name + "_ring", (cx, y + thick * 0.5 + 0.020, cz), r * 0.98, 0.04, 10, trim)
    b.disc(name + "_face", (cx, y + thick * 0.5 + 0.042, cz), r * 0.80, 0.035, 10, face)
    b.disc(name + "_boss", (cx, y + thick * 0.5 + 0.072, cz), r * 0.26, 0.09, 8, boss)
    for k in range(4):
        a = TAU * k / 4 + 0.4
        b.disc("%s_stud_%d" % (name, k), (cx + r * 0.62 * math.cos(a), y + thick * 0.5 + 0.056,
                                          cz + r * 0.62 * math.sin(a)), 0.035, 0.035, 6, boss)


def helmet(b, name, cx, y, z0, s=1.0, mat="iron", dark="stone_mid", trim=None, facing="Y"):
    """低模步兵盔：八边盔顶 + 宽檐 + 护颈 + 鼻梁条（正面朝 +Y）。"""
    cx, y, z0, s = float(cx), float(y), float(z0), float(s)
    # 八边环形盔体
    rings = []
    prof = [(0.30, 0.0), (0.31, 0.16), (0.27, 0.36), (0.17, 0.52), (0.06, 0.60)]
    for rr, zz in prof:
        ring = []
        for i in range(8):
            a = TAU * i / 8 + TAU / 16
            ring.append((cx + rr * s * math.cos(a), y + rr * s * math.sin(a), z0 + zz * s))
        rings.append(ring)
    AP.loft(b, name + "_dome", rings, mat, caps=True)
    # 盔檐
    b.lathe(name + "_brim", [(0.31 * s, z0 + 0.06 * s, cx, y), (0.40 * s, z0 + 0.015 * s, cx, y),
                             (0.40 * s, z0 - 0.02 * s, cx, y), (0.30 * s, z0 + 0.0 * s, cx, y)],
            8, dark, phase=TAU / 16)
    # 鼻梁护条
    bx(b, name + "_nasal", cx - 0.035 * s, cx + 0.035 * s, y + 0.29 * s, y + 0.355 * s,
       z0 - 0.06 * s, z0 + 0.26 * s, dark)
    # 后颈护片
    bx(b, name + "_neck", cx - 0.22 * s, cx + 0.22 * s, y - 0.38 * s, y - 0.27 * s,
       z0 - 0.10 * s, z0 + 0.10 * s, dark)
    if trim:
        bx(b, name + "_crest", cx - 0.045 * s, cx + 0.045 * s, y - 0.22 * s, y + 0.22 * s,
           z0 + 0.585 * s, z0 + 0.66 * s, trim)


def anvil(b, name, cx, cy, z0, s=1.0, body="iron", face="stone_light"):
    """铁砧：木墩顶面上的铁砧。z0 为砧底。正面 +Y。"""
    cx, cy, s = float(cx), float(cy), float(s)
    # 砧座（下宽上窄）
    bx(b, name + "_base", cx - 0.22 * s, cx + 0.22 * s, cy - 0.26 * s, cy + 0.26 * s,
       z0, z0 + 0.16 * s, body, bevel=0.022)
    bx(b, name + "_waist", cx - 0.14 * s, cx + 0.14 * s, cy - 0.20 * s, cy + 0.20 * s,
       z0 + 0.16 * s, z0 + 0.34 * s, body)
    # 砧身（顶面宽，带砧角朝 +X 伸出）
    bx(b, name + "_body", cx - 0.34 * s, cx + 0.34 * s, cy - 0.20 * s, cy + 0.20 * s,
       z0 + 0.34 * s, z0 + 0.52 * s, body, bevel=0.022)
    bx(b, name + "_face", cx - 0.32 * s, cx + 0.32 * s, cy - 0.18 * s, cy + 0.18 * s,
       z0 + 0.52 * s, z0 + 0.565 * s, face, bevel=0.012)
    # 砧角（向 +X 收尖）
    b.taper(name + "_horn", (cx + 0.34 * s, cy, z0 + 0.46 * s), (cx + 0.80 * s, cy, z0 + 0.47 * s),
            0.36 * s, 0.07 * s, 0.25 * s, 0.07 * s, body, up="Z", bevel=0.0)
    # 砧跟（-X 小方台）
    bx(b, name + "_heel", cx - 0.50 * s, cx - 0.34 * s, cy - 0.15 * s, cy + 0.15 * s,
       z0 + 0.38 * s, z0 + 0.54 * s, body, bevel=0.018)
    return z0 + 0.565 * s


def stump(b, name, cx, cy, z0, r=0.42, h=0.62, segs=9, mat="wood_dark"):
    b.lathe(name, [(r * 1.04, z0, cx, cy), (r, z0 + h * 0.55, cx, cy),
                   (r * 0.94, z0 + h, cx, cy)], segs, mat)
    b.disc(name + "_top", (cx, cy, z0 + h + 0.008), r * 0.80, 0.02, segs, "wood_warm")
    return z0 + h + 0.02


def sheaf(b, name, cx, cy, z0, h=0.95, r=0.24, mat="straw", tie="leather", lean=(0.0, 0.0)):
    """麦捆：中段束腰、上下散开的八边束，顶部露穗。"""
    lx, ly = lean
    rings = []
    prof = [(0.78, 0.0), (1.0, 0.22), (0.56, 0.50), (0.78, 0.78), (0.92, 1.0)]
    for f, rr in prof:
        off_x = lx * f * h
        off_y = ly * f * h
        ring = []
        for i in range(8):
            a = TAU * i / 8 + 0.33
            ring.append((cx + off_x + r * rr * math.cos(a), cy + off_y + r * rr * math.sin(a), z0 + h * f))
        rings.append(ring)
    AP.loft(b, name + "_body", rings, mat, caps=True)
    # 束带
    b.lathe(name + "_tie", [(r * 0.63, z0 + h * 0.45, cx + lx * h * 0.46, cy + ly * h * 0.46),
                            (r * 0.66, z0 + h * 0.55, cx + lx * h * 0.52, cy + ly * h * 0.52)],
            8, tie, phase=0.33)
    # 顶穗小簇
    for k, (ox, oy, hh) in enumerate(((0.10, 0.02, 0.26), (-0.08, 0.08, 0.22), (0.0, -0.10, 0.24))):
        cbox(b, "%s_head_%d" % (name, k), cx + lx * h + ox, cy + ly * h + oy, z0 + h + hh * 0.25,
             0.11, 0.11, hh, "canvas", rot=(0.25 * (k - 1), 0.2 * (k - 1), 0.5 * k))


def grain_mass(b, name, x0, x1, y0, y1, z0, h=1.12, rows=5, axis="Y",
               body="straw", head="canvas", pale="sand", seed=0.0, furrow="earth_dark"):
    """一块成熟麦田：按行排列的厚实麦丛（大斜面体 + 参差穗头），远景成块、近景有穗。
    axis='Y'：垄沿 Y 方向（从玩法镜头看是纵向条带）；axis='X'：垄沿 X。"""
    if axis == "Y":
        row_w = (x1 - x0) / rows
        for r in range(rows):
            xa = x0 + r * row_w
            xb = xa + row_w
            cx = (xa + xb) * 0.5
            hh = h * (0.93 + 0.07 * math.sin(r * 1.7 + seed))
            # 垄体：六边截面长垄（两侧收肩），成片连续的金色体量
            prof = [(y0, z0 + 0.02), (y1, z0 + 0.02), (y1 - 0.06, z0 + hh * 0.58),
                    (y1 - 0.22, z0 + hh), (y0 + 0.22, z0 + hh), (y0 + 0.06, z0 + hh * 0.58)]
            poly_x(b, "%s_row_%d" % (name, r), prof, xa + 0.035, xb - 0.035, body)
            # 垄顶受光面（金色）
            slab(b, "%s_top_%d" % (name, r),
                 [(xa + 0.04, y0 + 0.20, z0 + hh + 0.035), (xb - 0.04, y0 + 0.20, z0 + hh + 0.035),
                  (xb - 0.04, y1 - 0.20, z0 + hh + 0.035), (xa + 0.04, y1 - 0.20, z0 + hh + 0.035)],
                 0.07, head)
            # 垄上稀疏大穗簇（低矮、相互搭接，不做成独立柱子）
            n = max(4, int((y1 - y0) / 0.46))
            for k in range(n):
                fy = y0 + 0.30 + (y1 - y0 - 0.60) * (k + 0.5) / n
                fx = cx + 0.12 * math.sin(k * 2.1 + r * 1.3 + seed)
                cbox(b, "%s_tuft_%d_%d" % (name, r, k), fx, fy, z0 + hh + 0.070,
                     row_w * 0.62, 0.44 + 0.06 * math.sin(k * 1.9 + r), 0.17 + 0.05 * math.cos(k * 1.3 + r),
                     (head if (k + r) % 2 else pale),
                     rot=(0.09 * math.sin(k + r), 0.07 * math.cos(k * 1.3), 0.14 * math.sin(k * 0.7)))
        return
    row_w = (y1 - y0) / rows
    for r in range(rows):
        ya = y0 + r * row_w
        yb = ya + row_w
        cy = (ya + yb) * 0.5
        hh = h * (0.90 + 0.10 * math.sin(r * 1.7 + seed))
        prof = [(x0, z0 + 0.02), (x1, z0 + 0.02), (x1 - 0.10, z0 + hh), (x0 + 0.10, z0 + hh)]
        poly_y(b, "%s_row_%d" % (name, r), prof, ya + 0.05, yb - 0.05, body)
        slab(b, "%s_top_%d" % (name, r),
             [(x0 + 0.10, ya + 0.05, z0 + hh), (x1 - 0.10, ya + 0.05, z0 + hh),
              (x1 - 0.10, yb - 0.05, z0 + hh), (x0 + 0.10, yb - 0.05, z0 + hh)],
             0.06, pale)
        n = max(3, int((x1 - x0) / 0.62))
        for k in range(n):
            fx = x0 + 0.28 + (x1 - x0 - 0.56) * (k + 0.5) / n
            fy = cy + 0.20 * math.sin(k * 2.1 + r * 1.3 + seed)
            fh = hh + 0.16 + 0.10 * math.sin(k * 1.7 + r * 0.9)
            cbox(b, "%s_head_%d_%d" % (name, r, k), fx, fy, z0 + fh * 0.5,
                 row_w * 0.62, row_w * 0.50, fh, head if (k + r) % 2 == 0 else body,
                 rot=(0.06 * math.sin(k + r), 0.08 * math.cos(k * 1.3), 0.12 * math.sin(k * 0.7)))
            cbox(b, "%s_tip_%d_%d" % (name, r, k), fx + 0.04 * math.sin(k + r),
                 fy + 0.04 * math.cos(k * 1.3), z0 + fh + 0.08,
                 row_w * 0.34, row_w * 0.30, 0.22, pale,
                 rot=(0.10, -0.10, 0.3 * k))


def stubble_patch(b, name, x0, x1, y0, y1, z0=0.06, rows=5, mat="sand", stub="straw", seed=0.0):
    """收割后的麦茬地：低矮条带 + 稀疏粗茬。"""
    bx(b, name + "_bed", x0, x1, y0, y1, z0 - 0.03, z0, mat)
    row_w = (y1 - y0) / rows
    for r in range(rows):
        cy = y0 + (r + 0.5) * row_w
        n = max(3, int((x1 - x0) / 0.42))
        for k in range(n):
            fx = x0 + 0.22 + (x1 - x0 - 0.44) * (k + 0.5) / n
            if (k * 7 + r * 3 + int(seed)) % 4 == 0:
                continue
            cbox(b, "%s_stub_%d_%d" % (name, r, k), fx, cy, z0 + 0.085,
                 0.12, 0.12, 0.17, stub, rot=(0.08 * math.sin(k + r), 0.10 * math.cos(k * 1.4), 0.3 * k))


def ember_bed(b, name, x0, x1, y0, y1, z0, coals=7, mat_hot="ember", mat_mid="flame_in"):
    """炉床余烬：深煤底 + 块状炭火 + 高温炭心。"""
    bx(b, name + "_ash", x0 - 0.06, x1 + 0.06, y0 - 0.06, y1 + 0.06, z0, z0 + 0.06, "ash")
    bx(b, name + "_coal", x0, x1, y0, y1, z0 + 0.06, z0 + 0.14, "coal")
    w, d = x1 - x0, y1 - y0
    for k in range(coals):
        fx = x0 + w * (0.12 + 0.76 * ((k * 0.37) % 1.0))
        fy = y0 + d * (0.14 + 0.72 * ((k * 0.61 + 0.23) % 1.0))
        sz = 0.16 + 0.08 * math.sin(k * 2.3)
        cbox(b, "%s_ember_%d" % (name, k), fx, fy, z0 + 0.17 + 0.03 * (k % 2),
             sz, sz * 0.85, 0.13, mat_mid if k % 3 == 0 else mat_hot,
             rot=(0.2 * math.sin(k), 0.18 * math.cos(k * 1.4), 0.4 * k))
    # 高温芯
    cbox(b, name + "_core", (x0 + x1) * 0.5, (y0 + y1) * 0.5, z0 + 0.20, w * 0.38, d * 0.36, 0.14, "flame_in")


# ---------------------------------------------------------------------------
# 屋顶装饰：屋面压条 / 檐口
# ---------------------------------------------------------------------------

def fascia_x(b, name, x0, x1, y, z, t=0.10, h=0.20, mat="roof_edge"):
    bx(b, name, x0, x1, y - t * 0.5, y + t * 0.5, z - h * 0.5, z + h * 0.5, mat, bevel=0.012)


def fascia_y(b, name, x, y0, y1, z, t=0.10, h=0.20, mat="roof_edge"):
    bx(b, name, x - t * 0.5, x + t * 0.5, y0, y1, z - h * 0.5, z + h * 0.5, mat, bevel=0.012)
