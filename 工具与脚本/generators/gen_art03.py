# -*- coding: utf-8 -*-
"""gen_art03.py —— WAR_ISLAND ART_03 三座联盟建筑重制（骑士营 / 民兵营 / 礼拜堂）。

低模手工面直接建模：0 曲面细分、选择性局部倒角、全平面着色、显式 NORMAL 导出。
所有几何均由共享构件库（wi_building_parts + wi_art03_parts）组合，源码可复现。
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "工具与脚本" / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import wi_building_parts as BP  # noqa: E402
import wi_art03_parts as AP  # noqa: E402

D = math.radians
TAU = math.tau


# ===========================================================================
# 0. 场地与辅助
# ===========================================================================

def ground_poly(b, name, pts_xy, z, mat):
    pts = [(float(x), float(y)) for x, y in pts_xy]
    a2 = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
             for i in range(len(pts)))
    if a2 < 0:
        pts.reverse()
    verts = [(x, y, z) for x, y in pts]
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), verts, [tuple(range(len(verts)))],
                            b.m(mat), recalc=False)
    return b.add(ob, name)


def ground_disc(b, name, cx, cy, r, z, mat, segs=12, phase=0.0):
    pts = [(cx + r * math.cos(phase + TAU * i / segs), cy + r * math.sin(phase + TAU * i / segs))
           for i in range(segs)]
    return ground_poly(b, name, pts, z, mat)


def axle_disc(b, name, center, axis, r, depth, mat, segs=8, M=None, phase=0.0):
    """任意轴短柱（滑轮 / 轴帽），用于非竖直轴小件。"""
    c, ax = Vector(center), Vector(axis).normalized()
    ref = Vector((0, 0, 1)) if abs(ax.z) < 0.90 else Vector((1, 0, 0))
    u = ax.cross(ref).normalized()
    v = ax.cross(u).normalized()
    rings = []
    for s in (-1, 1):
        rings.append([tuple(c + ax * (depth * 0.5 * s) + u * (r * math.cos(phase + TAU * k / segs)) +
                            v * (r * math.sin(phase + TAU * k / segs))) for k in range(segs)])
    return AP.loft(b, name, rings, mat, M=M, caps=True)


def sag_rope(b, name, p0, p1, sag=0.28, mat="leather", thick=0.028, segs=4, M=None):
    """两段/多段下坠绳（缰绳 / 拴马绳）。"""
    p0, p1 = Vector(p0), Vector(p1)
    pts = []
    for k in range(segs + 1):
        t = k / float(segs)
        p = p0.lerp(p1, t)
        p.z -= sag * math.sin(math.pi * t)
        pts.append(p)
    for k in range(segs):
        AP.lbeam(b, "%s_%d" % (name, k), tuple(pts[k]), tuple(pts[k + 1]), thick, thick, mat, M=M, up="Z")


def face_box_y(b, name, x, y, zc, w, h, thick, mat, bevel=0.0):
    return AP.lbox(b, name, (x, y, zc), (w, thick, h), mat, bevel=bevel)


def face_box_x(b, name, x, y, zc, w_y, h, thick, mat, bevel=0.0):
    return AP.lbox(b, name, (x, y, zc), (thick, w_y, h), mat, bevel=bevel)


def brace_yz_face(b, name, x, y0, z0, y1, z1, thick, width, mat, y_face=None):
    """朝 +X 墙面内的斜撑（YZ 平面）。"""
    cy, cz = (y0 + y1) * 0.5, (z0 + z1) * 0.5
    L = math.hypot(y1 - y0, z1 - z0)
    ang = math.atan2(z1 - z0, y1 - y0)
    return AP.lbox(b, name, (x, cy, cz), (thick, L, width), mat, rot=(ang, 0, 0))


def brace_xz_face(b, name, x0, z0, x1, z1, y, thick, width, mat):
    """朝 +Y 墙面内的斜撑（XZ 平面）。"""
    cx, cz = (x0 + x1) * 0.5, (z0 + z1) * 0.5
    L = math.hypot(x1 - x0, z1 - z0)
    ang = -math.atan2(z1 - z0, x1 - x0)
    return AP.lbox(b, name, (cx, y, cz), (L, thick, width), mat, rot=(0, ang, 0))


def stable_gate(b, name, x, yc, z0, w, h, paint_frac=0.50, paint="team", trim="team_trim",
                panel="wood_warm", wood="wood_dark", gate_mat=None, straps=True):
    """马厩半高门 / 低喂料栏门：木框 + 蓝漆板 + 金压边 + 铁带 + 门扣。"""
    # 主板
    AP.lbox(b, name + "_board", (x, yc, z0 + h * 0.5), (0.11, w, h), panel, bevel=0.022)
    # 蓝漆面（朝 +X 的正面）
    if paint_frac >= 0.98:
        pz0, pz1 = z0 + 0.10, z0 + h - 0.11
    else:
        pz0 = z0 + h * (1.0 - paint_frac) + 0.03
        pz1 = z0 + h - 0.10
    ph = max(0.12, pz1 - pz0)
    AP.lbox(b, name + "_paint", (x + 0.062, yc, (pz0 + pz1) * 0.5), (0.035, w - 0.18, ph), paint)
    # 金边（蓝板四边压条，只做正面）
    xf = x + 0.084
    AP.lbox(b, name + "_paint_top", (xf, yc, pz1 + 0.022), (0.030, w - 0.14, 0.045), trim)
    AP.lbox(b, name + "_paint_bot", (xf, yc, pz0 - 0.022), (0.030, w - 0.14, 0.045), trim)
    for sy in (-1, 1):
        AP.lbox(b, "%s_paint_side_%d" % (name, sy + 1), (xf, yc + sy * (w * 0.5 - 0.083), (pz0 + pz1) * 0.5),
                (0.030, 0.045, ph), trim)
    # 上下木横档 + 顶金压条
    AP.lbox(b, name + "_toprail", (x + 0.012, yc, z0 + h - 0.065), (0.17, w + 0.08, 0.13), wood, bevel=0.020)
    AP.lbox(b, name + "_toptrim", (x + 0.02, yc, z0 + h + 0.030), (0.075, w + 0.04, 0.060), trim, bevel=0.012)
    AP.lbox(b, name + "_botrail", (x + 0.012, yc, z0 + 0.065), (0.165, w + 0.06, 0.12), wood, bevel=0.018)
    # 两道竖压条（避开金边，做旧木色）
    for sy in (-0.27, 0.27):
        AP.lbox(b, "%s_batten_%d" % (name, 0 if sy < 0 else 1), (xf + 0.004, yc + sy * w, (pz0 + pz1) * 0.5),
                (0.030, 0.060, ph + 0.02), wood)
    if straps:
        for k, zf in enumerate((0.28, 0.74)):
            zz = z0 + h * zf
            AP.lbox(b, "%s_strap_%d" % (name, k), (x + 0.112, yc, zz), (0.028, w * 0.78, 0.060), "iron")
        # 金门扣
        AP.lbox(b, name + "_latch", (x + 0.128, yc + w * 0.31, z0 + h * 0.62), (0.050, 0.12, 0.085), "gold", bevel=0.012)
    return x


def stable_post_and_lantern(b, name, x, y, z_top, out_dir=1.0, size=0.20, h=0.27):
    """铁臂挂灯：墙面/柱上伸出一小段铁臂 + 小灯笼。"""
    p0 = (x, y, z_top)
    p1 = (x, y + out_dir * 0.42, z_top)
    AP.lbeam(b, name + "_arm", p0, p1, 0.075, 0.075, "iron", up="Z")
    AP.lbeam(b, name + "_hang", (x, y + out_dir * 0.36, z_top), (x, y + out_dir * 0.36, z_top - 0.14),
             0.045, 0.045, "iron", up="Z")
    BP.build_lantern(b, name + "_lamp", x, y + out_dir * 0.36, z_top - 0.42, size=size, h=h)


# ===========================================================================
# 1. 骑士营 —— L 形马厩 + 十字山墙门楼 + 八角草料塔 + 三匹马
# ===========================================================================

def stable_gate_y(b, name, xc, y, z0, w, h, paint_frac=0.50, paint="team", trim="team_trim",
                  panel="wood_warm", wood="wood_dark", straps=True):
    """朝 +Y 的马厩半高门 / 喂料矮门：木框 + 蓝漆板 + 金压边 + 铁带 + 门扣。"""
    AP.lbox(b, name + "_board", (xc, y, z0 + h * 0.5), (w, 0.11, h), panel, bevel=0.022)
    if paint_frac >= 0.98:
        pz0, pz1 = z0 + 0.09, z0 + h - 0.10
    else:
        pz0 = z0 + h * (1.0 - paint_frac) + 0.03
        pz1 = z0 + h - 0.10
    ph = max(0.12, pz1 - pz0)
    AP.lbox(b, name + "_paint", (xc, y + 0.062, (pz0 + pz1) * 0.5), (w - 0.18, 0.035, ph), paint)
    yf = y + 0.084
    AP.lbox(b, name + "_paint_top", (xc, yf, pz1 + 0.022), (w - 0.14, 0.030, 0.045), trim)
    AP.lbox(b, name + "_paint_bot", (xc, yf, pz0 - 0.022), (w - 0.14, 0.030, 0.045), trim)
    for sx in (-1, 1):
        AP.lbox(b, "%s_paint_side_%d" % (name, sx + 1), (xc + sx * (w * 0.5 - 0.083), yf, (pz0 + pz1) * 0.5),
                (0.045, 0.030, ph), trim)
    AP.lbox(b, name + "_toprail", (xc, y + 0.012, z0 + h - 0.065), (w + 0.08, 0.17, 0.13), wood, bevel=0.020)
    AP.lbox(b, name + "_toptrim", (xc, y + 0.020, z0 + h + 0.030), (w + 0.04, 0.075, 0.060), trim, bevel=0.012)
    AP.lbox(b, name + "_botrail", (xc, y + 0.012, z0 + 0.065), (w + 0.06, 0.165, 0.12), wood, bevel=0.018)
    for sx in (-0.27, 0.27):
        AP.lbox(b, "%s_batten_%d" % (name, 0 if sx < 0 else 1), (xc + sx * w, yf + 0.004, (pz0 + pz1) * 0.5),
                (0.060, 0.030, ph + 0.02), wood)
    if straps:
        for k, zf in enumerate((0.28, 0.74)):
            AP.lbox(b, "%s_strap_%d" % (name, k), (xc, y + 0.112, z0 + h * zf), (w * 0.78, 0.028, 0.060), "iron")
        AP.lbox(b, name + "_latch", (xc + w * 0.31, y + 0.128, z0 + h * 0.62), (0.12, 0.050, 0.085), "gold", bevel=0.012)
    return y


def gable_yz(b, name, x, y0, y1, y_ridge, z_eave, z_ridge, thick, mat):
    """沿 X 法线的山墙三角厚片（局部 YZ 平面），用于横向屋面的两端封口。"""
    h = thick * 0.5
    tri = [(y0, z_eave - 0.04), (y_ridge, z_ridge - 0.05), (y1, z_eave - 0.04)]
    verts = [(x - h, y, z) for y, z in tri] + [(x + h, y, z) for y, z in tri]
    faces = [(0, 2, 1), (3, 4, 5), (0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5)]
    return AP.mesh(b, name, verts, faces, mat, recalc=True)


def build_knight_stables():
    b = BP.ArchBuilder("骑士营", "KS")
    TOP = BP.build_grounded_courtyard(
        b, -7.60, 7.60, -6.10, 6.10, top=0.22, thick=0.22, earth_inset=0.26,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # =====================================================================
    # A. 地面：前院铺石 + 草垫 + 入口石径（殿门居中偏右，马厩开间正对镜头）
    # =====================================================================
    CXC = -3.18
    CX0, CX1 = CXC - 1.56, CXC + 1.56
    CY_WALL = -1.28
    SX0, SX1 = -1.62, 4.06
    SY_BACK, SY_FRONT = -5.34, -2.52
    SY_RIDGE = -3.92
    ZE = TOP + 3.10
    ZR = TOP + 5.62
    TX, TY = 5.55, -3.86

    ground_poly(b, "yard_cobble", [
        (-4.95, -0.92), (-5.08, 0.82), (-4.55, 2.15), (-4.02, 3.42), (-3.10, 3.10), (-2.45, 3.30),
        (-2.10, 4.55), (-1.18, 5.10), (0.22, 5.28), (1.85, 5.30), (3.30, 4.92), (4.12, 3.92),
        (4.12, 2.34), (3.92, 0.95), (3.28, -0.35), (2.12, -1.16), (0.88, -1.22), (-0.42, -1.28),
        (-1.62, -1.36), (-2.75, -1.48), (-3.88, -1.28)], TOP + 0.011, "paving")
    # 前院中心沙土过渡（不规则、低对比）
    ground_poly(b, "yard_sand_center", [(-0.10, 4.82), (1.52, 5.36), (2.36, 4.30), (1.22, 4.02),
                                        (0.28, 4.20)], TOP + 0.016, "earth")
    ground_poly(b, "yard_sand_left", [(-2.05, 4.88), (-1.30, 4.42), (-0.62, 3.62), (-0.92, 2.88),
                                      (-1.70, 3.18), (-2.35, 3.95)], TOP + 0.015, "earth")
    # 殿门两侧与门前铺石（略深一档，形成礼仪前庭）
    ground_poly(b, "portal_apron", [(-4.88, -0.80), (-4.85, 0.42), (-4.15, 1.02), (-3.18, 0.82),
                                    (-2.15, 1.04), (-1.48, 0.40), (-1.45, -0.78), (-2.03, -1.12),
                                    (-3.18, -1.32), (-4.28, -1.10)], TOP + 0.017, "paving")
    # 马厩开间地面：深土 + 草垫（与建筑对齐）
    ground_poly(b, "stable_floor", [(SX0 + 0.16, SY_BACK + 0.18), (SX1 - 0.06, SY_BACK + 0.18),
                                    (SX1 - 0.06, SY_FRONT + 0.08), (SX0 + 0.16, SY_FRONT + 0.08)],
                TOP + 0.014, "earth_dark")
    ground_poly(b, "straw_bay_chestnut", [(-1.44, -2.82), (-0.82, -2.96), (-0.10, -2.80), (-0.02, -3.60),
                                          (-0.42, -4.55), (-1.10, -4.50), (-1.44, -3.72)], TOP + 0.024, "straw")
    ground_poly(b, "straw_bay_grey", [(0.38, -2.78), (1.20, -2.64), (1.96, -2.82), (2.04, -3.72),
                                      (1.80, -4.64), (1.06, -4.72), (0.42, -4.05)], TOP + 0.024, "straw")
    ground_poly(b, "straw_bay_tack", [(2.30, -2.82), (3.04, -2.74), (3.86, -2.88), (3.90, -3.88),
                                      (3.60, -4.56), (2.84, -4.62), (2.34, -3.80)], TOP + 0.023, "straw")
    # 槽边 / 草垛 / 院中马附近碎草
    ground_poly(b, "yard_straw_trough", [(-6.28, -0.95), (-5.08, -1.15), (-4.68, 0.15), (-4.88, 1.72),
                                         (-5.68, 2.05), (-6.24, 1.05)], TOP + 0.018, "straw")
    ground_poly(b, "yard_straw_tower", [(4.12, -1.42), (5.02, -1.82), (6.12, -1.22), (6.25, -0.38),
                                        (5.42, 0.02), (4.44, -0.32)], TOP + 0.017, "straw")
    ground_poly(b, "yard_earth_horse", [(0.98, 0.52), (2.34, 0.38), (3.20, 0.92), (3.02, 1.95),
                                        (1.88, 2.40), (0.95, 1.74)], TOP + 0.017, "earth_dark")
    ground_poly(b, "yard_dust_path", [(-3.05, 5.18), (-1.95, 5.10), (-1.72, 3.15), (-2.02, 1.48),
                                      (-2.95, 1.42), (-2.72, 3.12), (-2.88, 4.30)], TOP + 0.014, "earth")
    # 入口石径：从两座门柱之间弯向十字殿门石阶
    slabs = [
        (-2.98, 5.30, 0.92, 0.60, 4), (-2.90, 4.52, 0.94, 0.60, -4), (-3.20, 3.74, 0.94, 0.60, 3),
        (-3.04, 2.96, 0.94, 0.60, -5), (-3.28, 2.18, 0.94, 0.60, 4), (-3.12, 1.42, 0.96, 0.60, -3),
        (-3.22, 0.64, 1.08, 0.62, 2), (-3.18, -0.04, 1.56, 0.64, 0),
    ]
    for k, (px, py, ww, dd, rz) in enumerate(slabs):
        b.boxz("path_slab_%d" % k, px, py, TOP + 0.001, TOP + 0.050, ww, dd, "paving" if k % 2 else "sand",
               rot=(0, 0, D(rz)), bevel=0.025)
    # 排水浅沟（院心左缘）
    b.boxz("yard_drain", -1.42, 1.35, TOP + 0.001, TOP + 0.035, 2.20, 0.17, "stone_dark", rot=(0, 0, D(76)))

    # =====================================================================
    # B. 马厩主开间（三开间，正面朝 +Y，屋脊沿 X）
    # =====================================================================
    SCX = (SX0 + SX1) * 0.5
    SW = SX1 - SX0
    # 后墙（毛石基 + 暖灰石墙）
    b.boxz("sr_back_plinth", SCX, SY_BACK + 0.17, TOP, TOP + 0.80, SW + 0.10, 0.38, "limestone_mid", bevel=0.030)
    b.boxz("sr_back_wall", SCX, SY_BACK + 0.15, TOP + 0.78, ZE, SW, 0.28, "limestone", bevel=0.025)
    # 后墙内露明木柱 / 腰枋（隔间感）
    for k, xx in enumerate((SX0 + 0.18, 0.273, 2.167, SX1 - 0.12)):
        AP.lbox(b, "sr_back_post_%d" % k, (xx, SY_BACK + 0.305, (TOP + 0.80 + ZE) * 0.5),
                (0.16, 0.08, ZE - TOP - 0.82), "wood_dark")
    AP.lbox(b, "sr_back_rail", (SCX, SY_BACK + 0.300, TOP + 2.30), (SW - 0.10, 0.10, 0.16), "wood_dark")
    # 两端山墙
    for sx, xx in ((-1, SX0 + 0.14), (1, SX1 - 0.14)):
        yc_e = (SY_BACK + SY_FRONT) * 0.5
        b.boxz("sr_end_plinth_%d" % (sx + 1), xx, yc_e, TOP, TOP + 0.80, 0.36, SY_FRONT - SY_BACK + 0.06,
               "limestone_mid", bevel=0.030)
        b.boxz("sr_end_wall_%d" % (sx + 1), xx, yc_e, TOP + 0.78, ZE, 0.28, SY_FRONT - SY_BACK, "limestone", bevel=0.025)
        gable_yz(b, "sr_end_gable_%d" % (sx + 1), xx, SY_BACK + 0.02, SY_FRONT - 0.02, SY_RIDGE, ZE - 0.03, ZR, 0.26, "plaster")

    # 屋面（脊沿 X，前坡朝院心）
    b.roof_gable_x("sr_roof", SX0 - 0.30, SX1 + 0.24, SY_FRONT + 0.32, SY_BACK - 0.42, SY_RIDGE, ZE - 0.02, ZR,
                   0.20, "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("sr_ridge_cap", (SX0 - 0.36, SY_RIDGE, ZR + 0.040), (SX1 + 0.30, SY_RIDGE, ZR + 0.040),
                 w=0.30, t=0.18, mat="roof_edge", bevel=0.022)
    # 蓝釉瓦面立缝压条（前后坡各 5 道，深石板色，给大面积屋瓦读出手工层次）
    for k, xx in enumerate((-1.46, -0.24, 1.02, 2.32, 3.72)):
        AP.lbeam(b, "sr_roof_rib_%d_f" % k, (xx, SY_RIDGE + 0.015, ZR + 0.030),
                 (xx, SY_FRONT + 0.305, ZE - 0.005), 0.060, 0.050, "roof_edge", up="Z")
        AP.lbeam(b, "sr_roof_rib_%d_b" % k, (xx, SY_RIDGE - 0.015, ZR + 0.030),
                 (xx, SY_BACK - 0.405, ZE - 0.005), 0.060, 0.050, "roof_edge", up="Z")
    AP.lbeam(b, "sr_eave_f", (SX0 - 0.30, SY_FRONT + 0.31, ZE - 0.10), (SX1 + 0.24, SY_FRONT + 0.31, ZE - 0.10),
             0.13, 0.22, "roof_edge", up="Z")
    AP.lbeam(b, "sr_eave_b", (SX0 - 0.30, SY_BACK - 0.41, ZE - 0.10), (SX1 + 0.24, SY_BACK - 0.41, ZE - 0.10),
             0.13, 0.22, "roof_edge", up="Z")
    for sx, xe in ((-1, SX0 - 0.28), (1, SX1 + 0.22)):
        for sy, ye in ((-1, SY_FRONT + 0.30), (1, SY_BACK - 0.40)):
            AP.lbeam(b, "sr_barge_%d_%d" % (sx + 1, sy + 1), (xe, SY_RIDGE, ZR + 0.02), (xe, ye, ZE - 0.02),
                     0.12, 0.19, "wood_dark", up="Z")
    # 前檐外露椽尾 + 顶枋
    AP.lbox(b, "sr_top_plate", (SCX, SY_FRONT - 0.03, ZE - 0.11), (SW + 0.10, 0.22, 0.22), "wood_dark", bevel=0.018)
    for k, xx in enumerate((-1.40, -0.74, -0.08, 0.58, 1.24, 1.90, 2.56, 3.22, 3.86)):
        AP.lbeam(b, "sr_rafter_%d" % k, (xx, SY_FRONT - 0.14, ZE - 0.16), (xx, SY_FRONT + 0.28, ZE - 0.24),
                 0.11, 0.13, "wood_dark", up="Z")
    # 廊柱 + 石础 + 额枋 + 斜撑（正面四柱三开间）
    POST_X = (-1.54, 0.273, 2.167, 3.98)
    PY = SY_FRONT + 0.08
    for k, xx in enumerate(POST_X):
        b.boxz("sr_post_base_%d" % k, xx, PY, TOP, TOP + 0.46, 0.39, 0.39, "limestone_mid", bevel=0.028)
        b.boxz("sr_post_cap_%d" % k, xx, PY, TOP + 0.44, TOP + 0.54, 0.32, 0.32, "limestone", bevel=0.02)
        b.boxz("sr_post_%d" % k, xx, PY, TOP + 0.52, ZE - 0.22, 0.23, 0.23, "wood_dark", bevel=0.020)
    AP.lbox(b, "sr_header", (SCX, PY, ZE - 0.17), (SW + 0.08, 0.25, 0.26), "wood_dark", bevel=0.020)
    for k, xx in enumerate(POST_X):
        dirs = []
        if k > 0:
            dirs.append(-1)
        if k < len(POST_X) - 1:
            dirs.append(1)
        for di, sgn in enumerate(dirs):
            x0 = xx + sgn * 0.14
            x1 = xx + sgn * 0.72
            brace_xz_face(b, "sr_knee_%d_%d" % (k, di), x0, ZE - 0.86, x1, ZE - 0.30, PY + 0.02,
                          0.085, 0.105, "wood_dark")
    # 门槛石
    b.boxz("sr_threshold", SCX, SY_FRONT - 0.06, TOP, TOP + 0.085, SW - 0.12, 0.28, "limestone_mid", bevel=0.02)

    # 两道隔栏（高 1.50）
    for pi, px in enumerate((0.273, 2.167)):
        y0, y1 = SY_BACK + 0.28, SY_FRONT - 0.20
        AP.lbox(b, "stall_part_%d" % pi, (px, (y0 + y1) * 0.5, TOP + 0.76), (0.125, y1 - y0, 1.50), "wood_mid", bevel=0.020)
        AP.lbox(b, "stall_part_top_%d" % pi, (px, (y0 + y1) * 0.5, TOP + 1.56), (0.21, y1 - y0 + 0.12, 0.135), "wood_dark", bevel=0.020)
        AP.lbox(b, "stall_part_post_%d" % pi, (px, SY_FRONT - 0.24, TOP + 0.86), (0.19, 0.19, 1.72), "wood_dark", bevel=0.020)
        brace_xz_face(b, "stall_part_brace_%d" % pi, px + 0.10 * (1 if pi == 0 else -1), SY_FRONT - 0.24, TOP + 2.12,
                      px + 0.56 * (1 if pi == 0 else -1), SY_FRONT - 0.24, TOP + 1.62, 0.0, 0.0, "wood_dark") if False else None
        # 隔栏面朝院心面的横压条
        AP.lbox(b, "stall_batten_a_%d" % pi, (px + 0.070, (y0 + y1) * 0.5, TOP + 0.42), (0.04, y1 - y0 - 0.08, 0.11), "wood_dark")
        AP.lbox(b, "stall_batten_b_%d" % pi, (px + 0.070, (y0 + y1) * 0.5, TOP + 1.12), (0.04, y1 - y0 - 0.08, 0.11), "wood_dark")

    # 开间 2（中，灰马）：全开，无门扇；开间 1（右，栗马）：低喂料门 + 槽架；开间 3（左，草料）：蓝漆半高门
    stable_gate_y(b, "gate_chestnut", -0.673, SY_FRONT + 0.055, TOP, 1.68, 0.42, paint_frac=1.0)
    stable_gate_y(b, "gate_tack", 3.113, SY_FRONT + 0.055, TOP, 1.62, 1.34, paint_frac=0.48)

    # 栗马的低栏门草槽（横跨栏门，槽底略高于栏门顶）
    MX, MY, MZ = -0.673, -2.36, TOP + 0.42
    b.boxz("manger_bottom", MX, MY, MZ, MZ + 0.075, 1.44, 0.66, "wood_mid", bevel=0.015)
    for sx in (-1, 1):
        b.boxz("manger_side_%d" % (sx + 1), MX + sx * 0.69, MY, MZ, MZ + 0.25, 0.085, 0.70, "wood_dark", bevel=0.015)
    b.boxz("manger_back", MX, MY - 0.32, MZ, MZ + 0.26, 1.46, 0.085, "wood_dark", bevel=0.015)
    b.boxz("manger_front", MX, MY + 0.32, MZ, MZ + 0.185, 1.48, 0.095, "wood_dark", bevel=0.018)
    for k, sx in enumerate((-1, 1)):
        AP.lbox(b, "manger_bracket_%d" % k, (MX + sx * 0.46, MY + 0.06, MZ - 0.09), (0.07, 0.54, 0.08), "iron")
    # 干草两团 + 草茎（草面与马嘴同高，马头与耳朵完整露出）
    AP.lbox(b, "manger_hay_a", (MX - 0.28, MY + 0.02, MZ + 0.145), (0.70, 0.44, 0.20), "straw", rot=(0, 0, D(3)), bevel=0.032)
    AP.lbox(b, "manger_hay_b", (MX + 0.34, MY - 0.02, MZ + 0.140), (0.62, 0.42, 0.19), "straw", rot=(0, 0, D(-4)), bevel=0.032)
    for k, (ox, oy, oz, len_, rz) in enumerate(((-0.30, 0.05, 0.09, 0.32, 18), (0.26, 0.12, 0.08, 0.30, -24),
                                                (0.02, 0.20, 0.05, 0.36, 7), (-0.05, -0.14, 0.10, 0.28, -40))):
        AP.lbox(b, "manger_wisp_%d" % k, (MX + ox, MY + oy, MZ + 0.185 + oz * 0.4), (len_, 0.035, 0.035), "straw",
                rot=(D(8), 0.0, D(rz)))

    # 草料开间内：干草捆 + 蓝毯 + 皮鞍 + 草叉（门上方可见）
    AP.build_hay_bale(b, "bay3_hay_a", (3.02, -3.96, TOP + 0.31), size=(0.84, 0.60, 0.50), rot_z=-4)
    AP.build_hay_bale(b, "bay3_hay_b", (3.20, -4.08, TOP + 0.81), size=(0.80, 0.58, 0.46), rot_z=6)
    AP.build_hay_bale(b, "bay3_hay_c", (3.56, -4.30, TOP + 0.31), size=(0.78, 0.56, 0.50), rot_z=84)
    AP.lbox(b, "bay3_blanket", (3.06, -4.00, TOP + 1.075), (0.72, 0.50, 0.045), "team", rot=(0, 0, D(5)), bevel=0.015)
    AP.lbox(b, "bay3_saddle", (3.08, -4.04, TOP + 1.150), (0.30, 0.44, 0.105), "leather", rot=(0, 0, D(5)), bevel=0.035)
    AP.cyl_between(b, "bay3_pitchfork_shaft", (2.44, -4.42, TOP + 0.03), (2.34, -2.86, TOP + 1.96), 0.034, "wood_warm", n=6)
    for k, ox in enumerate((-0.10, 0.0, 0.10)):
        AP.cyl_between(b, "bay3_pitchfork_tine_%d" % k, (2.34 + ox * 0.2, -2.86, TOP + 1.94),
                       (2.32 + ox, -2.82, TOP + 2.30), 0.022, "iron", n=5)
    # 开间角落草捆 / 木桶
    AP.build_hay_bale(b, "bay_chestnut_hay", (-1.28, -4.72, TOP + 0.29), size=(0.52, 0.62, 0.46), rot_z=3)
    AP.build_bucket(b, "bay_grey_bucket", (2.02, -4.70, TOP + 0.02), r=0.17, h=0.27, mat="wood_mid")
    AP.build_hay_bale(b, "bay_grey_hay", (0.42, -4.74, TOP + 0.29), size=(0.46, 0.58, 0.44), rot_z=-2)

    # ---------------- 两匹主力马：都在真实马位里 ----------------
    # 中间开间：米灰战马披鞍，面向院心站在开敞马位里（头略探出门线）
    AP.build_cavalry_horse(b, "horse_stall_grey", (1.22, -3.96, TOP + 0.02), 0.0, scale=0.94,
                           coat="horse_coat", dark="horse_dark", pose="stand", kit="full",
                           socks="front", blaze=True)
    # 右侧开间：栗马探首在低栏门的草槽里进食
    AP.build_cavalry_horse(b, "horse_stall_chestnut", (-0.673, -4.08, TOP + 0.02), 0.0, scale=0.90,
                           coat="horse_chestnut", dark="horse_dark", pose="feed", kit="blanket",
                           socks="hind", blaze=True)

    # 后墙挂灯（两盏，暖光把马匹背后点亮一点；不喧宾夺主）
    for k, lx in enumerate((-0.06, 1.96)):
        AP.lbeam(b, "sr_lantern_arm_%d" % k, (lx, SY_BACK + 0.32, TOP + 2.62), (lx, SY_BACK + 0.62, TOP + 2.62),
                 0.065, 0.065, "iron", up="Z")
        BP.build_lantern(b, "sr_lantern_%d" % k, lx, SY_BACK + 0.62, TOP + 2.38, size=0.18, h=0.24)

    # =====================================================================
    # C. 十字山墙门楼（前凸，位于右侧；主门 + 草料阁 + 马蹄徽）
    # =====================================================================
    # ---------------- 十字山墙门楼（前凸） ----------------
    CY0 = SY_FRONT
    ZEC = TOP + 3.02
    ZRC = TOP + 6.08
    # 两侧墙与正面墙（石基 + 暖灰石）
    for sx, xx in ((-1, CX0 + 0.13), (1, CX1 - 0.13)):
        b.boxz("cg_side_plinth_%d" % (sx + 1), xx, (CY_WALL + CY0) * 0.5, TOP, TOP + 0.74, 0.34, abs(CY0 - CY_WALL) + 0.05, "limestone_mid", bevel=0.028)
        b.boxz("cg_side_wall_%d" % (sx + 1), xx, (CY_WALL + CY0) * 0.5, TOP + 0.72, ZEC, 0.27, abs(CY0 - CY_WALL) + 0.02, "limestone", bevel=0.022)
    b.boxz("cg_front_plinth", CXC, CY_WALL - 0.14, TOP, TOP + 0.78, CX1 - CX0 + 0.12, 0.36, "limestone_mid", bevel=0.03)
    b.boxz("cg_front_wall", CXC, CY_WALL - 0.13, TOP + 0.76, ZEC, CX1 - CX0, 0.28, "limestone", bevel=0.025)
    # 正面山墙三角（抹灰）与半木构
    ycf = CY_WALL
    AP.thick_poly(b, "cg_gable", [(CX0 + 0.01, ZEC - 0.05), (CXC, ZRC - 0.05), (CX1 - 0.01, ZEC - 0.05)],
                  ycf - 0.26, ycf, "plaster")
    AP.lbox(b, "cg_tie_beam", (CXC, ycf + 0.025, ZEC + 0.055), (CX1 - CX0 + 0.12, 0.16, 0.17), "wood_dark", bevel=0.02)
    AP.lbox(b, "cg_king_post", (CXC, ycf + 0.018, (ZEC + ZRC) * 0.5 + 0.10), (0.16, 0.13, ZRC - ZEC - 0.18), "wood_dark")
    for sx in (-1, 1):
        # 斜撑从山墙肩到主柱
        brace_xz_face(b, "cg_brace_%d" % (sx + 1), CXC + sx * 1.05, ZEC + 0.26, CXC + sx * 0.10, ZEC + 1.94,
                      ycf + 0.022, 0.10, 0.13, "wood_dark")
        AP.lbox(b, "cg_gable_stud_%d" % (sx + 1), (CXC + sx * 1.12, ycf + 0.015, ZEC + 0.58),
                (0.13, 0.12, 0.92), "wood_mid")
    # 十字屋面（脊沿 Y）
    b.roof_gable_y("cg_roof", CY0 - 0.10, CY_WALL + 0.42, CX0 - 0.36, CX1 + 0.38, CXC, ZEC - 0.02, ZRC, 0.20,
                   "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("cg_ridge_cap", (CXC, CY0 - 0.05, ZRC + 0.042), (CXC, CY_WALL + 0.48, ZRC + 0.042), w=0.30, t=0.18,
                 mat="roof_edge", bevel=0.022)
    # 门楼蓝瓦立缝（两坡各 3 道，避开草料口正上方遮挡）
    for k, yy in enumerate((-2.22, -1.78, -1.34, -0.98)):
        for sx, xe in ((-1, CX0 - 0.34), (1, CX1 + 0.36)):
            AP.lbeam(b, "cg_roof_rib_%d_%d" % (k, sx + 1), (CXC, yy, ZRC + 0.032),
                     (xe, yy, ZEC + 0.000), 0.058, 0.048, "roof_edge", up="Z")
    for sx, xend in ((-1, CX0 - 0.36), (1, CX1 + 0.38)):
        AP.lbeam(b, "cg_barge_%d" % (sx + 1), (CXC, CY_WALL + 0.44, ZRC + 0.02), (xend, CY_WALL + 0.44, ZEC - 0.02),
                 0.13, 0.20, "wood_dark", up="Z")
    AP.lbeam(b, "cg_eave_fascia_l", (CX0 - 0.36, CY_WALL + 0.44, ZEC - 0.10), (CX0 - 0.36, CY0 - 0.05, ZEC - 0.10),
             0.12, 0.20, "roof_edge", up="Z")
    AP.lbeam(b, "cg_eave_fascia_r", (CX1 + 0.38, CY_WALL + 0.44, ZEC - 0.10), (CX1 + 0.38, CY0 - 0.05, ZEC - 0.10),
             0.12, 0.20, "roof_edge", up="Z")

    # ---------------- 石拱正门 + 蓝漆双扇木门 ----------------
    DW = 0.78
    Z0 = TOP + 0.06
    ZS = TOP + 1.62
    RISE = 0.78
    # 外圈石套（浅石灰岩）+ 内圈（中灰）双层进深
    AP.arch_band(b, "portal_outer", DW, Z0, ZS, RISE, 0.27, 0.30, "limestone_mid",
                 M=Matrix.Translation((CXC, CY_WALL, 0)), pointed=0.10, n=4, y_back=-0.16, y_front=0.20, bevel=0.022)
    AP.arch_band(b, "portal_inner", DW - 0.015, Z0, ZS, RISE, 0.135, 0.20, "limestone",
                 M=Matrix.Translation((CXC, CY_WALL, 0)), pointed=0.10, n=4, y_back=0.14, y_front=0.34, bevel=0.018)
    # 门洞深色衬底（略后退）
    ap = AP.arch_pts(DW - 0.03, Z0, ZS, RISE - 0.02, 4, 0.10)
    AP.thick_poly(b, "portal_dark_reveal", [(CXC + x, z) for x, z in ap], CY_WALL - 0.20, CY_WALL - 0.04, "roof_edge")
    # 门扇（橡木底 + 两片蓝漆嵌板 + 金线 + 铁带 + 金环）
    ap_door = AP.arch_pts(DW - 0.065, Z0 + 0.04, ZS, RISE - 0.04, 4, 0.10)
    AP.thick_poly(b, "portal_door_wood", [(CXC + x, z) for x, z in ap_door], CY_WALL - 0.03, CY_WALL + 0.065, "wood_mid",
                  bevel=0.02)
    yd = CY_WALL + 0.070
    AP.lbox(b, "portal_door_astragal", (CXC, yd + 0.025, (Z0 + ZS + RISE) * 0.5), (0.068, 0.055, ZS + RISE - Z0 - 0.10), "wood_dark")
    for sx in (-1, 1):
        dxp = CXC + sx * 0.375
        # 下部蓝嵌板（长方形）
        AP.lbox(b, "door_panel_low_%d" % (sx + 1), (dxp, yd + 0.025, TOP + 0.62), (0.43, 0.040, 0.74), "team", bevel=0.012)
        AP.lbox(b, "door_panel_low_t_%d" % (sx + 1), (dxp, yd + 0.050, TOP + 0.62), (0.30, 0.028, 0.61), "wood_mid")
        # 局部金线
        for kz in (-0.405, 0.405):
            AP.lbox(b, "door_panel_low_ht_%d_%d" % (sx + 1, 1 if kz > 0 else 0), (dxp, yd + 0.052, TOP + 0.62 + kz),
                    (0.47, 0.030, 0.050), "team_trim")
        # 上部蓝嵌板（尖顶，用多边形贴片）
        ppts = [(dxp - 0.205, TOP + 1.20), (dxp + 0.205, TOP + 1.20), (dxp + 0.205, TOP + 1.74),
                (dxp, TOP + 1.94), (dxp - 0.205, TOP + 1.74)]
        AP.poly_local(b, "door_panel_up_%d" % (sx + 1), ppts, yd + 0.042, "team")
        # 金色小尖拱饰线
        AP.ribbon_strip(b, "door_panel_up_t_%d" % (sx + 1),
                        [(dxp - 0.215, yd + 0.055, TOP + 1.20), (dxp - 0.215, yd + 0.055, TOP + 1.74),
                         (dxp, yd + 0.055, TOP + 1.95), (dxp + 0.215, yd + 0.055, TOP + 1.74),
                         (dxp + 0.215, yd + 0.055, TOP + 1.20)], 0.024, 0.028, "team_trim")
        # 铁铰带（三道）
        for k, zz in enumerate((TOP + 0.36, TOP + 0.96, TOP + 1.56)):
            AP.lbox(b, "door_strap_%d_%d" % (sx + 1, k), (CXC + sx * 0.44, yd + 0.068, zz), (0.56, 0.036, 0.070), "iron",
                    bevel=0.010)
        # 门环
        AP.lcylinder(b, "door_ring_base_%d" % (sx + 1), (CXC + sx * 0.125, yd + 0.085, TOP + 1.02), 0.060, 0.045, "gold",
                     axis="Y", segs=8)
        AP.lcylinder(b, "door_ring_%d" % (sx + 1), (CXC + sx * 0.125, yd + 0.105, TOP + 0.955), 0.105, 0.038, "gold",
                     axis="Y", segs=10)
        AP.lcylinder(b, "door_ring_hole_%d" % (sx + 1), (CXC + sx * 0.125, yd + 0.126, TOP + 0.955), 0.062, 0.030, "wood_mid",
                     axis="Y", segs=8)
    # 门口两级石阶（朝院心）
    b.boxz("portal_step_1", CXC, CY_WALL + 0.36, TOP, TOP + 0.16, 2.42, 0.62, "limestone_mid", bevel=0.03)
    b.boxz("portal_step_2", CXC, CY_WALL + 0.84, TOP, TOP + 0.08, 2.78, 0.54, "limestone", bevel=0.028)
    # 山墙草料口（位于门上方、山墙中段）
    LZ0, LZ1, LW = TOP + 3.58, TOP + 4.56, 1.18
    AP.thick_poly(b, "loft_hatch_dark", [(CXC - LW / 2, LZ0), (CXC + LW / 2, LZ0), (CXC + LW / 2, LZ1),
                                         (CXC, LZ1 + 0.26), (CXC - LW / 2, LZ1)], CY_WALL - 0.04, CY_WALL + 0.11, "void")
    # 草料口木框
    for sx in (-1, 1):
        AP.lbox(b, "loft_jamb_%d" % (sx + 1), (CXC + sx * (LW / 2 + 0.055), CY_WALL + 0.07, (LZ0 + LZ1) * 0.5 + 0.05),
                (0.12, 0.16, LZ1 - LZ0 + 0.20), "wood_dark", bevel=0.016)
    AP.lbox(b, "loft_sill", (CXC, CY_WALL + 0.10, LZ0 - 0.055), (LW + 0.34, 0.22, 0.125), "wood_dark", bevel=0.02)
    AP.lbox(b, "loft_lintel", (CXC, CY_WALL + 0.055, LZ1 + 0.15), (LW + 0.28, 0.16, 0.125), "wood_dark", bevel=0.018)
    AP.lbeam(b, "loft_lintel_l", (CXC - LW / 2 - 0.10, CY_WALL + 0.055, LZ1 + 0.13), (CXC, CY_WALL + 0.055, LZ1 + 0.31),
             0.115, 0.14, "wood_dark", up="Z")
    AP.lbeam(b, "loft_lintel_r", (CXC + LW / 2 + 0.10, CY_WALL + 0.055, LZ1 + 0.13), (CXC, CY_WALL + 0.055, LZ1 + 0.31),
             0.115, 0.14, "wood_dark", up="Z")
    # 草料口里探出的干草捆（半露）
    AP.lbox(b, "loft_hay_a", (CXC - 0.12, CY_WALL - 0.01, LZ0 + 0.29), (0.80, 0.62, 0.46), "straw", bevel=0.035)
    for k, zz in enumerate((LZ0 + 0.29,)):
        for sx in (-0.30, 0.14):
            AP.lbox(b, "loft_hay_rope_%d" % k, (CXC - 0.12 + sx, CY_WALL - 0.01, zz), (0.050, 0.66, 0.49), "leather")
    # 垂挂干草小束
    for k, (ox, oz, rz) in enumerate(((-0.34, -0.06, 10), (-0.05, -0.09, -7), (0.26, -0.04, 14))):
        AP.lbox(b, "loft_hay_wisp_%d" % k, (CXC + ox, CY_WALL + 0.12, LZ0 - 0.06 + oz), (0.050, 0.040, 0.34), "straw",
                rot=(D(10), D(18), D(rz)))
    # 十字山墙两侧墙面的蓝金垂旗（+X 侧正对镜头；−X 侧保留 360° 完整）
    for sx, xs in ((1, CX1), (-1, CX0)):
        Mb = Matrix.Translation((xs + sx * 0.035, -1.92, 0.0)) @ Matrix.Rotation(D(-90.0 * sx), 4, "Z")
        AP.build_banner_y(b, "cg_side_banner_%d" % (sx + 1), 0.0, 0.0, TOP + 2.94, 0.44, 1.12,
                          mat="team", trim="team_trim", thickness=0.055, emblem=True, M=Mb)
        AP.lbeam(b, "cg_side_banner_arm_%d" % (sx + 1), (-0.34, 0.06, TOP + 3.00), (0.34, 0.06, TOP + 3.00),
                 0.055, 0.055, "iron", up="Z", M=Mb)
    # 山墙顶金饰 / 小尖
    AP.diamond(b, "cg_gable_finial", (CXC, CY_WALL + 0.46, ZRC + 0.20), (0.18, 0.18, 0.25), "gold")
    AP.lcylinder(b, "cg_gable_finial_tip", (CXC, CY_WALL + 0.46, ZRC + 0.38), 0.036, 0.22, "gold", axis="Z", segs=6)
    # 门楣金马蹄徽（山墙横梁下方）
    BP.build_horseshoe(b, "portal_horseshoe", CXC, CY_WALL + 0.115, TOP + 2.96, r=0.235, thick=0.085, mat="gold", segs=4)
    BP.build_horseshoe(b, "portal_horseshoe_bg", CXC, CY_WALL + 0.095, TOP + 2.96, r=0.235, thick=0.070, mat="team_trim", segs=4)
    # 门两侧壁灯
    for sx in (-1, 1):
        lx = CXC + sx * 1.10
        AP.lbeam(b, "portal_lamp_arm_%d" % (sx + 1), (lx, CY_WALL + 0.05, TOP + 2.56), (lx, CY_WALL + 0.40, TOP + 2.56),
                 0.075, 0.075, "iron", up="Z")
        AP.lbeam(b, "portal_lamp_hang_%d" % (sx + 1), (lx, CY_WALL + 0.34, TOP + 2.56), (lx, CY_WALL + 0.34, TOP + 2.43),
                 0.045, 0.045, "iron", up="Z")
        BP.build_lantern(b, "portal_lamp_%d" % (sx + 1), lx, CY_WALL + 0.34, TOP + 2.16, size=0.21, h=0.28)

    # =====================================================================

    # D. 八角草料塔（木构上层 + 钟罩式八坡顶 + 金马风向标；位于 +X 左后景，与马厩山墙相接）
    # =====================================================================
    M_T = Matrix.Translation((TX, TY, 0.0))
    R_SH = 1.40
    T_PH = 22.5
    ap_sh = R_SH * math.cos(math.pi / 8) + 0.24  # 石墙外表面到塔心的垂距
    # 基座与石身
    BP.build_ngon_wall_ring(b, "tw_plinth", TX, TY, R_SH + 0.08, 8, TOP, TOP + 0.64, "limestone_mid",
                            phase_deg=T_PH, thick=0.66)
    BP.build_ngon_wall_ring(b, "tw_plinth_cap", TX, TY, R_SH + 0.11, 8, TOP + 0.62, TOP + 0.76, "limestone",
                            phase_deg=T_PH, thick=0.72)
    BP.build_ngon_wall_ring(b, "tw_shaft", TX, TY, R_SH, 8, TOP + 0.74, TOP + 4.46, "limestone",
                            phase_deg=T_PH, thick=0.48)
    # 八个转角壁柱（浅一档石色）
    for k in range(8):
        a = D(T_PH) + TAU * k / 8
        px, py = (R_SH + 0.02) * math.cos(a), (R_SH + 0.02) * math.sin(a)
        AP.lbox(b, "tw_pier_%d" % k, (px, py, (TOP + 0.74 + TOP + 4.46) * 0.5), (0.32, 0.22, 3.72), "limestone_mid",
                M=M_T, rot=(0, 0, a + math.pi / 2), bevel=0.02)
        AP.lbox(b, "tw_pier_base_%d" % k, (px, py, TOP + 0.86), (0.40, 0.30, 0.46), "limestone",
                M=M_T, rot=(0, 0, a + math.pi / 2), bevel=0.022)
    # 石身顶部束带
    BP.build_ngon_wall_ring(b, "tw_string", TX, TY, R_SH + 0.04, 8, TOP + 4.40, TOP + 4.62, "limestone_mid",
                            phase_deg=T_PH, thick=0.64)
    # 朝镜头 45° 面的圆拱暖窗
    ap_ext = R_SH * math.cos(math.pi / 8) + 0.24
    d45 = math.cos(math.radians(45))
    AP.gothic_window(b, "tw_window", (TX + d45 * (ap_ext + 0.02), TY + d45 * (ap_ext + 0.02), TOP + 2.12),
                     0.62, 1.26, yaw=-45.0, glass="amber_ivory", frame_mat="limestone_mid",
                     frame_band=0.145, pointed=0.0, depth=0.16, recess_mat="roof_edge", sill=True)
    # 朝 +X 面的小蓝旗（塔身石墙上）
    M_fx = Matrix.Translation((TX, TY, 0.0)) @ Matrix.Rotation(D(-90.0), 4, "Z")
    AP.build_banner_y(b, "tw_banner", 0.0, ap_ext + 0.060, TOP + 4.26, 0.43, 1.12,
                      mat="team", trim="team_trim", thickness=0.055, emblem=True, M=M_fx)
    AP.lbeam(b, "tw_banner_arm", (-0.34, ap_ext + 0.11, TOP + 4.32), (0.34, ap_ext + 0.11, TOP + 4.32),
             0.055, 0.055, "iron", up="Z", M=M_fx)

    # 木构上层（草料阁）：楼板 + 8 柱 + 深色内衬 + 栏板条 + 正面草料口
    Z_SB = TOP + 4.62
    Z_ST = TOP + 6.20
    R_ST = 1.34
    AP.lcylinder(b, "tw_deck", (TX, TY, Z_SB + 0.04), 1.56, 0.12, "wood_warm", axis="Z", segs=8, phase=D(T_PH))
    BP.build_ngon_wall_ring(b, "tw_inner_dark", TX, TY, 1.02, 8, Z_SB + 0.08, Z_ST + 0.06, "earth_dark",
                            phase_deg=T_PH, thick=0.12)
    # 地面层塔内暗底（避免从窗/角缝看穿）
    BP.build_ngon_wall_ring(b, "tw_base_dark", TX, TY, 0.95, 8, TOP + 0.74, TOP + 4.42, "earth_dark",
                            phase_deg=T_PH, thick=0.10)
    verts_st = []
    for k in range(8):
        a = D(T_PH) + TAU * k / 8
        vx, vy = R_ST * math.cos(a), R_ST * math.sin(a)
        verts_st.append((vx, vy, a))
        AP.lbox(b, "tw_post_%d" % k, (vx, vy, (Z_SB + Z_ST) * 0.5), (0.22, 0.22, Z_ST - Z_SB + 0.06), "wood_dark",
                M=M_T, rot=(0, 0, a), bevel=0.018)
    # 顶圈梁 + 中横档（8 个面）
    for k in range(8):
        j = (k + 1) % 8
        p0, p1 = verts_st[k], verts_st[j]
        a_mid = math.atan2((p0[1] + p1[1]), (p0[0] + p1[0]))
        is_open = abs(((math.degrees(a_mid) - 45.0 + 180.0) % 360.0) - 180.0) < 3.0
        # 顶圈梁、腰梁、底梁
        AP.lbeam(b, "tw_top_plate_%d" % k, (p0[0], p0[1], Z_ST - 0.04), (p1[0], p1[1], Z_ST - 0.04),
                 0.20, 0.17, "wood_dark", M=M_T, up="Z", bevel=0.012)
        AP.lbeam(b, "tw_mid_rail_%d" % k, (p0[0], p0[1], Z_SB + 0.64), (p1[0], p1[1], Z_SB + 0.64),
                 0.10, 0.12, "wood_mid", M=M_T, up="Z")
        AP.lbeam(b, "tw_mid_rail2_%d" % k, (p0[0], p0[1], Z_SB + 1.16), (p1[0], p1[1], Z_SB + 1.16),
                 0.10, 0.11, "wood_mid", M=M_T, up="Z")
        if is_open:
            # 草料口：两侧小立柱 + 上槛
            for tt in (0.10, 0.90):
                px = p0[0] + (p1[0] - p0[0]) * tt
                py = p0[1] + (p1[1] - p0[1]) * tt
                AP.lbox(b, "tw_loft_jamb_%d_%d" % (k, int(tt * 10)), (px, py, (Z_SB + Z_ST) * 0.5 + 0.05),
                        (0.115, 0.115, Z_ST - Z_SB - 0.08), "wood_dark", M=M_T, rot=(0, 0, a_mid + math.pi / 2), bevel=0.012)
            continue
        # 竖条格栅（四个格）
        for tt in (0.20, 0.40, 0.60, 0.80):
            px = p0[0] + (p1[0] - p0[0]) * tt
            py = p0[1] + (p1[1] - p0[1]) * tt
            AP.lbox(b, "tw_slat_%d_%d" % (k, int(tt * 10)), (px * 1.015, py * 1.015, (Z_SB + 0.10 + Z_ST - 0.10) * 0.5),
                    (0.100, 0.075, Z_ST - Z_SB - 0.16), "wood_mid", M=M_T, rot=(0, 0, a_mid + math.pi / 2))
    # 草料阁内草捆（朝 45° 开口）
    AP.build_hay_bale(b, "tw_hay_a", (0.74, 0.74, Z_SB + 0.34), size=(0.80, 0.52, 0.48), rot_z=135, M=M_T)
    AP.build_hay_bale(b, "tw_hay_b", (0.62, 0.86, Z_SB + 0.83), size=(0.76, 0.50, 0.44), rot_z=126, M=M_T)
    AP.build_hay_bale(b, "tw_hay_c", (0.96, 0.46, Z_SB + 0.34), size=(0.72, 0.50, 0.46), rot_z=150, M=M_T)

    # 吊臂 + 滑轮 + 绳钩（朝 45° 伸出）
    d45v = Vector((d45, d45, 0.0))
    hoist_r0, hoist_r1 = 1.24, 2.36
    hp0 = (d45 * hoist_r0, d45 * hoist_r0, Z_ST + 0.07)
    hp1 = (d45 * hoist_r1, d45 * hoist_r1, Z_ST + 0.07)
    AP.lbox(b, "tw_hoist_beam", ((hp0[0] + hp1[0]) * 0.5, (hp0[1] + hp1[1]) * 0.5, hp0[2]), (0.14, 1.62, 0.16),
            "wood_dark", M=M_T, rot=(0, 0, D(-45.0)), bevel=0.018)
    AP.lbeam(b, "tw_hoist_brace", (d45 * 1.24, d45 * 1.24, Z_ST - 0.52), (d45 * 1.86, d45 * 1.86, Z_ST + 0.00),
             0.10, 0.10, "wood_mid", M=M_T, up="Z")
    # 滑轮（轴沿切线方向，即 135°）
    pc = Vector((d45 * (hoist_r1 - 0.14), d45 * (hoist_r1 - 0.14), Z_ST - 0.06))
    axle_axis = Vector((-d45, d45, 0.0))
    axle_disc(b, "tw_pulley_wood", tuple(pc), tuple(axle_axis), 0.185, 0.085, "wood_warm", segs=8, M=M_T)
    axle_disc(b, "tw_pulley_iron", tuple(pc), tuple(axle_axis), 0.060, 0.115, "iron", segs=6, M=M_T)
    axle_disc(b, "tw_pulley_pin", tuple(pc), tuple(axle_axis), 0.026, 0.18, "gold", segs=6, M=M_T)
    # 滑轮吊架
    for tt in (-0.075, 0.075):
        pp = (pc.x + axle_axis.x * tt, pc.y + axle_axis.y * tt, pc.z + 0.20)
        AP.lbox(b, "tw_pulley_cheek_%d" % (0 if tt < 0 else 1), tuple(pp), (0.050, 0.075, 0.34), "iron", M=M_T,
                rot=(0, 0, D(-45.0)))
    # 吊绳（从滑轮侧垂下）
    rope_x = d45 * (hoist_r1 - 0.14) + axle_axis.x * 0.02
    rope_y = d45 * (hoist_r1 - 0.14) + axle_axis.y * 0.02
    rope_top = Vector((TX + rope_x, TY + rope_y, Z_ST - 0.12))
    rope_bot = Vector((TX + rope_x, TY + rope_y, Z_ST - 0.64))
    AP.cyl_between(b, "tw_hoist_rope", tuple(rope_top), tuple(rope_bot), 0.030, "site_rope", n=5)
    # 短吊钩（收在檐下，垂太长会像挂在墙面的黑色软管）
    hz = rope_bot.z
    hx, hy = rope_bot.x, rope_bot.y
    AP.cyl_between(b, "tw_hook_a", (hx, hy, hz + 0.02), (hx, hy, hz - 0.10), 0.032, "iron", n=5)
    AP.cyl_between(b, "tw_hook_b", (hx, hy, hz - 0.10), (hx + 0.075, hy, hz - 0.165), 0.030, "iron", n=5)
    AP.cyl_between(b, "tw_hook_c", (hx + 0.075, hy, hz - 0.165), (hx + 0.145, hy, hz - 0.095), 0.026, "iron", n=5)

    # 八角钟罩顶（下摆外张 + 陡坡收尖）
    roof_rings_r = (2.00, 1.82, 1.32, 0.56, 0.11)
    roof_rings_z = (TOP + 6.14, TOP + 6.46, TOP + 7.55, TOP + 8.38, TOP + 8.70)
    rings = []
    for rr, zz in zip(roof_rings_r, roof_rings_z):
        rings.append([(rr * math.cos(D(T_PH) + TAU * k / 8), rr * math.sin(D(T_PH) + TAU * k / 8), zz) for k in range(8)])
    AP.loft(b, "tw_roof", rings, "roof", M=M_T, caps=True)
    # 檐口封边 + 8 条戗脊
    ring0 = rings[0]
    for k in range(8):
        j = (k + 1) % 8
        AP.lbeam(b, "tw_eave_band_%d" % k, (ring0[k][0], ring0[k][1], TOP + 6.12), (ring0[j][0], ring0[j][1], TOP + 6.12),
                 0.16, 0.18, "roof_edge", M=M_T, up="Z", bevel=0.014)
    for k in range(8):
        a = D(T_PH) + TAU * k / 8
        p0 = (1.83 * math.cos(a), 1.83 * math.sin(a), TOP + 6.49)
        p1 = (1.32 * math.cos(a), 1.32 * math.sin(a), TOP + 7.57)
        p2 = (0.56 * math.cos(a), 0.56 * math.sin(a), TOP + 8.40)
        p3 = (0.12 * math.cos(a), 0.12 * math.sin(a), TOP + 8.72)
        for pi, (a0, a1) in enumerate(((p0, p1), (p1, p2), (p2, p3))):
            AP.lbeam(b, "tw_hip_%d_%d" % (k, pi), a0, a1, 0.095, 0.085, "roof_edge", M=M_T, up="Z")
    # 顶层小通风帽/金球 + 杆 + 金马头风向标
    AP.lcylinder(b, "tw_finial_collar", (0.0, 0.0, TOP + 8.73), 0.17, 0.15, "roof_edge", M=M_T, axis="Z", segs=8)
    AP.diamond(b, "tw_finial_ball", (0.0, 0.0, TOP + 8.90), (0.24, 0.24, 0.22), "gold", M=M_T)
    AP.lcylinder(b, "tw_vane_rod", (0.0, 0.0, TOP + 9.29), 0.040, 0.78, "iron", M=M_T, axis="Z", segs=6)
    AP.diamond(b, "tw_vane_ball", (0.0, 0.0, TOP + 9.70), (0.13, 0.13, 0.15), "gold", M=M_T)
    # 风向标（金马头 + 箭杆，面朝 45° 镜头方向）
    Mv = M_T @ Matrix.Translation((0.0, 0.0, TOP + 9.24)) @ Matrix.Rotation(D(-45.0), 4, "Z")
    head_prof = [(-0.10, -0.015), (-0.075, 0.22), (-0.02, 0.38), (0.045, 0.49), (0.070, 0.585),
                 (0.115, 0.50), (0.225, 0.43), (0.250, 0.385), (0.215, 0.355), (0.115, 0.37),
                 (0.085, 0.25), (0.055, -0.015)]
    AP.thick_poly(b, "tw_vane_horse", head_prof, -0.028, 0.028, "gold", M=Mv, bevel=0.012)
    AP.lbox(b, "tw_vane_arrow", (-0.02, 0.0, 0.0), (1.22, 0.050, 0.050), "gold", M=Mv, bevel=0.010)
    AP.thick_poly(b, "tw_vane_tip", [(0.57, 0.0), (0.77, 0.0), (0.60, 0.13)], -0.030, 0.030, "gold", M=Mv)
    AP.thick_poly(b, "tw_vane_tail", [(-0.60, 0.0), (-0.82, 0.0), (-0.63, -0.15)], -0.030, 0.030, "gold", M=Mv)

    # =====================================================================


    # =====================================================================
    # E. 前院：水槽、草垛、备鞍枣骝马 + 拴马柱、上马石、右前矮墙与入口双柱
    # =====================================================================
    # 水槽（沿 −X 右缘）
    TXC, TYC = -5.72, 1.26
    b.boxz("trough_plinth", TXC, TYC, TOP, TOP + 0.15, 1.14, 2.86, "limestone_mid", bevel=0.03)
    b.boxz("trough_body", TXC, TYC, TOP + 0.14, TOP + 0.84, 0.86, 2.60, "wood_mid", bevel=0.03)
    for sx in (-1, 1):
        b.boxz("trough_side_%d" % (sx + 1), TXC + sx * 0.39, TYC, TOP + 0.82, TOP + 0.98, 0.14, 2.68, "wood_dark", bevel=0.025)
    for sy in (-1, 1):
        b.boxz("trough_end_%d" % (sy + 1), TXC, TYC + sy * 1.31, TOP + 0.16, TOP + 1.00, 0.98, 0.16, "wood_dark", bevel=0.025)
        b.boxz("trough_cap_%d" % (sy + 1), TXC, TYC + sy * 1.31, TOP + 1.00, TOP + 1.10, 1.08, 0.28, "limestone", bevel=0.03)
    b.boxz("trough_water", TXC + 0.02, TYC + 0.46, TOP + 0.86, TOP + 0.905, 0.66, 1.18, "glass_teal")
    b.boxz("trough_inner", TXC - 0.02, TYC - 0.44, TOP + 0.84, TOP + 0.90, 0.68, 1.16, "earth_dark")
    b.boxz("trough_hay", TXC - 0.04, TYC - 0.44, TOP + 0.88, TOP + 1.00, 0.56, 1.04, "straw", bevel=0.035)
    for k, (ox, oy, rz) in enumerate(((0.10, -0.78, 14), (-0.18, -0.36, -22), (0.08, 0.0, 6))):
        AP.lbox(b, "trough_wisp_%d" % k, (TXC - 0.05 + ox * 0.4, TYC + oy, TOP + 0.96), (0.04, 0.32, 0.04), "straw",
                rot=(D(12), D(8), D(rz)))
    b.boxz("trough_step", TXC + 0.76, TYC - 0.20, TOP, TOP + 0.10, 0.46, 1.10, "limestone_mid", rot=(0, 0, D(6)), bevel=0.02)

    # 拴马柱 + 金环（院中备鞍马的系留点；位于马右侧，不挡马身）
    HX, HY = 3.45, 1.98
    b.boxz("hitch_base", HX, HY, TOP, TOP + 0.27, 0.48, 0.48, "limestone_mid", bevel=0.035)
    b.boxz("hitch_base2", HX, HY, TOP + 0.25, TOP + 0.35, 0.36, 0.36, "limestone", bevel=0.025)
    b.boxz("hitch_post", HX, HY, TOP + 0.33, TOP + 1.92, 0.23, 0.23, "wood_dark", bevel=0.025)
    AP.diamond(b, "hitch_cap", (HX, HY, TOP + 2.00), (0.26, 0.26, 0.18), "gold")
    AP.lbox(b, "hitch_arm", (HX - 0.12, HY + 0.06, TOP + 1.66), (0.52, 0.075, 0.085), "wood_dark", rot=(0, 0, D(-16)), bevel=0.015)
    AP.lcylinder(b, "hitch_ring", (HX - 0.33, HY + 0.15, TOP + 1.52), 0.11, 0.055, "gold", axis="Y", segs=8)
    AP.lcylinder(b, "hitch_ring_in", (HX - 0.33, HY + 0.165, TOP + 1.52), 0.062, 0.045, "void", axis="Y", segs=8)

    # 第三匹马：枣骝马披鞍，拴在柱旁（面向 +Y 略偏 +X）
    H_ORIGIN = (2.05, 1.52, TOP + 0.02)
    H_YAW = -10.0
    AP.build_cavalry_horse(b, "horse_yard", H_ORIGIN, H_YAW, scale=0.97, coat="horse_bay", dark="horse_dark",
                           pose="stand", kit="full", socks="hind", blaze=True)
    Rz = Matrix.Rotation(D(H_YAW), 3, "Z")
    for sx in (-1, 1):
        bit_local = Vector((sx * 0.092, 1.49, 1.645)) * 0.97
        bit_w = Vector(H_ORIGIN) + Rz @ bit_local
        ring_w = Vector((HX - 0.33, HY + 0.15, TOP + 1.50))
        mid = (bit_w + ring_w) * 0.5 + Vector((0, 0, -0.22 + 0.02 * sx))
        AP.lbeam(b, "yard_rein_a_%d" % (sx + 1), tuple(bit_w), tuple(mid), 0.028, 0.024, "leather", up="Z")
        AP.lbeam(b, "yard_rein_b_%d" % (sx + 1), tuple(mid), tuple(ring_w), 0.028, 0.024, "leather", up="Z")
    # 上马石（两阶，在马的左侧 = −X，避开门前石径）
    MX, MY = 1.36, 2.04
    b.boxz("mount_block_1", MX, MY, TOP, TOP + 0.34, 1.00, 0.78, "limestone_mid", rot=(0, 0, D(10)), bevel=0.035)
    b.boxz("mount_block_2", MX - 0.30, MY - 0.06, TOP, TOP + 0.17, 0.50, 0.70, "limestone", rot=(0, 0, D(10)), bevel=0.028)
    b.boxz("mount_block_cap", MX, MY, TOP + 0.33, TOP + 0.42, 0.90, 0.68, "limestone", rot=(0, 0, D(10)), bevel=0.025)
    # 刷毛桶 + 小木箱 + 刷子
    AP.build_bucket(b, "yard_bucket", (2.82, 0.92, TOP + 0.02), r=0.17, h=0.28, mat="wood_mid")
    AP.lbox(b, "yard_groom_box", (3.14, 1.03, TOP + 0.16), (0.38, 0.28, 0.24), "wood_warm", rot=(0, 0, D(-14)), bevel=0.025)
    AP.lbox(b, "yard_groom_brush", (3.12, 1.02, TOP + 0.315), (0.22, 0.10, 0.055), "wood_dark", rot=(0, 0, D(22)), bevel=0.015)
    # 干草垛（塔前，三捆叠放；不挡左侧草料开间门面）
    AP.build_hay_bale(b, "yard_hay_a", (4.86, -0.92, TOP + 0.29), size=(0.98, 0.62, 0.54), rot_z=-7)
    AP.build_hay_bale(b, "yard_hay_b", (5.06, -1.26, TOP + 0.82), size=(0.90, 0.58, 0.50), rot_z=5)
    AP.build_hay_bale(b, "yard_hay_c", (5.68, -0.62, TOP + 0.29), size=(0.96, 0.60, 0.53), rot_z=-72)
    AP.cyl_between(b, "yard_pitchfork_shaft", (4.42, -0.46, TOP + 0.02), (4.82, -0.86, TOP + 1.86), 0.036, "wood_warm", n=6)
    for k, ox in enumerate((-0.10, 0.0, 0.10)):
        AP.cyl_between(b, "yard_pitchfork_tine_%d" % k, (4.82, -0.86 + ox * 0.3, TOP + 1.84),
                       (4.88, -0.90 + ox, TOP + 2.22), 0.022, "iron", n=5)

    # 右前低石墙（入口开在 −3.6..−1.5 之间；两座门柱夹出入口）
    WZ0, WZ1 = TOP, TOP + 0.92
    WY = 5.56
    b.boxz("front_wall_base", -5.02, WY, WZ0, WZ1 - 0.12, 2.72, 0.34, "limestone", bevel=0.025)
    b.boxz("front_wall_cap", -5.02, WY, WZ1 - 0.13, WZ1 + 0.04, 2.92, 0.48, "limestone_mid", bevel=0.030)
    b.boxz("front_wall_plinth", -5.02, WY, WZ0, WZ0 + 0.24, 2.96, 0.42, "limestone_mid", bevel=0.025)
    for k, (px, ph, pw) in enumerate(((-3.66, 1.52, 0.48), (-5.04, 1.28, 0.38), (-6.38, 1.62, 0.54), (-1.48, 1.52, 0.48))):
        b.boxz("front_pier_base_%d" % k, px, WY, TOP, TOP + 0.28, pw + 0.12, pw + 0.12, "limestone_mid", bevel=0.03)
        b.boxz("front_pier_%d" % k, px, WY, TOP + 0.26, TOP + ph, pw, pw, "limestone", bevel=0.028)
        b.boxz("front_pier_cap_%d" % k, px, WY, TOP + ph, TOP + ph + 0.14, pw + 0.18, pw + 0.18, "limestone_mid", bevel=0.028)
        AP.diamond(b, "front_pier_orb_%d" % k, (px, WY, TOP + ph + 0.26), (0.24, 0.24, 0.26), "gold")
    # 入口左柱（−3.66）：小旗（朝院心 +X）+ 挂灯
    AP.lcylinder(b, "front_pier_pole", (-3.66, WY, TOP + 2.12), 0.045, 1.20, "wood_dark", axis="Z", segs=6)
    AP.diamond(b, "front_pier_pole_cap", (-3.66, WY, TOP + 2.77), (0.15, 0.15, 0.17), "gold")
    AP.build_pennant(b, "front_pier_pennant", (-3.66, WY, TOP + 2.68), 0.74, 0.30, mat="team", trim="team_trim",
                     dir_vec=(1.0, 0.10, 0.0), droop=0.12)
    BP.build_lantern(b, "front_pier_lantern", -3.66, WY + 0.31, TOP + 1.92, size=0.21, h=0.28)
    AP.lbeam(b, "front_pier_lantern_arm", (-3.66, WY + 0.04, TOP + 2.30), (-3.66, WY + 0.31, TOP + 2.30),
             0.065, 0.065, "iron", up="Z")
    # 入口右柱（−1.48）：蓝金小盾 + 朝院内的挂灯
    AP.build_round_shield(b, "front_pier_shield", (-1.48, WY + 0.30, TOP + 1.02), r=0.29, yaw_deg=0, tilt_deg=0)
    AP.lbeam(b, "front_pier2_lantern_arm", (-1.48, WY - 0.04, TOP + 2.22), (-1.48, WY - 0.34, TOP + 2.22),
             0.065, 0.065, "iron", up="Z")
    AP.lbeam(b, "front_pier2_lantern_hang", (-1.48, WY - 0.29, TOP + 2.22), (-1.48, WY - 0.29, TOP + 2.08),
             0.045, 0.045, "iron", up="Z")
    BP.build_lantern(b, "front_pier2_lantern", -1.48, WY - 0.29, TOP + 1.80, size=0.21, h=0.28)

    return b



# ---- 其余两座在后续追加 ----
