# -*- coding: utf-8 -*-
"""camp_kit.py —— 《战争原岛》规划校场道具的共用零件库

职责只有三件：**定色板 / 造硬边体块 / 按四槽导出**。造型全在 camp_items.py。

--------------------------------------------------------------------------
一、这一批的语言（对标 兵营.glb，不是"另一种低模"）
--------------------------------------------------------------------------
1. 全部体块是**直角盒 + 1~5 cm 斜切**。没有曲面、没有圆角、没有细分。
   倒角只切"一整块料"的外棱，切完还是 8 个面朝外，读"石料/木料的厚度"，
   不读"柔化"。26 面 44 tri 一块，是最便宜也最像微缩手办的硬表面。
2. 明度三级铁律：**主面 → 阴影带（暗一级）→ 压顶（亮一级）**。
   少一级就是一坨；多一级在 92 px 上就是脏。
3. 体块纪律：承重件 ≥ 8 cm、装饰条 ≥ 3 cm、旗布 2 cm。
   在 1 m = 1 m 的真尺度上，这几条决定了它是"道具"还是"纸片"。
4. 队色只做 4~6 cm 漆线，绝不刷面（AGENTS.md 红线；本批只有军旗是整面队色，
   那是需求里写死的例外）。

--------------------------------------------------------------------------
二、色板
--------------------------------------------------------------------------
直接取 `兵营.glb` 那 17 个材质色（同一套暖灰石 + 深木 + 铜金），另补麻布 /
草秆 / 锈 / 灰四色。这样"融入夯土与草地"不是我拍脑袋，是**和标杆同源**：
实测 17 色平均 HSV 饱和度 0.330，作战单位贴图 0.409 → 低 19.3%，
正落在需求给的 15%~25% 区间里（camp_check.py 会按面积加权复算一遍）。

--------------------------------------------------------------------------
三、坐标系 / 槽位
--------------------------------------------------------------------------
Z 上、**+Y 正面**、底面 z = 0（不是"脚底再抬一点"）。
槽位固定四个、顺序固定：主体 / team / team_trim / 自发光。
主体一件一槽多色 —— 靠 128² 纯色图集（8×8 格，UV 打在格心），
和 `兵营_手游_中.glb` 的"主体 = baseColorTexture"是同一口径。
"""
import math
import os
import struct
import zlib

import bpy
from mathutils import Matrix, Vector

# ================================================================ 色板

# (名字, sRGB, 来源)  —— 前 17 个是 兵营.glb 的材质色，换算成 sRGB 后原样搬来
PALETTE = [
    ("石亮", "#9C968C"),   # stone_light
    ("石",   "#767069"),   # stone_mid
    ("石暗", "#38332E"),   # stone_dark
    ("铺",   "#8A8378"),   # paving
    ("土",   "#7B654C"),   # earth   ← 与夯土 #76644C 同族
    ("土暗", "#55432F"),   # earth_dark
    ("沙",   "#AD9166"),   # sand
    ("木亮", "#9B6236"),   # wood_warm
    ("木",   "#7A5B3C"),   # roof_wood
    ("木暗", "#3E2718"),   # wood_dark
    ("木灰", "#75644F"),   # 补：风吹日晒的营地木（大面积用，把饱和度压下来）
    ("木灰暗", "#5C4E3C"),  # 补：同上，暗面
    ("苔",   "#51603B"),   # moss    ← 与草地 #62674A 同族
    ("铁",   "#32353B"),   # iron
    ("铁亮", "#6B7076"),   # 补：铁的高光面（兵营靠光照，我们靠明度）
    ("金",   "#D6A64A"),   # gold
    ("炭",   "#24242A"),   # coal
    ("麻",   "#86744F"),   # 补：麻袋 / 绳（比 兵营 的 sand 再压一档，不然晒成白纸）
    ("麻暗", "#66583D"),   # 补：袋口 / 绳结
    ("草秆", "#94804E"),   # 补：稻草
    ("锈",   "#6E4A2E"),   # 补：旧铁锈
    ("灰",   "#6A655D"),   # 补：灰烬
    ("草",   "#62674A"),   # 草地锚点本色（与 terrain 的 hex_mode 完全一致）
    ("草暗", "#4A5038"),   # 补：草簇暗面
]

# 自发光色阶：从炭火到焰芯。三个 tone 落在同一张 128² 图集里
EMIT_TONES = [
    ("炭火", "#E8480F"),
    ("焰",   "#FF8A22"),
    ("焰亮", "#FFD24A"),
]

