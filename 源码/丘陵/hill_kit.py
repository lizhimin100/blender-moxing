# -*- coding: utf-8 -*-
"""hill_kit.py —— 《战争原岛》青绿丘陵 8 件地形套件的共用零件库

只干三件事：**定色板 / 造硬切体块 / 按单槽导出**。造型全在 hill_items.py。

--------------------------------------------------------------------------
一、这一批的语言：硬朗切面低模层叠台地（Low-Poly Flat Shading）
--------------------------------------------------------------------------
1. 山体不是一个"圆润软包"，也不是 90° 像素方块，而是**环状退台**：
      底裙（z=-0.30，外斜） → 崖壁（向内收 8~12°） → 收口台阶（外挑 6%）
      → 台面（平，宽 0.8~1.1 m） → 再上一层崖壁 …
   每一层的"上口"都比"下口"宽 —— 这道 0.45 m 高的反斜切就是"被切过"的证据，
   42° 俯角下它正好变成一条亮棱 + 一条暗缝，剪影因此干脆。
2. 覆草不是贴图，是**一块 0.32 m 厚的板**：外沿比岩台多挑 0.18 m，
   断面是苔绿、底面是土暗 —— 挑檐的厚度和投影全靠这三条色带撑。
3. 明度三级铁律：主面 → 阴影带（暗一级）→ 压顶（亮一级）。岩壁多一档"岩阴"
   专给裂缝；草皮多一档"苔"专给断面。少一级就是一坨，多一级就是脏。
4. 体块纪律：岩台面宽 ≥ 0.8 m、草皮厚 0.32 m、树冠分层错位 ≥ 0.5 m。
   1 m = 1 m 的真尺度上，这几条决定了它是"山"还是"蛋糕"。

--------------------------------------------------------------------------
二、坐标 / 槽位 / 收底
--------------------------------------------------------------------------
Z 上、**+Y 正面**、原点在占地中心。崖与石的地面基准线是 z = 0，
但底裙向外斜切到 **z = -0.30** 并把这个值精确锁死（finish(min_z=-0.30)），
Godot 里随便挪位置都不漏白缝。树 / 灌木 / 断碑的 min_z 锁 0.00。

槽位只有一个、名字固定 `主体`：一个 128² 纯色图集（8×8 格，UV 打在格心），
和 `兵营_手游_中.glb` 的"主体 = baseColorTexture"同一口径。
"""
import math
import os
import random
import struct
import zlib

import bmesh
import bpy
from mathutils import Matrix, Vector

from hill_palette import PALETTE, ROLE_INDEX, hex_linear, hex_rgb

R = math.radians

SLOT_NAMES = ["主体"]
SLOT_MAIN = 0

ATLAS_CELLS = 8
ATLAS_PX = 128
MAIN_ROUGH = 0.96

# 收底：所有崖 / 石的最低点
Z_SKIRT = -0.30
# 草皮板厚度 / 外挑
LIP_OUT = 0.18
LIP_H = 0.32


# ================================================================ 图集

