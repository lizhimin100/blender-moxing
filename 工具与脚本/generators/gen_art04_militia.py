# -*- coding: utf-8 -*-
"""gen_art04_militia.py —— 民兵营（ART_04）：主脊指挥帐蓝顶化 + 构图减法 + 无展示院台。

设计取舍
--------
* 主帐：保留 ART_03 的张拉脊帐工艺，但把双坡上段 60% 改为蓝帆布大面（下缘金线、米白檐口），
  与蓝垂幔、蓝裙带连成主色团；这是队色可读性的第一来源，不再靠加旗子。
* 次级帐：钟形帐只在上段 38% 加蓝帽，A 字帐保留 56% 蓝脊带；两顶均关闭中柱小旗，降低旗帜密度。
* 构图：主帐 + 钟形帐 + A 字帐 = 三座；火塘/两根圆木凳、一组枪架、一组军需垛。
  删掉 ART_03 的飞布棚、板车、告示牌、高旗杆、洗衣盆与散落小件，留出呼吸感。
* 地面：无院台、无连续草皮；只保留火塘沙圈、三处门前草垫与军需垛下碎草，全部贴地 z≈0.012–0.02。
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
from gen_art03 import ground_poly  # noqa: E402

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


def _ground_poly_local(b, name, M, pts, z, mat):
    """在局部矩阵 M 下投一块贴地多边形（只取 XY，Z 固定为 z）。"""
    world = []
    for x, y in pts:
        w = M @ Vector((x, y, 0.0))
        world.append((w.x, w.y))
    ground_poly(b, name, world, z, mat)


def build_militia_camp():
    b = BP.ArchBuilder("民兵营", "MC")
    TOP = 0.0
    b.ground_platform = False

    # =====================================================================
    # A. 地面：无院台。只做火塘沙圈、三处门前草垫、军需垛下碎草。
    # =====================================================================
    fire_x, fire_y = 0.95, 1.82
    pts = []
    for k in range(11):
        a = TAU * k / 11 + 0.22
        rr = 1.04 + 0.17 * math.sin(k * 2.1) + 0.07 * math.cos(k * 1.3)
        pts.append((fire_x + rr * math.cos(a), fire_y + rr * math.sin(a) * 0.86))
    ground_poly(b, "fire_sand", pts, TOP + 0.012, "sand")

    # 主帐门前踩软的草垫（主帐 yaw=-6°，门在局部 (0, +hd)）
    M_pav = Matrix.Translation((-0.60, -0.95, 0.0)) @ Matrix.Rotation(D(-6.0), 4, "Z")
    _ground_poly_local(b, "pav_door_straw", M_pav, [
        (-1.18, 2.24), (0.98, 2.24), (1.20, 3.00), (0.62, 3.44), (-0.58, 3.32), (-1.26, 2.86)
    ], TOP + 0.018, "straw")
    # A 字帐门前草垫（随 yaw=-28°）
    M_w = Matrix.Translation((-4.30, 0.55, 0.0)) @ Matrix.Rotation(D(-28.0), 4, "Z")
    _ground_poly_local(b, "wedge_straw_a", M_w, [(-0.62, 1.44), (0.62, 1.44), (0.72, 1.98), (-0.54, 2.02)],
                       TOP + 0.017, "straw")
    _ground_poly_local(b, "wedge_straw_b", M_w, [(-0.28, 2.04), (0.48, 2.02), (0.34, 2.46), (-0.22, 2.42)],
                       TOP + 0.019, "straw")
    # 钟形帐门前草垫
    M_b = Matrix.Translation((4.05, -1.35, 0.0)) @ Matrix.Rotation(D(-10.0), 4, "Z")
    _ground_poly_local(b, "bell_straw", M_b, [(-0.62, 1.56), (0.62, 1.56), (0.46, 2.16), (-0.44, 2.18)],
                       TOP + 0.017, "straw")
    # 军需垛下碎草
    ground_poly(b, "supply_straw", [(2.40, 1.36), (3.16, 1.10), (3.86, 1.38), (3.72, 1.98),
                                    (3.00, 2.04), (2.46, 1.82)], TOP + 0.014, "straw")

    # =====================================================================
    # B. 三座布面庇护所：蓝顶主脊指挥帐 / 蓝帽钟形帐 / 蓝脊 A 字帐
    # =====================================================================
    AP.build_ridge_pavilion(b, "pav", -0.60, -0.95, 4.70, 4.50, 2.15, 4.65, TOP, yaw_deg=-6.0,
                            overhang=0.32, ridge_sag=0.22, sag=0.165, wave=0.034, pole_ext=0.62,
                            door_w=1.68, ridge_stripe=True, skirt_h=0.30,
                            roof_blue_frac=0.57, roof_blue_mat="team", roof_blue_trim="team_trim",
                            pennant=True)
    AP.build_bell_tent(b, "bell", 4.05, -1.35, 1.40, 1.00, 1.74, TOP, yaw_deg=-10.0, sides=10,
                       sag=0.082, roof_band_mat="team", roof_band_u=(0.0, 0.35), pennant=False)
    AP.build_wedge_tent(b, "wedge", -4.30, 0.55, 2.40, 2.75, 2.16, TOP, yaw_deg=-28.0, eave_h=0.09,
                        sag=0.095, ridge_sag=0.115, wave=0.023, door_w=1.00,
                        stripe_frac=0.53, pennant=False)

    # =====================================================================
    # C. 火塘 + 吊锅 + 两根圆木凳 + 一只水桶（炊事组，集中在主帐门前右侧）
    # =====================================================================
    AP.build_campfire(b, "fire", fire_x, fire_y, TOP, radius=0.68, pot=True, flame_scale=1.0)
    AP.build_log_seat(b, "seat_log_a", (-0.34, 2.36, TOP + 0.17), (0.24, 2.62, TOP + 0.17), r=0.17, mat="wood_mid")
    AP.build_log_seat(b, "seat_log_b", (1.98, 2.18, TOP + 0.16), (2.42, 1.76, TOP + 0.16), r=0.16, mat="wood_mid")
    AP.build_bucket(b, "fire_bucket", (1.52, 0.92, TOP + 0.012), r=0.16, h=0.26, mat="wood_mid")
    BP.build_lantern(b, "door_lantern", -1.34, 1.34, TOP + 0.08, size=0.19, h=0.25)

    # =====================================================================
    # D. 民兵枪架（主帐左前，5 矛 + 2 盾）—— 军事身份锚点
    # =====================================================================
    AP.build_spear_rack(b, "spear_rack", -2.62, 1.62, TOP, yaw_deg=-16.0, width=1.36, n_spears=5,
                        lean_deg=12.0, height=2.58, shields=True)

    # =====================================================================
    # E. 军需垛（钟形帐前右）：两箱一桶一袋 + 靠盾，只占一小块
    # =====================================================================
    AP.build_crate(b, "crate_a", (2.92, 1.36, TOP + 0.300), size=(0.68, 0.58, 0.56), rot_z=8)
    AP.build_crate(b, "crate_b", (2.98, 1.40, TOP + 0.840), size=(0.56, 0.50, 0.46), rot_z=-7)
    BP.build_barrel(b, "barrel_a", 3.68, 1.62, TOP + 0.012, h=0.86, r=0.32, segs=8, mat="wood_warm", band="iron")
    AP.build_sack(b, "sack_a", (2.48, 1.16, TOP + 0.012), s=0.44, rot_z=24, mat="canvas_flax")
    AP.build_round_shield(b, "supply_shield", (3.42, 1.04, TOP + 0.36), r=0.33, yaw_deg=10, tilt_deg=-12,
                          face_mat="team", rim_mat="team_trim", boss_mat="gold")

    # =====================================================================
    # F. 外缘草簇 / 少量碎石野花（贴地，不形成底座边界）
    # =====================================================================
    for k, (tx, ty, ts) in enumerate((
            (-5.86, 2.66, 0.88), (-5.62, -2.42, 0.80), (-2.86, -3.42, 0.76),
            (2.42, -3.56, 0.84), (5.72, -3.42, 0.90), (5.86, 1.52, 0.82),
            (-3.62, 3.02, 0.72), (1.24, 3.24, 0.70))):
        _tuft(b, "tuft_%d" % k, tx, ty, TOP + 0.010, s=ts)
    for k, (fx, fy) in enumerate(((-5.68, 2.18), (5.62, -2.92), (2.22, -3.18))):
        AP.lcylinder(b, "flower_stem_%d" % k, (fx, fy, TOP + 0.10), 0.016, 0.19, "moss", axis="Z", segs=4)
        AP.diamond(b, "flower_%d" % k, (fx, fy, TOP + 0.215), (0.10, 0.10, 0.07), "target_ivory")
    for k, (sx, sy, sr, sm, rot) in enumerate(((-5.42, 2.92, 0.12, "stone_mid", 0.4),
                                               (-2.72, -3.12, 0.10, "stone_mid", 0.3))):
        _stone(b, "edge_stone_%d" % k, (sx, sy, TOP + 0.010), sr, sm, rot)

    return b
