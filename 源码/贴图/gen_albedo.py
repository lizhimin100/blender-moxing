# -*- coding: utf-8 -*-
"""gen_albedo.py —— 地形底材 Albedo：512² 无缝 RGB（纯 numpy，不依赖 Blender）

为什么要有这个文件
------------------
`源码/blender/bs_v6/tr_tex.py` 的设计（4D 圆环坐标 + 低频 FBM 色块 + ColorRamp
平顶色阶 + 草簇 / 干裂缝）是对的，但它只能在 Blender 里跑，而且交付前那次
`downsample()` 往每张图上撒了 ±0.5 LSB 的随机抖动。那层抖动在 1:1~1.5× 机位
（512 px 贴图 ≈ 屏幕像素）下就是逐像素闪烁的源头 —— 每一帧采样到的抖动值都不同，
机身一动，地面就"起砂"。

所以这里做两件事，**只做这两件**：
  1. 把 tr_tex.py 的节点图逐节点翻成 numpy（同一套配色、同一套色阶切点、同一套
     草簇几何、同一套裂纹阈值），噪声仍然切在 4D 圆环上 —— 无缝是设计出来的，
     不是事后缝的。
  2. 去掉颗粒抖动。8bit 量化改由"色阶本身足够平 + 面积极小的软边"承担，
     不再往像素里注入白噪声。

本版（第 2 轮）交付面
--------------------
`纹理/` 下 5 张，全部 512² RGB 8bit、无 eXIf / oFFs：

  留用（frozen，只复测不重写）
    dirt_base.png       踩实土
    dirt_cracked.png    干裂泥
  本轮新跑
    grass_muted.png     草地返修：阳光明快的欧式草甸，L 0.45~0.47 / S 0.34~0.37 /
                        H 78~86°，替掉原来 #62674A 那版"和泥土撞亮度"的橄榄脏绿
    rock_ground.png     碎石岩基地表：简化 Voronoi 大块硬切石面，低饱和暖灰褐
    road_flagstone.png  破损石板行军路：以 dirt_base 为底，稀疏嵌入 16~25 块大石板

红线：任何校验图 / 校验 JSON 只写 %TEMP%，绝不落进资产仓。

用法
----
    python 源码/贴图/gen_albedo.py              # 生成 + 测 + %TEMP% 拼图 / 报告
    python 源码/贴图/gen_albedo.py --probe      # 只测不落盘
    python 源码/贴图/gen_albedo.py --only grass_muted,rock_ground
"""
import io
import json
import math
import os
import struct
import sys
import tempfile
import time
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIZE = 512          # 交付边长
SS = 2              # 超采样（草簇 / 裂纹 / 石板在 1024 上算，再盒式降采样）
NF = SIZE           # 低频噪声场的采样边长（升采样到 SIZE*SS）
TILE_M = 8.0        # 一个 tile 覆盖的世界尺寸（米）—— 与 tr_tex.py 一致

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))     # 仓库根（源码/贴图/ → 仓库）
OUT = os.path.join(ROOT, "纹理")                  # 交付目录：只放 5 张 PNG

TAU = math.tau
R_TORUS = 1.0 / TAU

# ── 配色（linear 空间参与运算，hex 只是书写形式） ────────────────────────────
# 旧配色：tr_tex.py 原值，只在"旧版复刻基线"里用，用来出对比表。
GRASS_OLD = {"dark": "#818B4D", "base": "#869050", "light": "#8C9657", "clump": "#55602E"}

# 第 1 轮那种"整体压到 S≈0.29 / L≈0.39"的橄榄（#62674A），第 2 轮判为过暗发闷：
# 它和 dirt_base 的 #76644C 只差 1~2% 明度，草地与土路并排就看不出"草是草"。
# 第 2 轮改为阳光明快的欧式草甸：同一套三档结构，整体抬 18% 明度、色相 80°、
# 饱和度回到 0.36。三档之间只差 ±7% 线性明度 —— 远看仍是一块干净的草，不花。
GRASS_V3 = {"dark": "#667449", "base": "#6D7D50", "light": "#778658",
            "clump": "#4E5C36"}

# 土：第 1 轮 fit 收敛出来的最终值（纹理/dirt_*.png 就是按这组渲的），
# 本轮不重渲，只复测；road_flagstone 的"底"也直接吃这组，保证是同一条土。
DIRT_TUNED = {"dark": "#73614A", "base": "#78664E", "light": "#7D6B53", "crack": "#655440"}
DIRT_FINE_TUNED = {"dark": "#66543E", "base": "#6B5941", "light": "#705E46", "crack": "#524230"}

# 碎石岩基：低饱和暖灰褐（H≈34° / S≈0.16），整体比兵营石墙 (#767069, L 0.576)
# 低 30% 左右 —— 崖壁与巨石接地时"沉下去"，不跟建筑抢。
# 只有三个角色：主面 / 风化暗面 / 缝。明暗三级由离散台阶乘出来，不靠色阶。
ROCK_G = {"base": "#6E665C", "dark": "#615A51", "seam": "#4F4941"}

# 破损石板：板面比泥缝亮但不许亮过 12%。灰质花岗岩调，H≈37° / S≈0.14；
# 泥缝直接用 DIRT_TUNED —— 石板就是"铺在 dirt_base 上"的。
FLAG = {"hi": "#847D6F", "lit": "#7C7568", "base": "#767066", "dark": "#6B655B"}

# 石板与土共用一份色板：fit 的 kL/kS 必须同时作用在两者身上，
# 否则只有石板跟着变、整体均值顶不进带里（fit 会一路把 kL 顶到发散）。
FLAG_MIX = {
    "f_hi": FLAG["hi"], "f_lit": FLAG["lit"], "f_base": FLAG["base"],
    "f_dark": FLAG["dark"],
    "d_dark": DIRT_TUNED["dark"], "d_base": DIRT_TUNED["base"],
    "d_light": DIRT_TUNED["light"], "d_crack": DIRT_TUNED["crack"],
}

GRASS_RAMP = [(0.00, "dark"), (0.26, "dark"), (0.34, "base"), (0.72, "base"),
              (0.80, "light"), (1.00, "light")]
DIRT_RAMP = [(0.00, "dark"), (0.30, "dark"), (0.38, "base"), (0.78, "base"),
             (0.86, "light"), (1.00, "light")]
# 岩基不走向色阶：块面是"主色 × 离散台阶"乘出来的，见 build_rock
# 石板：亮面 / 中面 / 暗面，末尾一小段"磨亮的边"给 hi
FLAG_RAMP = [(0.00, "dark"), (0.22, "dark"), (0.32, "base"), (0.70, "base"),
             (0.82, "lit"), (0.94, "lit"), (1.00, "hi")]

TUFT_AMT = 0.72     # 草叶最深处的不透明度（tr_tex 是 0.52；配色压暗后色差只剩 1/3，
                    # 同样的不透明度会让草簇糊成一片，所以按"视觉同一档对比"补回来）
CELLS_TUFT = 26     # 草簇格数（8 m tile 下每丛 ≈ 0.3 m 见方）