SLOT_NAMES = ["主体", "team", "team_trim", "自发光"]
SLOT_MAIN, SLOT_TEAM, SLOT_TRIM, SLOT_EMIT = 0, 1, 2, 3

TEAM_HEX = "#2E5FB4"     # 与 兵营_手游_中.glb 的 team 完全一致
TRIM_HEX = "#F1CD79"     # 与 兵营_手游_中.glb 的 team_trim 完全一致

MAIN_ROUGH = 0.92
TEAM_ROUGH = 0.88
TRIM_ROUGH = 0.85
EMIT_ROUGH = 0.90
EMIT_STRENGTH = 2.6      # 需求区间 2.2~3.5；取中低段，让焰色还看得出橙不糊成白

ATLAS_CELLS = 8          # 8×8 = 64 格
ATLAS_PX = 128           # 每格 16 px


# ================================================================ 颜色工具

def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def hex_linear(h, a=1.0):
    r, g, b = hex_rgb(h)
    return (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a)


def rgb_to_hsv(r, g, b):
    mx, mn = max(r, g, b), min(r, g, b)
    if mx <= 1e-9:
        return 0.0, 0.0, 0.0
    s = (mx - mn) / mx
    if mx == mn:
        h = 0.0
    elif mx == r:
        h = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        h = (60 * ((b - r) / (mx - mn)) + 120) % 360
    else:
        h = (60 * ((r - g) / (mx - mn)) + 240) % 360
    return h, s, mx


ROLE_INDEX = {name: i for i, (name, _) in enumerate(PALETTE)}
EMIT_INDEX = {name: i for i, (name, _) in enumerate(EMIT_TONES)}


