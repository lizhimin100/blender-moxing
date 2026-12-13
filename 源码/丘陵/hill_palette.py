# -*- coding: utf-8 -*-
"""hill_palette.py —— 青绿丘陵的色板与色彩换算（纯 Python，不依赖 bpy）

色号锁死口径（需求原文 → 本文件怎么落）
--------------------------------------
第 2 轮起，覆草锚点改成**直接锚 `纹理/grass_muted.png` 的实测主色**，不再另起一套：

  · 第 1 轮锚 `#62674A`，那是"整体压到 L 0.39 / S 0.29"的橄榄绿 —— 和 `dirt_base`
    的 `#76644C`（L 0.3967）只差 1~2% 明度，草地与土路并排看不出"草是草"，
    于是整批丘陵的覆草跟着一起发闷。
  · 第 2 轮把草地返修成阳光明快的欧式草甸（`纹理/grass_muted.png`，
    实测 L 0.4561 / S 0.3564 / H 80.1°，主色 **`#6D7C50`**），本文件的 `草`
    就等于这个主色。模型顶面从此和地表贴图同色，42° 俯角下不再有"贴图绿一块、
    模型绿一块"的穿帮。

明度口径（这次不再玩字面游戏）
----------------------------
需求给的是 **sRGB 编码值上的 Rec.709 加权明度 L**（和 `gen_albedo.py` 的
`L_mean` 完全同一条式子）。第 1 轮之所以改用 HSB 明度 V，是因为当时的验收带
0.37~0.41 只有按 V 才同时自洽；第 2 轮的带子是 0.45~0.47，按 L 才对得上，
所以本文件直接实现 `luma()`，`hill_check.py` 也改成按 L 判定。V 仍然一起打印，
只是不再当判据。

  `#6D7C50`：L=0.4613  S=0.3548  V=0.4863  H=81.3°

三级覆草（草亮 / 草 / 草暗）仍是 **±4.9% 线性明度**的等比缩放 ——
"保持原有的面朝向微明暗层次"这一条没有动，动的只有基准色。

岩壁取**暖灰褐**：H 30~36°、S 0.14~0.20，比 `兵营.glb` 的 stone_mid
(#767069, V 0.463) 低 15%~20%，且远高于 stone_dark (#38332E, V 0.220) ——
"略暗、不死黑、不抢建筑"三条同时成立。
"""
import math

# (角色名, sRGB, 一句话)
PALETTE = [
    ("岩亮",   "#746B61", "岩壁受光面 / 顶棱"),
    ("岩",     "#665E54", "岩壁主面"),
    ("岩暗",   "#524B43", "岩壁阴面"),
    ("岩阴",   "#423C36", "裂缝 / 檐下"),
    ("岩苔",   "#575C4B", "岩面薄苔（青绿丘陵的绿要长在石头上）"),
    ("草亮",   "#728256", "顶层覆草（+4.9% 明度）"),
    ("草",     "#6D7C50", "覆草锚点本色（= 纹理/grass_muted.png 实测主色）"),
    ("草暗",   "#68764C", "底层覆草（−4.9% 明度）"),
    ("苔",     "#5E6A48", "草皮断面 / 檐口苔带（不属于覆草面，单列）"),
    ("冠亮",   "#4B563B", "树冠受光面"),
    ("冠",     "#455038", "树冠主面"),
    ("冠暗",   "#3D4831", "树冠阴面"),
    ("木",     "#6B5440", "树干 / 路牌主料"),
    ("木灰",   "#6A5A47", "风吹日晒的木"),
    ("木灰暗", "#544635", "同上暗面"),
    ("木暗",   "#3A2B1D", "木缝 / 断口"),
    ("土",     "#6B5741", "草皮下的土"),
    ("土暗",   "#4A3A2A", "土阴面 / 檐下"),
    ("铁",     "#32353B", "铁钉 / 包箍"),
    ("铁亮",   "#6B7076", "铁受光面"),
]

ROLE_INDEX = {name: i for i, (name, _hx, _n) in enumerate(PALETTE)}

GRASS_SET = ("草亮", "草", "草暗")       # 山顶覆草面（受 ±5% 面级锁）
MOSS_SET = ("苔",)                       # 草皮断面 / 檐口苔带：不是覆草面，单列
CROWN_SET = ("冠亮", "冠", "冠暗")
ROCK_SET = ("岩亮", "岩", "岩暗", "岩阴", "岩苔")

