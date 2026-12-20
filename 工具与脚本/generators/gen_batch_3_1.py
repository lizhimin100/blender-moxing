# -*- coding: utf-8 -*-
"""gen_batch_3_1.py —— 联盟建筑生成入口（ART_04 · BUILDING_DELIVERY_V2.2）。

用法（工程根目录）：
    blender -b --factory-startup --python 工具与脚本/generators/gen_batch_3_1.py -- --asset art04
    blender -b --factory-startup --python 工具与脚本/generators/gen_batch_3_1.py -- --asset 骑士营
    blender -b --factory-startup --python 工具与脚本/generators/gen_batch_3_1.py -- --asset 靶场

资产 ID（正式名 = 中文建筑名，无 _手游_近 / _LOD / 星级后缀）：
    靶场     archery_range   建筑/联盟/靶场/靶场.glb
    民兵营   militia_camp    建筑/联盟/民兵营/民兵营.glb
    骑士营   knight_camp     建筑/联盟/骑士营/骑士营.glb
    礼拜堂   chapel          建筑/联盟/礼拜堂/礼拜堂.glb

ART_04 工艺口径：
  * 每座建筑只产出一个正式 GLB；旧 `*_手游_近.glb` / `*_图标.png` 已归档到各建筑 `_历史版本/`。
  * 0 曲面细分 / 0 Catmull-Clark；仅低模手工面 + 选择性低段数倒角。
  * 新建筑直接在 z=0 地形上落地，不调用 build_grounded_courtyard（GLB 策略 ground_platform=false）。
  * GLB 显式导出 NORMAL，平面着色；4 槽材质契约（主体 / team / team_trim / 自发光）不变。
  * 三角面只作实际统计（tri_policy = informational），不设固定预算。
"""

import json
import math
import os
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2] if (Path(__file__).resolve().parents[2] / "工具与脚本").exists() else Path.cwd()
LIB = ROOT / "工具与脚本" / "lib"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

GEN = ROOT / "工具与脚本" / "generators"
if str(GEN) not in sys.path:
    sys.path.insert(0, str(GEN))

import wi_building_parts as BP  # noqa: E402
# ART_04 四座正式生成模块（ART_03 / R1 旧函数仅作为历史源码保留，不再由本入口调用）
import gen_art04_knight as _ART04_KS  # noqa: E402
import gen_art04_militia as _ART04_MC  # noqa: E402
import gen_art04_archery as _ART04_AR  # noqa: E402
import gen_art04_chapel as _ART04_CH  # noqa: E402
from wi_building_parts import (  # noqa: E402
    ArchBuilder, n_offset, clear_scene, build_grounded_courtyard,
    shell_walls, build_archway_y, build_archway_x, build_faction_banner,
    build_fence_segment, build_lantern, build_barrel, build_round_shield,
    build_horseshoe, build_arrow_in_target,
)

QC_DIR = ROOT / "_temp_qc" / "ART_04" / "meta"
ATLAS_DIR = ROOT / "_temp_qc" / "ART_04" / "_atlas"
D = math.radians

# 统一墙脚高度（场地顶面 0.22 + 石基 0.50）
Z_WALL = 0.72


# ===========================================================================
# 0. 通用小型绘制辅助（只输出几何，不操作生产文件）
# ===========================================================================

def _flat_quad_3d(b, name, corners, mat, face_up=False):
    """任意四点薄片（2 tri），用于布面 / 地面 / 靶面。"""
    p = [Vector(c) for c in corners]
    n = (p[1] - p[0]).cross(p[2] - p[0])
    if face_up and n.z < 0:
        p = list(reversed(p))
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), [tuple(v) for v in p], [(0, 1, 2, 3)],
                            b.m(mat), recalc=False)
    return b.add(ob, name)


def _ground_poly(b, name, pts_xy, z, mat):
    pts = list(pts_xy)
    n = len(pts)
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    if area2 < 0:
        pts.reverse()
    verts = [(x, y, z) for x, y in pts]
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), verts, [tuple(range(n))], b.m(mat), recalc=False)
    return b.add(ob, name)


def _ground_ring(b, name, cx, cy, r_in, r_out, z, mat, segs=18, a0=0.0, a1=360.0):
    verts, faces = [], []
    for i in range(segs):
        t0 = D(a0 + (a1 - a0) * i / segs)
        t1 = D(a0 + (a1 - a0) * (i + 1) / segs)
        i0 = (cx + r_in * math.cos(t0), cy + r_in * math.sin(t0), z)
        o0 = (cx + r_out * math.cos(t0), cy + r_out * math.sin(t0), z)
        o1 = (cx + r_out * math.cos(t1), cy + r_out * math.sin(t1), z)
        i1 = (cx + r_in * math.cos(t1), cy + r_in * math.sin(t1), z)
        base = len(verts)
        verts += [i0, o0, o1, i1]
        faces.append((base, base + 1, base + 2, base + 3))
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), verts, faces, b.m(mat), recalc=False)
    return b.add(ob, name)


def _ground_disc(b, name, cx, cy, r, z, mat, segs=12, phase=0.0):
    pts = [(cx + r * math.cos(phase + math.tau * i / segs), cy + r * math.sin(phase + math.tau * i / segs))
           for i in range(segs)]
    return _ground_poly(b, name, pts, z, mat)


def _flag_xz(b, name, x, y, z_top, length, height, mat="team", trim="team_trim",
             dir_x=1.0, notch=0.30, thickness=0.05, droop=0.10):
    """挂在旗杆上的燕尾/尖尾横旗（XZ 平面，法线 +Y），带金边上下压条。"""
    L = length
    H = height
    if dir_x >= 0:
        base_x = x
        prof = [(0.0, 0.0), (L, -droop * H), (L * (1.0 - notch), -0.50 * H),
                (L, -(0.90 + droop) * H), (0.0, -H)]
        top_end = (x + L, y, z_top - droop * H)
        bot_end = (x + L, y, z_top - (0.90 + droop) * H)
    else:
        base_x = x - L
        prof = [(L, 0.0), (0.0, -droop * H), (L * notch, -0.50 * H),
                (0.0, -(0.90 + droop) * H), (L, -H)]
        top_end = (x - L, y, z_top - droop * H)
        bot_end = (x - L, y, z_top - (0.90 + droop) * H)
    b.extrude(name + "_cloth", prof, "Y", thickness, (base_x, z_top), mat, offset=y)
    yf = y + thickness * 0.5 + 0.018
    b.beam(name + "_trim_t", (x, yf, z_top - 0.025), (top_end[0], yf, top_end[2] - 0.025),
           0.055, 0.065, trim, up="Z")
    b.beam(name + "_trim_b", (x, yf, z_top - H + 0.025), (bot_end[0], yf, bot_end[2] + 0.025),
           0.055, 0.065, trim, up="Z")


def _side_banner_x(b, name, x, y, z_top, w, h, cloth="team", trim="team_trim", thickness=0.055,
                   point=True, emblem=True):
    """挂在 +X 法线墙面的蓝金垂旗（侧旗）。"""
    hw = w * 0.5
    body_h = h * 0.84 if point else h
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -body_h)]
    if point:
        prof.append((0.0, -h))
    prof.append((-hw, -body_h))
    b.extrude(name + "_cloth", prof, "X", thickness, (y, z_top), cloth, offset=x)
    xf = x + thickness * 0.5 + 0.02
    b.boxz(name + "_trim_top", xf, y, z_top - 0.12, z_top + 0.01, 0.055, w + 0.06, trim)
    for sy in (-1, 1):
        b.boxz(name + "_trim_side", xf, y + sy * (hw - 0.04), z_top - body_h + 0.03, z_top - 0.08,
               0.055, 0.085, trim)
    if emblem:
        zmid = z_top - body_h * 0.50
        b.flat_disc(name + "_emb", (x, y, zmid), w * 0.25, thickness * 0.5 + 0.05, 12, trim, yaw=-90.0)
        b.flat_disc(name + "_emb_in", (x, y, zmid), w * 0.13, thickness * 0.5 + 0.066, 10, cloth, yaw=-90.0)


def _hanging_valance_y(b, name, cx, y_plane, z_top, width, height, bays=3, mat="team", trim="team_trim",
                       thickness=0.055):
    """前向（+Y）连弧/尖底蓝布垂幔。"""
    hw = width * 0.5
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -height * 0.62)]
    for k in range(bays - 1, -1, -1):
        xr = -hw + width * (k + 0.5) / bays
        xl = -hw + width * k / bays
        prof.append((xr, -height))
        prof.append((xl, -height * 0.62))
    b.extrude(name + "_cloth", prof, "Y", thickness, (cx, z_top), mat, offset=y_plane)
    yf = y_plane + thickness * 0.5 + 0.02
    b.boxz(name + "_trim_top", cx, yf, z_top - 0.10, z_top + 0.01, width + 0.04, 0.045, trim)
    return prof


def _pointed_arch_ring(axis, cx, cy, z_base, half_w, z_spring, rise, band, thick, mat, b, name):
    """尖拱石套（axis='Y' 正面 +Y；axis='X' 侧面 +X）。"""
    w = half_w
    hw = [(-w, z_base), (-w, z_spring), (-w * 0.50, z_spring + rise * 0.78), (0.0, z_spring + rise),
          (w * 0.50, z_spring + rise * 0.78), (w, z_spring), (w, z_base)]
    wo = w + band
    ow_ = [(-wo, z_base), (-wo, z_spring + band * 0.15), (-wo * 0.50, z_spring + (rise + band) * 0.80),
           (0.0, z_spring + rise + band * 1.25), (wo * 0.50, z_spring + (rise + band) * 0.80),
           (wo, z_spring + band * 0.15), (wo, z_base)]
    n = len(hw)
    if axis == "Y":
        def P(u, v, t):
            return (cx + u, cy + t, v)
    else:
        def P(u, v, t):
            return (cx + t, cy + u, v)
    half = thick * 0.5
    verts, faces = [], []
    # inner/outer × front/back
    for layer in (0, 1):        # 0=front(+), 1=back(-)
        t = half if layer == 0 else -half
        for i in range(n):
            verts.append(P(hw[i][0], hw[i][1], t))
            verts.append(P(ow_[i][0], ow_[i][1], t))
    stride = 2 * n
    # front / back ring quads
    for i in range(n - 1):
        a, c2 = i * 2, (i + 1) * 2
        faces.append((a, c2, c2 + 1, a + 1))
        faces.append((stride + a, stride + a + 1, stride + c2 + 1, stride + c2))
        # outer wall and inner wall
        faces.append((a + 1, c2 + 1, stride + c2 + 1, stride + a + 1))
        faces.append((a, stride + a, stride + c2, c2))
    faces.append((0, 1, stride + 1, stride))
    faces.append(((n - 1) * 2, stride + (n - 1) * 2, stride + (n - 1) * 2 + 1, (n - 1) * 2 + 1))
    ob = BP._mesh_obj_world("%s_%s" % (b.prefix, name), verts, faces, b.m(mat), recalc=True)
    return b.add(ob, name)


def _lancet_side_x(b, name, x_wall, cy, z_base, width, height, glass_mat, frame_mat="limestone",
                   recess_mat="roof_edge", thickness=0.05):
    """+X 墙面窄尖拱彩窗：尖顶深洞 + 内嵌彩玻璃 + 石窗台/中梃。"""
    w = width
    dark = [(-w * 0.5, 0.0), (w * 0.5, 0.0), (w * 0.5, height * 0.70), (0.0, height), (-w * 0.5, height * 0.70)]
    b.extrude(name + "_recess", dark, "X", thickness, (cy, z_base), recess_mat, offset=x_wall + thickness * 0.5)
    glass = [(-w * 0.29, height * 0.08), (w * 0.29, height * 0.08), (w * 0.29, height * 0.66),
             (0.0, height * 0.89), (-w * 0.29, height * 0.66)]
    b.extrude(name + "_glass", glass, "X", 0.03, (cy, z_base), glass_mat, offset=x_wall + thickness + 0.012)
    xf = x_wall + thickness + 0.035
    b.boxz(name + "_mullion", xf, cy, z_base + 0.04, z_base + height * 0.95, 0.05, 0.045, frame_mat)
    b.boxz(name + "_sill", x_wall + 0.10, cy, z_base - 0.10, z_base + 0.02, 0.24, w + 0.26, frame_mat)


def _buttress_y(b, name, x, y, z0, h=2.2, face=1.0, mat="limestone_mid"):
    """+Y 立面阶梯扶壁（收分两段 + 石帽）。"""
    b.boxz(name + "_base", x, y, z0, z0 + h * 0.52, 0.52, 0.58, mat)
    b.boxz(name + "_mid", x, y - face * 0.06, z0 + h * 0.52, z0 + h * 0.86, 0.42, 0.42, mat)
    b.boxz(name + "_cap", x, y - face * 0.11, z0 + h * 0.86, z0 + h, 0.54, 0.38, "limestone")


def _buttress_x(b, name, x, y, z0, h=2.2, face=1.0, mat="limestone_mid"):
    b.boxz(name + "_base", x, y, z0, z0 + h * 0.52, 0.58, 0.52, mat)
    b.boxz(name + "_mid", x - face * 0.06, y, z0 + h * 0.52, z0 + h * 0.86, 0.42, 0.42, mat)
    b.boxz(name + "_cap", x - face * 0.11, y, z0 + h * 0.86, z0 + h, 0.38, 0.54, "limestone")


def _small_fence_x(b, name, x, y0, y1, n_posts=3, h=0.86):
    build_fence_segment(b, name, (x, y0), (x, y1), 0.24, h=h, n_posts=n_posts, mat="wood_mid",
                        rail_mat="wood_warm")


# ===========================================================================
# 01. 靶场 / ARCHERY RANGE —— 开放射击道 + 三圆靶 + 土草木挡箭墙 + 单坡修械棚
# ===========================================================================

def _target(b, tag, center, R, segs, tilt, yaw, arrows, z_base=0.24, side_braces=True):
    """圆形靶：木盘边 + 象牙面 + 绯红环 + A 字木架 + 嵌入箭（低面数版）。"""
    cx, cy, cz = center
    ob = BP.disc_y("%s_%s_rim" % (b.prefix, tag), center, R * 1.055, 0.24, segs, b.m("wood_dark"),
                   tilt_deg=tilt, yaw_deg=yaw, back_cap=False)
    b.add(ob, tag + "_rim")
    plane = 0.123
    b.flat_disc(tag + "_face", center, R * 0.965, plane, segs, "target_ivory", tilt=tilt, yaw=yaw)
    b.flat_ring(tag + "_ring_out", center, R * 0.78, R * 0.955, plane + 0.009, segs, "target_red",
                tilt=tilt, yaw=yaw)
    b.flat_ring(tag + "_ring_mid", center, R * 0.43, R * 0.62, plane + 0.009, segs, "target_red",
                tilt=tilt, yaw=yaw)
    b.flat_disc(tag + "_bull", center, R * 0.235, plane + 0.010, segs, "target_red", tilt=tilt, yaw=yaw)
    b.flat_disc(tag + "_pin", center, R * 0.055, plane + 0.022, 8, "wood_dark", tilt=tilt, yaw=yaw)

    M = n_offset  # helper alias
    from wi_building_parts import local_matrix
    LM = local_matrix(center, tilt, yaw)
    # A 字支架：前两腿 + 后撑 + 下横档
    for sx in (-1, 1):
        top = LM @ Vector((sx * R * 0.70, -0.15, -R * 0.34))
        bx = cx + sx * R * 0.78
        by = cy + 0.08
        b.beam(tag + "_leg_f_%d" % (sx + 1), (bx, by, z_base), tuple(top), 0.16, 0.13, "wood_dark")
        if side_braces:
            top2 = LM @ Vector((sx * R * 0.86, -0.13, R * 0.42))
            b.beam(tag + "_leg_side_%d" % (sx + 1), (bx + sx * 0.40, cy - 0.34, z_base),
                   tuple(top2), 0.11, 0.10, "wood_mid")
    back_top = LM @ Vector((0.0, -0.15, 0.10))
    b.beam(tag + "_leg_b", (cx, cy - 1.24, z_base), tuple(back_top), 0.16, 0.14, "wood_dark")
    b.beam(tag + "_brace", (cx - R * 0.68, cy + 0.02, z_base + 0.42),
           (cx + R * 0.68, cy + 0.02, z_base + 0.42), 0.12, 0.10, "wood_mid")
    if side_braces:
        b.beam(tag + "_brace_b", (cx - R * 0.58, cy - 0.62, z_base + 0.34),
               (cx + R * 0.58, cy - 0.62, z_base + 0.34), 0.10, 0.10, "wood_mid")
    # 嵌入箭（从靶面法线伸出）
    nrm = (LM.to_3x3() @ Vector((0, 1, 0))).normalized()
    for i, (lx, lz, ln, fmat, dx) in enumerate(arrows):
        pf = LM @ Vector((lx * R, plane + 0.01, lz * R))
        nn = (nrm + Vector((dx, 0.0, 0.035 * (i - 1)))).normalized()
        build_arrow_in_target(b, "%s_arr%d" % (tag, i), tuple(pf), tuple(nn), length=ln,
                              shaft_mat="wood_warm", fletch_mat=fmat)


def _bow_rack(b, cx, cy, z0, top):
    """立式弓架 + 三张弯弓（简化为 5 段折线弓臂，保持 64px 可读）。"""
    half = 1.02
    for sx in (-1, 1):
        px = cx + sx * half
        b.boxz("bowrack_post", px, cy, z0, top, 0.13, 0.13, "wood_dark")
        b.beam("bowrack_foot", (px, cy - 0.34, z0 + 0.05), (px, cy + 0.34, z0 + 0.05), 0.12, 0.10, "wood_dark")
        b.beam("bowrack_brace", (px, cy - 0.22, z0 + 0.10), (px, cy, z0 + 0.80), 0.09, 0.08, "wood_mid")
    b.beam("bowrack_bar", (cx - half - 0.08, cy, top - 0.07), (cx + half + 0.08, cy, top - 0.07),
           0.12, 0.11, "wood_mid", up="Z")
    b.beam("bowrack_bar2", (cx - half, cy, z0 + 0.44), (cx + half, cy, z0 + 0.44),
           0.10, 0.09, "wood_mid", up="Z")
    for bi, (ox, mat, h, sgn) in enumerate(((-0.60, "wood_warm", 1.26, 1), (0.0, "wood_dark", 1.34, -1),
                                            (0.60, "wood_warm", 1.22, 1))):
        bx = cx + ox
        pts = []
        for k in range(6):
            t = k / 5.0
            zz = top - 0.12 - t * h
            bow_x = bx + math.sin(math.pi * t) * 0.26 * sgn
            pts.append((bow_x, cy + 0.11, zz))
        for k in range(5):
            b.beam("bow_%d_%d" % (bi, k), pts[k], pts[k + 1], 0.065, 0.058, mat, up=None)
        b.beam("bow_string_%d" % bi, pts[0], pts[-1], 0.024, 0.024, "site_rope", up=None)
        b.beam("bow_grip_%d" % bi, pts[2], pts[3], 0.088, 0.078, "leather", up=None)


def _simple_barrel(b, name, x, y, z0, h=0.92, r=0.34, segs=7, mat="wood_warm", band="iron", phase=0.0):
    """精简桶（约 76 tri）：四环桶身 + 单道铁箍；替代高面数五环双箍桶。"""
    rings = [(r * 0.82, z0, x, y), (r, z0 + h * 0.20, x, y), (r * 1.03, z0 + h * 0.60, x, y),
             (r * 0.86, z0 + h, x, y)]
    b.lathe(name + "_body", rings, segs, mat, phase=phase)
    b.vcyl(name + "_band", x, y, z0 + h * 0.44, z0 + h * 0.54, r * 1.045, segs, band, phase=phase)


def _arrow_bundle(b, name, x, y, z0, n=5, spread=0.24, height=1.10):
    """插在桶/地面的箭束（杆 + 尾羽）。"""
    for i in range(n):
        a = math.tau * i / max(1, n - 1) * 0.83
        p0 = (x + math.cos(a) * 0.08, y + math.sin(a) * 0.08, z0)
        p1 = (x + math.cos(a) * spread, y + math.sin(a) * spread, z0 + height + 0.10 * ((i % 3) - 1))
        b.beam("%s_shaft_%d" % (name, i), p0, p1, 0.042, 0.042, "wood_warm")
        nv = (Vector(p1) - Vector(p0)).normalized()
        q0 = Vector(p1) - nv * 0.22
        q1 = Vector(p1) - nv * 0.03
        fm = "team" if i % 3 == 0 else ("target_ivory" if i % 3 == 1 else "team_trim")
        b.beam("%s_f1_%d" % (name, i), tuple(q0), tuple(q1), 0.016, 0.145, fm, up="Z")
        b.beam("%s_f2_%d" % (name, i), tuple(q0), tuple(q1), 0.145, 0.016, fm, up="Z")