# 标定：tr_tex.py 里噪声阈值走的是"先归一化再切"这条路 ——
# calib.json 量到 Blender 的 FBM 线性分布是 p2/p98 ≈ 0.31/0.69，所以 ColorRamp 的
# 色标位置直接就是面积比（暗块占 26% 之类）。这里保留同一个方法，只是每层现量。
# Voronoi 距边场：旧版实测 p10/p50/p90/p98 = 0.016/0.093/0.250/0.347。
# 我这边用 2D 周期 Voronoi，分布形状不同，用 p10→0.016、p90→0.250 两点做幂函数贴合，
# 这样 tr_tex.py 里 0.002..0.024 那组阈值搬过来还是"同一条宽度的裂缝"。
DIST_FIT = {"p10": (0.10, 0.016), "p90": (0.90, 0.250)}


# ── 颜色工具 ────────────────────────────────────────────────────────────────
def srgb2lin(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin2srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def hex_lin(h):
    h = h.lstrip("#")
    return srgb2lin(np.array([int(h[i * 2:i * 2 + 2], 16) / 255.0 for i in range(3)]))


def pal_lin(pal):
    return {k: hex_lin(v) for k, v in pal.items()}


def luma_srgb(px):
    """与 tr_tex.analyze 同口径：sRGB 编码值上的 Rec.709 加权（不是线性亮度）。"""
    return px[..., 0] * 0.2126 + px[..., 1] * 0.7152 + px[..., 2] * 0.0722


def hsv_stats(px):
    """返回 (mean_S, mean_H_deg, p05_H, p95_H)，S<0.05 的像素不计入色相。"""
    mx = px.max(axis=-1)
    mn = px.min(axis=-1)
    d = mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    dd = np.maximum(d, 1e-9)
    h = np.where(mx == r, ((g - b) / dd) % 6.0,
                 np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) * 60.0
    m = s > 0.05
    return (float(s.mean()), float(h[m].mean()) if m.any() else 0.0,
            float(np.percentile(h[m], 5)) if m.any() else 0.0,
            float(np.percentile(h[m], 95)) if m.any() else 0.0)


# ── 标量工具（对应 MapRange / Mix / ColorRamp 三个节点） ─────────────────────
def mrange(v, a, b, c=0.0, d=1.0, smooth=True):
    """MapRange：a→c、b→d，超界 clamp；b<a 自动反向（tr_tex 里大量这么用）。"""
    t = np.clip((v - a) / (b - a), 0.0, 1.0)
    if smooth:
        t = t * t * (3.0 - 2.0 * t)
    return c + (d - c) * t


def mix(f, a, b):
    """Mix(RGBA)：a、b 是 (3,) 或 (...,3)，f 是标量或 (...,)。"""
    f = np.asarray(f)
    if f.ndim:
        f = f[..., None]
    return a + (b - a) * f


def ramp(v, stops):
    """ColorRamp（EASE）：同色相邻色标 = 平顶段，斜坡 = 软边。"""
    xs = np.array([s[0] for s in stops], dtype=np.float64)
    cs = np.stack([s[1] for s in stops])
    idx = np.clip(np.searchsorted(xs, v, side="right") - 1, 0, len(xs) - 2)
    x0 = xs[idx]
    x1 = xs[idx + 1]
    t = np.clip((v - x0) / np.maximum(x1 - x0, 1e-9), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    return cs[idx] + (cs[idx + 1] - cs[idx]) * t[..., None]


# ── 哈希 ────────────────────────────────────────────────────────────────────
def hash_u32(i, j, k, l, seed):
    """四元整数格点 → 32bit 哈希（向量化，负数安全）。"""
    i = np.asarray(i, dtype=np.int64) & 0xFFFFFFFF
    j = np.asarray(j, dtype=np.int64) & 0xFFFFFFFF
    k = np.asarray(k, dtype=np.int64) & 0xFFFFFFFF
    l = np.asarray(l, dtype=np.int64) & 0xFFFFFFFF
    h = (i * 2654435761) & 0xFFFFFFFF
    h = (h ^ (j * 2246822519)) & 0xFFFFFFFF
    h = (h ^ (k * 3266489917)) & 0xFFFFFFFF
    h = (h ^ (l * 668265263)) & 0xFFFFFFFF
    h = (h + int(seed)) & 0xFFFFFFFF
    h ^= h >> 15
    h = (h * 2654435761) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 2246822519) & 0xFFFFFFFF
    h ^= h >> 16
    return h


def hash_uni(i, j, k, l, seed):
    """哈希 → [0,1)。"""
    return hash_u32(i, j, k, l, seed).astype(np.float32) * np.float32(1.0 / 4294967296.0)


def _grad4(h):
    """一个哈希拆 4 个方向的梯度分量（各 8bit，落在 [-1,1]）。"""
    g = [((h >> s) & 0xFF).astype(np.float32) * np.float32(2.0 / 255.0) - 1.0
         for s in (0, 8, 16, 24)]
    n = np.sqrt(sum(x * x for x in g)) + np.float32(1e-6)
    return [x / n for x in g]


# ── 4D 梯度噪声（切在 4D 圆环上 → 天然无缝） ────────────────────────────────
def torus(u, v):
    """UV(0..1) → 4D 圆环坐标。R = 1/2π 时圆环弧长正好 1 个 tile。"""
    au = u * TAU
    av = v * TAU
    return (R_TORUS * np.cos(au), R_TORUS * np.sin(au),
            R_TORUS * np.cos(av), R_TORUS * np.sin(av))


def _fade(t):
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def perlin4(x, y, z, w, seed=0):
    """4D 改进 Perlin（quintic 插值），输出 ~[-1,1]。"""
    xi = np.floor(x)
    yi = np.floor(y)
    zi = np.floor(z)
    wi = np.floor(w)
    xf = (x - xi).astype(np.float32)
    yf = (y - yi).astype(np.float32)
    zf = (z - zi).astype(np.float32)
    wf = (w - wi).astype(np.float32)
    xi = xi.astype(np.int32)
    yi = yi.astype(np.int32)
    zi = zi.astype(np.int32)
    wi = wi.astype(np.int32)

    u, v, s, t = _fade(xf), _fade(yf), _fade(zf), _fade(wf)
    dot = {}
    for cx in (0, 1):
        for cy in (0, 1):
            for cz in (0, 1):
                for cw in (0, 1):
                    g = _grad4(hash_u32(xi + cx, yi + cy, zi + cz, wi + cw, seed))
                    dot[(cx, cy, cz, cw)] = (
                        g[0] * (xf - cx) + g[1] * (yf - cy) +
                        g[2] * (zf - cz) + g[3] * (wf - cw))

    def L(a, b, f):
        return a + (b - a) * f

    x00 = L(dot[(0, 0, 0, 0)], dot[(1, 0, 0, 0)], u)
    x10 = L(dot[(0, 1, 0, 0)], dot[(1, 1, 0, 0)], u)
    x01 = L(dot[(0, 0, 1, 0)], dot[(1, 0, 1, 0)], u)
    x11 = L(dot[(0, 1, 1, 0)], dot[(1, 1, 1, 0)], u)
    y0 = L(x00, x10, v)
    y1 = L(x01, x11, v)
    z0 = L(y0, y1, s)
    x00 = L(dot[(0, 0, 0, 1)], dot[(1, 0, 0, 1)], u)
    x10 = L(dot[(0, 1, 0, 1)], dot[(1, 1, 0, 1)], u)
    x01 = L(dot[(0, 0, 1, 1)], dot[(1, 0, 1, 1)], u)
    x11 = L(dot[(0, 1, 1, 1)], dot[(1, 1, 1, 1)], u)
    y0 = L(x00, x10, v)
    y1 = L(x01, x11, v)
    z1 = L(y0, y1, s)
    return L(z0, z1, t)


def fbm4(co, scale, detail=1.0, rough=0.45, distortion=0.0, offset=(0.0, 0.0, 0.0),
         seed=0):
    """Blender Noise(FBM, 4D) 的等价物。

    detail 决定八度数（int(detail)+1，detail<1 时退化成单八度），
    distortion 在**已缩放的格点坐标**上叠一层低频位移（等价于节点里那个揉坐标）。
    """
    x, y, z, w = co
    px, py, pz, pw = (x * scale + offset[0], y * scale + offset[1],
                      z * scale + offset[2], w * scale)
    if distortion:
        d = 0.5 * scale
        ox = perlin4(x * d, y * d, z * d, w * d, seed + 101)
        oy = perlin4(x * d, y * d, z * d, w * d, seed + 211)
        oz = perlin4(x * d, y * d, z * d, w * d, seed + 307)
        ow = perlin4(x * d, y * d, z * d, w * d, seed + 401)
        k = distortion
        px, py, pz, pw = px + k * ox, py + k * oy, pz + k * oz, pw + k * ow

    n = int(detail)
    if n <= 0:
        return 0.5 + 0.5 * perlin4(px, py, pz, pw, seed)
    total = np.zeros_like(px)
    amp, freq, maxamp = 1.0, 1.0, 0.0
    for i in range(n + 1):
        total += amp * perlin4(px * freq, py * freq, pz * freq, pw * freq, seed + 37 * i)
        maxamp += amp
        amp *= rough
        freq *= 2.0
    # Blender 的 Noise 输出是 0..1（不是 -1..1）；calib.json 的分位也是这个口径
    return 0.5 + 0.5 * (total / maxamp).astype(np.float32)


def norm01(field):
    """把场按**自己的 p2/p98**压到 0..1。

    tr_tex.py 的做法就是"每层先归一化再切"（NORM 里存的是它当初量到的 Blender 值），
    这样 ColorRamp 的色标位置直接就是面积比。这里改成现量，理由同上：分布随 seed /
    八度数变，写死一组值等于把切点交给运气。
    """
    lo = float(np.percentile(field, 2))
    hi = float(np.percentile(field, 98))
    return np.clip((field - lo) / max(hi - lo, 1e-9), 0.0, 1.0).astype(np.float32)


# ── 周期 Voronoi ────────────────────────────────────────────────────────────
def voronoi_edge(u, v, cells, seed=0, jitter=1.0):
    """2D 周期 Voronoi 的"到胞元边界距离"，单位 = 胞元宽。

    逐点只看 3×3 邻格：格心用整数哈希抖动（jitter=1 → 格内任意位置），
    距离取 (F2-F1)/2 —— 这是距边场的标准近似，且边界天然落在两格之间。
    """
    gx = u * cells
    gy = v * cells
    cx = np.floor(gx)
    cy = np.floor(gy)
    fx = (gx - cx).astype(np.float32)
    fy = (gy - cy).astype(np.float32)
    cxi = cx.astype(np.int32)
    cyi = cy.astype(np.int32)

    F1 = np.full(fx.shape, 9.0, dtype=np.float32)
    F2 = np.full(fx.shape, 9.0, dtype=np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nx = (cxi + dx) % cells
            ny = (cyi + dy) % cells
            # 格心落在邻格自己的格内任意位置；位置只由邻格的绝对格号决定，
            # 所以从任何一侧看同一个格，落点都是同一个 —— 瓦片边界才不会错开。
            jx = hash_uni(nx, ny, 0, 0, seed) * jitter
            jy = hash_uni(nx, ny, 0, 1, seed) * jitter
            ddx = fx - dx - jx
            ddy = fy - dy - jy
            d = np.sqrt(ddx * ddx + ddy * ddy)
            nF1 = np.minimum(F1, d)
            F2 = np.minimum(F2, np.maximum(F1, d))
            F1 = nF1
    return (0.5 * (F2 - F1)).astype(np.float32)


def voronoi_pack(u, v, cells, seed=0, jitter=1.0):
    """同 voronoi_edge，但额外返回"最近胞元的身份哈希"。

    硬切石面 / 石板要的是**每块一个平涂色**：只有拿到"这块是谁"，
    才能给整块一个色阶台阶，而不是逐像素跟着噪声飘。
    """
    gx = u * cells
    gy = v * cells
    cx = np.floor(gx)
    cy = np.floor(gy)
    fx = (gx - cx).astype(np.float32)
    fy = (gy - cy).astype(np.float32)
    cxi = cx.astype(np.int32)
    cyi = cy.astype(np.int32)

    F1 = np.full(fx.shape, 9.0, dtype=np.float32)
    F2 = np.full(fx.shape, 9.0, dtype=np.float32)
    own = np.zeros(fx.shape, dtype=np.float32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nx = (cxi + dx) % cells
            ny = (cyi + dy) % cells
            jx = hash_uni(nx, ny, 0, 0, seed) * jitter
            jy = hash_uni(nx, ny, 0, 1, seed) * jitter
            ch = hash_uni(nx, ny, 0, 2, seed)
            ddx = fx - dx - jx
            ddy = fy - dy - jy
            d = np.sqrt(ddx * ddx + ddy * ddy)
            closer = d < F1
            F2 = np.where(closer, F1, np.minimum(F2, d))
            own = np.where(closer, ch, own)
            F1 = np.where(closer, d, F1)
    return (0.5 * (F2 - F1)).astype(np.float32), own.astype(np.float32)


def fit_dist(field):
    """按 calib.json 的 p10/p90 把距边场贴到旧版的数值尺度上（幂函数两点拟合）。"""
    q10 = float(np.percentile(field, DIST_FIT["p10"][0] * 100))
    q90 = float(np.percentile(field, DIST_FIT["p90"][0] * 100))
    b = math.log(DIST_FIT["p90"][1] / DIST_FIT["p10"][1]) / math.log(max(q90, 1e-9) / max(q10, 1e-9))
    a = DIST_FIT["p10"][1] / max(q10 ** b, 1e-9)
    return np.clip(a * np.power(np.maximum(field, 1e-6), b), 0.0, 2.0).astype(np.float32)


# ── 升采样（周期安全） ──────────────────────────────────────────────────────
def up2(a):
    """512² 平滑场 → 1024²（bicubic，wrap 填充，接缝不破）。"""
    pad = np.pad(a, ((2, 2), (2, 2)), mode="wrap")
    im = Image.fromarray(pad.astype(np.float32), mode="F")
    h, w = pad.shape
    big = np.asarray(im.resize((w * SS, h * SS), Image.BICUBIC), dtype=np.float32)
    return big[2 * SS:2 * SS + a.shape[0] * SS, 2 * SS:2 * SS + a.shape[1] * SS]


# ── 草簇（3×3 邻格评估，瓦片边界不再切半片叶） ──────────────────────────────
def tuft_layer(u, v, reach=True):
    """一丛三片细叶：从根部张开、梢部收尖，三片取 max。

    参数全部来自 tr_tex.tuft_layer（格数 26、叶长 0.55–0.88 格、张角 ±35°、
    每丛浓度 0.55–1.0、约 1/3 的格长草）。唯一改动：评估 3×3 邻格。
    原版每个像素只算自己那一格，叶片越过格线就被邻格像素"看不见" —— 瓦片边界
    上因此切出半片叶，平铺时 Y 向接缝比 1.57。
    """
    cells = CELLS_TUFT
    qx = u * cells
    qy = v * cells
    cx = np.floor(qx)
    cy = np.floor(qy)
    fx = (qx - cx).astype(np.float32)
    fy = (qy - cy).astype(np.float32)
    cxi = cx.astype(np.int32)
    cyi = cy.astype(np.int32)

    out = np.zeros(fx.shape, dtype=np.float32)
    offs = ((-1, 0, 1) if reach else (0,))
    for dy in offs:
        for dx in offs:
            nx = (cxi + dx) % cells
            ny = (cyi + dy) % cells
            h0 = hash_uni(nx, ny, 7, 1, 31337)
            h1 = hash_uni(nx, ny, 7, 2, 31337)
            h2 = hash_uni(nx, ny, 7, 3, 31337)

            # 草根（格内抖动 ±0.26 格）；dx/dy 是邻格偏移，格心在 dx+0.5 处
            rx0 = fx - dx - 0.5 - (h0 - 0.5) * 0.52
            ry0 = fy - dy - 0.5 - (h1 - 0.5) * 0.52
            if not reach:
                # 复刻旧版：只评估本格草簇 —— 叶片越出格线即被邻格"看不见"，等于切断
                keep = None
            else:
                keep = (np.abs(rx0) < 0.90) & (np.abs(ry0) < 0.90)
                if not keep.any():
                    continue

            ang = mrange(h2, 0.0, 1.0, -0.61, 0.61)
            ln = mrange(h1, 0.0, 1.0, 0.55, 0.88)
            spread = mrange(h2, 0.0, 1.0, 0.62, 1.30)
            ca, sa = np.cos(ang), np.sin(ang)
            bx0 = rx0 * ca - ry0 * sa
            by0 = rx0 * sa + ry0 * ca

            blade = np.zeros(fx.shape, dtype=np.float32)
            for a, ch in zip((-1.0, -0.34, 0.34, 1.0), (h1, h2, h0, h1)):
                lk = ln * mrange(ch, 0.0, 1.0, 0.72, 1.12)
                half = lk * 0.5
                half_w = lk * 0.075
                ak = spread * 0.66 * a
                ck, sk = np.cos(ak), np.sin(ak)
                bx = bx0 * ck - by0 * sk
                by = bx0 * sk + by0 * ck
                taper = np.maximum(1.0 - (by / np.maximum(lk, 1e-6)) * 0.80, 0.05)
                ny_ = by - half
                e = np.sqrt((bx / (half_w * taper)) ** 2 + (ny_ / half) ** 2)
                m = mrange(np.clip(e, 0.0, 8.0), 1.0, 0.80, 0.0, 1.0)
                blade = np.maximum(blade, m.astype(np.float32))

            gate = mrange(0.7 * h0 + 0.3 * h2, 0.70, 0.76)
            amt = mrange(h1, 0.0, 1.0, 0.55, 1.0)
            v_ = (blade * gate * amt).astype(np.float32)
            if keep is not None:
                v_ *= keep
            out = np.maximum(out, v_)
    return out


# ── 底材 ────────────────────────────────────────────────────────────────────
def pixel_uv(n):
    c = (np.arange(n, dtype=np.float64) + 0.5) / n
    return np.meshgrid(c, c, indexing="xy")


def build_grass(pal, legacy=False):
    """暖橄榄底 + 低频三阶色块 + 三叶草簇（tr_tex.build_grass 的端口）。"""
    u, v = pixel_uv(NF)
    co = torus(u, v)
    n_big = fbm4(co, 4.6, detail=1.0, rough=0.42, distortion=0.28, seed=1103)
    n_mid = fbm4(co, 7.5, detail=0.5, rough=0.50, offset=(1.7, 3.1, 5.3), seed=2207)
    b_big = up2(norm01(n_big))
    b_mid = up2(norm01(n_mid))

    P = pal_lin(pal)
    col = ramp(b_big, [(p, P[c]) for p, c in GRASS_RAMP])
    f2 = mrange(b_mid, 0.15, 0.85, -0.026, 0.026)
    col = mix(f2 + 0.5, P["dark"], col)

    U, V = pixel_uv(SIZE * SS)
    tuft = tuft_layer(U, V, reach=not legacy)
    col = mix(tuft * TUFT_AMT, col, P["clump"])
    return col


def dirt_field(pal, fine=False):
    """踩实的土 / 干裂泥 的完整场（1024², linear），返回 (col, b_big, b_mid)。

    road_flagstone 要"以 dirt_base 为底"，所以把场本身暴露出来，
    石板叠上去的时候底下就是同一条土，不是另调一份近似色。
    """
    u, v = pixel_uv(NF)
    co = torus(u, v)
    n_big = fbm4(co, 5.2, detail=1.0, rough=0.40, distortion=0.14, seed=3301)
    n_fine = fbm4(co, 9.0, detail=0.6, rough=0.45, offset=(7.3, 2.2, 1.1), seed=4409)
    warp = fbm4(co, 2.6, detail=1.0, rough=0.50, offset=(4.1, 0.7, 2.9), seed=5501)
    b_big = up2(norm01(n_big))
    b_fine = up2(norm01(n_fine))

    cells = 15 if fine else 11          # tr_tex: 15.0（细纹）/ 10.5（粗纹）
    wuv = 0.045 if fine else 0.040      # 域扭曲：±4% tile ≈ ±0.6 胞元
    U, V = pixel_uv(SIZE * SS)
    Uw = np.mod(U + (up2(warp) - 0.5) * wuv, 1.0)
    Vw = np.mod(V + (up2(np.roll(warp, 37, axis=1)) - 0.5) * wuv, 1.0)
    d = fit_dist(voronoi_edge(Uw, Vw, cells, seed=6607))

    P = pal_lin(pal)
    col = ramp(b_big, [(p, P[c]) for p, c in DIRT_RAMP])

    if fine:
        crack = mrange(d, 0.0010, 0.022, 1.0, 0.0)
        plate = mrange(d, 0.060, 0.400, 0.0, 1.0)
        col = mix(plate * 0.12, col, P["light"])
        col = mix(crack * 0.52, col, P["crack"])
        f3 = mrange(b_fine, 0.15, 0.85, -0.012, 0.012)
    else:
        crack = mrange(d, 0.002, 0.024, 1.0, 0.0)
        plate = mrange(d, 0.100, 0.450, 0.0, 1.0)
        col = mix(plate * 0.16, col, P["light"])
        col = mix(crack * 0.55, col, P["crack"])
        f3 = mrange(b_fine, 0.15, 0.85, -0.013, 0.013)
    col = mix(f3 + 0.5, P["dark"], col)
    return col, b_big, b_fine


def build_dirt(pal, fine=False, legacy=False):
    return dirt_field(pal, fine)[0]


def build_rock(pal):
    """碎石岩基地表：简化 Voronoi 大块硬切石面。

    · 4×4 = 16 块大石面（8 m tile → 每块 ≈ 2 m），**不是**细碎砂砾；
    · 块内是**平涂**的：主色 × 两个互相叠加的离散台阶（4 档 × 3 档 = 12 种组合），
      每块一个常数，块内没有渐变 —— "平涂低噪点块面"就是这条；
      之前那版用低频 FBM 走 ColorRamp，块内会跟着噪声淌出软坡，
      远看像水彩晕染，不像被切过的石头；
    · 缝极浅：宽 ≈ 2 px @512，压暗只用 0.34 的不透明度，远看只是"石头的界线"。
    """
    u, v = pixel_uv(NF)
    co = torus(u, v)
    n_mid = fbm4(co, 8.5, detail=0.5, rough=0.45, offset=(2.4, 5.9, 1.3), seed=7723)
    warp = fbm4(co, 1.9, detail=1.0, rough=0.50, offset=(6.1, 3.7, 0.9), seed=7737)
    b_mid = up2(norm01(n_mid))
    w = up2(norm01(warp))
    w2 = up2(norm01(fbm4(co, 2.7, detail=1.0, rough=0.50,
                         offset=(0.8, 4.4, 6.6), seed=7703)))

    U, V = pixel_uv(SIZE * SS)
    Uw = np.mod(U + (w - 0.5) * 0.090, 1.0)
    Vw = np.mod(V + (w - 0.5) * 0.090, 1.0)
    d, own = voronoi_pack(Uw, Vw, 4, seed=7751)                  # 16 块大石面
    _d2, own2 = voronoi_pack(np.mod(U + (w2 - 0.5) * 0.060, 1.0),
                             np.mod(V + (w2 - 0.5) * 0.060, 1.0), 7, seed=7753)

    P = pal_lin(pal)

    # 两组离散台阶：粗组给"这是哪一块石头"，细组给"这块石头自己是深是浅"
    k1 = np.where(own < 0.25, 0.900, np.where(own < 0.50, 0.966,
                  np.where(own < 0.75, 1.032, 1.100)))
    k2 = np.where(own2 < 0.34, 0.976, np.where(own2 < 0.68, 1.000, 1.022))
    col = P["base"] * (k1 * k2)[..., None]

    # 缝：极浅。d 是"到块界的距离"，单位=块宽（1024/4=256 px → 0.017 ≈ 4.4 px）
    seam = mrange(d, 0.0016, 0.0170, 1.0, 0.0)
    col = mix(seam * 0.34, col, P["seam"])
    # 缝内侧一圈很轻的风化带：只给 0.20、只铺 1.5 px @512 —— 再宽就变成"晕染的软包"，
    # 硬切石面的读感全靠这条边干脆
    weather = mrange(d, 0.0170, 0.0310, 0.20, 0.0)
    col = mix(weather, col, P["dark"])

    # 只留 ±1.4% 的极轻底噪：纯平涂在 42° 俯角下会读成贴纸，这一点点够破掉了
    f3 = mrange(b_mid, 0.15, 0.85, -0.014, 0.014)
    col = mix(f3 + 0.5, P["base"], col)
    return col


def build_flagstone(pal):
    """破损石板行军路：dirt_base 为底 + 稀疏大石板。

    · 5×5 = 25 个格位，只有约 2/3 真的铺了石板 —— 剩下的露土，
      这是"稀疏嵌入"而不是"密铺马赛克"；
    · 每块石板尺寸由自己的胞元哈希给门槛 → 大小不规则；门槛再叠一层低频噪声 →
      边被啃出缺口，读作"破损"；
    · 石板 vs 泥缝的明度差锁在 12% 以内（本体是 dirt_base，石板只亮一档）。
      这个差值是**按最终交付像素**量的：走一遍和 finalize 同样的柔化 + 盒式降采样
      再比，不是拿生成中途的线性值自说自话。
    """
    dirt, _b_big, _b_fine = dirt_field(FLAG_DIRT_KEY(pal), fine=False)
    u, v = pixel_uv(NF)
    co = torus(u, v)
    nb_slab = fbm4(co, 3.2, detail=1.0, rough=0.42, distortion=0.20, seed=8811)
    nb_edge = fbm4(co, 6.4, detail=0.7, rough=0.48, offset=(3.3, 8.1, 2.2), seed=8823)
    warp = fbm4(co, 2.2, detail=1.0, rough=0.50, offset=(5.7, 1.9, 7.4), seed=8837)
    b_slab = up2(norm01(nb_slab))
    b_edge = up2(norm01(nb_edge))
    w = up2(norm01(warp))

    CELLS_FLAG = 5                      # 5×5 = 25 个格位 → 最多 25 块大石板
    U, V = pixel_uv(SIZE * SS)
    Uw = np.mod(U + (w - 0.5) * 0.105, 1.0)
    Vw = np.mod(V + (up2(np.roll(norm01(warp), 29, axis=1)) - 0.5) * 0.105, 1.0)
    d, own = voronoi_pack(Uw, Vw, CELLS_FLAG, seed=8851)

    P = pal_lin(pal)
    slab = ramp(b_slab, [(p, P["f_" + c]) for p, c in FLAG_RAMP])

    # 每块石板一个平涂台阶
    step = np.where(own < 0.30, 0.955, np.where(own < 0.66, 1.0, 1.045))
    slab = slab * step[..., None]

    # 是否铺了板（约 7 成格位）+ 板的大小（每格自己的门槛）
    # 门槛压到 0.006~0.026 格宽：板子要**几乎占满自己的格位**，只留一条泥缝。
    # 门槛一大，Voronoi 等距线就退化成圆角卵石 —— 那就是"密铺小马赛克"，判死。
    present = own > 0.30
    thr = 0.006 + 0.020 * mrange(own, 0.30, 1.00, 0.0, 1.0)
    thr = thr + (b_edge - 0.5) * 0.017          # 边被低频噪声啃 → 破损轮廓
    keep = present & (d > thr)

    # 石板内侧一圈磨亮的窄边（宽 ≈ 1 px @512），给"踩踏磨损"的读感
    buff = mrange(d, thr + 0.004, thr + 0.018, 1.0, 0.0)
    slab = mix(buff * 0.07, slab, P["f_hi"])

    out = np.where(keep[..., None], slab, dirt)
    out = mix(b_edge * 0.018, out, P["d_crack"])       # 板缝/土面统一压一点底噪

    # 量交付像素上的"石板 vs 泥缝"明度差
    srgb = _final_srgb(out)
    sm = _final_small(keep.astype(np.float32)[..., None])[..., 0] > 0.5
    lum = luma_srgb(srgb)
    ls = float(lum[sm].mean()) if sm.any() else 0.0
    ld = float(lum[~sm].mean()) if (~sm).any() else 0.0
    return out, {
        # keep 里出现过的胞元身份 = 真的落在画面上的石板
        "slab_count": int(np.unique(own[keep]).size),
        "slab_area_pct": round(float(sm.mean()) * 100, 1),
        "slab_L": round(ls, 4),
        "joint_L": round(ld, 4),
        "slab_joint_dL_pct": round((ls - ld) / max(ld, 1e-9) * 100, 2),
    }


def FLAG_DIRT_KEY(pal):
    """从混合色板里切出 DIRT 那一半（石板与土共用一个 dict，fit 才能一起收敛）。"""
    return {"dark": pal["d_dark"], "base": pal["d_base"],
            "light": pal["d_light"], "crack": pal["d_crack"]}


# ── 收尾：柔化 → 盒式降采样 → sRGB → 8bit ──────────────────────────────────
def _blur3(a):
    """3 tap [0.25 0.5 0.25]，wrap —— 模拟 Cycles 那个 1.5px 滤波，且不破接缝。"""
    o = np.roll(a, 1, axis=0) * 0.25 + a * 0.5 + np.roll(a, -1, axis=0) * 0.25
    return np.roll(o, 1, axis=1) * 0.25 + o * 0.5 + np.roll(o, -1, axis=1) * 0.25


def finalize(lin, legacy=False):
    lin = _blur3(_blur3(lin.astype(np.float32)))
    small = lin.reshape(SIZE, SS, SIZE, SS, 3).mean(axis=(1, 3))
    srgb = np.clip(lin2srgb(small), 0.0, 1.0)
    if legacy:
        # 旧版复刻：±0.5 LSB 随机抖动（tr_tex.downsample 原文），用来量"旧版"的高频能量
        rng = np.random.default_rng(20261029)
        srgb = np.clip(srgb + rng.uniform(-0.5, 0.5, srgb.shape) / 255.0, 0.0, 1.0)
    u8 = np.clip(np.floor(srgb * 255.0 + 0.5), 0, 255).astype(np.uint8)
    return u8


def _final_srgb(lin):
    """finalize 的前半段（不量化）：用来在**交付分辨率**上量色，而不是 1024 中间层。"""
    lin = _blur3(_blur3(lin.astype(np.float32)))
    small = lin.reshape(SIZE, SS, SIZE, SS, lin.shape[-1]).mean(axis=(1, 3))
    return np.clip(lin2srgb(small), 0.0, 1.0)


def _final_small(a):
    """同一套柔化 + 盒式降采样作用在任意通道数的浮点场（蒙版 / 权重）。"""
    a = _blur3(_blur3(a.astype(np.float32)))
    return a.reshape(SIZE, SS, SIZE, SS, a.shape[-1]).mean(axis=(1, 3))


# ── 体检 ────────────────────────────────────────────────────────────────────
def analyze(u8):
    """tr_tex.analyze 同口径 + 本次新增的三条（主色 / HSV / 1px 高频能量）。"""
    px = u8.astype(np.float64) / 255.0
    lum = luma_srgb(px)
    dx = np.abs(np.diff(px, axis=1)).mean()
    dy = np.abs(np.diff(px, axis=0)).mean()
    seam_x = np.abs(px[:, 0] - px[:, -1]).mean()
    seam_y = np.abs(px[0, :] - px[-1, :]).mean()
    inner_x = np.abs(px[:, -1] - px[:, -2]).mean()
    inner_y = np.abs(px[-1, :] - px[-2, :]).mean()

    from numpy.lib.stride_tricks import sliding_window_view
    win = sliding_window_view(lum, (3, 3))
    spread = float(np.percentile(win.max(axis=(2, 3)) - win.min(axis=(2, 3)), 99.5))

    key = (u8[..., 0].astype(np.uint32) << 16) | (u8[..., 1].astype(np.uint32) << 8) | u8[..., 2]
    vals, cnt = np.unique(key, return_counts=True)
    mode = int(vals[cnt.argmax()])
    hex_mode = "#%02X%02X%02X" % (mode >> 16, (mode >> 8) & 0xFF, mode & 0xFF)

    s_mean, h_mean, h05, h95 = hsv_stats(px)

    # 全相位接缝比中位数：对 512 个等价相位各算一次"缝 ÷ 内邻"，取中位数。
    # 这个量对相位平移不变，才是"这张图本身有多无缝"的稳定读数；
    # 单点比值（seam_ratio_x/y）受局部内容影响，方差很大（旧版 1.57 就是这么来的）。
    dx_ = _cyc_profile(px, 1)
    dy_ = _cyc_profile(px, 0)
    all_x = float(np.median(dx_ / np.maximum(np.roll(dx_, 1), 1e-9)))
    all_y = float(np.median(dy_ / np.maximum(np.roll(dy_, 1), 1e-9)))

    # 1px 高频能量：AC 功率谱里 f ≥ 0.35 cyc/px（波长 ≤ 2.9 px）那一圈占多少
    sp = np.abs(np.fft.fft2(lum - lum.mean())) ** 2
    fy = np.fft.fftfreq(lum.shape[0])[:, None]
    fx = np.fft.fftfreq(lum.shape[1])[None, :]
    r = np.sqrt(fx * fx + fy * fy)
    ac = float(sp[r > 1e-9].sum())
    hf = float(sp[r >= 0.35].sum())
    hf2 = float(sp[r >= 0.45].sum())

    return {
        "hex_mode": hex_mode,
        "hex_mode_share": round(float(cnt.max()) / key.size * 100, 2),
        "L_mean": round(float(lum.mean()), 4),
        "L_p01": round(float(np.percentile(lum, 1)), 4),
        "L_p99": round(float(np.percentile(lum, 99)), 4),
        "L_span": round(float(np.percentile(lum, 99) - np.percentile(lum, 1)), 4),
        "S_mean": round(s_mean, 4),
        "H_mean": round(h_mean, 1),
        "H_p05": round(h05, 1),
        "H_p95": round(h95, 1),
        "seam_ratio_x": round(float(seam_x / max(inner_x, 1e-9)), 2),
        "seam_ratio_y": round(float(seam_y / max(inner_y, 1e-9)), 2),
        "seam_ratio_allphase_p50_x": round(all_x, 2),
        "seam_ratio_allphase_p50_y": round(all_y, 2),
        "seam_diff_x": round(float(seam_x), 5),
        "seam_diff_y": round(float(seam_y), 5),
        "adjacent_diff_x": round(float(dx), 5),
        "adjacent_diff_y": round(float(dy), 5),
        "unique_colors": int(len(vals)),
        "local_spread_p995": round(spread, 4),
        "hf_1px_pct": round(hf / max(ac, 1e-9) * 100, 3),
        "hf_1px_pct_strict": round(hf2 / max(ac, 1e-9) * 100, 3),
    }


# ── PNG 落盘（只要 IHDR / sRGB / gAMA / IDAT / IEND） ───────────────────────
def _chunk(typ, data):
    return (struct.pack(">I", len(data)) + typ + data +
            struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF))


def save_png(u8, path):
    """PIL 编码（过滤/压缩交给它），再重写成最小 chunk 集。

    剥 eXIf / oFFs 不是洁癖：部分引擎的 PNG 导入器会把 oFFs（图像偏移）当真，图会错位。
    """
    buf = io.BytesIO()
    Image.fromarray(u8, mode="RGB").save(buf, format="PNG", compress_level=9)
    raw = buf.getvalue()
    i, idat, ihdr = 8, [], None
    while i < len(raw):
        ln = struct.unpack(">I", raw[i:i + 4])[0]
        typ = raw[i + 4:i + 8]
        data = raw[i + 8:i + 8 + ln]
        if typ == b"IHDR":
            ihdr = data
        elif typ == b"IDAT":
            idat.append(data)
        i += 12 + ln
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += _chunk(b"IHDR", ihdr)
    out += _chunk(b"sRGB", b"\x00")                 # perceptual
    out += _chunk(b"gAMA", struct.pack(">I", 45455))
    for d in idat:
        out += _chunk(b"IDAT", d)
    out += _chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(bytes(out))
    return path


def png_info(path):
    raw = open(path, "rb").read()
    i, chunks = 8, []
    head = {}
    while i < len(raw):
        ln = struct.unpack(">I", raw[i:i + 4])[0]
        typ = raw[i + 4:i + 8].decode("latin-1")
        chunks.append([typ, ln])
        if typ == "IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", raw[i + 8:i + 18])
            head = {"w": w, "h": h, "bit_depth": depth, "color_type": ctype}
        i += 12 + ln
    return {"bytes": len(raw), "chunks": [c[0] for c in chunks], **head}


# ── 拼图（2×2 平铺目测） ────────────────────────────────────────────────────
def build_sheet(items, path):
    """每张底材自铺 2×2（1024²），并排 + 标题条 —— 5 秒目测接缝用。"""
    panel = 2 * SIZE
    band = 56
    gap = 12
    W = len(items) * panel + (len(items) - 1) * gap
    H = panel + band
    canvas = Image.new("RGB", (W, H), (26, 26, 26))
    try:
        font = ImageFont.load_default(size=38)
    except Exception:
        font = ImageFont.load_default()
    draw = ImageDraw.Draw(canvas)
    x = 0
    for name, u8 in items:
        im = Image.fromarray(np.tile(u8, (2, 2, 1)), mode="RGB")
        canvas.paste(im, (x, band))
        draw.text((x + 14, 8), name, fill=(214, 208, 190), font=font)
        x += panel + gap
    canvas.save(path, format="PNG", compress_level=9)
    return path


# ── 相位选择 ────────────────────────────────────────────────────────────────
def _cyc_profile(a, axis):
    """D[k] = |线 k − 线 k−1| 的均值（循环坐标，D[0] 就是当前那条缝）。

    先升到 int16/float：uint8 相减会回绕（100-120 变成 236），算出来的"差"是垃圾。
    """
    f = a.astype(np.int16) if a.dtype == np.uint8 else a
    prev = np.roll(f, 1, axis=axis)
    keep = tuple(i for i in range(f.ndim) if i != axis)
    return np.abs(f - prev).mean(axis=keep)


def phase_pick(a):
    """在 512 个等价相位里选"缝落在最不起眼处"的那个。

    三张图都是周期函数采样，任意整数平移还是同一张无缝图 —— 相位没有对错。
    但**缝正好压在一条裂缝上**时，平铺会每 512 px 出现一条深线，读成网格；
    所以取"缝处相邻差 ≈ 内部相邻差"的相位。判据本身没改，只是挪了原点。
    下限卡在 p25，免得挑到"两边都过于平"的退化位置。
    """
    out = a
    for axis in (0, 1):
        D = _cyc_profile(out, axis)
        lo_, hi_ = np.percentile(D, [25, 75])
        best, bk = 1e9, 0
        for k in range(D.size):
            inner = D[(k - 1) % D.size]
            # 两条边都要落在"典型内容"区间里：既不压在裂缝/草叶上，也不挑一块异常平的地方
            if not (lo_ <= D[k] <= hi_ and lo_ <= inner <= hi_):
                continue
            r = D[k] / inner
            if abs(r - 1.0) < best:
                best, bk = abs(r - 1.0), k
        out = np.roll(out, -bk, axis=axis)
    return out


# ── 配色拟合：把平均 L / S 顶进验收带 ──────────────────────────────────────
def adjust_palette(pal, kL, kS):
    out = {}
    for k, v in pal.items():
        c = hex_lin(v) * kL
        y = float(c[0] * 0.2126 + c[1] * 0.7152 + c[2] * 0.0722)
        c = c * (1 - kS) + y * kS
        out[k] = "#%02X%02X%02X" % tuple(
            int(round(x * 255)) for x in np.clip(lin2srgb(c), 0, 1))
    return out


def render(kind, pal, legacy=False):
    meta = {}
    if kind == "grass":
        lin = build_grass(pal, legacy)
    elif kind == "dirt":
        lin = build_dirt(pal, fine=False, legacy=legacy)
    elif kind == "cracked":
        lin = build_dirt(pal, fine=True, legacy=legacy)
    elif kind == "rock":
        lin = build_rock(pal)
    elif kind == "flagstone":
        lin, meta = build_flagstone(pal)
    else:
        raise ValueError(kind)
    u8 = finalize(lin, legacy)
    # 旧版基线不挪相位：它要复现的是"当年那张图"，相位本来就是运气的一部分
    return (u8 if legacy else phase_pick(u8)), meta


def inside(band, v):
    return band[0] <= v <= band[1]


def solve(kind, pal, band_L, band_S, band_H=None, iters=16, need=0.40, verbose=True):
    """闭环比对：渲染 → 量 → 修 kL/kS → 再渲染。

    比第 1 轮那版多加三条：
      · 步长带阻尼（L 用 0.85 次幂，S 用 0.75 系数）—— 0.45~0.47 这种 0.02 宽的
        带子上一轮那种 2.2 次幂会来回跳；
      · **不满足于"刚踩线"**：进了带子还要走到离带心 40% 以内才收工。8bit 量化
        边界上踩着下限交付，换个浏览器/换次解码就可能掉出去；
      · 记最好的一次。带状指标偶尔一次落不进（量化台阶），
        不能把整轮跑废，也不该把不着边的结果当交付。
    """
    kL, kS = 1.0, 0.0
    cL = sum(band_L) / 2.0
    cS = sum(band_S) / 2.0
    hL = (band_L[1] - band_L[0]) / 2.0
    hS = (band_S[1] - band_S[0]) / 2.0
    best_score, best = 1e9, None
    for it in range(iters):
        tuned = adjust_palette(pal, kL, kS)
        u8, meta = render(kind, tuned)
        m = analyze(u8)
        L, S, H = m["L_mean"], m["S_mean"], m["H_mean"]
        okH = True if band_H is None else inside(band_H, H)
        okL = abs(L - cL) <= need * hL
        okS = abs(S - cS) <= need * hS
        score = (abs(L - cL) / max(cL, 1e-6) + abs(S - cS) / max(cS, 1e-6)
                 + (0.0 if okH else 0.02))
        if verbose:
            print("  [fit %-9s it%-2d] L=%.4f S=%.4f H=%5.1f  %s%s%s  kL=%.4f kS=%+.3f"
                  % (kind, it, L, S, H, "" if okL else " L.", "" if okS else " S.",
                     "" if okH else " H!", kL, kS), flush=True)
        if score < best_score:
            best_score, best = score, (tuned, u8, m, meta)
        if okL and okS and okH:
            return tuned, u8, m, meta
        if not okL:
            kL *= (cL / max(L, 1e-6)) ** 0.85
        if not okS:
            kS = float(np.clip(kS + (S - cS) * 0.75, -0.40, 0.80))
    if verbose:
        print("  [fit %-9s] 未完全落入带内，取最接近的一次" % kind, flush=True)
    return best


# ── 主流程 ──────────────────────────────────────────────────────────────────
# (文件名, 种类, 起始配色, 明度带, 饱和度带, 色相带, 是否冻结=只测不写)
SPEC = [
    ("dirt_base.png",      "dirt",      DIRT_TUNED,      (0.38, 0.41), (0.33, 0.37), None,        True),
    ("dirt_cracked.png",   "cracked",   DIRT_FINE_TUNED, (0.33, 0.36), (0.36, 0.40), None,        True),
    ("grass_muted.png",    "grass",     GRASS_V3,        (0.45, 0.47), (0.34, 0.37), (78.0, 86.0), False),
    ("rock_ground.png",    "rock",      ROCK_G,          (0.36, 0.42), (0.10, 0.18), (28.0, 42.0), False),
    ("road_flagstone.png", "flagstone", FLAG_MIX,        (0.40, 0.45), (0.18, 0.26), (28.0, 42.0), False),
]
LEGACY = [("dirt_base", "dirt", DIRT_TUNED), ("dirt_cracked", "cracked", DIRT_FINE_TUNED),
          ("grass_muted", "grass", GRASS_OLD)]


def read_u8(path):
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)