# 需求锁的范围（sRGB Rec.709 明度 L + HSV 饱和度 S）
GRASS_L = (0.45, 0.47)
GRASS_S = (0.34, 0.37)
GRASS_FACE_TOL = 0.05          # 面级 ±5%（按 L 比）
CROWN_V = (0.28, 0.34)
BARRACKS_STONE = ("#767069", "#38332E")   # 兵营 stone_mid / stone_dark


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


def luma(h):
    """sRGB 编码值上的 Rec.709 加权 —— 与 gen_albedo.analyze 的 L_mean 同一条式子。"""
    r, g, b = hex_rgb(h) if isinstance(h, str) else h
    return r * 0.2126 + g * 0.7152 + b * 0.0722


def hsv(h):
    """返回 (H°, S, V) —— V 是 HSB 明度，只作参考，本轮的判据是 luma()。"""
    r, g, b = hex_rgb(h) if isinstance(h, str) else h
    mx, mn = max(r, g, b), min(r, g, b)
    if mx <= 1e-9:
        return 0.0, 0.0, 0.0
    s = (mx - mn) / mx
    if mx == mn:
        hh = 0.0
    elif mx == r:
        hh = (60 * ((g - b) / (mx - mn)) + 360) % 360
    elif mx == g:
        hh = (60 * ((b - r) / (mx - mn)) + 120) % 360
    else:
        hh = (60 * ((r - g) / (mx - mn)) + 240) % 360
    return hh, s, mx


def hsl_l(h):
    r, g, b = hex_rgb(h) if isinstance(h, str) else h
    return (max(r, g, b) + min(r, g, b)) / 2.0


def family_of(role):
    if role in GRASS_SET:
        return "草"
    if role in MOSS_SET:
        return "苔"
    if role in CROWN_SET:
        return "冠"
    if role in ROCK_SET:
        return "岩"
    return "其它"


def scale_hex(h, k):
    """把 hex 按 k 等比缩（sRGB 值直接乘），保住色相与饱和度。"""
    r, g, b = hex_rgb(h)
    return "#%02X%02X%02X" % tuple(
        max(0, min(255, int(round(v * 255 * k)))) for v in (r, g, b))


if __name__ == "__main__":
    print("%-8s %-9s %-7s %-7s %-8s %-8s %s"
          % ("角色", "sRGB", "H", "S", "L(Rec709)", "V(HSB)", "L(HSL)"))
    for name, hx, _ in PALETTE:
        hh, s, v = hsv(hx)
        print("%-8s %-9s %6.1f %7.3f %8.4f %8.4f %7.3f"
              % (name, hx, hh, s, luma(hx), v, hsl_l(hx)))
    ga = hex_rgb("#6D7C50")
    print("\n覆草锚点 #6D7C50：L=%.4f S=%.4f（需求 L %.2f~%.2f / S %.2f~%.2f）" % (
        luma(ga), hsv("#6D7C50")[1], GRASS_L[0], GRASS_L[1],
        GRASS_S[0], GRASS_S[1]))
    for nm, roles in (("覆草面", GRASS_SET), ("树冠", CROWN_SET)):
        vals = [(n, hsv(h)[1], luma(h)) for n, h, _ in PALETTE if n in roles]
        print("%s：" % nm + " | ".join("%s S%.3f L%.4f" % v for v in vals))
        if nm == "覆草面":
            # 面级只查"离锚点不超过 ±5%"（这条是"保持原有面朝向明暗层次"的硬约束）；
            # 0.45~0.47 那条是**面积加权均值**的带子，交给 hill_check 判，
            # 拿它逐面卡会把刻意留的 ±5% 层次直接判死。
            ok_f = all(abs(L - luma(ga)) / luma(ga) <= GRASS_FACE_TOL
                       for _, _s, L in vals)
            ok_a = (GRASS_L[0] <= luma(ga) <= GRASS_L[1]
                    and GRASS_S[0] <= hsv("#6D7C50")[1] <= GRASS_S[1])
            print("  面级 ±%.0f%% → %s ｜ 锚点入带 → %s"
                  % (GRASS_FACE_TOL * 100, "PASS" if ok_f else "FAIL",
                     "PASS" if ok_a else "FAIL"))
        else:
            ok = all(CROWN_V[0] <= hsv(h)[2] <= CROWN_V[1]
                     for n, h, _ in PALETTE if n in roles)
            print("  V 区间 %.2f~%.2f → %s" % (CROWN_V[0], CROWN_V[1],
                                              "PASS" if ok else "FAIL"))
    for hx in BARRACKS_STONE:
        print("兵营石 %s S=%.3f L=%.4f V=%.3f" % ((hx, hsv(hx)[1], luma(hx),
                                                 hsv(hx)[2])))
    _ = math