def build_archery_range():
    b = ArchBuilder("靶场", "AR")
    TOP = build_grounded_courtyard(
        b, -6.90, 6.90, -6.00, 6.00, top=0.24, thick=0.22, earth_inset=0.24,
        earth_top=0.06, curb=0.14, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------- 地面：三条压实土靶道（中央留空、不铺礼仪石道） ----------------
    for k, (cx, wf, wr, yf, yr) in enumerate(((0.12, 1.50, 1.72, 3.38, -1.42),
                                              (3.42, 1.18, 1.04, 3.38, -1.05),
                                              (-3.42, 1.18, 1.04, 3.38, -1.05))):
        _ground_poly(b, "lane_%d" % k, [(cx - wf / 2, yf), (cx + wf / 2, yf),
                                         (cx + wr / 2, yr), (cx - wr / 2, yr)], TOP + 0.014, "sand")
        _ground_poly(b, "lane_worn_%d" % k, [(cx - wf * 0.22, yf - 0.25), (cx + wf * 0.22, yf - 0.25),
                                              (cx + wr * 0.20, yr + 0.25), (cx - wr * 0.20, yr + 0.25)],
                     TOP + 0.021, "earth_dark")
    for k, (cx, cy, r) in enumerate(((0.12, -2.95, 1.45), (3.42, -2.35, 1.18), (-3.42, -2.10, 1.18))):
        _ground_disc(b, "target_apron_%d" % k, cx, cy, r, TOP + 0.011, "earth_dark", segs=12, phase=0.2)

    # ---------------- 后挡：阶梯夯土 + 错缝草捆 + 不等高粗木桩 ----------------
    BP.build_earthen_target_backstop(b, "backstop", -6.15, 6.15, -4.18, -5.72, TOP,
                                     h_center=3.35, h_side=2.55, post_top=4.55)

    # ---------------- 中央抬高的主靶位（打破后挡轮廓的靶架门楣） ----------------
    b.boxz("target_dais_base", 0.12, -3.05, TOP, TOP + 0.26, 2.55, 1.16, "stone_mid")
    b.boxz("target_dais_cap", 0.12, -3.05, TOP + 0.26, TOP + 0.34, 2.72, 1.28, "stone_light")
    for sx in (-1, 1):
        b.boxz("dais_step", 0.12 + sx * 1.05, -2.42, TOP, TOP + 0.20, 0.55, 0.34, "stone_mid")
    SUPPORT_TOP = TOP + 4.86
    for sx in (-1, 1):
        b.boxz("support_foot", 0.12 + sx * 0.98, -3.44, TOP + 0.34, TOP + 0.56, 0.36, 0.42, "stone_mid")
        b.beam("support_post_%d" % (sx + 1), (0.12 + sx * 0.98, -3.42, TOP + 0.52),
               (0.12 + sx * 0.88, -3.42, SUPPORT_TOP), 0.19, 0.19, "wood_dark")
        b.beam("support_brace_%d" % (sx + 1), (0.12 + sx * 1.55, -3.42, TOP + 0.36),
               (0.12 + sx * 0.92, -3.42, TOP + 1.45), 0.12, 0.12, "wood_mid")
    b.beam("support_crossbar", (0.12 - 1.12, -3.42, SUPPORT_TOP - 0.22),
           (0.12 + 1.12, -3.42, SUPPORT_TOP - 0.22), 0.21, 0.20, "wood_dark", up="Z")
    b.box("support_cap_l", (0.12 - 0.90, -3.42, SUPPORT_TOP + 0.04), (0.24, 0.24, 0.24), "gold",
          rot=(D(45), 0, D(45)))
    b.box("support_cap_r", (0.12 + 0.90, -3.42, SUPPORT_TOP + 0.04), (0.24, 0.24, 0.24), "gold",
          rot=(D(45), 0, D(45)))

    # ---------------- 三个圆靶：中央主靶 + 两侧稍小靶，扇向展开 ----------------
    _target(b, "target_c", (0.12, -2.78, 2.58), 1.12, 20, 17.0, -2.0,
            [(0.08, 0.02, 0.84, "team", 0.02), (-0.44, 0.32, 0.76, "target_ivory", -0.03)], z_base=TOP + 0.34)
    _target(b, "target_l", (3.46, -2.26, 2.16), 0.86, 16, 16.0, -11.0,
            [(0.12, -0.10, 0.78, "team_trim", 0.02)], z_base=TOP, side_braces=False)
    _target(b, "target_r", (-3.46, -2.02, 2.10), 0.86, 16, 16.0, 11.0,
            [(-0.16, 0.14, 0.76, "target_ivory", -0.02)], z_base=TOP, side_braces=False)
    # 靶下三两支落地箭（近地面方向细节）
    for i, (ax, ay, lean) in enumerate(((1.35, -1.25, 0.14), (-1.15, -1.10, -0.12), (4.15, -0.95, 0.10))):
        tip = (ax + lean * 2.2, ay - 0.45, TOP + 0.045)
        tail = (ax, ay, TOP + 0.58)
        b.beam("ground_arrow_shaft_%d" % i, tip, tail, 0.036, 0.036, "wood_warm")
        nv = (Vector(tail) - Vector(tip)).normalized()
        b.beam("ground_arrow_f1_%d" % i, tuple(Vector(tail) - nv * 0.22), tuple(Vector(tail) - nv * 0.03),
               0.015, 0.13, "team" if i != 1 else "target_ivory", up="Z")
        b.beam("ground_arrow_f2_%d" % i, tuple(Vector(tail) - nv * 0.22), tuple(Vector(tail) - nv * 0.03),
               0.13, 0.015, "target_ivory", up="Z")

    # ---------------- 射击线：低木栏 + 蓝色漆面扶手 + 三处箭桶 ----------------
    LINE_Y = 3.40
    posts_x = (-4.95, -3.30, -1.65, 0.05, 1.75, 3.40, 5.02)
    for i, px in enumerate(posts_x):
        b.boxz("line_post_foot_%d" % i, px, LINE_Y, TOP, TOP + 0.14, 0.34, 0.34, "stone_mid")
        b.boxz("line_post_%d" % i, px, LINE_Y, TOP + 0.12, TOP + 0.72, 0.15, 0.15, "wood_dark")
    b.beam("line_rail_top", (-5.02, LINE_Y, TOP + 0.64), (5.08, LINE_Y, TOP + 0.64), 0.13, 0.13, "team", up="Z")
    b.beam("line_rail_trim", (-5.00, LINE_Y + 0.07, TOP + 0.705), (5.06, LINE_Y + 0.07, TOP + 0.705),
           0.045, 0.045, "team_trim", up="Z")
    b.beam("line_rail_mid", (-4.88, LINE_Y, TOP + 0.36), (4.95, LINE_Y, TOP + 0.36), 0.095, 0.09, "wood_mid", up="Z")
    # 三只箭桶（射击位后侧，不挡靶道）
    for i, (qx, qy) in enumerate(((-4.55, 3.98), (4.72, 4.05))):
        _simple_barrel(b, "line_barrel_%d" % i, qx, qy, TOP, h=0.92, r=0.34, segs=7, mat="wood_warm",
                       band="iron", phase=0.2 + i)
        _arrow_bundle(b, "line_barrel_arrows_%d" % i, qx, qy, TOP + 0.72, n=5, spread=0.20, height=0.72)
    # 射击线两侧小蓝金挂旗
    for i, (fx, sx) in enumerate(((-4.90, 1), (4.96, -1))):
        b.boxz("line_flag_pole_%d" % i, fx, LINE_Y - 0.12, TOP, TOP + 3.55, 0.09, 0.09, "wood_dark")
        b.box("line_flag_cap_%d" % i, (fx, LINE_Y - 0.12, TOP + 3.64), (0.16, 0.16, 0.16), "gold",
              rot=(D(45), 0, D(45)))
        _flag_xz(b, "line_flag_%d" % i, fx, LINE_Y - 0.12, TOP + 3.46, 1.05, 0.58, dir_x=sx, notch=0.34)

    # ---------------- 侧后高挂蓝金靶场垂旗（后挡两端，不挡靶面） ----------------
    for i, sx in enumerate((-1, 1)):
        build_faction_banner(b, "range_banner_%d" % i, sx * 5.50, -3.80, TOP + 4.52, 1.12, 2.16,
                             cloth="team", trim="team_trim", point=True, emblem=True, thickness=0.06)
        b.beam("range_banner_arm_%d" % i, (sx * 5.50 - 0.62, -3.96, TOP + 4.54),
               (sx * 5.50 + 0.62, -3.96, TOP + 4.54), 0.10, 0.10, "wood_dark", up="Z")
        # 后挡两翼蓝布挡风屏（挂在木桩之间，顶缘蓝金收边）
        cxw = sx * 4.99
        b.boxz("range_windcloth_%d" % i, cxw, -3.43, TOP + 2.82, TOP + 3.52, 1.18, 0.05, "team")
        b.boxz("range_windcloth_top_%d" % i, cxw, -3.445, TOP + 3.48, TOP + 3.55, 1.22, 0.06, "team_trim")
        b.boxz("range_windcloth_bot_%d" % i, cxw, -3.445, TOP + 2.78, TOP + 2.84, 1.22, 0.06, "team_trim")
    # 中央靶架横梁下蓝金旗（位于靶面上方，进一步声明功能与阵营）
    build_faction_banner(b, "range_crest_banner", 0.12, -3.40, TOP + 4.66, 1.42, 0.94,
                         cloth="team", trim="team_trim", point=True, emblem=False, thickness=0.055)
    # 小日轮/箭靶徽
    b.flat_disc("range_crest_ring", (0.12, -3.40, TOP + 4.25), 0.21, 0.055, 12, "team_trim")
    b.flat_disc("range_crest_core", (0.12, -3.40, TOP + 4.25), 0.11, 0.070, 10, "target_red")

    # ---------------- 单侧单坡修械棚（占一侧，屋顶次要） ----------------
    SX0, SX1, SY0, SY1 = 4.36, 6.62, 0.14, 2.98
    # 单坡屋面：后高前低（木瓦）
    corners = [(4.18, -0.04, 3.08), (6.72, -0.04, 3.08), (6.72, 3.18, 2.28), (4.18, 3.18, 2.28)]
    ob = BP.quad_roof_mesh("AR_shop_roof", corners, 0.14, b.m("roof_wood"))
    b.add(ob, "shop_roof")
    # 屋面两道压条 + 三根露明椽
    for k, (yy, zz) in enumerate(((0.95, 2.944), (2.05, 2.644))):
        b.beam("shop_roof_batten_%d" % k, (4.22, yy, zz + 0.04), (6.70, yy, zz + 0.04), 0.10, 0.065, "roof_edge", up="Z")
    for k, xx in enumerate((4.36, 5.50, 6.58)):
        b.beam("shop_rafter_%d" % k, (xx, 0.12, 2.99), (xx, 3.02, 2.24), 0.10, 0.13, "wood_dark")
    # 后墙 + 低侧挡板（右半高）
    b.boxz("shop_back_wall", 5.50, 0.16, TOP, 2.94, 2.22, 0.12, "wood_mid")
    for k, xx in enumerate((4.55, 5.15, 5.75, 6.35)):
        b.boxz("shop_back_batten_%d" % k, xx, 0.235, TOP + 0.12, 2.84, 0.07, 0.05, "wood_dark")
    b.boxz("shop_side_halfwall", 6.58, 1.55, TOP, TOP + 0.86, 0.10, 2.72, "wood_mid")
    # 四根柱 + 前后额枋 + 斜侧梁
    for k, (px, py, pz1) in enumerate(((4.40, 0.24, 3.04), (4.40, 3.00, 2.34), (6.56, 0.24, 3.04), (6.56, 3.00, 2.34))):
        b.boxz("shop_post_%d" % k, px, py, TOP, pz1, 0.14, 0.14, "wood_dark")
    b.beam("shop_beam_front", (4.30, 3.02, 2.34), (6.64, 3.02, 2.34), 0.14, 0.15, "wood_dark", up="Z")
    b.beam("shop_beam_back", (4.34, 0.22, 3.04), (6.62, 0.22, 3.04), 0.14, 0.14, "wood_dark", up="Z")
    for sx, px in ((0, 4.40), (1, 6.56)):
        b.beam("shop_beam_side_%d" % sx, (px, 0.22, 3.02), (px, 3.02, 2.32), 0.13, 0.14, "wood_dark")
    # 前檐蓝色排水布帘 + 金边 + 圆盾徽 + 侧向蓝布挡风帘（右半墙顶以上，合理占队色）
    _hanging_valance_y(b, "shop_valance", 5.48, 3.08, 2.32, 2.20, 0.44, bays=3, mat="team", trim="team_trim")
    build_round_shield(b, "shop_roundel", (5.48, 3.14, 2.55), 0.27, "team", "wood_dark", "gold",
                       trim_mat="team_trim", segs=8, tilt=0.0, yaw=0.0, thick=0.08)
    _side_banner_x(b, "shop_windcloth", 6.635, 1.56, TOP + 1.98, 1.42, 0.92, cloth="team", trim="team_trim",
                   thickness=0.05, point=False, emblem=False)
    b.flat_disc("shop_windcloth_emblem", (6.635, 1.56, TOP + 1.48), 0.22, 0.05, 12, "team_trim", yaw=-90.0)
    b.flat_disc("shop_windcloth_emblem_in", (6.635, 1.56, TOP + 1.48), 0.11, 0.066, 10, "team", yaw=-90.0)
    # 棚内背墙弓架 + 工作台 + 备用弓弦 / 箭杆
    _bow_rack(b, 5.48, 0.30, TOP + 0.56, TOP + 2.42)
    b.boxz("shop_bench_top", 5.42, 1.02, TOP + 0.78, TOP + 0.88, 1.42, 0.62, "wood_warm")
    for k, (lx, ly) in enumerate(((4.82, 0.78), (6.02, 0.78), (4.82, 1.26), (6.02, 1.26))):
        b.boxz("shop_bench_leg_%d" % k, lx, ly, TOP, TOP + 0.80, 0.11, 0.11, "wood_mid")
    b.boxz("shop_bench_shelf", 5.42, 1.02, TOP + 0.30, TOP + 0.37, 1.26, 0.50, "wood_mid")
    # 台面：弓弦卷（细圆环）+ 箭杆束 + 小木盒
    ob = BP.flat_ring_y("AR_bowstring_coil", (4.92, 1.02, TOP + 0.895), 0.10, 0.19, 0.02, 12, b.m("site_rope"))
    b.add(ob, "bowstring_coil")
    for k, dy in enumerate((-0.08, 0.0, 0.08)):
        b.beam("shop_bench_shaft_%d" % k, (5.22, 1.00 + dy, TOP + 0.91), (5.95, 1.04 + dy, TOP + 0.91),
               0.036, 0.036, "wood_warm")
    b.boxz("shop_bench_box", 6.00, 1.16, TOP + 0.88, TOP + 1.08, 0.42, 0.30, "wood_mid")
    b.boxz("shop_bench_box_trim", 6.00, 1.315, TOP + 1.02, TOP + 1.07, 0.45, 0.03, "team_trim")
    # 棚内箭桶 + 地面木箱 + 木屑/木板
    _simple_barrel(b, "shop_arrow_barrel", 6.18, 2.42, TOP, h=0.96, r=0.35, segs=7, mat="wood_warm", band="iron",
                   phase=0.15)
    _arrow_bundle(b, "shop_barrel_arrows", 6.18, 2.42, TOP + 0.76, n=5, spread=0.22, height=0.78)
    b.boxz("shop_crate", 4.74, 2.30, TOP, TOP + 0.62, 0.72, 0.60, "wood_mid", rot=(0, 0, D(-7)))
    b.boxz("shop_crate_band", 4.74, 2.30, TOP + 0.27, TOP + 0.35, 0.75, 0.63, "wood_dark", rot=(0, 0, D(-7)))
    # 棚前不规则木板踏面
    for k, (px, py, ww, dd, rz) in enumerate(((5.10, 3.30, 1.10, 0.28, 5), (5.35, 3.62, 1.18, 0.26, -4),
                                               (5.55, 3.92, 0.96, 0.24, 6), (4.55, 3.36, 0.62, 0.24, -8))):
        b.boxz("shop_board_%d" % k, px, py, TOP - 0.01, TOP + 0.048, ww, dd, "wood_mid", rot=(0, 0, D(rz)))

    # ---------------- 短段实用木栏（不围满，不挡靶道） ----------------
    _small_fence_x(b, "range_fence_l", -6.44, 0.35, 2.55, n_posts=3, h=0.86)
    build_fence_segment(b, "range_fence_fl", (-6.30, 5.56), (-4.15, 5.56), TOP, h=0.86, n_posts=3,
                        mat="wood_mid", rail_mat="wood_warm")
    build_fence_segment(b, "range_fence_fr", (2.25, 5.56), (4.20, 5.56), TOP, h=0.86, n_posts=3,
                        mat="wood_mid", rail_mat="wood_warm")
    _small_fence_x(b, "range_fence_r", 6.56, 3.35, 4.95, n_posts=2, h=0.86)
    # 左栏蓝色风向布条（窄幅，不遮道）
    for k, (x0, x1) in enumerate(((-6.36, -6.36),)):
        _side_banner_x(b, "range_fence_cloth", x0, 1.45, 1.48, 0.86, 0.86, cloth="team", trim="team_trim",
                       thickness=0.05, point=False, emblem=False)
    # 左侧高杆队旗（前左角，构图锚点）
    PX, PY = -6.02, 4.86
    b.boxz("pennant_pole", PX, PY, TOP, TOP + 5.25, 0.12, 0.12, "wood_dark")
    b.box("pennant_finial", (PX, PY, TOP + 5.35), (0.20, 0.20, 0.20), "gold", rot=(D(45), 0, D(45)))
    _flag_xz(b, "range_pennant", PX, PY, TOP + 5.12, 1.46, 0.74, dir_x=1, notch=0.34)

    # 低矮地灯 / 棚下暖灯（自发光槽克制使用）
    build_lantern(b, "shop_lamp", 5.48, 2.86, TOP + 1.94, size=0.20, h=0.26)

    return b


# ===========================================================================
# 02. 民兵营 / MILITIA CAMP —— 三类临时帐篷围绕中央公共火塘
# ===========================================================================

def _tent_stake(b, name, x, y, z_top, lean=0.10):
    b.boxz(name, x, y, 0.24, z_top, 0.10, 0.10, "wood_dark", rot=(D(lean * 100), 0, D(lean * 60)))


def _campline(b, name, p0, p1, mat="site_rope"):
    b.beam(name, p0, p1, 0.030, 0.030, mat)


def _canvas_tie(b, name, center, size, rot_z=0.0, mat="team"):
    b.box(name, center, size, mat, rot=(0, 0, D(rot_z)))


def build_militia_camp_r1():
    """R1 旧版（三片薄帆布 + 火塘）；保留为对照实现，R2 入口见 build_militia_camp。"""
    b = ArchBuilder("民兵营", "MC")
    TOP = build_grounded_courtyard(
        b, -6.30, 6.30, -5.80, 5.80, top=0.22, thick=0.22, earth_inset=0.24,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.035, base_sub=0)

    # ---------------- 地面：踩实泥地 / 干草屑 / 木板踏面（没有石铺礼仪道） ----------------
    _ground_disc(b, "mud_hearth", 0.25, 0.78, 1.72, TOP + 0.010, "earth_dark", segs=12, phase=0.2)
    _ground_poly(b, "mud_tent_main", [(-4.65, -1.25), (-2.05, -1.10), (-1.85, 0.20), (-3.10, 0.55), (-4.75, 0.10)],
                 TOP + 0.013, "earth_dark")
    _ground_poly(b, "mud_tent_small", [(2.65, -2.05), (5.05, -2.20), (5.20, -1.25), (3.80, -0.95), (2.60, -1.45)],
                 TOP + 0.013, "earth_dark")
    _ground_poly(b, "mud_flysheet", [(2.70, 1.45), (4.55, 1.10), (5.60, 2.80), (5.35, 4.55), (3.35, 4.55), (2.65, 3.15)],
                 TOP + 0.013, "earth_dark")
    _ground_poly(b, "mud_muster", [(-5.25, 2.30), (-3.20, 2.55), (-2.95, 4.70), (-5.45, 4.85)],
                 TOP + 0.012, "earth_dark")
    # 干草散铺（不规则多边形）
    for k, pts in enumerate(([(-4.90, -0.70), (-3.95, -0.95), (-3.45, -0.15), (-4.55, 0.20)],
                             [(2.40, 0.35), (3.55, 0.15), (3.90, 1.15), (2.75, 1.40)],
                             [(0.90, 2.55), (2.20, 2.35), (2.45, 3.55), (1.15, 3.75)],
                             [(-1.55, -0.55), (-0.35, -0.75), (0.10, 0.10), (-1.15, 0.25)])):
        _ground_poly(b, "straw_patch_%d" % k, pts, TOP + 0.018, "straw")
    # 入口/火塘旁不规则木板（3 组）
    for k, (cx, cy, ww, dd, rz) in enumerate(((-3.72, -0.82, 0.86, 0.26, 6), (-3.25, -0.46, 0.92, 0.27, -4),
                                               (-2.72, -0.92, 0.72, 0.24, 8), (-3.58, 4.78, 0.90, 0.26, -5),
                                               (-2.92, 4.62, 0.82, 0.25, 7), (1.58, 2.28, 0.92, 0.25, -8),
                                               (2.08, 2.58, 0.88, 0.24, 5), (0.55, 3.65, 0.80, 0.24, -4))):
        b.boxz("camp_plank_%d" % k, cx, cy, TOP - 0.01, TOP + 0.050, ww, dd, "wood_mid", rot=(0, 0, D(rz)))

    # ---------------- 公共火塘：石圈 + 炭火 + 铁三脚架吊锅 ----------------
    HX, HY = 0.25, 0.95
    for k in range(9):
        a = D(k * 40 + 8)
        rr = 0.84 + (0.05 if k % 2 else 0.0)
        b.box("hearth_stone_%d" % k, (HX + math.cos(a) * rr, HY + math.sin(a) * rr, TOP + 0.105),
              (0.40, 0.28, 0.23 + (0.04 if k % 3 == 0 else 0.0)), "stone_mid",
              rot=(D((k * 7) % 9 - 4), 0, a + D(90)))
    _ground_disc(b, "hearth_ash", HX, HY, 0.64, TOP + 0.075, "coal", segs=10)
    for k, (dx, dy, dz, mat, rz) in enumerate(((0.0, 0.0, 0.0, "ember", 10), (0.25, -0.08, 0.02, "ember", 35),
                                                (-0.19, 0.17, 0.03, "flame_in", 20), (-0.05, -0.25, 0.01, "ember", -20),
                                                (0.14, 0.22, -0.01, "glow", 50))):
        b.box("hearth_coal_%d" % k, (HX + dx, HY + dy, TOP + 0.105 + dz), (0.21, 0.14, 0.10), mat, rot=(0.08 * k, 0.1, D(rz)))
    # 三脚铁架 + 吊锅
    apex = (HX, HY, TOP + 1.92)
    for k in range(3):
        a = D(30 + k * 120)
        foot = (HX + math.cos(a) * 0.98, HY + math.sin(a) * 0.98, TOP + 0.03)
        b.beam("hearth_tripod_%d" % k, foot, (HX + math.cos(a) * 0.12, HY + math.sin(a) * 0.12, TOP + 1.88),
               0.075, 0.075, "iron")
    b.tube_band_z("hearth_tripod_ring", HX, HY, 0.33, 0.40, TOP + 1.28, TOP + 1.35, 8, "iron")
    b.beam("hearth_chain", (HX, HY, TOP + 1.90), (HX, HY, TOP + 1.36), 0.05, 0.05, "iron")
    b.beam("hearth_hook", (HX, HY, TOP + 1.36), (HX, HY, TOP + 1.24), 0.055, 0.055, "iron")
    b.lathe("hearth_pot", [(0.30, TOP + 0.80, HX, HY), (0.37, TOP + 0.89, HX, HY), (0.38, TOP + 1.10, HX, HY),
                           (0.34, TOP + 1.24, HX, HY), (0.28, TOP + 1.25, HX, HY), (0.26, TOP + 1.16, HX, HY)], 8, "iron")
    b.vcyl("hearth_pot_handle", HX, HY, TOP + 1.22, TOP + 1.42, 0.035, 6, "iron")
    b.flat_disc("hearth_stew", (HX, HY, TOP + 1.165), 0.26, 0.01, 8, "glass_amber")
    # 火塘边原木凳 / 短木墩
    b.cyl_between("hearth_bench_a", (-1.02, 1.42, TOP + 0.22), (-0.10, 1.62, TOP + 0.22), 0.21, 8, "wood_mid")
    b.cyl_between("hearth_bench_b", (0.92, 2.02, TOP + 0.20), (1.78, 1.78, TOP + 0.20), 0.20, 8, "wood_mid")
    b.vcyl("hearth_stump", 1.36, 0.30, TOP, TOP + 0.42, 0.25, 8, "wood_dark")
    for k, (dx, dy, rz) in enumerate(((0.02, 0.0, 8), (0.24, 0.10, -5), (0.12, -0.20, 15))):
        b.box("hearth_log_%d" % k, (1.10 + dx, -0.10 + dy, TOP + 0.12 + (0.06 if k == 2 else 0)), (0.62, 0.13, 0.13),
              "wood_warm", rot=(0, 0, D(rz)))
    # 火塘旁矮木凳 ×2 + 备用柴堆 + 长柄汤勺（生活痕迹，不占射击/集会中心）
    for i, (sx, sy, rz) in enumerate(((-0.58, 2.08, 14.0), (1.52, 0.62, -12.0))):
        b.box("camp_stool_seat_%d" % i, (sx, sy, TOP + 0.36), (0.46, 0.38, 0.07), "wood_warm", rot=(0, 0, D(rz)))
        for k, (ox, oy) in enumerate(((-0.16, -0.12), (0.16, -0.12), (0.0, 0.15))):
            px, py = sx + ox * math.cos(D(rz)) - oy * math.sin(D(rz)), sy + ox * math.sin(D(rz)) + oy * math.cos(D(rz))
            b.boxz("camp_stool_leg_%d_%d" % (i, k), px, py, TOP, TOP + 0.34, 0.07, 0.07, "wood_mid")
    for k, (dx, dy, dz, rz) in enumerate(((0.0, 0.0, 0.0, 4.0), (0.02, 0.24, 0.0, -3.0), (0.16, 0.11, 0.0, 8.0),
                                          (0.10, 0.06, 0.16, -6.0))):
        b.cyl_between("camp_firewood_%d" % k, (1.52 + dx - 0.34, 1.62 + dy, TOP + 0.13 + dz),
                      (1.52 + dx + 0.34, 1.62 + dy + 0.04, TOP + 0.13 + dz), 0.10, 6, "wood_warm" if k != 2 else "wood_mid")
    b.beam("hearth_ladle_handle", (HX + 0.40, HY + 0.12, TOP + 1.14), (HX + 0.82, HY + 0.30, TOP + 1.70), 0.045, 0.045, "wood_warm")
    b.box("hearth_ladle_cup", (HX + 0.35, HY + 0.10, TOP + 1.10), (0.14, 0.13, 0.13), "iron", rot=(0, D(30), D(20)))

    # ---------------- 帐 1：主双杆脊帐（后左，开口朝火塘，帆布拉垂） ----------------
    MRX = -3.55
    MR0 = (MRX, -5.08, 3.44)
    MR1 = (MRX, -1.24, 3.44)
    ME_Z = TOP + 0.12
    ME_L0, ME_L1 = (-5.42, -5.08, ME_Z), (-5.42, -1.24, ME_Z)
    ME_R0, ME_R1 = (-1.68, -5.08, ME_Z), (-1.68, -1.24, ME_Z)
    BP.build_tensioned_canvas_tent(b, "tent_main", MR0, MR1, ME_L0, ME_L1, ME_R0, ME_R1,
                                   mat="canvas_light", thick=0.040, sag=0.15, ridge_sag=0.09,
                                   cols=3, rows=4, wave=0.028, phase=0.4)
    # 主帐两侧落地蓝布裙边 + 金线（征召营统一配发帆布，不改变以帆布为主的判断）
    for sx, tag in ((-1, "l"), (1, "r")):
        ex = MRX + sx * 1.90
        b.beam("tent_main_hem_" + tag, (ex, -5.06, TOP + 0.115), (ex, -1.26, TOP + 0.115), 0.055, 0.205, "team", up="Z")
        b.beam("tent_main_hem_trim_" + tag, (ex, -5.06, TOP + 0.232), (ex, -1.26, TOP + 0.232), 0.068, 0.038,
               "team_trim", up="Z")
    # 后山墙封闭 + 内部深色背板 / 地面 / 铺盖
    b.prism_tri_y("tent_main_back", MRX, -5.08, 0.07, ME_Z - 0.02, 3.68, 3.34, "canvas_dark")
    b.prism_tri_y("tent_main_inner_back", MRX, -4.72, 0.06, TOP + 0.13, 3.00, 2.38, "earth_dark")
    b.boxz("tent_main_inner_floor", MRX, -3.15, TOP + 0.02, TOP + 0.085, 2.82, 2.96, "earth_dark")
    b.cyl_between("tent_main_bedroll", (MRX - 1.06, -4.36, TOP + 0.22), (MRX - 1.02, -2.72, TOP + 0.22), 0.25, 8,
                  "canvas_dark")
    b.cyl_between("tent_main_bedroll2", (MRX - 0.62, -4.28, TOP + 0.47), (MRX - 0.60, -3.10, TOP + 0.47), 0.21, 8,
                  "team")
    b.boxz("tent_main_chest", MRX + 0.82, -4.08, TOP, TOP + 0.54, 0.72, 0.56, "wood_mid", rot=(0, 0, D(8)))
    # 前门襟：向两侧掀开的两片帆布（中间留出可见内腔的三角开口）
    left_flap = [(MRX, 3.36), (-5.32, 0.40), (-4.44, 0.42), (-4.26, 1.02), (-4.14, 1.98), (-3.92, 2.74)]
    right_flap = [(MRX, 3.36), (-2.82, 2.18), (-2.58, 1.12), (-2.32, 0.44), (-1.78, 0.40), (-1.74, 0.72)]
    b.extrude("tent_main_flap_l", left_flap, "Y", 0.06, (0.0, 0.0), "canvas_flax", offset=-1.285)
    b.extrude("tent_main_flap_r", right_flap, "Y", 0.06, (0.0, 0.0), "canvas_flax", offset=-1.285)
    # 门襟蓝布系带 + 金扣
    _canvas_tie(b, "tent_main_tie_l", (-4.52, -1.24, 1.74), (0.42, 0.075, 0.15), rot_z=18, mat="team")
    _canvas_tie(b, "tent_main_tie_l_g", (-4.75, -1.235, 1.76), (0.06, 0.085, 0.18), rot_z=18, mat="team_trim")
    _canvas_tie(b, "tent_main_tie_r", (-2.56, -1.24, 1.68), (0.40, 0.075, 0.15), rot_z=-22, mat="team")
    _canvas_tie(b, "tent_main_tie_r_g", (-2.36, -1.235, 1.60), (0.06, 0.085, 0.18), rot_z=-22, mat="team_trim")
    # 脊顶蓝色帆布压带（两条坡面上缘，带垂度，保持帆布为主）
    band_drop = 0.30 / 1.87 * (3.44 - ME_Z)
    for sx, tag in ((1, "l"), (-1, "r")):
        br0 = (MRX, -5.00, 3.47)
        br1 = (MRX, -1.32, 3.47)
        be0 = (MRX + sx * 0.34, -5.00, 3.47 - band_drop)
        be1 = (MRX + sx * 0.34, -1.32, 3.47 - band_drop)
        BP.build_canvas_slope(b, "tent_main_ridgeband_" + tag, (br0, br1), (be0, be1), "team",
                              cols=1, rows=4, sag=0.018, thick=0.024, ridge_sag=0.092, wave=0.0)
    # 两根可见脊杆（高出帆布，带金顶）+ 四角/侧拉绳与地钉
    for k, (py, pz) in enumerate(((-5.20, 3.66), (-1.12, 3.66))):
        b.boxz("tent_main_pole_%d" % k, MRX, py, TOP, pz, 0.14, 0.14, "wood_dark")
        b.box("tent_main_pole_cap_%d" % k, (MRX, py, pz + 0.10), (0.18, 0.18, 0.18), "gold", rot=(D(45), 0, D(45)))
        b.boxz("tent_main_pole_foot_%d" % k, MRX, py, TOP, TOP + 0.16, 0.32, 0.32, "stone_mid")
    _campline(b, "tent_main_guy_f", (MRX, -1.14, 3.60), (MRX, -0.42, TOP + 0.10))
    _tent_stake(b, "tent_main_stake_f", MRX, -0.36, TOP + 0.26)
    _campline(b, "tent_main_guy_b", (MRX, -5.18, 3.60), (MRX, -5.68, TOP + 0.10))
    _tent_stake(b, "tent_main_stake_b", MRX, -5.72, TOP + 0.26)
    for k, (sx, yy) in enumerate(((-1, -3.15), (1, -3.15), (-1, -1.75), (1, -4.95))):
        ex = MRX + sx * 1.87
        _campline(b, "tent_main_side_guy_%d" % k, (ex, yy, ME_Z + 0.04), (ex + sx * 0.42, yy, TOP + 0.10))
        _tent_stake(b, "tent_main_side_stake_%d" % k, ex + sx * 0.44, yy, TOP + 0.26)

    # ---------------- 帐 2：低矮三角睡帐（后右，横脊，端面朝 +X 开） ----------------
    SRY = -3.50
    SR0, SR1 = (2.28, SRY, 2.10), (5.36, SRY, 2.10)
    SE_Z = TOP + 0.11
    BP.build_tensioned_canvas_tent(b, "tent_small", SR0, SR1, (2.28, -2.22, SE_Z), (5.36, -2.22, SE_Z),
                                   (2.28, -4.78, SE_Z), (5.36, -4.78, SE_Z), mat="canvas_flax", thick=0.040,
                                   sag=0.095, ridge_sag=0.055, cols=3, rows=3, wave=0.020, phase=1.2)
    for sy, tag in ((-1, "front"), (1, "back")):
        ey = SRY + sy * 1.30
        b.beam("tent_small_hem_" + tag, (2.30, ey, TOP + 0.115), (5.36, ey, TOP + 0.115), 0.055, 0.205, "team", up="Z")
        b.beam("tent_small_hem_trim_" + tag, (2.30, ey, TOP + 0.232), (5.36, ey, TOP + 0.232), 0.068, 0.038,
               "team_trim", up="Z")
    b.prism_tri_x("tent_small_back", 2.30, 0.07, SRY, SE_Z, 2.50, 1.72, "canvas_dark")
    # 帐内深色背板 + 铺盖（从 +X 开口可见）
    b.prism_tri_x("tent_small_inner_back", 4.80, 0.06, SRY, TOP + 0.12, 2.12, 1.36, "earth_dark")
    b.boxz("tent_small_inner_floor", 4.30, SRY, TOP + 0.02, TOP + 0.085, 1.72, 1.92, "earth_dark")
    b.cyl_between("tent_small_bedroll", (4.12, SRY - 0.72, TOP + 0.23), (4.16, SRY + 0.66, TOP + 0.23), 0.24, 8,
                  "canvas_light")
    b.cyl_between("tent_small_blanket", (4.42, SRY - 0.52, TOP + 0.22), (4.44, SRY + 0.44, TOP + 0.22), 0.25, 8,
                  "canvas_dark")
    # 前开口蓝布卷边 / 系带
    b.beam("tent_small_edge_trim", (5.36, SRY, 2.09), (5.38, -2.28, SE_Z + 0.05), 0.11, 0.045, "team")
    _canvas_tie(b, "tent_small_tie", (5.39, -2.62, 1.10), (0.065, 0.34, 0.15), rot_z=-8, mat="team")
    _canvas_tie(b, "tent_small_tie_g", (5.40, -2.42, 1.02), (0.075, 0.06, 0.18), rot_z=-8, mat="team_trim")
    # 低矮支撑杆 + 拉绳
    for k, (py, lean) in enumerate(((SRY, 0.0), (-2.32, 0.04), (-4.68, -0.04))):
        b.boxz("tent_small_pole_%d" % k, 5.42, py, TOP, 2.16 if k == 0 else 1.40, 0.09, 0.09, "wood_dark",
               rot=(0, D(lean * 100), 0))
    _campline(b, "tent_small_guy", (5.38, SRY, 2.06), (5.76, SRY, TOP + 0.10))
    _tent_stake(b, "tent_small_stake", 5.80, SRY, TOP + 0.24)
    for k, (sx, sy) in enumerate(((2.35, -2.26), (2.35, -4.74), (5.28, -4.70))):
        _campline(b, "tent_small_corner_guy_%d" % k,
                  (sx + (0.0 if sx < 3 else 0.10), sy, SE_Z + 0.06),
                  (sx + (0.0 if sx < 3 else 0.34), sy + (-0.30 if sy > -3.5 else -0.28), TOP + 0.10))
        _tent_stake(b, "tent_small_corner_stake_%d" % k, sx + (0.0 if sx < 3 else 0.34),
                    sy + (-0.30 if sy > -3.5 else -0.28), TOP + 0.24)

    # ---------------- 帐 3：不对称单坡飞布/披棚（前右，高杆 + 低地钉） ----------------
    FH0, FH1 = (2.92, 1.15, 2.70), (2.92, 4.18, 2.70)
    FL0, FL1 = (5.86, 1.48, 1.42), (5.86, 4.36, 1.28)
    BP.build_canvas_slope(b, "tent_fly_sheet", (FH0, FH1), (FL0, FL1), "canvas_dark",
                          cols=3, rows=4, sag=0.145, thick=0.040, ridge_sag=0.0, wave=0.032, phase=0.8)
    # 高杆 ×2 + 横脊杆（直接承托帆布高边）
    for k, (py, pz) in enumerate(((1.24, 2.86), (4.08, 2.86))):
        b.boxz("tent_fly_pole_%d" % k, 3.02, py, TOP, pz, 0.14, 0.14, "wood_dark")
        b.boxz("tent_fly_pole_foot_%d" % k, 3.02, py, TOP, TOP + 0.15, 0.32, 0.32, "stone_mid")
    b.beam("tent_fly_ridgepole", (2.99, 1.05, 2.72), (2.99, 4.24, 2.72), 0.11, 0.11, "wood_dark", up="Z")
    # 低边地钉 + 拉绳（每角都确实接到地钉/石，避免悬空）
    for k, (px, py) in enumerate(((5.94, 1.52), (5.94, 4.42), (2.98, 1.00), (2.98, 4.26))):
        _tent_stake(b, "tent_fly_stake_%d" % k, px, py, TOP + 0.34 if k >= 2 else TOP + 0.26)
    _campline(b, "tent_fly_rope_low_a", FL0, (5.92, 1.52, TOP + 0.28))
    _campline(b, "tent_fly_rope_low_b", FL1, (5.92, 4.40, TOP + 0.26))
    _campline(b, "tent_fly_rope_high_a", FH0, (2.98, 1.02, TOP + 0.28))
    _campline(b, "tent_fly_rope_high_b", FH1, (2.98, 4.24, TOP + 0.28))
    # 脊侧蓝金布垂边（挂在横脊杆下）
    prof = [(-0.0, 0.0), (1.55, 0.0), (1.55, -0.30), (1.28, -0.22), (1.03, -0.34), (0.76, -0.22),
            (0.50, -0.34), (0.25, -0.22), (0.0, -0.30)]
    b.extrude("tent_fly_valance", prof, "X", 0.05, (1.45, 2.68), "team", offset=2.95)
    b.beam("tent_fly_valance_trim", (2.99, 1.45, 2.70), (2.99, 3.00, 2.70), 0.055, 0.06, "team_trim", up="Z")
    # 棚下：补给凳 + 毛毯卷 + 木桶 + 柴堆
    b.boxz("tent_fly_bench_top", 4.36, 2.55, TOP + 0.72, TOP + 0.82, 1.22, 0.58, "wood_warm")
    for k, (lx, ly) in enumerate(((3.86, 2.32), (4.86, 2.32), (3.86, 2.78), (4.86, 2.78))):
        b.boxz("tent_fly_bench_leg_%d" % k, lx, ly, TOP, TOP + 0.74, 0.11, 0.11, "wood_mid")
    b.cyl_between("tent_fly_roll_a", (3.98, 2.44, TOP + 1.00), (4.64, 2.36, TOP + 1.00), 0.21, 8, "canvas_light")
    b.cyl_between("tent_fly_roll_b", (4.06, 2.68, TOP + 0.99), (4.74, 2.66, TOP + 0.99), 0.19, 8, "team")
    b.box("tent_fly_roll_tie", (4.32, 2.38, TOP + 1.00), (0.09, 0.46, 0.46), "leather", rot=(0, 0, D(-4)))
    _simple_barrel(b, "tent_fly_bucket_barrel", 4.92, 3.72, TOP, h=0.82, r=0.31, segs=7, mat="wood_warm",
                   band="iron", phase=0.2)
    for k, (dx, dy, rz) in enumerate(((0.0, 0.0, 6), (0.05, 0.28, -4), (0.16, 0.14, 12))):
        b.cyl_between("tent_fly_firewood_%d" % k, (4.12 + dx, 1.72 + dy, TOP + 0.17 + (0.17 if k == 2 else 0)),
                      (4.72 + dx, 1.82 + dy, TOP + 0.17 + (0.17 if k == 2 else 0)), 0.115, 6, "wood_warm")
    build_round_shield(b, "tent_fly_spare_shield", (4.58, 2.98, TOP + 0.52), 0.42, "team", "wood_dark", "gold",
                       trim_mat="team_trim", segs=8, tilt=64.0, yaw=-12.0, thick=0.09)

    # ---------------- 前左：粗糙长矛捆 + 错配盾牌 + 征召队旗 ----------------
    SX, SY = -4.42, 3.52
    # 交叉支撑杆 + 中央短桩
    b.boxz("spear_stack_post", SX + 0.10, SY - 0.12, TOP, TOP + 2.86, 0.14, 0.14, "wood_dark")
    b.beam("spear_stack_cross_a", (SX - 0.86, SY - 0.12, TOP + 0.42), (SX + 0.92, SY - 0.12, TOP + 2.06),
           0.11, 0.11, "wood_mid")
    b.beam("spear_stack_cross_b", (SX + 0.86, SY - 0.12, TOP + 0.42), (SX - 0.86, SY - 0.12, TOP + 2.06),
           0.11, 0.11, "wood_mid")
    spear_tips = []
    for k in range(7):
        a = D(k * 51 + 10)
        r = 0.46 + (0.08 if k % 2 else 0.0)
        butt = (SX + math.cos(a) * r, SY + math.sin(a) * r * 0.72, TOP + 0.03)
        tip = (SX + 0.10 + math.cos(a) * 0.28, SY - 0.10 + math.sin(a) * 0.20, TOP + 2.55 + 0.08 * (k % 3))
        b.beam("militia_spear_%d" % k, butt, tip, 0.055, 0.055, "wood_warm" if k % 3 else "wood_mid")
        nv = (Vector(tip) - Vector(butt)).normalized()
        b.taper("militia_spear_head_%d" % k, tip, tuple(Vector(tip) + nv * 0.42), 0.14, 0.020, 0.060, 0.020, "iron")
        b.beam("militia_spear_collar_%d" % k, tuple(Vector(tip) - nv * 0.05), tuple(Vector(tip) + nv * 0.03),
               0.085, 0.085, "gold")
        spear_tips.append(Vector(tip))
        if k in (1, 5):
            base_c = Vector(tip) - nv * 0.52
            tri = [tuple(base_c), tuple(base_c - nv * 0.34), tuple(base_c + Vector((0.34, -0.06, 0.12)))]
            vv = [tuple(Vector(t) + Vector((0, 0.022, 0))) for t in tri] + [tuple(Vector(t) - Vector((0, 0.022, 0))) for t in tri]
            ff = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
            b.add(BP.L.mesh_obj("MC_spear_rag_%d" % k, vv, ff, b.m("team")), "spear_rag_%d" % k)
    # 三面错配盾牌（两圆一鸢）
    build_round_shield(b, "muster_shield_a", (-5.02, 4.55, TOP + 0.56), 0.47, "team", "wood_dark", "gold",
                       trim_mat="team_trim", segs=8, tilt=20.0, yaw=14.0, planks=False, thick=0.10)
    build_round_shield(b, "muster_shield_b", (-3.98, 4.72, TOP + 0.52), 0.44, "wood_warm", "wood_dark", "iron",
                       trim_mat="team_trim", segs=8, tilt=22.0, yaw=-10.0, planks=True, cross_band="team", thick=0.10)
    kite = [(-0.44, 0.52), (0.44, 0.52), (0.42, 0.12), (0.0, -0.62), (-0.42, 0.12)]
    b.extrude("muster_shield_kite", kite, "Y", 0.10, (-4.52, TOP + 0.66), "wood_mid", offset=4.42)
    b.extrude("muster_shield_kite_band", [(-0.12, 0.50), (0.12, 0.50), (0.12, -0.42), (0.0, -0.58), (-0.12, -0.42)],
              "Y", 0.045, (-4.52, TOP + 0.66), "team", offset=4.49)
    b.box("muster_shield_kite_boss", (-4.52, 4.54, TOP + 0.80), (0.18, 0.08, 0.18), "gold", rot=(0, D(45), 0))
    # 征召尖尾队旗（左前角高杆，蓝金主旗）
    PX, PY = -5.72, 4.92
    b.boxz("militia_banner_pole", PX, PY, TOP, TOP + 5.20, 0.13, 0.13, "wood_dark")
    b.box("militia_banner_finial", (PX, PY, TOP + 5.32), (0.20, 0.20, 0.20), "gold", rot=(D(45), 0, D(45)))
    _flag_xz(b, "militia_banner_flag", PX, PY, TOP + 5.08, 1.62, 0.86, dir_x=1, notch=0.34)
    prof = [(0.0, 0.0), (0.62, 0.0), (0.48, -0.34), (0.0, -0.48)]
    b.extrude("militia_banner_second", prof, "Y", 0.05, (PX + 0.57, 4.90), "team_trim", offset=PY)
    # 营地后左角小号征召旗（平衡后部剪影，同时补足阵营色面积）
    BX2, BY2 = -5.96, -5.26
    b.boxz("militia_rear_pole", BX2, BY2, TOP, TOP + 4.92, 0.11, 0.11, "wood_dark")
    b.box("militia_rear_cap", (BX2, BY2, TOP + 5.02), (0.17, 0.17, 0.17), "gold", rot=(D(45), 0, D(45)))
    _flag_xz(b, "militia_rear_flag", BX2, BY2, TOP + 4.80, 1.14, 0.68, dir_x=1, notch=0.34)
    # 前右小旗（呼应构图，不抢主旗）
    RX, RY = 5.62, 5.06
    b.boxz("militia_pennant_pole", RX, RY, TOP, TOP + 3.85, 0.10, 0.10, "wood_dark")
    b.box("militia_pennant_cap", (RX, RY, TOP + 3.94), (0.16, 0.16, 0.16), "gold", rot=(D(45), 0, D(45)))
    _flag_xz(b, "militia_pennant", RX, RY, TOP + 3.74, 1.10, 0.52, dir_x=-1, notch=0.34)

    # ---------------- 几段短实用木栏（不围合、不挡火塘） ----------------
    _small_fence_x(b, "camp_fence_l", -6.02, -1.85, -0.15, n_posts=3, h=0.82)
    build_fence_segment(b, "camp_fence_fl", (-5.30, 5.55), (-3.95, 5.55), TOP, h=0.82, n_posts=2,
                        mat="wood_mid", rail_mat="wood_warm")
    _small_fence_x(b, "camp_fence_r", 5.95, -5.25, -3.75, n_posts=2, h=0.82)

    # 小灯：主帐门侧落地灯杆 + 横臂悬灯（有实体支撑，克制自发光）
    b.boxz("camp_lantern_post", -1.40, -0.72, TOP, TOP + 1.96, 0.09, 0.09, "wood_dark")
    b.boxz("camp_lantern_post_foot", -1.40, -0.72, TOP, TOP + 0.12, 0.24, 0.24, "stone_mid")
    b.beam("camp_lantern_arm", (-1.40, -0.72, TOP + 1.86), (-1.06, -0.72, TOP + 1.86), 0.055, 0.055, "iron")
    b.beam("camp_lantern_hook", (-1.11, -0.72, TOP + 1.86), (-1.11, -0.72, TOP + 1.80), 0.030, 0.030, "iron")
    build_lantern(b, "camp_lantern", -1.11, -0.72, TOP + 1.46, size=0.19, h=0.25)

    return b


# ===========================================================================
# 03. 骑士营 / KNIGHT CAMP —— L 形低马厩 + 三开间开放马厩 + 开放庭院与静态战马
# ===========================================================================

def _knight_crest(b, name, x0, y0, z0, s=0.56):
    """紧凑型战马纹章（盾底层 + 简化马头剪影 + 金辔头），作为入口次级标识。"""
    def prof(pts):
        return [(u * s, v * s) for u, v in pts]
    shield = [(-0.82, 0.80), (0.82, 0.80), (0.80, 0.02), (0.0, -0.96), (-0.80, 0.02)]
    for tag, sc, thick, off, mat in (("stone", 1.16, 0.18, 0.10, "stone_mid"),
                                      ("gold", 1.04, 0.10, 0.21, "team_trim"),
                                      ("blue", 0.92, 0.11, 0.30, "team")):
        b.extrude(name + "_" + tag, prof([(u * sc, v * sc) for u, v in shield]), "Y", thick * s,
                  (x0, z0), mat, offset=y0 + off * s)
    # 马头侧影（面朝 +X，深度向前凸出 0.55 s）
    head = [(-0.58, -0.96), (0.05, -0.96), (0.10, -0.50), (0.36, -0.40), (0.70, -0.42), (0.92, -0.28),
            (0.90, -0.12), (0.56, 0.06), (0.36, 0.42), (0.28, 0.86), (0.05, 0.50), (-0.18, 0.82),
            (-0.28, 0.38), (-0.52, 0.08), (-0.68, -0.44)]
    b.extrude(name + "_head", prof(head), "Y", 0.74 * s, (x0, z0), "target_ivory", offset=y0 + 0.62 * s)
    # 后颈鬃毛（深色，在盾面上压住头颈后缘）
    mane = [(-0.74, 0.46), (-0.38, 0.34), (-0.16, 0.46), (-0.26, 0.02), (-0.18, -0.44), (-0.46, -0.34),
            (-0.72, -0.66), (-0.80, -0.10)]
    b.extrude(name + "_mane", prof(mane), "Y", 0.42 * s, (x0, z0), "horse_dark", offset=y0 + 0.52 * s)
    # 颊部亮面 + 深色鼻孔/眼
    b.box(name + "_eye", (x0 + 0.16 * s, y0 + 1.00 * s, z0 + 0.25 * s), (0.11 * s, 0.05 * s, 0.11 * s), "void",
          rot=(0, D(45), 0))
    b.box(name + "_noseband", (x0 + 0.68 * s, y0 + 0.995 * s, z0 - 0.26 * s), (0.11 * s, 0.05 * s, 0.56 * s),
          "gold", rot=(0, D(-24), 0))


def _saddle_stand(b, name, x, y, z0, yaw=0.0):
    """木鞍架 + 鞍座侧影 + 蓝金鞍毯（默认朝 +Y）。"""
    b.beam(name + "_leg_a_f", (x - 0.34, y + 0.28, z0 + 0.02), (x + 0.32, y + 0.28, z0 + 0.90), 0.085, 0.075, "wood_mid")
    b.beam(name + "_leg_b_f", (x + 0.34, y + 0.28, z0 + 0.02), (x - 0.32, y + 0.28, z0 + 0.90), 0.085, 0.075, "wood_mid")
    b.beam(name + "_leg_a_b", (x - 0.34, y - 0.28, z0 + 0.02), (x + 0.32, y - 0.28, z0 + 0.90), 0.085, 0.075, "wood_mid")
    b.beam(name + "_leg_b_b", (x + 0.34, y - 0.28, z0 + 0.02), (x - 0.32, y - 0.28, z0 + 0.90), 0.085, 0.075, "wood_mid")
    b.beam(name + "_rail", (x, y - 0.46, z0 + 0.94), (x, y + 0.46, z0 + 0.94), 0.11, 0.10, "wood_dark", up="Z")
    b.boxz(name + "_blanket", x, y, z0 + 0.93, z0 + 1.02, 0.68, 1.04, "team")
    # 侧垂蓝毯
    for sx in (-1, 1):
        b.boxz(name + "_blanket_side", x + sx * 0.345, y, z0 + 0.62, z0 + 1.00, 0.045, 0.92, "team")
    prof = [(-0.44, 1.00), (-0.50, 1.36), (-0.38, 1.33), (-0.20, 1.08), (0.08, 1.04), (0.28, 1.14),
            (0.35, 1.40), (0.48, 1.36), (0.46, 1.00), (0.34, 0.95), (-0.34, 0.95)]
    pts = [(y + py, z0 + pz) for py, pz in prof]
    b.extrude(name + "_saddle", pts, "X", 0.56, (0.0, 0.0), "leather", offset=x)
    b.box(name + "_pommel", (x, y + 0.42, z0 + 1.38), (0.62, 0.09, 0.085), "gold")
    b.box(name + "_cantle", (x, y - 0.44, z0 + 1.355), (0.62, 0.09, 0.085), "gold")


def _lance_bundle(b, name, cx, cy, z0, n=5):
    """入口成组斜倚长枪：蓝白分段杆 + 金枪尖 + 小三角枪旗（束状剪影）。"""
    b.boxz(name + "_butt_ring", cx, cy, z0, z0 + 0.17, 0.96, 0.82, "stone_mid")
    for k in range(n):
        a = D(k * 72 + 18)
        r = 0.28
        butt = Vector((cx + math.cos(a) * r, cy + math.sin(a) * r * 0.8, z0 + 0.05))
        tip = Vector((cx + math.cos(a) * 0.50 - 0.12, cy + math.sin(a) * 0.36 - 0.20, z0 + 4.55 + 0.18 * (k % 3)))
        d = (tip - butt).normalized()
        ln = (tip - butt).length
        segs = ((0.00, 0.42, 0.076, "wood_warm"), (0.42, 0.74, 0.076, "team"),
                (0.74, 0.90, 0.070, "target_ivory"))
        for j, (t0, t1, rr, mm) in enumerate(segs):
            p0 = butt + d * (ln * t0)
            p1 = butt + d * (ln * t1)
            b.beam("%s_shaft_%d_%d" % (name, k, j), tuple(p0), tuple(p1), rr * 1.15, rr, mm)
        c0 = butt + d * (ln * 0.90)
        b.taper("%s_tip_%d" % (name, k), tuple(c0), tuple(c0 + d * 0.72), 0.17, 0.020, 0.16, 0.020,
                "gold")
        if k in (0, 2):
            fc = c0 + d * 0.16
            tri = [tuple(fc + Vector((0.0, 0.03, 0.0))), tuple(fc + d * 0.44 + Vector((0.0, 0.03, 0.0))),
                   tuple(fc + Vector((0.0, 0.03, -0.46)))]
            vv = [tuple(Vector(t) + Vector((0, 0.018, 0))) for t in tri] + [tuple(Vector(t) - Vector((0, 0.018, 0))) for t in tri]
            ff = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
            b.add(BP.L.mesh_obj("KS_%s_flag_%d" % (name, k), vv, ff, b.m("team" if k == 0 else "team_trim")),
                  "%s_flag_%d" % (name, k))


def build_knight_stables_r1():
    """R1 旧版（L 形单坡棚 + 单马展示圈）；保留为对照实现，R2 入口见 build_knight_stables。"""
    b = ArchBuilder("骑士营", "KS")
    TOP = build_grounded_courtyard(
        b, -7.00, 7.00, -6.10, 6.10, top=0.22, thick=0.22, earth_inset=0.26,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------- 地面：开敞演武院 + 椭圆形沙圈跑道 + 磨损土 ----------------
    _ground_ring(b, "exercise_ring", 1.28, 1.30, 2.86, 3.14, TOP + 0.016, "sand", segs=22)
    _ground_disc(b, "yard_worn_patch", 1.20, 1.25, 1.62, TOP + 0.012, "earth_dark", segs=10, phase=0.3)
    _ground_poly(b, "gate_path", [(-4.22, 5.70), (-2.62, 5.70), (-2.30, 4.15), (-3.85, 4.05)], TOP + 0.013, "sand")
    _ground_poly(b, "stable_apron", [(-3.40, -3.35), (2.70, -3.35), (2.30, -2.68), (-3.25, -2.68)], TOP + 0.014, "earth_dark")
    _ground_poly(b, "wing_apron", [(-3.42, -1.35), (-2.72, -1.15), (-2.72, 1.05), (-3.42, 1.15)], TOP + 0.014, "earth_dark")

    # ================= L 形低矮马厩：连续后翼 + 短垂直翼 =================
    RZ = 0.74
    # ---- 后翼（沿 X 连续，屋檐前高后低单坡） ----
    RW_X0, RW_X1 = -6.25, 2.75
    RW_Y0, RW_Y1 = -5.86, -3.56
    # 后墙 + 右端墙 + 左角填充（不使用整圈墙，避免封住开间）
    b.boxz("rear_back_wall", (RW_X0 + RW_X1) * 0.5, -5.79, RZ - 0.04, 3.02, 9.0, 0.14, "limestone")
    b.boxz("rear_end_wall", 2.68, (RW_Y0 + RW_Y1) * 0.5, RZ - 0.04, 3.42, 0.14, 2.30, "limestone")
    b.boxz("rear_pier_right", 2.30, RW_Y1, RZ - 0.02, 3.46, 0.82, 0.22, "limestone")
    b.boxz("rear_pier_left", -3.42, RW_Y1, RZ - 0.02, 3.50, 0.46, 0.22, "limestone")
    # 石基（前 / 右 / 后三面）
    b.boxz("rear_plinth_f", -1.75, RW_Y1 + 0.02, TOP, RZ + 0.04, 9.04, 0.26, "limestone_mid")
    b.boxz("rear_plinth_b", -1.75, RW_Y0 - 0.02, TOP, RZ + 0.04, 9.04, 0.26, "limestone_mid")
    b.boxz("rear_plinth_r", 2.80, (RW_Y0 + RW_Y1) * 0.5, TOP, RZ + 0.04, 0.26, 2.56, "limestone_mid")
    b.boxz("rear_plinth_cap_r", 2.80, (RW_Y0 + RW_Y1) * 0.5, RZ - 0.04, RZ + 0.10, 0.34, 2.62, "limestone")
    # 开间 A / B（+Y 朝院子）
    BP.build_open_stable_bay(b, "rear_bay_a", "Y", -1.95, -3.52, 2.20, 1.78, RZ, 3.52,
                             gate_h=1.04, open_top=2.98, gate_mat="team", post_mat="wood_dark",
                             rail_mat="wood_warm", iron_mat="iron", recess_mat="void",
                             stall_mat="wood_dark", post_size=0.25, trim_mat="team_trim")
    BP.build_open_stable_bay(b, "rear_bay_b", "Y", 0.55, -3.52, 2.20, 1.78, RZ, 3.52,
                             gate_h=1.04, open_top=2.98, gate_mat="team", post_mat="wood_dark",
                             rail_mat="wood_warm", iron_mat="iron", recess_mat="void",
                             stall_mat="wood_dark", post_size=0.25, trim_mat="team_trim")
    # 后翼右端封闭间小拱窗（暖光）
    _lancet_side_x(b, "rear_tack_window", 2.75, -4.72, 1.52, 0.62, 1.24, "glass_amber", frame_mat="limestone",
                   recess_mat="roof_edge")
    # 后翼单坡低屋面（前高后低，低矮紧凑，不做山墙住宅）
    rear_roof = [(-6.46, -3.34, 3.72), (3.02, -3.34, 3.72), (3.02, -6.02, 2.96), (-6.46, -6.02, 2.96)]
    b.add(BP.quad_roof_mesh("KS_rear_roof", rear_roof, 0.18, b.m("roof")), "rear_roof")
    b.beam("rear_roof_batten_a", (-6.38, -4.28, 3.478), (2.94, -4.28, 3.478), 0.10, 0.062, "roof_edge", up="Z")
    b.beam("rear_roof_batten_b", (-6.38, -5.20, 3.218), (2.94, -5.20, 3.218), 0.10, 0.062, "roof_edge", up="Z")
    # 前檐厚木额枋 + 露明椽（贴在屋面底皮以下，不穿出屋面）+ 蓝金漆饰带
    b.beam("rear_eave_beam", (-6.40, -3.38, 3.60), (2.98, -3.38, 3.60), 0.24, 0.22, "wood_dark", up="Z")
    b.boxz("rear_fascia_blue", -1.68, -3.50, 3.55, 3.71, 9.24, 0.055, "team")
    b.boxz("rear_fascia_trim", -1.68, -3.535, 3.50, 3.57, 9.26, 0.035, "team_trim")
    for k, rx in enumerate((-5.80, -3.70, -1.60, 0.50, 2.35)):
        b.beam("rear_rafter_%d" % k, (rx, -3.44, 3.43), (rx, -5.92, 2.73), 0.11, 0.14, "wood_dark")

    # ---- 垂直短翼（沿 Y，朝 +X 开放，与后翼共用石基形成 L） ----
    PW_X0, PW_X1 = -6.25, -3.66
    PW_Y0, PW_Y1 = -3.56, 2.36
    b.boxz("wing_back_wall", -6.19, (PW_Y0 + PW_Y1) * 0.5, RZ - 0.04, 3.05, 0.14, 5.86, "limestone")
    b.boxz("wing_end_wall", (PW_X0 + PW_X1) * 0.5, 2.30, RZ - 0.04, 3.42, 2.46, 0.14, "limestone")
    b.boxz("wing_end_front_pier", -3.58, 2.24, RZ - 0.02, 3.48, 0.22, 0.26, "limestone")
    # +X 立面封闭墙段（开间上下两侧）
    b.boxz("wing_solid_front", -3.67, 1.67, RZ - 0.02, 3.46, 0.22, 1.58, "limestone")
    b.boxz("wing_solid_corner", -3.67, -2.45, RZ - 0.02, 3.46, 0.22, 2.20, "limestone")
    # 石基（四面 + 压顶）
    b.boxz("wing_plinth_f", -3.62, (PW_Y0 + PW_Y1) * 0.5, TOP, RZ + 0.04, 0.26, 6.08, "limestone_mid")
    b.boxz("wing_plinth_b", -6.28, (PW_Y0 + PW_Y1) * 0.5, TOP, RZ + 0.04, 0.26, 6.08, "limestone_mid")
    b.boxz("wing_plinth_end", (PW_X0 + PW_X1) * 0.5, 2.40, TOP, RZ + 0.04, 2.82, 0.26, "limestone_mid")
    b.boxz("wing_plinth_cap_end", (PW_X0 + PW_X1) * 0.5, 2.40, RZ - 0.04, RZ + 0.10, 2.88, 0.34, "limestone")
    # 开间 C（+X 朝院子）
    BP.build_open_stable_bay(b, "wing_bay_c", "X", -0.15, -3.64, 2.10, 1.84, RZ, 3.52,
                             gate_h=1.04, open_top=2.98, gate_mat="team", post_mat="wood_dark",
                             rail_mat="wood_warm", iron_mat="iron", recess_mat="void",
                             stall_mat="wood_dark", post_size=0.25, trim_mat="team_trim")
    # 垂直翼单坡低屋面（朝院一侧高，后侧低）
    wing_roof = [(-3.42, -3.62, 3.68), (-6.44, -3.62, 2.94), (-6.44, 2.62, 2.94), (-3.42, 2.62, 3.68)]
    b.add(BP.quad_roof_mesh("KS_wing_roof", wing_roof, 0.18, b.m("roof")), "wing_roof")
    b.beam("wing_roof_batten_a", (-4.42, -3.56, 3.462), (-4.42, 2.56, 3.462), 0.10, 0.062, "roof_edge", up="Z")
    b.beam("wing_roof_batten_b", (-5.42, -3.56, 3.212), (-5.42, 2.56, 3.212), 0.10, 0.062, "roof_edge", up="Z")
    b.beam("wing_eave_beam", (-3.46, -3.56, 3.56), (-3.46, 2.56, 3.56), 0.24, 0.22, "wood_dark", up="Z")
    b.boxz("wing_fascia_blue", -3.58, -0.50, 3.51, 3.67, 0.055, 6.12, "team")
    b.boxz("wing_fascia_trim", -3.615, -0.50, 3.46, 3.53, 0.035, 6.14, "team_trim")
    for k, ry in enumerate((-3.10, 0.00, 2.36)):
        b.beam("wing_rafter_%d" % k, (-3.50, ry, 3.43), (-6.22, ry, 2.71), 0.11, 0.14, "wood_dark")
    # 垂直翼端墙（朝 +Y）挂蓝金垂旗，作为入口侧立面旗
    b.extrude("wing_wall_banner_cloth", [(-0.42, 0.0), (0.42, 0.0), (0.42, -1.50), (0.0, -1.82), (-0.42, -1.50)],
              "Y", 0.055, (-4.96, 3.28), "team", offset=2.385)
    b.boxz("wing_wall_banner_trim_t", -4.96, 2.415, 3.17, 3.29, 0.90, 0.04, "team_trim")
    b.boxz("wing_wall_banner_trim_l", -5.38, 2.415, 1.70, 3.26, 0.08, 0.04, "team_trim")
    b.boxz("wing_wall_banner_trim_r", -4.54, 2.415, 1.70, 3.26, 0.08, 0.04, "team_trim")
    b.flat_disc("wing_wall_banner_emb", (-4.96, 2.40, 2.55), 0.22, 0.06, 12, "team_trim")
    b.flat_disc("wing_wall_banner_core", (-4.96, 2.40, 2.55), 0.11, 0.075, 10, "team")
    # 垂直翼 +X 封闭段挂侧旗
    _side_banner_x(b, "stable_side_banner", -3.55, 1.62, 3.18, 0.72, 1.68, cloth="team", trim="team_trim",
                   thickness=0.055, point=True, emblem=True)

    # ================= 主战马：庭院中央斜向站立（米灰马 + 蓝金鞍毯 + 皮具） =================
    BP.build_static_stabled_horse(b, "warhorse", (1.15, 1.15, TOP), 55.0, scale=1.08)

    # ================= 小型石入口门楼（前左，共享石基 + 战马纹章） =================
    GX = -3.42
    GY = 5.56
    for sx in (-1, 1):
        px = GX + sx * 1.48
        b.boxz("gate_pier_foot", px, GY, TOP, TOP + 0.46, 0.72, 0.86, "limestone_mid")
        b.boxz("gate_pier", px, GY, TOP + 0.40, TOP + 2.36, 0.56, 0.72, "limestone")
        b.boxz("gate_pier_cap", px, GY, TOP + 2.32, TOP + 2.52, 0.70, 0.86, "limestone_mid")
        # 侧翼石墩（形成阶梯式入口）
        b.boxz("gate_buttress", px + sx * 0.46, GY + 0.02, TOP, TOP + 1.30, 0.42, 0.96, "limestone_mid")
    build_archway_y(b, "gate_arch", GX, GY - 0.34, GY + 0.36, 2.28, TOP + 0.36, TOP + 2.28, 0.30,
                    mat="limestone", segs=6, keystone_mat="limestone")
    # 拱顶石匾（承载纹章）
    b.boxz("gate_tablet", GX, GY - 0.02, TOP + 3.26, TOP + 4.42, 1.72, 0.34, "limestone")
    b.boxz("gate_tablet_cap", GX, GY - 0.02, TOP + 4.38, TOP + 4.58, 1.98, 0.48, "limestone_mid")
    _knight_crest(b, "gate_crest", GX, GY + 0.13, TOP + 3.82, s=0.58)
    # 门楼双旗（贵族三角垂旗，蓝金 + 马首徽）
    for i, sx in enumerate((-1, 1)):
        px = GX + sx * 1.90 + sx * 0.22
        b.boxz("gate_banner_pole_%d" % i, px, GY + 0.10, TOP, TOP + 6.18, 0.12, 0.12, "wood_dark")
        b.box("gate_banner_cap_%d" % i, (px, GY + 0.10, TOP + 6.30), (0.22, 0.22, 0.22), "gold",
              rot=(D(45), 0, D(45)))
        build_faction_banner(b, "gate_banner_%d" % i, px, GY + 0.18, TOP + 5.98, 0.76, 1.86,
                             cloth="team", trim="team_trim", point=True, emblem=True, thickness=0.06)
        b.beam("gate_banner_arm_%d" % i, (px - 0.48, GY + 0.04, TOP + 6.0), (px + 0.48, GY + 0.04, TOP + 6.0),
               0.09, 0.09, "wood_dark", up="Z")
    # 门楼前两盏壁灯 + 石阶
    for i, sx in enumerate((-1, 1)):
        lx = GX + sx * 1.48
        b.boxz("gate_lamp_bracket_%d" % i, lx, GY + 0.44, TOP + 2.02, TOP + 2.10, 0.10, 0.28, "iron")
        build_lantern(b, "gate_lamp_%d" % i, lx, GY + 0.58, TOP + 1.74, size=0.19, h=0.25)
    b.boxz("gate_step_top", GX, GY + 0.55, TOP, TOP + 0.28, 2.80, 0.70, "stone_mid")
    b.boxz("gate_step_low", GX, GY + 0.94, TOP, TOP + 0.14, 3.10, 0.56, "limestone_mid")

    # ================= 入口长枪束 + 鞍架 + 水槽 + 上马石 + 干草 =================
    _lance_bundle(b, "lance_bundle", 0.55, 4.72, TOP, n=5)
    _saddle_stand(b, "saddle_stand", 4.78, 3.55, TOP)
    # 马鞍架旁小旗杆 / 刷马桶
    _simple_barrel(b, "grooming_bucket", 5.55, 3.72, TOP, h=0.62, r=0.25, segs=6, mat="wood_mid", band="iron", phase=0.2)
    # 带石基的木水槽（院子 +X 侧，水面微光；无棚，直接读作石基水槽）
    TX, TY = 6.14, 1.36
    b.boxz("trough_plinth", TX, TY, TOP, TOP + 0.24, 0.84, 2.78, "limestone_mid")
    b.boxz("trough_body", TX, TY, TOP + 0.22, TOP + 0.84, 0.64, 2.52, "wood_mid")
    b.boxz("trough_inner", TX, TY, TOP + 0.82, TOP + 0.88, 0.46, 2.26, "wood_dark")
    b.boxz("trough_water", TX, TY, TOP + 0.878, TOP + 0.896, 0.40, 2.16, "glass_teal")
    for sy in (-1.26, 1.26):
        b.boxz("trough_end", TX, TY + sy, TOP + 0.22, TOP + 0.96, 0.72, 0.14, "wood_dark")
        b.boxz("trough_end_cap", TX, TY + sy, TOP + 0.94, TOP + 1.02, 0.82, 0.22, "limestone")
    b.boxz("trough_hay", TX, TY - 0.62, TOP + 0.89, TOP + 0.96, 0.34, 0.68, "straw")
    # 上马石（入口内侧，邻近马头）
    b.boxz("mount_block", 2.48, 3.22, TOP, TOP + 0.44, 1.02, 0.78, "limestone")
    b.boxz("mount_block_step", 2.48, 3.70, TOP, TOP + 0.23, 1.24, 0.34, "limestone_mid")
    b.boxz("mount_block_cap", 2.48, 3.22, TOP + 0.42, TOP + 0.50, 1.10, 0.86, "stone_mid")
    # 干草捆（右后角两底一顶）
    for k, (hx, hy, hh, w, d, rz) in enumerate(((6.12, -2.55, 0.62, 1.02, 0.68, 2.5), (6.20, -1.86, 0.58, 0.94, 0.62, -3.0),
                                                 (6.14, -2.25, 0.58, 0.94, 0.62, -4.0))):
        z0 = TOP if k < 2 else TOP + 0.59
        b.boxz("hay_bale_%d" % k, hx, hy, z0, z0 + hh, w, d, "straw", rot=(0, 0, D(rz)))
        b.boxz("hay_rope_%d" % k, hx, hy, z0 - 0.01, z0 + hh + 0.012, 0.05, d + 0.05, "leather",
               rot=(0, 0, D(rz)))

    # ================= 短栏 / 前缘开敞边界（不围合） =================
    build_fence_segment(b, "knight_fence_front_a", (1.45, 5.82), (4.70, 5.82), TOP, h=0.92, n_posts=4,
                        mat="wood_mid", rail_mat="wood_warm")
    build_fence_segment(b, "knight_fence_front_b", (4.70, 5.82), (6.72, 5.82), TOP, h=0.92, n_posts=2,
                        mat="wood_mid", rail_mat="wood_warm")
    _small_fence_x(b, "knight_fence_side", 6.78, 3.35, 4.65, n_posts=2, h=0.90)

    # 院子壁灯（后翼开间 + 垂直翼端墙）
    build_lantern(b, "rear_stable_lantern", 1.82, -3.30, TOP + 2.02, size=0.18, h=0.24)
    build_lantern(b, "wing_stable_lantern", -3.28, 2.18, TOP + 2.02, size=0.18, h=0.24)

    return b


# ===========================================================================
# 04. 礼拜堂 / CHAPEL —— 十字交叉屋顶 + 多面后殿 + 前左整合钟楼
# ===========================================================================

def _sun_emblem_y(b, name, center, r, thickness=0.10, core="glass_ivory", ray_len=0.26):
    cx, cy, cz = center
    b.disc(name + "_body", center, r, thickness, 12, "team_trim")
    b.flat_disc(name + "_core", center, r * 0.46, thickness * 0.5 + 0.008, 12, core)
    for k in range(4):
        a = D(k * 90 + 45)
        rr = r + ray_len * 0.36
        b.box(name + "_ray", (cx + math.cos(a) * rr, cy, cz + math.sin(a) * rr),
              (ray_len, thickness * 0.55, r * 0.20), "team_trim", rot=(0.0, -a, 0.0))


def _rose_window(b, cx, cz, y_wall, r_glass=0.95, r_outer=1.22):
    """正面圆形圣阳花窗：厚石圆环 + 内凹深色背板 + 8 扇彩玻璃 + 石棂 + 金日芒。"""
    b.annulus("rose_frame", (cx, y_wall, cz), r_glass, r_outer, -0.10, 0.22, 12, "limestone")
    y_glass = y_wall + 0.075
    b.disc("rose_backing", (cx, y_wall + 0.03, cz), r_glass + 0.03, 0.06, 10, "roof_edge")
    b.flat_ring("rose_outer_bead", (cx, y_wall, cz), r_outer * 0.86, r_outer * 0.985, 0.228, 12, "limestone_mid")
    cols = ["glass_amber", "glass_deep", "glass_amber", "glass_teal",
            "glass_amber", "glass_deep", "glass_amber", "glass_teal"]
    r_in = 0.32
    for k in range(8):
        a0, a1 = D(k * 45.0), D((k + 1) * 45.0)
        quad = [(r_in * math.cos(a0), cz + r_in * math.sin(a0)),
                (r_in * math.cos(a1), cz + r_in * math.sin(a1)),
                (r_glass * math.cos(a1), cz + r_glass * math.sin(a1)),
                (r_glass * math.cos(a0), cz + r_glass * math.sin(a0))]
        _flat_quad_3d(b, "rose_glass_%d" % k, [(cx + q[0], y_glass, q[1]) for q in quad], cols[k], face_up=False)
    b.flat_disc("rose_sun_core", (cx, y_glass + 0.012, cz), 0.31, 0.0, 10, "glass_ivory")
    # 8 道日芒用 8 个薄三角面
    for k in range(8):
        a = D(k * 45.0)
        da = D(9.0)
        tri = [(cx + 0.30 * math.cos(a - da), y_glass + 0.025, cz + 0.30 * math.sin(a - da)),
               (cx + 0.60 * math.cos(a), y_glass + 0.025, cz + 0.60 * math.sin(a)),
               (cx + 0.30 * math.cos(a + da), y_glass + 0.025, cz + 0.30 * math.sin(a + da))]
        # 直接建 3 顶点面
        ob = BP._mesh_obj_world("%s_rose_rayshape_%d" % (b.prefix, k), tri, [(0, 1, 2)], b.m("team_trim"),
                                recalc=False)
        b.add(ob, "rose_rayshape_%d" % k)
    # 6 根深色石棂（单片薄面 2 tri/根，位于石框前缘内侧，保持凹进）
    ysp = y_wall + 0.185
    for k in range(6):
        a = D(15.0 + k * 60.0)
        ux, uz = math.cos(a), math.sin(a)
        tx, tz = -uz, ux
        r0, r1, hw = 0.30, r_glass - 0.015, 0.036
        corners = [(cx + ux * r0 - tx * hw, ysp, cz + uz * r0 - tz * hw),
                   (cx + ux * r0 + tx * hw, ysp, cz + uz * r0 + tz * hw),
                   (cx + ux * r1 + tx * hw, ysp, cz + uz * r1 + tz * hw),
                   (cx + ux * r1 - tx * hw, ysp, cz + uz * r1 - tz * hw)]
        _flat_quad_3d(b, "rose_spoke_%d" % k, corners, "roof_edge", face_up=False)
    b.flat_ring("rose_inner_rim", (cx, y_wall, cz), r_glass - 0.055, r_glass + 0.012,
                (y_glass - y_wall) + 0.03, 12, "limestone_mid")


def _basket(b, name, x, y, z0, r=0.28, h=0.36, mat="straw"):
    b.lathe(name + "_body", [(r * 0.72, z0, x, y), (r * 0.94, z0 + h * 0.25, x, y),
                             (r, z0 + h * 0.78, x, y), (r * 0.95, z0 + h, x, y),
                             (r * 0.82, z0 + h, x, y), (r * 0.86, z0 + h * 0.55, x, y)], 6, mat, phase=0.2)
    b.boxz(name + "_wrap", x, y, z0 + h * 0.74, z0 + h * 0.98, r * 1.05, r * 1.05, "canvas_light",
           rot=(0.0, 0.0, D(18)))
    b.boxz(name + "_band", x, y, z0 + h * 0.80, z0 + h * 0.90, r * 1.12, 0.09, "team_trim",
           rot=(0.0, 0.0, D(18)))


def _tower_pinnacle(b, name, x, y, z0, h=0.62):
    b.boxz(name + "_base", x, y, z0, z0 + 0.16, 0.28, 0.28, "limestone")
    b.taper(name + "_spire", (x, y, z0 + 0.14), (x, y, z0 + h), 0.24, 0.035, 0.24, 0.035, "limestone")
    b.box(name + "_tip", (x, y, z0 + h + 0.05), (0.085, 0.085, 0.085), "gold", rot=(D(45), 0, D(45)))


def build_chapel_r1():
    """R1 旧版（十字翼矩形深屋顶 + 钟楼）；保留为对照实现，R2 入口见 build_chapel。"""
    b = ArchBuilder("礼拜堂", "CH")
    TOP = build_grounded_courtyard(
        b, -5.90, 5.65, -7.25, 6.35, top=0.22, thick=0.22, earth_inset=0.22,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------- 地面：入口石径 + 环形步道（不过度铺张） ----------------
    _ground_ring(b, "chapel_ring", -0.15, 1.20, 3.45, 3.72, TOP + 0.012, "paving", segs=20)
    _ground_poly(b, "chapel_forecourt", [(-2.2, 4.95), (2.2, 4.95), (2.05, 6.18), (-2.05, 6.18)], TOP + 0.017, "paving")

    # ================= 中殿（窄长，陡坡深板岩） =================
    NX0, NX1, NY0, NY1 = -2.20, 2.20, -4.30, 3.40
    NCX = 0.0
    NEAVE, NRIDGE = 4.55, 7.35
    shell_walls(b, "nave_plinth", NX0 - 0.18, NX1 + 0.18, NY0 - 0.18, NY1 + 0.18, TOP, 0.78, "limestone_mid", top=True)
    b.boxz("nave_plinth_cap_f", NCX, NY1 + 0.20, 0.70, 0.82, NX1 - NX0 + 0.42, 0.18, "limestone")
    shell_walls(b, "nave_walls", NX0, NX1, NY0, NY1, 0.74, NEAVE, "limestone")
    b.prism_tri_y("nave_gable_front", NCX, NY1 + 0.02, 0.24, NEAVE, NX1 - NX0, NRIDGE - NEAVE, "limestone")
    b.prism_tri_y("nave_gable_back", NCX, NY0 - 0.02, 0.24, NEAVE, NX1 - NX0, NRIDGE - NEAVE, "limestone")
    # 中殿屋面（深板岩）+ 脊帽 + 压条 / 山墙封檐板
    b.roof_gable_y("nave_roof", NY0 - 0.30, NY1 + 0.32, NX0 - 0.28, NX1 + 0.28, NCX, NEAVE, NRIDGE, 0.20,
                   "roof", bottom=False)
    b.roof_ridge("nave_ridge", (NCX, NY0 - 0.34, NRIDGE + 0.035), (NCX, NY1 + 0.36, NRIDGE + 0.035),
                 w=0.27, t=0.18, mat="roof_edge")
    for sx in (-1, 1):
        b.beam("nave_bargeboard_f_%d" % (sx + 1), (NCX, NY1 + 0.36, NRIDGE + 0.03),
               (NCX + sx * 2.44, NY1 + 0.36, NEAVE - 0.02), 0.12, 0.15, "wood_dark", up="Z")
        for k, t in enumerate((0.35, 0.68)):
            xx = NCX + sx * ((NX1 - NX0) * 0.5 + 0.28) * t
            zz = NRIDGE + (NEAVE - NRIDGE) * t + 0.042
            b.beam("nave_batten_%d_%d" % (sx + 1, k), (xx, NY0 - 0.24, zz), (xx, NY1 + 0.26, zz),
                   0.10, 0.06, "roof_edge", up="Z")
    # 蓝金檐口漆带（只做镜头可见的 +X 侧与前立面，窄带非蓝屋顶）
    b.boxz("nave_frieze_side_r", 2.206, (NY0 + NY1) * 0.5, NEAVE - 0.27, NEAVE - 0.03, 0.055,
           NY1 - NY0 - 0.04, "team")
    b.boxz("nave_frieze_trim_r", 2.209, (NY0 + NY1) * 0.5, NEAVE - 0.34, NEAVE - 0.27, 0.045,
           NY1 - NY0 - 0.04, "team_trim")
    b.boxz("nave_frieze_front", NCX, NY1 + 0.025, NEAVE - 0.27, NEAVE - 0.03, NX1 - NX0 + 0.06, 0.055, "team")
    b.boxz("nave_frieze_front_trim", NCX, NY1 + 0.028, NEAVE - 0.34, NEAVE - 0.27, NX1 - NX0 + 0.06, 0.045, "team_trim")

    # ================= 十字翼（横脊沿 X，与中殿脊正交） =================
    TR = BP.build_crossing_transept(b, "transept", -4.70, 4.70, 1.05, -1.75, 0.74, 3.90, 6.25,
                                    nave_half=2.20, z_plinth0=TOP, wall_mat="limestone",
                                    plinth_mat="limestone_mid", roof_mat="roof_pale",
                                    roof_edge="roof_edge", overhang=0.26, thick=0.20)
    TCY = TR["cy"]
    # 横翼檐口蓝金带（前 / 后 / 右端）
    b.boxz("transept_frieze_front", 0.0, 1.075, 3.64, 3.88, 9.34, 0.055, "team")
    b.boxz("transept_frieze_front_trim", 0.0, 1.078, 3.57, 3.64, 9.34, 0.045, "team_trim")
    b.boxz("transept_frieze_r", 4.725, TCY, 3.64, 3.88, 0.055, 2.78, "team")
    b.boxz("transept_frieze_r_trim", 4.728, TCY, 3.57, 3.64, 0.045, 2.78, "team_trim")
    # 横翼右山墙大尖拱彩窗（+X）
    WX = 4.70
    WY = TCY
    WZB = 2.18
    w_recess = [(-0.62, 0.0), (0.62, 0.0), (0.62, 1.95), (0.36, 2.82), (0.0, 3.22), (-0.36, 2.82), (-0.62, 1.95)]
    b.extrude("transept_win_recess", w_recess, "X", 0.07, (WY, WZB), "roof_edge", offset=WX + 0.02)
    # 中央尖拱琥珀玻璃 + 两侧青蓝玻璃
    w_center = [(-0.22, 0.12), (0.22, 0.12), (0.22, 2.05), (0.0, 2.68), (-0.22, 2.05)]
    b.extrude("transept_win_amber", w_center, "X", 0.035, (WY, WZB), "glass_amber", offset=WX + 0.072)
    for sx in (-1, 1):
        wy = WY + sx * 0.37
        b.boxz("transept_win_teal_%d" % (sx + 1), WX + 0.072, wy, WZB + 0.14, WZB + 1.78, 0.035, 0.20, "glass_teal")
        b.boxz("transept_win_teal_top_%d" % (sx + 1), WX + 0.072, wy - sx * 0.03, WZB + 1.76, WZB + 2.14,
               0.035, 0.12, "glass_deep")
        b.boxz("transept_win_mullion_%d" % (sx + 1), WX + 0.105, WY + sx * 0.255, WZB + 0.06, WZB + 2.35,
               0.075, 0.065, "limestone")
    b.boxz("transept_win_sill", WX + 0.12, WY, WZB - 0.10, WZB + 0.06, 0.28, 1.44, "limestone")
    # 尖拱石套（右山墙）
    _pointed_arch_ring("X", WX + 0.10, WY, WZB - 0.02, 0.66, WZB + 2.06, 1.12, 0.17, 0.20, "limestone", b,
                       "transept_win_arch")
    # 横翼前立面两幅大号蓝金垂旗（y=1.05 朝 +Y）
    for i, sx in enumerate((-1, 1)):
        bx = sx * 3.42
        zt = 3.48
        b.beam("transept_banner_arm_%d" % i, (bx - 0.56, 1.10, zt + 0.10), (bx + 0.56, 1.10, zt + 0.16),
               0.09, 0.09, "wood_dark", up="Z")
        build_faction_banner(b, "transept_banner_%d" % i, bx, 1.20, zt, 0.92, 2.02,
                             cloth="team", trim="team_trim", point=True, emblem=True, thickness=0.06)
    # 横翼右山墙小圆窗（山墙尖，金日纹）
    b.flat_disc("transept_gable_oculus", (4.83, WY, 4.92), 0.32, 0.055, 12, "glass_amber")
    b.flat_ring("transept_gable_oculus_frame", (4.83, WY, 4.92), 0.32, 0.46, 0.07, 12, "limestone")

    # ================= 多边形后殿（凸出于后墙，自有低屋面） =================
    AP = BP.build_polygonal_apse(b, "apse", 0.0, -4.24, 2.46, 5, 0.74, TOP, 3.20, 4.94,
                                 wall_mat="limestone", plinth_mat="limestone_mid", roof_mat="roof",
                                 roof_edge="roof_edge", rib_mat="roof_edge")
    # 后殿后侧两扇小尖拱彩窗（在可见的后右两个分面上）
    for i, gi in enumerate((3, 4)):
        p0, p1 = AP["pts"][gi], AP["pts"][gi + 1]
        mid = (p0 + p1) * 0.5
        rad = Vector((mid.x - 0.0, mid.y + 4.24, 0.0)).normalized()
        ang = math.atan2(p1.y - p0.y, p1.x - p0.x)
        base = mid + rad * 0.185
        b.box("apse_win_dark_%d" % i, (base.x, base.y, 2.46), (0.72, 0.06, 1.18), "roof_edge", rot=(0, 0, ang))
        b.box("apse_win_glass_%d" % i, (base.x + rad.x * 0.04, base.y + rad.y * 0.04, 2.44),
              (0.40, 0.045, 0.88), "glass_teal" if i == 0 else "glass_amber", rot=(0, 0, ang))
        b.box("apse_win_sill_%d" % i, (base.x, base.y, 1.80), (0.86, 0.16, 0.12), "limestone", rot=(0, 0, ang))
    # 后殿各分面交线小扶壁（石节奏，不额外抬高轮廓）
    for vp in AP["pts"][1:-1]:
        dvec = Vector((vp.x, vp.y + 4.24, 0.0)).normalized()
        px, py = vp.x + dvec.x * 0.12, vp.y + dvec.y * 0.12
        b.boxz("apse_pier", px, py, TOP, 3.06, 0.30, 0.30, "limestone_mid", rot=(0, 0, math.atan2(dvec.y, dvec.x)))

    # ================= 前左钟楼（与中殿共享石基，窄高开放钟室 + 深色石瓦尖顶） =================
    TCX, TCY, THW = -3.30, 3.16, 1.05
    TX0, TX1, TY0, TY1 = TCX - THW, TCX + THW, TCY - THW, TCY + THW
    # 共享石基（把钟楼与中殿前左角连成一体）
    b.boxz("tower_shared_plinth", (TX0 + NX0) * 0.5 - 0.16, (TY0 + TY1) * 0.5,
           TOP, 0.86, (TX1 - TX0) + 2.0, (TY1 - TY0) + 0.46, "limestone_mid")
    b.boxz("tower_plinth", TCX, TCY, 0.80, 1.06, 2.48, 2.48, "limestone_mid")
    b.boxz("tower_plinth_cap", TCX, TCY, 1.00, 1.16, 2.58, 2.58, "limestone")
    shell_walls(b, "tower_shaft", TX0, TX1, TY0, TY1, 1.02, 8.06, "limestone")
    # 共享结构连接：连接钟楼与中殿前左角的石扶壁 / 连拱墩
    b.boxz("tower_nave_link", (TX1 + NX0) * 0.5 - 0.02, 3.18, 0.80, 3.45, 0.42, 1.36, "limestone_mid")
    b.boxz("tower_nave_link_cap", (TX1 + NX0) * 0.5 - 0.02, 3.18, 3.38, 3.58, 0.54, 1.50, "limestone")
    # 角隅石竖带 + 腰线 + 蓝金漆带
    for i, (qx, qy) in enumerate(((TX0 + 0.17, TY0 + 0.17), (TX1 - 0.17, TY0 + 0.17),
                                   (TX0 + 0.17, TY1 - 0.17), (TX1 - 0.17, TY1 - 0.17))):
        b.boxz("tower_quoin_%d" % i, qx, qy, 1.10, 7.96, 0.27, 0.27, "limestone_mid")
    for k, (za, zb, ww) in enumerate(((3.46, 3.68, 2.24), (6.06, 6.26, 2.24), (7.02, 7.20, 2.22))):
        b.boxz("tower_belt_%d" % k, TCX, TCY, za, zb, ww, ww, "limestone_mid")
    b.boxz("tower_frieze_blue", TCX, TCY, 7.62, 7.96, 2.20, 2.20, "team")
    b.boxz("tower_frieze_blue_mid", TCX, TCY, 4.76, 4.96, 2.135, 2.135, "team")
    b.boxz("tower_frieze_trim_top", TCX, TCY, 7.54, 7.63, 2.225, 2.225, "team_trim")
    b.boxz("tower_frieze_trim_mid", TCX, TCY, 4.67, 4.77, 2.16, 2.16, "team_trim")
    # 钟楼正立面（+Y）与右侧（+X）窄尖拱窗
    _lancet_side_x(b, "tower_win_r", TX1, TCY, 5.06, 0.62, 1.62, "glass_amber", frame_mat="limestone",
                   recess_mat="roof_edge")
    # 正面窗（+Y）：沿用 extrusion 在 XZ 面
    tw = 0.62
    wz = 4.90
    dark_f = [(-tw * 0.5, 0.0), (tw * 0.5, 0.0), (tw * 0.5, 1.05), (0.0, 1.48), (-tw * 0.5, 1.05)]
    b.extrude("tower_win_f_dark", dark_f, "Y", 0.055, (TCX, wz), "roof_edge", offset=TY1 + 0.03)
    glass_f = [(-tw * 0.28, 0.08), (tw * 0.28, 0.08), (tw * 0.28, 0.98), (0.0, 1.30), (-tw * 0.28, 0.98)]
    b.extrude("tower_win_f_glass", glass_f, "Y", 0.032, (TCX, wz), "glass_amber", offset=TY1 + 0.075)
    b.boxz("tower_win_f_mullion", TCX, TY1 + 0.10, wz + 0.08, wz + 1.36, 0.055, 0.05, "limestone")
    b.boxz("tower_win_f_sill", TCX, TY1 + 0.12, wz - 0.10, wz + 0.04, tw + 0.24, 0.22, "limestone")
    # 钟室檐口（两叠涩）+ 四角石柱 + 矮护墙 + 四面尖拱券
    BZ0 = 8.06
    b.boxz("belfry_cornice_a", TCX, TCY, BZ0, BZ0 + 0.16, 2.46, 2.46, "limestone")
    b.boxz("belfry_cornice_b", TCX, TCY, BZ0 + 0.14, BZ0 + 0.32, 2.66, 2.66, "limestone_mid")
    PZ0 = BZ0 + 0.32
    PZ1 = PZ0 + 1.96
    for i, (px, py) in enumerate(((TX0 + 0.20, TY0 + 0.20), (TX1 - 0.20, TY0 + 0.20),
                                   (TX0 + 0.20, TY1 - 0.20), (TX1 - 0.20, TY1 - 0.20))):
        b.boxz("belfry_pier_%d" % i, px, py, PZ0, PZ1, 0.36, 0.36, "limestone")
        b.boxz("belfry_pier_cap_%d" % i, px, py, PZ1 - 0.12, PZ1, 0.44, 0.44, "limestone_mid")
    # 四面矮护墙（高 0.52，留出钟的视线）+ 金边压顶
    PAR_H = 0.52
    for tag, bx, by, bw, bd in (("f", TCX, TY1 - 0.10, 2.02, 0.18), ("b", TCX, TY0 + 0.10, 2.02, 0.18),
                                 ("l", TX0 + 0.10, TCY, 0.18, 2.02), ("r", TX1 - 0.10, TCY, 0.18, 2.02)):
        b.boxz("belfry_parapet_" + tag, bx, by, PZ0, PZ0 + PAR_H, bw, bd, "limestone")
        b.boxz("belfry_coping_" + tag, bx, by, PZ0 + PAR_H, PZ0 + PAR_H + 0.07,
               bw + (0.10 if tag in ("f", "b") else 0.0), bd + (0.0 if tag in ("f", "b") else 0.10), "limestone_mid")
    # 四面尖拱石券（开透，能看见钟）
    _pointed_arch_ring("Y", TCX, TY1 - 0.08, PZ0 + PAR_H + 0.04, 0.82, PZ0 + 1.14, 0.70, 0.17, 0.20, "limestone",
                       b, "belfry_arch_f")
    _pointed_arch_ring("Y", TCX, TY0 + 0.08, PZ0 + PAR_H + 0.04, 0.82, PZ0 + 1.14, 0.70, 0.17, 0.20, "limestone",
                       b, "belfry_arch_b")
    _pointed_arch_ring("X", TX1 - 0.08, TCY, PZ0 + PAR_H + 0.04, 0.82, PZ0 + 1.14, 0.70, 0.17, 0.20, "limestone",
                       b, "belfry_arch_r")
    _pointed_arch_ring("X", TX0 + 0.08, TCY, PZ0 + PAR_H + 0.04, 0.82, PZ0 + 1.14, 0.70, 0.17, 0.20, "limestone",
                       b, "belfry_arch_l")
    # 顶层石额枋 + 铁吊钟
    TOPZ = PZ0 + 2.20
    b.boxz("belfry_top_ring", TCX, TCY, PZ1 - 0.02, TOPZ, 2.36, 2.36, "limestone_mid")
    b.beam("bell_yoke", (TX0 + 0.22, TCY, PZ1 - 0.14), (TX1 - 0.22, TCY, PZ1 - 0.14), 0.20, 0.18, "wood_dark", up="Z")
    b.boxz("bell_hanger", TCX, TCY, PZ1 - 0.40, PZ1 - 0.14, 0.11, 0.11, "iron")
    b.lathe("bell", [(0.43, PZ1 - 0.96, TCX, TCY), (0.40, PZ1 - 0.86, TCX, TCY), (0.33, PZ1 - 0.55, TCX, TCY),
                     (0.25, PZ1 - 0.30, TCX, TCY), (0.15, PZ1 - 0.16, TCX, TCY), (0.07, PZ1 - 0.10, TCX, TCY),
                     (0.0, PZ1 - 0.08, TCX, TCY)], 8, "gold")
    b.tube_band_z("bell_lip", TCX, TCY, 0.39, 0.45, PZ1 - 0.98, PZ1 - 0.88, 8, "team_trim")
    b.vcyl("bell_clapper_rod", TCX, TCY, PZ1 - 1.20, PZ1 - 0.75, 0.06, 6, "iron")
    b.vcyl("bell_clapper", TCX, TCY, PZ1 - 1.30, PZ1 - 1.14, 0.15, 8, "iron")
    # 尖顶：深板岩四坡尖塔 + 四面屋脊 + 檐口 + 四角小尖塔 + 金顶
    SP0 = TOPZ
    b.boxz("spire_deck", TCX, TCY, SP0 - 0.04, SP0 + 0.12, 2.62, 2.62, "limestone")
    b.boxz("spire_deck_eave", TCX, TCY, SP0 + 0.08, SP0 + 0.20, 2.78, 2.78, "roof_edge")
    SQ = 1.28
    EAVE = SP0 + 0.22
    APEX = EAVE + 2.12
    A = (TCX - SQ, TCY - SQ, EAVE)
    B = (TCX + SQ, TCY - SQ, EAVE)
    C = (TCX + SQ, TCY + SQ, EAVE)
    Dp = (TCX - SQ, TCY + SQ, EAVE)
    E = (TCX, TCY, APEX)
    vv = [A, B, C, Dp, E]
    ff = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)]
    b.add(BP.L.mesh_obj("CH_tower_spire", vv, ff, b.m("roof")), "tower_spire")
    for i, (px, py, pz) in enumerate((A, B, C, Dp)):
        # 戗脊（深色压边，不抢蓝色；只在顶端小段加金）
        b.beam("spire_hip_%d" % i, (TCX + (px - TCX) * 0.95, TCY + (py - TCY) * 0.95, EAVE + 0.06),
               (TCX, TCY, APEX - 0.04), 0.095, 0.085, "roof_edge")
        _tower_pinnacle(b, "spire_pinnacle_%d" % i, px * 0.96 + TCX * 0.04, py * 0.96 + TCY * 0.04, SP0 + 0.16, h=0.66)
    # 金色顶饰
    b.vcyl("spire_finial_base", TCX, TCY, APEX - 0.04, APEX + 0.12, 0.14, 8, "team_trim")
    b.box("spire_finial_gem", (TCX, TCY, APEX + 0.20), (0.24, 0.24, 0.24), "team_trim", rot=(D(45), D(45), 0))
    b.taper("spire_finial_tip", (TCX, TCY, APEX + 0.30), (TCX, TCY, APEX + 0.62), 0.09, 0.015, 0.09, 0.015, "gold")

    # ================= 正立面：尖拱石套 + 深木双门（轻蓝镶板）+ 玫瑰窗 =================
    ROSE_Z = 5.62
    _rose_window(b, NCX, ROSE_Z, NY1 + 0.135, r_glass=0.95, r_outer=1.22)
    # 屋脊前端小金饰（不喧宾夺主）
    b.beam("roof_sun_post", (NCX, NY1 + 0.20, NRIDGE - 0.02), (NCX, NY1 + 0.20, NRIDGE + 0.34), 0.085, 0.085, "team_trim")
    _sun_emblem_y(b, "roof_sun", (NCX, NY1 + 0.22, NRIDGE + 0.40), 0.25, thickness=0.08, ray_len=0.24)
    # 入口石阶（三级，收窄）
    for i, (yy, zt, ww, dd, mat) in enumerate(((4.46, 0.78, 2.86, 0.40, "limestone_mid"),
                                                (4.86, 0.60, 2.54, 0.38, "limestone"),
                                                (5.24, 0.42, 2.24, 0.38, "limestone_mid"))):
        b.boxz("chapel_step_%d" % i, NCX, yy, TOP, zt, ww, dd, mat)
    # 入口前铺石小径
    b.boxz("chapel_path_a", NCX, 5.62, TOP - 0.01, TOP + 0.036, 1.92, 0.42, "paving")
    b.boxz("chapel_path_b", NCX, 5.96, TOP - 0.01, TOP + 0.036, 2.12, 0.32, "limestone_mid")
    # 尖拱深色门洞（在石套后 0.10）
    door_back = [(-0.90, 0.0), (0.90, 0.0), (0.90, 1.72), (0.50, 2.44), (0.0, 2.86), (-0.50, 2.44), (-0.90, 1.72)]
    b.extrude("portal_dark", door_back, "Y", 0.07, (NCX, 0.80), "roof_edge", offset=NY1 + 0.07)
    # 尖拱石套（前凸 0.42）
    _pointed_arch_ring("Y", NCX, NY1 + 0.20, 0.80, 0.98, 2.56, 1.12, 0.34, 0.42, "limestone", b, "portal_arch")
    # 深木双开门（高度 2.20，退在尖拱内；门顶留暗色拱腹）
    for sx in (-1, 1):
        dx = NCX + sx * 0.43
        b.boxz("chapel_door_leaf_%d" % (sx + 1), dx, NY1 + 0.125, 0.82, 3.04, 0.80, 0.09, "wood_mid")
        # 竖向深木板缝 + 两道铁带
        for k, ox in enumerate((-0.26, 0.0, 0.26)):
            b.boxz("chapel_door_plank_%d_%d" % (sx + 1, k), dx + ox, NY1 + 0.178, 0.87, 3.00, 0.038, 0.028, "wood_dark")
        for k, zz in enumerate((1.06, 2.78)):
            b.boxz("chapel_door_strap_%d_%d" % (sx + 1, k), dx, NY1 + 0.185, zz, zz + 0.085, 0.72, 0.035, "iron")
        # 克制的蓝色窄镶板 + 金边（不再整扇大蓝门）
        b.boxz("chapel_door_blue_%d" % (sx + 1), dx + sx * 0.12, NY1 + 0.176, 1.34, 2.58, 0.22, 0.032, "team")
        b.boxz("chapel_door_blue_trim_t_%d" % (sx + 1), dx + sx * 0.12, NY1 + 0.182, 2.55, 2.61, 0.27, 0.030, "team_trim")
        b.boxz("chapel_door_blue_trim_b_%d" % (sx + 1), dx + sx * 0.12, NY1 + 0.182, 1.31, 1.37, 0.27, 0.030, "team_trim")
        # 金门环
        b.flat_disc("chapel_door_ring_%d" % (sx + 1), (NCX + sx * 0.16, NY1 + 0.17, 1.96), 0.095, 0.02, 10, "team_trim")
        b.flat_disc("chapel_door_ring_in_%d" % (sx + 1), (NCX + sx * 0.16, NY1 + 0.17, 1.96), 0.048, 0.034, 8, "wood_dark")
    b.boxz("chapel_door_gap", NCX, NY1 + 0.135, 0.82, 3.04, 0.045, 0.04, "void")
    # 拱内小日轮（门楣之上，石套以内）
    b.flat_disc("tympanum_sun", (NCX, NY1 + 0.122, 3.31), 0.25, 0.055, 12, "team_trim")
    b.flat_disc("tympanum_sun_core", (NCX, NY1 + 0.122, 3.31), 0.12, 0.075, 10, "glass_ivory")
    # 蓝毯（阶梯 + 平台，宽度收敛，金边）
    for i, (yy, zt, dd) in enumerate(((4.46, 0.78, 0.40), (4.86, 0.60, 0.38), (5.24, 0.42, 0.38))):
        b.boxz("carpet_step_%d" % i, NCX, yy, zt - 0.004, zt + 0.024, 1.16, dd - 0.04, "team")
        for sx in (-1, 1):
            b.boxz("carpet_step_trim_%d_%d" % (i, sx + 1), NCX + sx * 0.55, yy, zt + 0.005, zt + 0.038,
                   0.065, dd - 0.04, "team_trim")
    b.boxz("carpet_landing", NCX, 4.22, 0.78, 0.806, 1.16, 0.32, "team")
    for sx in (-1, 1):
        b.boxz("carpet_landing_trim_%d" % (sx + 1), NCX + sx * 0.55, 4.22, 0.782, 0.818, 0.065, 0.32, "team_trim")
    # 正立面两侧窄长垂旗（大玫瑰窗两侧）+ 入口壁灯
    for i, sx in enumerate((-1, 1)):
        bx = sx * 1.74
        zt = 5.46
        b.beam("facade_banner_arm_%d" % i, (bx - 0.36, NY1 + 0.08, zt + 0.08), (bx + 0.36, NY1 + 0.08, zt + 0.10),
               0.08, 0.08, "wood_dark", up="Z")
        build_faction_banner(b, "facade_banner_%d" % i, bx, NY1 + 0.17, zt, 0.58, 1.72,
                             cloth="team", trim="team_trim", point=True, emblem=True, thickness=0.055)
    for i, sx in enumerate((-1, 1)):
        lx = NCX + sx * 1.78
        b.boxz("portal_lamp_bracket_%d" % i, lx, NY1 + 0.22, 2.74, 2.82, 0.098, 0.26, "iron")
        build_lantern(b, "portal_lamp_%d" % i, lx, NY1 + 0.34, 2.48, size=0.19, h=0.25)

    # ================= 侧墙尖拱彩窗 + 阶梯扶壁 =================
    # 右前侧（+X，横翼与前墙之间）
    _lancet_side_x(b, "nave_win_r_front", NX1, 2.38, 1.72, 0.62, 2.10, "glass_amber")
    _lancet_side_x(b, "nave_win_r_front2", NX1, 1.26, 1.72, 0.50, 1.86, "glass_deep")
    # 右后侧（横翼之后）
    _lancet_side_x(b, "nave_win_r_rear_a", NX1, -2.42, 1.72, 0.62, 2.10, "glass_teal")
    _lancet_side_x(b, "nave_win_r_rear_b", NX1, -3.56, 1.72, 0.50, 1.92, "glass_amber")
    # 扶壁：正立面右角、右前侧、右后侧、右横翼两端
    _buttress_y(b, "buttress_front_r", 2.10, NY1 + 0.24, TOP, h=4.26, face=1.0)
    _buttress_x(b, "buttress_nave_a", NX1 + 0.26, 2.94, TOP, h=3.78, face=1.0)
    _buttress_x(b, "buttress_nave_b", NX1 + 0.26, -3.02, TOP, h=3.78, face=1.0)
    _buttress_x(b, "buttress_transept_f", 4.90, 1.02, TOP, h=3.55, face=1.0)
    _buttress_x(b, "buttress_transept_b", 4.90, -1.72, TOP, h=3.55, face=1.0)
    # 左横翼端墙（+X 不可见，简化为小扶壁）；后墙扶壁一根
    _buttress_y(b, "buttress_back_r", 1.92, NY0 - 0.22, TOP, h=3.9, face=-1.0)

    # ================= 前院细节：石圣水池 + 祈祷凳 + 补给篮 =================
    FX, FY = 2.92, 4.96
    b.lathe("font_pedestal", [(0.32, TOP, FX, FY), (0.20, TOP + 0.22, FX, FY),
                              (0.27, TOP + 0.72, FX, FY)], 6, "limestone")
    b.lathe("font_basin", [(0.24, TOP + 0.70, FX, FY), (0.40, TOP + 0.88, FX, FY),
                           (0.44, TOP + 1.12, FX, FY), (0.34, TOP + 1.04, FX, FY)], 6, "limestone_mid")
    b.vcyl("font_water", FX, FY, TOP + 1.01, TOP + 1.05, 0.33, 6, "glass_teal")
    # 右侧墙边祈祷凳 + 两只补给篮
    KX, KY = 3.46, 2.42
    b.boxz("kneeler_seat", KX, KY, TOP + 0.42, TOP + 0.54, 0.90, 0.40, "wood_mid")
    b.boxz("kneeler_cushion", KX, KY + 0.02, TOP + 0.54, TOP + 0.62, 0.80, 0.34, "team")
    for sx in (-0.32, 0.32):
        b.boxz("kneeler_leg_%d" % (sx + 1), KX + sx, KY, TOP, TOP + 0.42, 0.13, 0.34, "wood_dark")
    b.boxz("kneeler_trim", KX, KY + 0.20, TOP + 0.55, TOP + 0.61, 0.84, 0.045, "team_trim")
    _basket(b, "chapel_basket_a", 4.12, 3.88, TOP, r=0.28, h=0.40, mat="straw")
    b.cyl_between("chapel_roll", (3.46, 4.28, TOP + 0.19), (4.02, 4.46, TOP + 0.19), 0.17, 8, "canvas_light")

    return b


# ===========================================================================
# Batch 3.1 R2 · 通用构件与三座联盟建筑重制
# ===========================================================================

def _r2_wheel(b, name, center, r, thick=0.10, mat_rim="wood_dark", mat_face="wood_warm",
              mat_hub="iron", segs=10, yaw=0.0):
    """实心木轮：深色外圈 + 暖木轮辐面 + 铁毂（圆面法线由 yaw 决定，0=朝 +Y）。"""
    ob = BP.disc_y("%s_%s_tyre" % (b.prefix, name), center, r, thick, segs, b.m(mat_rim), yaw_deg=yaw, back_cap=False)
    b.add(ob, name + "_tyre")
    for sign in (-1, 1):
        if abs(math.cos(D(yaw))) > 0.5:
            fc = (center[0], center[1] + sign * (thick * 0.5 + 0.012), center[2])
        else:
            fc = (center[0] + sign * (thick * 0.5 + 0.012), center[1], center[2])
        b.flat_disc("%s_face_%d" % (name, sign + 1), fc, r * 0.68, 0.006, segs, mat_face, yaw=yaw)
        b.flat_disc("%s_hub_%d" % (name, sign + 1), fc, r * 0.24, 0.028, 6, mat_hub, yaw=yaw)


def _r2_handcart(b, name, cx, cy, z0, yaw_deg=-12.0):
    """民兵营农用双轮手车（改装农具 / 补给）：木斗 + 双轮 + 双辕 + 草捆与麻袋。"""
    cs, sn = math.cos(D(yaw_deg)), math.sin(D(yaw_deg))

    def P(lx, ly, lz=0.0):
        return (cx + lx * cs - ly * sn, cy + lx * sn + ly * cs, z0 + lz)

    # 车斗（长轴沿局部 X）
    b.box(name + "_bed", P(0.0, 0.0, 0.66), (1.42, 0.84, 0.12), "wood_mid", rot=(0, 0, D(yaw_deg)))
    b.box(name + "_bed_floor", P(0.0, 0.0, 0.745), (1.22, 0.70, 0.045), "wood_warm", rot=(0, 0, D(yaw_deg)))
    for sy in (-1, 1):
        yy = sy * 0.40
        b.beam("%s_rail_%d" % (name, sy + 1), P(-0.68, yy, 0.86), P(0.68, yy, 0.86), 0.085, 0.14, "wood_dark", up="Z")
        # 车辕 / 扶手（向 -X 伸出）
        b.beam("%s_handle_%d" % (name, sy + 1), P(-0.62, sy * 0.30, 0.72), P(-1.40, sy * 0.25, 0.91),
               0.075, 0.070, "wood_warm", up="Z")
        # 支脚
        b.boxz("%s_leg_%d" % (name, sy + 1), P(-0.48, sy * 0.30, 0.0)[0], P(-0.48, sy * 0.30, 0.0)[1],
               z0, z0 + 0.62, 0.10, 0.10, "wood_dark", rot=(0, 0, D(yaw_deg)))
    # 后端板 + 前挡板
    b.box(name + "_tail", P(0.69, 0.0, 0.86), (0.075, 0.84, 0.34), "wood_mid", rot=(0, 0, D(yaw_deg)))
    b.box(name + "_front", P(-0.69, 0.0, 0.88), (0.075, 0.84, 0.30), "wood_mid", rot=(0, 0, D(yaw_deg)))
    # 双轮（车轴沿局部 Y，轮面法线沿 Y）
    for sy in (-1, 1):
        wc = P(0.02, sy * 0.52, 0.46)
        _r2_wheel(b, "%s_wheel_%d" % (name, sy + 1), wc, 0.46, thick=0.095, yaw=yaw_deg)
    # 车轴
    b.beam(name + "_axle", P(0.02, -0.56, 0.46), P(0.02, 0.56, 0.46), 0.075, 0.075, "wood_dark", up="Z")
    # 载物：草捆 + 蓝布包 + 两捆麻袋
    b.box(name + "_load_hay", P(0.10, 0.02, 0.99), (0.86, 0.60, 0.36), "straw", rot=(0, 0, D(yaw_deg + 4.0)))
    b.box(name + "_load_blue", P(-0.30, 0.05, 1.07), (0.46, 0.42, 0.16), "team", rot=(0, 0, D(yaw_deg - 6.0)))
    b.box(name + "_load_blue_trim", P(-0.30, 0.05, 1.155), (0.48, 0.08, 0.035), "team_trim", rot=(0, 0, D(yaw_deg - 6.0)))
    # 斜靠车尾的草叉 / 镰刀（征召农民自带农具）
    p0, p1 = P(0.52, 0.55, 0.03), P(0.86, 0.46, 1.66)
    p0, p1 = Vector(p0), Vector(p1)
    dv = (p1 - p0).normalized()
    b.beam(name + "_fork_shaft", tuple(p0), tuple(p1), 0.050, 0.050, "wood_warm")
    for sgn, off in ((-1, -0.10), (0, 0.0), (1, 0.10)):
        side = Vector((off * 0.6, off * 0.8, 0.0))
        tb = p1 - dv * 0.02 + side
        tt = tb + dv * 0.36 + side * 0.25
        b.taper("%s_fork_tine_%d" % (name, sgn + 1), tuple(tb), tuple(tt), 0.036, 0.014, 0.036, 0.014, "iron")
    q0, q1 = P(0.46, -0.54, 0.04), P(1.05, -0.38, 1.58)
    q0, q1 = Vector(q0), Vector(q1)
    b.beam(name + "_scythe_shaft", tuple(q0), tuple(q1), 0.050, 0.050, "wood_mid")
    nq = (q1 - q0).normalized()
    b.taper(name + "_scythe_blade", tuple(q1), tuple(q1 + Vector((-0.42, 0.16, 0.22))),
            0.14, 0.025, 0.050, 0.025, "iron")


def _r2_round_shield(b, name, center, r, face_mat="team", rim_mat="wood_dark",
                     trim_mat="team_trim", boss_mat="gold", tilt=12.0, yaw=0.0, thick=0.10, segs=8):
    """低面数圆盾（约 50 tri）：深木托 + 彩漆面 + 金/铁箍环 + 盾脐。"""
    ob = BP.disc_y("%s_%s_rim" % (b.prefix, name), center, r, thick, segs, b.m(rim_mat), tilt_deg=tilt, yaw_deg=yaw,
                   back_cap=False)
    b.add(ob, name + "_rim")
    fc = BP.n_offset(center, tilt, yaw, thick * 0.5 + 0.012)
    b.flat_disc(name + "_face", fc, r * 0.84, 0.006, segs, face_mat, tilt=tilt, yaw=yaw)
    if trim_mat:
        b.flat_ring(name + "_ring", fc, r * 0.48, r * 0.64, 0.016, segs, trim_mat, tilt=tilt, yaw=yaw)
    b.flat_disc(name + "_boss", fc, r * 0.22, 0.036, 6, boss_mat, tilt=tilt, yaw=yaw)


def _r2_kite_shield(b, name, cx, y, z_base, w=0.78, h=1.16, face_mat="wood_mid", trim_mat="team",
                    yaw=0.0, lean=10.0):
    """斜靠的鸢盾（五边形木面 + 蓝漆竖带 + 金盾脐）。yaw=0 时正面朝 +Y。"""
    hw = w * 0.5
    prof = [(-hw, h * 0.96), (hw, h * 0.96), (hw * 0.94, h * 0.48), (0.0, 0.0), (-hw * 0.94, h * 0.48)]
    # 局部先建在 XZ 平面、朝 +Y，再绕 Z 偏航
    cs, sn = math.cos(D(yaw)), math.sin(D(yaw))

    def P(lx, ly, lz):
        return (cx + lx * cs - ly * sn, y + lx * sn + ly * cs, z_base + lz)

    # 直接用倾斜后的世界 x 近似（lean 小，用 Z 方向前倾实现）：用 extrude 无法旋转，改手工顶点
    m = len(prof)
    t = 0.085
    front = [P(u, t + 0.04 + (h * 0.96 - v) * math.tan(D(lean)), v) for u, v in prof]
    back = [P(u, -t * 0.5 + (h * 0.96 - v) * math.tan(D(lean)), v) for u, v in prof]
    verts = front + back
    faces = [tuple(range(m)), tuple(reversed(range(m, 2 * m)))]
    for i in range(m):
        j = (i + 1) % m
        faces.append((i, j, m + j, m + i))
    ob = BP._mesh_obj_world("%s_%s_face" % (b.prefix, name), verts, faces, b.m(face_mat), recalc=True)
    b.add(ob, name + "_face")
    # 蓝漆竖带 + 金盾脐（贴在前表面）
    yb = t + 0.04
    for tag, ww, mat, lift in (("band", 0.20, trim_mat, 0.025), ("band_in", 0.09, face_mat, 0.038)):
        p0 = P(-ww * 0.5, yb + lift, h * 0.10)
        p1 = P(-ww * 0.5, yb + lift, h * 0.86)
        p2 = P(ww * 0.5, yb + lift, h * 0.86)
        p3 = P(ww * 0.5, yb + lift, h * 0.10)
        vv = [p0, p1, p2, p3] + [P(-ww * 0.5, yb + lift - 0.012, h * 0.10), P(-ww * 0.5, yb + lift - 0.012, h * 0.86),
                                 P(ww * 0.5, yb + lift - 0.012, h * 0.86), P(ww * 0.5, yb + lift - 0.012, h * 0.10)]
        ff = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
        ob2 = BP._mesh_obj_world("%s_%s_%s" % (b.prefix, name, tag), vv, ff, b.m(mat), recalc=True)
        b.add(ob2, "%s_%s" % (name, tag))
    b.box(name + "_boss", P(0.0, yb + 0.055, h * 0.60), (0.16, 0.07, 0.16), "gold",
          rot=(0, D(45), D(yaw)))


# ---------------------------------------------------------------------------
# 02-R2. 民兵营 / MILITIA CAMP —— 蓝顶象牙墙指挥帐 + 两座低睡帐 + 火塘集会区
# ---------------------------------------------------------------------------

def build_militia_camp():
    b = ArchBuilder("民兵营", "MC")
    TOP = build_grounded_courtyard(
        b, -6.30, 6.30, -5.80, 5.80, top=0.22, thick=0.22, earth_inset=0.24,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.035, base_sub=0)

    # ---------------- 地面组织：踩实集会场 / 入口土径 / 帐下阴影土 / 干草 ----------------
    _ground_poly(b, "r2_gather_earth",
                 [(-1.15, 0.28), (1.65, -0.42), (3.15, 0.70), (3.10, 2.45), (1.75, 3.42), (-0.70, 3.05), (-1.65, 1.65)],
                 TOP + 0.012, "earth_dark")
    _ground_poly(b, "r2_entry_path", [(-0.25, 5.58), (0.42, 5.58), (0.78, 3.55), (1.95, 2.55), (1.42, 1.95),
                                      (0.25, 3.05), (-0.42, 4.25)], TOP + 0.014, "sand")
    _ground_poly(b, "r2_gather_sand", [(0.30, 0.55), (1.75, 0.10), (2.65, 0.95), (2.35, 2.30), (0.85, 2.80),
                                       (-0.25, 1.95)], TOP + 0.017, "sand")
    _ground_poly(b, "r2_main_apron", [(-3.95, 0.15), (-1.20, 0.85), (-0.15, 1.55), (-0.95, 2.15), (-2.80, 1.55),
                                      (-4.40, 0.72)], TOP + 0.014, "earth_dark")
    _ground_poly(b, "r2_shelter_a_apron", [(2.10, -1.15), (3.95, -0.92), (5.25, -1.55), (5.05, -2.60), (3.00, -1.95)],
                 TOP + 0.014, "earth_dark")
    _ground_poly(b, "r2_shelter_b_apron", [(2.55, 2.35), (3.55, 2.05), (4.25, 3.15), (3.35, 4.05), (2.55, 3.35)],
                 TOP + 0.014, "earth_dark")
    for k, pts in enumerate(([(-4.75, -0.10), (-3.75, -0.38), (-3.35, 0.35), (-4.25, 0.66)],
                             [(2.35, 3.72), (3.40, 3.48), (3.72, 4.35), (2.62, 4.55)],
                             [(0.05, 3.05), (1.12, 2.86), (1.42, 3.58), (0.25, 3.82)],
                             [(-1.68, -1.22), (-0.80, -1.40), (-0.52, -0.60), (-1.42, -0.42)])):
        _ground_poly(b, "r2_straw_patch_%d" % k, pts, TOP + 0.021, "straw")

    # ================= 主指挥帐（蓝顶 + 象牙脊带 / 墙裙 + 厚门帘 + 暗内腔） =================
    MT = BP.build_framed_canvas_tent(
        b, "tent_main", -2.10, -2.55, w=4.80, d=4.40, wall_h=2.05, roof_rise=1.75, base_z=TOP, yaw_deg=-16.0,
        roof_mat_l="team", roof_mat_r="team", wall_mat="canvas_light", gable_mat="canvas_light",
        ridge_band_mat="canvas_light", ridge_band_frac=0.25, ridge_cap_mat="team_trim",
        eave_hem_mat="canvas_light", hem_w=0.16, hem_t=0.060, roof_thick=0.060, wall_thick=0.058,
        seams_u=(0.48,), seams_v=(0.50,), seam_mat="canvas_flax",
        sag=0.090, ridge_sag=0.075, wave=0.026, phase=0.3, cols=3, rows=4, roof_over=0.13,
        door_w=1.72, door_h=1.98, door_open=True, gable_door=False,
        flap_mat="canvas_light", flap_trim="team_trim", flap_tie="team",
        skirt_mat="team", skirt_h=0.34, skirt_trim=None,
        ridge_poles=True, corner_poles=True, mid_poles=True, pole_ext=0.34, guys=4,
        interior=True, valance_mat="team", foot_stones=False, wall_hems=False,
        roof_hems=("u1", "v1"), interior_sides=True)

    # 主帐内：指挥箱 / 铺盖卷 / 蓝毯（从门洞可见）
    def MP(lx, ly, lz=0.0):
        return tuple(MT["matrix"] @ Vector((lx, ly, TOP + lz)))

    b.box("main_chest", MP(0.62, 1.52, 0.28), (0.78, 0.52, 0.52), "wood_mid", rot=(0, 0, D(-16.0)))
    b.cyl_between("main_bedroll_a", MP(-1.18, -1.35, 0.20), MP(-1.05, 0.35, 0.20), 0.235, 8, "canvas_dark")
    # 帐外：门前木板踏面（沿门向，不是礼仪石道）
    for k, (lx, ly, ww, rz) in enumerate(((0.05, 2.62, 1.02, 4.0), (-0.12, 3.06, 0.92, -5.0))):
        b.boxz("main_plank_%d" % k, MP(lx, ly, 0.0)[0], MP(lx, ly, 0.0)[1], TOP - 0.012, TOP + 0.040, ww, 0.26,
               "wood_mid" if k != 1 else "wood_warm", rot=(0, 0, D(-16.0 + rz)))
    # ================= 睡帐 A（低矮楔形 / 象牙顶 + 蓝脊带，门朝火塘） =================
    SA = BP.build_framed_canvas_tent(
        b, "tent_shelter_a", 3.48, -2.68, w=3.00, d=2.60, wall_h=0.50, roof_rise=1.50, base_z=TOP, yaw_deg=32.0,
        roof_mat_l="canvas_light", roof_mat_r="canvas_light", wall_mat="canvas_flax", gable_mat="canvas_light",
        ridge_band_mat="team", ridge_band_frac=0.34, ridge_cap_mat="team_trim",
        eave_hem_mat="canvas_flax", hem_w=0.15, hem_t=0.055, roof_thick=0.058, wall_thick=0.052,
        seams_u=(0.52,), seams_v=(), seam_mat="canvas_dark",
        sag=0.075, ridge_sag=0.050, wave=0.020, phase=0.9, cols=2, rows=3, roof_over=0.10,
        door_w=1.12, door_h=1.30, door_open=True, gable_door=True,
        flap_mat="canvas_light", flap_trim="team_trim", flap_tie="team",
        skirt_mat="team", skirt_h=0.24, skirt_trim=None,
        ridge_poles=True, corner_poles=False, mid_poles=False, pole_ext=0.20, guys=3,
        interior=True, valance_mat=None, foot_stones=False, wall_hems=False,
        roof_hems=("u1",), interior_sides=False)

    # ================= 睡帐 B（矮壁帐 / 蓝顶 + 象牙脊带，门朝火塘） =================
    SB = BP.build_framed_canvas_tent(
        b, "tent_shelter_b", 4.55, 2.55, w=2.55, d=2.35, wall_h=1.25, roof_rise=1.15, base_z=TOP, yaw_deg=58.0,
        roof_mat_l="team", roof_mat_r="team", wall_mat="canvas_light", gable_mat="canvas_light",
        ridge_band_mat="canvas_light", ridge_band_frac=0.28, ridge_cap_mat="team_trim",
        eave_hem_mat="canvas_light", hem_w=0.14, hem_t=0.052, roof_thick=0.056, wall_thick=0.052,
        seams_u=(0.52,), seams_v=(), seam_mat="canvas_flax",
        sag=0.070, ridge_sag=0.050, wave=0.020, phase=1.7, cols=2, rows=3, roof_over=0.10,
        door_w=1.02, door_h=1.12, door_open=True, gable_door=False,
        flap_mat="canvas_light", flap_trim="team_trim", flap_tie="team",
        skirt_mat=None, skirt_h=0.0, skirt_trim=None,
        ridge_poles=True, corner_poles=True, mid_poles=False, pole_ext=0.20, guys=3,
        interior=True, valance_mat=None, foot_stones=False, wall_hems=False,
        roof_hems=("u1",), interior_sides=False)

    # ================= 中央火塘：石圈 + 炭火 + 三脚吊锅 + 原木凳 / 木墩 =================
    HX, HY = 0.62, 1.48
    for k in range(8):
        a = D(k * 45 + 8)
        rr = 0.93 + (0.055 if k % 2 else 0.0)
        b.box("hearth_stone_%d" % k, (HX + math.cos(a) * rr, HY + math.sin(a) * rr, TOP + 0.115),
              (0.40, 0.28, 0.22 + (0.045 if k % 3 == 0 else 0.0)), "stone_mid",
              rot=(D((k * 7) % 9 - 4), 0, a + D(90)))
    _ground_disc(b, "hearth_ash", HX, HY, 0.70, TOP + 0.080, "coal", segs=10)
    for k, (dx, dy, dz, mat, rz) in enumerate(((0.0, 0.0, 0.0, "ember", 10), (0.27, -0.09, 0.02, "ember", 35),
                                                (-0.21, 0.18, 0.03, "flame_in", 20), (0.15, 0.24, 0.0, "glow", 50))):
        b.box("hearth_coal_%d" % k, (HX + dx, HY + dy, TOP + 0.112 + dz), (0.24, 0.15, 0.11), mat,
              rot=(0.08 * k, 0.1, D(rz)))
    # 交叉柴堆
    for k, (dx, dy, rz) in enumerate(((0.0, 0.0, 22), (0.10, 0.08, -18), (-0.08, 0.05, 8))):
        b.box("hearth_log_%d" % k, (HX + dx, HY + dy, TOP + 0.17), (0.72, 0.14, 0.14), "wood_dark", rot=(0, 0, D(rz)))
    # 三脚铁架 + 链 + 吊锅（带汤面微光）
    for k in range(3):
        a = D(35 + k * 120)
        foot = (HX + math.cos(a) * 1.02, HY + math.sin(a) * 1.02, TOP + 0.035)
        b.beam("hearth_tripod_%d" % k, foot, (HX + math.cos(a) * 0.12, HY + math.sin(a) * 0.12, TOP + 1.92),
               0.080, 0.080, "iron")
    b.tube_band_z("hearth_tripod_ring", HX, HY, 0.33, 0.40, TOP + 1.30, TOP + 1.37, 8, "iron")
    b.beam("hearth_chain", (HX, HY, TOP + 1.94), (HX, HY, TOP + 1.40), 0.052, 0.052, "iron")
    b.beam("hearth_hook", (HX, HY, TOP + 1.40), (HX, HY, TOP + 1.26), 0.060, 0.060, "iron")
    b.lathe("hearth_pot", [(0.30, TOP + 0.82, HX, HY), (0.385, TOP + 0.96, HX, HY),
                           (0.365, TOP + 1.20, HX, HY), (0.27, TOP + 1.27, HX, HY),
                           (0.25, TOP + 1.17, HX, HY)], 6, "iron")
    b.vcyl("hearth_pot_handle", HX, HY, TOP + 1.24, TOP + 1.44, 0.038, 6, "iron")
    b.flat_disc("hearth_stew", (HX, HY, TOP + 1.19), 0.25, 0.010, 8, "glass_amber")
    b.beam("hearth_ladle_handle", (HX + 0.38, HY + 0.10, TOP + 1.16), (HX + 0.86, HY + 0.30, TOP + 1.72),
           0.046, 0.046, "wood_warm")
    b.box("hearth_ladle_cup", (HX + 0.34, HY + 0.08, TOP + 1.11), (0.14, 0.13, 0.13), "iron", rot=(0, D(30), D(20)))
    # 集会座位：两条原木凳 + 两只木墩
    b.cyl_between("hearth_bench_a", (-0.82, 2.48, TOP + 0.22), (0.22, 2.70, TOP + 0.22), 0.205, 8, "wood_mid")
    b.cyl_between("hearth_bench_b", (1.74, 0.72, TOP + 0.20), (1.98, 1.62, TOP + 0.20), 0.195, 8, "wood_mid")
    for i, (sx, sy, rz) in enumerate(((1.88, 2.50, -16.0),)):
        b.vcyl("camp_stool_%d" % i, sx, sy, TOP, TOP + 0.40, 0.23, 6, "wood_dark")
    # 备用柴堆（火塘右后）
    for k, (dx, dy, dz, rz) in enumerate(((0.0, 0.0, 0.0, 4.0), (0.02, 0.20, 0.0, -3.0))):
        b.cyl_between("camp_firewood_%d" % k, (2.18 + dx - 0.32, 1.92 + dy, TOP + 0.12 + dz),
                      (2.18 + dx + 0.32, 1.96 + dy, TOP + 0.12 + dz), 0.095, 6,
                      "wood_warm" if k % 2 == 0 else "wood_mid")

    # ================= 左前武备区：长矛架 + 三面盾 + 征召旗 =================
    RX, RY = -4.62, 2.96
    for sx in (-1, 1):
        px = RX + sx * 0.86
        b.boxz("rack_post_%d" % (sx + 1), px, RY, TOP, TOP + 1.60, 0.15, 0.15, "wood_dark")
    b.beam("rack_brace", (RX - 0.86, RY - 0.42, TOP + 0.05), (RX - 0.86, RY - 0.02, TOP + 0.74),
           0.085, 0.080, "wood_mid")
    b.beam("rack_bar_top", (RX - 0.98, RY - 0.02, TOP + 1.40), (RX + 0.98, RY - 0.02, TOP + 1.40),
           0.13, 0.12, "wood_warm", up="Z")
    b.beam("rack_bar_mid", (RX - 0.96, RY + 0.02, TOP + 0.62), (RX + 0.96, RY + 0.02, TOP + 0.62),
           0.11, 0.10, "wood_mid", up="Z")
    # 四支长矛（高低错落，蓝白枪缨）
    for k, (ox, hh, lean) in enumerate(((-0.62, 2.60, -0.08), (-0.22, 2.86, -0.03), (0.22, 2.72, 0.05), (0.62, 2.94, 0.10))):
        butt = Vector((RX + ox * 1.05, RY + 0.20, TOP + 0.04))
        tip = Vector((RX + ox + lean, RY + 0.01, TOP + hh))
        dv = (tip - butt).normalized()
        b.beam("rack_spear_%d" % k, tuple(butt), tuple(tip), 0.052, 0.052, "wood_warm" if k % 2 else "wood_mid")
        b.taper("rack_spear_head_%d" % k, tuple(tip), tuple(tip + dv * 0.40), 0.15, 0.020, 0.062, 0.020, "iron")
        b.beam("rack_spear_collar_%d" % k, tuple(tip - dv * 0.05), tuple(tip + dv * 0.03), 0.086, 0.086, "gold")
        if k in (0, 3):
            base_c = tip - dv * 0.42
            tri = [tuple(base_c), tuple(base_c - dv * 0.28), tuple(base_c + Vector((0.28, -0.04, 0.10)))]
            vv = [tuple(Vector(t) + Vector((0, 0.022, 0))) for t in tri] + [tuple(Vector(t) - Vector((0, 0.022, 0))) for t in tri]
            ff = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
            b.add(BP.L.mesh_obj("MC_r2_spear_rag_%d" % k, vv, ff, b.m("team")), "rack_spear_rag_%d" % k)
    # 盾牌：蓝漆圆盾 ×2 + 木面鸢盾（梯形错落，靠在前侧）
    _r2_round_shield(b, "rack_shield_a", (RX - 0.56, RY + 0.40, TOP + 0.55), 0.45, face_mat="team",
                     trim_mat="team_trim", boss_mat="gold", tilt=18.0, yaw=6.0, segs=8)
    _r2_round_shield(b, "rack_shield_b", (RX + 0.34, RY + 0.42, TOP + 0.50), 0.42, face_mat="wood_warm",
                     trim_mat=None, boss_mat="iron", tilt=20.0, yaw=-8.0, segs=8)
    _r2_kite_shield(b, "rack_shield_kite", RX + 1.02, RY + 0.24, TOP, w=0.58, h=0.98, yaw=-8.0, lean=12.0)
    # 征召尖尾旗（左前角，与武备区同组；高度克制）
    PX, PY = -5.74, 4.98
    b.boxz("militia_banner_pole", PX, PY, TOP, TOP + 4.25, 0.125, 0.125, "wood_dark")
    b.box("militia_banner_finial", (PX, PY, TOP + 4.36), (0.20, 0.20, 0.20), "gold", rot=(D(45), 0, D(45)))
    _flag_xz(b, "militia_banner_flag", PX, PY, TOP + 4.12, 1.28, 0.66, dir_x=1, notch=0.34)

    # ================= 农用双轮手车（草捆 / 蓝布包 / 草叉 / 镰刀）+ 补给堆 =================
    _r2_handcart(b, "militia_cart", -2.95, 4.38, TOP, yaw_deg=-12.0)
    # 手车旁干草捆/木箱
    b.boxz("cart_hay_bale", -1.82, 4.46, TOP, TOP + 0.52, 0.82, 0.56, "straw", rot=(0, 0, D(9.0)))
    b.boxz("cart_hay_rope", -1.82, 4.46, TOP - 0.01, TOP + 0.54, 0.065, 0.60, "leather", rot=(0, 0, D(9.0)))
    # 补给堆（前缘中右，不挡入口土径）
    _simple_barrel(b, "supply_barrel_a", 1.30, 4.92, TOP, h=0.90, r=0.34, segs=7, mat="wood_warm", band="iron", phase=0.2)
    b.boxz("supply_crate_a", 1.90, 5.22, TOP, TOP + 0.58, 0.78, 0.56, "wood_mid", rot=(0, 0, D(-7.0)))
    b.boxz("supply_crate_b", 1.90, 5.22, TOP + 0.58, TOP + 1.06, 0.56, 0.44, "wood_warm", rot=(0, 0, D(11.0)))
    b.boxz("supply_crate_band", 1.90, 5.22, TOP + 0.24, TOP + 0.32, 0.81, 0.59, "wood_dark", rot=(0, 0, D(-7.0)))
    # 麻袋（一袋斜靠木箱）
    b.lathe("supply_sack_a", [(0.18, TOP, 2.48, 5.14), (0.27, TOP + 0.16, 2.48, 5.14), (0.24, TOP + 0.42, 2.48, 5.14),
                              (0.12, TOP + 0.54, 2.48, 5.14)], 6, "canvas_flax", phase=0.3)
    # 补给堆上搭一块蓝布（把蓝 / 象牙从帐顶延伸到生活区）
    b.box("supply_cloth_blue", (2.30, 5.20, TOP + 0.585), (0.48, 0.42, 0.06), "team", rot=(0, 0, D(14.0)))
    b.box("supply_cloth_trim", (2.46, 5.05, TOP + 0.545), (0.07, 0.36, 0.08), "team_trim", rot=(0, 0, D(14.0)))

    # ================= 营地氛围：短木栏 / 灯杆 / 木桶 =================
    _small_fence_x(b, "camp_fence_l", -6.02, -0.55, 1.72, n_posts=2, h=0.82)
    _small_fence_x(b, "camp_fence_r", 5.96, -0.45, 0.82, n_posts=2, h=0.82)
    _simple_barrel(b, "camp_water_barrel", -0.82, 4.88, TOP - 0.015, h=0.72, r=0.29, segs=7,
                   mat="wood_mid", band="iron", phase=0.4)
    # 主帐门侧吊灯（挂在主帐前左角柱上）
    lp0 = MT["matrix"] @ Vector((2.40 + 0.02, 2.20 + 0.02, TOP + 1.72))
    lp1 = MT["matrix"] @ Vector((2.40 + 0.02, 2.20 + 0.44, TOP + 1.72))
    b.beam("camp_lantern_arm", tuple(lp0), tuple(lp1), 0.060, 0.060, "iron", up="Z")
    lpw = Vector(lp1)
    b.beam("camp_lantern_hook", (lpw.x, lpw.y, lpw.z), (lpw.x, lpw.y, lpw.z - 0.10), 0.030, 0.030, "iron")
    build_lantern(b, "camp_lantern", lpw.x, lpw.y, lpw.z - 0.42, size=0.19, h=0.25)

    return b


# ---------------------------------------------------------------------------
# 03-R2. 骑士营 / KNIGHT CAMP —— 石拱门楼 + 三连尖山墙低马厩 + 三匹不同姿态战马
# ---------------------------------------------------------------------------

def _r2_heraldic_banner(b, name, x, y, z_top, w, h, thickness=0.055, emblem=True):
    """轻量蓝金尖底垂旗（约 46 tri）：布 + 顶金边 + 金环蓝心纹章（替代重型 R1 垂旗）。"""
    hw = w * 0.5
    body_h = h * 0.86
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -body_h), (0.0, -h), (-hw, -body_h)]
    b.extrude(name + "_cloth", prof, "Y", thickness, (x, z_top), "team", offset=y)
    yf = y + thickness * 0.5 + 0.02
    b.boxz(name + "_trim_top", x, yf, z_top - 0.10, z_top + 0.01, w + 0.04, 0.045, "team_trim")
    if emblem:
        b.flat_disc(name + "_emb", (x, y, z_top - body_h * 0.50), w * 0.25, thickness * 0.5 + 0.05, 10, "team_trim")
        b.flat_disc(name + "_emb_in", (x, y, z_top - body_h * 0.50), w * 0.12, thickness * 0.5 + 0.065, 8, "team")