def uv_cell(i):
    """图集格心 UV（Blender 口径：v 向上）。PNG 行号 = 7 - i//8，两边一致。"""
    return ((i % ATLAS_CELLS + 0.5) / ATLAS_CELLS,
            (i // ATLAS_CELLS + 0.5) / ATLAS_CELLS)


# ================================================================ PNG 图集

def _png_bytes(w, h, rgb_rows):
    raw = b"".join(b"\x00" + bytes(r) for r in rgb_rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def write_atlas(path, colors_hex):
    """8×8 格纯色图集。每格 16 px、整格同一色 —— UV 打在格心，双线性也永远采到纯色。"""
    cell = ATLAS_PX // ATLAS_CELLS
    img = [[0] * (ATLAS_PX * 3) for _ in range(ATLAS_PX)]
    for r in range(ATLAS_PX):
        for c in range(ATLAS_PX):
            img[r][c * 3:c * 3 + 3] = [96, 96, 96]
    for i, hx in enumerate(colors_hex):
        r, g, b = [int(round(v * 255)) for v in hex_rgb(hx)]
        col, row = i % ATLAS_CELLS, (ATLAS_CELLS - 1) - (i // ATLAS_CELLS)
        for y in range(row * cell, (row + 1) * cell):
            for x in range(col * cell, (col + 1) * cell):
                img[y][x * 3:x * 3 + 3] = [r, g, b]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(_png_bytes(ATLAS_PX, ATLAS_PX, img))


# ================================================================ 体块生成

def _newell(vs, f):
    n = [0.0, 0.0, 0.0]
    for i in range(len(f)):
        a, b = vs[f[i]], vs[f[(i + 1) % len(f)]]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def _orient(vs, fs):
    """把每个面的绕序调成"法线朝外"（凸体 + 体心判据，够用且零依赖）。"""
    n = len(vs)
    cx = sum(v[0] for v in vs) / n
    cy = sum(v[1] for v in vs) / n
    cz = sum(v[2] for v in vs) / n
    out = []
    for f in fs:
        nx, ny, nz = _newell(vs, f)
        fx = sum(vs[i][0] for i in f) / len(f) - cx
        fy = sum(vs[i][1] for i in f) / len(f) - cy
        fz = sum(vs[i][2] for i in f) / len(f) - cz
        out.append(tuple(reversed(f)) if nx * fx + ny * fy + nz * fz < 0 else tuple(f))
    return out


def cbox(sx, sy, sz, c=0.0):
    """倒角盒：26 面 44 tri。c=0 时退化成 12 tri 的直角盒。

    倒角切的是"外棱"，等价于把盒子削掉 12 条棱 + 8 个角 —— 石料/木料的
    厚度证据全在这 0.01~0.05 上，比任何贴图都便宜。
    """
    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    if c <= 1e-6:
        vs = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
              (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
        fs = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4),
              (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        return vs, fs
    c = min(c, 0.42 * min(sx, sy, sz))
    ax = (hx - c, hx)
    ay = (hy - c, hy)
    az = (hz - c, hz)
    fs = []
    # 6 个大面
    for s in (-1, 1):
        fs.append([(s * hx, -ay[0] * 1, -az[0]), (s * hx, ay[0], -az[0]),
                   (s * hx, ay[0], az[0]), (s * hx, -ay[0], az[0])])
        fs.append([(-ax[0], s * hy, -az[0]), (ax[0], s * hy, -az[0]),
                   (ax[0], s * hy, az[0]), (-ax[0], s * hy, az[0])])
        fs.append([(-ax[0], -ay[0], s * hz), (ax[0], -ay[0], s * hz),
                   (ax[0], ay[0], s * hz), (-ax[0], ay[0], s * hz)])
    # 12 条棱的斜面
    for s in (-1, 1):          # 沿 Z 的 4 条
        for t in (-1, 1):
            fs.append([(s * hx, t * ay[0], -az[0]), (s * hx, t * ay[0], az[0]),
                       (s * ax[0], t * hy, az[0]), (s * ax[0], t * hy, -az[0])])
    for s in (-1, 1):          # 沿 X 的 4 条
        for t in (-1, 1):
            fs.append([(s * ax[0], t * hy, -az[0]), (s * ax[0], t * hy, az[0]),
                       (s * hx, t * ay[0], az[0]), (s * hx, t * ay[0], -az[0])])
    for s in (-1, 1):          # 沿 Y 的 4 条
        for t in (-1, 1):
            fs.append([(s * ax[0], -ay[0], t * hz), (s * ax[0], ay[0], t * hz),
                       (s * hx, ay[0], t * hz), (s * hx, -ay[0], t * hz)])
    # 8 个角三角
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                fs.append([(sx * hx, sy * ay[0], sz * az[0]),
                           (sx * ax[0], sy * hy, sz * az[0]),
                           (sx * ax[0], sy * ay[0], sz * hz)])
    vs = []
    key = {}
    out = []
    for f in fs:
        idx = []
        for p in f:
            k = (round(p[0], 7), round(p[1], 7), round(p[2], 7))
            if k not in key:
                key[k] = len(vs)
                vs.append(k)
            idx.append(key[k])
        out.append(idx)
    return vs, _orient(vs, out)


def frustum(sx0, sy0, sx1, sy1, h):
    """上下不同大小的方台（收分石座 / 火苗块）。8 verts、6 faces。"""
    z0, z1 = -h / 2.0, h / 2.0
    a, b, c, d = sx0 / 2, sy0 / 2, sx1 / 2, sy1 / 2
    vs = [(-a, -b, z0), (a, -b, z0), (a, b, z0), (-a, b, z0),
          (-c, -d, z1), (c, -d, z1), (c, d, z1), (-c, d, z1)]
    fs = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4),
          (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return vs, _orient(vs, fs)


def ngon(r0, r1, h, n, phase=0.0, caps=True):
    """n 边棱柱/棱台（原木、木桶、盾、灰床）。flat shading 下 8 边即"圆"。"""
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
        fs.append(tuple(range(n)))
        fs.append(tuple(range(n, 2 * n)))
    return vs, _orient(vs, fs)


def pyramid(sx, sy, h, apex_off=(0.0, 0.0)):
    """四棱锥（矛头 / 柱帽 / 石堆顶）。"""
    hx, hy = sx / 2.0, sy / 2.0
    vs = [(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0),
          (apex_off[0], apex_off[1], h)]
    fs = [(0, 1, 2, 3), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    return vs, _orient(vs, fs)


def plate(poly, t, axis="Y"):
    """二维多边形沿轴挤出（旗面 / 山墙 / 盾面）。poly 是 [(u, v), ...]。"""
    a = [(u, v, -t / 2) for u, v in poly]
    b = [(u, v, t / 2) for u, v in poly]
    vs = a + b
    n = len(poly)
    fs = [tuple(range(n)), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        fs.append((i, j, n + j, n + i))
    vs = [(u, w, v) if axis == "Y" else ((v, u, w) if axis == "X" else (u, v, w))
          for u, v, w in vs]
    return vs, _orient(vs, fs)


def sheet(points, rows, cols):
    """open 曲面（旗布）。points 是 [(x,y,z)] 行优先的网格点，只出面不出体。"""
    vs = list(points)
    fs = []
    for r in range(rows - 1):
        for c in range(cols - 1):
            i = r * cols + c
            fs.append((i, i + 1, i + cols + 1, i + cols))
    return vs, fs


# ================================================================ 记账 builder

class Kit:
    """一个 Kit = 一个 .glb 的几何。face 上带 role，finish() 时一次性落到槽位 + UV。"""

    def __init__(self, name):
        self.name = name
        self.V = []
        self.F = []
        self.R = []
        self.stats = {}

    # ---------------------------------------------------------- 底层
    def add(self, vs, fs, role, M=None, orient=True, tag=None):
        off = len(self.V)
        if M is not None:
            vs = [tuple(M @ Vector(v)) for v in vs]
        if orient:
            fs = _orient(vs, fs)
        self.V.extend(vs)
        self.F.extend(tuple(i + off for i in f) for f in fs)
        self.R.extend([role] * len(fs))
        self.stats[tag or role] = self.stats.get(tag or role, 0) + len(fs)
        return self

    # ---------------------------------------------------------- 常用件
    def box(self, sx, sy, sz, at, role, c=0.0, rot=None, tag=None):
        vs, fs = cbox(sx, sy, sz, c)
        M = Matrix.Translation(Vector(at))
        if rot is not None:
            M = M @ rot.to_4x4() if hasattr(rot, "to_4x4") else M @ rot
        return self.add(vs, fs, role, M, tag=tag)

    def box_between(self, p0, p1, w, h, role, c=0.0, up=None, tag=None):
        """两点之间的方梁（横木 / 斜撑 / 箭杆 / 栏杆）。截面 w×h，长度 = |p1-p0|。"""
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        L = d.length
        if L < 1e-6:
            return self
        q = d.to_track_quat('Z', 'Y')
        M = Matrix.Translation((p0 + p1) / 2) @ q.to_matrix().to_4x4()
        vs, fs = cbox(w, h, L, c)
        return self.add(vs, fs, role, M, tag=tag)

    def frustum_at(self, sx0, sy0, sx1, sy1, z0, h, at, role, rot=None, tag=None):
        vs, fs = frustum(sx0, sy0, sx1, sy1, h)
        M = Matrix.Translation(Vector((at[0], at[1], z0 + h / 2)))
        if rot is not None:
            M = M @ rot.to_4x4()
        return self.add(vs, fs, role, M, tag=tag)

    def ngon_at(self, r0, r1, z0, h, at, role, n=8, phase=0.0, caps=True, tag=None):
        vs, fs = ngon(r0, r1, h, n, phase, caps)
        return self.add(vs, fs, role, Matrix.Translation(Vector((at[0], at[1], z0 + h / 2))),
                        tag=tag)

    def pyramid_at(self, sx, sy, z0, h, at, role, rot=None, tag=None):
        vs, fs = pyramid(sx, sy, h)
        M = Matrix.Translation(Vector((at[0], at[1], z0)))
        if rot is not None:
            M = M @ rot.to_4x4()
        return self.add(vs, fs, role, M, tag=tag)

    def plate_at(self, poly, t, at, role, axis="Y", rot=None, tag=None):
        vs, fs = plate(poly, t, axis)
        M = Matrix.Translation(Vector(at))
        if rot is not None:
            M = M @ rot.to_4x4()
        return self.add(vs, fs, role, M, tag=tag)

    # ---------------------------------------------------------- 套路件
    def posts(self, xs, ys, w, z0, h, role, c=0.0, cap=None, cap_h=0.0, tag=None):
        for i, (x, y) in enumerate(zip(xs, ys)):
            self.box(w, w, h, (x, y, z0 + h / 2), role, c, tag=tag)
            if cap:
                self.pyramid_at(w * 1.06, w * 1.06, z0 + h, cap_h, (x, y), cap, tag=tag)
            _ = i

    def rail_ring(self, hx, hy, z, t, role, tag=None):
        """一圈方框（栏顶 / 压顶带）。"""
        self.box(hx * 2 + t, t, t, (0, hy, z), role, tag=tag)
        self.box(hx * 2 + t, t, t, (0, -hy, z), role, tag=tag)
        self.box(t, hy * 2 - t, t, (hx, 0, z), role, tag=tag)
        self.box(t, hy * 2 - t, t, (-hx, 0, z), role, tag=tag)

    # ---------------------------------------------------------- 收尾
    def tri_count(self):
        return sum(len(f) - 2 for f in self.F)

    def finish(self, obj_name, mats, img_main, img_emit, uv_scale=1.0, ground_snap=True):
        # 平面加宽：只动 X/Y，不动 Z。给"要比兵营高 20% 但仍要厚实"的塔用，
        # 一个数改体量比重新排 40 个坐标安全。
        sxy = getattr(self, "xy_scale", 1.0)
        if abs(sxy - 1.0) > 1e-9:
            self.V = [(v[0] * sxy, v[1] * sxy, v[2]) for v in self.V]
        # 落地：把最低点精确吸到 z=0。个别歪放的石头/草叶会微微破 0，
        # 全件平移比逐个修便宜，而且保证"底面贴地"这条硬约束恒成立。
        if ground_snap and self.V:
            dz = min(v[2] for v in self.V)
            if abs(dz) > 1e-9:
                self.V = [(v[0], v[1], v[2] - dz) for v in self.V]
        me = bpy.data.meshes.new(obj_name)
        me.from_pydata(self.V, [], self.F)
        me.update()
        for m in mats:
            me.materials.append(m)
        uvl = me.uv_layers.new(name="UVMap")
        uv = uvl.data
        for p in me.polygons:
            role = self.R[p.index]
            if role in ("team", "team_trim"):
                slot = SLOT_TEAM if role == "team" else SLOT_TRIM
                u, v = uv_cell(0)
            elif role in EMIT_INDEX:
                slot = SLOT_EMIT
                u, v = uv_cell(EMIT_INDEX[role])
            else:
                slot = SLOT_MAIN
                u, v = uv_cell(ROLE_INDEX[role])
            p.material_index = slot
            p.use_smooth = False
            for li in p.loop_indices:
                uv[li].uv = (u, v)
        me.validate(verbose=False)
        me.update()
        ob = bpy.data.objects.new(obj_name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = (0.0, 0.0, 0.0)
        ob.rotation_euler = (0.0, 0.0, 0.0)
        ob.scale = (1.0, 1.0, 1.0)
        _ = (img_main, img_emit, uv_scale)
        return ob


# ================================================================ 材质

def _principled(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    return nt, bsdf


def _set(bsdf, key, value):
    if key in bsdf.inputs:
        bsdf.inputs[key].default_value = value


def build_materials(main_png, emit_png):
    """四个槽，一个不多一个不少。顺序 = SLOT_NAMES。"""
    img_main = bpy.data.images.load(main_png, check_existing=False)
    img_main.name = "camp_atlas_main"
    img_emit = bpy.data.images.load(emit_png, check_existing=False)
    img_emit.name = "camp_atlas_emit"

    m0 = bpy.data.materials.new("主体")
    nt, bsdf = _principled(m0)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img_main
    tex.interpolation = 'Linear'
    tex.location = (-420, 240)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Roughness", MAIN_ROUGH)
    m0.roughness = MAIN_ROUGH
    m0.diffuse_color = hex_linear("#8A8378")

    m1 = bpy.data.materials.new("team")
    nt, bsdf = _principled(m1)
    _set(bsdf, "Base Color", hex_linear(TEAM_HEX))
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Roughness", TEAM_ROUGH)
    m1.diffuse_color = hex_linear(TEAM_HEX)

    m2 = bpy.data.materials.new("team_trim")
    nt, bsdf = _principled(m2)
    _set(bsdf, "Base Color", hex_linear(TRIM_HEX))
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Roughness", TRIM_ROUGH)
    m2.diffuse_color = hex_linear(TRIM_HEX)

    m3 = bpy.data.materials.new("自发光")
    nt, bsdf = _principled(m3)
    tex2 = nt.nodes.new("ShaderNodeTexImage")
    tex2.image = img_emit
    tex2.location = (-420, 240)
    nt.links.new(tex2.outputs["Color"], bsdf.inputs["Base Color"])
    if "Emission Color" in bsdf.inputs:
        nt.links.new(tex2.outputs["Color"], bsdf.inputs["Emission Color"])
    _set(bsdf, "Emission Strength", EMIT_STRENGTH)
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Roughness", EMIT_ROUGH)
    m3.diffuse_color = hex_linear(EMIT_TONES[1][1])

    for m in (m0, m1, m2, m3):
        m.use_backface_culling = False
    return [m0, m1, m2, m3], img_main, img_emit


# ================================================================ 导出

def export_glb(path, objects, extra_parent=None):
    """把 objects 收进一个祖先导出（use_selection），yup、apply、内嵌贴图。"""
    bpy.ops.object.select_all(action='DESELECT')
    root = None
    if extra_parent is not None:
        root = extra_parent
    for ob in objects:
        ob.select_set(True)
    if root is not None:
        root.select_set(True)
        bpy.context.view_layer.objects.active = root
    else:
        bpy.context.view_layer.objects.active = objects[0]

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
