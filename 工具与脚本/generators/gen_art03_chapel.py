# -*- coding: utf-8 -*-
"""gen_art03_chapel.py —— 礼拜堂（ART_03 重制）：拉丁十字 + 左前钟楼蓝尖塔 + 多面后殿 + 彩窗。"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / "工具与脚本" / "lib"
GEN = Path(__file__).resolve().parent
for _p in (str(LIB), str(GEN)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import wi_building_parts as BP  # noqa: E402
import wi_art03_parts as AP  # noqa: E402
from gen_art03 import ground_poly, ground_disc, axle_disc, sag_rope, gable_yz  # noqa: E402

D = math.radians
TAU = math.tau


# ===========================================================================
# 石作辅助：扶壁 / 小尖塔 / 多面墙 / 柏树 / 十字
# ===========================================================================

def _buttress_y(b, name, x, y_face, z0, h, w=0.46, proj=0.52, mat="limestone_mid"):
    """朝 +Y 的阶梯扶壁。"""
    b.boxz(name + "_b0", x, y_face + proj * 0.42, z0, z0 + h * 0.52, w * 1.12, proj, mat, bevel=0.030)
    b.boxz(name + "_b1", x, y_face + proj * 0.28, z0 + h * 0.50, z0 + h * 0.86, w * 0.90, proj * 0.64, "limestone", bevel=0.026)
    b.boxz(name + "_cap", x, y_face + proj * 0.24, z0 + h * 0.84, z0 + h, w * 1.02, proj * 0.56, mat, bevel=0.026)


def _buttress_x(b, name, x_face, y, z0, h, w=0.46, proj=0.50, mat="limestone_mid"):
    """朝 +X 的阶梯扶壁。"""
    b.boxz(name + "_b0", x_face + proj * 0.42, y, z0, z0 + h * 0.52, proj, w * 1.12, mat, bevel=0.030)
    b.boxz(name + "_b1", x_face + proj * 0.28, y, z0 + h * 0.50, z0 + h * 0.86, proj * 0.64, w * 0.90, "limestone", bevel=0.026)
    b.boxz(name + "_cap", x_face + proj * 0.24, y, z0 + h * 0.84, z0 + h, proj * 0.56, w * 1.02, mat, bevel=0.026)


def _pinnacle(b, name, x, y, z0, s=1.0, mat="limestone_mid", cap_mat="roof_pale", orb="gold"):
    """哥特小尖塔：方座 + 短柱 + 四坡尖顶 + 金珠。"""
    b.boxz(name + "_base", x, y, z0, z0 + 0.10 * s, 0.34 * s, 0.34 * s, mat, bevel=0.02)
    b.boxz(name + "_shaft", x, y, z0 + 0.08 * s, z0 + 0.50 * s, 0.27 * s, 0.27 * s, "limestone", bevel=0.018)
    b.boxz(name + "_capband", x, y, z0 + 0.48 * s, z0 + 0.55 * s, 0.31 * s, 0.31 * s, mat)
    rings = []
    for rr, zz in ((0.22 * s, z0 + 0.54 * s), (0.015 * s, z0 + 0.98 * s)):
        rings.append([(x + rr * math.cos(D(45) + TAU * k / 4), y + rr * math.sin(D(45) + TAU * k / 4), zz) for k in range(4)])
    AP.loft(b, name + "_spire", rings, cap_mat, caps=True)
    AP.diamond(b, name + "_orb", (x, y, z0 + 1.03 * s), (0.10 * s, 0.10 * s, 0.12 * s), orb)


def _stone_cross(b, name, x, y, z0, h=0.62, mat="limestone_mid", thick=0.11, width=0.42):
    b.boxz(name + "_v", x, y, z0, z0 + h, thick, thick, mat, bevel=0.018)
    b.boxz(name + "_h", x, y, z0 + h * 0.68, z0 + h * 0.68 + thick, width, thick, mat, bevel=0.018)
    b.boxz(name + "_base", x, y, z0 - 0.05, z0 + 0.10, width * 0.56, thick * 1.6, mat, bevel=0.02)


def _gold_cross(b, name, x, y, z0, h=0.86, rod=0.095, arm=0.52, orb=0.15):
    """金十字架：球座 + 竖杆 + 横臂 + 端饰。"""
    AP.diamond(b, name + "_orb", (x, y, z0 + 0.07), (orb * 1.45, orb * 1.45, orb * 1.2), "gold")
    AP.lbox(b, name + "_v", (x, y, z0 + 0.18 + (h - 0.18) * 0.5), (rod, rod, h - 0.18), "gold", bevel=0.014)
    AP.lbox(b, name + "_h", (x, y, z0 + h * 0.70), (arm, rod, rod), "gold", bevel=0.014)
    for sx in (-1, 1):
        AP.diamond(b, "%s_tip_%d" % (name, sx + 1), (x + sx * (arm * 0.5 + 0.015), y, z0 + h * 0.70),
                   (0.10, 0.10, 0.10), "gold")


def _facet_wall(b, name, cx, cy, a0, a1, r_out, r_in, z0, z1, mat):
    """扇形多面墙的一段厚墙（外/内/两侧/上下全封闭）。"""
    c0, s0 = math.cos(a0), math.sin(a0)
    c1, s1 = math.cos(a1), math.sin(a1)
    o0 = (cx + r_out * c0, cy + r_out * s0)
    o1 = (cx + r_out * c1, cy + r_out * s1)
    i0 = (cx + r_in * c0, cy + r_in * s0)
    i1 = (cx + r_in * c1, cy + r_in * s1)
    verts = [(o0[0], o0[1], z0), (o1[0], o1[1], z0), (o1[0], o1[1], z1), (o0[0], o0[1], z1),
             (i0[0], i0[1], z0), (i1[0], i1[1], z0), (i1[0], i1[1], z1), (i0[0], i0[1], z1)]
    faces = [(0, 1, 2, 3), (7, 6, 5, 4), (1, 5, 6, 2), (0, 3, 7, 4), (3, 2, 6, 7), (0, 4, 5, 1)]
    return AP.mesh(b, name, verts, faces, mat, recalc=True)


def _cypress(b, name, x, y, base_z, height=3.0, r=0.55, mat="moss_dark"):
    """低模柏树：木干 + 七边分面纺锤树冠。"""
    AP.lcylinder(b, name + "_trunk", (x, y, base_z + 0.34), 0.105, 0.68, "wood_dark", axis="Z", segs=6)
    prof = [(0.16, 0.22), (r * 0.72, 0.48), (r, 0.86), (r * 0.88, 1.36), (r * 0.62, 1.95),
            (r * 0.34, 2.45), (0.015, 0.03)]
    # 高度按总高比例缩放
    rings = []
    n = 7
    for k, (rr, frac) in enumerate(prof):
        z = base_z + frac * height
        ring = []
        for i in range(n):
            a = TAU * i / n + k * 0.22
            wig = 1.0 + 0.10 * math.sin(i * 1.7 + k)
            ring.append((x + rr * 0.98 * wig * math.cos(a), y + rr * 0.98 * wig * math.sin(a), z))
        rings.append(ring)
    AP.loft(b, name + "_crown", rings, mat, caps=True)


def _flower(b, name, x, y, z, h=0.26, mat="target_ivory"):
    AP.lcylinder(b, name + "_stem", (x, y, z + h * 0.45), 0.016, h * 0.9, "moss", axis="Z", segs=4)
    AP.diamond(b, name + "_bloom", (x, y, z + h), (0.16, 0.16, 0.09), mat)


def _tuft(b, name, x, y, z, s=1.0, mat="moss"):
    """低模草簇：4 片接地四面体草叶。"""
    blades = [(-0.16, 0.02, 0.26, 10), (0.10, 0.10, 0.34, -18), (0.20, -0.08, 0.22, 32), (-0.06, -0.16, 0.20, -28)]
    for i, (dx, dy, h, lean) in enumerate(blades):
        bx, by = x + dx * s, y + dy * s
        w = 0.042 * s
        ang = D(lean)
        tx, ty = math.cos(ang) * w, math.sin(ang) * w
        px, py = -math.sin(ang) * w, math.cos(ang) * w
        apex = (bx + math.sin(ang) * h * s * 0.42, by + math.sin(ang) * h * s * 0.20, z + h * s)
        verts = [(bx + tx, by + ty, z), (bx - tx, by - ty, z), (bx + px, by + py, z), apex]
        AP.mesh(b, "%s_%d" % (name, i), verts, [(0, 1, 3), (1, 2, 3), (2, 0, 3), (0, 2, 1)], mat, recalc=True)


def _bush(b, name, x, y, z, r=0.34, h=0.42, mat="moss"):
    rings = []
    for rr, zz in ((r * 0.52, 0.0), (r, h * 0.36), (r * 0.88, h * 0.76), (r * 0.40, h)):
        rings.append([(x + rr * math.cos(TAU * i / 7 + 0.3), y + rr * math.sin(TAU * i / 7 + 0.3), z + zz) for i in range(7)])
    AP.loft(b, name, rings, mat, caps=True)


# ===========================================================================
# 礼拜堂主构造
# ===========================================================================

def build_chapel():
    b = BP.ArchBuilder("礼拜堂", "CH")
    TOP = BP.build_grounded_courtyard(
        b, -6.80, 6.80, -6.60, 6.80, top=0.22, thick=0.22, earth_inset=0.26,
        earth_top=0.06, curb=0.15, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------------------------------------------------------------
    # 基本控制尺寸
    # ---------------------------------------------------------------------
    NCX = 0.15
    NX0, NX1 = -1.75, 2.05
    NF, NB = 3.20, -4.10          # 中殿前墙外皮 / 后墙
    EAVE = TOP + 5.25
    RIDGE = TOP + 8.72
    CYC = (NF + NB) * 0.5

    # 钟楼（左前）
    TXC, TYC = -3.29, 2.65
    TH = 1.47
    TYF, TYB = TYC + TH, TYC - TH
    TXR, TXL = TXC + TH, TXC - TH
    Z_SH_BOT = TOP + 1.02
    Z_SH_TOP = TOP + 7.56
    Z_BEL_TOP = TOP + 9.44
    Z_CORN = TOP + 9.60

    # 右翼（横厅）
    TRX0, TRX1 = 2.05, 4.42
    TRY0, TRY1 = -2.05, 0.85
    TRYC = -0.60
    TR_EAVE = TOP + 4.72
    TR_RIDGE = TOP + 7.18

    # 后殿（五面半八角）
    APC, APY = NCX, NB
    AP_R = 1.95
    AP_N = 5
    AP_APOT = AP_R * math.cos(math.pi / AP_N)

    # =====================================================================
    # A. 场地：前庭院铺石 + 中轴石径 + 侧径 + 草皮 / 花圃 / 墓园
    # =====================================================================
    # 前院石板广场（梯形，轴向正对殿门）
    ground_poly(b, "forecourt_paving", [
        (-2.35, 4.55), (2.42, 4.55), (2.95, 5.25), (2.72, 6.38), (-2.62, 6.38), (-2.92, 5.25)
    ], TOP + 0.013, "paving")
    # 中轴仪式石径（较浅的一档，直达阶前）
    ground_poly(b, "forecourt_axis", [
        (NCX - 0.86, 4.64), (NCX + 0.86, 4.64), (NCX + 0.98, 6.34), (NCX - 0.98, 6.34)
    ], TOP + 0.017, "limestone")
    for k, yy in enumerate((5.05, 5.52, 5.99)):
        b.boxz("axis_joint_%d" % k, NCX, yy, TOP + 0.015, TOP + 0.037, 1.86 + k * 0.06, 0.050, "limestone_mid")
    # 侧径：前院 → 右翼前庭 → 绕向东侧
    ground_poly(b, "east_path", [
        (2.32, 4.52), (3.10, 4.82), (4.10, 4.65), (4.95, 3.95), (5.30, 2.85), (4.78, 2.05),
        (3.92, 2.06), (3.30, 2.78), (2.68, 3.35), (2.20, 4.02)
    ], TOP + 0.013, "paving")
    ground_poly(b, "east_path_outer", [
        (4.56, 4.30), (5.42, 4.12), (6.10, 3.25), (6.05, 1.60), (5.52, 0.72), (5.02, 0.92),
        (5.12, 2.55), (4.82, 3.52)
    ], TOP + 0.012, "paving")
    # 后殿外缘圣所草带与泥地
    ground_poly(b, "apse_moss", [
        (-2.78, -2.25), (-2.55, -4.35), (-1.62, -5.62), (0.15, -6.22), (1.98, -5.58), (2.92, -4.30),
        (2.76, -2.25), (1.86, -2.55), (0.15, -2.72), (-1.65, -2.52)
    ], TOP + 0.012, "moss_dark")
    ground_poly(b, "apse_gravel", [
        (-1.18, -2.28), (-0.96, -3.75), (-0.35, -5.22), (0.34, -5.58), (0.88, -4.78), (0.72, -3.35),
        (0.52, -2.36)
    ], TOP + 0.015, "earth")
    # 右后墓园草地
    ground_poly(b, "graveyard_moss", [
        (4.62, -0.15), (5.62, -0.32), (6.26, -1.15), (6.32, -3.05), (5.72, -4.42), (4.74, -4.18),
        (4.28, -3.05), (4.66, -1.85)
    ], TOP + 0.013, "moss_dark")
    # 草坪 / 花圃（前院两翼）
    ground_poly(b, "garden_left", [(-4.98, 4.98), (-3.22, 4.88), (-3.02, 5.65), (-4.22, 6.15), (-5.12, 5.72)],
                TOP + 0.013, "moss_dark")
    ground_poly(b, "garden_right", [(3.02, 5.10), (4.58, 5.04), (5.08, 5.52), (4.62, 6.02), (3.26, 5.98)],
                TOP + 0.013, "moss_dark")
    ground_poly(b, "tower_apron", [(-5.05, 1.06), (-4.35, 0.76), (-2.20, 0.85), (-1.76, 1.42), (-2.28, 2.02),
                                    (-3.10, 2.72), (-4.35, 2.52), (-5.15, 2.02)], TOP + 0.012, "paving")

    # 前院石凳（左侧花圃前）
    b.boxz("bench_slab", -3.28, 4.58, TOP + 0.36, TOP + 0.48, 1.48, 0.48, "limestone", bevel=0.03)
    for sx in (-1, 1):
        b.boxz("bench_leg_%d" % (sx + 1), -3.28 + sx * 0.52, 4.58, TOP, TOP + 0.37, 0.26, 0.42, "limestone_mid", bevel=0.025)

    # =====================================================================
    # B. 中殿（主堂）：石墙 + 大坡石板瓦顶 + 山墙 + 玫瑰窗 + 尖拱双扇殿门
    # =====================================================================
    # 后墙（面向后殿，被后殿遮住大半）
    b.boxz("nave_back_plinth", NCX, NB + 0.14, TOP, TOP + 0.86, NX1 - NX0 + 0.14, 0.40, "limestone_mid", bevel=0.03)
    b.boxz("nave_back_wall", NCX, NB + 0.15, TOP + 0.84, EAVE, NX1 - NX0, 0.30, "limestone", bevel=0.025)
    # 前立面：石基 + 石墙
    b.boxz("nave_front_plinth", NCX, NF - 0.16, TOP, TOP + 0.92, NX1 - NX0 + 0.16, 0.44, "limestone_mid", bevel=0.032)
    b.boxz("nave_front_wall", NCX, NF - 0.15, TOP + 0.90, EAVE, NX1 - NX0, 0.30, "limestone", bevel=0.026)
    # 前山墙（石灰岩）
    AP.thick_poly(b, "nave_front_gable", [(NX0, EAVE - 0.06), (NCX, RIDGE - 0.08), (NX1, EAVE - 0.06)],
                  (NF - 0.15) - 0.15, (NF - 0.15) + 0.15, "limestone")
    # 侧墙（左右）
    b.boxz("nave_wall_r_plinth", NX1 - 0.15, CYC, TOP, TOP + 0.86, 0.40, NF - NB + 0.08, "limestone_mid", bevel=0.03)
    b.boxz("nave_wall_r", NX1 - 0.15, CYC, TOP + 0.84, EAVE, 0.30, NF - NB, "limestone", bevel=0.025)
    b.boxz("nave_wall_l_plinth", NX0 + 0.15, CYC, TOP, TOP + 0.86, 0.40, NF - NB + 0.08, "limestone_mid", bevel=0.03)
    b.boxz("nave_wall_l", NX0 + 0.15, CYC, TOP + 0.84, EAVE, 0.30, NF - NB, "limestone", bevel=0.025)

    # 屋面（脊沿 Y）
    b.roof_gable_y("nave_roof", NB - 0.38, NF + 0.44, NX0 - 0.46, NX1 + 0.46, NCX, EAVE - 0.02, RIDGE, 0.23,
                   "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("nave_ridge_cap", (NCX, NB - 0.44, RIDGE + 0.045), (NCX, NF + 0.50, RIDGE + 0.045), w=0.34, t=0.20,
                 mat="roof_edge", bevel=0.022)
    # 檐口压边 + 立缝瓦条（左右两坡各 3 道）
    for sx, xe in ((-1, NX0 - 0.44), (1, NX1 + 0.44)):
        AP.lbeam(b, "nave_eave_%d" % (sx + 1), (xe, NB - 0.38, EAVE - 0.10), (xe, NF + 0.44, EAVE - 0.10),
                 0.12, 0.21, "roof_edge", up="Z")
        AP.lbeam(b, "nave_barge_f_%d" % (sx + 1), (NCX, NF + 0.46, RIDGE + 0.03), (xe, NF + 0.46, EAVE - 0.015),
                 0.21, 0.17, "limestone_mid", up="Z", bevel=0.018)
        AP.lbeam(b, "nave_barge_b_%d" % (sx + 1), (NCX, NB - 0.40, RIDGE + 0.03), (xe, NB - 0.40, EAVE - 0.015),
                 0.19, 0.16, "limestone_mid", up="Z")
        for k, yy in enumerate((-2.85, -1.05, 0.80, 2.35)):
            AP.lbeam(b, "nave_rib_%d_%d" % (sx + 1, k), (NCX, yy, RIDGE + 0.035), (xe, yy, EAVE + 0.035),
                     0.060, 0.048, "roof_edge", up="Z")
    # 前山墙顶石十字（金）
    _gold_cross(b, "nave_gable_cross", NCX, NF + 0.02, RIDGE - 0.02, h=0.86, rod=0.10, arm=0.50, orb=0.16)

    # ---- 前立面扶壁 + 小尖塔 ----
    for sx, bx in ((-1, -1.66), (1, 2.00)):
        _buttress_y(b, "front_butt_%d" % (sx + 1), bx, NF, TOP + 0.86, 4.06, w=0.44, proj=0.54, mat="limestone_mid")
        _pinnacle(b, "front_pinn_%d" % (sx + 1), bx, NF + 0.13, TOP + 4.92, s=0.88, mat="limestone_mid")

    # ---- 前立面尖拱殿门（双石套 + 金线 + 蓝漆木门） ----
    Z0 = TOP + 0.16
    ZS = TOP + 2.20
    RISE = 0.86
    DW = 0.84
    Mp = Matrix.Translation((NCX, NF, 0.0))
    AP.arch_band(b, "portal_outer", DW, Z0, ZS, RISE, 0.28, 0.48, "limestone_mid", M=Mp,
                 pointed=0.55, n=5, y_back=-0.22, y_front=0.32, bevel=0.024)
    AP.arch_band(b, "portal_inner", DW - 0.02, Z0, ZS, RISE, 0.14, 0.24, "limestone", M=Mp,
                 pointed=0.55, n=5, y_back=0.20, y_front=0.44, bevel=0.020)
    AP.arch_band(b, "portal_gold", DW - 0.055, Z0, ZS + 0.005, RISE - 0.01, 0.040, 0.12, "team_trim", M=Mp,
                 pointed=0.55, n=5, y_back=0.38, y_front=0.485)
    # 拱心石（小三角尖饰）
    AP.diamond(b, "portal_key", (NCX, NF + 0.47, ZS + RISE + 0.27), (0.20, 0.20, 0.30), "gold")
    # 深色门洞
    ap_dark = AP.arch_pts(DW - 0.02, Z0, ZS, RISE - 0.01, 5, 0.55)
    AP.thick_poly(b, "portal_dark", [(NCX + x, z) for x, z in ap_dark], NF - 0.28, NF - 0.05, "void")
    # 蓝漆门扇（尖拱整片）+ 金边 + 木压条 + 金铰带
    ap_door = AP.arch_pts(DW - 0.075, Z0 + 0.015, ZS, RISE - 0.025, 5, 0.55)
    AP.thick_poly(b, "portal_door_blue", [(NCX + x, z) for x, z in ap_door], NF - 0.035, NF + 0.085, "team", bevel=0.018)
    yd = NF + 0.092
    # 中缝木压条 + 木踢脚 + 横带
    AP.lbox(b, "door_astragal", (NCX, yd + 0.020, (Z0 + ZS + RISE) * 0.5 - 0.02), (0.080, 0.055, ZS + RISE - Z0 - 0.10),
            "wood_dark", bevel=0.012)
    AP.lbox(b, "door_kick", (NCX, yd + 0.012, Z0 + 0.11), (2 * DW - 0.30, 0.050, 0.20), "wood_dark", bevel=0.016)
    for k, zz in enumerate((TOP + 0.86, TOP + 1.60, TOP + 2.34)):
        hw = (DW - 0.16) if zz < ZS else (DW - 0.42)
        AP.lbox(b, "door_rail_%d" % k, (NCX, yd + 0.010, zz), (2 * hw, 0.042, 0.070), "wood_dark")
    for sx in (-1, 1):
        # 竖向木板压条（每扇两条）
        AP.lbox(b, "door_batten_a_%d" % (sx + 1), (NCX + sx * 0.34, yd + 0.012, TOP + 1.38), (0.055, 0.040, 2.28), "wood_dark")
        AP.lbox(b, "door_batten_b_%d" % (sx + 1), (NCX + sx * 0.60, yd + 0.014, TOP + 1.14), (0.050, 0.038, 1.80), "wood_dark")
        # 金铰带（三道，末端菱饰）
        for k, zz in enumerate((TOP + 0.64, TOP + 1.36, TOP + 2.08)):
            AP.lbox(b, "door_strap_%d_%d" % (sx + 1, k), (NCX + sx * 0.39, yd + 0.035, zz), (0.58, 0.036, 0.066),
                    "team_trim", bevel=0.010)
            AP.diamond(b, "door_strap_tip_%d_%d" % (sx + 1, k), (NCX + sx * 0.115, yd + 0.050, zz),
                       (0.115, 0.050, 0.115), "team_trim")
        # 金门环
        AP.lcylinder(b, "door_ring_plate_%d" % (sx + 1), (NCX + sx * 0.20, yd + 0.050, TOP + 1.48), 0.085, 0.045,
                     "wood_dark", axis="Y", segs=8)
        AP.lcylinder(b, "door_ring_%d" % (sx + 1), (NCX + sx * 0.20, yd + 0.072, TOP + 1.41), 0.115, 0.042,
                     "gold", axis="Y", segs=10)
        AP.lcylinder(b, "door_ring_in_%d" % (sx + 1), (NCX + sx * 0.20, yd + 0.095, TOP + 1.41), 0.066, 0.032,
                     "void", axis="Y", segs=8)

    # ---- 三级石阶 + 蓝金地毯（由殿门直下前院中轴） ----
    ST_W = (3.02, 3.44, 3.86)
    ST_Z = (TOP + 0.185, TOP + 0.112, TOP + 0.048)
    ST_Y = (NF + 0.36, NF + 0.80, NF + 1.24)
    ST_D = (0.74, 0.52, 0.46)
    for k in range(3):
        b.boxz("step_%d" % k, NCX, ST_Y[k], TOP, ST_Z[k], ST_W[k], ST_D[k], "limestone" if k % 2 else "limestone_mid",
               bevel=0.028)
        # 地毯层
        b.boxz("runner_%d" % k, NCX, ST_Y[k], ST_Z[k], ST_Z[k] + 0.020, 0.66, ST_D[k] - 0.03, "team")
        for sx in (-1, 1):
            b.boxz("runner_edge_%d_%d" % (k, sx + 1), NCX + sx * 0.322, ST_Y[k], ST_Z[k] + 0.002, ST_Z[k] + 0.028,
                   0.048, ST_D[k] - 0.02, "team_trim")
    # 阶梯两侧抱鼓石/矮墩
    for sx in (-1, 1):
        b.boxz("step_cheek_%d" % (sx + 1), NCX + sx * 1.62, NF + 0.38, TOP, TOP + 0.44, 0.40, 0.82, "limestone_mid", bevel=0.03)
        b.boxz("step_cheek_cap_%d" % (sx + 1), NCX + sx * 1.62, NF + 0.38, TOP + 0.42, TOP + 0.54, 0.52, 0.94, "limestone", bevel=0.025)

    # ---- 玫瑰窗 + 山墙三叶小圆窗 ----
    RZ = TOP + 6.72
    AP.rose_window(b, "rose_window", (NCX, NF + 0.012, RZ), 0.92, yaw=AP.FACE_Y, frame_mat="limestone_mid",
                   outer_band=0.24, petals=8, depth=0.20, recess_mat="roof_edge", trim_mat="gold")
    # 山墙小圆窗（金环 + 象牙/琥珀光）
    zt = TOP + 8.18
    AP.lcylinder(b, "gable_trefoil_ring", (NCX, NF + 0.020, zt), 0.255, 0.11, "limestone_mid", axis="Y", segs=10, bevel=0.015)
    AP.lcylinder(b, "gable_trefoil_dark", (NCX, NF + 0.070, zt), 0.175, 0.06, "roof_edge", axis="Y", segs=10)
    AP.lcylinder(b, "gable_trefoil_glass", (NCX, NF + 0.105, zt), 0.120, 0.04, "glass_ivory", axis="Y", segs=8)
    for k in range(3):
        a = TAU * k / 3 + math.pi / 2
        AP.lcylinder(b, "gable_trefoil_lobe_%d" % k, (NCX + 0.17 * math.cos(a), NF + 0.080, zt + 0.17 * math.sin(a)),
                     0.075, 0.045, "glass_amber", axis="Y", segs=8)

    # ---- 前立面垂旗（殿门两侧，蓝金尖尾） + 壁灯 ----
    for sx, fx, lgx in ((-1, -1.22, -1.215), (1, 1.52, 1.515)):
        AP.build_banner_y(b, "front_banner_%d" % (sx + 1), fx, NF + 0.080, TOP + 4.48, 0.42, 1.16,
                          mat="team", trim="team_trim", thickness=0.050, emblem=True)
        AP.lbeam(b, "front_banner_arm_%d" % (sx + 1), (fx - 0.32, NF + 0.125, TOP + 4.55),
                 (fx + 0.32, NF + 0.125, TOP + 4.55), 0.050, 0.050, "iron", up="Z")
        # 壁灯（金/铁臂 + 暖光）
        AP.lbeam(b, "front_lamp_arm_%d" % (sx + 1), (lgx, NF + 0.04, TOP + 2.62), (lgx, NF + 0.44, TOP + 2.62),
                 0.065, 0.065, "iron", up="Z")
        AP.lbeam(b, "front_lamp_hang_%d" % (sx + 1), (lgx, NF + 0.38, TOP + 2.62), (lgx, NF + 0.38, TOP + 2.46),
                 0.040, 0.040, "iron", up="Z")
        BP.build_lantern(b, "front_lamp_%d" % (sx + 1), lgx, NF + 0.38, TOP + 2.20, size=0.20, h=0.27)

    # ---- 中殿下部尖拱彩窗（右侧受光面 + 左侧完整） ----
    for k, yy in enumerate((2.24, 1.20)):
        AP.gothic_window(b, "nave_win_r_%d" % k, (NX1 + 0.005, yy, TOP + 2.28), 0.46, 1.56, yaw=AP.FACE_X,
                         glass="amber_ivory" if k == 0 else "blue_amber", frame_mat="limestone_mid",
                         frame_band=0.135, pointed=0.52, depth=0.16, sill=True)
    AP.gothic_window(b, "nave_win_r_back", (NX1 + 0.005, -2.95, TOP + 2.28), 0.50, 1.66, yaw=AP.FACE_X,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.14, pointed=0.52, depth=0.16, sill=True)
    for k, yy in enumerate((1.90, -0.62, -2.85)):
        AP.gothic_window(b, "nave_win_l_%d" % k, (NX0 - 0.005, yy, TOP + 2.28), 0.48, 1.60, yaw=AP.FACE_NEG_X,
                         glass="amber_ivory" if k % 2 else "blue_amber", frame_mat="limestone_mid",
                         frame_band=0.135, pointed=0.52, depth=0.16, sill=True)
    # 侧扶壁
    for k, yy in enumerate((2.92, 0.93, -2.16, -3.90)):
        _buttress_x(b, "nave_butt_r_%d" % k, NX1, yy, TOP + 0.86, 3.55 if k not in (1, 2) else 3.20,
                    w=0.44, proj=0.50, mat="limestone_mid")
    for k, yy in enumerate((2.92, -0.20, -2.25)):
        _buttress_x(b, "nave_butt_l_%d" % k, NX0, yy, TOP + 0.86, 3.45, w=0.44, proj=0.46, mat="limestone_mid")

    # =====================================================================
    # C. 左前钟楼：方石塔 + 尖拱钟室 + 蓝釉尖塔 + 金十字
    # =====================================================================
    # 塔身基座与石身
    b.boxz("tw_plinth", TXC, TYC, TOP, TOP + 1.00, 3.28, 3.28, "limestone_mid", bevel=0.035)
    b.boxz("tw_plinth_cap", TXC, TYC, TOP + 0.94, TOP + 1.10, 3.14, 3.14, "limestone", bevel=0.028)
    b.boxz("tw_shaft", TXC, TYC, Z_SH_BOT, Z_SH_TOP, 2.94, 2.94, "limestone", bevel=0.026)
    # 与中殿交接处的石扶垛（遮缝并强化阴影线）
    b.boxz("tw_link_butt", -1.79, 2.22, TOP, TOP + 4.44, 0.30, 1.86, "limestone_mid", bevel=0.025)
    b.boxz("tw_link_cap", -1.79, 2.22, TOP + 4.34, TOP + 4.56, 0.38, 1.96, "limestone", bevel=0.022)
    # 四角隅石墩（上下两段）+ 腰线 / 顶檐
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = TXC + sx * (TH - 0.14), TYC + sy * (TH - 0.14)
            b.boxz("tw_corner_%d_%d_lo" % (sx + 1, sy + 1), cx, cy, TOP, TOP + 1.06, 0.56, 0.56, "limestone_mid", bevel=0.03)
            b.boxz("tw_corner_%d_%d" % (sx + 1, sy + 1), cx, cy, TOP + 1.02, TOP + 5.90, 0.45, 0.45, "limestone_mid", bevel=0.026)
            b.boxz("tw_corner_cap_%d_%d" % (sx + 1, sy + 1), cx, cy, TOP + 5.82, TOP + 6.04, 0.52, 0.52, "limestone", bevel=0.022)
            # 上部收分小墩
            b.boxz("tw_corner_up_%d_%d" % (sx + 1, sy + 1), cx, cy, TOP + 6.00, TOP + 7.30, 0.36, 0.36, "limestone_mid", bevel=0.022)
    b.boxz("tw_band_mid", TXC, TYC, TOP + 3.92, TOP + 4.10, 3.06, 3.06, "limestone_mid", bevel=0.022)
    b.boxz("tw_band_upper", TXC, TYC, TOP + 6.26, TOP + 6.42, 3.04, 3.04, "limestone", bevel=0.020)
    b.boxz("tw_cornice_1", TXC, TYC, Z_SH_TOP - 0.18, Z_SH_TOP + 0.04, 3.22, 3.22, "limestone_mid", bevel=0.03)
    b.boxz("tw_cornice_2", TXC, TYC, Z_SH_TOP + 0.02, Z_SH_TOP + 0.16, 3.06, 3.06, "limestone", bevel=0.022)
    # 石窗：右面小尖窗 + 大彩窗；正面下小窗 + 大双联彩窗
    AP.gothic_window(b, "tw_win_r_small", (TXR + 0.005, 2.46, TOP + 2.42), 0.46, 1.04, yaw=AP.FACE_X,
                     glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.135, pointed=0.55, depth=0.16, sill=True)
    AP.gothic_window(b, "tw_win_r_big", (TXR + 0.005, 2.64, TOP + 4.30), 0.64, 1.80, yaw=AP.FACE_X,
                     glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.16, pointed=0.55, depth=0.18, sill=True)
    AP.gothic_window(b, "tw_win_f_small", (TXC, TYF + 0.005, TOP + 2.36), 0.44, 1.02, yaw=AP.FACE_Y,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.13, pointed=0.55, depth=0.15, sill=True)
    AP.gothic_window(b, "tw_win_f_big", (TXC, TYF + 0.005, TOP + 4.26), 0.94, 1.78, yaw=AP.FACE_Y,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.17, pointed=0.55, depth=0.20,
                     sill=True, double=True)
    # 钟楼右面蓝金垂旗（高窗上方）
    Mtb = Matrix.Translation((TXR + 0.040, 2.64, 0.0)) @ Matrix.Rotation(D(-90.0), 4, "Z")
    AP.build_banner_y(b, "tw_banner", 0.0, 0.0, TOP + 7.28, 0.42, 1.00, mat="team", trim="team_trim",
                      thickness=0.050, emblem=True, M=Mtb)
    AP.lbeam(b, "tw_banner_arm", (-0.34, 0.065, TOP + 7.34), (0.34, 0.065, TOP + 7.34), 0.052, 0.052, "iron", up="Z", M=Mtb)
    # 钟楼正面入口小尖拱门（基座处 + 蓝门）
    # （在主门左侧形成第二个人行入口，尺度克制）
    Z0T, ZST, RT, DWT = TOP + 0.16, TOP + 1.42, 0.48, 0.42
    Mtf = Matrix.Translation((TXC - 0.05, TYF, 0.0))
    AP.arch_band(b, "tw_door_outer", DWT, Z0T, ZST, RT, 0.16, 0.26, "limestone_mid", M=Mtf,
                 pointed=0.55, n=4, y_back=-0.12, y_front=0.17, bevel=0.02)
    ap_td = AP.arch_pts(DWT - 0.03, Z0T + 0.01, ZST, RT - 0.02, 4, 0.55)
    AP.thick_poly(b, "tw_door_dark", [(TXC - 0.05 + x, z) for x, z in ap_td], TYF - 0.16, TYF - 0.03, "void")
    AP.thick_poly(b, "tw_door_blue", [(TXC - 0.05 + x, z) for x, z in ap_td], TYF - 0.03, TYF + 0.065, "team", bevel=0.015)
    AP.lbox(b, "tw_door_ast", (TXC - 0.05, TYF + 0.072, Z0T + 0.76), (0.048, 0.040, 1.44), "wood_dark")
    for k, zz in enumerate((Z0T + 0.30, Z0T + 0.82, Z0T + 1.30)):
        AP.lbox(b, "tw_door_strap_%d" % k, (TXC - 0.05, TYF + 0.090, zz), (0.62 if k < 2 else 0.42, 0.034, 0.055), "team_trim")
    b.boxz("tw_door_step", TXC - 0.05, TYF + 0.30, TOP, TOP + 0.105, 1.18, 0.52, "limestone_mid", bevel=0.028)
    AP.lcylinder(b, "tw_door_ring", (TXC + 0.09, TYF + 0.095, Z0T + 0.76), 0.085, 0.036, "gold", axis="Y", segs=8)
    # 钟楼基座小壁灯
    AP.lbeam(b, "tw_lamp_arm", (TXC - 0.66, TYF + 0.04, TOP + 2.26), (TXC - 0.66, TYF + 0.34, TOP + 2.26), 0.058, 0.058, "iron", up="Z")
    BP.build_lantern(b, "tw_lamp", TXC - 0.66, TYF + 0.34, TOP + 1.93, size=0.19, h=0.25)

    # ---- 钟室（四面尖拱敞开 + 角柱 + 低栏墙 + 暗内室 + 金钟） ----
    ZB0 = Z_SH_TOP + 0.14
    ZP_TOP = TOP + 7.80
    ZA_SPR = TOP + 8.62
    ZA_RISE = 0.58
    # 四角石柱（十字柱墩，方柱）
    CW = 0.46
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = TXC + sx * (TH - CW * 0.5 - 0.01), TYC + sy * (TH - CW * 0.5 - 0.01)
            b.boxz("bel_pier_%d_%d" % (sx + 1, sy + 1), cx, cy, ZB0 - 0.02, Z_BEL_TOP, CW, CW, "limestone", bevel=0.026)
            b.boxz("bel_pier_cap_%d_%d" % (sx + 1, sy + 1), cx, cy, Z_BEL_TOP - 0.10, Z_BEL_TOP + 0.08, CW + 0.10, CW + 0.10,
                   "limestone_mid", bevel=0.022)
    # 四面板：低栏墙 + 尖拱石套（四向开口）
    faces = (
        ("f", Matrix.Translation((TXC, TYC + TH, 0.0)) @ Matrix.Rotation(0.0, 4, "Z"), 0.0),
        ("r", Matrix.Translation((TXR, TYC, 0.0)) @ Matrix.Rotation(D(-90.0), 4, "Z"), 90.0),
        ("b", Matrix.Translation((TXC, TYC - TH, 0.0)) @ Matrix.Rotation(D(180.0), 4, "Z"), 180.0),
        ("l", Matrix.Translation((TXL, TYC, 0.0)) @ Matrix.Rotation(D(90.0), 4, "Z"), 270.0),
    )
    for tag, Mface, ang in faces:
        # 低栏墙（局部 x 沿面宽，局部 y 朝外，y=0 为外皮）
        AP.lbox(b, "bel_parapet_" + tag, (0.0, -0.14, (ZB0 + ZP_TOP) * 0.5), (2.14, 0.26, ZP_TOP - ZB0),
                "limestone_mid", M=Mface, bevel=0.024)
        AP.lbox(b, "bel_parapet_cap_" + tag, (0.0, -0.14, ZP_TOP + 0.035), (2.26, 0.34, 0.075), "limestone", M=Mface, bevel=0.02)
        # 尖拱石套（四条面都是通的；后/左即使背面也保持完整）
        AP.arch_band(b, "bel_arch_" + tag, 0.84, ZP_TOP + 0.03, ZA_SPR, ZA_RISE, 0.21, 0.30, "limestone", M=Mface,
                     pointed=0.55, n=4, y_back=-0.15, y_front=0.15, bevel=0.022)
        # 拱心金饰
        AP.diamond(b, "bel_key_" + tag, (0.0, 0.17, ZA_SPR + ZA_RISE + 0.17), (0.16, 0.10, 0.20), "team_trim", M=Mface)
    # 钟室内暗衬：只封背面 / 左面（从正面与右面拱洞望进去是深色背墙，金钟在中间可见；
    # 不能四面都封，否则内衬会变成挡在拱洞后的黑板，把钟完全遮住）
    for tag, Mface, ang in faces:
        if tag in ("b", "l"):
            AP.lbox(b, "bel_inner_" + tag, (0.0, -0.16, (ZB0 + Z_BEL_TOP) * 0.5), (2.16, 0.10, Z_BEL_TOP - ZB0 - 0.04),
                    "earth_dark", M=Mface)
    # 钟室天花板暗面 + 木梁
    b.boxz("bel_ceiling", TXC, TYC, TOP + 9.20, TOP + 9.30, 2.20, 2.20, "wood_dark")
    for k, yy in enumerate((-0.40, 0.40)):
        AP.lbox(b, "bel_yoke_%d" % k, (TXC, TYC + yy, TOP + 9.06), (1.42, 0.14, 0.18), "wood_dark", bevel=0.018)
    # 金钟（八边钟形 + 钟钮 + 钟舌），位于中心，从正面 / 右面拱洞可见
    BX, BY = TXC - 0.18, TYC + 0.50
    # 钟体降低 0.40 m：俯视机位下从尖拱开口能看到钟身（太高会被拱顶石遮住）
    prof = [(0.11, 8.54), (0.22, 8.52), (0.27, 8.38), (0.31, 8.15), (0.39, 7.92), (0.49, 7.80), (0.46, 7.75)]
    rings = []
    for rr, zz in prof:
        rings.append([(BX + rr * math.cos(TAU * k / 8 + 0.2), BY + rr * math.sin(TAU * k / 8 + 0.2), TOP + zz) for k in range(8)])
    AP.loft(b, "bell_gold", rings, "gold", caps=True)
    AP.lcylinder(b, "bell_crown", (BX, BY, TOP + 8.60), 0.12, 0.14, "gold", axis="Z", segs=8)
    AP.diamond(b, "bell_clapper", (BX, BY, TOP + 7.64), (0.15, 0.15, 0.24), "iron")
    AP.lcylinder(b, "bell_clapper_rod", (BX, BY, TOP + 7.96), 0.035, 0.52, "iron", axis="Z", segs=6)
    # 吊杆：从钟顶向上接到钟室顶梁（方木吊架）
    AP.lbox(b, "bell_hanger", (BX + 0.04, BY + 0.04, TOP + 8.83), (0.36, 0.16, 0.40), "wood_dark", bevel=0.018)
    # 钟室顶石檐（两级）+ 四角小尖塔
    b.boxz("bel_cornice_1", TXC, TYC, Z_BEL_TOP, Z_BEL_TOP + 0.18, 3.28, 3.28, "limestone_mid", bevel=0.032)
    b.boxz("bel_cornice_2", TXC, TYC, Z_BEL_TOP + 0.16, Z_BEL_TOP + 0.32, 3.10, 3.10, "limestone", bevel=0.025)
    for sx in (-1, 1):
        for sy in (-1, 1):
            _pinnacle(b, "bel_pinn_%d_%d" % (sx + 1, sy + 1), TXC + sx * 1.43, TYC + sy * 1.43, Z_BEL_TOP + 0.10,
                      s=0.96, mat="limestone_mid", cap_mat="roof_pale")

    # ---- 蓝釉八角尖塔（team 材质；整体蓝顶与石塔形成主色焦点） ----
    ZSP_R0 = Z_BEL_TOP + 0.30
    sp_prof = [(2.06, ZSP_R0), (1.88, ZSP_R0 + 0.38), (1.34, ZSP_R0 + 1.42), (0.60, ZSP_R0 + 2.86), (0.075, ZSP_R0 + 4.02)]
    sp_rings = []
    for ridx, (rr, zz) in enumerate(sp_prof):
        ring = []
        for k in range(8):
            a = D(22.5) + TAU * k / 8
            # 檐口轻微翘角，增强哥特尖顶的飞扶感
            zz2 = zz + (0.045 if ridx == 0 and k % 2 == 0 else 0.0)
            ring.append((TXC + rr * math.cos(a), TYC + rr * math.sin(a), zz2))
        sp_rings.append(ring)
    AP.loft(b, "spire_blue", sp_rings, "team", caps=True)
    # 檐口深色封边 + 8 条戗脊
    for k in range(8):
        j = (k + 1) % 8
        AP.lbeam(b, "spire_eave_%d" % k, sp_rings[0][k], sp_rings[0][j], 0.15, 0.16, "roof_edge", up="Z", bevel=0.014)
    apex_sp = (TXC, TYC, ZSP_R0 + 4.02)
    for k in range(8):
        a = D(22.5) + TAU * k / 8
        prev = (TXC + 1.88 * math.cos(a), TYC + 1.88 * math.sin(a), ZSP_R0 + 0.40)
        for q, (rr, dz) in enumerate(((1.34, 1.44), (0.60, 2.88), (0.06, 4.02))):
            nxt = (TXC + rr * math.cos(a), TYC + rr * math.sin(a), ZSP_R0 + dz)
            AP.lbeam(b, "spire_hip_%d_%d" % (k, q), prev, nxt, 0.095, 0.085, "roof_edge", up="Z")
            prev = nxt
    # 交叉金球 + 金十字
    AP.lcylinder(b, "spire_collar", (TXC, TYC, ZSP_R0 + 3.92), 0.20, 0.20, "roof_edge", axis="Z", segs=8)
    AP.diamond(b, "spire_orb", (TXC, TYC, apex_sp[2] + 0.10), (0.24, 0.24, 0.26), "gold")
    _gold_cross(b, "spire_cross", TXC, TYC, apex_sp[2] + 0.20, h=0.92, rod=0.10, arm=0.54, orb=0.16)

    # =====================================================================
    # D. 右翼横厅：石墙体量 + 大尖拱双联彩窗 + 山墙石十字 + 南墙尖窗
    # =====================================================================
    TRCX = (TRX0 + TRX1) * 0.5
    TRW = TRX1 - TRX0
    TRD = TRY1 - TRY0
    # 基座 + 墙身（实心盒，正面和侧面均干净）
    b.boxz("tr_plinth", TRCX, TRYC, TOP, TOP + 0.88, TRW + 0.12, TRD + 0.14, "limestone_mid", bevel=0.032)
    b.boxz("tr_body", TRCX, TRYC, TOP + 0.86, TR_EAVE, TRW, TRD, "limestone", bevel=0.026)
    # 东端山墙三角（+X 面）
    gable_yz(b, "tr_gable_e", TRX1 - 0.14, TRY0, TRY1, TRYC, TR_EAVE - 0.03, TR_RIDGE - 0.04, 0.28, "limestone")
    # 西端与中殿相接处补一块山墙（避免从上方看到空腔）
    gable_yz(b, "tr_gable_w", TRX0 + 0.12, TRY0, TRY1, TRYC, TR_EAVE - 0.03, TR_RIDGE - 0.10, 0.26, "limestone")
    # 横厅屋面（脊沿 X）
    b.roof_gable_x("tr_roof", TRX0 - 0.10, TRX1 + 0.44, TRY1 + 0.36, TRY0 - 0.36, TRYC, TR_EAVE - 0.02, TR_RIDGE, 0.22,
                   "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("tr_ridge_cap", (TRX0 - 0.04, TRYC, TR_RIDGE + 0.042), (TRX1 + 0.50, TRYC, TR_RIDGE + 0.042), w=0.32, t=0.19,
                 mat="roof_edge", bevel=0.022)
    AP.lbeam(b, "tr_eave_f", (TRX0 - 0.08, TRY1 + 0.35, TR_EAVE - 0.10), (TRX1 + 0.42, TRY1 + 0.35, TR_EAVE - 0.10),
             0.12, 0.21, "roof_edge", up="Z")
    AP.lbeam(b, "tr_eave_b", (TRX0 - 0.08, TRY0 - 0.35, TR_EAVE - 0.10), (TRX1 + 0.42, TRY0 - 0.35, TR_EAVE - 0.10),
             0.12, 0.21, "roof_edge", up="Z")
    # 东端封檐石条 + 屋面立缝
    for sy, ye in ((-1, TRY0 - 0.35), (1, TRY1 + 0.35)):
        AP.lbeam(b, "tr_barge_%d" % (sy + 1), (TRX1 + 0.43, TRYC, TR_RIDGE + 0.03), (TRX1 + 0.43, ye, TR_EAVE - 0.015),
                 0.20, 0.17, "limestone_mid", up="Z", bevel=0.018)
        for k, xx in enumerate((2.56, 3.42, 4.18)):
            AP.lbeam(b, "tr_rib_%d_%d" % (sy + 1, k), (xx, TRYC, TR_RIDGE + 0.035), (xx, ye, TR_EAVE + 0.030),
                     0.060, 0.048, "roof_edge", up="Z")
    # 东端山墙石十字
    _stone_cross(b, "tr_gable_cross", TRX1 - 0.05, TRYC, TR_RIDGE - 0.02, h=0.72, mat="limestone_mid", thick=0.12, width=0.46)
    # 东端两角扶壁 + 小尖塔
    for sy, by in ((-1, TRY0 + 0.14), (1, TRY1 - 0.14)):
        _buttress_x(b, "tr_butt_%d" % (sy + 1), TRX1, by, TOP + 0.86, 3.55, w=0.52, proj=0.56, mat="limestone_mid")
        _pinnacle(b, "tr_pinn_%d" % (sy + 1), TRX1 + 0.14, by, TOP + 4.40, s=0.90, mat="limestone_mid", cap_mat="roof_pale")
    # 南墙（朝 +Y）扶壁 + 尖窗 + 蓝旗
    _buttress_y(b, "tr_butt_f1", TRX0 + 0.42, TRY1, TOP + 0.86, 3.35, w=0.40, proj=0.44, mat="limestone_mid")
    _buttress_y(b, "tr_butt_f2", TRX1 - 0.40, TRY1, TOP + 0.86, 3.35, w=0.40, proj=0.44, mat="limestone_mid")
    AP.gothic_window(b, "tr_win_s", (3.24, TRY1 + 0.005, TOP + 2.20), 0.56, 1.72, yaw=AP.FACE_Y,
                     glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.15, pointed=0.55, depth=0.18, sill=True)
    AP.build_banner_y(b, "tr_banner", 3.84, TRY1 + 0.080, TOP + 3.92, 0.42, 1.06, mat="team", trim="team_trim",
                      thickness=0.050, emblem=True)
    AP.lbeam(b, "tr_banner_arm", (3.84 - 0.30, TRY1 + 0.125, TOP + 3.99), (3.84 + 0.30, TRY1 + 0.125, TOP + 3.99),
             0.050, 0.050, "iron", up="Z")
    # **东端大双联彩窗**（教堂最重要的彩色玻璃脸面，正对 +X 镜头）
    AP.gothic_window(b, "tr_big_window", (TRX1 + 0.005, TRYC, TOP + 2.12), 1.44, 3.44, yaw=AP.FACE_X,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.22, pointed=0.55, depth=0.27,
                     sill=True, double=True)
    # 彩窗下窗台石座 / 两侧细金线（小束带）
    for yy in (TRYC - 0.92, TRYC + 0.92):
        AP.lbox(b, "tr_window_jamb_gold", (TRX1 + 0.265, yy, TOP + 3.86), (0.035, 0.075, 2.86), "team_trim")

    # =====================================================================
    # E. 五面后殿：分面石墙 + 尖窗 + 半锥瓦顶 + 戗脊
    # =====================================================================
    angles = [math.pi + math.pi * k / AP_N for k in range(AP_N + 1)]
    Z_AP_PL = TOP + 0.68
    Z_AP_EAVE = TOP + 4.58
    for k in range(AP_N):
        a0, a1 = angles[k], angles[k + 1]
        _facet_wall(b, "apse_plinth_%d" % k, APC, APY, a0, a1, AP_R + 0.16, AP_R - 0.16, TOP, Z_AP_PL,
                    "limestone_mid")
        _facet_wall(b, "apse_wall_%d" % k, APC, APY, a0, a1, AP_R, AP_R - 0.28, Z_AP_PL - 0.02, Z_AP_EAVE, "limestone")
        # 檐口石带
        _facet_wall(b, "apse_cornice_%d" % k, APC, APY, a0, a1, AP_R + 0.12, AP_R - 0.16, Z_AP_EAVE - 0.12,
                    Z_AP_EAVE + 0.08, "limestone_mid")
        # 角部竖墩
        for vv, aa in ((k, a0),):
            px, py = APC + (AP_R + 0.02) * math.cos(aa), APY + (AP_R + 0.02) * math.sin(aa)
            AP.lbox(b, "apse_pier_%d" % k, (px, py, (Z_AP_PL + Z_AP_EAVE) * 0.5), (0.30, 0.34, Z_AP_EAVE - Z_AP_PL - 0.06),
                    "limestone_mid", rot=(0, 0, aa + math.pi / 2), bevel=0.022)
        # 每面尖拱彩窗（面法线 = 面中点角）
        am = 0.5 * (a0 + a1)
        ap_pt = AP_R * math.cos(math.pi / AP_N)
        yaw_deg = math.degrees(am) - 90.0
        ww, hh = (0.46, 1.64) if k not in (2,) else (0.56, 1.82)
        AP.gothic_window(b, "apse_win_%d" % k,
                         (APC + (ap_pt + 0.005) * math.cos(am), APY + (ap_pt + 0.005) * math.sin(am), TOP + 2.14),
                         ww, hh, yaw=yaw_deg, glass="blue_amber" if k % 2 == 0 else "amber_ivory",
                         frame_mat="limestone_mid", frame_band=0.13, pointed=0.50, depth=0.16, sill=True)
    # 后殿屋面：五面半锥（环放样；底盖弦落在中殿墙内）
    ap_ws = [0.02, 0.50, 1.0]
    ap_rings = []
    for u in ap_ws:
        ring = []
        for k in range(AP_N + 1):
            a = angles[k]
            rr = (AP_R + 0.20) * (1.0 - u * 0.985) + 0.075 * (1 - u)
            zz = Z_AP_EAVE + 0.02 + (TOP + 6.96 - (Z_AP_EAVE + 0.02)) * (u ** 0.95)
            ring.append((APC + rr * math.cos(a), APY + rr * math.sin(a), zz))
        ap_rings.append(ring)
    AP.loft(b, "apse_roof", ap_rings, "team", caps=True)
    # 后殿戗脊（六条） + 檐口封边（五段）
    for k in range(AP_N + 1):
        a = angles[k]
        p0 = (APC + (AP_R + 0.20) * math.cos(a), APY + (AP_R + 0.20) * math.sin(a), Z_AP_EAVE + 0.04)
        p1 = (APC + 1.05 * math.cos(a), APY + 1.05 * math.sin(a), TOP + 6.42)
        p2 = (APC + 0.08 * math.cos(a), APY + 0.08 * math.sin(a), TOP + 6.99)
        AP.lbeam(b, "apse_hip_%d_a" % k, p0, p1, 0.105, 0.095, "roof_edge", up="Z")
        AP.lbeam(b, "apse_hip_%d_b" % k, p1, p2, 0.090, 0.080, "roof_edge", up="Z")
        if k < AP_N:
            a2 = angles[k + 1]
            q0 = (APC + (AP_R + 0.20) * math.cos(a2), APY + (AP_R + 0.20) * math.sin(a2), Z_AP_EAVE + 0.04)
            AP.lbeam(b, "apse_eave_%d" % k, p0, q0, 0.13, 0.16, "roof_edge", up="Z", bevel=0.014)
    AP.diamond(b, "apse_finial", (APC, APY, TOP + 7.04), (0.19, 0.19, 0.25), "gold")

    # =====================================================================
    # F. 聖所花園：柏樹 / 灌木 / 野花 / 墓石 / 供燈
    # =====================================================================
    # 兩株柏樹（後殿兩翼，深綠柔和剪影）
    _cypress(b, "cypress_l", -2.58, -5.36, TOP + 0.01, height=3.18, r=0.50)
    _cypress(b, "cypress_r", 2.62, -5.28, TOP + 0.01, height=2.86, r=0.46)
    # 後殿腳花圃（小灌木球 + 花）
    for k, (bx, by, br, bh, bm) in enumerate((
            (-1.92, -3.16, 0.34, 0.38, "moss"), (1.94, -3.46, 0.38, 0.40, "moss"),
            (-1.36, -5.30, 0.32, 0.36, "moss"), (1.22, -5.36, 0.36, 0.38, "moss"))):
        rings = []
        for rr, zz in ((br * 0.50, 0.0), (br, bh * 0.38), (br * 0.86, bh * 0.76), (br * 0.38, bh)):
            rings.append([(bx + rr * math.cos(TAU * i / 7 + 0.3), by + rr * math.sin(TAU * i / 7 + 0.3), TOP + 0.02 + zz) for i in range(7)])
        AP.loft(b, "shrub_%d" % k, rings, bm, caps=True)
    for k, (fx, fy, fm) in enumerate(((-2.34, -2.76, "target_ivory"), (-2.12, -3.46, "team_trim"), (-1.86, -4.86, "target_ivory"),
                                      (2.18, -3.08, "team_trim"), (2.34, -4.02, "target_ivory"), (1.66, -5.20, "target_ivory"),
                                      (-1.30, -5.62, "target_ivory"), (0.96, -5.72, "team_trim"))):
        _flower(b, "apse_flower_%d" % k, fx, fy, TOP + 0.03, h=0.25 + 0.03 * (k % 3), mat=fm)
    # 前院兩翼花圃花叢
    for k, (fx, fy, fm) in enumerate(((-4.46, 5.12, "target_ivory"), (-4.18, 5.42, "team_trim"), (-3.78, 5.54, "target_ivory"),
                                      (-4.72, 5.58, "target_ivory"), (3.42, 5.36, "target_ivory"), (3.82, 5.22, "team_trim"),
                                      (4.26, 5.54, "target_ivory"), (4.74, 5.42, "target_ivory"))):
        _flower(b, "garden_flower_%d" % k, fx, fy, TOP + 0.03, h=0.27 + 0.025 * (k % 2), mat=fm)
    # 墓園：三塊低模墓碑 + 一座小石十字（右後草帶，朝 +X/+Y）
    graves = [
        ("grave_a", 4.72, -2.62, 0.82, 0.54, 0.13, -12.0, True),
        ("grave_b", 5.34, -2.92, 0.68, 0.46, 0.12, 8.0, False),
        ("grave_c", 5.02, -3.58, 0.92, 0.58, 0.14, -5.0, False),
        ("grave_d", 5.72, -3.72, 0.72, 0.48, 0.12, 14.0, True),
    ]
    for nm, gx, gy, gh, gw, gt, rz, with_cross in graves:
        AP.lbox(b, nm, (gx, gy, TOP + 0.04 + gh * 0.5), (gt, gw, gh), "limestone_mid", rot=(0, D(4.0), D(rz)), bevel=0.03)
        # 圓頂 / 尖頂石
        AP.lcylinder(b, nm + "_cap", (gx, gy, TOP + 0.04 + gh), gw * 0.44, gt, "limestone", axis="X", segs=8)
        AP.lbox(b, nm + "_base", (gx, gy, TOP + 0.05), (gt * 1.4, gw * 1.16, 0.10), "stone_mid", rot=(0, 0, D(rz)), bevel=0.025)
        if with_cross:
            _stone_cross(b, nm + "_cross", gx, gy - 0.01, TOP + 0.04 + gh + gw * 0.30, h=0.42, mat="limestone",
                         thick=0.075, width=0.26)
    # 墓園小花與草叢
    for k, (fx, fy) in enumerate(((4.56, -1.42), (5.20, -1.96), (5.86, -2.20), (5.62, -4.16), (4.58, -3.92))):
        _flower(b, "grave_flower_%d" % k, fx, fy, TOP + 0.03, h=0.23, mat="target_ivory" if k % 2 else "team_trim")
    # 花圃修剪灌木（前院兩翼 + 後殿腳）
    _bush(b, "garden_bush_l1", -4.52, 5.86, TOP + 0.02, r=0.34, h=0.44, mat="moss")
    _bush(b, "garden_bush_l2", -3.42, 5.86, TOP + 0.02, r=0.29, h=0.38, mat="moss")
    _bush(b, "garden_bush_r1", 3.34, 5.72, TOP + 0.02, r=0.28, h=0.38, mat="moss")
    _bush(b, "garden_bush_r2", 4.86, 5.62, TOP + 0.02, r=0.34, h=0.44, mat="moss")
    _bush(b, "garden_bush_t1", -4.82, 4.62, TOP + 0.02, r=0.26, h=0.34, mat="moss")
    # 草簇：沿花圃、墓園、後殿與廣場邊緣（低模，不遮建築）
    tufts = [
        (-4.86, 5.56, 0.95), (-4.16, 5.86, 0.80), (-3.10, 5.56, 0.90), (-2.92, 5.08, 0.76),
        (3.10, 5.52, 0.86), (3.72, 5.90, 0.78), (4.46, 5.84, 0.92), (5.10, 5.86, 0.82),
        (-2.62, -2.32, 0.90), (-2.86, -4.02, 0.96), (-1.86, -5.54, 0.84), (-0.86, -5.96, 0.80),
        (0.92, -6.04, 0.88), (2.14, -5.84, 0.82), (2.94, -4.72, 0.94), (3.02, -3.22, 0.80),
        (4.48, -1.42, 0.84), (5.16, -0.88, 0.78), (6.02, -1.52, 0.90), (6.24, -3.28, 0.86),
        (5.42, -4.34, 0.80), (4.34, -3.96, 0.76), (-5.86, 4.94, 0.86), (-6.20, 2.30, 0.78),
        (-4.92, 0.94, 0.78), (-1.48, 5.02, 0.72),
    ]
    for k, (tx, ty, ts) in enumerate(tufts):
        _tuft(b, "tuft_%d" % k, tx, ty, TOP + 0.012, s=ts)

    # 後殿供燈（小型石龕燈：暖光在後殿右後角，不搶主立面）
    AP.lcylinder(b, "votive_base", (3.04, -3.54, TOP + 0.22), 0.22, 0.44, "limestone_mid", axis="Z", segs=8, bevel=0.02)
    AP.lcylinder(b, "votive_cap", (3.04, -3.54, TOP + 0.55), 0.27, 0.09, "limestone", axis="Z", segs=8, bevel=0.018)
    AP.lbox(b, "votive_light", (3.04, -3.54, TOP + 0.66), (0.17, 0.17, 0.20), "glow")
    AP.lbox(b, "votive_roof", (3.04, -3.54, TOP + 0.80), (0.26, 0.26, 0.06), "roof_edge")
    return b
