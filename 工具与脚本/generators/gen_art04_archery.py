# -*- coding: utf-8 -*-
"""gen_art04_archery.py —— 靶场（ART_04）：蓝釉陡坡射术馆 + 三圆靶 + 高背挡箭墙 + 无院台。

设计取舍
--------
* 主体建筑：把 ART_03 的「单坡修械棚」升级为一座两层的联盟射术馆（石砌底层 + 木构上层 +
  蓝釉陡坡山墙屋顶，屋脊 9.85 m、金箭风标约 10.5 m），放在 +X 一侧（画面左），
  山墙朝 +Y，正面开门；它提供靶场原本缺失的垂直体量与阵营蓝主色面。
* 靶位：三面圆靶（主靶 R1.08 + 两侧 R0.84）全部留在馆体右侧的开放靶道上，馆体不遮靶；
  主靶后加高背挡箭墙与蓝釉压顶，靶面保持象牙/绯红对比，不把靶面刷成蓝色。
* 队色：馆体蓝顶 + 蓝门 + 蓝金垂旗、靶场射击线蓝扶手与蓝布挡帘、挡箭墙两端蓝布与蓝顶、
  右前蓝帆布军械棚；不靠加高旗杆。
* 地面：无院台；只保留馆门局部铺石、三条窄靶道踩痕、射击线踩实带与靶脚小片土痕。
"""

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
from gen_art03 import ground_poly, ground_disc, sag_rope  # noqa: E402

D = math.radians
TAU = math.tau


# ===========================================================================
# 靶 / 弓架 / 箭桶
# ===========================================================================

def _target(b, tag, center, R, segs, tilt, yaw, arrows, z_base=0.02, side_braces=True):
    """圆形靶：木盘边 + 象牙面 + 绯红环 + A 字木架 + 嵌入箭。"""
    cx, cy, cz = center
    ob = BP.disc_y("%s_%s_rim" % (b.prefix, tag), center, R * 1.055, 0.24, segs, b.m("wood_dark"),
                   tilt_deg=tilt, yaw_deg=yaw, back_cap=False)
    b.add(ob, tag + "_rim")
    plane = 0.123
    b.flat_disc(tag + "_face", center, R * 0.965, plane, segs, "target_ivory", tilt=tilt, yaw=yaw)
    b.flat_ring(tag + "_ring_out", center, R * 0.78, R * 0.955, plane + 0.009, segs, "target_red", tilt=tilt, yaw=yaw)
    b.flat_ring(tag + "_ring_mid", center, R * 0.43, R * 0.62, plane + 0.009, segs, "target_red", tilt=tilt, yaw=yaw)
    b.flat_disc(tag + "_bull", center, R * 0.235, plane + 0.010, segs, "target_red", tilt=tilt, yaw=yaw)
    b.flat_disc(tag + "_pin", center, R * 0.055, plane + 0.022, 8, "wood_dark", tilt=tilt, yaw=yaw)
    LM = BP.local_matrix(center, tilt, yaw)
    for sx in (-1, 1):
        top = LM @ Vector((sx * R * 0.70, -0.15, -R * 0.34))
        bx = cx + sx * R * 0.78
        by = cy + 0.08
        b.beam(tag + "_leg_f_%d" % (sx + 1), (bx, by, z_base), tuple(top), 0.16, 0.13, "wood_dark")
        if side_braces:
            top2 = LM @ Vector((sx * R * 0.86, -0.13, R * 0.42))
            b.beam(tag + "_leg_side_%d" % (sx + 1), (bx + sx * 0.40, cy - 0.34, z_base), tuple(top2), 0.11, 0.10, "wood_mid")
    back_top = LM @ Vector((0.0, -0.15, 0.10))
    b.beam(tag + "_leg_b", (cx, cy - 1.24, z_base), tuple(back_top), 0.16, 0.14, "wood_dark")
    b.beam(tag + "_brace", (cx - R * 0.68, cy + 0.02, z_base + 0.42), (cx + R * 0.68, cy + 0.02, z_base + 0.42),
           0.12, 0.10, "wood_mid")
    if side_braces:
        b.beam(tag + "_brace_b", (cx - R * 0.58, cy - 0.62, z_base + 0.34), (cx + R * 0.58, cy - 0.62, z_base + 0.34),
               0.10, 0.10, "wood_mid")
    nrm = (LM.to_3x3() @ Vector((0, 1, 0))).normalized()
    for i, (lx, lz, ln, fmat, dx) in enumerate(arrows):
        pf = LM @ Vector((lx * R, plane + 0.01, lz * R))
        nn = (nrm + Vector((dx, 0.0, 0.035 * (i - 1)))).normalized()
        BP.build_arrow_in_target(b, "%s_arr%d" % (tag, i), tuple(pf), tuple(nn), length=ln,
                                 shaft_mat="wood_warm", fletch_mat=fmat)


def _simple_barrel(b, name, x, y, z0, h=0.92, r=0.34, segs=8, mat="wood_warm", band="iron", phase=0.0):
    rings = [(r * 0.82, z0, x, y), (r, z0 + h * 0.20, x, y), (r * 1.03, z0 + h * 0.60, x, y), (r * 0.86, z0 + h, x, y)]
    b.lathe(name + "_body", rings, segs, mat, phase=phase)
    b.vcyl(name + "_band", x, y, z0 + h * 0.44, z0 + h * 0.54, r * 1.045, segs, band, phase=phase)


