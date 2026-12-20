# -*- coding: utf-8 -*-
"""gen_art05.py —— ART_05 联盟建筑翻新（BUILDING_DELIVERY_V2.2）。

工作集（严格 allowlist，7 座）：
    哨塔 / 伐木场 / 农场 / 铁匠铺 / 城镇大厅 / 驻军堡 / 兵营

用法（工程根目录）：
    "D:/bl2/blender.exe" -b --factory-startup --python 工具与脚本/generators/gen_art05.py -- --asset all
    ... --asset 哨塔
    ... --asset 伐木场,农场,铁匠铺

产出：
    建筑/联盟/<建筑名>/<建筑名>.glb
统计（只描述、不设三角面上限）：
    _temp_qc/ART_05/meta/gen_<建筑名>.json
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LIB = ROOT / "工具与脚本" / "lib"
for _p in (str(HERE), str(LIB)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import wi_building_parts as BP  # noqa: E402
import wi_art03_parts as AP  # noqa: E402
import wi_art05_parts as P  # noqa: E402

D = math.radians
TAU = math.tau

QC_DIR = ROOT / "_temp_qc" / "ART_05" / "meta"
ATLAS_DIR = ROOT / "_temp_qc" / "ART_05" / "_atlas"


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights):
        for it in list(coll):
            try:
                coll.remove(it)
            except Exception:
                pass


# ===========================================================================
# 01 · 哨塔 / watchtower
# ===========================================================================

def build_watchtower():
    """联盟正规军野战瞭望塔：四根方木柱 + 石垫铁靴 + 单层挑台 + 半遮雨棚。
    去掉石屋、二层挑台、外挂长梯、院台与仪仗旗；重复部署像标准件。"""
    b = BP.ArchBuilder("哨塔", "WT")
    S = 1.25          # 柱距半宽
    POST = 0.23
    PAD = 0.68

    # ---- 地面垫石与铁靴（4 组）----
    for sx in (-1, 1):
        for sy in (-1, 1):
            tag = "pad_%s%s" % ("L" if sx < 0 else "R", "B" if sy < 0 else "F")
            x, y = sx * S, sy * S
            # 踩实土斑（低矮、局部）
            P.bx(b, tag + "_earth", x - 0.52, x + 0.52, y - 0.52, y + 0.52, 0.0, 0.035, "earth_dark")
            P.bx(b, tag + "_stone0", x - PAD * 0.5, x + PAD * 0.5, y - PAD * 0.5, y + PAD * 0.5,
                 0.03, 0.24, "limestone_mid", bevel=0.03)
            P.bx(b, tag + "_stone1", x - PAD * 0.42, x + PAD * 0.42, y - PAD * 0.42, y + PAD * 0.42,
                 0.24, 0.34, "limestone", bevel=0.025)
            # 铁靴：四片包角 + 底板 + 螺栓
            P.bx(b, tag + "_shoe", x - 0.19, x + 0.19, y - 0.19, y + 0.19, 0.34, 0.56, "iron", bevel=0.02)
            P.bx(b, tag + "_shoe_top", x - 0.155, x + 0.155, y - 0.155, y + 0.155, 0.56, 0.61, "wood_mid")
            for bx_ in (-0.145, 0.145):
                for by_ in (-0.145, 0.145):
                    b.disc(tag + "_bolt_%d_%d" % (int(bx_ * 100), int(by_ * 100)),
                           (x + bx_ * 1.0, y + by_ * 1.0, 0.485), 0.032, 0.05, 6, "gold")
    # ---- 四根方木柱 ----
    for sx in (-1, 1):
        for sy in (-1, 1):
            tag = "post_%s%s" % ("L" if sx < 0 else "R", "B" if sy < 0 else "F")
            P.bx(b, tag, sx * S - POST * 0.5, sx * S + POST * 0.5,
                 sy * S - POST * 0.5, sy * S + POST * 0.5, 0.36, 5.34, "wood_dark", bevel=0.024)
            # 柱脚铁箍与柱顶铁箍
            P.bx(b, tag + "_strap_b", sx * S - 0.135, sx * S + 0.135, sy * S - 0.135, sy * S + 0.135,
                 0.60, 0.70, "iron")
            P.bx(b, tag + "_strap_t", sx * S - 0.135, sx * S + 0.135, sy * S - 0.135, sy * S + 0.135,
                 4.56, 4.66, "iron")

    # ---- 横梁：下腰梁（1.86–2.06）与上承梁（4.62–4.86）----
    for sy in (-1, 1):
        P.bx(b, "girt_low_y%d" % (sy + 1), -S + POST * 0.5, S - POST * 0.5,
             sy * S - 0.085, sy * S + 0.085, 1.86, 2.06, "wood_mid", bevel=0.018)
        P.bx(b, "girt_up_y%d" % (sy + 1), -S - 0.10, S + 0.10,
             sy * S - 0.10, sy * S + 0.10, 4.62, 4.86, "wood_dark", bevel=0.02)
    for sx in (-1, 1):
        P.bx(b, "girt_low_x%d" % (sx + 1), sx * S - 0.085, sx * S + 0.085,
             -S + POST * 0.5, S - POST * 0.5, 1.86, 2.06, "wood_mid", bevel=0.018)
        P.bx(b, "girt_up_x%d" % (sx + 1), sx * S - 0.10, sx * S + 0.10,
             -S - 0.10, S + 0.10, 4.62, 4.86, "wood_dark", bevel=0.02)

    # ---- 每面一道受控斜撑（从下腰梁角到上承梁对角；风车式排布）----
    z0b, z1b = 2.06, 4.62
    P.beam(b, "brace_front", (-S + 0.16, S, z0b), (S - 0.16, S, z1b), 0.10, 0.15, "wood_mid", up="Z", bevel=0.014)
    P.beam(b, "brace_right", (S, S - 0.16, z0b), (S, -S + 0.16, z1b), 0.10, 0.15, "wood_mid", up="Z", bevel=0.014)
    P.beam(b, "brace_back", (S - 0.16, -S, z0b), (-S + 0.16, -S, z1b), 0.10, 0.15, "wood_mid", up="Z", bevel=0.014)
    P.beam(b, "brace_left", (-S, -S + 0.16, z0b), (-S, S - 0.16, z1b), 0.10, 0.15, "wood_mid", up="Z", bevel=0.014)

    # ---- 挑台：托梁 + 铺板（5.02–5.30）----
    DECK = 1.82
    for yj in (-S, 0.0, S):
        P.bx(b, "joist_y%d" % int(yj * 10 + 20), -DECK + 0.04, DECK - 0.04,
             yj - 0.075, yj + 0.075, 4.98, 5.20, "wood_dark", bevel=0.014)
    for k in range(9):
        ya = -DECK + k * (2 * DECK / 9.0)
        yb = ya + (2 * DECK / 9.0)
        mat = "wood_warm" if k % 2 == 0 else "wood_warm"
        P.bx(b, "deck_%d" % k, -DECK, DECK, ya + 0.012, yb - 0.012, 5.20, 5.30, mat, bevel=0.010)

    # ---- 栏板（高 1.0 m；正面与右侧带蓝漆板，背面完整，右侧留直梯口）----
    ZD = 5.30
    RH = 1.0
    LAD_Y = -0.62
    GAP0, GAP1 = LAD_Y - 0.44, LAD_Y + 0.44
    for sx in (-1, 1):
        x = sx * 1.76
        P.bx(b, "rail_side_%d_base" % (sx + 1), x - 0.055, x + 0.055, -1.78, 1.78, ZD, ZD + 0.14, "wood_dark", bevel=0.012)
        for yy in (-1.74, -0.58, 0.58, 1.74):
            P.bx(b, "rail_side_%d_post_%d" % (sx + 1, int(yy * 10 + 30)), x - 0.06, x + 0.06,
                 yy - 0.06, yy + 0.06, ZD + 0.14, ZD + RH + 0.06, "wood_mid", bevel=0.012)
        P.bx(b, "rail_side_%d_top" % (sx + 1), x - 0.075, x + 0.075, -1.80, 1.80,
             ZD + RH - 0.02, ZD + RH + 0.08, "wood_warm", bevel=0.014)
    # 右侧（+X，朝图标相机）：梯口 y∈[GAP0,GAP1] 处断开上栏与漆板
    xr = 1.76
    # 覆盖 base 上方的缺口感：把右侧 base 在梯口截断（上面已铺通长，视觉上由梯口踏板跨过）
    for ya, yb_, tag in ((-1.80, GAP0, "a"), (GAP1, 1.80, "b")):
        P.bx(b, "rail_right_top_" + tag, xr - 0.075, xr + 0.075, ya, yb_, ZD + RH - 0.02, ZD + RH + 0.08,
             "wood_warm", bevel=0.014)
    for ya, yb_, tag in ((-1.76, GAP0, "a"), (GAP1, 1.76, "b")):
        P.bx(b, "rail_right_mid_" + tag, xr - 0.042, xr + 0.042, ya, yb_, ZD + 0.48, ZD + 0.56, "wood_warm", bevel=0.01)
    # 右侧蓝漆板：前段通长 + 后段短段（梯口两侧）
    P.bx(b, "rail_right_panel_f", xr + 0.045, xr + 0.095, GAP1 + 0.04, 1.52, ZD + 0.26, ZD + 0.64, "team")
    P.bx(b, "rail_right_trim_f", xr + 0.050, xr + 0.105, GAP1 + 0.02, 1.54, ZD + 0.64, ZD + 0.70, "team_trim")
    P.bx(b, "rail_right_panel_b", xr + 0.045, xr + 0.095, -1.56, GAP0 - 0.04, ZD + 0.26, ZD + 0.64, "team")
    P.bx(b, "rail_right_trim_b", xr + 0.050, xr + 0.105, -1.58, GAP0 - 0.02, ZD + 0.64, ZD + 0.70, "team_trim")
    # 左侧：木裙板，不刷蓝（把蓝色留给正面/右侧主视角）
    P.bx(b, "rail_left_panel", -xr - 0.075, -xr - 0.035, -1.50, 1.50, ZD + 0.22, ZD + 0.70, "wood_mid")
    # 正栏（y=+1.76）
    yf = 1.76
    P.bx(b, "rail_front_base", -1.78, 1.78, yf - 0.055, yf + 0.055, ZD, ZD + 0.14, "wood_dark", bevel=0.012)
    for xx in (-1.74, -0.58, 0.58, 1.74):
        P.bx(b, "rail_front_post_%d" % int(xx * 10 + 30), xx - 0.06, xx + 0.06,
             yf - 0.06, yf + 0.06, ZD + 0.14, ZD + RH + 0.06, "wood_mid", bevel=0.012)
    P.bx(b, "rail_front_top", -1.80, 1.80, yf - 0.075, yf + 0.075, ZD + RH - 0.02, ZD + RH + 0.08,
         "wood_warm", bevel=0.014)
    P.bx(b, "rail_front_mid", -1.62, 1.62, yf - 0.040, yf + 0.040, ZD + 0.46, ZD + 0.54, "wood_warm", bevel=0.01)
    P.bx(b, "rail_front_panel", -1.52, 1.52, yf + 0.045, yf + 0.095, ZD + 0.26, ZD + 0.64, "team")
    P.bx(b, "rail_front_trim", -1.54, 1.54, yf + 0.050, yf + 0.105, ZD + 0.64, ZD + 0.70, "team_trim")
    # 后栏完整（无缺口）
    yb_ = -1.76
    P.bx(b, "rail_back_base", -1.78, 1.78, yb_ - 0.055, yb_ + 0.055, ZD, ZD + 0.14, "wood_dark", bevel=0.012)
    for xx in (-1.74, -0.58, 0.58, 1.74):
        P.bx(b, "rail_back_post_%d" % int(xx * 10 + 30), xx - 0.06, xx + 0.06,
             yb_ - 0.06, yb_ + 0.06, ZD + 0.14, ZD + RH + 0.06, "wood_mid", bevel=0.012)
    P.bx(b, "rail_back_top", -1.80, 1.80, yb_ - 0.075, yb_ + 0.075, ZD + RH - 0.02, ZD + RH + 0.08,
         "wood_warm", bevel=0.014)
    P.bx(b, "rail_back_panel", -1.50, 1.50, yb_ - 0.075, yb_ - 0.035, ZD + 0.22, ZD + 0.70, "wood_mid")

    # ---- 右侧后段直梯：从地面到挑台，穿入右栏缺口，两条横臂锁在上下腰梁上 ----
    LAD_X = 1.96
    for sy in (-1, 1):
        P.bx(b, "ladder_pad_%d" % (sy + 1), LAD_X - 0.18, LAD_X + 0.18,
             LAD_Y + sy * 0.31 - 0.17, LAD_Y + sy * 0.31 + 0.17, 0.0, 0.08, "limestone_mid", bevel=0.02)
    P.ladder_y(b, "ladder", LAD_X, LAD_Y, 0.08, 6.46, width=0.62, rail=0.075, rung=0.058, step=0.34,
               mat="wood_warm")
    # 梯顶弯接右栏
    for sy in (-1, 1):
        yy = LAD_Y + sy * 0.31
        P.beam(b, "ladder_hook_%d" % (sy + 1), (LAD_X, yy, 6.46), (xr + 0.04, yy, 6.44),
               0.075, 0.075, "wood_warm", up="Z", bevel=0.01)
    # 两条横向托臂（上腰梁 / 下腰梁 → 梯轨）
    for zz, tag in ((4.74, "up"), (1.96, "low")):
        P.beam(b, "ladder_arm_" + tag, (1.25 - 0.02, LAD_Y, zz), (LAD_X, LAD_Y, zz),
               0.085, 0.11, "wood_dark", up="Z", bevel=0.012)
    # 挑台下的 4 根角撑（柱 → 挑台梁端）
    for sx in (-1, 1):
        for sy in (-1, 1):
            P.beam(b, "knee_%d_%d" % (sx + 1, sy + 1), (sx * (S + 0.10), sy * S, 4.28),
                   (sx * 1.66, sy * (S + 0.02), 4.98), 0.09, 0.11, "wood_mid", up="Z", bevel=0.01)

    # ---- 半遮雨棚（覆盖挑台后半部，蓝帆布顶 + 木椽 + 金边）----
    CY0, CY1 = -1.54, 0.16
    CZ_F, CZ_B = 6.78, 7.18
    CHW = 1.26
    for sx in (-1, 1):
        for yy, zt in ((CY0 + 0.14, CZ_B - 0.20), (CY1 - 0.14, CZ_F - 0.20)):
            P.bx(b, "canopy_post_%d_%d" % (sx + 1, int(yy * 10 + 30)), sx * 1.06 - 0.065,
                 sx * 1.06 + 0.065, yy - 0.065, yy + 0.065, ZD, zt, "wood_dark", bevel=0.012)
        # 纵向檐梁
        P.beam(b, "canopy_plate_%d" % (sx + 1), (sx * 1.06, CY0, CZ_B - 0.10),
               (sx * 1.06, CY1, CZ_F - 0.10), 0.10, 0.12, "wood_dark", up="Z", bevel=0.012)
    # 前檐横梁
    P.bx(b, "canopy_front_beam", -1.18, 1.18, CY1 - 0.09, CY1 + 0.03, CZ_F - 0.17, CZ_F - 0.03,
         "wood_dark", bevel=0.014)
    P.bx(b, "canopy_back_beam", -1.18, 1.18, CY0 - 0.03, CY0 + 0.09, CZ_B - 0.17, CZ_B - 0.03,
         "wood_dark", bevel=0.014)
    # 帆布顶（team）与三道压条
    P.slab(b, "canopy_canvas", [(-CHW, CY0 - 0.16, CZ_B), (CHW, CY0 - 0.16, CZ_B),
                                (CHW, CY1 + 0.16, CZ_F), (-CHW, CY1 + 0.16, CZ_F)],
           0.075, "team")
    for k in range(4):
        xx = -0.90 + k * 0.60
        P.beam(b, "canopy_batten_%d" % k, (xx, CY0 - 0.14, CZ_B + 0.075),
               (xx, CY1 + 0.14, CZ_F + 0.075), 0.055, 0.05, "wood_mid", up="Z")
    P.bx(b, "canopy_trim_front", -CHW - 0.02, CHW + 0.02, CY1 + 0.148, CY1 + 0.20, CZ_F - 0.075, CZ_F + 0.035, "team_trim")
    P.bx(b, "canopy_trim_back", -CHW - 0.02, CHW + 0.02, CY0 - 0.20, CY0 - 0.148, CZ_B - 0.075, CZ_B + 0.035, "team_trim")

    # ---- 小信号旗（单面燕尾，短杆，固定在右前棚柱）----
    FX, FY = 1.06, CY1 - 0.14
    b.beam("signal_staff", (FX, FY, 7.02), (FX, FY, 8.02), 0.06, 0.06, "wood_dark", up="Z")
    b.disc("signal_staff_cap", (FX, FY, 8.04), 0.075, 0.14, 6, "gold")
    P.poly_y(b, "signal_flag", [(FX, 7.94), (FX + 0.62, 7.86), (FX + 0.44, 7.64),
                                (FX + 0.62, 7.44), (FX, 7.50)], FY - 0.025, FY + 0.025, "team")
    P.bx(b, "signal_flag_trim", FX - 0.02, FX + 0.04, FY - 0.032, FY + 0.032, 7.50, 7.96, "team_trim")

    # ---- 挑台上的工作小品：绳盘 + 信号号角（低矮，不挡轮廓）----
    b.lathe("rope_coil", [(0.26, ZD + 0.07, -0.95, 0.55), (0.28, ZD + 0.10, -0.95, 0.55),
                          (0.26, ZD + 0.17, -0.95, 0.55), (0.18, ZD + 0.19, -0.95, 0.55)],
            10, "site_rope")
    b.lathe("rope_coil_in", [(0.10, ZD + 0.185, -0.95, 0.55), (0.175, ZD + 0.20, -0.95, 0.55)],
            8, "wood_dark")
    # 挂在正栏内侧的信号号角（短锥 + 金箍）
    b.taper("horn_body", (-0.95, 1.60, 6.16), (-0.45, 1.60, 5.94), 0.06, 0.24, 0.06, 0.24, "bronze", up="Z")
    b.disc("horn_rim", (-0.45, 1.60, 5.94), 0.135, 0.05, 8, "gold")
    return b


# ===========================================================================
# 02 · 伐木场 / lumber_mill
# ===========================================================================

def build_lumber_mill():
    """半开放木作坊：后侧短棚 + 蓝色帆布雨棚；中央立式排锯穿过粗圆木，
    新锯端面朝 +Y 玩法镜头；一侧整齐码放与哨塔立柱同截面的浅色方木。"""
    b = BP.ArchBuilder("伐木场", "LM")

    # ---- 场地：不规则夯土院（收得很紧，不铺展示台）----
    yard = [(-4.30, -3.20, 0.10), (4.05, -3.20, 0.10), (4.62, -2.60, 0.10), (4.62, 2.20, 0.10),
            (3.95, 3.16, 0.10), (2.65, 3.34, 0.10), (-3.25, 3.22, 0.10), (-4.40, 2.35, 0.10),
            (-4.62, -1.40, 0.10), (-4.50, -2.65, 0.10)]
    P.ground_slab(b, "yard", [(x, y) for x, y, _ in yard], 0.10, 0.10, "earth")
    # 锯末浅斑（排锯正下方与前方）
    P.bx(b, "sawdust", -0.05, 1.55, -0.62, 0.72, 0.10, 0.135, "sand")
    P.bx(b, "sawdust2", 0.42, 1.15, 0.72, 1.30, 0.10, 0.125, "canvas_flax")
    for k, (cx, cy, sx, sy) in enumerate(((-0.55, 0.90, 0.5, 0.35), (1.85, 0.45, 0.45, 0.4), (0.05, 1.72, 0.35, 0.3))):
        P.bx(b, "earth_patch_%d" % k, cx - sx * 0.5, cx + sx * 0.5, cy - sy * 0.5, cy + sy * 0.5,
             0.10, 0.118, "earth_dark")

    # ---- 后侧短棚（3.4 × 2.35 m；后墙 + 左墙 + 单坡石板顶；正面敞开）----
    SX0, SX1, SY0, SY1 = -4.30, -0.95, -3.08, -0.78
    ZE_F, ZE_B = 3.02, 3.86
    P.bx(b, "shed_plinth_back", SX0 - 0.05, SX1 + 0.05, SY0 - 0.09, SY0 + 0.15, 0.10, 0.32, "limestone_mid", bevel=0.025)
    P.bx(b, "shed_plinth_left", SX0 - 0.08, SX0 + 0.13, SY0 - 0.09, SY1 + 0.06, 0.10, 0.32, "limestone_mid", bevel=0.025)
    # 后墙（下段深木裙板 / 上段暖木板 + 压条）
    P.bx(b, "shed_back_low", SX0, SX1, SY0 - 0.02, SY0 + 0.09, 0.32, 1.45, "wood_mid", bevel=0.02)
    P.bx(b, "shed_back_up", SX0, SX1, SY0 - 0.01, SY0 + 0.08, 1.45, 3.72, "wood_warm", bevel=0.02)
    for k in range(4):
        yy = SY0 + 0.085
        zz = 1.62 + k * 0.46
        P.bx(b, "shed_back_batten_%d" % k, SX0, SX1, yy, yy + 0.03, zz, zz + 0.07, "wood_dark")
    # 左墙（山墙端，木裙板到檐）
    P.bx(b, "shed_left", SX0 - 0.04, SX0 + 0.08, SY0 + 0.08, SY1 + 0.02, 0.10, 3.45, "wood_mid", bevel=0.02)
    # 三根前柱（左角 / 中 / 右角）
    for i, xx in enumerate((SX0 + 0.07, -2.65, SX1 - 0.06)):
        P.bx(b, "shed_post_%d" % i, xx - 0.09, xx + 0.09, SY1 - 0.09, SY1 + 0.09, 0.10, 2.98, "wood_dark", bevel=0.02)
        P.bx(b, "shed_post_shoe_%d" % i, xx - 0.125, xx + 0.125, SY1 - 0.125, SY1 + 0.125, 0.10, 0.50, "iron", bevel=0.012)
    # 前檐梁 / 后檐梁 / 中檩
    P.bx(b, "shed_beam_front", SX0 - 0.12, SX1 + 0.08, SY1 - 0.09, SY1 + 0.09, 2.86, 3.06, "wood_dark", bevel=0.02)
    P.bx(b, "shed_beam_back", SX0 - 0.08, SX1 + 0.05, SY0 - 0.06, SY0 + 0.10, 3.56, 3.76, "wood_dark", bevel=0.02)
    P.bx(b, "shed_beam_mid", SX0, SX1, (SY0 + SY1) * 0.5 - 0.07, (SY0 + SY1) * 0.5 + 0.07, 3.30, 3.44, "wood_mid", bevel=0.016)
    # 单坡屋面 + 顺坡压条（打散空白大面）
    P.mono_roof(b, "shed_roof", SX0 - 0.12, SX1 + 0.06, SY0 - 0.10, SY1 + 0.06, ZE_F, ZE_B,
                thick=0.16, mat="roof", over_x=0.20, over_y=0.20, bevel=0.02)
    for k in range(5):
        xx = SX0 - 0.02 + k * (SX1 - SX0 + 0.02) / 4.0
        P.beam(b, "roof_batten_%d" % k, (xx, SY0 - 0.22, ZE_B + 0.018), (xx, SY1 + 0.22, ZE_F + 0.018),
               0.075, 0.045, "roof_pale", up="Z")
    # 屋面上段蓝漆带（靠屋脊 1.15 m，金边压条）：与蓝雨棚上下呼应，中段留石板本色
    def _roof_z(yy):
        t = (yy - (SY0 - 0.20)) / ((SY1 + 0.20) - (SY0 - 0.20))
        return ZE_B + (ZE_F - ZE_B) * t
    RB0, RB1 = SY0 - 0.22, SY0 + 0.94
    P.slab(b, "roof_blue_band", [(SX0 - 0.33, RB0, _roof_z(RB0) + 0.035), (SX1 + 0.27, RB0, _roof_z(RB0) + 0.035),
                                 (SX1 + 0.27, RB1, _roof_z(RB1) + 0.035), (SX0 - 0.33, RB1, _roof_z(RB1) + 0.035)],
           0.045, "team", bevel=0.012)
    P.bx(b, "roof_blue_trim", SX0 - 0.34, SX1 + 0.28, RB1 - 0.005, RB1 + 0.065,
         _roof_z(RB1) - 0.01, _roof_z(RB1) + 0.065, "team_trim")
    # 露明椽头（前檐下 4 根）
    for k in range(4):
        xx = SX0 + 0.22 + k * (SX1 - SX0 - 0.44) / 3.0
        P.beam(b, "shed_rafter_%d" % k, (xx, SY1 - 0.02, ZE_F - 0.14), (xx, SY1 + 0.40, ZE_F - 0.24),
               0.09, 0.13, "wood_dark", up="Z", bevel=0.01)

    # ---- 棚前蓝色帆布雨棚（主要队色面；真正撑在两根前柱上）----
    AX0, AX1 = -4.22, -0.82
    AY0, AY1 = SY1 - 0.02, 0.74
    AZ0, AZ1 = 3.08, 2.50
    P.slab(b, "awning_canvas", [(AX0, AY0, AZ0), (AX1, AY0, AZ0), (AX1, AY1, AZ1), (AX0, AY1, AZ1)],
           0.06, "team", bevel=0.012)
    P.bx(b, "awning_trim", AX0 - 0.03, AX1 + 0.03, AY1 - 0.02, AY1 + 0.06, AZ1 - 0.105, AZ1 + 0.015, "team_trim")
    P.bx(b, "awning_valance", AX0 + 0.06, AX1 - 0.06, AY1 + 0.01, AY1 + 0.06, AZ1 - 0.44, AZ1 - 0.09, "team")
    for sx in (AX0 + 0.30, (AX0 + AX1) * 0.5, AX1 - 0.30):
        P.bx(b, "awning_stripe_%d" % int(sx * 10 + 50), sx - 0.035, sx + 0.035, AY1 + 0.025, AY1 + 0.08,
             AZ1 - 0.42, AZ1 - 0.11, "team_trim")
    for i, xx in enumerate((AX0 + 0.13, AX1 - 0.13)):
        P.bx(b, "awning_post_%d" % i, xx - 0.065, xx + 0.065, AY1 - 0.04, AY1 + 0.09, 0.10, AZ1 - 0.01,
             "wood_dark", bevel=0.014)
        P.beam(b, "awning_arm_%d" % i, (xx, SY1 + 0.06, 2.28), (xx, AY1 - 0.01, AZ1 - 0.10),
               0.07, 0.08, "wood_mid", up="Z", bevel=0.01)
    for xx in (AX0 + 0.04, AX1 - 0.04):
        P.beam(b, "awning_purlin_%d" % int(xx * 10 + 50), (xx, AY0, AZ0 - 0.055), (xx, AY1, AZ1 - 0.055),
               0.07, 0.075, "wood_dark", up="Z")

    # ---- 棚下：粗原木堆（左后）+ 工作台（贴后墙，台上两根方木）----
    for k, xx in enumerate((-3.72, -3.22)):
        b.cyl_between("shed_log_%d" % k, (xx, -2.86, 0.34), (xx, -1.22, 0.34), 0.24, 9, "wood_mid", phase=0.3)
        b.flat_disc("shed_log_end_%d" % k, (xx, -1.21, 0.34), 0.205, 0.012, 9, "sand", phase=0.3)
    b.cyl_between("shed_log_top", (-3.47, -2.80, 0.76), (-3.47, -1.28, 0.76), 0.24, 9, "wood_mid", phase=0.3)
    b.flat_disc("shed_log_end_top", (-3.47, -1.27, 0.76), 0.205, 0.012, 9, "sand", phase=0.3)
    P.bx(b, "shed_log_chock", -4.00, -2.92, -1.28, -1.14, 0.10, 0.22, "wood_dark", bevel=0.02)
    # 工作台（棚下右半）
    P.bx(b, "bench_top", -2.48, -1.02, -2.56, -1.78, 0.84, 0.98, "wood_warm", bevel=0.022)
    for xx in (-2.34, -1.16):
        for yy in (-2.44, -1.90):
            P.bx(b, "bench_leg_%d_%d" % (int(xx * 10 + 30), int(yy * 10 + 20)), xx - 0.06, xx + 0.06,
                 yy - 0.06, yy + 0.06, 0.10, 0.84, "wood_dark", bevel=0.014)
    P.bx(b, "bench_stretcher", -2.34, -1.16, -2.20, -2.12, 0.34, 0.46, "wood_mid")
    for k, yy in enumerate((-2.34, -2.02)):
        P.bx(b, "bench_beam_%d" % k, -2.56, -0.92, yy - 0.125, yy + 0.125, 0.98, 1.23, "sand", bevel=0.02)
        b.flat_rect("bench_beam_end_%d" % k, (-0.92, yy, 1.105), -0.11, 0.11, -0.11, 0.11, 0.010, "canvas")
    P.cbox(b, "bench_mallet_head", -2.62, -2.20, 1.07, 0.18, 0.26, 0.17, "wood_dark", rot=(0, 0, 0.3), bevel=0.02)
    P.beam(b, "bench_mallet_handle", (-2.66, -2.34, 1.06), (-2.58, -1.84, 1.01), 0.055, 0.055, "wood_mid", up="Z")

    # ---- 中央：粗圆木 + 承载台车 + 立式排锯门架 ----
    LX = 0.72
    LR = 0.34
    LZ = 0.98
    AVY = -0.22           # 排锯门架所在 y
    LY0, LY1 = -2.55, 2.28
    # 轨道（枕木 + 两根轨）
    for k, yy in enumerate((-2.35, -1.35, -0.35, 0.65, 1.65)):
        P.bx(b, "track_sleeper_%d" % k, LX - 0.82, LX + 0.82, yy - 0.08, yy + 0.08, 0.10, 0.175, "wood_dark", bevel=0.014)
    for sx in (-1, 1):
        P.bx(b, "track_rail_%d" % (sx + 1), LX + sx * 0.55 - 0.06, LX + sx * 0.55 + 0.06,
             -2.62, 2.02, 0.175, 0.245, "iron", bevel=0.01)
    # 台车：两根纵梁 + 三根托枕 + 楔块
    for sx in (-1, 1):
        P.bx(b, "carriage_sill_%d" % (sx + 1), LX + sx * 0.45 - 0.075, LX + sx * 0.45 + 0.075,
             -2.48, 1.90, 0.245, 0.44, "wood_dark", bevel=0.018)
    for k, yy in enumerate((-1.95, -0.20, 1.55)):
        P.bx(b, "carriage_bolster_%d" % k, LX - 0.62, LX + 0.62, yy - 0.09, yy + 0.09, 0.44, 0.62, "wood_mid", bevel=0.016)
        for sx in (-1, 1):
            P.cbox(b, "carriage_wedge_%d_%d" % (k, sx + 1), LX + sx * 0.39, yy, 0.70, 0.13, 0.16, 0.18, "wood_warm",
                   rot=(0, sx * 0.30, 0))
    # 圆木（十边棱柱沿 Y；树皮 wood_mid）
    b.cyl_between("trunk", (LX, LY0, LZ), (LX, LY1, LZ), LR, 10, "wood_mid", phase=0.31)
    # 树皮上的两道深色环带（低模结构线）
    for k, yy in enumerate((-1.85, -0.92, 1.38)):
        b.cyl_between("trunk_bark_%d" % k, (LX, yy - 0.06, LZ), (LX, yy + 0.06, LZ), LR + 0.012, 10, "wood_dark", phase=0.31)
    # 前端新锯面：浅色年轮同心盘（朝 +Y 玩法镜头）
    for i, (rr, dy, mat) in enumerate(((LR - 0.022, 0.006, "sand"), (0.255, 0.014, "canvas_flax"),
                                       (0.175, 0.022, "sand"), (0.095, 0.030, "canvas_flax"))):
        b.flat_disc("trunk_ring_%d" % i, (LX, LY1, LZ), rr, dy, 10, mat, phase=0.31)
    b.disc("trunk_pith", (LX, LY1 + 0.032, LZ), 0.034, 0.022, 8, "wood_warm")

    # 立式排锯门架（跨在圆木上）
    FX0, FX1 = LX - 0.92, LX + 0.92
    for sx, xx in enumerate((FX0, FX1)):
        P.bx(b, "saw_post_%d" % sx, xx - 0.105, xx + 0.105, AVY - 0.11, AVY + 0.11, 0.10, 3.92, "wood_dark", bevel=0.022)
        P.bx(b, "saw_post_shoe_%d" % sx, xx - 0.16, xx + 0.16, AVY - 0.16, AVY + 0.16, 0.10, 0.32, "iron", bevel=0.016)
        P.bx(b, "saw_post_strap_%d" % sx, xx - 0.125, xx + 0.125, AVY - 0.13, AVY + 0.13, 3.44, 3.58, "iron")
        # 柱背斜撑（只留背面，正面保持排锯剪影干净）
        P.beam(b, "saw_post_knee_%d" % sx, (xx, AVY - 0.09, 2.55), (xx, AVY - 0.72, 0.24),
               0.085, 0.095, "wood_mid", up="X", bevel=0.01)
    # 顶梁 + 中横档（两段，给锯条让位）
    P.bx(b, "saw_top_beam", FX0 - 0.26, FX1 + 0.26, AVY - 0.12, AVY + 0.12, 3.70, 3.98, "wood_dark", bevel=0.022)
    P.bx(b, "saw_mid_rail_l", FX0 + 0.10, LX - 0.26, AVY - 0.07, AVY + 0.07, 2.62, 2.76, "wood_mid", bevel=0.016)
    P.bx(b, "saw_mid_rail_r", LX + 0.26, FX1 - 0.06, AVY - 0.07, AVY + 0.07, 2.62, 2.76, "wood_mid", bevel=0.016)
    # 顶梁下短斜撑
    for sx, sgn in ((0, 1), (1, -1)):
        xx = FX0 if sx == 0 else FX1
        P.beam(b, "saw_top_brace_%d" % sx, (xx, AVY, 3.36), (xx + sgn * 0.56, AVY, 3.76),
               0.085, 0.10, "wood_mid", up="Z", bevel=0.01)
    # 排锯条总成：两根吊杆 + 上横头 + 亮钢锯条（切入圆木顶）
    for sx in (-1, 1):
        P.bx(b, "sash_bar_%d" % (sx + 1), LX + sx * 0.16 - 0.028, LX + sx * 0.16 + 0.028,
             AVY - 0.035, AVY + 0.035, 1.24, 3.02, "iron")
    P.bx(b, "sash_head", LX - 0.38, LX + 0.38, AVY - 0.065, AVY + 0.065, 2.92, 3.08, "wood_dark", bevel=0.016)
    P.bx(b, "sash_blade", LX - 0.065, LX + 0.065, AVY - 0.024, AVY + 0.024, 1.16, 2.94, "stone_light")
    P.bx(b, "sash_blade_edge", LX - 0.075, LX + 0.075, AVY - 0.014, AVY + 0.014, 1.16, 1.34, "iron")
    # 飞轮 + 曲柄销 + 连杆（装右柱前侧）
    WC = (FX1 + 0.02, AVY + 0.20, 3.30)
    b.annulus("flywheel_rim", WC, 0.42, 0.55, -0.045, 0.045, 10, "wood_dark")
    b.disc("flywheel_hub", WC, 0.115, 0.16, 8, "iron")
    for k in range(4):
        a = TAU * k / 4 + 0.42
        P.beam(b, "flywheel_spoke_%d" % k, WC,
               (WC[0] + 0.44 * math.cos(a), WC[1], WC[2] + 0.44 * math.sin(a)),
               0.07, 0.06, "wood_mid", up="X")
    pin = (WC[0] - 0.28, WC[1] + 0.07, WC[2] + 0.26)
    b.disc("crank_pin", pin, 0.065, 0.13, 6, "iron")
    P.beam(b, "pitman_rod", pin, (LX, AVY, 3.02), 0.055, 0.055, "iron", up="Z")

    # 顶梁下的蓝漆木牌（作坊标牌，挂在排锯门架正面）
    P.bx(b, "saw_sign", LX - 0.62, LX + 0.62, AVY + 0.12, AVY + 0.155, 3.22, 3.62, "team")
    P.bx(b, "saw_sign_trim_t", LX - 0.66, LX + 0.66, AVY + 0.115, AVY + 0.165, 3.62, 3.68, "team_trim")
    P.bx(b, "saw_sign_trim_b", LX - 0.66, LX + 0.66, AVY + 0.115, AVY + 0.165, 3.16, 3.22, "team_trim")
    b.flat_disc("saw_sign_emb", (LX, AVY + 0.13, 3.42), 0.13, 0.02, 10, "team_trim")
    b.flat_disc("saw_sign_emb_in", (LX, AVY + 0.135, 3.42), 0.075, 0.02, 8, "team")

    # 雨棚右前柱外侧的窄长垂旗（蓝底金边，从棚沿垂下）
    BX, BY = AX1 + 0.10, AY1 + 0.04
    P.beam(b, "banner_arm", (AX1, BY, AZ1 - 0.10), (BX + 0.36, BY, AZ1 - 0.10), 0.06, 0.06, "wood_dark", up="Z")
    P.bx(b, "banner_cloth", BX - 0.02, BX + 0.50, BY - 0.03, BY + 0.03, AZ1 - 0.14 - 1.72, AZ1 - 0.14, "team")
    P.bx(b, "banner_hem", BX - 0.04, BX + 0.52, BY - 0.038, BY + 0.038, AZ1 - 0.30, AZ1 - 0.14, "team_trim")
    P.bx(b, "banner_tip", BX - 0.04, BX + 0.52, BY - 0.038, BY + 0.038, AZ1 - 1.94, AZ1 - 1.80, "team_trim")
    for k, zz in enumerate((AZ1 - 0.95, AZ1 - 1.35)):
        b.disc("banner_ring_%d" % k, (BX + 0.24, BY + 0.036, zz), 0.075, 0.03, 8, "team_trim")
        b.disc("banner_ring_in_%d" % k, (BX + 0.24, BY + 0.040, zz), 0.042, 0.03, 8, "team")

    # ---- 成品方木堆：与哨塔立柱同截面（0.28 × 0.28），浅色新切面，整齐货垛 ----
    STX0 = 2.30
    STY0, STY1 = -1.30, 2.02
    for k, yy in enumerate((-1.00, 0.35, 1.70)):
        P.bx(b, "stack_skid_%d" % k, STX0 - 0.16, STX0 + 1.60, yy - 0.08, yy + 0.08, 0.10, 0.22, "wood_dark", bevel=0.014)
    layers = [
        (0.22, [2.38, 2.73, 3.08, 3.43]),
        (0.57, [2.38, 2.73, 3.08, 3.43]),
        (0.92, [2.555, 2.905, 3.255]),
        (1.27, [2.73, 3.08]),
    ]
    for li, (z0, xs) in enumerate(layers):
        if li > 0:
            for k, yy in enumerate((-0.95, 0.35, 1.65)):
                P.bx(b, "stack_sticker_%d_%d" % (li, k), STX0 - 0.10, STX0 + 1.32, yy - 0.045, yy + 0.045,
                     z0 - 0.07, z0, "wood_dark")
        for k, xx in enumerate(xs):
            P.bx(b, "stack_beam_%d_%d" % (li, k), xx - 0.14, xx + 0.14, STY0, STY1, z0, z0 + 0.28,
                 "sand", bevel=0.02)
            b.flat_rect("stack_end_%d_%d" % (li, k), (xx, STY1, z0 + 0.14), -0.118, 0.118, -0.118, 0.118,
                        0.010, "canvas")
    # 顶层盖一块蓝色防雨帆布（压住成品，也给俯视一个队色块）
    P.bx(b, "stack_tarp_top", 2.46, 3.36, -1.02, 1.34, 1.555, 1.605, "team", bevel=0.012)
    P.bx(b, "stack_tarp_front", 2.46, 3.36, 1.34, 1.39, 1.08, 1.605, "team")
    P.bx(b, "stack_tarp_back", 2.46, 3.36, -1.07, -1.02, 1.12, 1.605, "team")
    P.bx(b, "stack_tarp_trim", 2.44, 3.38, 1.34, 1.405, 1.52, 1.62, "team_trim")
    P.bx(b, "stack_tarp_trim_b", 2.44, 3.38, -1.085, -1.02, 1.56, 1.62, "team_trim")
    # 一根正在被搬出的方木斜靠在堆前
    P.beam(b, "stack_leaning", (4.02, 2.42, 0.12), (3.52, 1.94, 1.50), 0.26, 0.26, "sand", up="Z", bevel=0.018)
    P.beam(b, "stack_leaning_cap", (4.02, 2.42, 0.11), (3.98, 2.39, 0.25), 0.27, 0.27, "canvas", up="Z")
    # 搬木钩（长柄 + 铁钩，靠在圆木左前）
    P.beam(b, "peavey_pole", (0.02, 1.74, 0.11), (0.30, 1.26, 1.68), 0.06, 0.06, "wood_warm", up="Z")
    P.beam(b, "peavey_hook", (0.30, 1.26, 1.68), (0.54, 1.34, 1.44), 0.055, 0.055, "iron", up="Z")

    # ---- 少量木片 / 锯末块 ----
    for k, (cx, cy, rz) in enumerate(((1.55, 1.60, 0.4), (0.10, 2.02, -0.3), (1.88, -0.95, 0.8), (-0.42, 1.38, 0.2))):
        P.cbox(b, "chip_%d" % k, cx, cy, 0.125, 0.30, 0.11, 0.035, "canvas_flax", rot=(0, 0, rz))
    return b


# ===========================================================================
# 03 · 农场 / farm
# ===========================================================================

def build_farm():
    """紧凑农庄：成片金黄麦田（纵向垄行）+ 收割茬地与麦捆 + 低矮木瓦谷仓
    （真实敞开的装粮门洞 + 蓝帆布装卸雨棚 + 麻袋）；左侧低矮农具棚。"""
    b = BP.ArchBuilder("农场", "FM")

    # ---- 场地：不规则夯土（沿田边与谷仓收口）----
    yard_a = [(-5.55, -3.15), (-0.55, -3.15), (-0.30, -2.55), (0.98, -2.45), (1.02, 3.84),
              (0.28, 3.52), (-0.55, 2.55), (-5.25, 2.55), (-5.60, 1.80), (-5.60, -1.60)]
    yard_b = [(1.02, -0.05), (4.75, -0.05), (4.98, 0.55), (4.98, 3.15), (4.35, 3.80),
              (1.15, 3.84), (1.02, 3.60)]
    P.ground_slab(b, "yard_a", yard_a, 0.10, 0.10, "earth")
    P.ground_slab(b, "yard_b", yard_b, 0.10, 0.10, "earth")
    for k, (cx, cy, sx, sy) in enumerate(((-3.4, 2.02, 1.9, 0.72), (-0.45, 0.25, 0.9, 0.75), (-4.75, 1.55, 0.8, 1.1))):
        P.bx(b, "earth_patch_%d" % k, cx - sx * 0.5, cx + sx * 0.5, cy - sy * 0.5, cy + sy * 0.5, 0.10, 0.113, "earth_dark")

    # ---- 低矮木瓦谷仓（正面山墙朝 +Y，宽 3.2 m；屋脊 4.3 m）----
    BX0, BX1, BY0, BY1 = -4.20, -1.00, -3.00, -0.12
    BCX = (BX0 + BX1) * 0.5
    ZP, ZE, ZR = 0.56, 2.46, 3.78
    # 石基
    P.bx(b, "barn_plinth_f", BX0 - 0.06, BX1 + 0.06, BY1 - 0.14, BY1 + 0.10, 0.10, ZP, "limestone_mid", bevel=0.025)
    # 侧墙与后墙（石灰岩下段 + 上部暖木板）
    P.bx(b, "barn_base_r", BX1 - 0.16, BX1, BY0, BY1, ZP - 0.02, 1.50, "limestone", bevel=0.02)
    P.bx(b, "barn_base_l", BX0, BX0 + 0.16, BY0, BY1, ZP - 0.02, 1.50, "limestone", bevel=0.02)
    P.bx(b, "barn_wall_r", BX1 - 0.15, BX1, BY0, BY1 - 0.02, 1.50, ZE, "wood_mid", bevel=0.02)
    P.bx(b, "barn_wall_l", BX0, BX0 + 0.15, BY0, BY1 - 0.02, 1.50, ZE, "wood_mid", bevel=0.02)
    P.bx(b, "barn_wall_back", BX0, BX1, BY0, BY0 + 0.15, ZP - 0.02, ZE, "wood_mid", bevel=0.02)
    # 山墙前墙（留真实门洞 cx=BCX, 半宽 0.86, 洞高到 2.22）
    DX0, DX1, DZ1 = BCX - 0.86, BCX + 0.86, 2.10
    P.bx(b, "barn_front_l", BX0, DX0, BY1 - 0.16, BY1, ZP - 0.02, ZE, "wood_mid", bevel=0.02)
    P.bx(b, "barn_front_r", DX1, BX1, BY1 - 0.16, BY1, ZP - 0.02, ZE, "wood_mid", bevel=0.02)
    P.bx(b, "barn_front_head", DX0, DX1, BY1 - 0.16, BY1, DZ1, ZE, "wood_mid", bevel=0.02)
    # 山墙三角（前后）
    P.poly_y(b, "barn_gable_f", [(BX0, ZE), (BX1, ZE), (BCX, ZR - 0.08)], BY1 - 0.16, BY1, "wood_mid")
    P.poly_y(b, "barn_gable_b", [(BX0, ZE), (BX1, ZE), (BCX, ZR - 0.08)], BY0, BY0 + 0.16, "wood_mid")
    # 山墙木构：中柱 / 横梁 / 斜撑 / 阁楼通风口
    P.bx(b, "barn_king_post", BCX - 0.07, BCX + 0.07, BY1 - 0.01, BY1 + 0.055, DZ1, ZR - 0.25, "wood_dark")
    P.bx(b, "barn_gable_collar", BX0 + 0.18, BX1 - 0.18, BY1 - 0.01, BY1 + 0.055, ZE + 0.42, ZE + 0.56, "wood_dark", bevel=0.012)
    for sx in (-1, 1):
        P.beam(b, "barn_gable_brace_%d" % (sx + 1), (BCX + sx * 0.08, BY1 + 0.02, ZE + 0.50),
               (BCX + sx * 0.62, BY1 + 0.02, ZE + 0.02), 0.075, 0.06, "wood_dark", up="Z")
    P.bx(b, "barn_loft_vent", BCX - 0.24, BCX + 0.24, BY1 - 0.01, BY1 + 0.045, ZE + 0.72, ZE + 1.04, "void")
    P.bx(b, "barn_loft_vent_l", BCX - 0.31, BCX - 0.24, BY1 - 0.01, BY1 + 0.075, ZE + 0.66, ZE + 1.10, "wood_dark")
    P.bx(b, "barn_loft_vent_r", BCX + 0.24, BCX + 0.31, BY1 - 0.01, BY1 + 0.075, ZE + 0.66, ZE + 1.10, "wood_dark")
    P.bx(b, "barn_loft_vent_t", BCX - 0.32, BCX + 0.32, BY1 - 0.01, BY1 + 0.075, ZE + 1.06, ZE + 1.14, "wood_dark")
    # 立面木压条（打破整面墙）
    for k, xx in enumerate((BX0 + 0.36, BX0 + 0.72, DX0 - 0.12, DX1 + 0.12, BX1 - 0.72, BX1 - 0.36)):
        P.bx(b, "barn_plank_%d" % k, xx - 0.028, xx + 0.028, BY1, BY1 + 0.028, ZP + 0.05, ZE - 0.05, "wood_dark")
    # 墙脚石裙（正面）
    P.bx(b, "barn_base_front", BX0 - 0.02, BX1 + 0.02, BY1 - 0.06, BY1 + 0.09, 0.10, ZP, "limestone", bevel=0.022)
    # 门洞：门套木柱 + 门楣 + 真实内凹室内（暗）
    P.bx(b, "door_post_l", DX0 - 0.15, DX0, BY1 - 0.12, BY1 + 0.10, ZP, DZ1 + 0.15, "wood_dark", bevel=0.02)
    P.bx(b, "door_post_r", DX1, DX1 + 0.15, BY1 - 0.12, BY1 + 0.10, ZP, DZ1 + 0.15, "wood_dark", bevel=0.02)
    P.bx(b, "door_lintel", DX0 - 0.24, DX1 + 0.24, BY1 - 0.10, BY1 + 0.13, DZ1, DZ1 + 0.22, "wood_dark", bevel=0.022)
    P.cbox(b, "door_diag_l", DX0 + 0.16, BY1 + 0.0, DZ1 - 0.45, 0.14, 0.13, 0.52, "wood_dark", rot=(0, 0.42, 0))
    # 室内：深色木地板 + 暗墙 + 粮堆/麻袋（从门洞能看到）
    P.bx(b, "barn_inner_dark", DX0 - 0.05, DX1 + 0.05, BY1 - 1.25, BY1 - 1.10, ZP, DZ1 + 0.05, "void")
    P.bx(b, "barn_inner_side_l", DX0 - 0.08, DX0 - 0.03, BY1 - 1.15, BY1, ZP, DZ1, "wood_dark")
    P.bx(b, "barn_inner_side_r", DX1 + 0.03, DX1 + 0.08, BY1 - 1.15, BY1, ZP, DZ1, "wood_dark")
    P.bx(b, "barn_inner_floor", DX0 - 0.1, DX1 + 0.1, BY1 - 1.15, BY1 + 0.12, ZP - 0.03, ZP + 0.03, "wood_mid")
    P.bx(b, "barn_threshold", DX0 - 0.08, DX1 + 0.08, BY1 + 0.02, BY1 + 0.42, 0.10, ZP, "limestone", bevel=0.025)
    # 门内粮堆（金色斜面体）+ 两袋粮
    P.poly_y(b, "barn_grain_heap", [(DX0 + 0.22, ZP + 0.03), (DX1 - 0.22, ZP + 0.03),
                                    (DX1 - 0.48, ZP + 0.62), (DX0 + 0.48, ZP + 0.62)],
             BY1 - 0.95, BY1 - 0.35, "straw")
    P.slab(b, "barn_grain_top", [(DX0 + 0.48, BY1 - 0.35, ZP + 0.62), (DX1 - 0.48, BY1 - 0.35, ZP + 0.62),
                                 (DX1 - 0.48, BY1 - 0.95, ZP + 0.62), (DX0 + 0.48, BY1 - 0.95, ZP + 0.62)],
           0.04, "canvas")
    # 敞开的蓝漆木门扇（贴在门洞右侧墙面，带木框与铁铰链）
    P.bx(b, "barn_door_leaf", DX1 + 0.05, DX1 + 0.76, BY1 + 0.02, BY1 + 0.085, ZP + 0.04, DZ1 - 0.02, "team", bevel=0.012)
    P.bx(b, "barn_door_leaf_top", DX1 + 0.03, DX1 + 0.78, BY1 + 0.015, BY1 + 0.10, DZ1 - 0.02, DZ1 + 0.08, "wood_dark")
    P.bx(b, "barn_door_leaf_bot", DX1 + 0.03, DX1 + 0.78, BY1 + 0.015, BY1 + 0.10, ZP + 0.04, ZP + 0.15, "wood_dark")
    P.bx(b, "barn_door_leaf_brace", DX1 + 0.10, DX1 + 0.72, BY1 + 0.085, BY1 + 0.115, ZP + 0.22, ZP + 0.32, "wood_dark")
    P.bx(b, "barn_door_leaf_brace2", DX1 + 0.10, DX1 + 0.72, BY1 + 0.085, BY1 + 0.115, DZ1 - 0.44, DZ1 - 0.34, "wood_dark")
    for k, zz in enumerate((ZP + 0.44, DZ1 - 0.34)):
        P.bx(b, "barn_hinge_%d" % k, DX1 + 0.03, DX1 + 0.22, BY1 + 0.088, BY1 + 0.115, zz, zz + 0.09, "iron")
    # 山墙下的征集/联盟旗（蓝底金边，挂于门楣上方）
    P.bx(b, "farm_banner_cloth", BCX - 0.52, BCX + 0.52, BY1 + 0.01, BY1 + 0.075, DZ1 + 0.26, DZ1 + 1.30, "team")
    P.bx(b, "farm_banner_top", BCX - 0.56, BCX + 0.56, BY1 + 0.005, BY1 + 0.095, DZ1 + 1.28, DZ1 + 1.36, "team_trim")
    for sx_ in (-1, 1):
        P.bx(b, "farm_banner_side_%d" % (sx_ + 1), BCX + sx_ * 0.52 - 0.04, BCX + sx_ * 0.52 + 0.04,
             BY1 + 0.015, BY1 + 0.085, DZ1 + 0.26, DZ1 + 1.30, "team_trim")
    b.disc("farm_banner_emb", (BCX, BY1 + 0.082, DZ1 + 0.80), 0.22, 0.035, 10, "team_trim")
    b.disc("farm_banner_emb_in", (BCX, BY1 + 0.090, DZ1 + 0.80), 0.13, 0.03, 8, "team")
    # 谷仓屋面（暖木瓦双坡，脊沿 Y）
    P.gable_y(b, "barn_roof", BY0 - 0.02, BY1 + 0.02, BX0, BX1, BCX, ZE, ZR, thick=0.16,
              mat="roof_wood", ridge_mat="wood_dark", over=0.34, bevel=0.02)
    # 山墙封檐板
    for sx in (-1, 1):
        p0 = (BCX, BY1 + 0.30, ZR + 0.02)
        p1 = (BCX + sx * ((BX1 - BX0) * 0.5 + 0.34), BY1 + 0.30, ZE - 0.02)
        P.beam(b, "barn_verge_%d" % (sx + 1), p0, p1, 0.07, 0.17, "roof_edge", up="Z")

    # ---- 装粮雨棚：蓝色帆布（谷仓正面的队色主面，罩住门洞装卸区）----
    AX0, AX1, AY0, AY1 = BX0 - 0.18, BX1 + 0.18, BY1 - 0.02, 1.62
    AZ0, AZ1 = ZE - 0.03, 1.88
    P.slab(b, "farm_awning", [(AX0, AY0, AZ0), (AX1, AY0, AZ0), (AX1, AY1, AZ1), (AX0, AY1, AZ1)],
           0.06, "team", bevel=0.012)
    P.bx(b, "farm_awning_trim", AX0 - 0.03, AX1 + 0.03, AY1 - 0.02, AY1 + 0.065, AZ1 - 0.095, AZ1 + 0.02, "team_trim")
    # 前沿垂幔（金边三道）
    P.bx(b, "farm_awning_valance", AX0 + 0.03, AX1 - 0.03, AY1 + 0.012, AY1 + 0.065, AZ1 - 0.56, AZ1 - 0.08, "team")
    for sx_, xc_ in ((1, AX0 - 0.005), (-1, AX1 + 0.005)):
        P.bx(b, "farm_awning_side_%d" % sx_, xc_ - 0.028, xc_ + 0.028, AY0 + 0.08, AY1, AZ1 - 0.34, AZ0 - 0.05, "team")
    for k, xx in enumerate((AX0 + 0.42, BCX, AX1 - 0.42)):
        P.bx(b, "farm_awning_stripe_%d" % k, xx - 0.035, xx + 0.035, AY1 + 0.026, AY1 + 0.082,
             AZ1 - 0.54, AZ1 - 0.10, "team_trim")
    # 雨棚前柱（两根）+ 斜撑 + 檩条
    for i, xx in enumerate((AX0 + 0.13, AX1 - 0.13)):
        P.bx(b, "farm_awning_post_%d" % i, xx - 0.065, xx + 0.065, AY1 - 0.05, AY1 + 0.085, 0.10, AZ1 - 0.01,
             "wood_dark", bevel=0.014)
        P.beam(b, "farm_awning_arm_%d" % i, (xx, BY1 + 0.06, 1.62), (xx, AY1 - 0.01, AZ1 - 0.10),
               0.07, 0.08, "wood_mid", up="Z", bevel=0.01)
    for xx in (AX0 + 0.04, BCX, AX1 - 0.04):
        P.beam(b, "farm_awning_purlin_%d" % int(xx * 10 + 50), (xx, AY0, AZ0 - 0.055), (xx, AY1, AZ1 - 0.055),
               0.07, 0.075, "wood_dark", up="Z")

    # ---- 左侧低矮农具棚（贴谷仓左墙，存草捆与麻袋）----
    LX0, LX1, LY0, LY1 = -5.35, BX0 + 0.02, -2.65, -0.72
    P.bx(b, "store_back", LX0, LX0 + 0.10, LY0, LY1, 0.10, 1.95, "wood_mid", bevel=0.02)
    P.bx(b, "store_side", LX0, LX1, LY0, LY0 + 0.10, 0.10, 2.15, "wood_mid", bevel=0.02)
    for i, yy in enumerate((LY0 + 0.08, LY1 - 0.06)):
        P.bx(b, "store_post_%d" % i, LX0 + 0.02, LX0 + 0.16, yy - 0.065, yy + 0.065, 0.10, 1.98, "wood_dark", bevel=0.014)
    P.mono_roof(b, "store_roof", LX0, LX1, LY0, LY1, 2.68, 2.08, thick=0.12, mat="roof_pale",
                over_x=0.14, over_y=0.18, bevel=0.016)
    # 棚内：草捆两层 + 麻袋
    P.bx(b, "store_bale_0", LX0 + 0.22, LX0 + 1.06, -2.25, -1.60, 0.10, 0.62, "straw", bevel=0.035)
    P.bx(b, "store_bale_1", LX0 + 0.26, LX0 + 1.04, -1.48, -0.88, 0.10, 0.58, "straw", bevel=0.035)
    P.bx(b, "store_bale_rope_0", LX0 + 0.44, LX0 + 0.52, -2.28, -1.57, 0.10, 0.645, "leather")
    P.bx(b, "store_bale_rope_1", LX0 + 0.70, LX0 + 0.78, -1.51, -0.85, 0.10, 0.605, "leather")
    P.bx(b, "store_bale_top", LX0 + 0.30, LX0 + 1.02, -2.14, -1.52, 0.62, 1.06, "straw", bevel=0.035, seg=1)
    AP.build_sack(b, "store_sack", (LX0 + 0.42, -1.12, 0.62), s=0.62, rot_z=20)

    # ---- 麦田：成片成熟金黄（纵向垄行 + 垄沟），是画面最大的暖色块 ----
    FX0, FX1, FY0, FY1 = 1.08, 4.78, 0.52, 3.60
    P.bx(b, "field_bed", FX0 - 0.08, FX1 + 0.06, FY0 - 0.10, FY1 + 0.06, 0.10, 0.165, "earth_dark")
    P.grain_mass(b, "grain", FX0, FX1, FY0, FY1, 0.16, h=1.22, rows=5, axis="Y",
                 body="sand", head="straw", pale="sand", seed=0.6)
    # 田前沿（+Y）低矮交叠的穗簇（打破整齐矩形轮廓，但不成排柱）
    for k, (cx, cy, ww, dd, hh, mat) in enumerate(((1.42, 3.66, 0.52, 0.34, 0.30, "straw"), (2.20, 3.70, 0.46, 0.32, 0.26, "sand"),
                                                   (2.95, 3.64, 0.58, 0.36, 0.32, "straw"), (3.74, 3.69, 0.48, 0.32, 0.26, "sand"),
                                                   (4.46, 3.63, 0.54, 0.34, 0.30, "straw"))):
        P.cbox(b, "grain_edge_%d" % k, cx, cy, 0.16 + 1.22 - 0.02 + hh * 0.3, ww, dd, hh, mat,
               rot=(0.12, 0.07 * (k - 2), 0.10 * k))
        P.cbox(b, "grain_edge_tip_%d" % k, cx + 0.04, cy + 0.02, 0.16 + 1.22 + hh * 0.3 + 0.06, ww * 0.62, dd * 0.7, 0.16,
               "canvas" if k % 2 == 0 else "straw", rot=(0.10, 0.0, 0.2 * k))

    # ---- 收割带：麦茬地 + 立捆/卧捆 + 通往谷仓的装卸口 ----
    P.bx(b, "cut_bed", 0.22, 1.00, 0.48, 3.60, 0.10, 0.165, "sand")
    P.stubble_patch(b, "stubble", 0.24, 0.99, 0.50, 3.58, z0=0.165, rows=5, mat="sand", stub="straw", seed=3.0)
    # 麦捆：三捆立成小垛（田边），两捆卧放在前场
    P.sheaf(b, "sheaf_0", 0.62, 2.58, 0.16, h=1.12, r=0.30, lean=(0.04, 0.03))
    P.sheaf(b, "sheaf_1", 0.86, 2.30, 0.16, h=1.06, r=0.28, lean=(-0.05, 0.04))
    P.sheaf(b, "sheaf_2", 0.40, 2.22, 0.16, h=1.00, r=0.26, lean=(0.05, -0.02))
    P.sheaf(b, "sheaf_door_0", -3.62, 0.52, 0.10, h=1.10, r=0.29, lean=(0.02, 0.02))
    P.sheaf(b, "sheaf_door_1", -3.98, 0.68, 0.10, h=1.04, r=0.27, lean=(-0.03, 0.03))
    for k, (cx, cy, rz) in enumerate(((0.62, 1.34, 0.28), (0.48, 0.82, -0.42))):
        P.cbox(b, "sheaf_lying_%d" % k, cx, cy, 0.16 + 0.20, 0.94, 0.40, 0.40, "straw", rot=(0, 0, rz), bevel=0.05)
        P.cbox(b, "sheaf_lying_tie_%d" % k, cx + 0.06 * math.sin(rz), cy, 0.16 + 0.205,
               abs(0.40 * math.cos(rz)) + 0.10, 0.46, 0.42, "leather", rot=(0, 0, rz))
        P.cbox(b, "sheaf_lying_head_%d" % k, cx + 0.42 * math.cos(rz), cy + 0.42 * math.sin(rz),
               0.16 + 0.22, 0.26, 0.36, 0.30, "canvas", rot=(0, 0, rz))

    # ---- 装卸区：谷仓门口石踏板 + 麻袋 + 装麦双轮车 ----
    for k, (cx, cy, w, d) in enumerate(((-2.60, 0.66, 1.30, 0.50), (-2.72, 1.12, 0.72, 0.42), (-2.30, 1.24, 0.48, 0.40))):
        P.bx(b, "paver_%d" % k, cx - w * 0.5, cx + w * 0.5, cy - d * 0.5, cy + d * 0.5, 0.10, 0.155, "paving", bevel=0.02)
    # 门前麻袋（袋口露粮的两只）
    AP.build_sack(b, "sack_a", (-1.22, 0.52, 0.12), s=0.74, rot_z=12)
    AP.build_sack(b, "sack_b", (-0.88, 0.86, 0.12), s=0.66, rot_z=-24)
    AP.build_sack(b, "sack_c", (-1.58, 0.92, 0.12), s=0.62, rot_z=35)
    b.flat_disc("sack_a_grain", (-1.22, 0.52, 0.12 + 0.74 * 0.695), 0.115, 0.016, 8, "canvas_flax")
    # 已装麦的双轮手车（含草料、麻袋与蓝布）
    AP.build_handcart(b, "cart", -0.28, 1.32, 0.10, yaw_deg=18, loaded=True)

    # ---- 田边小木牌 / 石界（少量，不堆装饰）----
    P.bx(b, "field_marker_post", 4.74, 4.88, 3.50, 3.64, 0.10, 0.86, "wood_dark", bevel=0.014)
    P.bx(b, "field_marker_board", 4.68, 4.94, 3.55, 3.60, 0.62, 0.94, "wood_warm", bevel=0.014)
    return b


# ===========================================================================
# 04 · 铁匠铺 / blacksmith
# ===========================================================================

def build_blacksmith():
    """短而敦实的敞开锻坊：左侧石砌炉膛（开顶火槽 + 前炉口通亮）+ 后部宽大熏黑
    石烟罩收成单一烟道；中央空地铁砧与红热锻件；右侧开敞木条军械廊（蓝背板陈列
    素木盾坯/成品蓝盾与两顶制式盔，两侧蓝旗）；淬火桶与煤堆收边。"""
    b = BP.ArchBuilder("铁匠铺", "BS")

    # ---- 场地：紧凑夯土 + 炉前石板 + 煤渣斑 ----
    yard = [(-4.35, -3.25), (3.60, -3.25), (4.20, -2.65), (4.25, 1.80), (3.55, 3.22),
            (1.15, 3.45), (-2.55, 3.40), (-3.92, 2.82), (-4.42, 1.58), (-4.42, -2.45)]
    P.ground_slab(b, "yard", yard, 0.10, 0.10, "earth")
    # 炉前 / 砧位的旧石板（两块作业面，不做整片广场）
    for k, (cx, cy, w, d, mat) in enumerate(((-1.62, 0.14, 2.05, 0.92, "stone_mid"), (-0.05, 1.14, 1.55, 1.42, "paving"))):
        P.bx(b, "paving_%d" % k, cx - w * 0.5, cx + w * 0.5, cy - d * 0.5, cy + d * 0.5, 0.10, 0.142, mat, bevel=0.022)
    for k, (cx, cy, w, d) in enumerate(((0.55, 0.10, 0.95, 0.55), (-3.15, 0.35, 1.15, 0.75))):
        P.bx(b, "soot_patch_%d" % k, cx - w * 0.5, cx + w * 0.5, cy - d * 0.5, cy + d * 0.5, 0.10, 0.121, "earth_dark")

    # ---- 石砌炉膛：开顶火槽（x -2.62..-0.88, y -2.00..-0.42），正面与顶面都能看到炉火 ----
    HX0, HX1, HY0, HY1 = -3.55, 0.05, -2.75, -0.42
    CX0, CX1, CY0, CY1 = -2.62, -0.88, -2.00, -0.42
    ZF = 0.44           # 炉槽底
    ZH = 1.30           # 炉膛侧/后壁顶
    # 石基裙（整座炉体）
    P.bx(b, "hearth_skirt", HX0 - 0.09, HX1 + 0.09, HY0 - 0.09, HY1 + 0.07, 0.10, 0.36, "stone_mid", bevel=0.03)
    P.bx(b, "hearth_left", HX0, CX0, HY0, HY1, 0.32, ZH, "limestone_mid", bevel=0.03)
    P.bx(b, "hearth_right", CX1, HX1, HY0, HY1, 0.32, ZH, "limestone_mid", bevel=0.03)
    P.bx(b, "hearth_back", CX0, CX1, HY0, CY0, 0.32, ZH, "limestone_mid", bevel=0.03)
    P.bx(b, "hearth_floor", CX0 - 0.04, CX1 + 0.04, CY0 - 0.04, HY1 + 0.02, 0.10, ZF, "stone_mid", bevel=0.02)
    # 炉口前挡石（低矮，不挡火）
    P.bx(b, "fire_lip", CX0 - 0.12, CX1 + 0.12, HY1 - 0.04, HY1 + 0.10, 0.10, 0.50, "limestone", bevel=0.024)
    # 炉口两侧石柱套（收口，强调门面）
    for k, (xa, xb_) in enumerate(((CX0 - 0.22, CX0 + 0.02), (CX1 - 0.02, CX1 + 0.22))):
        P.bx(b, "fire_jamb_%d" % k, xa, xb_, HY1 - 0.04, HY1 + 0.12, 0.50, ZH + 0.10, "limestone", bevel=0.024)
    # 顶沿石压顶（左/右/后三边围住火槽，正前留口）
    P.bx(b, "cap_left", HX0 - 0.08, CX0 + 0.06, HY0 - 0.08, HY1 + 0.10, ZH, ZH + 0.125, "limestone", bevel=0.024)
    P.bx(b, "cap_right", CX1 - 0.06, HX1 + 0.08, HY0 - 0.08, HY1 + 0.10, ZH, ZH + 0.125, "limestone", bevel=0.024)
    P.bx(b, "cap_back", CX0 + 0.04, CX1 - 0.04, HY0 - 0.08, CY0 + 0.10, ZH, ZH + 0.125, "limestone", bevel=0.024)
    # 炉槽内衬（熏黑石面）
    P.bx(b, "fire_inner_back", CX0, CX1, CY0 - 0.02, CY0 + 0.05, ZF, ZH, "stone_dark")
    P.bx(b, "fire_inner_l", CX0 - 0.02, CX0 + 0.05, CY0, HY1, ZF, ZH, "stone_dark")
    P.bx(b, "fire_inner_r", CX1 - 0.05, CX1 + 0.02, CY0, HY1, ZF, ZH, "stone_dark")
    P.bx(b, "fire_inner_bottom", CX0, CX1, CY0, HY1, ZF - 0.02, ZF + 0.025, "stone_dark")
    # 炉床：灰 + 炭 + 余烬块 + 受控火舌
    P.ember_bed(b, "fire_bed", CX0 + 0.14, CX1 - 0.14, CY0 + 0.18, HY1 - 0.12, ZF + 0.025, coals=11,
                mat_hot="ember", mat_mid="flame_in")
    flames = [(-2.02, -1.34, 0.46, 0.28, "flame_out"), (-1.72, -1.12, 0.62, 0.34, "flame_in"),
              (-1.38, -1.34, 0.44, 0.26, "flame_out"), (-1.56, -1.56, 0.40, 0.24, "flame_in")]
    for k, (fx, fy, fh, fw, fm) in enumerate(flames):
        P.frustum_box(b, "fire_tongue_%d" % k, fx, fy, ZF + 0.10, ZF + 0.10 + fh, fw, fw * 0.85, 0.06, 0.06,
                      fm, bevel=0.0)
    P.bx(b, "fire_core", -1.82, -1.40, -1.36, -1.20, ZF + 0.08, ZF + 0.24, "flame_in")
    # 炉前铁挡栏（三根矮立柱 + 横杆，护住炭火又不挡光）
    for k, xx in enumerate((CX0 + 0.10, (CX0 + CX1) * 0.5, CX1 - 0.10)):
        P.bx(b, "fire_guard_post_%d" % k, xx - 0.035, xx + 0.035, HY1 + 0.00, HY1 + 0.07, 0.50, 0.86, "iron", bevel=0.01)
    P.bx(b, "fire_guard_rail", CX0 + 0.06, CX1 - 0.06, HY1 + 0.005, HY1 + 0.075, 0.78, 0.86, "iron", bevel=0.012)

    # ---- 炉后烟囱胸墙 + 悬挑石托（支撑烟罩）----
    P.bx(b, "chimney_breast", HX0 + 0.10, HX1 - 0.12, HY0 + 0.02, CY0 - 0.02, ZH + 0.10, 1.94, "limestone_mid", bevel=0.028)
    P.bx(b, "hood_corbel", -3.28, -0.30, -2.32, -1.18, 1.72, 1.94, "stone_mid", bevel=0.026)

    # ---- 宽大熏黑石烟罩 → 单一烟道（中心 x=-1.75, y=-1.96）----
    HCX, HCY = -1.75, -1.96
    P.frustum_box(b, "hood_skirt", HCX, HCY, 1.92, 2.24, 3.50, 1.72, 3.28, 1.58, "stone_dark", bevel=0.03)
    P.frustum_box(b, "hood_mid", HCX, HCY, 2.22, 3.22, 3.28, 1.58, 1.14, 0.98, "stone_dark", bevel=0.03)
    P.bx(b, "hood_band", HCX - 0.80, HCX + 0.80, HCY - 0.69, HCY + 0.69, 2.84, 2.96, "stone_mid", bevel=0.022)
    P.frustum_box(b, "hood_collar", HCX, HCY, 3.20, 3.50, 1.18, 1.02, 0.88, 0.86, "limestone_mid", bevel=0.026)
    P.frustum_box(b, "flue", HCX, HCY, 3.48, 5.30, 0.78, 0.78, 0.68, 0.68, "stone_mid", bevel=0.024)
    P.bx(b, "flue_soot_sleeve", HCX - 0.40, HCX + 0.40, HCY - 0.40, HCY + 0.40, 4.62, 5.28, "stone_dark", bevel=0.02)
    for k, zz in enumerate((4.06, 4.88)):
        s_ = 0.85 - 0.04 * k
        P.bx(b, "flue_band_%d" % k, HCX - s_ * 0.5, HCX + s_ * 0.5, HCY - s_ * 0.5, HCY + s_ * 0.5,
             zz, zz + 0.10, "iron", bevel=0.012)
    P.bx(b, "flue_cap", HCX - 0.52, HCX + 0.52, HCY - 0.52, HCY + 0.52, 5.28, 5.42, "limestone", bevel=0.024)
    P.bx(b, "flue_cap2", HCX - 0.40, HCX + 0.40, HCY - 0.40, HCY + 0.40, 5.42, 5.54, "stone_dark", bevel=0.02)
    P.bx(b, "flue_mouth", HCX - 0.22, HCX + 0.22, HCY - 0.22, HCY + 0.22, 5.54, 5.62, "void")
    # 罩面小检修口（暗，结构线）
    P.bx(b, "hood_vent", HCX + 0.56, HCX + 0.84, HCY + 0.48, HCY + 0.60, 2.46, 2.70, "void")

    # ---- 煤堆 + 煤桶（炉与军械廊之间）----
    b.lathe("coal_pile", [(0.60, 0.10, 0.58, -2.28), (0.44, 0.30, 0.58, -2.28),
                          (0.20, 0.54, 0.58, -2.28), (0.0, 0.62, 0.58, -2.28)], 8, "coal", phase=0.3)
    AP.build_bucket(b, "coal_bucket", (0.60, -1.28, 0.10), r=0.23, h=0.36, mat="wood_mid", band="iron")
    for k, (cx, cy, rz) in enumerate(((0.30, -1.55, 0.3), (0.86, -1.66, 0.9), (-0.32, -1.66, 0.2))):
        P.cbox(b, "coal_lump_%d" % k, cx, cy, 0.14, 0.16, 0.14, 0.10, "coal", rot=(0.2, 0.1, rz))

    # ---- 开敞军械廊（右侧）：四柱 + 露明木条顶（不闷盖），蓝背板与双旗把蓝集中到军械上 ----
    GX0, GX1, GY0, GY1 = 1.15, 3.95, -2.72, -0.46
    GZE_F, GZE_B = 2.78, 3.28
    for i, (xx, yy) in enumerate(((GX0 + 0.08, GY0 + 0.08), (GX1 - 0.08, GY0 + 0.08),
                                  (GX0 + 0.08, GY1 - 0.04), (GX1 - 0.08, GY1 - 0.04))):
        top_z = 2.54 if yy > -1.5 else 3.10
        P.bx(b, "gallery_post_%d" % i, xx - 0.08, xx + 0.08, yy - 0.08, yy + 0.08, 0.10, top_z,
             "wood_dark", bevel=0.018)
        P.bx(b, "gallery_post_shoe_%d" % i, xx - 0.11, xx + 0.11, yy - 0.11, yy + 0.11, 0.10, 0.40, "iron", bevel=0.012)
    # 前后横梁 + 侧梁
    P.bx(b, "gallery_beam_front", GX0 - 0.08, GX1 + 0.08, GY1 - 0.13, GY1 + 0.05, 2.46, 2.64, "wood_dark", bevel=0.02)
    P.bx(b, "gallery_beam_back", GX0 - 0.08, GX1 + 0.08, GY0 - 0.01, GY0 + 0.17, 3.02, 3.20, "wood_dark", bevel=0.02)
    for k, xx in enumerate((GX0 + 0.06, GX1 - 0.06)):
        P.bx(b, "gallery_beam_side_%d" % k, xx - 0.09, xx + 0.09, GY0 + 0.04, GY1 - 0.04, 2.52, 3.04, "wood_mid", bevel=0.018)
    # 三条檩条（沿 X）
    for k, yy in enumerate((-2.48, -1.72, -0.96, -0.58)):
        zz = GZE_B + (GZE_F - GZE_B) * ((yy - GY0) / (GY1 - GY0))
        P.bx(b, "gallery_purlin_%d" % k, GX0 - 0.04, GX1 + 0.04, yy - 0.06, yy + 0.06, zz - 0.09, zz - 0.01,
             "wood_mid", bevel=0.014)
    # 露明蓝漆木条屋面（5 根顺坡木板，留缝透光；从俯视能看到下面的军械）
    for k in range(5):
        xx = GX0 + 0.16 + k * (GX1 - GX0 - 0.32) / 4.0
        P.beam(b, "gallery_roof_slat_%d" % k, (xx, GY0 - 0.18, GZE_B + 0.02), (xx, GY1 + 0.22, GZE_F + 0.02),
               0.30, 0.065, "team", up="Z", bevel=0.014)
    # 后侧半高木裙墙 + 工具板
    P.bx(b, "gallery_back_low", GX0 + 0.10, GX1 - 0.10, GY0 + 0.02, GY0 + 0.16, 0.10, 0.95, "stone_mid", bevel=0.022)
    P.bx(b, "gallery_back_up", GX0 + 0.10, GX1 - 0.10, GY0 + 0.04, GY0 + 0.14, 0.95, 2.55, "wood_mid", bevel=0.018)
    # 廊后挂蓝漆帆布挡风帘（在工具板之后，给军械一个蓝底）
    P.bx(b, "gallery_canvas", GX0 + 0.16, GX1 - 0.16, GY0 + 0.145, GY0 + 0.20, 1.04, 2.48, "team")
    P.bx(b, "gallery_canvas_hem", GX0 + 0.12, GX1 - 0.12, GY0 + 0.140, GY0 + 0.21, 2.46, 2.57, "team_trim")
    P.bx(b, "gallery_canvas_hem_b", GX0 + 0.12, GX1 - 0.12, GY0 + 0.140, GY0 + 0.21, 1.00, 1.09, "team_trim")
    # 工具剪影（钳一副 / 锤一把，挂在蓝帘前）
    P.cbox(b, "tool_tongs_a", 3.24, GY0 + 0.225, 1.72, 0.07, 0.05, 0.78, "iron", rot=(0, 0, 0.16), bevel=0.012)
    P.cbox(b, "tool_tongs_b", 3.40, GY0 + 0.225, 1.72, 0.07, 0.05, 0.78, "iron", rot=(0, 0, -0.16), bevel=0.012)
    P.cbox(b, "tool_hammer_head", 3.74, GY0 + 0.235, 2.02, 0.28, 0.13, 0.16, "iron", bevel=0.02)
    P.cbox(b, "tool_hammer_handle", 3.74, GY0 + 0.215, 1.56, 0.07, 0.06, 0.72, "wood_warm")

    # 军械架：两根木柱 + 上下横档 + 蓝漆背板（金边），挂两盾与两盔
    RX0, RX1, RY = 1.42, 3.02, -0.78
    P.bx(b, "rack_back_board", RX0 - 0.06, RX1 + 0.06, RY - 0.09, RY - 0.02, 0.52, 1.78, "team", bevel=0.014)
    P.bx(b, "rack_board_top", RX0 - 0.10, RX1 + 0.10, RY - 0.10, RY + 0.02, 1.78, 1.88, "team_trim", bevel=0.016)
    P.bx(b, "rack_board_bot", RX0 - 0.10, RX1 + 0.10, RY - 0.10, RY + 0.02, 0.46, 0.54, "team_trim", bevel=0.016)
    for i, xx in enumerate((RX0, RX1)):
        P.bx(b, "rack_post_%d" % i, xx - 0.065, xx + 0.065, RY - 0.02, RY + 0.10, 0.10, 1.88, "wood_dark", bevel=0.016)
        P.bx(b, "rack_foot_%d" % i, xx - 0.26, xx + 0.26, RY - 0.08, RY + 0.16, 0.10, 0.20, "wood_dark", bevel=0.016)
    P.bx(b, "rack_rail_top", RX0 - 0.02, RX1 + 0.02, RY + 0.02, RY + 0.11, 1.68, 1.80, "wood_warm", bevel=0.014)
    P.bx(b, "rack_shelf", RX0 + 0.02, RX1 - 0.02, RY - 0.02, RY + 0.14, 0.72, 0.80, "wood_warm", bevel=0.014)
    # 两盾：左素木盾坯（铁边+铁脐，未上漆），右成品联盟蓝金盾（与兵营同形）
    P.heater_shield(b, "shield_blank", (RX0 + RX1) * 0.5 - 0.42, RY + 0.13, 1.26, w=0.76, h=0.98,
                    face="wood_warm", rim="wood_dark", boss="iron", emblem=None, thick=0.08)
    P.heater_shield(b, "shield_issued", (RX0 + RX1) * 0.5 + 0.40, RY + 0.14, 1.26, w=0.76, h=0.98,
                    face="team", rim="wood_dark", boss="iron", emblem="chevron", thick=0.08)
    # 两顶制式步兵盔（木托上）
    P.helmet(b, "helmet_a", RX0 + 0.44, RY + 0.05, 0.80, s=1.02, mat="iron", dark="iron", trim="stone_light")
    P.helmet(b, "helmet_b", RX0 + 1.08, RY + 0.05, 0.80, s=1.02, mat="iron", dark="iron", trim="stone_light")
    # 廊前两侧蓝旗（从檐梁垂下，金边 + 金环徽）
    for i, (px_, sgn) in enumerate(((GX0 + 0.02, -1), (GX1 - 0.02, 1))):
        xx = px_ + sgn * 0.42
        P.beam(b, "post_banner_arm_%d" % i, (px_, GY1 + 0.02, 2.36), (xx - sgn * 0.06, GY1 + 0.02, 2.36),
               0.06, 0.06, "wood_dark", up="Z")
        P.bx(b, "post_banner_%d" % i, xx - 0.28, xx + 0.28, GY1 + 0.00, GY1 + 0.065, 1.82, 2.34, "team")
        P.bx(b, "post_banner_top_%d" % i, xx - 0.32, xx + 0.32, GY1 - 0.005, GY1 + 0.08, 2.34, 2.42, "team_trim")
        P.bx(b, "post_banner_bot_%d" % i, xx - 0.32, xx + 0.32, GY1 - 0.005, GY1 + 0.08, 1.76, 1.84, "team_trim")
        b.disc("post_banner_emb_%d" % i, (xx, GY1 + 0.075, 2.10), 0.11, 0.03, 8, "team_trim")
    # 廊内工具台（右侧）与淬火桶
    P.bx(b, "bench_top", 3.12, 3.86, -2.52, -1.30, 0.92, 1.06, "wood_warm", bevel=0.022)
    for k, (xx, yy) in enumerate(((3.22, -2.44), (3.78, -2.44), (3.22, -1.40), (3.78, -1.40))):
        P.bx(b, "bench_leg_%d" % k, xx - 0.055, xx + 0.055, yy - 0.055, yy + 0.055, 0.10, 0.92, "wood_dark", bevel=0.014)
    P.bx(b, "bench_skirt", 3.16, 3.82, -1.34, -1.28, 0.34, 0.88, "team", bevel=0.012)
    P.bx(b, "bench_skirt_trim", 3.14, 3.84, -1.35, -1.27, 0.28, 0.36, "team_trim")
    P.bx(b, "bench_vise", 3.30, 3.62, -1.95, -1.65, 1.06, 1.28, "iron", bevel=0.024)
    P.beam(b, "bench_vise_screw", (3.46, -1.66, 1.16), (3.46, -1.36, 1.16), 0.06, 0.06, "iron", up="Z")
    BP.build_barrel(b, "quench_barrel", 3.62, 0.42, 0.10, h=0.82, r=0.36, segs=10, mat="wood_mid", band="iron")
    b.disc("quench_water", (3.62, 0.42, 0.10 + 0.79), 0.30, 0.02, 10, "glass")
    P.beam(b, "long_tongs_a", (3.10, 0.10, 0.12), (2.86, -0.34, 1.62), 0.05, 0.05, "iron", up="Z")
    P.beam(b, "long_tongs_b", (3.18, 0.06, 0.12), (2.92, -0.38, 1.60), 0.045, 0.045, "iron", up="Z")

    # ---- 中央空地铁砧 + 红热锻件（远离烟罩与廊顶，留足挥锤半径）----
    AX, AY = 0.02, 1.18
    P.stump(b, "anvil_stump", AX, AY, 0.10, r=0.46, h=0.60, segs=9, mat="wood_dark")
    face_z = P.anvil(b, "anvil", AX, AY, 0.72, s=1.12, body="iron", face="stone_light")
    # 砧面红热长坯（暗红体 + 亮芯 + 一端渐冷）
    P.bx(b, "workpiece_body", AX - 0.26, AX + 0.50, AY - 0.085, AY + 0.085, face_z - 0.005, face_z + 0.085, "ember", bevel=0.018)
    P.bx(b, "workpiece_core", AX - 0.14, AX + 0.36, AY - 0.052, AY + 0.052, face_z + 0.085, face_z + 0.108, "flame_in", bevel=0.01)
    P.bx(b, "workpiece_cool_end", AX + 0.40, AX + 0.56, AY - 0.072, AY + 0.072, face_z - 0.002, face_z + 0.080, "iron")
    # 锻锤靠在砧座右前（可随时抡起）；砧后留空
    P.beam(b, "hammer_handle", (AX + 0.72, AY + 0.54, 0.11), (AX + 0.58, AY + 0.32, 1.00), 0.06, 0.06, "wood_warm", up="Z")
    P.cbox(b, "hammer_head", AX + 0.67, AY + 0.46, 0.17, 0.32, 0.17, 0.18, "iron", rot=(0.2, 0.0, 0.5), bevel=0.02)
    # 小水桶与两根铁料坯
    AP.build_bucket(b, "temper_bucket", (AX - 0.78, AY - 0.22, 0.10), r=0.20, h=0.32, mat="wood_mid", band="iron")
    for k, (cx, cy, rz) in enumerate(((0.78, 1.86, 0.4), (0.90, 1.72, 0.7))):
        P.cbox(b, "stock_bar_%d" % k, cx, cy, 0.13, 0.62, 0.075, 0.06, "iron", rot=(0, 0, rz))
    return b


# ===========================================================================
# 05 · 兵营 / barracks
# ===========================================================================

def build_barracks():
    """常备正规步兵营：左侧两层石木步兵长厅（山墙朝两侧），右后蓝顶军械廊；
    正面完全敞开的沙地训练场，单个制式训练假人 + 一排配发盾/矛（同铁匠铺形制），
    假人与军械架之间留出一个兵位的空档；院口石柱 + 联盟军旗。"""
    b = BP.ArchBuilder("兵营", "BR")

    # ---- 场地：整块踩实营地（前场敞开，无围墙、无展示台）----
    yard = [(-5.15, -3.65), (-0.10, -3.65), (0.25, -3.10), (4.70, -3.10), (4.98, -2.35),
            (4.98, 3.35), (4.55, 3.86), (0.55, 3.86), (-0.20, 3.30), (-5.00, 3.30),
            (-5.32, 2.65), (-5.32, -2.95)]
    P.ground_slab(b, "yard", yard, 0.10, 0.10, "earth")
    for k, (cx, cy, w, d) in enumerate(((-2.70, 0.55, 2.3, 1.05), (-0.85, 0.35, 1.15, 0.9), (1.20, 2.95, 1.2, 0.65))):
        P.bx(b, "earth_patch_%d" % k, cx - w * 0.5, cx + w * 0.5, cy - d * 0.5, cy + d * 0.5, 0.10, 0.114, "earth_dark")

    # ---- 主步兵长厅（x -5.0..-0.35, y -3.55..-0.40；石砌下层 + 木构上层 + 石板双坡）----
    HX0, HX1, HY0, HY1 = -5.00, -0.35, -3.55, -0.40
    ZB, ZE, ZR = 2.28, 4.42, 6.82
    # 石基 + 下层石墙
    P.bx(b, "hall_plinth", HX0 - 0.09, HX1 + 0.09, HY0 - 0.09, HY1 + 0.09, 0.10, 0.44, "stone_mid", bevel=0.03)
    P.bx(b, "hall_stone", HX0, HX1, HY0, HY1, 0.40, ZB, "limestone_mid", bevel=0.035)
    # 转角隅石（两层，浅色，压住方正轮廓）
    for sx in (HX0, HX1 - 0.34):
        for sy in (HY0, HY1 - 0.30):
            for k, zz in enumerate((0.44, 1.30, 2.16)):
                P.bx(b, "quoin_%d_%d_%d" % (int(sx + 6), int(sy + 4), k), sx, sx + 0.34, sy, sy + 0.30,
                     zz, zz + 0.72, "limestone", bevel=0.02)
    # 腰线石带（石/木交界）
    P.bx(b, "hall_belt", HX0 - 0.06, HX1 + 0.06, HY0 - 0.06, HY1 + 0.06, ZB - 0.06, ZB + 0.14, "limestone", bevel=0.022)
    # 上层木构墙（略收进）
    P.bx(b, "hall_timber", HX0 + 0.10, HX1 - 0.10, HY0 + 0.10, HY1 - 0.10, ZB + 0.12, ZE, "wood_warm", bevel=0.03)
    # 木构竖柱（正面 5 根 + 背面 3 根，深色雨痕线）
    for k, xx in enumerate((HX0 + 0.22, -3.86, -2.68, -1.50, HX1 - 0.22)):
        P.bx(b, "timber_post_f_%d" % k, xx - 0.09, xx + 0.09, HY1 - 0.16, HY1 - 0.05, ZB + 0.12, ZE, "wood_dark", bevel=0.014)
    for k, xx in enumerate((HX0 + 0.22, -2.68, HX1 - 0.22)):
        P.bx(b, "timber_post_b_%d" % k, xx - 0.09, xx + 0.09, HY0 + 0.05, HY0 + 0.16, ZB + 0.12, ZE, "wood_dark", bevel=0.014)
    # 腰枋 / 顶枋（正面通长）
    P.bx(b, "timber_rail_lo", HX0 + 0.10, HX1 - 0.10, HY1 - 0.14, HY1 - 0.03, ZB + 0.34, ZB + 0.48, "wood_dark", bevel=0.016)
    P.bx(b, "timber_rail_hi", HX0 + 0.10, HX1 - 0.10, HY1 - 0.14, HY1 - 0.03, ZE - 0.30, ZE - 0.12, "wood_dark", bevel=0.018)
    # 侧山墙三角（左右两端：木构 + 中柱 + 斜撑 + 小阁楼孔）
    for sx, x_face in ((0, HX0 + 0.10), (1, HX1 - 0.10)):
        # 三角墙板（YZ 平面，沿 X 拉伸 0.10）
        P.poly_x(b, "hall_gable_%d" % sx, [(HY0 + 0.06, ZE - 0.02), (HY1 - 0.06, ZE - 0.02),
                                           ((HY0 + HY1) * 0.5, ZR - 0.12)], x_face - 0.01, x_face + 0.09,
                 "wood_warm")
        # 山墙外露木架：中柱 + 横枋 + 两根斜撑
        xg = x_face + (0.11 if sx else -0.05)
        P.bx(b, "gable_king_%d" % sx, xg, xg + 0.10, (HY0 + HY1) * 0.5 - 0.075, (HY0 + HY1) * 0.5 + 0.075,
             ZE, ZR - 0.10, "wood_dark", bevel=0.014)
        P.bx(b, "gable_collar_%d" % sx, xg, xg + 0.10, HY0 + 0.85, HY1 - 0.85, ZE + 0.95, ZE + 1.08,
             "wood_dark", bevel=0.014)
        for sy_ in (-1, 1):
            cy_ = (HY0 + HY1) * 0.5
            P.beam(b, "gable_brace_%d_%d" % (sx, sy_ + 1), (xg + 0.05, cy_ + sy_ * 0.48, ZE + 1.02),
                   (xg + 0.05, cy_ + sy_ * 1.10, ZE + 0.12), 0.085, 0.07, "wood_dark", up="X")
        # 阁楼通风孔（暗）
        P.bx(b, "gable_vent_%d" % sx, xg + 0.05, xg + 0.12, (HY0 + HY1) * 0.5 - 0.24, (HY0 + HY1) * 0.5 + 0.24,
             ZE + 1.18, ZE + 1.56, "void")
    # 石板双坡屋面（屋脊沿 X）
    P.gable_x(b, "hall_roof", HX0, HX1, HY1, HY0, (HY0 + HY1) * 0.5, ZE, ZR, thick=0.18,
              mat="roof", ridge_mat="roof_edge", over=0.36, eave_x_over=0.30, ridge=True, bevel=0.022)
    # 露明椽头（正面檐下 8 根）+ 封檐板
    for k in range(8):
        xx = HX0 + 0.30 + k * (HX1 - HX0 - 0.60) / 7.0
        P.beam(b, "hall_rafter_%d" % k, (xx, HY1 + 0.02, ZE - 0.20), (xx, HY1 + 0.52, ZE - 0.30),
               0.10, 0.14, "wood_dark", up="Z", bevel=0.012)
    P.bx(b, "hall_fascia", HX0 - 0.30, HX1 + 0.30, HY1 + 0.24, HY1 + 0.34, ZE - 0.28, ZE - 0.12, "roof_pale", bevel=0.014)
    # 石板屋面顺坡压条（每坡 5 道，拉出瓦面秩序、避免空白大板）
    RY_ = (HY0 + HY1) * 0.5
    for k in range(5):
        xx = HX0 + 0.60 + k * (HX1 - HX0 - 1.20) / 4.0
        P.beam(b, "roof_rib_f_%d" % k, (xx, RY_ + 0.04, ZR + 0.06), (xx, HY1 + 0.32, ZE + 0.05),
               0.075, 0.05, "roof_pale", up="Z")
        P.beam(b, "roof_rib_b_%d" % k, (xx, RY_ - 0.04, ZR + 0.06), (xx, HY0 - 0.32, ZE + 0.05),
               0.075, 0.05, "roof_pale", up="Z")
    # 石烟囱（左后，体量小）
    P.bx(b, "hall_chimney", -4.50, -3.86, -2.95, -2.35, 4.90, 7.00, "limestone_mid", bevel=0.028)
    P.bx(b, "hall_chimney_cap", -4.58, -3.78, -3.03, -2.27, 7.00, 7.16, "limestone", bevel=0.024)
    P.bx(b, "hall_chimney_mouth", -4.38, -4.02, -2.86, -2.44, 7.16, 7.24, "void")

    # ---- 长厅正立面：石拱门 + 台阶 + 两灯 + 两窗；上层三窗 ----
    DX, DW, DH = -2.68, 1.52, 2.02
    # 门套（石柱 + 石过梁）
    for sx_ in (-1, 1):
        xa = DX + sx_ * DW * 0.5
        P.bx(b, "door_jamb_%d" % (sx_ + 1), xa - (0.22 if sx_ < 0 else -0.0), xa + (0.0 if sx_ < 0 else 0.22),
             HY1 - 0.02, HY1 + 0.12, 0.44, 2.72, "limestone", bevel=0.024)
    P.bx(b, "door_lintel", DX - 0.48, DX + 0.48, HY1 - 0.02, HY1 + 0.15, 2.44, 2.72, "limestone", bevel=0.026)
    P.bx(b, "door_threshold", DX - 0.92, DX + 0.92, HY1 + 0.02, HY1 + 0.52, 0.10, 0.44, "limestone", bevel=0.028)
    P.bx(b, "door_step2", DX - 0.98, DX + 0.98, HY1 + 0.42, HY1 + 0.88, 0.10, 0.28, "stone_mid", bevel=0.022)
    # 双扇木门（略内凹，铁箍 + 门环）
    P.bx(b, "door_void", DX - DW * 0.5, DX + DW * 0.5, HY1 - 0.10, HY1 + 0.025, 0.44, 2.44, "void")
    for k, sx_ in enumerate((-1, 1)):
        xa, xb_ = (DX - DW * 0.5 + 0.04, DX - 0.025) if sx_ < 0 else (DX + 0.025, DX + DW * 0.5 - 0.04)
        P.bx(b, "door_leaf_%d" % k, xa, xb_, HY1 + 0.02, HY1 + 0.10, 0.46, 2.42, "wood_mid", bevel=0.018)
        for zz in (0.86, 1.96):
            P.bx(b, "door_band_%d_%d" % (k, int(zz * 10)), xa - 0.01, xb_ + 0.01, HY1 + 0.095, HY1 + 0.135,
                 zz, zz + 0.12, "iron", bevel=0.01)
        b.disc("door_ring_%d" % k, (DX + sx_ * 0.18, HY1 + 0.145, 1.42), 0.075, 0.03, 8, "iron")
    # 门楣上的连队盾徽（与铁匠铺成品盾同形：蓝面 + 金人字纹）
    P.heater_shield(b, "hall_crest", DX, HY1 - 0.02, 3.24, w=0.86, h=1.06, face="team", rim="team_trim",
                    boss="iron", emblem="chevron", thick=0.10)
    # 门侧壁灯 ×2（铁臂 + 暖光灯罩）
    for sx_, xx in ((-1, DX - 1.06), (1, DX + 1.06)):
        P.bx(b, "lamp_arm_%d" % (sx_ + 1), xx - 0.04, xx + 0.04, HY1, HY1 + 0.28, 2.38, 2.45, "iron")
        P.bx(b, "lamp_%d" % (sx_ + 1), xx - 0.11, xx + 0.11, HY1 + 0.24, HY1 + 0.46, 2.12, 2.44, "glow")
        P.bx(b, "lamp_cap_%d" % (sx_ + 1), xx - 0.15, xx + 0.15, HY1 + 0.20, HY1 + 0.50, 2.44, 2.53, "iron", bevel=0.012)
    # 门两侧窄幅连队垂旗（蓝底金边，挂在灯下墙面）
    for k, xx in enumerate((DX - 1.02, DX + 1.02)):
        P.bx(b, "door_banner_%d" % k, xx - 0.19, xx + 0.19, HY1 + 0.005, HY1 + 0.065, 1.06, 2.06, "team")
        P.bx(b, "door_banner_top_%d" % k, xx - 0.23, xx + 0.23, HY1, HY1 + 0.08, 2.02, 2.10, "team_trim")
        P.bx(b, "door_banner_tip_%d" % k, xx - 0.16, xx + 0.16, HY1 + 0.005, HY1 + 0.07, 0.94, 1.08, "team_trim")
    # 下层前窗 ×2（铁栅 + 石台）
    for k, xx in enumerate((-4.28, -1.12)):
        P.window_y(b, "hall_win_low_%d" % k, xx, HY1 + 0.01, 1.62, w=0.82, h=1.06, frame_mat="limestone",
                   glass_mat="glass", mullion=True)
        for j in range(3):
            xg = xx - 0.24 + j * 0.24
            P.bx(b, "hall_win_bar_%d_%d" % (k, j), xg - 0.028, xg + 0.028, HY1 + 0.07, HY1 + 0.11, 1.10, 2.10, "iron")
    # 上层三窗（木夹框 + 石台）
    for k, xx in enumerate((-4.12, -2.68, -1.24)):
        P.window_y(b, "hall_win_up_%d" % k, xx, HY1 - 0.06, 3.36, w=0.82, h=1.02, frame_mat="wood_dark",
                   glass_mat="glass", mullion=True, shutters=False)
        P.bx(b, "hall_win_up_lintel_%d" % k, xx - 0.54, xx + 0.54, HY1 - 0.07, HY1 + 0.06, 3.94, 4.06, "wood_dark", bevel=0.014)

    # ---- 右后蓝顶军械廊（x 0.30..4.60, y -3.35..-1.15；石基 + 木板墙 + 蓝漆单坡顶）----
    GX0, GX1, GY0, GY1 = 0.30, 4.60, -3.35, -1.15
    GZE_F, GZE_B = 2.52, 3.12
    P.bx(b, "arm_plinth", GX0 - 0.08, GX1 + 0.08, GY0 - 0.08, GY1 + 0.08, 0.10, 0.48, "stone_mid", bevel=0.028)
    P.bx(b, "arm_base", GX0, GX1, GY0, GY1, 0.44, 1.42, "limestone_mid", bevel=0.03)
    P.bx(b, "arm_body", GX0 + 0.06, GX1 - 0.06, GY0 + 0.06, GY1 - 0.06, 1.40, GZE_F, "wood_warm", bevel=0.028)
    # 木构柱/枋
    for k, xx in enumerate((GX0 + 0.16, (GX0 + GX1) * 0.5, GX1 - 0.16)):
        P.bx(b, "arm_post_%d" % k, xx - 0.085, xx + 0.085, GY1 - 0.16, GY1 - 0.05, 0.48, GZE_F, "wood_dark", bevel=0.014)
    P.bx(b, "arm_rail", GX0 + 0.06, GX1 - 0.06, GY1 - 0.14, GY1 - 0.03, GZE_F - 0.24, GZE_F - 0.10, "wood_dark", bevel=0.016)
    # 正面：军械库双门（木门 + 铁箍）+ 两扇小窗
    P.bx(b, "arm_door", 2.02, 3.05, GY1 - 0.05, GY1 + 0.05, 0.48, 2.14, "wood_mid", bevel=0.022)
    P.bx(b, "arm_door_split", 2.515, 2.555, GY1 + 0.03, GY1 + 0.085, 0.50, 2.12, "wood_dark")
    for zz in (0.82, 1.72):
        P.bx(b, "arm_door_band_%d" % int(zz * 10), 2.00, 3.07, GY1 + 0.045, GY1 + 0.095, zz, zz + 0.11, "iron", bevel=0.01)
    for k, xx in enumerate((1.02, 3.92)):
        P.window_y(b, "arm_win_%d" % k, xx, GY1 + 0.015, 1.86, w=0.62, h=0.70, frame_mat="limestone",
                   glass_mat="glass", mullion=True)
    # 蓝漆单坡屋面（军械廊队色主面，俯视清晰）
    P.mono_roof(b, "arm_roof", GX0, GX1, GY0, GY1, GZE_F, GZE_B, thick=0.16, mat="team",
                over_x=0.22, over_y=0.26, bevel=0.02, edge_mat="team_trim")
    # 顺坡金压条 5 道（与蓝顶拉出排版秩序）
    for k in range(5):
        xx = GX0 + 0.24 + k * (GX1 - GX0 - 0.48) / 4.0
        P.beam(b, "arm_roof_rib_%d" % k, (xx, GY0 - 0.20, GZE_B + 0.03), (xx, GY1 + 0.24, GZE_F + 0.03),
               0.07, 0.045, "team_trim", up="Z")
    # 山墙端小石烟道（军械廊左端）
    P.bx(b, "arm_flue", 3.95, 4.30, -2.90, -2.55, 3.00, 3.72, "limestone_mid", bevel=0.02)
    P.bx(b, "arm_flue_cap", 3.89, 4.36, -2.96, -2.49, 3.72, 3.84, "limestone", bevel=0.018)

    # ---- 训练场：八边沙地训练圈 ----
    TCX, TCY = 2.42, 1.42
    def _ngon(cx, cy, r, n=12, ph=0.26):
        return [(cx + r * math.cos(ph + TAU * k / n), cy + r * math.sin(ph + TAU * k / n)) for k in range(n)]
    P.slab(b, "ring_rim", [(x, y, 0.132) for x, y in _ngon(TCX, TCY, 1.88, 12)], 0.032, "earth_dark", bevel=0.0)
    P.slab(b, "ring_sand", [(x, y, 0.146) for x, y in _ngon(TCX, TCY, 1.62, 12)], 0.036, "sand", bevel=0.0)

    # ---- 制式训练假人（沙圈后缘，正对院口）：十字木脚 + 草把躯干 + 盔头 + 横臂 + 圆盾 ----
    DX_, DY_ = TCX, 0.86
    # 十字底座（两根矮木 + 四角石块）
    P.bx(b, "dummy_foot_x", DX_ - 0.62, DX_ + 0.62, DY_ - 0.075, DY_ + 0.075, 0.10, 0.26, "wood_dark", bevel=0.02)
    P.bx(b, "dummy_foot_y", DX_ - 0.075, DX_ + 0.075, DY_ - 0.62, DY_ + 0.62, 0.10, 0.24, "wood_dark", bevel=0.02)
    for sx_ in (-1, 1):
        for sy_ in (-1, 1):
            P.bx(b, "dummy_weight_%d_%d" % (sx_ + 1, sy_ + 1), DX_ + sx_ * 0.52 - 0.14, DX_ + sx_ * 0.52 + 0.14,
                 DY_ + sy_ * 0.52 - 0.14, DY_ + sy_ * 0.52 + 0.14, 0.10, 0.22, "stone_mid", bevel=0.02)
    # 立柱
    P.bx(b, "dummy_post", DX_ - 0.075, DX_ + 0.075, DY_ - 0.075, DY_ + 0.075, 0.24, 2.08, "wood_mid", bevel=0.018)
    # 草把躯干（束腰八边）+ 两道麻绳
    b.lathe("dummy_torso", [(0.30, 0.94, DX_, DY_), (0.38, 1.10, DX_, DY_), (0.36, 1.36, DX_, DY_),
                            (0.38, 1.58, DX_, DY_), (0.30, 1.74, DX_, DY_)], 8, "straw", phase=0.39)
    for k, zz in enumerate((1.10, 1.46)):
        b.tube_band_z("dummy_rope_%d" % k, DX_, DY_, 0.36, 0.405, zz, zz + 0.06, 8, "leather", phase=0.39)
    # 横臂（十字木）+ 两端草把
    P.bx(b, "dummy_arms", DX_ - 0.86, DX_ + 0.86, DY_ - 0.065, DY_ + 0.065, 1.58, 1.72, "wood_dark", bevel=0.016)
    for sx_ in (-1, 1):
        P.cbox(b, "dummy_arm_bundle_%d" % (sx_ + 1), DX_ + sx_ * 0.66, DY_, 1.64, 0.34, 0.30, 0.34, "straw",
               rot=(0, 0.1 * sx_, 0), bevel=0.03)
    # 盔头（与铁匠铺同款，带鼻梁护条）+ 颈下草束
    b.lathe("dummy_neck", [(0.20, 1.74, DX_, DY_), (0.22, 1.88, DX_, DY_)], 8, "straw", phase=0.39)
    P.helmet(b, "dummy_helmet", DX_, DY_, 1.84, s=0.86, mat="stone_mid", dark="iron", trim="iron")
    # 左臂上的圆木盾（旧训练盾：木面 + 铁边 + 铁脐，与制式盾区别）
    P.round_shield_face(b, "dummy_buckler", DX_ - 0.64, DY_ + 0.17, 1.58, r=0.30, face="wood_warm",
                        rim="wood_dark", boss="iron", trim="iron", thick=0.07)
    # 右下斜撑（柱脚到横臂）
    P.beam(b, "dummy_brace", (DX_ + 0.08, DY_, 1.22), (DX_ + 0.62, DY_, 1.58), 0.07, 0.07, "wood_mid", up="Z")

    # ---- 配发军械架（军械廊正前，与假人同一中轴、留出一个兵位空档）----
    RY = -0.72
    RX0, RX1 = 1.18, 3.62
    # 架体：两立柱 + 上下横档 + 蓝漆背板（金边）
    P.bx(b, "issue_board", RX0 - 0.06, RX1 + 0.06, RY - 0.10, RY - 0.03, 0.46, 1.72, "team", bevel=0.014)
    P.bx(b, "issue_board_top", RX0 - 0.10, RX1 + 0.10, RY - 0.11, RY + 0.02, 1.72, 1.82, "team_trim", bevel=0.016)
    P.bx(b, "issue_board_bot", RX0 - 0.10, RX1 + 0.10, RY - 0.11, RY + 0.02, 0.40, 0.48, "team_trim", bevel=0.016)
    for i, xx in enumerate((RX0, RX1)):
        P.bx(b, "issue_post_%d" % i, xx - 0.07, xx + 0.07, RY - 0.04, RY + 0.10, 0.10, 1.98, "wood_dark", bevel=0.016)
        P.bx(b, "issue_foot_%d" % i, xx - 0.28, xx + 0.28, RY - 0.10, RY + 0.14, 0.10, 0.20, "wood_dark", bevel=0.016)
    P.bx(b, "issue_rack_top", RX0 - 0.04, RX1 + 0.04, RY + 0.02, RY + 0.12, 1.82, 1.94, "wood_warm", bevel=0.016)
    # 三面制式蓝金盾（与铁匠铺成品盾同形：蓝面 + 金人字纹 + 铁脐）
    SCX = (RX0 + RX1) * 0.5
    for k, off in enumerate((-0.72, 0.0, 0.72)):
        P.heater_shield(b, "issue_shield_%d" % k, SCX + off, RY + 0.12, 1.26, w=0.66, h=0.88,
                        face="team", rim="team_trim", boss="iron", emblem="chevron", thick=0.075)
    # 四支制式长矛（架上矛头朝上，蓝金小燕尾靠近矛头）
    for k in range(4):
        xx = RX0 + 0.26 + k * (RX1 - RX0 - 0.52) / 3.0
        # 长矛：杆 + 金箍 + 叶形矛头（几何自建，低模）
        P.beam(b, "issue_spear_shaft_%d" % k, (xx, RY + 0.02, 0.13), (xx + 0.04, RY - 0.02, 2.74), 0.055, 0.055,
               "wood_warm", up="Z")
        P.bx(b, "issue_spear_band_%d" % k, xx - 0.035, xx + 0.075, RY - 0.065, RY + 0.005, 2.46, 2.53, "team_trim")
        P.cbox(b, "issue_spear_head_%d" % k, xx + 0.04, RY - 0.02, 2.88, 0.14, 0.05, 0.30, "stone_light",
               rot=(0, 0.03, 0), bevel=0.014)
        P.cbox(b, "issue_spear_tip_%d" % k, xx + 0.04, RY - 0.02, 3.06, 0.07, 0.04, 0.14, "iron", rot=(0, 0.03, 0))
        # 矛头下小蓝燕尾
        P.poly_y(b, "issue_pennant_%d" % k, [(xx + 0.05, 2.44), (xx + 0.43, 2.36), (xx + 0.28, 2.24),
                                            (xx + 0.43, 2.10), (xx + 0.05, 2.16)], RY - 0.075, RY - 0.045, "team")
    # 军械架两侧各一只小水桶（纪律化的补给）
    AP.build_bucket(b, "issue_bucket_l", (RX0 - 0.42, RY + 0.16, 0.10), r=0.20, h=0.34, mat="wood_mid", band="iron")
    AP.build_bucket(b, "issue_bucket_r", (RX1 + 0.36, RY + 0.10, 0.10), r=0.20, h=0.34, mat="wood_mid", band="iron")

    # ---- 院口：左右两根矮石柱 + 左柱联盟军旗（敞开的院口，不设围栏）----
    for k, xx in enumerate((0.28, 4.72)):
        P.bx(b, "gate_pier_%d" % k, xx - 0.30, xx + 0.30, 3.18, 3.78, 0.10, 1.20, "limestone_mid", bevel=0.03)
        P.bx(b, "gate_pier_foot_%d" % k, xx - 0.36, xx + 0.36, 3.12, 3.84, 0.10, 0.32, "stone_mid", bevel=0.026)
        P.bx(b, "gate_pier_cap_%d" % k, xx - 0.35, xx + 0.35, 3.13, 3.83, 1.20, 1.36, "limestone", bevel=0.026)
    # 军旗：石础 + 木杆 + 金顶 + 蓝底金边燕尾旗
    FX_, FY_ = 4.72, 3.48
    P.bx(b, "flag_base", FX_ - 0.20, FX_ + 0.20, FY_ - 0.20, FY_ + 0.20, 1.36, 1.56, "limestone", bevel=0.02)
    P.bx(b, "flag_pole", FX_ - 0.05, FX_ + 0.05, FY_ - 0.05, FY_ + 0.05, 1.54, 5.56, "wood_dark", bevel=0.016)
    b.disc("flag_finial", (FX_, FY_, 5.62), 0.10, 0.22, 8, "gold")
    P.poly_y(b, "flag_cloth", [(FX_ - 0.04, 5.44), (FX_ - 1.28, 5.36), (FX_ - 0.98, 5.10),
                               (FX_ - 1.28, 4.82), (FX_ - 0.04, 4.72)], FY_ - 0.03, FY_ + 0.03, "team")
    P.bx(b, "flag_trim_top", FX_ - 1.28, FX_ - 0.02, FY_ - 0.04, FY_ + 0.04, 5.40, 5.47, "team_trim")
    P.bx(b, "flag_trim_bot", FX_ - 1.26, FX_ - 0.02, FY_ - 0.04, FY_ + 0.04, 4.71, 4.79, "team_trim")
    b.disc("flag_emb", (FX_ - 0.56, FY_ + 0.04, 5.10), 0.17, 0.035, 10, "team_trim")
    b.disc("flag_emb_in", (FX_ - 0.56, FY_ + 0.047, 5.10), 0.10, 0.03, 8, "team")

    # ---- 院内小件：门侧水桶 / 草叉（少量，保持场地开阔）----
    AP.build_bucket(b, "door_bucket", (-1.86, 0.10, 0.10), r=0.21, h=0.36, mat="wood_mid", band="iron")
    P.beam(b, "door_fork_shaft", (-1.56, 0.16, 0.11), (-1.42, 0.02, 1.86), 0.055, 0.055, "wood_warm", up="Z")
    for k, xx in enumerate((-0.10, 0.0, 0.10)):
        P.cbox(b, "door_fork_tine_%d" % k, -1.42 + xx, 0.02, 1.97, 0.05, 0.045, 0.26, "iron", rot=(0, 0.06 * (k - 1), 0))
    return b


# ===========================================================================
# 06 · 驻军堡 / garrison_fort（原艺术库名：城镇大厅二本）
# ===========================================================================

def build_garrison_fort():
    """封闭式正规驻军堡：正面两座方形角塔夹住深凹重门；门顶城墙步道在两塔之间
    连续贯通（外垛口 + 内矮墙 + 右侧梯口）；指挥室体量退到后院、蓝色四坡顶不压步道；
    出挑墙线压顶/隅石保留，蓝色集中为——指挥室屋顶、门楣大盾、门侧垂旗。"""
    b = BP.ArchBuilder("驻军堡", "GF")

    # ---- 场地：紧凑石铺/夯土混合基面 ----
    yard = [(-5.30, -3.95), (5.30, -3.95), (5.58, -3.45), (5.58, 3.55), (5.10, 4.18),
            (-5.10, 4.18), (-5.58, 3.55), (-5.58, -3.45)]
    P.ground_slab(b, "yard", yard, 0.10, 0.10, "earth")
    # 门前石铺（正对门洞）
    for k, (cx, cy, w, d) in enumerate(((0.0, 3.92, 3.4, 0.72), (-0.1, 4.55 if False else 4.30, 0.0, 0.0))):
        if w > 0:
            P.bx(b, "gate_apron_%d" % k, cx - w * 0.5, cx + w * 0.5, cy - d * 0.5, cy + d * 0.5, 0.10, 0.145, "paving", bevel=0.022)
    # 墙外一圈石裙基（把建筑压在地面上）
    P.bx(b, "fort_apron", -5.05, 5.05, 1.90, 3.95, 0.10, 0.20, "stone_mid", bevel=0.03)

    # ---- 正面城墙（x -4.85..4.85, y 2.05..3.25, z 0.10..5.0），中央留门洞 ----
    ZW = 5.0
    GX = 0.94           # 门洞半宽
    P.bx(b, "front_wall_l", -4.85, -GX, 2.05, 3.25, 0.10, ZW, "limestone_mid", bevel=0.03)
    P.bx(b, "front_wall_r", GX, 4.85, 2.05, 3.25, 0.10, ZW, "limestone_mid", bevel=0.03)
    P.bx(b, "front_wall_top", -GX, GX, 2.05, 3.25, 3.42, ZW, "limestone_mid", bevel=0.03)
    P.bx(b, "front_wall_plinth_l", -4.95, -GX - 0.02, 1.97, 3.35, 0.10, 0.92, "stone_mid", bevel=0.03)
    P.bx(b, "front_wall_plinth_r", GX + 0.02, 4.95, 1.97, 3.35, 0.10, 0.92, "stone_mid", bevel=0.03)
    # 城门石套 + 门洞（深 1.0 m 的门洞，门扇退到 y=2.22）
    for sx_ in (-1, 1):
        xa, xb_ = (GX, GX + 0.26) if sx_ > 0 else (-GX - 0.26, -GX)
        P.bx(b, "gate_jamb_%d" % (sx_ + 1), xa, xb_, 3.22, 3.42, 0.10, 3.62, "limestone", bevel=0.028)
    P.bx(b, "gate_lintel", -GX - 0.38, GX + 0.38, 3.20, 3.44, 3.44, 3.86, "limestone", bevel=0.03)
    P.bx(b, "gate_key", -0.22, 0.22, 3.18, 3.50, 3.52, 4.04, "stone_light", bevel=0.026)
    # 门洞顶与侧壁（熏黑通道内衬）
    P.bx(b, "gate_tunnel_top", -GX, GX, 2.05, 3.26, 3.38, 3.44, "stone_dark")
    P.bx(b, "gate_tunnel_l", -GX, -GX + 0.05, 2.05, 3.25, 0.12, 3.42, "stone_dark")
    P.bx(b, "gate_tunnel_r", GX - 0.05, GX, 2.05, 3.25, 0.12, 3.42, "stone_dark")
    P.bx(b, "gate_tunnel_floor", -GX, GX, 2.05, 3.42, 0.10, 0.26, "paving", bevel=0.015)
    # 厚木双扇门（内凹，铁箍 + 门钉 + 门环）
    DY_ = 2.24
    P.bx(b, "gate_door_l", -GX + 0.03, -0.035, DY_ - 0.09, DY_ + 0.02, 0.26, 3.34, "team", bevel=0.02)
    P.bx(b, "gate_door_r", 0.035, GX - 0.03, DY_ - 0.09, DY_ + 0.02, 0.26, 3.34, "team", bevel=0.02)
    P.bx(b, "gate_door_seam", -0.045, 0.045, DY_ - 0.04, DY_ + 0.05, 0.26, 3.34, "wood_dark")
    for k, zz in enumerate((0.72, 1.62, 2.52)):
        P.bx(b, "gate_band_%d" % k, -GX + 0.01, GX - 0.01, DY_ - 0.04, DY_ + 0.065, zz, zz + 0.15, "iron", bevel=0.012)
    for sx_ in (-1, 1):
        for k, zz in enumerate((1.06, 2.08, 2.94)):
            for j in range(2):
                xx = sx_ * (0.24 + j * 0.44)
                b.flat_disc("gate_stud_%d_%d_%d" % (sx_ + 1, k, j), (xx, DY_ + 0.065, zz), 0.055, 0.012, 6, "iron")
        b.disc("gate_ring_%d" % (sx_ + 1), (sx_ * 0.30, DY_ + 0.085, 1.55), 0.12, 0.035, 8, "iron")
    # 门前三级宽石阶
    for k in range(3):
        P.bx(b, "gate_step_%d" % k, -1.55 - 0.12 * k, 1.55 + 0.12 * k, 3.42 + 0.28 * k, 3.72 + 0.28 * k,
             0.10, 0.26 + 0.55 * (2 - k) / 2.0 + 0.02, "limestone", bevel=0.026)
    # 门楣大盾（驻军标志：蓝面金人字 + 铁脐，石/金边）与两侧窄垂旗
    P.heater_shield(b, "garrison_crest", 0.0, 3.26, 4.22, w=1.02, h=1.20, face="team", rim="team_trim",
                    boss="iron", emblem="chevron", thick=0.11)
    for sx_ in (-1, 1):
        xx = sx_ * 1.62
        P.bx(b, "garrison_banner_%d" % (sx_ + 1), xx - 0.24, xx + 0.24, 3.25, 3.315, 2.56, 4.08, "team")
        P.bx(b, "garrison_banner_top_%d" % (sx_ + 1), xx - 0.28, xx + 0.28, 3.24, 3.34, 4.06, 4.18, "team_trim")
        P.bx(b, "garrison_banner_tip_%d" % (sx_ + 1), xx - 0.20, xx + 0.20, 3.25, 3.32, 2.42, 2.58, "team_trim")
        b.disc("garrison_banner_emb_%d" % (sx_ + 1), (xx, 3.325, 3.38), 0.13, 0.03, 10, "team_trim")
        b.disc("garrison_banner_emb_in_%d" % (sx_ + 1), (xx, 3.332, 3.38), 0.075, 0.03, 8, "team")

    # ---- 城墙步道（z=5.0 顶面）+ 外垛口 + 内矮墙（右侧留梯口）----
    P.bx(b, "walk_front", -2.45, 2.45, 2.12, 3.20, 4.995, 5.035, "paving", bevel=0.012)
    # 外垛口：门正上方一段降为矮墙，露出盾顶；两侧为规整垛口
    P.bx(b, "parapet_center_low", -0.98, 0.98, 3.02, 3.25, ZW, ZW + 0.34, "limestone_mid", bevel=0.022)
    P.bx(b, "parapet_center_cap", -1.02, 1.02, 3.00, 3.28, ZW + 0.34, ZW + 0.42, "limestone", bevel=0.016)
    for xa, xb_, tag in ((-2.44, -1.10, "l"), (1.10, 2.44, "r")):
        P.battlements_y(b, "merlon_front_" + tag, xa, xb_, 3.14, ZW, h=0.52, merlon=0.46, gap=0.24, thick=0.22,
                        mat="limestone_mid", cap_mat="limestone", cap=True)
    # 内矮墙：x -2.45..1.30 与 2.05..2.45（中间 0.75 m 为直梯上口）
    for xa, xb_, tag in ((-2.45, 1.28, "l"), (2.08, 2.45, "r")):
        P.bx(b, "parapet_inner_" + tag, xa, xb_, 2.05, 2.19, ZW, ZW + 0.38, "limestone_mid", bevel=0.02)
        P.bx(b, "parapet_inner_cap_" + tag, xa - 0.03, xb_ + 0.03, 2.02, 2.22, ZW + 0.38, ZW + 0.46, "limestone", bevel=0.016)
    # 上墙直梯（院内 → 步道缺口）：两根木轨 + 铁钩
    P.ladder_y(b, "walk_ladder", 1.68, 1.96, 0.15, 5.52, width=0.58, rail=0.075, rung=0.055, step=0.34, mat="wood_warm")
    for sx_ in (-1, 1):
        P.beam(b, "walk_ladder_hook_%d" % (sx_ + 1), (1.68 + sx_ * 0.29, 1.96, 5.52),
               (1.68 + sx_ * 0.29, 2.20, 5.48), 0.075, 0.075, "wood_warm", up="Z")

    # ---- 正面双角塔（方塔 + 出挑垛口平台 + 箭孔 + 隅石）----
    for sx_ in (-1, 1):
        cx, cy = 3.72 * sx_, 2.47
        x0, x1, y0, y1 = cx - 1.25, cx + 1.25, cy - 1.25, cy + 1.25
        tag = "tower_%s" % ("l" if sx_ < 0 else "r")
        P.bx(b, tag + "_plinth", x0 - 0.10, x1 + 0.10, y0 - 0.10, y1 + 0.10, 0.10, 1.02, "stone_mid", bevel=0.032)
        P.bx(b, tag + "_body", x0, x1, y0, y1, 0.98, 6.86, "limestone_mid", bevel=0.034)
        # 隅石（外前两角 + 外后角，向外凸 0.03 避免与墙身共面）
        ox0, ox1 = (x0 - 0.03, x1 + 0.03) if sx_ < 0 else (x0 - 0.03, x1 + 0.03)
        for k, (qa, qb, qc, qd) in enumerate(((x0 - 0.03, x0 + 0.34, y1 - 0.31, y1 + 0.03),
                                             (x1 - 0.31, x1 + 0.03, y1 - 0.31, y1 + 0.03),
                                             ((x0 - 0.03, x0 + 0.34) if sx_ < 0 else (x1 - 0.31, x1 + 0.03)) + (y0 - 0.03, y0 + 0.34))):
            P.bx(b, "%s_quoin_%d" % (tag, k), qa, qb, qc, qd, 1.02, 6.86, "limestone", bevel=0.022)
        # 塔腰石带
        P.bx(b, tag + "_belt", x0 - 0.05, x1 + 0.05, y0 - 0.05, y1 + 0.05, 4.86, 5.06, "limestone", bevel=0.024)
        # 箭孔（正面 2 + 外侧面 2）
        for zz in (2.72, 5.56):
            P.bx(b, "%s_slit_f_%d" % (tag, int(zz)), cx - 0.075, cx + 0.075, y1 - 0.02, y1 + 0.035, zz - 0.46, zz + 0.46, "void")
            P.bx(b, "%s_slit_f_top_%d" % (tag, int(zz)), cx - 0.19, cx + 0.19, y1 - 0.01, y1 + 0.07, zz + 0.46, zz + 0.58, "limestone")
            P.bx(b, "%s_slit_f_bot_%d" % (tag, int(zz)), cx - 0.20, cx + 0.20, y1 - 0.01, y1 + 0.08, zz - 0.58, zz - 0.46, "limestone")
            ex = x1 if sx_ > 0 else x0
            P.bx(b, "%s_slit_s_%d" % (tag, int(zz)), ex - 0.035, ex + 0.02, cy - 0.075, cy + 0.075, zz - 0.46, zz + 0.46, "void")
            P.bx(b, "%s_slit_s_top_%d" % (tag, int(zz)), ex - 0.07, ex + 0.01, cy - 0.19, cy + 0.19, zz + 0.46, zz + 0.58, "limestone")
            P.bx(b, "%s_slit_s_bot_%d" % (tag, int(zz)), ex - 0.08, ex + 0.01, cy - 0.20, cy + 0.20, zz - 0.58, zz - 0.46, "limestone")
        # 出挑垛口平台：外扩石檐 + 底托石 + 四面垛口
        px0, px1, py0, py1 = x0 - 0.16, x1 + 0.16, y0 - 0.16, y1 + 0.16
        P.bx(b, tag + "_corbel_band", px0, px1, py0, py1, 6.72, 7.02, "limestone", bevel=0.028)
        for k, (bx_, by_) in enumerate(((x0 - 0.12, y1 - 0.10), (cx - 0.10, y1 - 0.10), (x1 - 0.24, y1 - 0.10),
                                        (x0 - 0.12, y0 + 0.0), (x1 - 0.24, y0 + 0.0))):
            P.bx(b, "%s_corbel_%d" % (tag, k), bx_, bx_ + 0.20, by_, by_ + 0.28, 6.50, 6.76, "limestone_mid", bevel=0.016)
        # 平台顶面（中空暗面）与四面垛口
        P.bx(b, tag + "_floor", x0 + 0.16, x1 - 0.16, y0 + 0.16, y1 - 0.16, 7.02, 7.06, "stone_dark")
        P.battlements_y(b, tag + "_mer_f", px0, px1, py1 - 0.11, 7.02, h=0.54, merlon=0.50, gap=0.24, thick=0.22,
                        mat="limestone_mid", cap_mat="limestone", cap=True)
        P.battlements_y(b, tag + "_mer_b", px0, px1, py0 + 0.11, 7.02, h=0.54, merlon=0.50, gap=0.24, thick=0.22,
                        mat="limestone_mid", cap_mat="limestone", cap=True)
        P.battlements_x(b, tag + "_mer_o", py0, py1, px1 - 0.11 if sx_ > 0 else px0 + 0.11, 7.02, h=0.54, merlon=0.50, gap=0.24,
                        thick=0.22, mat="limestone_mid", cap_mat="limestone", cap=True)
        P.battlements_x(b, tag + "_mer_i", py0, py1, px0 + 0.11 if sx_ > 0 else px1 - 0.11, 7.02, h=0.54, merlon=0.50, gap=0.24,
                        thick=0.22, mat="limestone_mid", cap_mat="limestone", cap=True)

    # 正面双塔大垂旗（挂在塔身两箭孔之间，蓝底金边 + 金环徽，驻军识别）
    for sx_ in (-1, 1):
        cx = 3.72 * sx_
        tag = "tower_%s" % ("l" if sx_ < 0 else "r")
        P.bx(b, tag + "_banner", cx - 0.58, cx + 0.58, 3.72, 3.795, 3.14, 5.04, "team")
        P.bx(b, tag + "_banner_rod", cx - 0.68, cx + 0.68, 3.70, 3.81, 5.04, 5.14, "team_trim", bevel=0.014)
        P.bx(b, tag + "_banner_hem", cx - 0.58, cx + 0.58, 3.72, 3.80, 3.04, 3.16, "team_trim", bevel=0.012)
        b.disc(tag + "_banner_emb", (cx, 3.802, 4.10), 0.25, 0.035, 10, "team_trim")
        b.disc(tag + "_banner_emb_in", (cx, 3.81, 4.10), 0.14, 0.035, 8, "team")

    # ---- 侧墙 / 后墙 / 后角塔（围合，但低于正面塔）----
    for sx_ in (-1, 1):
        xa, xb_ = (4.12, 4.86) if sx_ > 0 else (-4.86, -4.12)
        tag = "side_%s" % ("r" if sx_ > 0 else "l")
        P.bx(b, tag + "_wall", xa, xb_, -3.50, 1.50, 0.10, ZW, "limestone_mid", bevel=0.03)
        P.bx(b, tag + "_plinth", xa - 0.07, xb_ + 0.07, -3.55, 1.35, 0.10, 0.90, "stone_mid", bevel=0.028)
        P.bx(b, tag + "_walk", xa + 0.08, xb_ - 0.02, -2.20, 1.30, ZW - 0.005, ZW + 0.03, "paving")
        P.battlements_x(b, tag + "_mer", -2.30, 1.25, xb_ - 0.10 if sx_ > 0 else xa + 0.10, ZW, h=0.52, merlon=0.54, gap=0.30,
                        thick=0.22, mat="limestone_mid", cap_mat="limestone", cap=True)
    P.bx(b, "rear_wall", -4.86, 4.86, -3.50, -2.80, 0.10, ZW, "limestone_mid", bevel=0.03)
    P.bx(b, "rear_plinth", -4.90, 4.90, -3.58, -2.70, 0.10, 0.90, "stone_mid", bevel=0.028)
    P.bx(b, "rear_walk", -4.05, 4.05, -3.20, -2.88, ZW - 0.005, ZW + 0.03, "paving")
    P.battlements_y(b, "rear_mer", -2.85, 2.85, -3.38, ZW, h=0.52, merlon=0.54, gap=0.30, thick=0.22,
                    mat="limestone_mid", cap_mat="limestone", cap=True)
    # 后角塔（1.6 方，高 6.35 + 垛口）
    for sx_ in (-1, 1):
        cx, cy = 4.12 * sx_, -2.94
        x0, x1, y0, y1 = cx - 0.82, cx + 0.82, cy - 0.82, cy + 0.82
        tag = "rtower_%s" % ("l" if sx_ < 0 else "r")
        P.bx(b, tag + "_plinth", x0 - 0.07, x1 + 0.07, y0 - 0.07, y1 + 0.07, 0.10, 0.86, "stone_mid", bevel=0.028)
        P.bx(b, tag + "_body", x0, x1, y0, y1, 0.82, 6.30, "limestone_mid", bevel=0.03)
        P.bx(b, tag + "_band", x0 - 0.08, x1 + 0.08, y0 - 0.08, y1 + 0.08, 6.05, 6.24, "limestone", bevel=0.022)
        P.bx(b, tag + "_floor", x0 + 0.14, x1 - 0.14, y0 + 0.14, y1 - 0.14, 6.22, 6.26, "stone_dark")
        P.battlements_y(b, tag + "_mer_f", x0 - 0.05, x1 + 0.05, y1 - 0.10, 6.24, h=0.48, merlon=0.46, gap=0.22,
                        thick=0.20, mat="limestone_mid", cap_mat="limestone", cap=True)
        P.battlements_y(b, tag + "_mer_b", x0 - 0.05, x1 + 0.05, y0 + 0.10, 6.24, h=0.48, merlon=0.46, gap=0.22,
                        thick=0.20, mat="limestone_mid", cap_mat="limestone", cap=True)
        P.battlements_x(b, tag + "_mer_o", y0, y1, x1 - 0.10 if sx_ > 0 else x0 + 0.10, 6.24, h=0.48, merlon=0.46, gap=0.22,
                        thick=0.20, mat="limestone_mid", cap_mat="limestone", cap=True)
        # 后塔箭孔（朝外）
        P.bx(b, tag + "_slit", cx - 0.06, cx + 0.06, y0 - 0.02, y0 + 0.04, 3.30, 4.12, "void")

    # ---- 院内地面与指挥室下层基座（退到后院，不压门顶步道）----
    P.bx(b, "court_floor", -4.10, 4.10, -2.78, 1.98, 0.10, 0.135, "earth", bevel=0.0)
    # 指挥室下层（后院中央）
    KX0, KX1, KY0, KY1 = -1.78, 1.78, -2.78, -0.55
    P.bx(b, "keep_plinth", KX0 - 0.07, KX1 + 0.07, KY0 - 0.04, KY1 + 0.07, 0.10, 0.75, "stone_mid", bevel=0.03)
    P.bx(b, "keep_lower", KX0, KX1, KY0, KY1, 0.70, ZW, "limestone_mid", bevel=0.034)
    # 隅石
    for k, (qa, qb, qc, qd) in enumerate(((KX0 - 0.03, KX0 + 0.32, KY1 - 0.29, KY1 + 0.03),
                                         (KX1 - 0.32, KX1 + 0.03, KY1 - 0.29, KY1 + 0.03))):
        P.bx(b, "keep_quoin_%d" % k, qa, qb, qc, qd, 0.75, ZW, "limestone", bevel=0.022)
    # 后门（院内一侧）：石框 + 木门 + 两级石阶 + 两扇小窗
    P.bx(b, "keep_door", -0.46, 0.46, KY1 - 0.02, KY1 + 0.07, 0.70, 2.56, "wood_mid", bevel=0.022)
    P.bx(b, "keep_door_split", -0.035, 0.035, KY1 + 0.06, KY1 + 0.10, 0.72, 2.54, "wood_dark")
    for k, zz in enumerate((0.94, 1.92)):
        P.bx(b, "keep_door_band_%d" % k, -0.48, 0.48, KY1 + 0.065, KY1 + 0.105, zz, zz + 0.10, "iron")
    P.bx(b, "keep_door_frame_l", -0.68, -0.46, KY1 - 0.02, KY1 + 0.12, 0.70, 2.76, "limestone", bevel=0.022)
    P.bx(b, "keep_door_frame_r", 0.46, 0.68, KY1 - 0.02, KY1 + 0.12, 0.70, 2.76, "limestone", bevel=0.022)
    P.bx(b, "keep_door_frame_t", -0.78, 0.78, KY1 - 0.02, KY1 + 0.14, 2.56, 2.86, "limestone", bevel=0.024)
    P.bx(b, "keep_step", -0.82, 0.82, KY1 + 0.06, KY1 + 0.52, 0.10, 0.46, "limestone", bevel=0.024)
    for k, xx in enumerate((-1.12, 1.12)):
        P.window_y(b, "keep_low_win_%d" % k, xx, KY1 + 0.01, 3.35, w=0.52, h=0.88, frame_mat="limestone",
                   glass_mat="glass", mullion=True)
    # 墙上小旗杆位（无；保持石面完整）

    # ---- 上层指挥室（退台在 z=5.0 之上，前沿 y=-0.70 距门顶步道 2.8 m）----
    UX0, UX1, UY0, UY1 = -1.56, 1.56, -2.72, -0.70
    UZ0, UZE, UZR = ZW, 7.38, 8.62
    P.bx(b, "keep_sill", UX0 - 0.10, UX1 + 0.10, UY0 - 0.10, UY1 + 0.10, UZ0, UZ0 + 0.20, "limestone", bevel=0.026)
    P.bx(b, "keep_upper", UX0, UX1, UY0, UY1, UZ0 + 0.16, UZE, "limestone_mid", bevel=0.032)
    for k, (qa, qb, qc, qd) in enumerate(((UX0 - 0.03, UX0 + 0.30, UY1 - 0.27, UY1 + 0.03),
                                         (UX1 - 0.30, UX1 + 0.03, UY1 - 0.27, UY1 + 0.03))):
        P.bx(b, "keep_up_quoin_%d" % k, qa, qb, qc, qd, UZ0 + 0.20, UZE, "limestone", bevel=0.02)
    P.bx(b, "keep_up_belt", UX0 - 0.05, UX1 + 0.05, UY0 - 0.05, UY1 + 0.05, UZE - 0.22, UZE - 0.04, "limestone", bevel=0.022)
    for k, xx in enumerate((-0.68, 0.68)):
        P.window_y(b, "keep_up_win_%d" % k, xx, UY1 + 0.01, UZ0 + 1.22, w=0.54, h=0.92, frame_mat="limestone",
                   glass_mat="glass", mullion=True)
    # 指挥室檐下蓝色驻军饰带（四面，宽 0.34，压金线）
    P.bx(b, "keep_frieze", UX0 - 0.055, UX1 + 0.055, UY0 - 0.055, UY1 + 0.055, UZE - 0.42, UZE - 0.06, "team", bevel=0.018)
    P.bx(b, "keep_frieze_trim", UX0 - 0.07, UX1 + 0.07, UY0 - 0.07, UY1 + 0.07, UZE - 0.50, UZE - 0.40, "team_trim", bevel=0.014)
    # 蓝色四坡指挥室屋顶（驻军俯视识别块）+ 金脊
    P.hip_roof(b, "keep_roof", UX0, UX1, UY0, UY1, UZE, UZR, ridge_half=0.62, axis="X", over=0.34, thick=0.18,
               mat="team", ridge_mat="team_trim", ridge=True, bevel=0.022)
    for k, xx in enumerate((-(0.62 + 0.03), (0.62 + 0.03))):
        b.disc("keep_ridge_finial_%d" % k, (xx, (UY0 + UY1) * 0.5, UZR + 0.10), 0.08, 0.16, 6, "team_trim")
    # 屋顶前坡金边压条
    P.bx(b, "keep_roof_trim_f", UX0 - 0.34, UX1 + 0.34, UY1 + 0.30, UY1 + 0.39, UZE - 0.08, UZE + 0.04, "team_trim", bevel=0.014)
    P.bx(b, "keep_roof_trim_b", UX0 - 0.34, UX1 + 0.34, UY0 - 0.39, UY0 - 0.30, UZE - 0.08, UZE + 0.04, "team_trim", bevel=0.014)

    # ---- 院内驻军物资（少量，不遮挡步道/门洞）----
    BP.build_barrel(b, "store_barrel_a", 3.18, -1.55, 0.12, h=0.95, r=0.38, segs=10, mat="wood_mid", band="iron")
    BP.build_barrel(b, "store_barrel_b", 3.12, -0.72, 0.12, h=0.95, r=0.38, segs=10, mat="wood_mid", band="iron")
    BP.build_barrel(b, "store_barrel_c", 2.56, -0.66, 0.12, h=0.86, r=0.34, segs=10, mat="wood_mid", band="iron")
    AP.build_crate(b, "store_crate_a", (3.05, 0.58, 0.70), size=(0.86, 0.78, 0.72), rot_z=-8)
    AP.build_crate(b, "store_crate_b", (2.98, 0.62, 1.24), size=(0.66, 0.62, 0.52), rot_z=12)
    AP.build_crate(b, "store_crate_c", (2.28, 1.08, 0.42), size=(0.76, 0.66, 0.58), rot_z=-24)
    # 靠墙长矛架（4 支，院内左墙）
    for k in range(4):
        yy = -2.55 + k * 0.38
        P.beam(b, "court_spear_%d" % k, (-4.02, yy, 0.12), (-3.94, yy + 0.02, 2.55), 0.05, 0.05, "wood_warm", up="Z")
        P.cbox(b, "court_spear_head_%d" % k, -3.94, yy + 0.02, 2.68, 0.12, 0.05, 0.28, "stone_light", rot=(0, 0.02, 0))
    P.bx(b, "court_spear_rail", -4.06, -3.96, -2.60, -1.38, 1.45, 1.55, "wood_dark", bevel=0.014)
    return b


# ===========================================================================
# 07 · 城镇大厅 / town_hall
# ===========================================================================

def build_town_hall():
    """城镇大厅：宽大公共门槛（三级台阶 + 敞廊柱列 + 暖窗/蓝门）为第一手势；
    挑出公告阳台（石栏 + 蓝金垂布）正对台阶；上部议事厅横跨入口；两翼后退略低
    （浅灰四坡顶）；宽整的蓝色四坡主屋顶上立短方钟亭（四面钟面金边）。"""
    b = BP.ArchBuilder("城镇大厅", "TH")

    # ---- 台基与前场 ----
    yard = [(-6.15, -3.85), (6.15, -3.85), (6.30, -3.35), (6.30, 3.72), (5.80, 4.05),
            (2.75, 4.10), (2.30, 3.66), (-2.30, 3.66), (-2.75, 4.10), (-5.80, 4.05),
            (-6.30, 3.72), (-6.30, -3.35)]
    P.ground_slab(b, "yard", yard, 0.10, 0.10, "earth")
    # 台基（+0.75 高，前缘收在台阶顶）
    P.bx(b, "podium", -5.95, 5.95, -3.65, 2.12, 0.10, 0.85, "limestone_mid", bevel=0.035)
    P.bx(b, "podium_plinth", -6.03, 6.03, -3.73, 2.14, 0.10, 0.42, "stone_mid", bevel=0.03)
    P.bx(b, "podium_edge", -6.00, 6.00, 2.02, 2.16, 0.80, 0.90, "limestone", bevel=0.022)
    # 台基前场铺石条（台阶两侧）
    for k, (xa, xb_) in enumerate(((-5.55, -2.75), (2.75, 5.55))):
        P.bx(b, "terrace_pave_%d" % k, xa, xb_, 0.20, 2.02, 0.85, 0.875, "paving", bevel=0.0)

    # ---- 宽大中央台阶（三级踏步 + 两级侧颊墙 + 端柱）----
    SW = 2.35
    steps = [(2.12, 2.50, 0.6625), (2.50, 2.88, 0.475), (2.88, 3.26, 0.2875)]
    for k, (ya, yb_, zt) in enumerate(steps):
        P.bx(b, "stair_tread_%d" % k, -SW, SW, ya, yb_ + 0.02, 0.10, zt, "limestone", bevel=0.028)
        P.bx(b, "stair_riser_shadow_%d" % k, -SW, SW, yb_ - 0.02, yb_ + 0.03, 0.10, zt - 0.05, "limestone_mid", bevel=0.0)
    # 台阶底前铺一条石带（接地收口）
    P.bx(b, "stair_apron", -2.72, 2.72, 3.24, 3.72, 0.10, 0.145, "paving", bevel=0.02)
    # 侧颊墙（随梯级降）
    for sx_ in (-1, 1):
        xa, xb_ = (SW, SW + 0.28) if sx_ > 0 else (-SW - 0.28, -SW)
        cheeks = [(1.96, 2.50, 1.02), (2.50, 2.88, 0.86), (2.88, 3.26, 0.68), (3.26, 3.68, 0.50)]
        for k, (ya, yb_, zt) in enumerate(cheeks):
            P.bx(b, "cheek_%d_%d" % (sx_ + 1, k), xa, xb_, ya, yb_, 0.10, zt, "limestone_mid", bevel=0.022)
            P.bx(b, "cheek_cap_%d_%d" % (sx_ + 1, k), xa - 0.03, xb_ + 0.03, ya - 0.02, yb_ + 0.02, zt, zt + 0.09,
                 "limestone", bevel=0.016)
        # 端柱 + 金球
        nx = sx_ * (SW + 0.14)
        P.bx(b, "newel_%d" % (sx_ + 1), nx - 0.23, nx + 0.23, 3.56, 4.02, 0.10, 1.30, "limestone", bevel=0.028)
        P.bx(b, "newel_cap_%d" % (sx_ + 1), nx - 0.29, nx + 0.29, 3.50, 4.08, 1.30, 1.43, "limestone_mid", bevel=0.022)
        b.disc("newel_finial_%d" % (sx_ + 1), (nx, 3.79, 1.55), 0.15, 0.24, 8, "team_trim")
        P.bx(b, "newel_finial_stem_%d" % (sx_ + 1), nx - 0.05, nx + 0.05, 3.74, 3.84, 1.43, 1.48, "team_trim")

    # ---- 下层主体：后部实体 + 深敞廊（柱列 / 拱券 / 暖窗 / 蓝门）----
    Z0 = 0.85
    P.bx(b, "hall_lower_rear", -2.60, 2.60, -3.25, 0.55, Z0, 4.56, "limestone_mid", bevel=0.034)
    P.bx(b, "hall_lower_plinth", -2.68, 2.68, -3.33, 0.63, Z0, 1.32, "stone_mid", bevel=0.028)
    # 敞廊顶板（同时是上层底面）与两侧壁
    P.bx(b, "loggia_soffit", -2.60, 2.60, 0.55, 2.06, 4.00, 4.56, "limestone_mid", bevel=0.03)
    for sx_ in (-1, 1):
        xa, xb_ = (2.36, 2.62) if sx_ > 0 else (-2.62, -2.36)
        P.bx(b, "loggia_side_%d" % (sx_ + 1), xa, xb_, 0.55, 2.06, Z0, 4.00, "limestone_mid", bevel=0.022)
    # 敞廊地坪
    P.bx(b, "loggia_floor", -2.42, 2.42, 0.55, 2.04, Z0, Z0 + 0.045, "paving", bevel=0.0)
    # 四根方石柱（柱础 + 柱身 + 柱头）
    for k, xx in enumerate((-2.15, -0.72, 0.72, 2.15)):
        P.bx(b, "arcade_col_%d" % k, xx - 0.25, xx + 0.25, 1.55, 2.05, Z0 + 0.04, 3.52, "limestone", bevel=0.03)
        P.bx(b, "arcade_base_%d" % k, xx - 0.33, xx + 0.33, 1.50, 2.10, Z0, Z0 + 0.22, "limestone_mid", bevel=0.024)
        P.bx(b, "arcade_cap_%d" % k, xx - 0.34, xx + 0.34, 1.48, 2.12, 3.52, 3.72, "limestone_mid", bevel=0.026)
    # 三跨拱券环（柱间，正立面）+ 拱心石
    for k, (xa, xb_) in enumerate(((-1.90, -0.97), (-0.47, 0.47), (0.97, 1.90))):
        P.arch_ring_y(b, "arcade_arch_%d" % k, (xa + xb_) * 0.5, xb_ - xa, 3.72, 0.28, 0.165, 2.02, 2.13,
                      "limestone", n=3, bevel=0.012)
        P.bx(b, "arcade_key_%d" % k, (xa + xb_) * 0.5 - 0.10, (xa + xb_) * 0.5 + 0.10, 1.99, 2.16, 3.92, 4.16,
             "limestone_mid", bevel=0.018)
    # 敞廊内：后墙中央蓝漆双门（深色门洞 + 石套）
    P.bx(b, "civic_door_void", -0.86, 0.86, 0.50, 0.57, Z0 + 0.04, 3.30, "void")
    for k, (xa, xb_) in enumerate(((-0.80, -0.035), (0.035, 0.80))):
        P.bx(b, "civic_door_%d" % k, xa, xb_, 0.455, 0.545, Z0 + 0.06, 3.24, "team", bevel=0.016)
        for zz in (1.48, 2.72 if False else 2.64):
            P.bx(b, "civic_door_band_%d_%d" % (k, int(zz * 10)), xa - 0.01, xb_ + 0.01, 0.44, 0.56, zz, zz + 0.12,
                 "team_trim", bevel=0.01)
        b.disc("civic_door_ring_%d" % k, (0.20 * (1 if k else -1), 0.44, 2.02), 0.085, 0.035, 8, "team_trim")
    P.bx(b, "civic_door_jamb_l", -1.06, -0.84, 0.50, 0.63, Z0 + 0.04, 3.46, "limestone", bevel=0.022)
    P.bx(b, "civic_door_jamb_r", 0.84, 1.06, 0.50, 0.63, Z0 + 0.04, 3.46, "limestone", bevel=0.022)
    P.bx(b, "civic_door_lintel", -1.18, 1.18, 0.50, 0.67, 3.28, 3.54, "limestone", bevel=0.024)
    P.bx(b, "civic_door_key", -0.13, 0.13, 0.48, 0.70, 3.36, 3.60, "stone_light", bevel=0.018)
    # 敞廊内两侧高暖窗（深窗洞 + 暖玻璃 + 石框）
    for sx_ in (-1, 1):
        xx = sx_ * 1.58
        P.window_y(b, "loggia_win_%d" % (sx_ + 1), xx, 0.562, 2.28, w=0.66, h=1.36, frame_mat="limestone_mid",
                   glass_mat="glass_amber", mullion=True)
        P.bx(b, "loggia_win_lamp_%d" % (sx_ + 1), xx - 0.20, xx + 0.20, 0.54, 0.60, 2.84, 3.02, "glow")
    # 敞廊柱间挂一盏铁灯（暖光，不抢门）
    P.bx(b, "arcade_lamp_arm", -0.07, 0.07, 1.68, 2.02, 3.60, 3.68, "iron")
    P.bx(b, "arcade_lamp", -0.13, 0.13, 1.76, 2.02, 3.32, 3.62, "glow")
    P.bx(b, "arcade_lamp_cap", -0.17, 0.17, 1.72, 2.06, 3.62, 3.72, "iron", bevel=0.012)

    # ---- 上部议事厅（横跨入口，正面在 y=2.06）----
    UZ0, UZE = 4.56, 7.88
    P.bx(b, "hall_upper", -2.60, 2.60, -3.25, 2.06, UZ0, UZE, "limestone_mid", bevel=0.034)
    # 转角隅石 + 壁柱（正面 4 根，浅色）
    for sx_ in (-1, 1):
        xa, xb_ = (2.60 - 0.36, 2.60) if sx_ < 0 else (-2.60, -2.60 + 0.36)
        P.bx(b, "upper_corner_%d" % (sx_ + 1), xa - 0.02 * (-sx_), xb_ + 0.02 * sx_ if False else xb_, 2.06 - 0.02, 2.12,
             UZ0 + 0.02, UZE - 0.02, "limestone", bevel=0.02)
    for k, xx in enumerate((-1.10, 1.10)):
        P.bx(b, "upper_pilaster_%d" % k, xx - 0.17, xx + 0.17, 2.04, 2.16, UZ0, 7.58, "limestone", bevel=0.024)
    # 阳台门（蓝漆，正对台阶）+ 石套 + 暖色气窗
    P.bx(b, "balcony_door_l", -0.55, -0.03, 2.06, 2.14, 4.70, 6.56, "team", bevel=0.014)
    P.bx(b, "balcony_door_r", 0.03, 0.55, 2.06, 2.14, 4.70, 6.56, "team", bevel=0.014)
    P.bx(b, "balcony_door_seam", -0.035, 0.035, 2.06, 2.16, 4.70, 6.56, "team_trim")
    P.bx(b, "balcony_door_frame_l", -0.74, -0.55, 2.04, 2.19, 4.70, 6.70, "limestone", bevel=0.022)
    P.bx(b, "balcony_door_frame_r", 0.55, 0.74, 2.04, 2.19, 4.70, 6.70, "limestone", bevel=0.022)
    P.bx(b, "balcony_door_lintel", -0.88, 0.88, 2.04, 2.21, 6.56, 6.82, "limestone", bevel=0.024)
    P.bx(b, "balcony_door_transom", -0.55, 0.55, 2.10, 2.16, 6.84, 7.14, "glass_amber")
    for k, xx in enumerate((-0.24, 0.24)):
        P.bx(b, "balcony_transom_bar_%d" % k, xx - 0.035, xx + 0.035, 2.15, 2.20, 6.84, 7.14, "limestone_mid")
    # 两侧高拱窗（暖色玻璃 + 石框 + 拱心石）
    for sx_ in (-1, 1):
        xx = sx_ * 1.80
        P.window_y(b, "upper_win_%d" % (sx_ + 1), xx, 2.07, 6.18, w=0.82, h=1.72, frame_mat="limestone",
                   glass_mat="glass_amber", mullion=True)
        P.arch_ring_y(b, "upper_win_arch_%d" % (sx_ + 1), xx, 0.82, 7.04, 0.26, 0.17, 2.04, 2.17, "limestone", n=3, bevel=0.012)
        P.bx(b, "upper_win_key_%d" % (sx_ + 1), xx - 0.09, xx + 0.09, 2.02, 2.20, 7.20, 7.40, "limestone_mid", bevel=0.016)
    # 檐口（通长挑出）
    P.bx(b, "hall_cornice", -2.76, 2.76, 1.94, 2.24, 7.56, 7.88, "limestone", bevel=0.028)
    P.bx(b, "hall_string", -2.68, 2.68, 2.02, 2.16, 4.92, 5.14, "limestone", bevel=0.022)

    # ---- 挑出公告阳台（正对台阶：石板 + 牛腿 + 石栏 + 蓝金垂布）----
    BZ0, BZ1 = 4.52, 4.72
    P.bx(b, "balcony_slab", -1.52, 1.52, 2.04, 3.20, BZ0, BZ1, "limestone", bevel=0.028)
    for k, xx in enumerate((-1.16, 0.0, 1.16)):
        P.bx(b, "balcony_corbel_a_%d" % k, xx - 0.20, xx + 0.20, 2.04, 2.74, 4.14, 4.52, "limestone_mid", bevel=0.024)
        P.bx(b, "balcony_corbel_b_%d" % k, xx - 0.16, xx + 0.16, 2.04, 2.50, 3.72, 4.16, "limestone_mid", bevel=0.022)
    # 石栏板（正面 + 两侧），立柱 + 压顶
    P.bx(b, "balcony_rail_f", -1.42, 1.42, 3.04, 3.16, BZ1, BZ1 + 0.62, "limestone", bevel=0.02)
    P.bx(b, "balcony_rail_f_cap", -1.50, 1.50, 2.98, 3.22, BZ1 + 0.62, BZ1 + 0.74, "limestone_mid", bevel=0.022)
    for sx_ in (-1, 1):
        xa, xb_ = (1.36, 1.48) if sx_ > 0 else (-1.48, -1.36)
        P.bx(b, "balcony_rail_s_%d" % (sx_ + 1), xa, xb_, 2.08, 3.06, BZ1, BZ1 + 0.62, "limestone", bevel=0.02)
        P.bx(b, "balcony_rail_s_cap_%d" % (sx_ + 1), xa - 0.06, xb_ + 0.06, 2.04, 3.08, BZ1 + 0.62, BZ1 + 0.74,
             "limestone_mid", bevel=0.022)
        px_ = sx_ * 1.42
        P.bx(b, "balcony_post_%d" % (sx_ + 1), px_ - 0.15, px_ + 0.15, 3.03, 3.33, BZ1, BZ1 + 0.94, "limestone", bevel=0.024)
        P.bx(b, "balcony_post_cap_%d" % (sx_ + 1), px_ - 0.20, px_ + 0.20, 2.98, 3.38, BZ1 + 0.94, BZ1 + 1.06,
             "limestone_mid", bevel=0.022)
    # 蓝金垂布（搭在正面石栏上，向台外垂下；中间金环徽）
    CL0, CL1 = -1.24, 1.24
    P.bx(b, "balcony_cloth_front", CL0, CL1, 3.16, 3.225, BZ1 - 0.50, BZ1 + 0.70, "team")
    P.bx(b, "balcony_cloth_fold", CL0 - 0.04, CL1 + 0.04, 2.90, 3.24, BZ1 + 0.68, BZ1 + 0.76, "team")
    P.bx(b, "balcony_cloth_hem", CL0 - 0.02, CL1 + 0.02, 3.155, 3.235, BZ1 - 0.62, BZ1 - 0.48, "team_trim")
    P.bx(b, "balcony_cloth_fold_trim", CL0 - 0.06, CL1 + 0.06, 2.88, 3.25, BZ1 + 0.74, BZ1 + 0.80, "team_trim")
    for k, xx in enumerate((-0.74, 0.0, 0.74)):
        P.bx(b, "balcony_cloth_fold_stripe_%d" % k, xx - 0.035, xx + 0.035, 2.86, 3.255, BZ1 + 0.755, BZ1 + 0.815, "team_trim")
    P.bx(b, "balcony_cloth_stripe_c", -0.04, 0.04, 3.225, 3.245, BZ1 - 0.34, BZ1 + 0.66, "team_trim")
    b.disc("balcony_cloth_emb", (0.0, 3.23, BZ1 + 0.12), 0.24, 0.035, 10, "team_trim")
    b.disc("balcony_cloth_emb_in", (0.0, 3.24, BZ1 + 0.12), 0.14, 0.035, 8, "team")

    # ---- 两翼（后退、略低、浅灰四坡顶，框住到场轴线）----
    WY1 = 0.10
    for sx_ in (-1, 1):
        x0, x1 = (2.72, 5.78) if sx_ > 0 else (-5.78, -2.72)
        cxw = (x0 + x1) * 0.5
        tag = "wing_r" if sx_ > 0 else "wing_l"
        P.bx(b, tag + "_body", x0, x1, -3.55, WY1, Z0, 5.30, "limestone_mid", bevel=0.034)
        P.bx(b, tag + "_plinth", x0 - 0.07, x1 + 0.07, -3.62, WY1 + 0.07, Z0, 1.30, "stone_mid", bevel=0.028)
        P.bx(b, tag + "_string", x0 - 0.05, x1 + 0.05, WY1 - 0.04, WY1 + 0.10, 3.22, 3.42, "limestone", bevel=0.022)
        P.bx(b, tag + "_cornice", x0 - 0.08, x1 + 0.08, WY1 - 0.08, WY1 + 0.14, 5.02, 5.32, "limestone", bevel=0.026)
        # 正面隅石（两端，向外凸 0.03）
        for k, (qa, qb, qc, qd) in enumerate(((x0 - 0.03, x0 + 0.32, WY1 - 0.29, WY1 + 0.03),
                                             (x1 - 0.32, x1 + 0.03, WY1 - 0.29, WY1 + 0.03))):
            P.bx(b, "%s_quoin_%d" % (tag, k), qa, qb, qc, qd, Z0 + 0.02, 5.22, "limestone", bevel=0.02)
        # 正面四窗（下层两扇高窗 + 上层两扇，暖色玻璃）
        for k, dx in enumerate((-0.80, 0.80)):
            xx = cxw + dx
            P.window_y(b, "%s_win_low_%d" % (tag, k), xx, WY1 + 0.01, 2.18, w=0.84, h=1.28, frame_mat="limestone",
                       glass_mat="glass_amber", mullion=True)
            P.window_y(b, "%s_win_up_%d" % (tag, k), xx, WY1 + 0.01, 4.12, w=0.80, h=1.06, frame_mat="limestone",
                       glass_mat="glass_amber", mullion=True)
        # 浅灰四坡屋顶
        P.hip_roof(b, tag + "_roof", x0, x1, -3.55, WY1, 5.28, 6.82, ridge_half=0.68, axis="X", over=0.36, thick=0.18,
                   mat="roof_pale", ridge_mat="roof_edge", ridge=True, bevel=0.022)
        # 每翼一幅窄幅蓝旗（靠台阶一侧，不挡窗）
        bx_ = (x1 - 0.38) if sx_ > 0 else (x0 + 0.38)
        P.bx(b, "%s_banner" % tag, bx_ - 0.23, bx_ + 0.23, WY1 + 0.02, WY1 + 0.085, 1.42, 3.22, "team")
        P.bx(b, "%s_banner_top" % tag, bx_ - 0.27, bx_ + 0.27, WY1 + 0.01, WY1 + 0.10, 3.22, 3.34, "team_trim")
        P.bx(b, "%s_banner_bot" % tag, bx_ - 0.27, bx_ + 0.27, WY1 + 0.01, WY1 + 0.10, 1.30, 1.42, "team_trim")
        b.disc("%s_banner_emb" % tag, (bx_, WY1 + 0.095, 2.32), 0.13, 0.03, 10, "team_trim")
        b.disc("%s_banner_emb_in" % tag, (bx_, WY1 + 0.102, 2.32), 0.075, 0.03, 8, "team")

    # ---- 公告栏（右翼正面，木框 + 三张告示 + 蓝漆小檐）----
    NBX = 4.18
    P.bx(b, "notice_back", NBX - 0.62, NBX + 0.62, WY1 + 0.01, WY1 + 0.10, 1.42, 2.72, "wood_dark", bevel=0.022)
    P.bx(b, "notice_board", NBX - 0.52, NBX + 0.52, WY1 + 0.095, WY1 + 0.125, 1.54, 2.60, "wood_warm", bevel=0.014)
    for k, (dx, dz, w, h, rz) in enumerate(((-0.28, 2.20, 0.30, 0.40, 0.03), (0.04, 2.02, 0.34, 0.44, -0.02),
                                            (0.31, 2.28, 0.26, 0.34, 0.05))):
        P.cbox(b, "notice_sheet_%d" % k, NBX + dx, WY1 + 0.132, dz, w, 0.018, h, "canvas", rot=(0, rz, 0))
        b.flat_disc("notice_pin_%d" % k, (NBX + dx, WY1 + 0.145, dz + h * 0.5 - 0.05), 0.028, 0.014, 6, "iron")
    P.bx(b, "notice_roof", NBX - 0.74, NBX + 0.74, WY1 + 0.02, WY1 + 0.30, 2.76, 2.88, "team", bevel=0.016)
    P.bx(b, "notice_roof_trim", NBX - 0.76, NBX + 0.76, WY1 + 0.28, WY1 + 0.33, 2.72, 2.80, "team_trim")

    # ---- 宽整蓝色四坡主屋顶 + 金脊 / 戗脊 + 浅色瓦缝 ----
    RX0, RX1, RY0, RY1 = -2.60, 2.60, -3.25, 2.06
    ZE, ZR, RH = 7.86, 10.06, 1.05
    P.hip_roof(b, "main_roof", RX0, RX1, RY0, RY1, ZE, ZR, ridge_half=RH, axis="X", over=0.44, thick=0.20,
               mat="team", ridge_mat="team_trim", ridge=True, bevel=0.024)
    RYC = (RY0 + RY1) * 0.5
    # 四条戗脊金线
    for k, (sx_, sy_) in enumerate(((1, 1), (-1, 1), (1, -1), (-1, -1))):
        ex = (RX1 + 0.44) if sx_ > 0 else (RX0 - 0.44)
        ey = (RY1 + 0.44) if sy_ > 0 else (RY0 - 0.44)
        P.beam(b, "main_roof_hip_%d" % k, (ex, ey, ZE + 0.02), (sx_ * RH, RYC, ZR + 0.02), 0.14, 0.075, "team_trim", up="Z")
    # 前后坡浅色瓦缝（脊段内 3 道，避开戗脊）
    for k, xx in enumerate((-0.62, 0.0, 0.62)):
        P.beam(b, "main_roof_seam_f_%d" % k, (xx, RYC + 0.03, ZR + 0.035), (xx, RY1 + 0.42, ZE + 0.035),
               0.075, 0.045, "roof_pale", up="Z")
        P.beam(b, "main_roof_seam_b_%d" % k, (xx, RYC - 0.03, ZR + 0.035), (xx, RY0 - 0.42, ZE + 0.035),
               0.075, 0.045, "roof_pale", up="Z")

    # ---- 屋面中央短方钟亭（四面钟面 + 金边 + 石檐 + 低四坡顶 + 金顶）----
    CY = RYC
    P.bx(b, "clock_base", -1.02, 1.02, CY - 1.02, CY + 1.02, 9.72, 10.02, "limestone_mid", bevel=0.028)
    P.bx(b, "clock_drum", -0.86, 0.86, CY - 0.86, CY + 0.86, 10.00, 11.04, "limestone", bevel=0.032)
    P.bx(b, "clock_cornice", -1.02, 1.02, CY - 1.02, CY + 1.02, 11.00, 11.16, "limestone_mid", bevel=0.026)
    # 四面钟：铁环 + 象牙钟面 + 刻度 + 指针
    CZ = 10.52
    for fi, (nx, ny, yaw) in enumerate(((0, 1, 0), (0, -1, 180), (1, 0, -90), (-1, 0, 90))):
        def OFF(d):
            return (nx * d, CY + ny * d, CZ)
        b.disc("clock_rim_%d" % fi, OFF(0.885), 0.74, 0.11, 16, "team_trim" if False else "iron", yaw=yaw)
        b.disc("clock_face_%d" % fi, OFF(0.905), 0.60, 0.09, 16, "canvas", yaw=yaw)
        b.disc("clock_boss_%d" % fi, OFF(0.965), 0.075, 0.06, 8, "iron", yaw=yaw)
        # 四刻度（12/3/6/9）
        rx_, ry_ = math.cos(math.radians(yaw)), -math.sin(math.radians(yaw))
        for ti in range(4):
            a = ti * math.pi * 0.5
            ux, uz = math.sin(a), math.cos(a)
            cx_ = nx * 0.958
            cy_ = CY + ny * 0.958
            P.cbox(b, "clock_tick_%d_%d" % (fi, ti), nx * 0.958 + rx_ * ux * 0.49, CY + ny * 0.958 + ry_ * ux * 0.49, CZ + uz * 0.49,
                   0.055, 0.055, 0.12, "iron")
        # 指针：时针指 10 点（300°），分针指 2 点（60°）
        for hi, (ang, ln) in enumerate(((300.0, 0.34), (60.0, 0.48))):
            a = math.radians(ang)
            ux, uz = math.sin(a), math.cos(a)
            bx_ = nx * 0.955 + rx_ * ux * (ln * 0.5)
            by_ = CY + ny * 0.955 + ry_ * ux * (ln * 0.5)
            P.beam(b, "clock_hand_%d_%d" % (fi, hi), (nx * 0.955, CY + ny * 0.955, CZ),
                   (nx * 0.955 + rx_ * ux * ln, CY + ny * 0.955 + ry_ * ux * ln, CZ + uz * ln),
                   0.065 if hi else 0.08, 0.03, "iron", up="X")
    # 低四坡石瓦顶 + 金顶
    AZ = 11.88
    ex0, ex1, ey0, ey1, ez = -1.06, 1.06, CY - 1.06, CY + 1.06, 11.14
    for k, pts in enumerate((((ex0, ey1, ez), (ex1, ey1, ez), (0.0, CY, AZ)),
                             ((ex1, ey1, ez), (ex1, ey0, ez), (0.0, CY, AZ)),
                             ((ex1, ey0, ez), (ex0, ey0, ez), (0.0, CY, AZ)),
                             ((ex0, ey0, ez), (ex0, ey1, ez), (0.0, CY, AZ)))):
        P.slab(b, "clock_roof_%d" % k, list(pts), 0.13, "roof", bevel=0.018)
    for k, (sx_, sy_) in enumerate(((1, 1), (-1, 1), (1, -1), (-1, -1))):
        P.beam(b, "clock_roof_hip_%d" % k, (ex1 if sx_ > 0 else ex0, CY + sy_ * 1.06, ez + 0.02), (0.0, CY, AZ + 0.02),
               0.09, 0.06, "team_trim", up="Z")
    P.bx(b, "clock_roof_collar", -1.09, 1.09, CY - 1.09, CY + 1.09, 11.08, 11.16, "limestone_mid", bevel=0.018)
    b.disc("clock_finial_disc", (0.0, CY, AZ + 0.13), 0.13, 0.22, 8, "team_trim")
    P.bx(b, "clock_finial_rod", -0.035, 0.035, CY - 0.035, CY + 0.035, AZ + 0.18, AZ + 0.44, "team_trim")

    # 上层次厅两侧墙高窗（朝 ±X，补足图标 3/4 视角的侧墙面）
    for sx_ in (-1, 1):
        xf = 2.60 if sx_ > 0 else -2.60
        for k, yy in enumerate((0.55, -1.05)):
            P.window_x(b, "upper_side_win_%d_%d" % (sx_ + 1, k), xf, yy, 6.32, 0.72, 1.16, side=sx_,
                       frame_mat="limestone", glass_mat="glass_amber", mullion=True)
        P.bx(b, "upper_side_pilaster_%d" % (sx_ + 1), 2.58 if sx_ > 0 else -2.72, 2.74 if sx_ > 0 else -2.58,
             -0.28, 0.02, UZ0, 7.58, "limestone", bevel=0.024)
    # 石阶中轴蓝金仪式地毯（自平台铺到梯脚，与门/阳台/钟成一条轴线）
    P.bx(b, "runner_landing", -0.54, 0.54, 2.06, 2.52, 0.878, 0.895, "team")
    for k, (ya, yb_, zt) in enumerate(steps):
        P.bx(b, "runner_step_%d" % k, -0.54, 0.54, ya, yb_ + 0.02, zt + 0.004, zt + 0.022, "team")
        for sx_ in (-1, 1):
            xa = 0.48 if sx_ > 0 else -0.56
            P.bx(b, "runner_step_trim_%d_%d" % (k, sx_ + 1), xa, xa + 0.065, ya, yb_ + 0.02, zt + 0.006, zt + 0.028, "team_trim")
    for sx_ in (-1, 1):
        xa = 0.48 if sx_ > 0 else -0.56
        P.bx(b, "runner_landing_trim_%d" % (sx_ + 1), xa, xa + 0.065, 2.06, 2.52, 0.879, 0.90, "team_trim")
    # ---- 台基上的小件：左侧石凳 / 右侧 Amphora 式石瓮（低矮，不挡门）----
    for k, xx in enumerate((-4.65, 4.65)):
        P.bx(b, "urn_base_%d" % k, xx - 0.26, xx + 0.26, 1.36, 1.88, 0.85, 1.08, "limestone_mid", bevel=0.024)
        b.lathe("urn_body_%d" % k, [(0.20, 1.08, xx, 1.62), (0.30, 1.32, xx, 1.62), (0.26, 1.58, xx, 1.62),
                                    (0.16, 1.72, xx, 1.62), (0.22, 1.80, xx, 1.62)], 8, "limestone", phase=0.39)
    return b


# ===========================================================================
# 入口
# ===========================================================================

BUILDERS = {
    "哨塔": build_watchtower,
    "伐木场": build_lumber_mill,
    "农场": build_farm,
    "铁匠铺": build_blacksmith,
    "兵营": build_barracks,
    "驻军堡": build_garrison_fort,
    "城镇大厅": build_town_hall,
}

ALLOWED = ["哨塔", "伐木场", "农场", "铁匠铺", "城镇大厅", "驻军堡", "兵营"]
FORBIDDEN = ("初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部")
# 旧艺术库名 → 现行唯一名（显式映射，避免再生第二份活动资产）
LEGACY_ALIASES = {"城镇大厅二本": "驻军堡"}


def _parse_args():
    argv = sys.argv
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    asset = "all"
    i = 0
    while i < len(args):
        if args[i] == "--asset" and i + 1 < len(args):
            asset = args[i + 1]
            i += 2
        elif args[i].startswith("--asset="):
            asset = args[i].split("=", 1)[1]
            i += 1
        else:
            i += 1
    names = []
    for token in asset.replace(",", " ").split():
        if token in LEGACY_ALIASES:
            print("[ART05] legacy alias %s -> %s" % (token, LEGACY_ALIASES[token]), flush=True)
            token = LEGACY_ALIASES[token]
        if token == "all":
            names += ALLOWED
        elif token in FORBIDDEN:
            raise SystemExit("ART_05 工作集不含：%s（明确排除）" % token)
        elif token in ALLOWED:
            names.append(token)
        else:
            raise SystemExit("未知资产：%s（ART_05 可选：%s / all）" % (token, " / ".join(ALLOWED)))
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def main():
    names = _parse_args()
    missing = [n for n in names if n not in BUILDERS]
    if missing:
        raise SystemExit("尚未接入生成器：%s" % ", ".join(missing))
    QC_DIR.mkdir(parents=True, exist_ok=True)
    print("[ART05] ROOT = %s" % ROOT, flush=True)
    for cn in names:
        t0 = time.time()
        clear_scene()
        b = BUILDERS[cn]()
        b.finalize()
        out_glb = ROOT / "建筑" / "联盟" / cn / (cn + ".glb")
        atlas_dir = ATLAS_DIR / cn
        stats, packed = b.export(str(out_glb), str(atlas_dir), extra_prefix=cn)
        stats["asset"] = cn
        stats["revision"] = "ART_05"
        stats["tri_policy"] = "informational (no building triangle cap; actual count recorded)"
        stats["single_definitive_output"] = True
        stats["elapsed_s"] = round(time.time() - t0, 2)
        meta = QC_DIR / ("gen_%s.json" % cn)
        meta.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        st = stats.get("stage", {})
        print("[ART05] EXPORT %s -> %s  tris=%d  size=%s  min_z=%.4f  team=%.1f%% (team %.1f + trim %.1f)  "
              "lowpoly=%s  bevel_parts=%s  subdiv=%s"
              % (cn, out_glb.relative_to(ROOT), stats["tris"], stats["size"], stats["min_z"],
                 stats["team_pct"], stats["team_only_pct"], stats["trim_pct"],
                 st.get("lowpoly_tris"), st.get("bevel_parts"), st.get("subdivision_level")), flush=True)
    print("[ART05] DONE %s" % ",".join(names), flush=True)


if __name__ == "__main__":
    main()
