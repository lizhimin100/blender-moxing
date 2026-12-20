# -*- coding: utf-8 -*-
"""gen_art04_knight.py —— 骑士营（ART_04）：紧凑型骑士团总部 + 附属战马厩。

设计目标
--------
* 身份：不是「带塔的马厩」，而是「骑士团总部 + 附属马厩」——高耸的中央山墙大厅
  （石砌底层 + 木构上层 + 蓝釉陡坡屋顶 + 玫瑰窗 + 骑士盾徽）与左前（+X）防御角塔
  构成主 mass；低一档的深板岩马厩翼从右侧（-X）接出，两匹马在真实马位里，第三匹在
  马厩前沿的拴马柱旁，不放在院心。
* 高度：屋脊 12.9 m、角塔尖顶 + 金顶约 16.2 m（原 ART_03 为 10.03 m）；主要高度来自
  建筑本体（山墙大厅 + 角塔），不靠加长旗杆或装饰尖刺。
* 占地：约 11.4 × 10.2 m（原 15.2 × 12.2 m），收紧横向展开，提升同占地下的体量感。
* 接地：无展示院台；只保留门前局部石板、马厩功能地面与草垫、拴马区小片踩实土。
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
from gen_art03 import ground_poly, gable_yz, stable_gate_y, sag_rope  # noqa: E402

D = math.radians
TAU = math.tau


# ===========================================================================
# 小型石作 / 木作辅助
# ===========================================================================

def _arrow_slit_y(b, name, x, y_face, z, h=0.92, w=0.13):
    """朝 +Y 墙面的箭孔：深色窄槽 + 三块石框（上/下/两侧），凸出墙面 6cm。"""
    AP.lbox(b, name + "_slot", (x, y_face + 0.012, z), (w, 0.035, h), "void")
    AP.lbox(b, name + "_frame_l", (x - w * 0.5 - 0.055, y_face + 0.040, z), (0.11, 0.11, h + 0.20), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_r", (x + w * 0.5 + 0.055, y_face + 0.040, z), (0.11, 0.11, h + 0.20), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_t", (x, y_face + 0.045, z + h * 0.5 + 0.07), (w + 0.30, 0.13, 0.12), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_b", (x, y_face + 0.050, z - h * 0.5 - 0.06), (w + 0.36, 0.15, 0.12), "limestone", bevel=0.015)


def _arrow_slit_x(b, name, x_face, y, z, h=0.92, w=0.13):
    """朝 +X 墙面的箭孔。"""
    AP.lbox(b, name + "_slot", (x_face + 0.012, y, z), (0.035, w, h), "void")
    AP.lbox(b, name + "_frame_l", (x_face + 0.040, y - w * 0.5 - 0.055, z), (0.11, 0.11, h + 0.20), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_r", (x_face + 0.040, y + w * 0.5 + 0.055, z), (0.11, 0.11, h + 0.20), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_t", (x_face + 0.045, y, z + h * 0.5 + 0.07), (0.13, w + 0.30, 0.12), "limestone_mid", bevel=0.015)
    AP.lbox(b, name + "_frame_b", (x_face + 0.050, y, z - h * 0.5 - 0.06), (0.15, w + 0.36, 0.12), "limestone", bevel=0.015)


def _buttress_y(b, name, x, y_face, z0, h, w=0.50, proj=0.46):
    b.boxz(name + "_b0", x, y_face + proj * 0.42, z0, z0 + h * 0.50, w * 1.10, proj, "limestone_mid", bevel=0.030)
    b.boxz(name + "_b1", x, y_face + proj * 0.28, z0 + h * 0.48, z0 + h * 0.86, w * 0.90, proj * 0.64, "limestone", bevel=0.026)
    b.boxz(name + "_cap", x, y_face + proj * 0.24, z0 + h * 0.84, z0 + h, w * 1.02, proj * 0.58, "limestone_mid", bevel=0.024)


def _buttress_x(b, name, x_face, y, z0, h, w=0.50, proj=0.44):
    b.boxz(name + "_b0", x_face + proj * 0.42, y, z0, z0 + h * 0.50, proj, w * 1.10, "limestone_mid", bevel=0.030)
    b.boxz(name + "_b1", x_face + proj * 0.28, y, z0 + h * 0.48, z0 + h * 0.86, proj * 0.64, w * 0.90, "limestone", bevel=0.026)
    b.boxz(name + "_cap", x_face + proj * 0.24, y, z0 + h * 0.84, z0 + h, proj * 0.58, w * 1.02, "limestone_mid", bevel=0.024)


def _knight_shield(b, name, cx, y_plane, cz, w=0.86, h=1.04, chevron=True):
    """骑士盾徽：金边底板 + 蓝盾面 + 金色人字纹（chevron）+ 三颗金钉。局部 XZ 平面，朝 +Y。"""
    hw = w * 0.5
    prof = [(-hw, h * 0.46), (hw, h * 0.46), (hw, h * 0.02), (hw * 0.80, -h * 0.26),
            (0.0, -h * 0.50), (-hw * 0.80, -h * 0.26), (-hw, h * 0.02)]
    back = [(cx + x * 1.10, cz + z * 1.08) for x, z in prof]
    AP.thick_poly(b, name + "_rim", back, y_plane - 0.045, y_plane + 0.030, "team_trim", bevel=0.018)
    AP.thick_poly(b, name + "_face", [(cx + x, cz + z) for x, z in prof], y_plane + 0.020, y_plane + 0.085, "team", bevel=0.016)
    if chevron:
        yf = y_plane + 0.105
        for sx in (-1, 1):
            p0 = Vector((cx + sx * hw * 0.74, yf, cz - h * 0.04))
            p1 = Vector((cx, yf, cz + h * 0.28))
            d = p1 - p0
            ang = math.atan2(d.z, d.x)
            AP.lbox(b, "%s_chev_%d" % (name, sx + 1), tuple((p0 + p1) * 0.5),
                    (d.length, 0.045, h * 0.155), "team_trim", rot=(0, -ang, 0), bevel=0.012)
        # 骑士长剑：剑身 / 护手 / 剑首 / 剑尖（压在金人字纹之上，强化军事读法）
        ys = y_plane + 0.125
        AP.lbox(b, name + "_sword_blade", (cx, ys, cz + 0.07), (0.088, 0.048, 0.50), "gold", bevel=0.014)
        AP.lbox(b, name + "_sword_guard", (cx, ys + 0.004, cz + 0.22), (0.32, 0.052, 0.068), "gold", bevel=0.014)
        AP.diamond(b, name + "_sword_pommel", (cx, ys + 0.006, cz + 0.375), (0.11, 0.060, 0.11), "gold")
        AP.diamond(b, name + "_sword_tip", (cx, ys + 0.006, cz - 0.19), (0.10, 0.060, 0.12), "gold")
        for k, (ox, oz) in enumerate(((-0.30, 0.32), (0.30, 0.32))):
            AP.diamond(b, "%s_star_%d" % (name, k), (cx + ox * w, yf + 0.010, cz + oz * h),
                       (0.085, 0.050, 0.085), "gold")


def _lance_rack(b, name, x0, x1, y, z0=0.0):
    """骑士团枪架：两根立柱 + 上下横档 + 4 支骑枪 + 2 面圆盾。"""
    cx = (x0 + x1) * 0.5
    for sx, px in ((-1, x0), (1, x1)):
        b.boxz("%s_post_%d" % (name, sx + 1), px, y, z0, z0 + 1.92, 0.15, 0.15, "wood_dark", bevel=0.018)
        b.boxz("%s_foot_%d" % (name, sx + 1), px, y, z0, z0 + 0.18, 0.30, 0.30, "limestone_mid", bevel=0.022)
        AP.diamond(b, "%s_cap_%d" % (name, sx + 1), (px, y, z0 + 1.99), (0.18, 0.18, 0.16), "gold")
    for k, zz in enumerate((0.42, 1.56)):
        AP.lbox(b, "%s_rail_%d" % (name, k), (cx, y, z0 + zz), (x1 - x0 + 0.18, 0.11, 0.12), "wood_mid", bevel=0.016)
    # 四支骑枪，略外倾靠在横档上
    for k, ox in enumerate((-0.42, -0.14, 0.14, 0.42)):
        bx = cx + ox * (x1 - x0) * 0.62
        lean = ox * 0.55
        AP.build_spear(b, "%s_lance_%d" % (name, k), (bx, y + 0.12, z0 + 0.05),
                       (bx + lean, y + 0.30, z0 + 2.86), shaft_mat="wood_warm", shaft_r=0.034,
                       head_len=0.36, head_w=0.15, tip_mat="iron", band_mat="gold")
    # 两面圆盾挂在枪架前侧（避开骑枪杆）
    for k, sx in enumerate((-1, 1)):
        AP.build_round_shield(b, "%s_shield_%d" % (name, k), (cx + sx * (x1 - x0) * 0.30, y + 0.18, z0 + 1.05),
                              r=0.30, yaw_deg=0, tilt_deg=0, face_mat="team", rim_mat="team_trim", boss_mat="gold")


# ===========================================================================
# 骑士营主构造
# ===========================================================================

def build_knight_barracks():
    b = BP.ArchBuilder("骑士营", "KS")
    TOP = 0.0
    b.ground_platform = False

    # ---- 控制尺寸 ----
    # 角塔（+X 前角）
    TX, TY, TH = 4.98, 0.55, 1.34
    # 主厅
    HX0, HX1 = -0.80, 4.30
    HY0, HY1 = -5.00, 0.80
    HCX = (HX0 + HX1) * 0.5          # 1.75
    HCY = (HY0 + HY1) * 0.5          # -2.10
    H_EAVE, H_RIDGE = 6.75, 14.70
    # 马厩翼（-X 侧）
    SX0, SX1 = -5.85, -0.95
    SY_B, SY_F = -4.35, 0.88
    SCX = (SX0 + SX1) * 0.5
    S_RIDGE_Y = -1.74
    S_EAVE, S_RIDGE = 3.38, 5.82

    # =====================================================================
    # A. 地面：无院台；门前局部铺石 + 石径 + 马厩功能地面/草垫 + 拴马区薄土
    # =====================================================================
    # 主门前的局部石板落脚区（不规则，紧贴台阶）
    ground_poly(b, "entry_apron", [
        (0.42, 0.92), (2.74, 0.92), (2.98, 1.42), (2.72, 1.96), (1.72, 2.14),
        (0.66, 2.04), (0.30, 1.48)
    ], TOP + 0.012, "paving")
    # 门前石径：5 块独立石板，通向前场
    for k, (px, py, ww, dd, rz) in enumerate((
            (1.56, 2.62, 1.42, 0.54, -2), (1.50, 3.14, 1.30, 0.50, 3),
            (1.62, 3.64, 1.20, 0.46, -4), (1.54, 4.12, 1.08, 0.44, 2),
            (1.60, 4.58, 0.94, 0.40, -3))):
        b.boxz("path_slab_%d" % k, px, py, TOP + 0.002, TOP + 0.048, ww, dd,
               "paving" if k % 2 else "limestone_mid", rot=(0, 0, D(rz)), bevel=0.022)
    # 马厩内功能地面（只在屋檐投影内，不是院台）
    ground_poly(b, "stable_floor", [
        (SX0 + 0.20, SY_B + 0.22), (SX1 - 0.12, SY_B + 0.22), (SX1 - 0.12, SY_F - 0.10), (SX0 + 0.20, SY_F - 0.10)
    ], TOP + 0.014, "earth_dark")
    ground_poly(b, "straw_bay_grey", [(-5.50, -0.45), (-4.72, -0.30), (-3.72, -0.42), (-3.56, -1.32),
                                      (-3.74, -2.58), (-4.46, -2.86), (-5.42, -2.42), (-5.60, -1.32)],
                TOP + 0.024, "straw")
    ground_poly(b, "straw_bay_chestnut", [(-3.18, -0.52), (-2.56, -0.38), (-1.34, -0.46), (-1.14, -1.30),
                                          (-1.36, -2.42), (-2.06, -2.62), (-2.86, -2.38), (-3.20, -1.42)],
                TOP + 0.024, "straw")
    # 马厩前拴马区一小片踩实土（不是连续广场）
    ground_poly(b, "yard_earth_hitch", [
        (-5.42, 1.04), (-3.96, 0.98), (-3.18, 1.36), (-3.32, 2.20), (-3.92, 2.86),
        (-4.82, 2.94), (-5.52, 2.38), (-5.62, 1.62)
    ], TOP + 0.016, "earth_dark")
    ground_poly(b, "yard_straw_hitch", [(-4.92, 1.34), (-4.16, 1.26), (-3.64, 1.62), (-3.84, 2.16),
                                        (-4.54, 2.34), (-5.02, 1.94)], TOP + 0.021, "straw")

    # =====================================================================
    # B. 角塔（+X 前角）：石砌塔身 + 蓝色束带 + 垛口挑台 + 蓝釉八角尖顶
    # =====================================================================
    b.boxz("tw_plinth", TX, TY, 0.0, 0.94, 3.04, 3.04, "limestone_mid", bevel=0.035)
    b.boxz("tw_plinth_cap", TX, TY, 0.88, 1.06, 2.90, 2.90, "limestone", bevel=0.028)
    b.boxz("tw_shaft", TX, TY, 1.02, 12.75, 2.72, 2.72, "limestone", bevel=0.028)
    # 四角隅石墩
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = TX + sx * (TH - 0.20), TY + sy * (TH - 0.20)
            b.boxz("tw_pier_%d_%d_lo" % (sx + 1, sy + 1), cx, cy, 1.02, 1.58, 0.56, 0.56, "limestone_mid", bevel=0.028)
            b.boxz("tw_pier_%d_%d" % (sx + 1, sy + 1), cx, cy, 1.54, 12.63, 0.44, 0.44, "limestone_mid", bevel=0.026)
            b.boxz("tw_pier_%d_%d_cap" % (sx + 1, sy + 1), cx, cy, 12.55, 12.77, 0.52, 0.52, "limestone", bevel=0.024)
    # 腰线 / 顶檐
    for k, zz in enumerate((4.02, 7.42, 10.58)):
        b.boxz("tw_band_%d" % k, TX, TY, zz, zz + 0.18, 3.02, 3.02, "limestone_mid", bevel=0.022)
    b.boxz("tw_cornice_1", TX, TY, 12.57, 12.77, 3.10, 3.10, "limestone_mid", bevel=0.030)
    b.boxz("tw_cornice_2", TX, TY, 12.75, 12.91, 2.94, 2.94, "limestone", bevel=0.024)
    # 蓝色束带 + 金线（塔身 10.08–10.42，强调军事归属）
    b.boxz("tw_team_band", TX, TY, 11.91, 12.21, 2.86, 2.86, "team")
    b.boxz("tw_team_band_trim", TX, TY, 12.21, 12.27, 2.90, 2.90, "team_trim")
    # 挑檐下的石托块（四面各 5 块）
    for face, (dx, dy, rot) in enumerate(((0, 1, 0), (1, 0, 90), (0, -1, 0), (-1, 0, 90))):
        for k, off in enumerate((-1.06, -0.53, 0.0, 0.53, 1.06)):
            if dy:
                cx, cy = TX + off, TY + dy * (TH + 0.10)
            else:
                cx, cy = TX + dx * (TH + 0.10), TY + off
            AP.lbox(b, "tw_corbel_%d_%d" % (face, k), (cx, cy, 12.97), (0.28, 0.28, 0.36) if dy else (0.28, 0.28, 0.36),
                    "limestone_mid", rot=(0, 0, D(rot)), bevel=0.022)
    # 垛口女墙（z 11.30–12.02）：下段实墙 + 每面 3 个垛齿
    PZ0, PZ1 = 13.13, 13.47
    MZ1 = 13.87
    b.boxz("tw_parapet_f", TX, TY + 1.45, PZ0, PZ1, 3.16, 0.26, "limestone", bevel=0.024)
    b.boxz("tw_parapet_b", TX, TY - 1.45, PZ0, PZ1, 3.16, 0.26, "limestone", bevel=0.024)
    b.boxz("tw_parapet_r", TX + 1.45, TY, PZ0, PZ1, 0.26, 2.64, "limestone", bevel=0.024)
    b.boxz("tw_parapet_l", TX - 1.45, TY, PZ0, PZ1, 0.26, 2.64, "limestone", bevel=0.024)
    for off in (-1.05, 0.0, 1.05):
        b.boxz("tw_merlon_f_%d" % int(off * 10 + 11), TX + off, TY + 1.45, PZ1, MZ1, 0.62, 0.28, "limestone", bevel=0.022)
        b.boxz("tw_merlon_b_%d" % int(off * 10 + 11), TX + off, TY - 1.45, PZ1, MZ1, 0.62, 0.28, "limestone", bevel=0.022)
        b.boxz("tw_merlon_r_%d" % int(off * 10 + 11), TX + 1.45, TY + off, PZ1, MZ1, 0.28, 0.62, "limestone", bevel=0.022)
        b.boxz("tw_merlon_l_%d" % int(off * 10 + 11), TX - 1.45, TY + off, PZ1, MZ1, 0.28, 0.62, "limestone", bevel=0.022)
    # 女墙蓝色饰带（细，不喧宾夺主）
    b.boxz("tw_parapet_band_f", TX, TY + 1.59, 13.25, 13.39, 3.18, 0.06, "team")
    b.boxz("tw_parapet_band_r", TX + 1.59, TY, 13.25, 13.39, 0.06, 2.66, "team")
    b.boxz("tw_parapet_band_l", TX - 1.59, TY, 13.25, 13.39, 0.06, 2.66, "team")
    # 塔内顶板（防止俯视看穿）
    b.boxz("tw_deck", TX, TY, 13.79, 13.91, 2.82, 2.82, "wood_dark")

    # 蓝釉八角尖塔
    T_PH = 22.5
    roof_rings_r = (1.56, 1.42, 1.02, 0.46, 0.07)
    roof_rings_z = (13.89, 14.21, 15.31, 16.57, 17.41)
    rings = []
    for rr, zz in zip(roof_rings_r, roof_rings_z):
        rings.append([(TX + rr * math.cos(D(T_PH) + TAU * k / 8), TY + rr * math.sin(D(T_PH) + TAU * k / 8), zz)
                      for k in range(8)])
    AP.loft(b, "tw_spire", rings, "team", caps=True)
    ring0 = rings[0]
    for k in range(8):
        j = (k + 1) % 8
        AP.lbeam(b, "tw_spire_eave_%d" % k, ring0[k], ring0[j], 0.15, 0.17, "roof_edge", up="Z", bevel=0.014)
    for k in range(8):
        a = D(T_PH) + TAU * k / 8
        pts = [(1.42 * math.cos(a), 1.42 * math.sin(a), 14.23),
               (1.02 * math.cos(a), 1.02 * math.sin(a), 15.33),
               (0.46 * math.cos(a), 0.46 * math.sin(a), 16.59),
               (0.07 * math.cos(a), 0.07 * math.sin(a), 17.43)]
        for pi in range(3):
            AP.lbeam(b, "tw_spire_hip_%d_%d" % (k, pi),
                     (TX + pts[pi][0], TY + pts[pi][1], pts[pi][2]),
                     (TX + pts[pi + 1][0], TY + pts[pi + 1][1], pts[pi + 1][2]),
                     0.092, 0.082, "roof_edge", up="Z")
    AP.lcylinder(b, "tw_finial_collar", (TX, TY, 17.43), 0.18, 0.16, "roof_edge", axis="Z", segs=8)
    AP.diamond(b, "tw_finial_ball", (TX, TY, 17.61), (0.25, 0.25, 0.24), "gold")
    AP.lcylinder(b, "tw_finial_rod", (TX, TY, 17.85), 0.042, 0.44, "iron", axis="Z", segs=6)
    AP.diamond(b, "tw_finial_tip", (TX, TY, 18.07), (0.12, 0.12, 0.14), "gold")
    # 塔顶小三角旗（克制：0.52 m，不承担主要高度）
    AP.build_pennant(b, "tw_pennant", (TX, TY, 17.91), 0.54, 0.23, mat="team", trim="team_trim",
                     dir_vec=(1.0, -0.25, 0.0), droop=0.08)

    # 塔身窗与垂旗
    AP.gothic_window(b, "tw_win_front_lo", (TX, TY + TH + 0.005, 4.72), 0.62, 1.52, yaw=AP.FACE_Y,
                     glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.145, pointed=0.48, depth=0.16, sill=True)
    AP.gothic_window(b, "tw_win_right_lo", (TX + TH + 0.005, TY + 0.18, 4.78), 0.60, 1.46, yaw=AP.FACE_X,
                     glass="amber_ivory", frame_mat="limestone_mid", frame_band=0.145, pointed=0.48, depth=0.16, sill=True)
    AP.gothic_window(b, "tw_win_right_hi", (TX + TH + 0.005, TY + 0.18, 8.35), 0.52, 1.18, yaw=AP.FACE_X,
                     glass="blue_amber", frame_mat="limestone_mid", frame_band=0.135, pointed=0.48, depth=0.15, sill=True)
    # 塔正面的骑士团垂旗（大面蓝金，挂在两窗之间）
    AP.build_banner_y(b, "tw_banner", TX, TY + TH + 0.085, 11.30, 0.78, 1.62,
                      mat="team", trim="team_trim", thickness=0.055, emblem=True)
    AP.lbeam(b, "tw_banner_arm", (TX - 0.48, TY + TH + 0.13, 11.36), (TX + 0.48, TY + TH + 0.13, 11.36),
             0.062, 0.062, "iron", up="Z")
    for sx in (-1, 1):
        AP.diamond(b, "tw_banner_arm_cap_%d" % (sx + 1), (TX + sx * 0.49, TY + TH + 0.13, 11.36), (0.10, 0.10, 0.10), "gold")
    # 塔旗上的金色长剑（剑身/护手/剑首/剑尖）—— 让「骑士团」身份在远处也能读出
    ys_b = TY + TH + 0.085 + 0.070
    AP.lbox(b, "tw_banner_sword_blade", (TX, ys_b, 10.55), (0.090, 0.050, 0.62), "gold", bevel=0.014)
    AP.lbox(b, "tw_banner_sword_guard", (TX, ys_b + 0.004, 10.67), (0.36, 0.052, 0.070), "gold", bevel=0.014)
    AP.diamond(b, "tw_banner_sword_pommel", (TX, ys_b + 0.006, 10.83), (0.12, 0.060, 0.12), "gold")
    AP.diamond(b, "tw_banner_sword_tip", (TX, ys_b + 0.006, 10.19), (0.11, 0.060, 0.13), "gold")
    # 塔身正面箭孔（底层）
    _arrow_slit_y(b, "tw_slit_front", TX, TY + TH, 2.42, h=0.86, w=0.12)
    _arrow_slit_x(b, "tw_slit_right", TX + TH, TY + 0.18, 2.42, h=0.86, w=0.12)

    # =====================================================================
    # C. 主厅：石砌底层 + 出挑木构上层 + 蓝釉陡坡山墙屋顶 + 玫瑰窗 + 骑士盾徽
    # =====================================================================
    b.boxz("hall_plinth", HCX, HCY, 0.0, 0.88, 5.28, 5.98, "limestone_mid", bevel=0.036)
    b.boxz("hall_ground", HCX, HCY, 0.84, 3.52, 5.10, 5.80, "limestone", bevel=0.028)
    # 出挑梁带
    b.boxz("hall_jetty", HCX, HCY, 3.48, 3.70, 5.46, 6.14, "wood_dark", bevel=0.022)
    for k, xx in enumerate((-0.62, 0.28, 1.18, 2.08, 2.98, 3.88)):
        AP.lbox(b, "hall_joist_%d" % k, (xx, HY1 + 0.16, 3.46), (0.15, 0.42, 0.17), "wood_dark", bevel=0.015)
    # 上层灰泥墙芯
    b.boxz("hall_upper", HCX, HCY, 3.66, 6.78, 5.18, 5.88, "plaster", bevel=0.022)

    # ---- 正立面木构架（朝 +Y，墙面 y≈0.83）----
    YF = 0.905
    AP.lbox(b, "hall_tf_bot_f", (HCX, YF, 3.86), (5.34, 0.11, 0.20), "wood_dark", bevel=0.018)
    AP.lbox(b, "hall_tf_top_f", (HCX, YF, 6.58), (5.42, 0.11, 0.22), "wood_dark", bevel=0.018)
    for k, xx in enumerate((-0.86, 0.95, 2.55, 4.36)):
        AP.lbox(b, "hall_tf_post_f_%d" % k, (xx, YF, 5.20), (0.19, 0.11, 2.92), "wood_dark", bevel=0.016)
    for k, (xa, xb) in enumerate(((0.98, 1.44), (2.08, 2.50), (3.62, 4.30))):
        # 边跨短斜撑（避开窗洞）
        za, zb = (4.02, 4.66) if k != 2 else (4.02, 4.66)
        xm = (xa + xb) * 0.5
        AP.lbeam(b, "hall_tf_brace_f_%d" % k, (xa, YF + 0.012, za), (xb, YF + 0.012, zb), 0.09, 0.09, "wood_mid")
    # 三扇尖拱窗（暖光）
    for k, (wx, gm) in enumerate(((0.25, "amber_ivory"), (1.75, "blue_amber"), (3.25, "amber_ivory"))):
        AP.gothic_window(b, "hall_win_f_%d" % k, (wx, 0.835, 4.42), 0.64, 1.36, yaw=AP.FACE_Y, glass=gm,
                         frame_mat="limestone_mid", frame_band=0.13, pointed=0.48, depth=0.15, sill=True)

    # ---- +X 侧立面木构架（朝 +X，墙面 x≈4.34）----
    XF = 4.405
    AP.lbox(b, "hall_tf_bot_x", (XF, HCY, 3.86), (0.11, 6.04, 0.20), "wood_dark", bevel=0.018)
    AP.lbox(b, "hall_tf_top_x", (XF, HCY, 6.58), (0.11, 6.10, 0.22), "wood_dark", bevel=0.018)
    for k, yy in enumerate((-4.98, -3.52, -2.10, -0.68, 0.80)):
        AP.lbox(b, "hall_tf_post_x_%d" % k, (XF, yy, 5.20), (0.11, 0.19, 2.92), "wood_dark", bevel=0.016)
    for k, wy in enumerate((-2.86, -1.36)):
        AP.gothic_window(b, "hall_win_x_%d" % k, (4.345, wy, 4.42), 0.62, 1.34, yaw=AP.FACE_X, glass="amber_ivory",
                         frame_mat="limestone_mid", frame_band=0.13, pointed=0.48, depth=0.15, sill=True)
    # -X / 背面仅做结构完整的简化木构（不抢正面）
    AP.lbox(b, "hall_tf_bot_l", (-0.86, HCY, 3.86), (0.11, 6.04, 0.20), "wood_dark")
    AP.lbox(b, "hall_tf_top_l", (-0.86, HCY, 6.58), (0.11, 6.10, 0.22), "wood_dark")
    for k, yy in enumerate((-4.98, -2.10, 0.80)):
        AP.lbox(b, "hall_tf_post_l_%d" % k, (-0.86, yy, 5.20), (0.11, 0.19, 2.92), "wood_dark")
    AP.lbox(b, "hall_tf_bot_b", (HCX, -5.09, 3.86), (5.34, 0.11, 0.20), "wood_dark")
    AP.lbox(b, "hall_tf_top_b", (HCX, -5.09, 6.58), (5.42, 0.11, 0.22), "wood_dark")
    for k, xx in enumerate((-0.86, 1.75, 4.36)):
        AP.lbox(b, "hall_tf_post_b_%d" % k, (xx, -5.09, 5.20), (0.19, 0.11, 2.92), "wood_dark")

    # ---- 山墙三角（正/背）----
    AP.thick_poly(b, "hall_gable_front", [(HX0 - 0.05, H_EAVE - 0.06), (HCX, H_RIDGE - 0.10), (HX1 + 0.05, H_EAVE - 0.06)],
                  0.80, 0.99, "plaster")
    AP.thick_poly(b, "hall_gable_back", [(HX0 - 0.05, H_EAVE - 0.06), (HCX, H_RIDGE - 0.10), (HX1 + 0.05, H_EAVE - 0.06)],
                  -5.02, -4.86, "plaster")
    # 山墙木构：系梁 / 主柱 / 斜枋 / 横枋 / 短柱
    GY = 1.00
    AP.lbox(b, "hall_gable_tie", (HCX, GY, 6.86), (5.56, 0.16, 0.21), "wood_dark", bevel=0.020)
    for sx in (-1, 1):
        AP.lbeam(b, "hall_gable_rafter_%d" % (sx + 1), (HCX + sx * 2.60, GY, 6.94), (HCX, GY, 14.50),
                 0.19, 0.14, "wood_dark")
    AP.lbox(b, "hall_gable_king", (HCX, GY, 10.69), (0.18, 0.13, 7.48), "wood_dark", bevel=0.016)
    AP.lbox(b, "hall_gable_collar", (HCX, GY, 9.14), (2.34, 0.14, 0.17), "wood_dark", bevel=0.016)
    for sx in (-1, 1):
        AP.lbox(b, "hall_gable_stud_%d" % (sx + 1), (HCX + sx * 1.13, GY, 8.04), (0.16, 0.12, 2.30), "wood_dark")
        AP.lbeam(b, "hall_gable_knee_%d" % (sx + 1), (HCX + sx * 2.46, GY + 0.01, 7.06),
                 (HCX + sx * 1.86, GY + 0.01, 8.86), 0.12, 0.11, "wood_mid")
    # 山墙玫瑰窗
    AP.rose_window(b, "hall_rose", (HCX, GY + 0.005, 11.30), 0.58, yaw=AP.FACE_Y, frame_mat="limestone_mid",
                   outer_band=0.17, petals=8, depth=0.18, recess_mat="roof_edge", trim_mat="gold")
    # 山墙骑士盾徽（蓝底金人字纹）
    _knight_shield(b, "hall_shield", HCX, GY + 0.015, 7.92, w=0.90, h=1.08)
    # 山墙顶金饰
    AP.diamond(b, "hall_gable_finial", (HCX, 1.26, 14.88), (0.20, 0.20, 0.26), "gold")
    AP.lcylinder(b, "hall_gable_finial_tip", (HCX, 1.26, 15.08), 0.038, 0.22, "gold", axis="Z", segs=6)

    # ---- 蓝釉陡坡屋顶（脊沿 Y）----
    b.roof_gable_y("hall_roof", -5.38, 1.28, HX0 - 0.40, HX1 + 0.40, HCX, H_EAVE - 0.02, H_RIDGE, 0.24,
                   "team", bottom=False, bevel=0.025, seg=1)
    b.roof_ridge("hall_ridge_cap", (HCX, -5.44, H_RIDGE + 0.055), (HCX, 1.34, H_RIDGE + 0.055), w=0.34, t=0.20,
                 mat="roof_edge", bevel=0.022)
    for sx, xe in ((-1, HX0 - 0.40), (1, HX1 + 0.40)):
        AP.lbeam(b, "hall_eave_%d" % (sx + 1), (xe, -5.38, H_EAVE - 0.10), (xe, 1.28, H_EAVE - 0.10),
                 0.14, 0.22, "roof_edge", up="Z")
        AP.lbeam(b, "hall_barge_f_%d" % (sx + 1), (HCX, 1.29, H_RIDGE + 0.03), (xe, 1.29, H_EAVE - 0.015),
                 0.20, 0.17, "wood_dark", up="Z", bevel=0.018)
        AP.lbeam(b, "hall_barge_b_%d" % (sx + 1), (HCX, -5.39, H_RIDGE + 0.03), (xe, -5.39, H_EAVE - 0.015),
                 0.20, 0.17, "wood_dark", up="Z", bevel=0.018)
        for k, yy in enumerate((-4.35, -3.25, -2.15, -1.05, 0.05, 1.05)):
            AP.lbeam(b, "hall_rib_%d_%d" % (sx + 1, k), (HCX, yy, H_RIDGE + 0.035), (xe, yy, H_EAVE + 0.030),
                     0.062, 0.050, "roof_edge", up="Z")
    # 屋顶小老虎窗（右侧坡，打破大坡面单调，不抢山墙）
    # 仅一个，位于 +X 坡后半段
    DOR_X, DOR_Y, DOR_Z = 3.12, -2.85, 9.25
    b.boxz("hall_dormer_body", DOR_X, DOR_Y, DOR_Z - 0.55, DOR_Z + 0.52, 1.06, 1.16, "plaster", bevel=0.022)
    b.roof_gable_y("hall_dormer_roof", DOR_Y - 0.66, DOR_Y + 0.72, DOR_X - 0.72, DOR_X + 0.72, DOR_X, DOR_Z + 0.38,
                   DOR_Z + 1.22, 0.14, "team", bottom=False, bevel=0.020)
    AP.lbox(b, "hall_dormer_tie", (DOR_X, DOR_Y + 0.62, DOR_Z + 0.40), (1.16, 0.10, 0.13), "wood_dark")
    AP.lbox(b, "hall_dormer_post", (DOR_X, DOR_Y + 0.62, DOR_Z + 0.76), (0.12, 0.10, 0.66), "wood_dark")
    AP.gothic_window(b, "hall_dormer_win", (DOR_X, DOR_Y + 0.585, DOR_Z - 0.34), 0.44, 0.72, yaw=AP.FACE_Y,
                     glass="amber_ivory", frame_mat="wood_dark", frame_band=0.10, pointed=0.46, depth=0.10, sill=False)

    # ---- 底层石作细节：扶壁 / 箭孔 / 石阶 / 正门 ----
    _buttress_y(b, "hall_butt_f_l", -0.62, HY1, 0.86, 2.56, w=0.46, proj=0.40)
    _buttress_x(b, "hall_butt_x_a", HX1, -1.72, 0.86, 2.50, w=0.46, proj=0.40)
    _buttress_x(b, "hall_butt_x_b", HX1, -4.18, 0.86, 2.50, w=0.46, proj=0.40)
    _arrow_slit_y(b, "hall_slit_f_l", -0.34, HY1, 1.86, h=0.88, w=0.12)
    _arrow_slit_y(b, "hall_slit_f_r", 2.52, HY1, 1.86, h=0.88, w=0.12)
    _arrow_slit_x(b, "hall_slit_x_a", HX1, -1.32, 1.88, h=0.88, w=0.12)
    _arrow_slit_x(b, "hall_slit_x_b", HX1, -3.42, 1.88, h=0.88, w=0.12)

    # 正门：双层石拱套 + 蓝漆双扇门 + 金嵌板/铁带/门环
    PX = 1.68
    DW = 0.70
    Z0 = 0.16
    ZS = 2.04
    RISE = 0.72
    Mp = Matrix.Translation((PX, HY1, 0.0))
    AP.arch_band(b, "portal_outer", DW, Z0, ZS, RISE, 0.26, 0.30, "limestone_mid", M=Mp,
                 pointed=0.28, n=4, y_back=-0.14, y_front=0.20, bevel=0.022)
    AP.arch_band(b, "portal_inner", DW - 0.015, Z0, ZS, RISE, 0.13, 0.20, "limestone", M=Mp,
                 pointed=0.28, n=4, y_back=0.14, y_front=0.34, bevel=0.018)
    ap_dark = AP.arch_pts(DW - 0.03, Z0, ZS, RISE - 0.02, 4, 0.28)
    AP.thick_poly(b, "portal_dark", [(PX + x, z) for x, z in ap_dark], HY1 - 0.20, HY1 - 0.04, "void")
    ap_door = AP.arch_pts(DW - 0.065, Z0 + 0.04, ZS, RISE - 0.04, 4, 0.28)
    AP.thick_poly(b, "portal_door", [(PX + x, z) for x, z in ap_door], HY1 - 0.03, HY1 + 0.065, "wood_mid", bevel=0.02)
    yd = HY1 + 0.070
    AP.lbox(b, "portal_astragal", (PX, yd + 0.025, (Z0 + ZS + RISE) * 0.5), (0.068, 0.055, ZS + RISE - Z0 - 0.10), "wood_dark")
    for sx in (-1, 1):
        dxp = PX + sx * 0.335
        AP.lbox(b, "door_panel_low_%d" % (sx + 1), (dxp, yd + 0.025, 0.66), (0.39, 0.040, 0.74), "team", bevel=0.012)
        AP.lbox(b, "door_panel_low_t_%d" % (sx + 1), (dxp, yd + 0.050, 0.66), (0.26, 0.028, 0.60), "wood_mid")
        for kz in (-0.405, 0.405):
            AP.lbox(b, "door_panel_ht_%d_%d" % (sx + 1, 1 if kz > 0 else 0), (dxp, yd + 0.052, 0.66 + kz),
                    (0.43, 0.030, 0.050), "team_trim")
        ppts = [(dxp - 0.185, 1.24), (dxp + 0.185, 1.24), (dxp + 0.185, 1.76), (dxp, 1.94), (dxp - 0.185, 1.76)]
        AP.poly_local(b, "door_panel_up_%d" % (sx + 1), ppts, yd + 0.042, "team")
        AP.ribbon_strip(b, "door_panel_up_t_%d" % (sx + 1),
                        [(dxp - 0.195, yd + 0.055, 1.24), (dxp - 0.195, yd + 0.055, 1.76),
                         (dxp, yd + 0.055, 1.95), (dxp + 0.195, yd + 0.055, 1.76),
                         (dxp + 0.195, yd + 0.055, 1.24)], 0.024, 0.028, "team_trim")
        for k, zz in enumerate((0.40, 0.98, 1.56)):
            AP.lbox(b, "door_strap_%d_%d" % (sx + 1, k), (PX + sx * 0.40, yd + 0.068, zz), (0.52, 0.036, 0.070),
                    "iron", bevel=0.010)
        AP.lcylinder(b, "door_ring_base_%d" % (sx + 1), (PX + sx * 0.12, yd + 0.085, 1.06), 0.060, 0.045, "gold", axis="Y", segs=8)
        AP.lcylinder(b, "door_ring_%d" % (sx + 1), (PX + sx * 0.12, yd + 0.105, 0.995), 0.105, 0.038, "gold", axis="Y", segs=10)
        AP.lcylinder(b, "door_ring_hole_%d" % (sx + 1), (PX + sx * 0.12, yd + 0.126, 0.995), 0.062, 0.030, "wood_mid", axis="Y", segs=8)
    # 三级石阶（朝 +Y）
    for k, (sy, topz, ww, dd, mt) in enumerate((
            (1.10, 0.19, 2.18, 0.58, "limestone_mid"), (1.52, 0.125, 2.44, 0.48, "limestone"),
            (1.92, 0.060, 2.72, 0.42, "limestone_mid"))):
        b.boxz("portal_step_%d" % k, PX, sy, 0.0, topz, ww, dd, mt, bevel=0.028)
    # 门侧壁灯
    for sx in (-1, 1):
        lx = PX + sx * 1.04
        AP.lbeam(b, "portal_lamp_arm_%d" % (sx + 1), (lx, HY1 + 0.04, 2.62), (lx, HY1 + 0.38, 2.62), 0.070, 0.070, "iron", up="Z")
        AP.lbeam(b, "portal_lamp_hang_%d" % (sx + 1), (lx, HY1 + 0.33, 2.62), (lx, HY1 + 0.33, 2.48), 0.042, 0.042, "iron", up="Z")
        BP.build_lantern(b, "portal_lamp_%d" % (sx + 1), lx, HY1 + 0.33, 2.20, size=0.20, h=0.27)

    # =====================================================================
    # D. 马厩翼（-X 侧，低一档的深板岩屋顶）：两开间 + 半高蓝漆料门 + 战马
    # =====================================================================
    # 后墙 / 外侧墙（石砌，落地 z=0）
    b.boxz("st_back_plinth", SCX, SY_B, 0.0, 0.82, (SX1 - SX0) + 0.10, 0.38, "limestone_mid", bevel=0.030)
    b.boxz("st_back_wall", SCX, SY_B, 0.78, S_EAVE + 0.06, (SX1 - SX0), 0.28, "limestone", bevel=0.025)
    b.boxz("st_end_plinth", SX0, (SY_B + SY_F) * 0.5, 0.0, 0.82, 0.38, (SY_F - SY_B) + 0.12, "limestone_mid", bevel=0.030)
    b.boxz("st_end_wall", SX0, (SY_B + SY_F) * 0.5, 0.78, S_EAVE + 0.06, 0.28, (SY_F - SY_B) + 0.04, "limestone", bevel=0.025)
    # 后墙外侧木构（仅 +Y 背向，做完整）
    gable_yz(b, "st_gable_l", SX0 - 0.02, SY_B, SY_F, S_RIDGE_Y, S_EAVE - 0.03, S_RIDGE - 0.04, 0.26, "limestone")
    gable_yz(b, "st_gable_r", SX1 + 0.02, SY_B, SY_F, S_RIDGE_Y, S_EAVE - 0.03, S_RIDGE - 0.06, 0.24, "plaster")
    # 屋顶：深板岩（让主厅蓝顶保持第一层级）
    b.roof_gable_x("st_roof", SX0 - 0.32, SX1 + 0.12, SY_F + 0.42, SY_B - 0.40, S_RIDGE_Y, S_EAVE - 0.02, S_RIDGE,
                   0.20, "roof_pale", bottom=False, bevel=0.024, seg=1)
    b.roof_ridge("st_ridge_cap", (SX0 - 0.36, S_RIDGE_Y, S_RIDGE + 0.045), (SX1 + 0.16, S_RIDGE_Y, S_RIDGE + 0.045),
                 w=0.30, t=0.18, mat="roof_edge", bevel=0.022)
    for sx, xe in ((-1, SX0 - 0.32), (1, SX1 + 0.12)):
        AP.lbeam(b, "st_barge_%d" % (sx + 1), (xe, S_RIDGE_Y, S_RIDGE + 0.02), (xe, SY_F + 0.42, S_EAVE - 0.02),
                 0.13, 0.20, "wood_dark", up="Z")
        AP.lbeam(b, "st_barge_b_%d" % (sx + 1), (xe, S_RIDGE_Y, S_RIDGE + 0.02), (xe, SY_B - 0.40, S_EAVE - 0.02),
                 0.13, 0.20, "wood_dark", up="Z")
        for k, xx in enumerate((-5.55, -4.45, -3.35, -2.25, -1.20)):
            AP.lbeam(b, "st_rib_%d_%d" % (sx + 1, k), (xx, S_RIDGE_Y, S_RIDGE + 0.030), (xx, SY_F + 0.40, S_EAVE + 0.015),
                     0.056, 0.046, "roof_edge", up="Z")
            AP.lbeam(b, "st_rib_b_%d_%d" % (sx + 1, k), (xx, S_RIDGE_Y, S_RIDGE + 0.030), (xx, SY_B - 0.38, S_EAVE + 0.015),
                     0.056, 0.046, "roof_edge", up="Z")
    AP.lbeam(b, "st_eave_f", (SX0 - 0.32, SY_F + 0.42, S_EAVE - 0.10), (SX1 + 0.12, SY_F + 0.42, S_EAVE - 0.10),
             0.13, 0.21, "roof_edge", up="Z")
    AP.lbeam(b, "st_eave_b", (SX0 - 0.32, SY_B - 0.40, S_EAVE - 0.10), (SX1 + 0.12, SY_B - 0.40, S_EAVE - 0.10),
             0.13, 0.21, "roof_edge", up="Z")
    # 前檐蓝金封檐板（队色沿马厩水平线展开，低一档）
    AP.lbox(b, "st_valance_blue", (SCX - 0.08, SY_F + 0.43, S_EAVE - 0.18), (4.98, 0.065, 0.26), "team", bevel=0.014)
    AP.lbox(b, "st_valance_trim", (SCX - 0.08, SY_F + 0.445, S_EAVE - 0.335), (5.02, 0.055, 0.055), "team_trim")
    # 前檐柱 / 石础 / 额枋 / 斜撑
    POST_X = (-5.70, -3.38, -1.04)
    PY = SY_F
    for k, xx in enumerate(POST_X):
        b.boxz("st_post_base_%d" % k, xx, PY, 0.0, 0.44, 0.38, 0.38, "limestone_mid", bevel=0.028)
        b.boxz("st_post_cap_%d" % k, xx, PY, 0.42, 0.52, 0.31, 0.31, "limestone", bevel=0.020)
        b.boxz("st_post_%d" % k, xx, PY, 0.50, S_EAVE - 0.18, 0.22, 0.22, "wood_dark", bevel=0.020)
    AP.lbox(b, "st_header", (SCX - 0.08, PY, S_EAVE - 0.22), (4.96, 0.25, 0.25), "wood_dark", bevel=0.020)
    for k, xx in enumerate(POST_X):
        dirs = []
        if k > 0:
            dirs.append(-1)
        if k < len(POST_X) - 1:
            dirs.append(1)
        for di, sgn in enumerate(dirs):
            x0, x1 = xx + sgn * 0.14, xx + sgn * 0.66
            AP.lbeam(b, "st_knee_%d_%d" % (k, di), (x0, PY + 0.01, S_EAVE - 0.92), (x1, PY + 0.01, S_EAVE - 0.34),
                     0.085, 0.105, "wood_dark", up="Z")
    # 隔栏（两开间之间）
    DIVX = -3.38
    AP.lbox(b, "st_divider", (DIVX, (SY_B + SY_F) * 0.5, 0.86), (0.13, 4.86, 1.66), "wood_mid", bevel=0.020)
    AP.lbox(b, "st_divider_top", (DIVX, (SY_B + SY_F) * 0.5, 1.74), (0.21, 4.96, 0.14), "wood_dark", bevel=0.020)
    AP.lbox(b, "st_divider_batten_a", (DIVX + 0.072, (SY_B + SY_F) * 0.5, 0.48), (0.04, 4.74, 0.11), "wood_dark")
    AP.lbox(b, "st_divider_batten_b", (DIVX + 0.072, (SY_B + SY_F) * 0.5, 1.22), (0.04, 4.74, 0.11), "wood_dark")
    # 近侧开间（栗马进食）：低蓝漆料门 + 草槽 + 干草
    stable_gate_y(b, "st_feed_gate", -2.21, SY_F + 0.02, 0.0, 2.08, 0.48, paint_frac=1.0,
                  panel="wood_warm", wood="wood_dark", straps=True)
    # 外侧开间（米灰战马）：蓝漆半高栏门（让开间一眼读成马厩隔间，而不是货摊）
    stable_gate_y(b, "st_grey_gate", -4.55, SY_F + 0.02, 0.0, 2.08, 0.98, paint_frac=0.58,
                  panel="wood_warm", wood="wood_dark", straps=True)
    MX, MY, MZ = -2.21, 0.36, 0.46
    b.boxz("manger_bottom", MX, MY, MZ, MZ + 0.070, 1.42, 0.62, "wood_mid", bevel=0.015)
    for sx in (-1, 1):
        b.boxz("manger_side_%d" % (sx + 1), MX + sx * 0.68, MY, MZ, MZ + 0.24, 0.085, 0.66, "wood_dark", bevel=0.015)
    b.boxz("manger_back", MX, MY - 0.30, MZ, MZ + 0.25, 1.44, 0.085, "wood_dark", bevel=0.015)
    b.boxz("manger_front", MX, MY + 0.30, MZ, MZ + 0.18, 1.46, 0.095, "wood_dark", bevel=0.018)
    AP.lbox(b, "manger_hay_a", (MX - 0.27, MY + 0.02, MZ + 0.14), (0.66, 0.42, 0.19), "straw", rot=(0, 0, D(3)), bevel=0.032)
    AP.lbox(b, "manger_hay_b", (MX + 0.31, MY - 0.02, MZ + 0.135), (0.60, 0.40, 0.18), "straw", rot=(0, 0, D(-4)), bevel=0.032)
    for k, (ox, oy, oz, ln, rz) in enumerate(((-0.28, 0.05, 0.09, 0.30, 18), (0.25, 0.12, 0.08, 0.28, -24),
                                                (0.02, 0.19, 0.05, 0.34, 7))):
        AP.lbox(b, "manger_wisp_%d" % k, (MX + ox, MY + oy, MZ + 0.18 + oz * 0.4), (ln, 0.035, 0.035), "straw",
                rot=(D(8), 0.0, D(rz)))
    # 栗马：低头在草槽进食（blanket kit）
    AP.build_cavalry_horse(b, "horse_chestnut", (-2.21, -1.22, 0.020), 0.0, scale=0.95,
                           coat="horse_chestnut", dark="horse_dark", pose="feed", kit="blanket",
                           socks="hind", blaze=True)
    # 外侧开间：米灰战马披鞍站立（全副马具）
    AP.build_cavalry_horse(b, "horse_grey", (-4.55, -0.95, 0.020), 0.0, scale=1.00,
                           coat="horse_coat", dark="horse_dark", pose="stand", kit="full",
                           socks="front", blaze=True)
    # 干草捆 / 水桶（马厩内角落）
    AP.build_hay_bale(b, "st_hay_a", (-1.42, -3.72, 0.30), size=(0.66, 0.84, 0.54), rot_z=4)
    AP.build_hay_bale(b, "st_hay_b", (-1.44, -3.70, 0.83), size=(0.62, 0.80, 0.48), rot_z=-5)
    AP.build_bucket(b, "st_bucket", (-5.34, -0.36, 0.030), r=0.17, h=0.27, mat="wood_mid")
    # 马厩前檐两盏暖灯（挂在前额枋下，照亮开间与马匹，不在深处）
    for k, lx in enumerate((-4.56, -2.22)):
        AP.lcylinder(b, "st_lamp_chain_%d" % k, (lx, SY_F + 0.10, 2.82), 0.024, 0.34, "iron", axis="Z", segs=5)
        BP.build_lantern(b, "st_lamp_%d" % k, lx, SY_F + 0.10, 2.42, size=0.19, h=0.26)
    # 马厩中柱的骑士盾徽（替代原先像店招的垂旗：明确军事/骑士团身份）
    _knight_shield(b, "st_crest", -3.38, SY_F + 0.155, 2.28, w=0.64, h=0.76)

    # =====================================================================
    # E. 前场功能件：枪架 / 第三匹马 + 拴马柱 / 水槽 / 草垛
    # =====================================================================
    # 骑士团枪架（主厅门左侧墙前，靠近马厩与正门之间）
    _lance_rack(b, "lance_rack", -0.74, 0.26, 1.12, z0=0.0)
    # 第三匹马：拴在马厩前沿的拴马柱旁（不是院心），面向 +Y 略偏 +X
    H_ORIGIN = (-5.14, 2.42, 0.022)
    H_YAW = -4.0
    AP.build_cavalry_horse(b, "horse_bay_hitch", H_ORIGIN, H_YAW, scale=1.00, coat="horse_bay", dark="horse_dark",
                           pose="stand", kit="full", socks="hind", blaze=True)
    HX, HY = -4.06, 2.92
    b.boxz("hitch_base", HX, HY, 0.0, 0.26, 0.46, 0.46, "limestone_mid", bevel=0.032)
    b.boxz("hitch_base2", HX, HY, 0.24, 0.34, 0.34, 0.34, "limestone", bevel=0.024)
    b.boxz("hitch_post", HX, HY, 0.32, 1.88, 0.22, 0.22, "wood_dark", bevel=0.024)
    AP.diamond(b, "hitch_cap", (HX, HY, 1.96), (0.25, 0.25, 0.18), "gold")
    AP.lbox(b, "hitch_arm", (HX - 0.12, HY + 0.05, 1.62), (0.50, 0.075, 0.085), "wood_dark", rot=(0, 0, D(-14)), bevel=0.015)
    AP.lcylinder(b, "hitch_ring", (HX - 0.32, HY + 0.14, 1.48), 0.105, 0.052, "gold", axis="Y", segs=8)
    AP.lcylinder(b, "hitch_ring_in", (HX - 0.32, HY + 0.155, 1.48), 0.058, 0.042, "void", axis="Y", segs=8)
    Rz = Matrix.Rotation(D(H_YAW), 3, "Z")
    for sx in (-1, 1):
        bit_w = Vector(H_ORIGIN) + Rz @ (Vector((sx * 0.092, 1.49, 1.645)) * 0.95)
        ring_w = Vector((HX - 0.32, HY + 0.14, 1.46))
        sag_rope(b, "hitch_rein_%d" % (sx + 1), tuple(bit_w), tuple(ring_w), sag=0.20, thick=0.026, segs=4)
    # 草垛（马厩外侧前角，两捆叠放）
    AP.build_hay_bale(b, "yard_hay_a", (-5.55, 1.12, 0.30), size=(0.80, 0.58, 0.54), rot_z=-4)
    AP.build_hay_bale(b, "yard_hay_b", (-5.50, 1.16, 0.84), size=(0.74, 0.54, 0.48), rot_z=5)
    # 马厩外侧墙脚小木桶（补生活感，不抢）
    AP.build_bucket(b, "yard_bucket", (-5.28, 1.92, 0.016), r=0.16, h=0.27, mat="wood_mid")

    return b
