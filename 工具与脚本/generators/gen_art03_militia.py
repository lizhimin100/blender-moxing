# -*- coding: utf-8 -*-
"""gen_art03_militia.py —— 民兵营（ART_03 重制）：主脊指挥帐 + 三角睡帐 + 钟形帐 + 飞布棚。"""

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
import gen_art03 as G  # noqa: E402
from gen_art03 import ground_poly, ground_disc, axle_disc, sag_rope  # noqa: E402

D = math.radians
TAU = math.tau


def _tuft(b, name, x, y, z, s=1.0, mat="moss"):
    """低模草簇：4 片细长四面体草叶（每片 4 个三角面，接地有体积）。"""
    blades = [(-0.16, 0.02, 0.26, 10), (0.10, 0.10, 0.34, -18), (0.20, -0.08, 0.22, 32), (-0.06, -0.16, 0.20, -28)]
    for i, (dx, dy, h, lean) in enumerate(blades):
        bx, by = x + dx * s, y + dy * s
        w = 0.045 * s
        ang = D(lean)
        tx, ty = math.cos(ang) * w, math.sin(ang) * w
        px, py = -math.sin(ang) * w, math.cos(ang) * w
        apex = (bx + math.sin(ang) * h * s * 0.42, by + math.sin(ang) * h * s * 0.20, z + h * s)
        verts = [(bx + tx, by + ty, z), (bx - tx, by - ty, z), (bx + px, by + py, z), apex]
        faces = [(0, 1, 3), (1, 2, 3), (2, 0, 3), (0, 2, 1)]
        AP.mesh(b, "%s_%d" % (name, i), verts, faces, mat, recalc=True)


def _stone(b, name, pos, r=0.14, mat="stone_mid", rot=0.0, h=None):
    x, y, z = pos
    hh = h if h is not None else r * 0.75
    AP.lcylinder(b, name, (x, y, z + hh * 0.5), r, hh, mat, axis="Z", segs=5, phase=rot)


def _camp_handcart(b, name, cx, cy, base_z, yaw_deg=0.0):
    return AP.build_handcart(b, name, cx, cy, base_z, yaw_deg=yaw_deg, loaded=True)