def _arrow_bundle(b, name, x, y, z0, n=5, spread=0.22, height=0.92):
    for i in range(n):
        a = TAU * i / max(1, n - 1) * 0.83
        p0 = (x + math.cos(a) * 0.07, y + math.sin(a) * 0.07, z0)
        p1 = (x + math.cos(a) * spread, y + math.sin(a) * spread, z0 + height + 0.09 * ((i % 3) - 1))
        b.beam("%s_shaft_%d" % (name, i), p0, p1, 0.040, 0.040, "wood_warm")
        nv = (Vector(p1) - Vector(p0)).normalized()
        q0 = Vector(p1) - nv * 0.20
        q1 = Vector(p1) - nv * 0.03
        fm = "team" if i % 3 == 0 else ("target_ivory" if i % 3 == 1 else "team_trim")
        b.beam("%s_f1_%d" % (name, i), tuple(q0), tuple(q1), 0.016, 0.13, fm, up="Z")
        b.beam("%s_f2_%d" % (name, i), tuple(q0), tuple(q1), 0.13, 0.016, fm, up="Z")


def _bow_rack(b, name, cx, cy, z0, top, yaw_deg=0.0):
    """靠墙/靠柱的立式弓架 + 三张弯弓。"""
    M = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(D(yaw_deg), 4, "Z")
    half = 0.86
    for sx in (-1, 1):
        px = sx * half
        AP.lbox(b, "%s_post_%d" % (name, sx + 1), (px, 0.0, (z0 + top) * 0.5), (0.12, 0.12, top - z0), "wood_dark", M=M, bevel=0.014)
        AP.lbox(b, "%s_foot_%d" % (name, sx + 1), (px, 0.0, z0 + 0.06), (0.34, 0.34, 0.12), "wood_dark", M=M)
    AP.lbox(b, name + "_bar", (0.0, 0.0, top - 0.06), (2 * half + 0.14, 0.11, 0.11), "wood_mid", M=M, bevel=0.014)
    AP.lbox(b, name + "_bar2", (0.0, 0.0, z0 + 0.42), (2 * half, 0.10, 0.09), "wood_mid", M=M)
    for bi, (ox, mat, h, sgn) in enumerate(((-0.52, "wood_warm", 1.18, 1), (0.0, "wood_dark", 1.26, -1), (0.52, "wood_warm", 1.14, 1))):
        pts = []
        for k in range(6):
            t = k / 5.0
            zz = top - 0.12 - t * h
            bx = ox + math.sin(math.pi * t) * 0.24 * sgn
            pts.append((bx, 0.11, zz))
        for k in range(5):
            AP.lbeam(b, "%s_bow_%d_%d" % (name, bi, k), pts[k], pts[k + 1], 0.062, 0.056, mat, M=M, up=None)
        AP.lbeam(b, "%s_string_%d" % (name, bi), pts[0], pts[-1], 0.022, 0.022, "site_rope", M=M, up=None)
        AP.lbeam(b, "%s_grip_%d" % (name, bi), pts[2], pts[3], 0.084, 0.075, "leather", M=M, up=None)


def _buttress_x(b, name, x_face, y, z0, h, w=0.42, proj=0.36):
    b.boxz(name + "_b0", x_face + proj * 0.42, y, z0, z0 + h * 0.52, proj, w * 1.10, "limestone_mid", bevel=0.028)
    b.boxz(name + "_b1", x_face + proj * 0.28, y, z0 + h * 0.50, z0 + h * 0.86, proj * 0.64, w * 0.90, "limestone", bevel=0.024)
    b.boxz(name + "_cap", x_face + proj * 0.24, y, z0 + h * 0.84, z0 + h, proj * 0.58, w * 1.02, "limestone_mid", bevel=0.022)


def _arrow_vane(b, name, x, y, z):
    """屋脊金箭风标：横杆 + 箭头/箭羽 + 中心轴（不用长杆）。"""
    AP.lcylinder(b, name + "_hub", (x, y, z), 0.12, 0.14, "roof_edge", axis="Z", segs=8)
    AP.lbox(b, name + "_shaft", (x, y, z + 0.22), (1.06, 0.055, 0.055), "gold", bevel=0.012)
    AP.thick_poly(b, name + "_tip", [(x + 0.50, z + 0.22), (x + 0.74, z + 0.22), (x + 0.55, z + 0.36)], y - 0.032, y + 0.032, "gold")
    AP.thick_poly(b, name + "_fletch_a", [(x - 0.50, z + 0.22), (x - 0.72, z + 0.22), (x - 0.54, z + 0.36)], y - 0.032, y + 0.032, "gold")
    AP.thick_poly(b, name + "_fletch_b", [(x - 0.50, z + 0.22), (x - 0.72, z + 0.22), (x - 0.54, z + 0.08)], y - 0.032, y + 0.032, "gold")


# ===========================================================================
# 靶场主构造
# ===========================================================================