def _r2_lance_rack(b, name, cx, cy, z0, n=4, yaw_deg=0.0):
    """靠墙短枪架：石墩 + 四支蓝白分段骑枪 + 金尖 + 小三角枪旗（不占院心）。"""
    cs, sn = math.cos(D(yaw_deg)), math.sin(D(yaw_deg))

    def P(lx, ly, lz):
        return (cx + lx * cs - ly * sn, cy + lx * sn + ly * cs, z0 + lz)

    b.boxz(name + "_base", cx, cy, z0, z0 + 0.16, 1.18, 0.64, "stone_mid", rot=(0, 0, D(yaw_deg)))
    b.beam(name + "_rail", P(-0.58, 0.0, 0.92), P(0.58, 0.0, 0.92), 0.085, 0.085, "wood_dark", up="Z")
    for k in range(n):
        ox = -0.42 + 0.84 * k / float(max(1, n - 1))
        butt = Vector(P(ox, 0.12, 0.06))
        tip = Vector(P(ox + 0.05 * math.sin(k * 2.1), -0.34, 2.86 + 0.12 * (k % 3)))
        d = (tip - butt).normalized()
        ln = (tip - butt).length
        for j, (t0, t1, rr, mm) in enumerate(((0.0, 0.55, 0.070, "wood_warm"), (0.55, 0.90, 0.068, "team"))):
            b.beam("%s_shaft_%d_%d" % (name, k, j), tuple(butt + d * (ln * t0)), tuple(butt + d * (ln * t1)),
                   rr * 1.12, rr, mm)
        c0 = butt + d * (ln * 0.90)
        b.taper("%s_tip_%d" % (name, k), tuple(c0), tuple(c0 + d * 0.62), 0.16, 0.020, 0.15, 0.020, "gold")
        if k in (0, 3):
            fc = c0 + d * 0.12
            tri = [tuple(fc + Vector((0.0, 0.03, 0.0))), tuple(fc + d * 0.36 + Vector((0.0, 0.03, 0.0))),
                   tuple(fc + Vector((0.0, 0.03, -0.38)))]
            vv = [tuple(Vector(t) + Vector((0, 0.018, 0))) for t in tri] + [tuple(Vector(t) - Vector((0, 0.018, 0))) for t in tri]
            ff = [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]
            b.add(BP.L.mesh_obj("KS_r2_%s_flag_%d" % (name, k), vv, ff, b.m("team" if k == 0 else "team_trim")),
                  "%s_flag_%d" % (name, k))