def uv_cell(i):
    return ((i % ATLAS_CELLS + 0.5) / ATLAS_CELLS,
            (i // ATLAS_CELLS + 0.5) / ATLAS_CELLS)


def _png_bytes(w, h, rgb_rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rgb_rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_atlas(path):
    """8×8 格纯色图集：每格 16 px、整格同色，UV 打格心，双线性也永远采到纯色。"""
    cell = ATLAS_PX // ATLAS_CELLS
    img = [[0] * (ATLAS_PX * 3) for _ in range(ATLAS_PX)]
    for r in range(ATLAS_PX):
        for c in range(ATLAS_PX):
            img[r][c * 3:c * 3 + 3] = [96, 96, 96]
    for i, (_n, hx, _d) in enumerate(PALETTE):
        r, g, b = [int(round(v * 255)) for v in hex_rgb(hx)]
        col, row = i % ATLAS_CELLS, (ATLAS_CELLS - 1) - (i // ATLAS_CELLS)
        for y in range(row * cell, (row + 1) * cell):
            for x in range(col * cell, (col + 1) * cell):
                img[y][x * 3:x * 3 + 3] = [r, g, b]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(_png_bytes(ATLAS_PX, ATLAS_PX, img))


# ================================================================ 几何基元

def newell(vs, f):
    n = [0.0, 0.0, 0.0]
    for i in range(len(f)):
        a, b = vs[f[i]], vs[f[(i + 1) % len(f)]]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def face_center(vs, f):
    n = len(f)
    return (sum(vs[i][0] for i in f) / n,
            sum(vs[i][1] for i in f) / n,
            sum(vs[i][2] for i in f) / n)


def signed_volume(vs, fs):
    """闭合体的有向体积：>0 = 外向绕序。用来当"面朝外"的硬校验。"""
    vol = 0.0
    for f in fs:
        for k in range(1, len(f) - 1):
            a, b, c = vs[f[0]], vs[f[k]], vs[f[k + 1]]
            vol += (a[0] * (b[1] * c[2] - b[2] * c[1])
                    - a[1] * (b[0] * c[2] - b[2] * c[0])
                    + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return vol / 6.0


def _orient_convex(vs, fs):
    """凸体专用：用体心判据统一绕序（cbox 倒角后仍是凸体，判据严格成立）。"""
    n = len(vs)
    cx = sum(v[0] for v in vs) / n
    cy = sum(v[1] for v in vs) / n
    cz = sum(v[2] for v in vs) / n
    out = []
    for f in fs:
        nx, ny, nz = newell(vs, f)
        fx = sum(vs[i][0] for i in f) / len(f) - cx
        fy = sum(vs[i][1] for i in f) / len(f) - cy
        fz = sum(vs[i][2] for i in f) / len(f) - cz
        out.append(tuple(reversed(f)) if nx * fx + ny * fy + nz * fz < 0 else tuple(f))
    return out


def cbox(sx, sy, sz, c=0.0):
    """倒角盒：26 面 44 tri；c=0 退化成 12 tri 直角盒。"""
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    if c <= 1e-6:
        vs = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
              (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        fs = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return vs, fs
    c = min(c, 0.42 * min(sx, sy, sz))
    ax, ay, az = (hx - c, hx), (hy - c, hy), (hz - c, hz)
    ax0, ay0, az0 = ax[0], ay[0], az[0]
    fs = []
    for s in (-1, 1):
        fs.append([(s * hx, -ay0, -az0), (s * hx, ay0, -az0),
                   (s * hx, ay0, az0), (s * hx, -ay0, az0)])
        fs.append([(-ax0, s * hy, -az0), (ax0, s * hy, -az0),
                   (ax0, s * hy, az0), (-ax0, s * hy, az0)])
        fs.append([(-ax0, -ay0, s * hz), (ax0, -ay0, s * hz),
                   (ax0, ay0, s * hz), (-ax0, ay0, s * hz)])
    for s in (-1, 1):
        for t in (-1, 1):
            fs.append([(s * hx, t * ay0, -az0), (s * hx, t * ay0, az0),
                       (s * ax0, t * hy, az0), (s * ax0, t * hy, -az0)])
    for s in (-1, 1):
        for t in (-1, 1):
            fs.append([(s * ax0, t * hy, -az0), (s * ax0, t * hy, az0),
                       (s * hx, t * ay0, az0), (s * hx, t * ay0, -az0)])
    for s in (-1, 1):
        for t in (-1, 1):
            fs.append([(s * ax0, -ay0, t * hz), (s * ax0, ay0, t * hz),
                       (s * hx, ay0, t * hz), (s * hx, -ay0, t * hz)])
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                fs.append([(sx * hx, sy * ay0, sz * az0),
                           (sx * ax0, sy * hy, sz * az0),
                           (sx * ax0, sy * ay0, sz * hz)])
    vs, key, out = [], {}, []
    for f in fs:
        idx = []
        for p in f:
            k = (round(p[0], 7), round(p[1], 7), round(p[2], 7))
            if k not in key:
                key[k] = len(vs)
                vs.append(k)
            idx.append(key[k])
        out.append(idx)
    return vs, _orient_convex(vs, out)


def ngon(r0, r1, h, n, phase=0.0, caps=True):
    z0, z1 = -h / 2.0, h / 2.0
    vs, fs = [], []
    for z, r in ((z0, r0), (z1, r1)):
        for i in range(n):
            a = phase + 2 * math.pi * i / n
            vs.append((r * math.cos(a), r * math.sin(a), z))
    for i in range(n):
        j = (i + 1) % n
        fs.append((i, j, n + j, n + i))
    if caps:
        fs.append(tuple(range(n - 1, -1, -1)))
        fs.append(tuple(range(n, 2 * n)))
    return vs, fs


def frustum(sx0, sy0, sx1, sy1, h):
    z0, z1 = -h / 2.0, h / 2.0
    a, b, c, d = sx0 / 2, sy0 / 2, sx1 / 2, sy1 / 2
    vs = [(-a, -b, z0), (a, -b, z0), (a, b, z0), (-a, b, z0),
          (-c, -d, z1), (c, -d, z1), (c, d, z1), (-c, d, z1)]
    fs = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4),
          (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return vs, fs


def pyramid(sx, sy, h, apex_off=(0.0, 0.0)):
    hx, hy = sx / 2.0, sy / 2.0
    vs = [(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0),
          (apex_off[0], apex_off[1], h)]
    fs = [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    return vs, fs


def plate(poly, t, axis="Y"):
    """二维多边形沿轴挤出；poly 是 [(u, v)]（逆时针），axis="Y" 时 u→X、v→Z。

    绕序是手写的、和 ring_solid / ngon 同一套（法线朝外），不靠事后猜。
    """
    a = [(u, v, -t / 2) for u, v in poly]
    b = [(u, v, t / 2) for u, v in poly]
    n = len(poly)
    vs = a + b
    fs = [tuple(range(n - 1, -1, -1)), tuple(range(2 * n - 1, n - 1, -1))]
    for i in range(n):
        j = (i + 1) % n
        fs.append((i, n + i, n + j, j))
    if axis == "Y":
        vs = [(u, w, v) for u, v, w in vs]
    elif axis == "X":
        vs = [(w, u, v) for u, v, w in vs]
    return vs, fs


def ring_solid(rings):
    """把一串同点数的环（自下而上）缝成闭合体：底盖 + 侧壁 + 顶盖。"""
    n = len(rings[0])
    vs = []
    for r in rings:
        vs.extend(r)
    fs = [tuple(range(n - 1, -1, -1))]
    for k in range(len(rings) - 1):
        a, b = k * n, (k + 1) * n
        for i in range(n):
            j = (i + 1) % n
            fs.append((a + i, a + j, b + j, b + i))
    top = (len(rings) - 1) * n
    fs.append(tuple(top + i for i in range(n)))
    return vs, fs


def bilinear_quad(q, u, v):
    p0 = Vector(q[0]).lerp(Vector(q[1]), u)
    p1 = Vector(q[3]).lerp(Vector(q[2]), u)
    return p0.lerp(p1, v)


def wall_patch(q, u0, u1, v0, v1, off):
    """在一段墙面上贴一块薄片（层理 / 裂缝），沿法线推出 off 米，不会 z-fight。"""
    n = Vector(newell(list(q), (0, 1, 2, 3)))
    if n.length < 1e-9:
        return None
    n.normalize()
    pts = [bilinear_quad(q, u0, v0), bilinear_quad(q, u1, v0),
           bilinear_quad(q, u1, v1), bilinear_quad(q, u0, v1)]
    return [tuple(p + n * off) for p in pts]


# ================================================================ 环状台地

class Plan:
    """一座山体的水平轮廓：椭圆 + 低频摆动 + 可选扶壁（spur）。"""

    def __init__(self, n, rx, ry, seed=0, phase=0.0, amp=0.09, spur=None):
        rnd = random.Random(seed)
        self.n = n
        self.rx, self.ry = rx, ry
        self.ang = [2 * math.pi * i / n + phase + rnd.uniform(-0.05, 0.05)
                    for i in range(n)]
        a1 = amp
        a2 = amp * 0.55
        p1, p2 = rnd.uniform(0, 6.283), rnd.uniform(0, 6.283)
        self.w = []
        for a in self.ang:
            self.w.append(1.0 + a1 * math.cos(a + p1) + a2 * math.cos(2 * a + p2))
        for adeg, gain, wd in (spur or []):
            for i, a in enumerate(self.ang):
                d = abs(((math.degrees(a) - adeg + 180) % 360) - 180)
                if d < wd:
                    self.w[i] *= 1.0 + gain * (1 - d / wd) ** 1.5

    def ring(self, s, z, inward=0.0, tilt=(0.0, 0.0), off=(0.0, 0.0), zcat=None,
             jit=None):
        """一圈点。inward>0 沿径向收（米），<0 外挑；可以是逐点数组（草皮波浪边）。
        jit 是逐点半径扰动（每层各给一份，层与层之间不共享 → 退台不平行）。
        tilt=(幅度, 方向) 让台面整体歪。"""
        pts = []
        amp, adir = tilt
        per = isinstance(inward, (list, tuple))
        for i, a in enumerate(self.ang):
            r = s * self.w[i] * (jit[i] if jit else 1.0)
            x = self.rx * r * math.cos(a)
            y = self.ry * r * math.sin(a)
            L = math.hypot(x, y) or 1.0
            inw = inward[i] if per else inward
            x -= inw * x / L
            y -= inw * y / L
            zz = z + amp * math.cos(a - adir)
            if zcat is not None:
                zz += zcat(i, a)
            pts.append((x + off[0], y + off[1], zz))
        return pts


def _rock_role(nrm, cen):
    """岩壁明度分档：顶棱亮 / 主面 / 阴面 / 檐下黑。"""
    L = math.sqrt(nrm[0] ** 2 + nrm[1] ** 2 + nrm[2] ** 2) or 1.0
    nz = nrm[2] / L
    if nz > 0.60:
        # 台面上偶发薄苔：青绿丘陵的绿要长到石头上，但只能点到
        h = math.sin(cen[0] * 12.9898 + cen[1] * 78.233 + cen[2] * 37.719) * 43758.5453
        if (h - math.floor(h)) < 0.16:
            return "岩苔"
        return "岩亮"
    if nz > 0.05:
        return "岩"
    if nz > -0.50:
        return "岩暗"
    return "岩阴"


def grass_block(K, outer, inner, thick, top_role, tag="草皮"):
    """厚草皮：外圈板（环形）。外沿已由调用方外挑 LIP_OUT。

    底面比岩台面**低 3 cm**（穿进岩体），不是贴在面上 ——
    两个面共面会 z-fighting，岩台的顶面会从草皮里一块块透出来。
    """
    n = len(outer)
    ob = [(x, y, z - 0.03) for x, y, z in outer]
    ot = [(x, y, z + thick) for x, y, z in outer]
    ib = [(x, y, z - 0.03) for x, y, z in inner]
    it = [(x, y, z + thick) for x, y, z in inner]
    vs = ob + ot + ib + it
    fs, roles = [], []
    for i in range(n):
        j = (i + 1) % n
        fs.append((n + i, n + j, 3 * n + j, 3 * n + i))     # 顶带
        roles.append(top_role)
        fs.append((i, 2 * n + i, 2 * n + j, j))             # 底带
        roles.append("土暗")
        fs.append((i, j, n + j, n + i))                     # 外沿（苔带）
        roles.append("苔")
        fs.append((2 * n + i, 3 * n + i, 3 * n + j, 2 * n + j))  # 内沿（埋进岩里）
        roles.append("土暗")
    K.add_multi(vs, fs, roles, tag=tag)


def grass_cap(K, ring, thick, top_role, tag="草皮顶"):
    """山顶整块草皮圆盘（最后一层，没有内环）。"""
    n = len(ring)
    ob = [(x, y, z - 0.03) for x, y, z in ring]
    ot = [(x, y, z + thick) for x, y, z in ring]
    cx = sum(p[0] for p in ring) / n
    cy = sum(p[1] for p in ring) / n
    zc = sum(p[2] for p in ring) / n
    vs = ob + ot + [(cx, cy, zc + thick), (cx, cy, zc - 0.03)]
    fs, roles = [], []
    for i in range(n):
        j = (i + 1) % n
        fs.append((n + i, n + j, 2 * n))                    # 顶面扇形
        roles.append(top_role)
        fs.append((i, 2 * n + 1, j))                        # 底面扇形（反）
        roles.append("土暗")
        fs.append((i, j, n + j, n + i))                     # 外沿
        roles.append("苔")
    K.add_multi(vs, fs, roles, tag=tag)


def massif(K, plan, plateaus, z_bottom=Z_SKIRT, base_flare=1.04,
           grass=("草暗", "草", "草亮"), lip_out=LIP_OUT, lip_h=LIP_H,
           flare=(0.45, 0.94), talus=0, strata=0, cracks=0, tufts=0,
           shelves=0, crest=0, seed=0, tag="山体"):
    """环状退台山体：底裙 → N 层（崖壁 / 收口台阶 / 台面）+ 逐层厚草皮。

    plateaus: [dict(s=平面缩放, z=台面高, band=台面宽, tilt=(幅度,方向), off=(dx,dy))]
    """
    rings = [plan.ring(base_flare, z_bottom)]
    walls = []          # 每层主崖壁带的四点组集合，供层理/裂缝贴片
    rj = random.Random(seed + 33)
    tiers = []
    for p in plateaus:
        s, z = p["s"], p["z"]
        tilt, off = p.get("tilt", (0.0, 0.0)), p.get("off", (0.0, 0.0))
        jit = [1.0 + rj.uniform(-0.065, 0.065) for _ in range(plan.n)]
        tiers.append(jit)
        f = plan.ring(s * flare[1], z - flare[0], tilt=tilt, off=off, jit=jit)
        e = plan.ring(s, z, tilt=tilt, off=off, jit=jit)
        i_ = plan.ring(s, z, inward=p["band"], tilt=tilt, off=off, jit=jit)
        band = []
        lo = rings[-1]
        for k in range(plan.n):
            j = (k + 1) % plan.n
            band.append((lo[k], lo[j], f[j], f[k]))
        walls.append(band)
        rings += [f, e, i_]

    vs, fs = ring_solid(rings)
    K.solid(vs, fs, _rock_role, tag=tag)

    # ---- 每层厚草皮（外沿做 ±7 cm 波浪，避免"一刀切的圆盘"）
    for k, p in enumerate(plateaus):
        tone = grass[min(k, len(grass) - 1)]
        tilt, off = p.get("tilt", (0.0, 0.0)), p.get("off", (0.0, 0.0))
        lo = (lip_out[k] if isinstance(lip_out, (list, tuple)) else lip_out)
        wave = [-(lo + 0.025 * math.cos(3 * plan.ang[i] + seed * 0.13))
                for i in range(plan.n)]
        outer = plan.ring(p["s"], p["z"], inward=wave, tilt=tilt, off=off,
                          jit=tiers[k])
        if k == len(plateaus) - 1:
            grass_cap(K, outer, lip_h, tone)
        else:
            inner = plan.ring(p["s"], p["z"], inward=p["band"] + 0.06,
                              tilt=tilt, off=off, jit=tiers[k])
            grass_block(K, outer, inner, lip_h, tone)

    # ---- 层理 / 裂缝（薄片，2 tri 一块，便宜且耐看）
    rnd = random.Random(seed + 71)
    for n_i in range(strata):
        w = walls[rnd.randrange(len(walls))]
        q = w[rnd.randrange(len(w))]
        u0 = rnd.uniform(0.02, 0.38)
        u1 = min(0.98, u0 + rnd.uniform(0.34, 0.58))
        v = rnd.uniform(0.12, 0.78)
        pts = wall_patch(q, u0, u1, v, v + rnd.uniform(0.06, 0.12), 0.025)
        if pts:
            K.add_multi(pts, [(0, 1, 2, 3)], "岩暗", tag="层理")
    for n_i in range(cracks):
        w = walls[rnd.randrange(len(walls))]
        q = w[rnd.randrange(len(w))]
        u = rnd.uniform(0.12, 0.70)
        pts = wall_patch(q, u, u + rnd.uniform(0.05, 0.10), 0.02, 0.98, 0.03)
        if pts:
            K.add_multi(pts, [(0, 1, 2, 3)], "岩阴", tag="裂缝")

    # ---- 脚下崩积（半埋，不越出底面轮廓太多）
    base = rings[0]
    for _ in range(talus):
        i = rnd.randrange(len(base))
        t = rnd.random()
        p0, p1 = base[i], base[(i + 1) % len(base)]
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        L = math.hypot(x, y) or 1.0
        w = rnd.uniform(0.42, 0.95)
        d = w * rnd.uniform(0.75, 1.05)
        h = rnd.uniform(0.45, 1.15)
        # 往轮廓里收半个身位，让石块半埋进坡脚
        x += -x / L * w * 0.34
        y += -y / L * w * 0.34
        pts = rock_points(w, d, h, seed + 900 + _)
        vs2, fs2 = hull(pts)
        M = (Matrix.Translation((x, y, z_bottom + h * 0.5))
             @ Matrix.Rotation(R(rnd.uniform(0, 360)), 4, 'Z'))
        K.solid(vs2, fs2, _rock_role, M, tag="崩积")

    # ---- 台面上的草簇（只有 6 tri 一撮，但把"台地"变成"长草的平台"）
    for t in range(tufts):
        k = rnd.randrange(len(plateaus))
        p = plateaus[k]
        ox, oy = p.get("off", (0.0, 0.0))
        i = rnd.randrange(plan.n)
        a = plan.ang[i]
        s = p["s"] * plan.w[i] * rnd.uniform(0.80, 0.96)
        x = plan.rx * s * math.cos(a) + ox
        y = plan.ry * s * math.sin(a) + oy
        zz = p["z"] + lip_h + 0.012
        h0 = rnd.uniform(0.34, 0.58)
        for b in range(3):
            az = R(-60 + b * 55 + rnd.uniform(-12, 12))
            tl = R(12 + rnd.uniform(0, 20))
            w0 = 0.10
            d = Vector((math.sin(tl) * math.sin(az), math.sin(tl) * math.cos(az),
                        math.cos(tl)))
            side = Vector((math.cos(az), -math.sin(az), 0.0))
            base_p = Vector((x + rnd.uniform(-0.10, 0.10),
                             y + rnd.uniform(-0.10, 0.10), zz))
            tip = base_p + d * h0 * rnd.uniform(0.8, 1.05)
            pts = [base_p - side * (w0 * 0.5), base_p + side * (w0 * 0.5),
                   tip + side * (w0 * 0.16), tip - side * (w0 * 0.16)]
            K.add_multi([tuple(v) for v in pts], [(0, 1, 2, 3)],
                        "草暗" if b % 2 else "草", tag="草簇")

    # ---- 崖壁上崩落的岩檐（半插进墙里的厚板，专门给崖面打横影）
    for i in range(shelves):
        w = walls[rnd.randrange(len(walls))]
        q = w[rnd.randrange(len(w))]
        c = bilinear_quad(q, rnd.uniform(0.3, 0.7), rnd.uniform(0.40, 0.62))
        n = Vector(newell(list(q), (0, 1, 2, 3)))
        if n.length < 1e-9:
            continue
        n.normalize()
        q4 = n.to_track_quat('Y', 'Z').to_matrix().to_4x4()
        M = Matrix.Translation(c + n * 0.02) @ q4
        K.solid(*cbox(rnd.uniform(1.1, 1.9), 0.38, rnd.uniform(0.22, 0.30), 0.02),
                roles="岩", M=M, tag="岩檐")
    # ---- 山顶岩脊：几块半埋的青灰岩从草皮里顶出来，破掉"平顶蛋糕"
    if crest:
        p = plateaus[-1]
        ox, oy = p.get("off", (0.0, 0.0))
        tamp, tdir = p.get("tilt", (0.0, 0.0))
        rx0 = (plan.rx * p["s"] - p["band"]) * 0.86
        ry0 = (plan.ry * p["s"] - p["band"]) * 0.86
        for i in range(crest):
            a = rnd.uniform(0, 6.283)
            rr = rnd.uniform(0.20, 0.95)
            x = ox + math.cos(a) * rx0 * rr
            y = oy + math.sin(a) * ry0 * rr
            # 岩脊要跟着倾斜的草面走，不然会被高的一侧埋掉
            zc = p["z"] + tamp * math.cos(a - tdir) + lip_h - 0.10
            w = rnd.uniform(0.75, 1.45) * (1.25 - 0.5 * rr)
            h = rnd.uniform(0.60, 0.90)
            vs3, fs3 = hull(rock_points(w, w * rnd.uniform(0.75, 1.1), h,
                                        seed + 1300 + i, sharp=0.30))
            K.solid(vs3, fs3, _rock_role,
                    Matrix.Translation((x, y, zc))
                    @ Matrix.Rotation(R(rnd.uniform(0, 360)), 4, 'Z'), tag="山顶岩脊")
    return rings


# ================================================================ 多面体 / 树

def hull(points):
    """点集凸包 —— 出来全是平面片，天然是"硬切多面体"。"""
    bm = bmesh.new()
    for p in points:
        bm.verts.new(p)
    bm.verts.ensure_lookup_table()
    try:
        bmesh.ops.convex_hull(bm, input=bm.verts[:], use_existing_faces=False)
        bm.verts.index_update()
        bm.verts.ensure_lookup_table()
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        used, faces = set(), []
        for f in bm.faces:
            idx = tuple(v.index for v in f.verts)
            faces.append(idx)
            used.update(idx)
        order = {old: new for new, old in enumerate(sorted(used))}
        vs = [tuple(bm.verts[old].co) for old in sorted(used)]
        faces = [tuple(order[i] for i in f) for f in faces]
    finally:
        bm.free()
    return vs, faces


def rock_points(w, d, h, seed, sharp=0.34, n_mid=4):
    """一块硬切巨石的顶点：8 个角 + 若干棱中点，全部抖动 → 凸包出来是大平面。"""
    rnd = random.Random(seed)
    pts = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (0, 1):
                k = 1.0 + rnd.uniform(-sharp, sharp)
                pts.append((sx * w * 0.5 * k, sy * d * 0.5 * (1.0 + rnd.uniform(-sharp, sharp)),
                            h * (0.06 + 0.88 * sz) * (1.0 + rnd.uniform(-0.10, 0.10))))
    for _ in range(n_mid):
        a = rnd.uniform(0, 6.283)
        # 中点必须顶到轮廓外（1.0~1.22 倍），否则会被 8 个角包住，一个面都不多
        pts.append((math.cos(a) * w * 0.5 * rnd.uniform(1.02, 1.22),
                    math.sin(a) * d * 0.5 * rnd.uniform(1.02, 1.22),
                    h * rnd.uniform(0.18, 0.85)))
    return pts


def crown_points(rx, ry, rz, seed, n=11, jitter=0.16):
    """树冠块：球面点抖一抖再求凸包 → 多面体圆冠（有面、不圆滑）。"""
    rnd = random.Random(seed)
    pts = []
    for i in range(n):
        # 八面体骨架 + 抖动：保证大面，不是碎三角
        a = 2 * math.pi * i / n + rnd.uniform(-0.12, 0.12)
        el = rnd.uniform(-0.55, 0.75)
        k = 1.0 + rnd.uniform(-jitter, jitter)
        pts.append((math.cos(a) * math.cos(el) * rx * k,
                    math.sin(a) * math.cos(el) * ry * k,
                    math.sin(el) * rz * k))
    pts.append((0.0, 0.0, rz * 1.02))
    pts.append((0.0, 0.0, -rz * 0.92))
    return pts


def jagged_cone(n, r0, r1, z0, z1, phase, seed, apex_dz=0.0,
                jitter_r=0.10, jitter_z=0.10, apex=(0.0, 0.0)):
    """块状树冠层：下沿锯齿、上沿收口、顶部一个尖 —— 3 层叠起来就是针叶树。"""
    rnd = random.Random(seed)
    vs = []
    for i in range(n):
        a = phase + 2 * math.pi * i / n
        rr = r0 * (1 + rnd.uniform(-jitter_r, jitter_r))
        vs.append((rr * math.cos(a), rr * math.sin(a),
                   z0 + rnd.uniform(-jitter_z * 0.8, jitter_z * 0.2)))
    for i in range(n):
        a = phase + 2 * math.pi * i / n + 0.13
        rr = r1 * (1 + rnd.uniform(-jitter_r, jitter_r))
        vs.append((rr * math.cos(a), rr * math.sin(a),
                   z1 + rnd.uniform(-jitter_z, jitter_z) * 0.6))
    fs = [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    vs.append((apex[0], apex[1], z1 + apex_dz))
    ai = len(vs) - 1
    for i in range(n):
        fs.append((n + i, n + (i + 1) % n, ai))
    fs.append(tuple(range(n - 1, -1, -1)))
    return vs, fs


def bough(K, at, ang, L, w, drop, role, tag="枝"):
    """一根硬切枝：贴树干的方口 + 外下角。6 tri，专门用来破圆锥剪影。"""
    vs = [(0.0, -w / 2, -w * 0.35), (0.0, w / 2, -w * 0.35),
          (0.0, w / 2, w * 0.35), (0.0, -w / 2, w * 0.35),
          (L, 0.0, -drop)]
    fs = [(3, 2, 1, 0), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    M = Matrix.Translation(Vector(at)) @ Matrix.Rotation(ang, 4, 'Z')
    K.solid(vs, fs, role, M, tag=tag)


def stick(K, p0, p1, r0, r1, n, role, phase=0.0, tag=None):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    if L < 1e-6:
        return
    q = d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    M = Matrix.Translation((p0 + p1) / 2) @ q
    vs, fs = ngon(r0, r1, L, n, phase, True)
    K.solid(vs, fs, role, M, tag=tag)


# ================================================================ 记账 builder

class Kit:
    def __init__(self, name):
        self.name = name
        self.V = []
        self.F = []
        self.R = []
        self.stats = {}

    def add_multi(self, vs, fs, roles, M=None, tag=None):
        off = len(self.V)
        if M is not None:
            vs = [tuple(M @ Vector(v)) for v in vs]
        self.V.extend(vs)
        self.F.extend(tuple(i + off for i in f) for f in fs)
        if callable(roles):
            for f in fs:
                self.R.append(roles(newell(vs, f), face_center(vs, f)))
        elif isinstance(roles, str):
            self.R.extend([roles] * len(fs))
        else:
            self.R.extend(roles)
        self.stats[tag or "?"] = self.stats.get(tag or "?", 0) + len(fs)
        return self

    def solid(self, vs, fs, roles, M=None, tag=None):
        """闭合体：有向体积为负就整体翻面 —— 不靠"体心判据"猜朝向。"""
        if M is not None:
            vs = [tuple(M @ Vector(v)) for v in vs]
        if signed_volume(vs, fs) < 0:
            fs = [tuple(reversed(f)) for f in fs]
        return self.add_multi(vs, fs, roles, tag=tag)

    def tri_count(self):
        return sum(len(f) - 2 for f in self.F)

    def finish(self, obj_name, mat, min_z=0.0):
        if self.V:
            dz = min_z - min(v[2] for v in self.V)
            if abs(dz) > 1e-12:
                self.V = [(v[0], v[1], v[2] + dz) for v in self.V]
        me = bpy.data.meshes.new(obj_name)
        me.from_pydata(self.V, [], self.F)
        me.update()
        me.materials.append(mat)
        uvl = me.uv_layers.new(name="UVMap")
        uv = uvl.data
        for p in me.polygons:
            u, v = uv_cell(ROLE_INDEX[self.R[p.index]])
            p.material_index = SLOT_MAIN
            p.use_smooth = False
            for li in p.loop_indices:
                uv[li].uv = (u, v)
        me.validate(verbose=False)
        me.update()
        # 全部三角化：非平面四边形在 flat shading 下法线会和自身三角面不符，
        # 直接在导出前切干净，顺便保证"面数"与 glTF 里的三角数一一对应。
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method='BEAUTY',
                              ngon_method='BEAUTY')
        bm.to_mesh(me)
        bm.free()
        me.update()
        ob = bpy.data.objects.new(obj_name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = (0.0, 0.0, 0.0)
        ob.rotation_euler = (0.0, 0.0, 0.0)
        ob.scale = (1.0, 1.0, 1.0)
        return ob


# ================================================================ 材质 / 导出

def build_material(png):
    img = bpy.data.images.load(png, check_existing=False)
    img.name = "hill_atlas_main"
    m = bpy.data.materials.new("主体")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.interpolation = 'Linear'
    tex.location = (-420, 240)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    for k, v in (("Metallic", 0.0), ("Roughness", MAIN_ROUGH)):
        if k in bsdf.inputs:
            bsdf.inputs[k].default_value = v
    m.roughness = MAIN_ROUGH
    m.diffuse_color = hex_linear("#665E54")
    m.use_backface_culling = False
    return m, img


def export_glb(path, ob):
    bpy.ops.object.select_all(action='DESELECT')
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    kw = dict(
        filepath=path,
        export_format='GLB',
        export_yup=True,
        use_selection=True,
        export_apply=True,
        export_materials='EXPORT',
        export_normals=True,
        export_texcoords=True,
        export_cameras=False,
        export_lights=False,
        export_extras=False,
        export_animations=False,
        export_skins=False,
        export_image_format='AUTO',
    )
    kw = {k: v for k, v in kw.items() if k in props or k == "filepath"}
    if "export_vertex_color" in props:
        kw["export_vertex_color"] = 'NONE'
    if "export_attributes" in props:
        kw["export_attributes"] = False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.ops.export_scene.gltf(**kw)


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = 'METRIC'
    sc.unit_settings.scale_length = 1.0
    return sc