def build_archery_range():
    b = BP.ArchBuilder("靶场", "AR")
    TOP = 0.0
    b.ground_platform = False

    # ---- 射术馆控制尺寸（-X 一侧 / 画面右；让开中央与 +X 靶道）----
    HX0, HX1 = -5.98, -2.95
    HY0, HY1 = -1.85, 4.42
    HCX = (HX0 + HX1) * 0.5        # -4.465
    HCY = (HY0 + HY1) * 0.5        # 1.285
    H_EAVE, H_RIDGE = 5.62, 9.86
    HW = HX1 - HX0

    # 三面靶的 x 位（从 -X 到 +X：靠馆侧靶 / 主靶 / 外侧靶）
    TX_C, TX_R, TX_L = 0.35, -2.08, 2.82

    # =====================================================================
    # A. 地面：无院台；三条窄靶道踩痕 + 射击线踩实带 + 馆门局部铺石 + 靶脚土痕
    # =====================================================================
    for k, (lx, w0, y0, y1) in enumerate(((TX_R, 0.58, -1.72, 2.04), (TX_C, 0.66, -1.62, 2.10), (TX_L, 0.58, -1.66, 2.06))):
        ground_poly(b, "lane_%d" % k, [(lx - w0 * 0.5, y0), (lx - w0 * 0.36, y1), (lx + w0 * 0.42, y1 + 0.10),
                                        (lx + w0 * 0.52, y0 + 0.18), (lx + w0 * 0.30, y0 - 0.16), (lx - w0 * 0.34, y0 - 0.10)],
                    TOP + 0.011, "sand")
        ground_poly(b, "lane_worn_%d" % k, [(lx - w0 * 0.22, y0 + 0.34), (lx - w0 * 0.18, y1 - 0.30),
                                             (lx + w0 * 0.20, y1 - 0.26), (lx + w0 * 0.22, y0 + 0.38)],
                    TOP + 0.017, "earth_dark")
    ground_poly(b, "shooting_strip", [
        (-2.92, 2.20), (3.40, 2.16), (3.48, 2.70), (3.26, 2.98), (-0.60, 3.02), (-2.72, 2.94), (-2.98, 2.56)
    ], TOP + 0.013, "earth_dark")
    for k, (tx, ty, tr) in enumerate(((TX_R, -2.64, 0.92), (TX_C, -2.92, 1.18), (TX_L, -2.60, 0.92))):
        pts = []
        for q in range(9):
            a = TAU * q / 9 + 0.25
            rr = tr * (0.92 + 0.10 * math.sin(q * 1.9 + k))
            pts.append((tx + rr * math.cos(a), ty + rr * math.sin(a) * 0.82))
        ground_poly(b, "target_apron_%d" % k, pts, TOP + 0.014, "earth")
    # 馆门前局部铺石 + 两块独立石板
    ground_poly(b, "hall_apron", [
        (HCX - 1.06, 4.58), (HCX + 1.06, 4.58), (HCX + 1.30, 4.96), (HCX + 0.92, 5.34),
        (HCX - 0.82, 5.30), (HCX - 1.22, 4.94)
    ], TOP + 0.012, "paving")
    for k, (sx, sy, sw, sd, rz) in enumerate(((HCX, 5.60, 1.26, 0.44, 2.0), (HCX + 0.06, 5.96, 1.02, 0.36, -3.0))):
        b.boxz("hall_slab_%d" % k, sx, sy, TOP + 0.002, TOP + 0.044, sw, sd, "limestone_mid" if k == 0 else "paving",
               rot=(0, 0, D(rz)), bevel=0.020)
    # 军械棚下踩实土（贴在馆体 +X 前角）
    ground_poly(b, "awning_floor", [
        (-2.92, 3.58), (-1.04, 3.52), (-0.98, 4.86), (-1.32, 5.10), (-2.72, 5.08), (-2.98, 4.70)
    ], TOP + 0.013, "earth")

    # =====================================================================
    # B. 射术馆：石砌底层 + 出挑木构上层 + 蓝釉陡坡山墙屋顶
    # =====================================================================
    b.boxz("hall_plinth", HCX, HCY, 0.0, 0.82, HW + 0.22, (HY1 - HY0) + 0.22, "limestone_mid", bevel=0.034)
    b.boxz("hall_ground", HCX, HCY, 0.78, 3.02, HW, HY1 - HY0, "limestone", bevel=0.026)
    b.boxz("hall_jetty", HCX, HCY, 2.98, 3.18, HW + 0.30, (HY1 - HY0) + 0.28, "wood_dark", bevel=0.022)
    for k, yy in enumerate((HY0 + 0.35, HY0 + 1.25, HY0 + 2.15, HY0 + 3.05, HY0 + 3.95, HY0 + 4.85)):
        AP.lbox(b, "hall_joist_%d" % k, (HX1 + 0.16, yy, 2.96), (0.42, 0.15, 0.16), "wood_dark", bevel=0.014)
    b.boxz("hall_upper", HCX, HCY, 3.14, H_EAVE + 0.05, HW + 0.08, (HY1 - HY0) + 0.08, "plaster", bevel=0.022)

    # ---- 正面（+Y）木构架 + 山墙 ----
    YF = HY1 + 0.075
    AP.lbox(b, "hall_tf_bot_f", (HCX, YF, 3.36), (HW + 0.22, 0.11, 0.19), "wood_dark", bevel=0.016)
    AP.lbox(b, "hall_tf_top_f", (HCX, YF, 5.44), (HW + 0.28, 0.11, 0.21), "wood_dark", bevel=0.016)
    for k, xx in enumerate((HX0 + 0.10, HCX - 0.66, HCX + 0.66, HX1 - 0.10)):
        AP.lbox(b, "hall_tf_post_f_%d" % k, (xx, YF, 4.40), (0.18, 0.11, 2.20), "wood_dark", bevel=0.014)
    for sx in (-1, 1):
        AP.lbeam(b, "hall_tf_knee_f_%d" % (sx + 1), (HCX + sx * 1.42, YF + 0.01, 3.56),
                 (HCX + sx * 0.98, YF + 0.01, 4.24), 0.09, 0.09, "wood_mid")
    for k, wx in enumerate((HCX - 0.34, HCX + 0.34)):
        AP.gothic_window(b, "hall_win_f_%d" % k, (wx, HY1 + 0.045, 3.68), 0.50, 1.22, yaw=AP.FACE_Y,
                         glass="amber_ivory" if k == 0 else "blue_amber", frame_mat="limestone_mid",
                         frame_band=0.120, pointed=0.50, depth=0.14, sill=True)
    # 正面山墙三角
    AP.thick_poly(b, "hall_gable_front", [(HX0 + 0.02, H_EAVE - 0.06), (HCX, H_RIDGE - 0.10), (HX1 - 0.02, H_EAVE - 0.06)],
                  HY1 - 0.05, HY1 + 0.12, "plaster")
    GY = HY1 + 0.135
    AP.lbox(b, "hall_gable_tie", (HCX, GY, H_EAVE + 0.06), (HW + 0.26, 0.15, 0.20), "wood_dark", bevel=0.018)
    for sx in (-1, 1):
        AP.lbeam(b, "hall_gable_rafter_%d" % (sx + 1), (HCX + sx * 1.42, GY, H_EAVE + 0.12), (HCX, GY, H_RIDGE - 0.20),
                 0.17, 0.13, "wood_dark")
    AP.lbox(b, "hall_gable_king", (HCX, GY, 7.48), (0.16, 0.12, 3.56), "wood_dark", bevel=0.014)
    AP.lbox(b, "hall_gable_collar", (HCX, GY, 7.12), (1.36, 0.13, 0.16), "wood_dark", bevel=0.014)
    AP.gothic_window(b, "hall_gable_win", (HCX, GY - 0.03, 5.98), 0.68, 1.42, yaw=AP.FACE_Y,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.145, pointed=0.52, depth=0.16, sill=True)
    # 山墙箭靶圆徽（金环 + 蓝底 + 象牙/绯红靶心）
    RZ = 8.24
    AP.lcylinder(b, "hall_roundel_rim", (HCX, GY + 0.055, RZ), 0.46, 0.12, "team_trim", axis="Y", segs=14, bevel=0.016)
    AP.lcylinder(b, "hall_roundel_blue", (HCX, GY + 0.105, RZ), 0.35, 0.08, "team", axis="Y", segs=14)
    AP.lcylinder(b, "hall_roundel_ivory", (HCX, GY + 0.140, RZ), 0.25, 0.045, "target_ivory", axis="Y", segs=14)
    AP.lcylinder(b, "hall_roundel_red", (HCX, GY + 0.160, RZ), 0.175, 0.030, "target_red", axis="Y", segs=12)
    AP.lcylinder(b, "hall_roundel_bull", (HCX, GY + 0.176, RZ), 0.078, 0.025, "target_ivory", axis="Y", segs=10)
    # 山墙金箭风标
    AP.diamond(b, "hall_finial_base", (HCX, HY1 + 0.28, H_RIDGE + 0.10), (0.19, 0.19, 0.22), "gold")
    AP.lcylinder(b, "hall_finial_rod", (HCX, HY1 + 0.28, H_RIDGE + 0.44), 0.040, 0.58, "iron", axis="Z", segs=6)
    _arrow_vane(b, "hall_arrow_vane", HCX, HY1 + 0.28, H_RIDGE + 0.62)

    # ---- +X 内侧立面（朝靶道，镜头可见）：木构架 + 窗 + 蓝金垂旗 ----
    XF = HX1 + 0.075
    AP.lbox(b, "hall_tf_bot_x", (XF, HCY, 3.36), (0.11, (HY1 - HY0) + 0.16, 0.19), "wood_dark", bevel=0.016)
    AP.lbox(b, "hall_tf_top_x", (XF, HCY, 5.44), (0.11, (HY1 - HY0) + 0.22, 0.21), "wood_dark", bevel=0.016)
    for k, yy in enumerate((HY0 + 0.14, HY0 + 1.48, HY0 + 2.86, HY0 + 4.24, HY1 - 0.12)):
        AP.lbox(b, "hall_tf_post_x_%d" % k, (XF, yy, 4.40), (0.11, 0.18, 2.20), "wood_dark", bevel=0.014)
    for k, wy in enumerate((HY0 + 2.14, HY0 + 3.56)):
        AP.gothic_window(b, "hall_win_x_%d" % k, (HX1 + 0.045, wy, 3.68), 0.56, 1.24, yaw=AP.FACE_X, glass="amber_ivory",
                         frame_mat="limestone_mid", frame_band=0.13, pointed=0.50, depth=0.14, sill=True)
    Mb = Matrix.Translation((HX1 + 0.085, HY0 + 2.84, 0.0)) @ Matrix.Rotation(D(-90.0), 4, "Z")
    AP.build_banner_y(b, "hall_side_banner", 0.0, 0.0, 4.94, 0.46, 1.12, mat="team", trim="team_trim",
                      thickness=0.050, emblem=True, M=Mb)
    AP.lbeam(b, "hall_side_banner_arm", (-0.34, 0.05, 5.00), (0.34, 0.05, 5.00), 0.052, 0.052, "iron", up="Z", M=Mb)
    # -X 外侧（远离主镜头）：简化木构 + 两窗，保证 360° 完整
    AP.lbox(b, "hall_tf_bot_out", (HX0 - 0.075, HCY, 3.36), (0.11, (HY1 - HY0) + 0.16, 0.19), "wood_dark")
    AP.lbox(b, "hall_tf_top_out", (HX0 - 0.075, HCY, 5.44), (0.11, (HY1 - HY0) + 0.22, 0.21), "wood_dark")
    for k, yy in enumerate((HY0 + 0.14, HY0 + 2.10, HY0 + 4.10, HY1 - 0.12)):
        AP.lbox(b, "hall_tf_post_out_%d" % k, (HX0 - 0.075, yy, 4.40), (0.11, 0.18, 2.20), "wood_dark")
    for k, wy in enumerate((HY0 + 1.28, HY0 + 3.10)):
        AP.gothic_window(b, "hall_win_out_%d" % k, (HX0 - 0.045, wy, 3.68), 0.56, 1.24, yaw=AP.FACE_NEG_X, glass="amber_ivory",
                         frame_mat="limestone_mid", frame_band=0.13, pointed=0.50, depth=0.14, sill=True)

    # ---- 蓝釉陡坡屋顶（脊沿 Y）----
    b.roof_gable_y("hall_roof", HY0 - 0.38, HY1 + 0.40, HX0 - 0.42, HX1 + 0.42, HCX, H_EAVE - 0.02, H_RIDGE, 0.23,
                   "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("hall_ridge_cap", (HCX, HY0 - 0.44, H_RIDGE + 0.05), (HCX, HY1 + 0.46, H_RIDGE + 0.05), w=0.32, t=0.19,
                 mat="roof_edge", bevel=0.022)
    for sx, xe in ((-1, HX0 - 0.42), (1, HX1 + 0.42)):
        AP.lbeam(b, "hall_eave_%d" % (sx + 1), (xe, HY0 - 0.38, H_EAVE - 0.10), (xe, HY1 + 0.40, H_EAVE - 0.10),
                 0.13, 0.21, "roof_edge", up="Z")
        AP.lbeam(b, "hall_barge_f_%d" % (sx + 1), (HCX, HY1 + 0.41, H_RIDGE + 0.03), (xe, HY1 + 0.41, H_EAVE - 0.015),
                 0.20, 0.16, "wood_dark", up="Z", bevel=0.016)
        AP.lbeam(b, "hall_barge_b_%d" % (sx + 1), (HCX, HY0 - 0.39, H_RIDGE + 0.03), (xe, HY0 - 0.39, H_EAVE - 0.015),
                 0.19, 0.16, "wood_dark", up="Z")
        for k, yy in enumerate((HY0 - 0.06, HY0 + 1.02, HY0 + 2.10, HY0 + 3.18, HY0 + 4.26, HY1 + 0.22)):
            AP.lbeam(b, "hall_rib_%d_%d" % (sx + 1, k), (HCX, yy, H_RIDGE + 0.035), (xe, yy, H_EAVE + 0.030),
                     0.060, 0.048, "roof_edge", up="Z")
    # 屋顶小老虎窗（+X 坡，朝靶道）
    DX, DY, DZ = HCX + 0.92, 1.15, 8.35
    b.boxz("hall_dormer_body", DX, DY, DZ - 0.52, DZ + 0.46, 0.92, 1.06, "plaster", bevel=0.020)
    b.roof_gable_y("hall_dormer_roof", DY - 0.64, DY + 0.68, DX - 0.64, DX + 0.64, DX, DZ + 0.32, DZ + 1.12, 0.13,
                   "team", bottom=False, bevel=0.018)
    AP.lbox(b, "hall_dormer_tie", (DX, DY + 0.56, DZ + 0.34), (1.02, 0.10, 0.12), "wood_dark")
    AP.gothic_window(b, "hall_dormer_win", (DX, DY + 0.535, DZ - 0.30), 0.42, 0.68, yaw=AP.FACE_Y,
                     glass="amber_ivory", frame_mat="wood_dark", frame_band=0.10, pointed=0.46, depth=0.10, sill=False)

    # ---- 底层石作：扶壁 / 尖窗 / 拱门 / 石阶 / 壁灯 ----
    for k, yy in enumerate((HY0 + 0.42, HY0 + 2.14, HY0 + 3.86)):
        _buttress_x(b, "hall_butt_x_%d" % k, HX1, yy, 0.80, 2.12, w=0.42, proj=0.36)
    for k, wy in enumerate((HY0 + 1.22, HY0 + 2.94)):
        AP.gothic_window(b, "hall_win_ground_x_%d" % k, (HX1 + 0.045, wy, 1.34), 0.56, 1.16, yaw=AP.FACE_X,
                         glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.135, pointed=0.50, depth=0.15, sill=True)
    # 正门：石拱套 + 蓝漆双扇门
    PX = HCX
    DW = 0.60
    Z0 = 0.14
    ZS = 1.92
    RISE = 0.64
    Mp = Matrix.Translation((PX, HY1, 0.0))
    AP.arch_band(b, "portal_outer", DW, Z0, ZS, RISE, 0.23, 0.28, "limestone_mid", M=Mp, pointed=0.30, n=4,
                 y_back=-0.14, y_front=0.20, bevel=0.020)
    AP.arch_band(b, "portal_inner", DW - 0.015, Z0, ZS, RISE, 0.12, 0.19, "limestone", M=Mp, pointed=0.30, n=4,
                 y_back=0.14, y_front=0.33, bevel=0.016)
    ap_dark = AP.arch_pts(DW - 0.03, Z0, ZS, RISE - 0.02, 4, 0.30)
    AP.thick_poly(b, "portal_dark", [(PX + x, z) for x, z in ap_dark], HY1 - 0.18, HY1 - 0.04, "void")
    ap_door = AP.arch_pts(DW - 0.06, Z0 + 0.04, ZS, RISE - 0.04, 4, 0.30)
    AP.thick_poly(b, "portal_door", [(PX + x, z) for x, z in ap_door], HY1 - 0.03, HY1 + 0.06, "wood_mid", bevel=0.018)
    yd = HY1 + 0.065
    AP.lbox(b, "portal_astragal", (PX, yd + 0.022, (Z0 + ZS + RISE) * 0.5), (0.060, 0.050, ZS + RISE - Z0 - 0.10), "wood_dark")
    for sx in (-1, 1):
        dxp = PX + sx * 0.29
        AP.lbox(b, "door_panel_low_%d" % (sx + 1), (dxp, yd + 0.022, 0.62), (0.34, 0.036, 0.66), "team", bevel=0.012)
        AP.lbox(b, "door_panel_low_t_%d" % (sx + 1), (dxp, yd + 0.044, 0.62), (0.22, 0.026, 0.52), "wood_mid")
        for kz in (-0.365, 0.365):
            AP.lbox(b, "door_panel_ht_%d_%d" % (sx + 1, 1 if kz > 0 else 0), (dxp, yd + 0.046, 0.62 + kz),
                    (0.38, 0.028, 0.044), "team_trim")
        ppts = [(dxp - 0.16, 1.15), (dxp + 0.16, 1.15), (dxp + 0.16, 1.64), (dxp, 1.82), (dxp - 0.16, 1.64)]
        AP.poly_local(b, "door_panel_up_%d" % (sx + 1), ppts, yd + 0.038, "team")
        AP.ribbon_strip(b, "door_panel_up_t_%d" % (sx + 1),
                        [(dxp - 0.17, yd + 0.050, 1.15), (dxp - 0.17, yd + 0.050, 1.64),
                         (dxp, yd + 0.050, 1.83), (dxp + 0.17, yd + 0.050, 1.64), (dxp + 0.17, yd + 0.050, 1.15)],
                        0.022, 0.026, "team_trim")
        for k, zz in enumerate((0.38, 0.94, 1.50)):
            AP.lbox(b, "door_strap_%d_%d" % (sx + 1, k), (PX + sx * 0.35, yd + 0.062, zz), (0.44, 0.032, 0.060), "iron", bevel=0.010)
        AP.lcylinder(b, "door_ring_base_%d" % (sx + 1), (PX + sx * 0.10, yd + 0.078, 1.02), 0.054, 0.040, "gold", axis="Y", segs=8)
        AP.lcylinder(b, "door_ring_%d" % (sx + 1), (PX + sx * 0.10, yd + 0.098, 0.96), 0.092, 0.034, "gold", axis="Y", segs=10)
    for k, (sy, topz, ww, dd, mt) in enumerate(((4.70, 0.18, 1.94, 0.54, "limestone_mid"),
                                                 (5.08, 0.11, 2.20, 0.44, "limestone"),
                                                 (5.42, 0.055, 2.44, 0.38, "limestone_mid"))):
        b.boxz("portal_step_%d" % k, PX, sy, 0.0, topz, ww, dd, mt, bevel=0.026)
    for sx in (-1, 1):
        lx = PX + sx * 0.92
        AP.lbeam(b, "portal_lamp_arm_%d" % (sx + 1), (lx, HY1 + 0.04, 2.56), (lx, HY1 + 0.38, 2.56), 0.068, 0.068, "iron", up="Z")
        AP.lbeam(b, "portal_lamp_hang_%d" % (sx + 1), (lx, HY1 + 0.33, 2.56), (lx, HY1 + 0.33, 2.43), 0.042, 0.042, "iron", up="Z")
        BP.build_lantern(b, "portal_lamp_%d" % (sx + 1), lx, HY1 + 0.33, 2.16, size=0.19, h=0.26)

    # =====================================================================
    # C. 挡箭墙（后挡，阶梯高度 + 石基 + 木墙 + 蓝釉压顶 + 蓝布/垂旗）
    # =====================================================================
    WALL_Y = -4.66
    BSX0, BSX1 = -2.62, 3.58
    b.boxz("bs_plinth", (BSX0 + BSX1) * 0.5, WALL_Y - 0.04, 0.0, 1.18, BSX1 - BSX0 + 0.10, 1.12, "limestone_mid", bevel=0.040)
    b.boxz("bs_plinth_cap", (BSX0 + BSX1) * 0.5, WALL_Y - 0.04, 1.14, 1.34, BSX1 - BSX0 + 0.18, 1.18, "limestone", bevel=0.032)
    for tag, x0, x1, ztop in (("l", BSX0, -0.82, 4.42), ("c", -0.82, 1.52, 5.05), ("r", 1.52, BSX1, 4.42)):
        cx, ww = (x0 + x1) * 0.5, x1 - x0
        b.boxz("bs_wall_%s" % tag, cx, WALL_Y - 0.02, 1.30, ztop, ww, 0.26, "wood_mid", bevel=0.022)
        zz = 1.90
        k = 0
        while zz < ztop - 0.25:
            AP.lbox(b, "bs_seam_%s_%d" % (tag, k), (cx, WALL_Y + 0.135, zz), (ww - 0.10, 0.05, 0.065), "wood_dark")
            zz += 0.68
            k += 1
        b.roof_gable_x("bs_coping_%s" % tag, x0 - 0.06, x1 + 0.06, WALL_Y + 0.42, WALL_Y - 0.40, WALL_Y - 0.02,
                       ztop + 0.02, ztop + 0.30, 0.12, "team", bottom=True, bevel=0.018)
        AP.lbox(b, "bs_coping_trim_%s" % tag, (cx, WALL_Y + 0.415, ztop - 0.005), (ww + 0.06, 0.06, 0.065), "team_trim")
    for k, px in enumerate((BSX0 + 0.04, -1.72, -0.82, TX_C, 1.52, 2.55, BSX1 - 0.04)):
        top = 5.18 if -0.9 < px < 1.6 else 4.58
        b.boxz("bs_post_%d" % k, px, WALL_Y + 0.24, 0.0, top, 0.22, 0.24, "wood_dark", bevel=0.022)
        AP.diamond(b, "bs_post_cap_%d" % k, (px, WALL_Y + 0.24, top + 0.08), (0.24, 0.24, 0.16), "gold")
    # 两翼蓝布挡风屏（外侧两跨，不垫在主靶后）
    for k, (x0, x1) in enumerate(((BSX0 + 0.28, BSX0 + 0.86), (BSX1 - 0.86, BSX1 - 0.28))):
        cx, ww = (x0 + x1) * 0.5, x1 - x0
        AP.lbox(b, "bs_windcloth_%d" % k, (cx, WALL_Y + 0.165, 2.74), (ww, 0.055, 1.18), "team", bevel=0.012)
        AP.lbox(b, "bs_windcloth_top_%d" % k, (cx, WALL_Y + 0.175, 3.34), (ww + 0.05, 0.06, 0.075), "team_trim")
        AP.lbox(b, "bs_windcloth_bot_%d" % k, (cx, WALL_Y + 0.175, 2.14), (ww + 0.05, 0.06, 0.075), "team_trim")
    # 挡箭墙两端蓝金垂旗
    for k, bx in enumerate((BSX0 + 0.28, BSX1 - 0.30)):
        AP.build_banner_y(b, "bs_banner_%d" % k, bx, WALL_Y + 0.40, 4.48, 0.62, 1.44,
                          mat="team", trim="team_trim", thickness=0.050, emblem=True)
        AP.lbeam(b, "bs_banner_arm_%d" % k, (bx - 0.40, WALL_Y + 0.43, 4.54), (bx + 0.40, WALL_Y + 0.43, 4.54),
                 0.052, 0.052, "iron", up="Z")

    # =====================================================================
    # D. 三面圆靶 + 中央靶位抬高石台 / 支撑门架 / 靶上横旗
    # =====================================================================
    b.boxz("target_dais_base", TX_C, -3.02, 0.0, 0.24, 2.44, 1.10, "stone_mid", bevel=0.030)
    b.boxz("target_dais_cap", TX_C, -3.02, 0.22, 0.32, 2.62, 1.24, "limestone", bevel=0.026)
    for sx in (-1, 1):
        b.boxz("dais_step_%d" % (sx + 1), TX_C + sx * 1.02, -2.42, 0.0, 0.18, 0.54, 0.34, "limestone_mid", bevel=0.022)
    SUPPORT_TOP = 5.02
    for sx in (-1, 1):
        px = TX_C + sx * 0.98
        b.boxz("support_foot_%d" % (sx + 1), px, -3.46, 0.0, 0.44, 0.40, 0.44, "limestone_mid", bevel=0.028)
        b.beam("support_post_%d" % (sx + 1), (px, -3.46, 0.40), (px + sx * -0.06, -3.46, SUPPORT_TOP), 0.20, 0.20, "wood_dark")
        b.beam("support_brace_%d" % (sx + 1), (px + sx * 0.52, -3.46, 0.42), (px + sx * 0.02, -3.46, 1.52), 0.12, 0.12, "wood_mid")
    b.beam("support_crossbar", (TX_C - 1.18, -3.46, SUPPORT_TOP - 0.18), (TX_C + 1.18, -3.46, SUPPORT_TOP - 0.18),
           0.22, 0.20, "wood_dark", up="Z")
    for sx in (-1, 1):
        AP.diamond(b, "support_cap_%d" % (sx + 1), (TX_C + sx * 0.96, -3.46, SUPPORT_TOP + 0.02), (0.24, 0.24, 0.22), "gold")
    AP.build_banner_y(b, "range_crest_banner", TX_C, -3.42, 4.92, 1.24, 0.82, mat="team", trim="team_trim",
                      thickness=0.052, emblem=True)

    _target(b, "target_c", (TX_C, -2.90, 2.80), 1.08, 20, 14.0, -2.0,
            [(0.08, 0.02, 0.82, "team", 0.02), (-0.42, 0.30, 0.74, "target_ivory", -0.03)], z_base=0.32)
    _target(b, "target_r", (TX_R, -2.64, 2.16), 0.84, 16, 14.0, 8.0,
            [(0.10, -0.08, 0.76, "team_trim", 0.02)], z_base=0.055, side_braces=True)
    _target(b, "target_l", (TX_L, -2.60, 2.12), 0.84, 16, 14.0, -9.0,
            [(-0.14, 0.12, 0.74, "target_ivory", -0.02)], z_base=0.055, side_braces=True)

    # =====================================================================
    # E. 射击线：低栏 + 蓝漆扶手 + 蓝布挡帘 + 箭桶
    # =====================================================================
    LINE_Y = 2.52
    posts_x = (-2.88, -1.74, -0.60, 0.54, 1.68, 2.52, 3.36)
    for i, px in enumerate(posts_x):
        b.boxz("line_post_foot_%d" % i, px, LINE_Y, 0.0, 0.14, 0.34, 0.34, "limestone_mid", bevel=0.022)
        b.boxz("line_post_%d" % i, px, LINE_Y, 0.12, 0.78, 0.15, 0.15, "wood_dark", bevel=0.016)
    b.beam("line_rail_top", (-2.94, LINE_Y, 0.72), (3.42, LINE_Y, 0.72), 0.14, 0.14, "team", up="Z", bevel=0.014)
    b.beam("line_rail_trim", (-2.92, LINE_Y + 0.072, 0.795), (3.40, LINE_Y + 0.072, 0.795), 0.048, 0.048, "team_trim", up="Z")
    b.beam("line_rail_mid", (-2.82, LINE_Y, 0.40), (3.30, LINE_Y, 0.40), 0.095, 0.09, "wood_mid", up="Z")
    for k in range(len(posts_x) - 1):
        x0, x1 = posts_x[k] + 0.12, posts_x[k + 1] - 0.12
        cx, ww = (x0 + x1) * 0.5, x1 - x0
        AP.lbox(b, "line_cloth_%d" % k, (cx, LINE_Y + 0.055, 0.54), (ww, 0.040, 0.38), "team", bevel=0.010)
        AP.lbox(b, "line_cloth_trim_%d" % k, (cx, LINE_Y + 0.070, 0.355), (ww + 0.02, 0.045, 0.045), "team_trim")
    for i, (qx, qy) in enumerate(((-2.06, 3.02), (0.42, 3.08), (2.98, 3.00))):
        _simple_barrel(b, "line_barrel_%d" % i, qx, qy, 0.0, h=0.90, r=0.33, segs=8, mat="wood_warm", band="iron", phase=0.2 + i)
        _arrow_bundle(b, "line_barrel_arrows_%d" % i, qx, qy, 0.70, n=5, spread=0.20, height=0.82)

    # =====================================================================
    # F. 馆体 +X 前角附建的蓝帆布军械棚（开敞单坡，低视觉重量）
    # =====================================================================
    AX0, AX1, AY0, AY1 = -2.86, -1.08, 3.54, 5.02
    zb_front, zb_back = 2.38, 2.90
    grid = []
    for r, yy in enumerate((AY0, (AY0 + AY1) * 0.5, AY1)):
        v = r / 2.0
        row = []
        for c in range(5):
            u = c / 4.0
            x = AX0 + (AX1 - AX0) * u
            z = zb_front + (zb_back - zb_front) * v - 0.070 * math.sin(math.pi * u) * math.sin(math.pi * (0.25 + 0.6 * v))
            row.append(Vector((x, yy, z)))
        grid.append(row)
    nr = AP.grid_shell(b, "awning_roof", grid, 0.055, "team", hint=(0, 0, 1), bottom_mat="canvas_dark")
    for c in (0, 4):
        pts = [grid[r][c] + nr[r][c] * 0.012 for r in range(3)]
        AP.grid_strip(b, "awning_hem_%d" % c, pts, [nr[r][c] for r in range(3)], "canvas_flax", 0.060, 0.040)
    for r, tag in ((0, "f"), (2, "b")):
        pts = [grid[r][c] + nr[r][c] * 0.012 for c in range(5)]
        AP.grid_strip(b, "awning_hem_%s" % tag, pts, [nr[r][c] for c in range(5)], "canvas_flax", 0.060, 0.040)
    AP.scallop_valance(b, "awning_valance", AX0 + 0.10, AX1 - 0.10, zb_front - 0.02, 0.24, AY0 - 0.03, AY0 + 0.03,
                       mat="team", trim="team_trim", tabs=4, emblem=False)
    for k, (px, py, pz) in enumerate(((AX0 + 0.08, AY0 + 0.06, zb_front - 0.04), (AX1 - 0.08, AY0 + 0.06, zb_front - 0.04),
                                      (AX0 + 0.08, AY1 - 0.06, zb_back - 0.04), (AX1 - 0.08, AY1 - 0.06, zb_back - 0.04))):
        b.boxz("awning_foot_%d" % k, px, py, 0.0, 0.14, 0.28, 0.28, "limestone_mid", bevel=0.022)
        b.boxz("awning_post_%d" % k, px, py, 0.12, pz, 0.12, 0.12, "wood_dark", bevel=0.014)
    b.beam("awning_beam_f", (AX0 + 0.06, AY0 + 0.06, zb_front - 0.06), (AX1 - 0.06, AY0 + 0.06, zb_front - 0.06),
           0.11, 0.11, "wood_dark", up="Z")
    b.beam("awning_beam_b", (AX0 + 0.06, AY1 - 0.06, zb_back - 0.06), (AX1 - 0.06, AY1 - 0.06, zb_back - 0.06),
           0.11, 0.11, "wood_dark", up="Z")
    b.boxz("awn_bench_top", -1.98, 4.66, 0.76, 0.86, 1.46, 0.50, "wood_warm", bevel=0.020)
    for k, (lx, ly) in enumerate(((-2.56, 4.48), (-1.40, 4.48), (-2.56, 4.86), (-1.40, 4.86))):
        b.boxz("awn_bench_leg_%d" % k, lx, ly, 0.0, 0.78, 0.11, 0.11, "wood_mid", bevel=0.014)
    b.boxz("awn_bench_lower", -1.98, 4.66, 0.26, 0.33, 1.30, 0.42, "wood_mid")
    _bow_rack(b, "awn_bow_rack", -1.98, 4.86, 0.10, 2.02, yaw_deg=0.0)
    for k, dy in enumerate((-0.08, 0.0, 0.08)):
        b.beam("awn_bench_shaft_%d" % k, (-2.42, 4.66 + dy, 0.885), (-1.80, 4.70 + dy, 0.885), 0.034, 0.034, "wood_warm")
    b.boxz("awn_bench_box", -1.36, 4.70, 0.86, 1.04, 0.36, 0.28, "wood_mid", bevel=0.016)

    # =====================================================================
    # G. 外缘草簇（贴地，稀疏）
    # =====================================================================
    for k, (tx, ty, ts) in enumerate(((-5.70, 2.10, 0.80), (-5.74, 5.30, 0.86), (-2.90, 5.42, 0.78),
                                      (0.02, 5.50, 0.74), (2.74, 5.46, 0.80), (3.58, 3.42, 0.76), (-0.02, 3.26, 0.72))):
        for j, (dx, dy, h, lean) in enumerate(((-0.16, 0.02, 0.26, 10), (0.10, 0.10, 0.34, -18), (0.20, -0.08, 0.22, 32))):
            bx, by = tx + dx * ts, ty + dy * ts
            w = 0.042 * ts
            ang = D(lean)
            txv, tyv = math.cos(ang) * w, math.sin(ang) * w
            pxv, pyv = -math.sin(ang) * w, math.cos(ang) * w
            apex = (bx + math.sin(ang) * h * ts * 0.42, by + math.sin(ang) * h * ts * 0.20, 0.010 + h * ts)
            verts = [(bx + txv, by + tyv, 0.010), (bx - txv, by - tyv, 0.010), (bx + pxv, by + pyv, 0.010), apex]
            AP.mesh(b, "tuft_%d_%d" % (k, j), verts, [(0, 1, 3), (1, 2, 3), (2, 0, 3), (0, 2, 1)], "moss", recalc=True)

    return b