def build_knight_stables():
    b = ArchBuilder("骑士营", "KS")
    TOP = build_grounded_courtyard(
        b, -7.00, 7.00, -6.10, 6.10, top=0.22, thick=0.22, earth_inset=0.26,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------- 地面：不规则踩实院心 + 门洞石径 + 槽边干草（不做圆形展示圈） ----------------
    _ground_poly(b, "r2_yard_main",
                 [(-2.35, 1.05), (-1.75, -1.45), (0.45, -2.25), (3.20, -2.12), (6.18, -1.30), (6.25, 2.65),
                  (4.55, 5.25), (1.55, 5.35), (-0.75, 4.25), (-2.05, 3.05)], TOP + 0.012, "earth_dark")
    _ground_poly(b, "r2_yard_sand",
                 [(0.45, 0.25), (1.85, -0.55), (3.15, 0.05), (3.55, 1.60), (2.55, 3.15), (0.95, 3.05), (-0.15, 1.62)],
                 TOP + 0.016, "sand")
    _ground_poly(b, "r2_gate_path",
                 [(-5.42, 5.62), (-3.98, 5.62), (-3.92, 3.22), (-2.95, 2.90), (-2.72, 1.85), (-4.42, 1.72),
                  (-4.55, 3.10), (-5.38, 3.25)], TOP + 0.014, "paving")
    _ground_poly(b, "r2_straw_trough", [(4.35, 0.10), (5.35, -0.20), (6.15, 0.15), (6.05, 2.65), (4.65, 2.80),
                                        (4.10, 1.55)], TOP + 0.020, "straw")
    _ground_poly(b, "r2_straw_stalls", [(-2.28, -2.75), (6.25, -2.75), (6.05, -1.55), (-2.05, -1.38)], TOP + 0.014, "earth_dark")
    # 主道上的两块石板（从门洞通向院心，窄而不铺张）
    for k, (px, py, ww, dd, rz) in enumerate(((-4.55, 2.72, 1.15, 0.54, 4), (-3.82, 2.10, 1.05, 0.52, -7))):
        b.boxz("gate_path_slab_%d" % k, px, py, TOP - 0.012, TOP + 0.040, ww, dd, "paving", rot=(0, 0, D(rz)))

    # ================= 1. 前左：厚重石拱门楼（高入口块 + 纹章 + 垛口 + 短屏墙） =================
    GX, GY0, GY1 = -4.70, 3.10, 5.35
    GY = (GY0 + GY1) * 0.5
    GW, GD = 3.60, GY1 - GY0
    Z_SPRING = TOP + 2.48          # 2.70
    Z_ARCH_R_OUT = 1.70
    Z_BODY_TOP = 5.55
    # 拱券 + 门柱（半圆石拱，洞宽 2.02，拱肩与门柱相连）
    build_archway_y(b, "gate_arch", GX, GY0, GY1, 2.02, TOP, Z_SPRING, 0.70,
                    mat="limestone", segs=8, keystone_mat="limestone_mid")
    # 门柱通高延伸 + 石基座（把拱券两肩填实）
    for sx in (-1, 1):
        px = GX + sx * 1.36
        b.boxz("gate_pier_%d" % (sx + 1), px, GY, TOP + 2.44, Z_BODY_TOP, 0.72, GD + 0.02, "limestone")
        b.boxz("gate_pier_base_%d" % (sx + 1), px, GY, TOP, TOP + 1.02, 0.90, GD + 0.16, "limestone_mid")
    # 拱上大墙块（同时构成门洞顶）
    b.boxz("gate_upper_block", GX, GY, TOP + 4.10, Z_BODY_TOP, GW + 0.10, GD + 0.04, "limestone")
    # 门洞内部：深色隧道底 + 半开木门扇
    b.boxz("gate_tunnel_dark", GX, GY0 + 0.34, TOP + 0.03, TOP + 3.45, 1.98, 0.06, "void")
    b.boxz("gate_tunnel_floor", GX, GY0 + 0.65, TOP, TOP + 0.055, 2.02, 1.60, "earth_dark")
    for sx in (-1, 1):
        hx = GX + sx * 1.06
        b.box("gate_leaf_%d" % (sx + 1), (hx, GY0 + 0.55, TOP + 1.42), (0.16, 1.05, 2.36), "wood_dark",
              rot=(0, 0, D(sx * 9.0)))
    # 门洞前沿石阶（两级）
    b.boxz("gate_step_top", GX, 5.58, TOP, TOP + 0.30, 2.64, 0.62, "stone_mid")
    b.boxz("gate_step_low", GX, 5.93, TOP, TOP + 0.15, 2.92, 0.56, "limestone_mid")
    # 纹章石匾 + 骑士盾徽（马首剪影，面朝 +X）
    b.boxz("gate_tablet", GX, GY1 + 0.07, 4.46, 5.48, 1.72, 0.16, "limestone_mid")
    b.boxz("gate_tablet_cap", GX, GY1 + 0.09, 5.42, 5.58, 1.94, 0.24, "limestone")
    _knight_crest(b, "gate_crest", GX, GY1 + 0.15, 4.985, s=0.55)
    # 檐口 + 女儿墙 + 垛口 + 顶部深色平台
    b.boxz("gate_cornice", GX, GY, Z_BODY_TOP - 0.02, Z_BODY_TOP + 0.20, GW + 0.36, GD + 0.36, "limestone_mid")
    ZP0 = Z_BODY_TOP + 0.20
    b.boxz("gate_roof_deck", GX, GY, ZP0 - 0.02, ZP0 + 0.05, GW - 0.20, GD - 0.20, "roof_edge")
    # 四周女儿墙（前后 + 左右），高 0.42
    for tag, xx, yy, ww, dd in (("f", GX, GY1 + 0.08, GW + 0.30, 0.24), ("b", GX, GY0 - 0.08, GW + 0.30, 0.24),
                                 ("l", GX - GW * 0.5 - 0.03, GY, 0.24, GD + 0.26),
                                 ("r", GX + GW * 0.5 + 0.03, GY, 0.24, GD + 0.26)):
        b.boxz("gate_parapet_" + tag, xx, yy, ZP0, ZP0 + 0.42, ww, dd, "limestone")
    # 正面 4 + 右侧 2 个垛口（有真实空隙，镜头可见面足够读出垛口节奏）
    for k, ox in enumerate((-1.42, -0.52, 0.52, 1.42)):
        b.boxz("gate_merlon_f_%d" % k, GX + ox, GY1 + 0.08, ZP0 + 0.42, ZP0 + 0.76, 0.58, 0.27, "limestone_mid")
    for k, oy in enumerate((-0.82, 0.82)):
        b.boxz("gate_merlon_s_%d" % k, GX + GW * 0.5 + 0.03, GY + oy, ZP0 + 0.42,
               ZP0 + 0.70, 0.26, 0.56, "limestone")
    # 纹章两侧短垂旗（挂在门楼正面，克制长度，不立高杆）
    for i, sx in enumerate((-1, 1)):
        bx = GX + sx * 1.34
        b.beam("gate_banner_arm_%d" % i, (bx - 0.40, GY1 + 0.25, 4.88), (bx + 0.40, GY1 + 0.25, 4.88),
               0.085, 0.085, "wood_dark", up="Z")
        _r2_heraldic_banner(b, "gate_banner_%d" % i, bx, GY1 + 0.33, 4.80, 0.72, 1.58, thickness=0.06)
    # 门楼壁灯 ×2（门洞两侧）
    for i, sx in enumerate((-1, 1)):
        lx = GX + sx * 1.36
        b.beam("gate_lamp_arm_%d" % i, (lx, GY1 + 0.05, TOP + 2.48), (lx, GY1 + 0.38, TOP + 2.48),
               0.085, 0.085, "iron", up="Z")
        build_lantern(b, "gate_lamp_%d" % i, lx, GY1 + 0.38, TOP + 2.16, size=0.19, h=0.25)
    # 短纹章屏墙（门楼右侧，形成「短门屏」而非第二座塔；蓝布挂旗 + 金饰线）
    SW_X0, SW_X1, SW_Y = -2.90, -1.55, 5.06
    SW_TOP = TOP + 2.68
    b.boxz("gate_screen_wall", (SW_X0 + SW_X1) * 0.5, SW_Y, TOP, SW_TOP, SW_X1 - SW_X0, 0.34, "limestone")
    b.boxz("gate_screen_base", (SW_X0 + SW_X1) * 0.5, SW_Y, TOP, TOP + 0.52, SW_X1 - SW_X0 + 0.10, 0.44, "limestone_mid")
    b.boxz("gate_screen_cap", (SW_X0 + SW_X1) * 0.5, SW_Y, SW_TOP, SW_TOP + 0.16, SW_X1 - SW_X0 + 0.16, 0.46, "limestone_mid")
    b.boxz("gate_screen_merlon_0", (SW_X0 + SW_X1) * 0.5, SW_Y, SW_TOP + 0.16, SW_TOP + 0.40, 0.70, 0.34, "limestone")
    b.beam("gate_screen_flag_arm", (-2.74, SW_Y + 0.28, SW_TOP - 0.04), (-2.08, SW_Y + 0.28, SW_TOP - 0.04),
           0.070, 0.070, "wood_dark", up="Z")
    _r2_heraldic_banner(b, "gate_screen_banner", -2.40, SW_Y + 0.34, SW_TOP + 0.02, 0.68, 1.24, thickness=0.055)

    # ================= 2. 后侧：三连尖山墙低马厩（每开间独立山墙，非单坡大棚） =================
    BAY_X = (-1.05, 1.95, 4.95)
    BAY_HALF = 1.45
    BAY_Y0, BAY_Y1 = -5.72, -2.62
    EAVE_Z = 2.95
    RIDGE_Z = (4.52, 4.28, 4.52)
    STALL_TOP = 2.82
    # 后墙（毛石） + 两端侧墙 + 石基
    b.boxz("stable_back_wall", 1.95, BAY_Y0 - 0.04, TOP, EAVE_Z, 8.98, 0.24, "limestone")
    b.boxz("stable_back_base", 1.95, BAY_Y0 - 0.06, TOP, TOP + 0.62, 9.06, 0.34, "limestone_mid")
    for sx, xx in ((-1, -2.53), (1, 6.43)):
        b.boxz("stable_end_wall_%d" % (sx + 1), xx, (BAY_Y0 + BAY_Y1) * 0.5, TOP, EAVE_Z, 0.24, 3.24, "limestone")
        b.boxz("stable_end_base_%d" % (sx + 1), xx, (BAY_Y0 + BAY_Y1) * 0.5, TOP, TOP + 0.62, 0.34, 3.30, "limestone_mid")
    # 内部隔墙（三开间之间，深 2.2 m，高到檐下）
    for k, xx in enumerate((0.45, 3.45)):
        b.boxz("stable_partition_%d" % k, xx, -4.48, TOP, 2.62, 0.13, 2.30, "wood_mid")
    # 每开间：单坡对屋面（独立山墙）+ 前檐柱 + 木构山墙 + 前额枋 + 暗内衬 + 干草
    for bi, cx in enumerate(BAY_X):
        rz = RIDGE_Z[bi]
        name = "bay%d" % (bi + 1)
        # 屋面（脊沿 Y，前山墙朝 +Y）
        b.roof_gable_y(name + "_roof", BAY_Y0 - 0.05, BAY_Y1 + 0.26, cx - BAY_HALF - 0.04, cx + BAY_HALF + 0.04,
                       cx, EAVE_Z, rz, 0.16, "team", bottom=False)
        b.roof_ridge(name + "_ridge", (cx, BAY_Y0 - 0.10, rz + 0.045), (cx, BAY_Y1 + 0.30, rz + 0.045),
                     w=0.23, t=0.15, mat="roof_edge")
        # 前山墙封檐板（沿两坡前缘的人字木）
        for sx in (-1, 1):
            ex = cx + sx * (BAY_HALF + 0.10)
            b.beam("%s_barge_%d" % (name, sx + 1), (cx, BAY_Y1 + 0.33, rz + 0.03),
                   (ex, BAY_Y1 + 0.33, EAVE_Z - 0.02), 0.11, 0.15, "wood_dark", up="Z")
        # 前山墙三角（暖灰泥 + 露明木架）
        gh = rz - EAVE_Z
        b.prism_tri_y(name + "_gable", cx, BAY_Y1, 0.18, EAVE_Z, BAY_HALF * 2.0, gh, "plaster")
        # 山墙木构：系梁 + 中柱 + 两斜撑（各一根方木，保证平面着色下读得出框架）
        b.beam(name + "_tie", (cx - BAY_HALF, BAY_Y1 + 0.045, EAVE_Z + 0.02),
               (cx + BAY_HALF, BAY_Y1 + 0.045, EAVE_Z + 0.02), 0.14, 0.16, "wood_dark", up="Z")
        b.boxz(name + "_king", cx, BAY_Y1 + 0.045, EAVE_Z + 0.02, rz - 0.10, 0.14, 0.13, "wood_dark")
        b.beam("%s_strut_0" % name, (cx - 0.80, BAY_Y1 + 0.05, EAVE_Z + 0.10),
               (cx - 0.08, BAY_Y1 + 0.05, EAVE_Z + gh * 0.62), 0.10, 0.10, "wood_mid", up="Z")
        # 山墙阁楼小门 / 草料口：深色方洞 + 外挑干草（中间开间改为暖光小圆窗）
        if bi != 1:
            b.boxz(name + "_loft_hatch", cx, BAY_Y1 + 0.10, EAVE_Z + 0.26, EAVE_Z + 0.74, 0.62, 0.06, "roof_edge")
            b.boxz(name + "_loft_hay", cx, BAY_Y1 + 0.15, EAVE_Z + 0.42, EAVE_Z + 0.72, 0.38, 0.11, "straw")
        else:
            b.flat_disc(name + "_loft_oculus", (cx, BAY_Y1 + 0.095, EAVE_Z + 0.50), 0.25, 0.0, 8, "glass_amber")
            b.flat_ring(name + "_loft_oculus_ring", (cx, BAY_Y1 + 0.095, EAVE_Z + 0.50), 0.25, 0.36, 0.02, 8, "wood_dark")
            b.flat_ring(name + "_loft_oculus_trim", (cx, BAY_Y1 + 0.108, EAVE_Z + 0.50), 0.34, 0.37, 0.0, 8, "team_trim")
        # 前檐柱（两端）+ 柱础 + 前额枋（开间通透，不封门）
        for sx in (-1, 1):
            px = cx + sx * (BAY_HALF - 0.05)
            b.boxz("%s_post_%d" % (name, sx + 1), px, BAY_Y1 + 0.02, TOP, EAVE_Z, 0.22, 0.22, "wood_dark")
        b.beam(name + "_lintel", (cx - BAY_HALF, BAY_Y1 + 0.02, EAVE_Z - 0.10),
               (cx + BAY_HALF, BAY_Y1 + 0.02, EAVE_Z - 0.10), 0.22, 0.22, "team", up="Z")
        # 开间 1、2 后墙挂蓝金纹章垂幔（深蓝衬底 + 顶部金线；开间 3 交给浅石墙 + 草堆衬深色马）
        if bi != 2:
            b.boxz(name + "_inner_back", cx, BAY_Y0 + 0.30, TOP + 0.74, 2.36, 2.20, 0.075, "team")
            b.boxz(name + "_inner_trim", cx, BAY_Y0 + 0.345, 2.20, 2.26, 2.24, 0.085, "team_trim")
        else:
            # 开间 3 后墙干草堆（突出第三匹马的浅背景）
            b.boxz(name + "_rear_hay", cx + 0.20, BAY_Y0 + 0.62, TOP + 0.05, TOP + 0.98, 1.55, 0.72, "straw",
                   rot=(0, 0, D(3.0)))
        # 开间 1、2 角落干草（有生活/作业痕迹）
        if bi == 0:
            b.boxz(name + "_hay", cx - 0.74, BAY_Y0 + 0.78, TOP, TOP + 0.72, 0.78, 0.70, "straw")
            b.boxz(name + "_hay_rope", cx - 0.74, BAY_Y0 + 0.78, TOP, TOP + 0.74, 0.07, 0.74, "leather")
        elif bi == 1:
            b.boxz(name + "_hay", cx + 0.66, BAY_Y0 + 0.74, TOP, TOP + 0.66, 0.74, 0.68, "straw")
            # 隔墙挂蓝毯（在开间 2 左隔墙前侧）
            b.box("bay2_tack_blanket", (cx - 1.40, BAY_Y1 + 0.18, 1.72), (0.06, 0.56, 0.88), "team",
                  rot=(0, 0, D(2.0)))
            b.box("bay2_tack_trim_top", (cx - 1.40, BAY_Y1 + 0.18, 2.13), (0.075, 0.60, 0.085), "team_trim")

    # 开间 3 前部：半高木隔栏（上缘蓝漆压顶），第三匹马只露上身与头颈
    CX3 = BAY_X[2]
    GATE_TOP = TOP + 1.46
    b.boxz("stall3_gate_panel", CX3, BAY_Y1, TOP, GATE_TOP - 0.16, 2.62, 0.12, "team")
    for k, zz in enumerate((TOP + 0.42, TOP + 0.92)):
        b.boxz("stall3_gate_rail_%d" % k, CX3, BAY_Y1 + 0.025, zz, zz + 0.11, 2.68, 0.14, "wood_dark")
    b.boxz("stall3_gate_blue", CX3, BAY_Y1 + 0.02, GATE_TOP - 0.18, GATE_TOP, 2.72, 0.16, "team")
    b.boxz("stall3_gate_trim", CX3, BAY_Y1 + 0.025, GATE_TOP, GATE_TOP + 0.075, 2.74, 0.18, "team_trim")
    for k, ox in enumerate((-0.88, 0.0, 0.88)):
        b.boxz("stall3_gate_strap_%d" % k, CX3 + ox, BAY_Y1 + 0.07, TOP + 0.08, GATE_TOP - 0.16, 0.075, 0.04, "iron")
    # 开间 1 的半开蓝漆腰门（向左前斜开，半开状态不堵视线）+ 开间 2 右侧小栏板
    b.box("bay1_halfdoor", (BAY_X[0] + 0.42, BAY_Y1 + 0.58, TOP + 0.62), (1.18, 0.10, 1.16), "wood_mid",
          rot=(0, 0, D(42.0)))
    b.box("bay1_halfdoor_blue", (BAY_X[0] + 0.44, BAY_Y1 + 0.65, TOP + 0.78), (0.98, 0.055, 0.52), "team",
          rot=(0, 0, D(42.0)))
    b.box("bay1_halfdoor_trim", (BAY_X[0] + 0.45, BAY_Y1 + 0.68, TOP + 1.07), (1.01, 0.060, 0.075), "team_trim",
          rot=(0, 0, D(42.0)))
    b.box("bay1_halfdoor_rail", (BAY_X[0] + 0.40, BAY_Y1 + 0.55, TOP + 0.16), (1.20, 0.13, 0.11), "wood_dark",
          rot=(0, 0, D(42.0)))
    # 右侧山墙（+X）暖光小尖窗 + 外露木撑
    _lancet_side_x(b, "stable_side_window", 6.55, -4.15, 1.50, 0.58, 1.18, "glass_amber", frame_mat="limestone",
                   recess_mat="roof_edge")
    b.beam("stable_side_brace", (6.57, -2.95, TOP + 0.08), (6.57, -3.80, 2.42), 0.13, 0.14, "wood_dark", up="X")

    # ================= 3. 三匹不同的马：院心披鞍米灰马 / 槽前低头栗马 / 隔栏后深色马 =================
    # 1) 院心 3/4 位：昂首披鞍，蓝金鞍毯
    BP.build_static_stabled_horse(b, "horse_hero", (0.98, 1.55, TOP), -68.0, scale=1.10,
                                  coat="horse_coat", dark="horse_dark", blanket="team", trim="team_trim",
                                  pose="stand", kit="full", partial=False)
    # 2) 长槽前：低头吃草，栗色，仅蓝毯与笼头
    BP.build_static_stabled_horse(b, "horse_feed", (3.48, 1.32, TOP), -90.0, scale=1.02,
                                  coat="horse_chestnut", dark="horse_dark", blanket="team_trim", trim="team",
                                  pose="feed", kit="blanket", partial=False)
    # 3) 开间 3 隔栏后：深褐马，仅保留上身 / 颈 / 头 / 鬃（腿尾被半高隔栏与屋面遮住）
    BP.build_static_stabled_horse(b, "horse_stall", (CX3, -3.58, TOP), 0.0, scale=1.03,
                                  coat="horse_dark", dark="horse_dark", blanket="team", trim="team_trim",
                                  pose="stand", kit="halter", partial=True, mane_mat="void")

    # 共用长饲槽（石基 + 木槽 + 干草 / 饮水 + 端头石帽）——槽口对齐低头马口鼻
    TX, TY = 5.62, 1.28
    b.boxz("trough_plinth", TX, TY, TOP, TOP + 0.17, 0.94, 2.84, "limestone_mid")
    b.boxz("trough_body", TX, TY, TOP + 0.15, TOP + 0.86, 0.74, 2.58, "wood_mid")
    b.boxz("trough_side_l", TX - 0.31, TY, TOP + 0.80, TOP + 0.95, 0.12, 2.70, "wood_dark")
    b.boxz("trough_side_r", TX + 0.31, TY, TOP + 0.80, TOP + 0.95, 0.12, 2.70, "wood_dark")
    b.boxz("trough_inner", TX, TY, TOP + 0.855, TOP + 0.90, 0.50, 2.46, "earth_dark")
    b.boxz("trough_hay", TX - 0.02, TY - 0.42, TOP + 0.885, TOP + 0.965, 0.42, 1.22, "straw")
    b.boxz("trough_water", TX - 0.02, TY + 0.58, TOP + 0.890, TOP + 0.925, 0.40, 1.04, "glass_teal")
    for sy in (-1.31, 1.31):
        b.boxz("trough_end", TX, TY + sy, TOP + 0.16, TOP + 0.99, 0.84, 0.16, "wood_dark")
        b.boxz("trough_end_cap", TX, TY + sy, TOP + 0.98, TOP + 1.07, 0.94, 0.26, "limestone")
    # 槽端干草叉（喂食作业痕迹）
    b.beam("trough_pitchfork_shaft", (4.74, 3.02, TOP + 0.04), (5.05, 3.10, 1.96), 0.048, 0.048, "wood_warm")
    for k, off in enumerate((-0.09, 0.0, 0.09)):
        b.taper("trough_pitchfork_tine_%d" % k, (5.05 + off * 0.8, 3.10, 1.94), (5.10 + off, 3.11, 2.30),
                0.036, 0.014, 0.036, 0.014, "iron")
    # 槽边/栏前两捆干草（一底一叠）
    for k, (hx, hy, hz, w, d, rz) in enumerate(((6.04, -1.84, 0.0, 0.92, 0.64, 3.0), (5.92, -1.94, 0.60, 0.86, 0.60, -4.0))):
        z0 = TOP + hz
        b.boxz("knight_hay_%d" % k, hx, hy, z0, z0 + 0.60, w, d, "straw", rot=(0, 0, D(rz)))
        b.boxz("knight_hay_rope_%d" % k, hx, hy, z0 - 0.01, z0 + 0.615, 0.06, d + 0.04, "leather", rot=(0, 0, D(rz)))
    # 开间 2 前干草捆
    b.boxz("bay2_hay_front", 2.98, -2.28, TOP, TOP + 0.56, 0.78, 0.60, "straw", rot=(0, 0, D(-5.0)))

    # ================= 4. 庭院与入口：小枪架 / 鞍架 / 上马石 / 短栏 =================
    _r2_lance_rack(b, "gate_lance_rack", -1.72, 4.46, TOP, n=4, yaw_deg=-4.0)
    _saddle_stand(b, "saddle_stand", -0.72, 2.86, TOP)
    # 上马石（院心左侧，靠门道）
    b.boxz("mount_block", -0.78, 3.76, TOP, TOP + 0.44, 1.04, 0.76, "limestone")
    b.boxz("mount_block_step", -0.78, 4.22, TOP, TOP + 0.22, 1.24, 0.34, "limestone_mid")
    b.boxz("mount_block_cap", -0.78, 3.76, TOP + 0.42, TOP + 0.50, 1.12, 0.84, "stone_mid")
    # 前缘短木栏（右侧留出槽区视线，不围合）
    build_fence_segment(b, "knight_fence_front_a", (1.45, 5.62), (3.42, 5.62), TOP, h=0.88, n_posts=2,
                        mat="wood_mid", rail_mat="wood_warm")
    build_fence_segment(b, "knight_fence_front_b", (3.42, 5.62), (5.42, 5.62), TOP, h=0.88, n_posts=2,
                        mat="wood_mid", rail_mat="wood_warm")
    # 院灯：开间 2 檐下 + 开间 3 门柱 + 院门内侧（克制自发光）
    build_lantern(b, "stable_lantern_bay2", BAY_X[1] - 1.26, BAY_Y1 + 0.18, 2.22, size=0.18, h=0.24)
    build_lantern(b, "stable_lantern_bay3", BAY_X[2] + 1.26, BAY_Y1 + 0.18, 2.22, size=0.18, h=0.24)
    build_lantern(b, "stable_lantern_yard", 4.62, -2.50, 2.20, size=0.17, h=0.23)

    return b


def _ngon_banner(b, name, cx, cy, offset_r, face_deg, u_off, z_top, w, h, thick=0.055, emblem=True):
    """挂在正 n 边形立面上的蓝金尖底垂旗：切向 u_off 偏移，外法线由 face_deg 定。"""
    a = D(face_deg)
    n = Vector((math.cos(a), math.sin(a), 0.0))
    t = Vector((-math.sin(a), math.cos(a), 0.0))
    base = Vector((cx, cy, 0.0)) + n * offset_r + t * u_off

    def P(u, z, dn=0.0):
        return tuple(base + t * u + n * dn + Vector((0.0, 0.0, z)))

    hw = w * 0.5
    bh = h * 0.86
    prof = [(-hw, 0.0), (hw, 0.0), (hw, -bh), (0.0, -h), (-hw, -bh)]
    m = len(prof)
    front = [P(u, z_top + z, thick) for u, z in prof]
    back = [P(u, z_top + z, 0.0) for u, z in prof]
    verts = front + back
    faces = [tuple(range(m)), tuple(reversed(range(m, 2 * m)))]
    for i in range(m):
        j = (i + 1) % m
        faces.append((i, j, m + j, m + i))
    ob = BP._mesh_obj_world("%s_%s_cloth" % (b.prefix, name), verts, faces, b.m("team"), recalc=True)
    b.add(ob, name + "_cloth")
    b.beam(name + "_trim_top", P(-hw - 0.02, z_top - 0.035, thick * 0.55), P(hw + 0.02, z_top - 0.035, thick * 0.55),
           0.090, 0.085, "team_trim", up="Z")
    if emblem:
        zm = z_top - bh * 0.50
        yaw = face_deg - 90.0
        b.flat_disc(name + "_emb", P(0.0, zm, thick + 0.010), w * 0.27, 0.0, 10, "team_trim", yaw=yaw)
        b.flat_disc(name + "_emb_in", P(0.0, zm, thick + 0.022), w * 0.13, 0.0, 8, "team", yaw=yaw)


def _ngon_lancet_placeholder():
    return None


# ---------------------------------------------------------------------------
# 04-R2. 礼拜堂 / CHAPEL —— 八角圣所 + 铜绿分面攒尖顶 + 中央发光采光亭 / 金日轮
# ---------------------------------------------------------------------------

def build_chapel():
    b = ArchBuilder("礼拜堂", "CH")
    TOP = build_grounded_courtyard(
        b, -5.90, 6.30, -7.00, 6.42, top=0.22, thick=0.22, earth_inset=0.22,
        earth_top=0.06, curb=0.16, base_mat="stone_dark", base_bevel=0.04, base_sub=0)

    # ---------------- 地面：前庭铺石 + 入口石径（不做大环道） ----------------
    _ground_poly(b, "chapel_forecourt",
                 [(-2.45, 4.72), (2.45, 4.72), (3.05, 5.55), (2.55, 5.92), (1.40, 5.98), (1.40, 6.38),
                  (-1.40, 6.38), (-1.40, 5.98), (-2.55, 5.92), (-3.05, 5.55)], TOP + 0.014, "paving")
    _ground_poly(b, "chapel_side_walk", [(1.68, 4.15), (2.60, 4.15), (3.35, 5.20), (2.64, 5.65), (1.72, 4.86)],
                 TOP + 0.013, "limestone_mid")
    _ground_poly(b, "chapel_rear_apron", [(2.32, -1.05), (5.65, -2.65), (5.95, -1.82), (2.95, -0.15)],
                 TOP + 0.012, "paving")

    # ================= 1. 八角圣所（主体 8 面石墙 + 8 根角柱 + 蓝金饰带） =================
    CX, CY, CR = 0.0, -0.55, 3.55
    APOTHEM = CR * math.cos(math.radians(22.5))
    WALL_BOT, WALL_TOP = 0.82, 6.34
    EAVE_Z, ROOF_TOP_Z = 6.50, 9.25
    # 两层八角石基（下层裙边 + 上层压顶）
    BP.build_ngon_wall_ring(b, "sanct_plinth", CX, CY, CR + 0.14, 8, TOP, 0.96, "limestone_mid",
                            phase_deg=22.5, thick=0.72)
    # 8 面石墙
    BP.build_ngon_wall_ring(b, "sanct_wall", CX, CY, CR, 8, WALL_BOT, WALL_TOP, "limestone",
                            phase_deg=22.5, thick=0.46)
    # 8 根角柱（强调径向节奏；柱础 + 柱身 +  simplification 柱头）
    verts = BP.ngon_pts(CX, CY, CR + 0.02, 8, 22.5)
    for k, (vx, vy) in enumerate(verts):
        ang = math.atan2(vy - CY, vx - CX)
        px, py = vx + math.cos(ang) * 0.05, vy + math.sin(ang) * 0.05
        b.boxz("sanct_pilaster_%d" % k, px, py, 1.04, 6.16, 0.42, 0.42, "limestone_mid", rot=(0, 0, ang))
    # 蓝金饰带（窄带，不做蓝墙） + 石檐口
    BP.build_ngon_wall_ring(b, "sanct_frieze_blue", CX, CY, CR + 0.02, 8, 6.16, 6.32, "team",
                            phase_deg=22.5, thick=0.52)
    BP.build_ngon_wall_ring(b, "sanct_cornice", CX, CY, CR + 0.04, 8, 6.30, 6.50, "limestone_mid",
                            phase_deg=22.5, thick=0.64)

    # 八角分面铜绿主屋面（8 个坡面 + 8 条戗脊 + 檐口封边 + 中腰环）
    BP.build_ngon_roof(b, "sanct_roof", CX, CY, 4.14, 1.52, EAVE_Z, ROOF_TOP_Z, 8, "bronze",
                       phase_deg=22.5, thick=0.17, bottom=False, rib_mat="bronze_dark", rib_w=0.12,
                       rib_t=0.105, eave_band=True, eave_mat="team", eave_w=0.23, eave_t=0.18,
                       mid_band_frac=0.52, mid_mat="bronze_dark", mid_w=0.17, mid_t=0.09)

    # ---- 中央圣光采光亭（八角鼓座 + 8 面琥珀/象牙发光窗 + 八角铜绿小尖顶） ----
    Z_LB0, Z_LG0, Z_LG1, Z_LT0, Z_LT1 = 9.14, 9.34, 10.14, 10.12, 10.38
    BP.build_ngon_wall_ring(b, "lantern_base", CX, CY, 1.68, 8, Z_LB0, 9.42, "bronze_dark",
                            phase_deg=22.5, thick=0.44)
    lg_pts = BP.ngon_pts(CX, CY, 1.30, 8, 22.5)
    for k in range(8):
        p0, p1 = lg_pts[k], lg_pts[(k + 1) % 8]
        zc = (Z_LG0 + Z_LG1) * 0.5
        gmat = "glass_amber" if k % 2 == 0 else "glass_ivory"
        b.beam("lantern_glass_%d" % k, (p0[0], p0[1], zc), (p1[0], p1[1], zc), 0.105, Z_LG1 - Z_LG0,
               gmat, up="Z")
        # 8 根铜绿竖棂（压住玻璃接缝）
        ang = math.atan2(p0[1] - CY, p0[0] - CX)
        mx, my = CX + math.cos(ang) * 1.34, CY + math.sin(ang) * 1.34
        b.boxz("lantern_mullion_%d" % k, mx, my, 9.28, 10.18, 0.155, 0.155, "bronze_dark", rot=(0, 0, ang))
    BP.build_ngon_wall_ring(b, "lantern_top_ring", CX, CY, 1.64, 8, Z_LT0, Z_LT1, "team",
                            phase_deg=22.5, thick=0.46)
    # 采光亭八角攒尖顶（不做出檐环，檐口已由 top_ring 收边）
    BP.build_ngon_roof(b, "lantern_cap", CX, CY, 1.96, 0.16, Z_LT1 - 0.02, 12.06, 8, "team",
                       phase_deg=22.5, thick=0.14, bottom=False, rib_mat="bronze_dark", rib_w=0.085,
                       rib_t=0.075, eave_band=False)
    # 中央金日轮（8 道金芒 + 金 hub + 尖顶）：小体量、高可读，不镀满屋顶
    SUN_Z = 12.02
    b.vcyl("sun_hub", CX, CY, SUN_Z - 0.04, SUN_Z + 0.24, 0.24, 8, "gold", phase=0.2)
    for k in range(8):
        a = D(k * 45 + 22.5)
        p0 = (CX + math.cos(a) * 0.22, CY + math.sin(a) * 0.22, SUN_Z + 0.12)
        p1 = (CX + math.cos(a) * 0.82, CY + math.sin(a) * 0.82, SUN_Z + 0.06)
        b.taper("sun_ray_%d" % k, p0, p1, 0.145, 0.022, 0.095, 0.022, "gold")
    b.box("sun_halo", (CX, CY, SUN_Z - 0.03), (0.98, 0.98, 0.055), "team_trim", rot=(0, D(45), 0))
    b.taper("sanct_finial_tip", (CX, CY, SUN_Z + 0.24), (CX, CY, SUN_Z + 0.58), 0.09, 0.016, 0.09, 0.016, "gold")

    # ================= 2. 主圣所彩窗（八角立面）+ 正立面玫瑰窗 =================
    # 玫瑰窗：正对前庭的 +Y 面，位于门廊山墙之上、蓝金饰带之下
    ROSE_Z = 5.34
    _rose_window(b, CX, ROSE_Z, CY + APOTHEM + 0.25, r_glass=0.64, r_outer=0.80)
    # 前右 / 正右 / 前左三个立面尖拱彩窗（自发光克制：琥珀 / 青 / 深蓝交替）
    BP.build_ngon_lancet(b, "sanct_win_ne", CX, CY, APOTHEM, 45.0, 3.28, 0.64, 2.15, "glass_amber",
                         frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.46, mullion=False)
    BP.build_ngon_lancet(b, "sanct_win_e", CX, CY, APOTHEM, 0.0, 4.00, 0.56, 1.62, "glass_teal",
                         frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.46, mullion=False)
    BP.build_ngon_lancet(b, "sanct_win_nw", CX, CY, APOTHEM, 135.0, 2.55, 0.54, 1.72, "glass_deep",
                         frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.46, mullion=False)

    # 圣所立面蓝金垂旗（正面玫瑰窗两侧 + 前右 / 正右立面各一，蓝布金边与纹章）
    _ngon_banner(b, "sanct_banner_f_l", CX, CY, APOTHEM + 0.27, 90.0, 1.05, 6.06, 0.46, 1.62, thick=0.055)
    _ngon_banner(b, "sanct_banner_f_r", CX, CY, APOTHEM + 0.27, 90.0, -1.05, 6.06, 0.46, 1.62, thick=0.055)
    _ngon_banner(b, "sanct_banner_ne", CX, CY, APOTHEM + 0.27, 45.0, -0.86, 5.92, 0.56, 1.96, thick=0.055)
    _ngon_banner(b, "sanct_banner_e", CX, CY, APOTHEM + 0.27, 0.0, 0.86, 5.70, 0.56, 1.72, thick=0.055)

    # ================= 3. 右侧小八角副堂（放射礼拜室，低一档的铜绿屋顶） =================
    SX, SY, SR = 4.02, -2.25, 1.75
    SAP = SR * math.cos(math.radians(22.5))
    BP.build_ngon_wall_ring(b, "side_chapel_plinth", SX, SY, SR + 0.08, 8, TOP, 0.94, "limestone_mid",
                            phase_deg=22.5, thick=0.52)
    BP.build_ngon_wall_ring(b, "side_chapel_wall", SX, SY, SR, 8, 0.88, 3.34, "limestone",
                            phase_deg=22.5, thick=0.38)
    BP.build_ngon_roof(b, "side_chapel_roof", SX, SY, 2.16, 0.14, 3.48, 5.18, 8, "bronze",
                       phase_deg=22.5, thick=0.14, bottom=False, rib_mat="bronze_dark", rib_w=0.085,
                       rib_t=0.075, eave_band=False)
    b.box("side_chapel_finial", (SX, SY, 5.24), (0.15, 0.15, 0.15), "gold", rot=(D(45), D(45), 0))
    BP.build_ngon_lancet(b, "side_chapel_win_a", SX, SY, SAP, 45.0, 1.08, 0.54, 1.62, "glass_amber",
                         frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.38)
    BP.build_ngon_lancet(b, "side_chapel_win_b", SX, SY, SAP, 0.0, 1.08, 0.54, 1.62, "glass_teal",
                         frame_mat="limestone", recess_mat="roof_edge", wall_thick=0.38)

    # ================= 4. 前左石钟楼（与圣所 / 门廊共用石基与连廊，铜绿尖顶呼应主屋顶） =================
    TCX, TCY, THW = -3.72, 3.18, 1.00
    TX0, TX1, TY0, TY1 = TCX - THW, TCX + THW, TCY - THW, TCY + THW
    # 钟楼—门廊连廊小石厅（把钟楼、八角圣所、门廊焊成一个整体）
    b.boxz("tower_link_block", -2.20, 3.18, TOP, 2.92, 1.20, 1.46, "limestone")
    b.boxz("tower_link_cap", -2.20, 3.18, 2.90, 3.08, 1.34, 1.60, "limestone_mid")
    # 钟楼基座
    b.boxz("tower_plinth", TCX, TCY, TOP, 1.02, 2.54, 2.54, "limestone_mid")
    b.boxz("tower_plinth_cap", TCX, TCY, 0.98, 1.16, 2.66, 2.66, "limestone")
    shell_walls(b, "tower_shaft", TX0, TX1, TY0, TY1, 1.02, 7.46, "limestone")
    # 四角隅石
    for i, (qx, qy) in enumerate(((TX1 - 0.16, TY0 + 0.16),
                                   (TX0 + 0.16, TY1 - 0.16), (TX1 - 0.16, TY1 - 0.16))):
        b.boxz("tower_quoin_%d" % i, qx, qy, 1.10, 7.42, 0.27, 0.27, "limestone_mid")
    # 两道石腰线 + 蓝金漆带（克制，仅一道蓝带）
    for k, (za, zb, ww) in enumerate(((3.28, 3.46, 2.18), (5.96, 6.14, 2.18))):
        b.boxz("tower_belt_%d" % k, TCX, TCY, za, zb, ww, ww, "limestone_mid")
    b.boxz("tower_frieze_blue", TCX, TCY, 6.36, 6.70, 2.145, 2.145, "team")
    b.boxz("tower_frieze_trim", TCX, TCY, 6.70, 6.77, 2.17, 2.17, "team_trim")
    # 钟楼窗：+X 侧尖拱彩窗 + +Y 正立面尖拱窗
    _lancet_side_x(b, "tower_win_r", TX1, TCY, 4.42, 0.58, 1.66, "glass_amber", frame_mat="limestone",
                   recess_mat="roof_edge")
    tw, wz = 0.58, 4.34
    dark_f = [(-tw * 0.5, 0.0), (tw * 0.5, 0.0), (tw * 0.5, 1.02), (0.0, 1.42), (-tw * 0.5, 1.02)]
    b.extrude("tower_win_f_dark", dark_f, "Y", 0.06, (TCX, wz), "roof_edge", offset=TY1 + 0.025)
    glass_f = [(-tw * 0.27, 0.08), (tw * 0.27, 0.08), (tw * 0.27, 0.96), (0.0, 1.28), (-tw * 0.27, 0.96)]
    b.extrude("tower_win_f_glass", glass_f, "Y", 0.035, (TCX, wz), "glass_teal", offset=TY1 + 0.072)
    b.boxz("tower_win_f_mullion", TCX, TY1 + 0.10, wz + 0.06, wz + 1.34, 0.055, 0.05, "limestone")
    b.boxz("tower_win_f_sill", TCX, TY1 + 0.11, wz - 0.10, wz + 0.04, tw + 0.24, 0.22, "limestone")
    # 钟室：叠涩檐口 + 四角石柱 + 矮护墙 + 四面尖拱券
    BZ0 = 7.44
    b.boxz("belfry_cornice_a", TCX, TCY, BZ0, BZ0 + 0.16, 2.42, 2.42, "limestone")
    b.boxz("belfry_cornice_b", TCX, TCY, BZ0 + 0.14, BZ0 + 0.32, 2.64, 2.64, "limestone_mid")
    PZ0 = BZ0 + 0.32
    PZ1 = PZ0 + 1.92
    for i, (px, py) in enumerate(((TX0 + 0.20, TY0 + 0.20), (TX1 - 0.20, TY0 + 0.20),
                                   (TX0 + 0.20, TY1 - 0.20), (TX1 - 0.20, TY1 - 0.20))):
        b.boxz("belfry_pier_%d" % i, px, py, PZ0, PZ1, 0.36, 0.36, "limestone")
    PAR_H = 0.40
    for tag, bx, by, bw, bd in (("f", TCX, TY1 - 0.10, 2.02, 0.17), ("b", TCX, TY0 + 0.10, 2.02, 0.17),
                                 ("l", TX0 + 0.10, TCY, 0.17, 2.02), ("r", TX1 - 0.10, TCY, 0.17, 2.02)):
        b.boxz("belfry_parapet_" + tag, bx, by, PZ0, PZ0 + PAR_H, bw, bd, "limestone")
    for tag, bx, by, bw, bd in (("f", TCX, TY1 - 0.10, 2.12, 0.24), ("r", TX1 - 0.10, TCY, 0.24, 2.12)):
        b.boxz("belfry_coping_" + tag, bx, by, PZ0 + PAR_H, PZ0 + PAR_H + 0.07, bw, bd, "limestone_mid")
    AZ0 = PZ0 + PAR_H + 0.04
    _pointed_arch_ring("Y", TCX, TY1 - 0.07, AZ0, 0.78, AZ0 + 0.58, 0.58, 0.16, 0.18, "limestone", b, "belfry_arch_f")
    _pointed_arch_ring("X", TX1 - 0.07, TCY, AZ0, 0.78, AZ0 + 0.58, 0.58, 0.16, 0.18, "limestone", b, "belfry_arch_r")
    TOPZ = PZ0 + 2.16
    b.boxz("belfry_top_ring", TCX, TCY, PZ1 - 0.02, TOPZ, 2.34, 2.34, "limestone_mid")
    # 金钟（缩面钟形 + 钟摆/横梁）
    b.beam("bell_yoke", (TX0 + 0.22, TCY, PZ1 - 0.14), (TX1 - 0.22, TCY, PZ1 - 0.14), 0.20, 0.18, "wood_dark", up="Z")
    b.boxz("bell_hanger", TCX, TCY, PZ1 - 0.40, PZ1 - 0.14, 0.11, 0.11, "iron")
    b.lathe("bell", [(0.40, PZ1 - 0.94, TCX, TCY), (0.37, PZ1 - 0.82, TCX, TCY),
                     (0.27, PZ1 - 0.50, TCX, TCY), (0.14, PZ1 - 0.24, TCX, TCY),
                     (0.0, PZ1 - 0.16, TCX, TCY)], 6, "gold")
    b.tube_band_z("bell_lip", TCX, TCY, 0.37, 0.43, PZ1 - 0.96, PZ1 - 0.86, 6, "team_trim")
    b.vcyl("bell_clapper_rod", TCX, TCY, PZ1 - 1.18, PZ1 - 0.74, 0.055, 6, "iron")
    b.vcyl("bell_clapper", TCX, TCY, PZ1 - 1.28, PZ1 - 1.12, 0.14, 6, "iron")
    # 铜绿四坡尖顶（4 面 + 4 戗脊 + 檐口，呼应八角主屋顶的金属语言）
    SP0 = TOPZ
    b.boxz("spire_deck", TCX, TCY, SP0 - 0.02, SP0 + 0.14, 2.62, 2.62, "limestone")
    SQ = 1.30
    EAVE = SP0 + 0.17
    APEX = EAVE + 2.04
    BP.build_ngon_roof(b, "tower_spire", TCX, TCY, SQ * math.sqrt(2.0) + 0.03, 0.10, EAVE, APEX, 4,
                       "team", phase_deg=45.0, thick=0.13, bottom=False, rib_mat="bronze_dark",
                       rib_w=0.10, rib_t=0.085, eave_band=True, eave_mat="bronze_dark", eave_w=0.18,
                       eave_t=0.15)
    for i, sx in enumerate((-1, 1)):
        for j, sy in enumerate((-1, 1)):
            if sx < 0 and sy < 0:
                continue
            px, py = TCX + sx * (SQ - 0.08), TCY + sy * (SQ - 0.08)
            b.boxz("spire_pinnacle_%d%d" % (i, j), px, py, SP0 + 0.14, SP0 + 0.42, 0.20, 0.20, "limestone")
            b.taper("spire_pinnacle_tip_%d%d" % (i, j), (px, py, SP0 + 0.42), (px, py, SP0 + 0.74),
                    0.16, 0.030, 0.16, 0.030, "limestone")
    b.vcyl("spire_finial_base", TCX, TCY, APEX - 0.04, APEX + 0.12, 0.14, 8, "team_trim")
    b.box("spire_finial_gem", (TCX, TCY, APEX + 0.19), (0.22, 0.22, 0.22), "team_trim", rot=(D(45), D(45), 0))
    b.taper("spire_finial_tip", (TCX, TCY, APEX + 0.29), (TCX, TCY, APEX + 0.62), 0.085, 0.014, 0.085, 0.014, "gold")

    # ================= 5. 礼仪门廊（铜绿小山墙 + 尖拱门套 + 双扇木门 + 蓝毯石阶） =================
    NX0, NX1, NYB, NYF = -1.66, 1.66, 2.46, 4.95
    NEAVE, NRIDGE = 3.52, 4.50
    FLOOR_Z = 0.80
    # 抬高的门廊地面 + 侧墙
    b.boxz("narthex_floor", 0.0, (NYB + NYF) * 0.5 - 0.04, TOP, FLOOR_Z, NX1 - NX0, NYF - NYB - 0.08, "limestone_mid")
    for sx in (-1, 1):
        b.boxz("narthex_wall_%d" % (sx + 1), sx * 1.58, (NYB + NYF) * 0.5, FLOOR_Z, NEAVE, 0.16, NYF - NYB, "limestone")
    # 正面两翼石墙（门洞两侧），中段由尖拱石套 + 深色背板占据
    for sx, tag in ((-1, "l"), (1, "r")):
        xs0, xs1 = (-1.66, -0.92) if sx < 0 else (0.92, 1.66)
        b.boxz("narthex_front_" + tag, (xs0 + xs1) * 0.5, NYF, TOP, NEAVE, xs1 - xs0, 0.24, "limestone")
        b.boxz("narthex_front_foot_" + tag, (xs0 + xs1) * 0.5, NYF, TOP, FLOOR_Z + 0.16, xs1 - xs0 + 0.06, 0.30,
               "limestone_mid")
    # 山墙三角（前 + 后） + 铜绿双坡屋面
    b.prism_tri_y("narthex_gable_f", 0.0, NYF, 0.22, NEAVE, NX1 - NX0, NRIDGE - NEAVE, "limestone")
    b.roof_gable_y("narthex_roof", NYB - 0.04, NYF + 0.14, NX0 - 0.16, NX1 + 0.16, 0.0, NEAVE - 0.02, NRIDGE,
                   0.13, "team", bottom=False)
    b.roof_ridge("narthex_ridge", (0.0, NYB - 0.06, NRIDGE + 0.045), (0.0, NYF + 0.18, NRIDGE + 0.045),
                 w=0.17, t=0.11, mat="bronze_dark")
    for sx in (-1, 1):
        b.beam("narthex_barge_%d" % (sx + 1), (0.0, NYF + 0.17, NRIDGE + 0.03),
               (sx * (NX1 - NX0 + 0.16) * 0.5 + 0.0, NYF + 0.17, NEAVE - 0.04), 0.10, 0.13, "bronze_dark", up="Z")
    # 山墙小日轮（金环 + 象牙发光心，薄圆片贴在石山墙上）
    b.flat_disc("portal_sun_outer", (0.0, NYF + 0.118, NEAVE + 0.44), 0.255, 0.0, 10, "team_trim")
    b.flat_disc("portal_sun_inner", (0.0, NYF + 0.122, NEAVE + 0.44), 0.135, 0.0, 8, "glass_ivory")
    # 深色尖拱背板 + 尖拱石套
    portal_dark = [(-1.00, 0.78), (1.00, 0.78), (1.00, 2.52), (0.56, 3.16), (0.0, 3.50), (-0.56, 3.16), (-1.00, 2.52)]
    ob = BP._face_prism("CH_portal_dark", 0.0, 0.0, math.pi * 0.5, portal_dark, 0.08, NYF + 0.025, b.m("roof_edge"))
    b.add(ob, "portal_dark")
    _pointed_arch_ring("Y", 0.0, NYF + 0.10, FLOOR_Z, 0.92, 2.30, 0.82, 0.30, 0.38, "limestone", b, "portal_arch")
    # 双扇深木门（退在石套内，蓝窄镶板 + 铁带 + 金门环）
    for sx in (-1, 1):
        dx = sx * 0.435
        b.boxz("chapel_door_leaf_%d" % (sx + 1), dx, NYF + 0.055, FLOOR_Z + 0.02, 2.94, 0.82, 0.095, "wood_mid")
        b.boxz("chapel_door_blue_%d" % (sx + 1), dx + sx * 0.10, NYF + 0.112, 1.36, 2.62, 0.22, 0.032, "team")
        b.boxz("chapel_door_strap_%d" % (sx + 1), dx, NYF + 0.118, 2.76, 2.84, 0.74, 0.035, "iron")
        b.flat_disc("chapel_door_ring_%d" % (sx + 1), (sx * 0.13, NYF + 0.125, 1.98), 0.090, 0.022, 8, "team_trim")
    b.boxz("chapel_door_gap", 0.0, NYF + 0.06, FLOOR_Z + 0.02, 2.94, 0.045, 0.04, "void")
    # 三级石阶 + 收窄蓝毯 + 金边
    for i, (yy, zt, ww, dd) in enumerate(((5.04, 0.78, 2.86, 0.42), (5.42, 0.60, 2.62, 0.38),
                                           (5.80, 0.42, 2.36, 0.38))):
        b.boxz("chapel_step_%d" % i, 0.0, yy, TOP, zt, ww, dd, "limestone_mid" if i != 1 else "limestone")
        b.boxz("carpet_%d" % i, 0.0, yy - 0.02, zt - 0.006, zt + 0.026, 1.12, dd - 0.05, "team")
    b.boxz("carpet_landing", 0.0, 4.70, FLOOR_Z - 0.004, FLOOR_Z + 0.024, 1.12, 0.42, "team")
    # 门廊前壁灯 ×2
    for i, sx in enumerate((-1, 1)):
        lx = sx * 1.30
        b.boxz("portal_lamp_bracket_%d" % i, lx, NYF + 0.20, 2.70, 2.78, 0.095, 0.28, "iron")
        build_lantern(b, "portal_lamp_%d" % i, lx, NYF + 0.34, 2.44, size=0.18, h=0.24)
    # 门廊右侧蓝金垂旗（+X 朝向镜头）
    _side_banner_x(b, "narthex_banner", 1.668, 3.68, 3.16, 0.62, 1.26, cloth="team", trim="team_trim",
                   thickness=0.055, point=True, emblem=True)
    # ================= 6. 前院克制配景：石圣水池 + 祈祷凳（不堆杂物） =================
    FX, FY = 2.72, 4.98
    b.lathe("font_pedestal", [(0.30, TOP, FX, FY), (0.18, TOP + 0.22, FX, FY), (0.25, TOP + 0.72, FX, FY)], 6,
            "limestone")
    b.lathe("font_basin", [(0.22, TOP + 0.70, FX, FY), (0.38, TOP + 0.88, FX, FY), (0.43, TOP + 1.10, FX, FY),
                           (0.32, TOP + 1.02, FX, FY)], 6, "limestone_mid")
    b.vcyl("font_water", FX, FY, TOP + 0.99, TOP + 1.035, 0.31, 6, "glass_teal")
    KX, KY = 2.42, 3.28
    b.boxz("kneeler_seat", KX, KY, TOP + 0.42, TOP + 0.54, 0.88, 0.40, "wood_mid")
    b.boxz("kneeler_cushion", KX, KY + 0.02, TOP + 0.54, TOP + 0.62, 0.80, 0.34, "team")
    for sx in (-0.32, 0.32):
        b.boxz("kneeler_leg_%d" % (sx + 1), KX + sx, KY, TOP, TOP + 0.42, 0.13, 0.34, "wood_dark")
    b.boxz("kneeler_trim", KX, KY + 0.20, TOP + 0.55, TOP + 0.61, 0.84, 0.045, "team_trim")

    return b


# ===========================================================================
# 入口
# ===========================================================================

BUILDINGS = {
    "靶场": dict(fn=_ART04_AR.build_archery_range, prefix="AR", glb="建筑/联盟/靶场/靶场.glb", rev="ART_04"),
    "民兵营": dict(fn=_ART04_MC.build_militia_camp, prefix="MC", glb="建筑/联盟/民兵营/民兵营.glb", rev="ART_04"),
    "骑士营": dict(fn=_ART04_KS.build_knight_barracks, prefix="KS", glb="建筑/联盟/骑士营/骑士营.glb", rev="ART_04"),
    "礼拜堂": dict(fn=_ART04_CH.build_chapel, prefix="CH", glb="建筑/联盟/礼拜堂/礼拜堂.glb", rev="ART_04"),
}

ALIASES = {
    "all": list(BUILDINGS.keys()), "art04": ["骑士营", "民兵营", "靶场", "礼拜堂"],
    "archery_range": ["靶场"], "militia_camp": ["民兵营"],
    "knight_camp": ["骑士营"], "chapel": ["礼拜堂"],
}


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
        if token == "all":
            names += list(BUILDINGS.keys())
        elif token in BUILDINGS:
            names.append(token)
        elif token in ALIASES:
            names += ALIASES[token]
        else:
            raise SystemExit("未知资产：%s（可选：%s / all）" % (token, " / ".join(BUILDINGS)))
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def main():
    names = _parse_args()
    QC_DIR.mkdir(parents=True, exist_ok=True)
    print("[B31] ROOT = %s" % ROOT, flush=True)
    for cn in names:
        spec = BUILDINGS[cn]
        t0 = time.time()
        clear_scene()
        b = spec["fn"]()
        b.finalize()
        for pp in b.parts:
            ob = pp["ob"]
            ys = [v.co.y for v in ob.data.vertices]
            xs = [v.co.x for v in ob.data.vertices]
            zs = [v.co.z for v in ob.data.vertices]
            if max(abs(min(xs)), abs(max(xs))) > 8.2 or max(abs(min(ys)), abs(max(ys))) > 8.2 or max(zs) > 16.5:
                print("[B31][OUTLIER] %s  x[%.2f,%.2f] y[%.2f,%.2f] z[%.2f,%.2f]" % (
                    pp["name"], min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)), flush=True)
        out_glb = ROOT / spec["glb"]
        atlas_dir = ATLAS_DIR / cn
        stats, packed = b.export(str(out_glb), str(atlas_dir), extra_prefix=spec["prefix"])
        stats["asset"] = cn
        stats["revision"] = spec.get("rev", "ART_04")
        stats["tri_policy"] = "informational (no building triangle cap; actual count recorded)"
        stats["single_definitive_output"] = True
        stats["elapsed_s"] = round(time.time() - t0, 2)
        meta = QC_DIR / ("gen_%s.json" % cn)
        meta.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        st = stats.get("stage", {})
        print("[B31] EXPORT %s -> %s  tris=%d (informational / no cap)  size=%s  min_z=%.4f  team=%.1f%% "
              "(team %.1f + trim %.1f)  mats=%s  lowpoly=%s  bevel_ops=%s  subdiv=%s"
              % (cn, spec["glb"], stats["tris"], stats["size"], stats["min_z"],
                 stats["team_pct"], stats["team_only_pct"], stats["trim_pct"], stats["materials"],
                 st.get("lowpoly_tris"), st.get("bevel_ops"), st.get("subdivision_level")), flush=True)
    print("[B31] DONE %s" % ",".join(names), flush=True)


if __name__ == "__main__":
    main()