def build_militia_camp():
    b = BP.ArchBuilder("民兵营", "MC")
    TOP = BP.build_grounded_courtyard(
        b, -7.20, 7.20, -6.00, 6.00, top=0.22, thick=0.22, earth_inset=0.26,
        earth_top=0.06, curb=0.15, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # =====================================================================
    # A. 地面：踩实营地土面 + 火塘沙圈 + 入口土径 + 帐前草垫 + 边角青苔
    # =====================================================================
    ground_poly(b, "camp_trampled", [
        (-6.00, -1.10), (-5.90, -3.85), (-4.55, -5.15), (-1.05, -5.25), (0.70, -4.55), (2.55, -3.40),
        (4.10, -2.15), (5.25, -0.80), (5.85, 0.85), (5.90, 2.80), (5.10, 4.05), (3.78, 4.45),
        (2.62, 3.74), (1.38, 3.86), (0.15, 4.48), (-1.52, 4.02), (-3.02, 4.30), (-4.62, 4.10),
        (-5.78, 2.85), (-6.06, 1.22)], TOP + 0.011, "earth_dark")
    # 火塘周围沙土圈
    fire_x, fire_y = 0.72, 1.42
    pts = []
    for k in range(12):
        a = TAU * k / 12 + 0.18
        rr = 1.42 + 0.26 * math.sin(k * 2.1) + 0.10 * math.cos(k * 1.3)
        pts.append((fire_x + rr * math.cos(a), fire_y + rr * math.sin(a) * 0.90))
    ground_poly(b, "fire_sand", pts, TOP + 0.018, "sand")
    # 入口土径：前缘 → 火塘外侧 → 主帐门
    ground_poly(b, "entry_path", [(1.22, 5.96), (2.42, 5.96), (2.10, 4.76), (1.46, 4.72), (0.92, 4.02),
                                  (0.36, 3.92), (0.55, 4.62), (1.02, 5.24)], TOP + 0.017, "earth")
    ground_poly(b, "door_path", [(-1.42, 2.86), (-0.42, 2.94), (0.16, 2.92), (0.38, 2.20), (0.05, 1.70),
                                 (-0.72, 1.68), (-1.10, 2.10), (-1.62, 2.14)], TOP + 0.016, "earth")
    # 主帐门口草垫 / 踩软的地面
    ground_poly(b, "pav_door_straw", [(-1.95, 0.26), (-0.22, 0.32), (0.08, 0.92), (-0.35, 1.24),
                                      (-1.48, 1.06), (-2.08, 0.70)], TOP + 0.021, "straw")
    # 三角帐前草垫（随帐 yaw=-33°）
    Mw = Matrix.Translation((4.52, 1.12, 0.0)) @ Matrix.Rotation(D(-33.0), 4, "Z")
    for k, (lx, ly, lw, ld, rz) in enumerate(((0.0, 1.68, 1.20, 0.64, 0), (0.18, 2.16, 0.86, 0.42, 10))):
        pts_w = [Mw @ Vector((lx + sx * lw * 0.5, ly + sy * ld * 0.5, 0.0)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        # 小角度扭转的草垫四边形（贴地）
        ground_poly(b, "wedge_straw_%d" % k, [(p.x, p.y) for p in pts_w], TOP + 0.020 + k * 0.002, "straw")
    # 钟形帐前草垫
    Mb = Matrix.Translation((-4.62, -2.12, 0.0)) @ Matrix.Rotation(D(-10.0), 4, "Z")
    pts_b = [Mb @ Vector((sx, 0.25 + sy, 0.0)) for sx, sy in ((-0.92, 0.0), (0.92, 0.0), (0.62, 0.72), (-0.62, 0.72))]
    ground_poly(b, "bell_straw", [(p.x + sx * 0.20, p.y + 1.34) for p, (sx, _) in zip(pts_b, ((-1, 0), (1, 0), (1, 0), (-1, 0)))],
                TOP + 0.021, "straw")
    # 飞布棚下 / 车旁的碎草与泥地
    ground_poly(b, "fly_floor", [(-6.10, 1.15), (-5.42, 0.92), (-3.40, 0.54), (-2.22, 0.62), (-2.42, 1.62),
                                 (-3.12, 1.92), (-4.42, 1.88), (-5.72, 1.92), (-6.22, 1.72)], TOP + 0.016, "earth")
    ground_poly(b, "fly_straw", [(-5.65, 1.82), (-4.55, 1.48), (-3.52, 1.52), (-3.28, 2.42), (-4.05, 3.36),
                                 (-5.02, 3.62), (-5.85, 3.02)], TOP + 0.022, "straw")
    # 边角青苔 / 草皮（不规则，只做外缘）
    for k, poly in enumerate((
            [(-7.06, 4.58), (-6.62, 4.78), (-6.38, 5.30), (-6.78, 5.56), (-7.08, 5.34)],
            [(-7.02, -3.72), (-6.70, -4.02), (-6.76, -4.62), (-7.04, -4.54)],
            [(2.72, 5.48), (3.58, 5.32), (4.48, 5.44), (4.14, 5.70), (3.00, 5.72)],
            [(5.78, -3.10), (6.22, -3.48), (6.64, -2.96), (6.42, -2.28), (6.02, -2.34)],
            [(3.42, -5.24), (4.22, -5.16), (4.50, -4.66), (3.68, -4.84)],
            [(-1.16, -5.46), (-0.42, -5.36), (-0.22, -5.02), (-0.92, -5.10)],
            [(-5.06, 5.20), (-4.60, 5.04), (-4.34, 5.38), (-4.84, 5.52)],
    )):
        ground_poly(b, "moss_%d" % k, poly, TOP + 0.013, "moss_dark")

    # =====================================================================
    # B. 四座布面庇护所：主脊指挥帐 / 右后钟形帐 / 左前三角帐 / 右前单坡飞布棚
    # =====================================================================
    AP.build_ridge_pavilion(b, "pav", -1.05, -2.40, 4.40, 4.20, 1.95, 3.85, TOP, yaw_deg=-6.0,
                            overhang=0.30, ridge_sag=0.24, sag=0.165, wave=0.034, pole_ext=0.62,
                            door_w=1.72, ridge_stripe=True, skirt_h=0.30)
    AP.build_bell_tent(b, "bell", -4.62, -2.12, 1.34, 1.00, 1.70, TOP, yaw_deg=-10.0, sides=10,
                       sag=0.082)
    AP.build_wedge_tent(b, "wedge", 4.52, 1.12, 2.50, 2.85, 2.18, TOP, yaw_deg=-33.0, eave_h=0.09,
                        sag=0.095, ridge_sag=0.115, wave=0.023, door_w=1.06)
    fly = AP.build_fly_shelter(b, "fly", -4.25, 2.62, 3.15, 2.35, 2.22, 1.72, TOP, yaw_deg=-22.0,
                               overhang=0.28, sag=0.105, wave=0.026)

    # =====================================================================
    # C. 飞布棚下的军需：双轮板车 + 木箱 + 麻袋 + 木桶 + 暖灯
    # =====================================================================
    _camp_handcart(b, "cart", -4.70, 2.55, TOP, yaw_deg=-22.0)
    # 板车左后侧的板条箱堆（一底一叠，略转）
    AP.build_crate(b, "crate_a", (-5.56, 2.14, TOP + 0.28), size=(0.70, 0.60, 0.56), rot_z=8, M=None)
    AP.build_crate(b, "crate_b", (-5.48, 2.28, TOP + 0.84), size=(0.58, 0.52, 0.48), rot_z=-7, M=None)
    AP.build_sack(b, "sack_a", (-5.36, 1.52, TOP + 0.01), s=0.50, rot_z=22, mat="canvas_flax")
    AP.build_sack(b, "sack_b", (-3.32, 1.38, TOP + 0.01), s=0.46, rot_z=-14, mat="canvas_dark")
    AP.build_sack(b, "sack_c", (-5.02, 3.78, TOP + 0.01), s=0.48, rot_z=40, mat="canvas_flax")
    BP.build_barrel(b, "barrel_a", -5.84, 3.08, TOP + 0.01, h=0.92, r=0.34, segs=8, mat="wood_warm", band="iron")
    BP.build_barrel(b, "barrel_b", -3.32, 3.58, TOP + 0.01, h=0.78, r=0.29, segs=8, mat="wood_mid", band="iron")
    # 靠在箱旁的备用长矛 + 小盾
    AP.build_spear(b, "fly_spare_spear_a", (-5.92, 2.52, TOP + 0.03), (-5.60, 2.62, TOP + 2.12), shaft_mat="wood_warm")
    AP.build_spear(b, "fly_spare_spear_b", (-5.76, 2.44, TOP + 0.03), (-5.42, 2.54, TOP + 2.04), shaft_mat="wood_warm",
                   tip_mat="iron")
    AP.build_round_shield(b, "fly_shield", (-5.34, 2.62, TOP + 0.06), r=0.33, yaw_deg=8, tilt_deg=76,
                          face_mat="team", rim_mat="team_trim", boss_mat="gold")
    # 飞布前檐下挂灯
    AP.lcylinder(b, "fly_lamp_chain", (-3.82, 3.66, TOP + 2.02), 0.022, 0.34, "iron", axis="Z", segs=5)
    BP.build_lantern(b, "fly_lamp", -3.82, 3.66, TOP + 1.64, size=0.20, h=0.27)

    # =====================================================================
    # D. 火塘 + 吊锅 + 圆木坐凳 + 炊具箱 + 柴堆
    # =====================================================================
    AP.build_campfire(b, "fire", fire_x, fire_y, TOP, radius=0.72, pot=True, flame_scale=1.0)
    # 两根圆木坐凳（错开火塘中心视线）
    AP.build_log_seat(b, "seat_log_a", (-0.62, 2.64, TOP + 0.17), (0.44, 2.86, TOP + 0.17), r=0.17, mat="wood_mid")
    AP.build_log_seat(b, "seat_log_b", (1.88, 2.58, TOP + 0.16), (2.44, 2.10, TOP + 0.16), r=0.16, mat="wood_mid")
    # 树桩小凳 / 切菜墩（火塘右前）
    AP.lcylinder(b, "stump_seat", (1.66, 0.46, TOP + 0.22), 0.26, 0.44, "wood_mid", axis="Z", segs=7, phase=0.4)
    AP.lcylinder(b, "stump_top", (1.66, 0.46, TOP + 0.445), 0.22, 0.035, "canvas_flax", axis="Z", segs=7, phase=0.4)
    # 炊具箱 + 碗 + 水罐 + 木桶
    AP.build_crate(b, "cook_box", (2.08, 0.94, TOP + 0.21), size=(0.62, 0.52, 0.42), rot_z=14)
    for k, (ox, oy, r) in enumerate(((-0.14, 0.02, 0.105), (0.10, -0.06, 0.092))):
        AP.lcylinder(b, "cook_bowl_%d" % k, (2.08 + ox, 0.94 + oy, TOP + 0.45), r, 0.045, "target_ivory", axis="Z", segs=8)
    AP.diamond(b, "cook_jug", (2.22, 1.02, TOP + 0.50), (0.16, 0.16, 0.20), "wood_warm")
    AP.build_bucket(b, "fire_bucket", (1.30, 0.78, TOP + 0.015), r=0.16, h=0.26, mat="wood_mid")
    # 柴堆（火塘右后，三根短原木叠放）
    for k, (p0, p1, r) in enumerate((((2.52, 2.78, TOP + 0.13), (3.12, 2.52, TOP + 0.13), 0.10),
                                     ((2.56, 2.72, TOP + 0.30), (3.10, 2.48, TOP + 0.30), 0.09),
                                     ((2.70, 2.98, TOP + 0.12), (3.24, 2.74, TOP + 0.12), 0.09))):
        AP.cyl_between(b, "firewood_%d" % k, p0, p1, r, "wood_dark", n=6)
    # 火塘旁小石墩/石圈外散石
    _stone(b, "fire_rock_a", (1.52, 1.94, TOP + 0.012), 0.13, "stone_mid", 0.3)
    _stone(b, "fire_rock_b", (-0.24, 1.08, TOP + 0.012), 0.10, "limestone_mid", 0.8)

    # =====================================================================
    # E. 民兵枪架 + 军旗 + 洗水桶 / 杂物
    # =====================================================================
    AP.build_spear_rack(b, "spear_rack", -2.86, 1.06, TOP, yaw_deg=-18.0, width=1.46, n_spears=5,
                        lean_deg=12.0, height=2.62, shields=True)
    # 军旗（营旗）：立在帐群与三角帐之间，旗面飘向 +X
    AP.build_flagpole(b, "camp_flag", (6.15, -1.38, TOP), 4.72, faction_mat="team", trim="team_trim")
    # 布告 / 动员木牌（旗杆旁小木牌：一根立柱 + 木牌 + 蓝布条）
    AP.lbox(b, "notice_post", (2.10, 4.28, TOP + 0.74), (0.13, 0.13, 1.48), "wood_dark", rot=(0, 0, D(8)), bevel=0.015)
    AP.lbox(b, "notice_board", (2.10, 4.34, TOP + 1.12), (0.62, 0.075, 0.46), "wood_warm", rot=(0, 0, D(8)), bevel=0.02)
    AP.lbox(b, "notice_paper", (2.11, 4.385, TOP + 1.14), (0.38, 0.028, 0.28), "target_ivory", rot=(0, 0, D(8)))
    AP.lbox(b, "notice_ribbon", (1.88, 4.40, TOP + 1.36), (0.10, 0.035, 0.34), "team", rot=(0, 0, D(8)))
    # 洗水桶 / 水桶 + 木盆（主帐右前侧）
    AP.build_bucket(b, "wash_bucket", (2.06, -0.36, TOP + 0.014), r=0.18, h=0.28, mat="wood_mid")
    AP.lcylinder(b, "wash_basin", (2.44, -0.12, TOP + 0.08), 0.30, 0.13, "wood_warm", axis="Z", segs=10)
    AP.lcylinder(b, "wash_basin_in", (2.44, -0.12, TOP + 0.141), 0.25, 0.035, "glass_teal", axis="Z", segs=10)
    # 主帐门侧靠着的圆盾（一面）
    AP.build_round_shield(b, "pav_shield", (-2.10, 0.64, TOP + 0.42), r=0.37, yaw_deg=-12, tilt_deg=-14,
                          face_mat="team", rim_mat="team_trim", boss_mat="gold")
    # 帐门旁一双靴子/小凳略去，保留呼吸感；只放一只小提灯在门槛旁
    BP.build_lantern(b, "door_lantern", 0.06, 0.14, TOP + 0.08, size=0.19, h=0.25)

    # =====================================================================
    # F. 草簇 / 碎石 / 野花：沿营地外缘点缀，不遮主要布面
    # =====================================================================
    tufts = [
        (-6.62, 4.94, 1.00), (-6.30, 5.52, 0.82), (-3.26, 5.46, 0.88), (-0.82, 5.54, 0.96),
        (0.22, 5.44, 0.78), (2.68, 5.56, 0.92), (4.62, 5.30, 0.90), (6.36, 4.92, 0.98),
        (6.66, 3.22, 0.85), (6.56, -0.42, 0.80), (6.42, -2.66, 0.94), (5.04, -4.96, 0.88),
        (3.62, -5.26, 0.82), (1.22, -5.42, 0.86), (-0.42, -5.36, 0.78), (-2.62, -5.42, 0.86),
        (-6.62, -4.42, 0.92), (-6.98, 0.52, 0.82),
    ]
    for k, (tx, ty, ts) in enumerate(tufts):
        _tuft(b, "tuft_%d" % k, tx, ty, TOP + 0.012, s=ts)
    # 少量小白花（象牙色小八面体 + 细茎）
    for k, (fx, fy) in enumerate(((-6.40, 5.24), (-0.96, 5.62), (3.94, 5.38), (6.30, -3.92), (-6.66, -4.22))):
        AP.lcylinder(b, "flower_stem_%d" % k, (fx, fy, TOP + 0.11), 0.016, 0.20, "moss", axis="Z", segs=4)
        AP.diamond(b, "flower_%d" % k, (fx, fy, TOP + 0.235), (0.10, 0.10, 0.07), "target_ivory")
    # 外缘碎石
    for k, (sx, sy, sr, sm, rot) in enumerate(((-6.52, 5.10, 0.14, "stone_mid", 0.4), (2.92, 5.52, 0.11, "limestone_mid", 0.9),
                                               (6.22, 4.48, 0.13, "stone_mid", 0.2), (6.02, -4.38, 0.12, "limestone_mid", 0.7),
                                               (-6.80, -2.22, 0.10, "stone_mid", 0.5), (-1.26, 5.52, 0.10, "stone_mid", 0.3))):
        _stone(b, "edge_stone_%d" % k, (sx, sy, TOP + 0.010), sr, sm, rot)

    return b