def main(probe=False, only=None):
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.gettempdir()

    report = {"_meta": {
        "generator": "源码/贴图/gen_albedo.py（tr_tex.py 的 numpy 端口，第 2 轮）",
        "size": [SIZE, SIZE], "tile_m": TILE_M, "supersample": SS,
        "dither": "removed",
        "out_dir": OUT,
        "temp_dir": tmp,
        "phase": "新图在 512 个等价相位里取'缝处相邻差 ≈ 内部相邻差'的那个"
                 "（避免裂缝正好压在瓦片边上，平铺会读成 512 px 网格）；旧版基线不挪相位",
        "frozen": "dirt_base / dirt_cracked 是第 1 轮交付件，本轮只复测不重写",
        "metrics": {
            "L_mean": "sRGB 编码值上的 Rec.709 加权均值（tr_tex.analyze 口径）",
            "S_mean": "HSV 饱和度均值（V=max(R,G,B)）",
            "H_mean": "HSV 色相均值（S>0.05 的像素）",
            "seam_ratio": "跨缝差 ÷ 缝内侧紧邻差，1.0 = 接得上",
            "hf_1px_pct": "AC 功率谱中 f≥0.35 cyc/px（波长≤2.9 px）占比 %%",
        }}}

    rows, imgs = [], []

    # ---------- 旧版基线（只对草有参考意义：本轮返修的就是它） ----------
    legacy = {}
    if not probe:
        print("[旧版基线] 旧配色 + 旧草簇单格评估 + ±0.5LSB 抖动（只做对照，不落盘）")
        for name, kind, pal in LEGACY:
            u8, _m = render(kind, pal, legacy=True)
            legacy[name] = analyze(u8)
            print("  %-13s L=%.4f S=%.4f H=%5.1f seam=%.2f/%.2f hf=%.2f%%"
                  % (name, legacy[name]["L_mean"], legacy[name]["S_mean"],
                     legacy[name]["H_mean"], legacy[name]["seam_ratio_x"],
                     legacy[name]["seam_ratio_y"], legacy[name]["hf_1px_pct"]))
        report["_legacy"] = legacy

    # ---------- 5 张正式底材 ----------
    print("[交付] 5 张 512² 无缝底材 → %s" % OUT)
    for fn, kind, pal, band_L, band_S, band_H, frozen in SPEC:
        short = fn[:-4]
        if only and short not in only:
            continue
        path = os.path.join(OUT, fn)
        if frozen:
            # 冻结件：不重渲，直接量磁盘上那张
            if not os.path.exists(path):
                raise SystemExit("缺 %s —— 冻结件必须先在 纹理/ 里" % path)
            u8 = read_u8(path)
            m = analyze(u8)
            m["palette"] = pal
            m["frozen"] = True
            print("  %-19s L=%.4f S=%.4f H=%5.1f seam=%.2f/%.2f hf=%.2f%%  [冻结·复测 %s]"
                  % (fn, m["L_mean"], m["S_mean"], m["H_mean"],
                     m["seam_ratio_x"], m["seam_ratio_y"], m["hf_1px_pct"],
                     "PASS" if (inside(band_L, m["L_mean"])
                                and inside(band_S, m["S_mean"])) else "FAIL"))
        else:
            print("  -- %s" % fn)
            tuned, u8, m, meta = solve(kind, pal, band_L, band_S, band_H)
            m["palette"] = tuned
            m["frozen"] = False
            if meta:
                m.update(meta)
            m["seam_ok"] = (m["seam_ratio_x"] <= 1.10 and m["seam_ratio_y"] <= 1.10
                            and m["seam_ratio_allphase_p50_x"] <= 1.10
                            and m["seam_ratio_allphase_p50_y"] <= 1.10)
            if not probe:
                save_png(u8, path)
                m["png"] = png_info(path)
            print("  %-19s L=%.4f S=%.4f H=%5.1f seam=%.2f/%.2f(all%.2f/%.2f) hf=%.2f%%  主色 %s%s"
                  % (fn, m["L_mean"], m["S_mean"], m["H_mean"],
                     m["seam_ratio_x"], m["seam_ratio_y"],
                     m["seam_ratio_allphase_p50_x"], m["seam_ratio_allphase_p50_y"],
                     m["hf_1px_pct"], m["hex_mode"],
                     ("  石板 %d 块 / 覆盖 %.1f%% / 板-缝 ΔL %+.1f%%"
                      % (m.get("slab_count", 0), m.get("slab_area_pct", 0),
                         m.get("slab_joint_dL_pct", 0))) if "slab_count" in m else ""))
        m["file"] = fn
        m["hex"] = m["hex_mode"]
        rows.append(m)
        imgs.append((short, u8))

    report["_new"] = {r["file"]: r for r in rows}

    # ---------- 汇总表 ----------
    head = ("文件", "主色", "L", "S", "H°", "缝比X", "缝比Y", "1px高频", "色块数", "体积KB")
    print("\n" + " | ".join(head))
    print("-" * 118)
    for r in rows:
        print(" | ".join([
            r["file"], r["hex_mode"], "%.4f" % r["L_mean"], "%.3f" % r["S_mean"],
            "%.1f" % r["H_mean"], "%.2f" % r["seam_ratio_x"], "%.2f" % r["seam_ratio_y"],
            "%.2f%%" % r["hf_1px_pct"], str(r["unique_colors"]),
            "%.1f" % (r.get("png", {}).get("bytes", 0) / 1024.0) if r.get("png") else "-",
        ]))

    # ---------- 临时产物只进 %TEMP% ----------
    if not probe and imgs:
        sheet = os.path.join(tmp, "tex_check_5.png")
        build_sheet(imgs, sheet)
        report["_sheet"] = {"path": sheet, "bytes": os.path.getsize(sheet)}
        rp = os.path.join(tmp, "tex_check_5.json")
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print("\n[临时] 2×2 平铺校验图 → %s" % sheet)
        print("[临时] 指标报告         → %s" % rp)

    print("[用时] %.1f s" % (time.time() - t0))
    return report


if __name__ == "__main__":
    argv = sys.argv[1:]
    only = None
    for i, a in enumerate(argv):
        if a == "--only" and i + 1 < len(argv):
            only = {s.strip() for s in argv[i + 1].split(",") if s.strip()}
    main(probe="--probe" in argv, only=only)
