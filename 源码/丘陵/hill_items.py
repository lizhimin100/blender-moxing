# -*- coding: utf-8 -*-
"""hill_items.py —— 青绿丘陵 8 件地形套件的造型（单位：米，1 unit = 1 m）

排信息只按 42° 战斗俯角来：
    剪影（第一眼：2~3 层退台 / 直立的树 / 歪的牌子）
    → 明度三级（第二眼：岩亮 / 岩 / 岩暗，草亮 / 草 / 草暗）
    → 碎件（第三眼：崩积、层理、裂缝、苔块，全部压到 0.15 m 以下）

正面一律 +Y。崖与石的地面基准线 0、底裙斜切到 -0.30（finish 精确锁死）；
树 / 灌 / 碑的 min_z 锁 0.00。全件静态、单槽"主体"、Flat Shading。
"""
import math
import random

from mathutils import Matrix, Vector

from hill_kit import (LIP_H, LIP_OUT, Z_SKIRT, Plan, bough, cbox, crown_points,
                      frustum, hull, jagged_cone, massif, ngon, plate,
                      pyramid, ring_solid, rock_points, stick, _rock_role)

R = math.radians


# ================================================================ 明度分档

def _crown_role(shift=0, base=None):
    order = ["冠暗", "冠", "冠亮"]
    i0 = order.index(base) if base else 1

    def f(nrm, cen):
        L = math.sqrt(nrm[0] ** 2 + nrm[1] ** 2 + nrm[2] ** 2) or 1.0
        nz = nrm[2] / L
        i = i0
        if nz > 0.30:
            i += 1
        elif nz < -0.35:
            i -= 1
        return order[max(0, min(2, i))]
    return f


def _wood_role(nrm, cen):
    L = math.sqrt(nrm[0] ** 2 + nrm[1] ** 2 + nrm[2] ** 2) or 1.0
    nz = nrm[2] / L
    if nz > 0.55:
        return "木灰"
    if nz > -0.20:
        return "木"
    return "木灰暗"


def _blade(K, x, y, az, tilt, h, role, w=0.11):
    """一片草叶：梯形单面（材质双面，不需要厚度）。"""
    d = Vector((math.sin(tilt) * math.sin(az), math.sin(tilt) * math.cos(az),
                math.cos(tilt)))
    side = Vector((math.cos(az), -math.sin(az), 0.0))
    base = Vector((x, y, 0.0))
    tip = base + d * h
    p = [base - side * (w * 0.5), base + side * (w * 0.5),
         tip + side * (w * 0.16), tip - side * (w * 0.16)]
    K.add_multi([tuple(v) for v in p], [(0, 1, 2, 3)], role, tag="草叶")


def _rock_at(K, x, y, w, d, h, rz, lean, seed, tag="巨石", role=None, n_mid=6):
    vs, fs = hull(rock_points(w, d, h, seed, sharp=0.30, n_mid=n_mid))
    M = (Matrix.Translation((x, y, Z_SKIRT))
         @ Matrix.Rotation(R(rz), 4, 'Z')
         @ Matrix.Rotation(R(lean), 4, 'Y'))
    K.solid(vs, fs, role or _rock_role, M, tag=tag)


# ================================================================ 1 大崖壁

def build_cliff_large(K):
    """主山谷背景墙：17.7 × 8.7 × 7.9 m、3 层退台、四面完整、剪影不对称。

    三层台面高度 2.10 / 4.35 / 5.80，台面宽 1.15 / 0.95 / 0.85 ——
    在 42° 下正好是"三级等高线"：每一级都给出一条 0.18 m 的草皮挑檐，
    往下落 0.45 m 的影子。上两层整体朝 −Y 后退 0.62 / 1.18 m，
    于是正面是能站的宽台地、背面是一刀切下去的崖 —— 转 180° 就是另一座山。
    台面倾斜 1.15 / 0.95 / 0.72 m（岩层整体往 −X/−Y 倒），
    所以等高线不是水平的，剪影左右不等高。
    """
    P = Plan(11, 7.62, 4.10, seed=1101, amp=0.165,
             spur=[(52, 0.15, 46), (208, 0.07, 32)])
    plateaus = [
        dict(s=1.000, z=2.10, band=1.15, tilt=(1.15, R(196)), off=(0.00, 0.00)),
        dict(s=0.780, z=4.35, band=0.95, tilt=(0.95, R(166)), off=(0.28, -0.62)),
        dict(s=0.580, z=5.80, band=0.85, tilt=(0.72, R(148)), off=(0.48, -1.18)),
    ]
    massif(K, P, plateaus, base_flare=1.035, flare=(0.40, 1.015),
           grass=("草暗", "草", "草亮"), lip_out=(0.185, 0.180, 0.175),
           talus=8, strata=16, cracks=5, tufts=8, shelves=6, crest=4, seed=1101)
    return K


# ================================================================ 2 侧翼坡

def build_cliff_medium(K):
    """侧翼山坡 / 收口：把大崖壁顺到平地。

    三层台面 1.45 / 2.85 / 3.66，越往上越往 −X 退 —— 一侧是三级台阶、
    另一侧是连成一片的斜坡，因此它能横着接在崖壁旁边，也能单独当小丘。
    """
    P = Plan(11, 3.95, 3.05, seed=2202, amp=0.105, spur=[(122, 0.09, 40)])
    plateaus = [
        dict(s=1.000, z=1.45, band=0.95, tilt=(0.34, R(24)), off=(0.00, 0.00)),
        dict(s=0.740, z=2.85, band=0.85, tilt=(0.42, R(46)), off=(-0.42, 0.26)),
        dict(s=0.480, z=3.66, band=0.72, tilt=(0.36, R(68)), off=(-0.86, 0.52)),
    ]
    massif(K, P, plateaus, base_flare=1.035, flare=(0.38, 1.02),
           grass=("草暗", "草", "草亮"), lip_out=(0.180, 0.175, 0.170),
           talus=5, strata=11, cracks=3, tufts=5, shelves=4, crest=2, seed=2202)
    return K


# ================================================================ 3 巨石 A

def build_rock_a(K):
    """边缘巨石 A：3 块错落的高耸硬切多面体（2.34 / 1.86 / 1.56 m）。

    凸包点集 = 8 个抖过的箱角 + 8 个顶到轮廓外的中点，所以每块只有 18~22 个大平面，
    俯视下是"被劈过三刀"的块，不是鹅卵石。
    """
    specs = [
        (-1.38, -0.32, 1.34, 1.12, 2.34, 12, 5),
        (0.34, 0.30, 1.02, 0.92, 1.86, -24, 8),
        (1.58, -0.10, 0.82, 0.76, 1.56, 36, -9),
    ]
    for i, (x, y, w, d, h, rz, lean) in enumerate(specs):
        _rock_at(K, x, y, w, d, h, rz, lean, 3301 + i, n_mid=8)
    for i, (x, y, s) in enumerate(((-1.55, 0.55, 0.36), (1.42, 0.62, 0.30))):
        _rock_at(K, x, y, s, s * 0.85, s * 0.7, 15 + i * 31, 0, 3390 + i,
                 tag="碎石")
    return K


# ================================================================ 4 巨石 B

def build_rock_b(K):
    """边缘巨石 B：扁平层叠的硬切岩石台地小块（4 层，最高 1.54 m）。

    每层是一块"上口比下口窄 10%"的七边形台，层间转 33° 并错位 0.1~0.2 m ——
    读的是"沉积岩被切成台"，不是"几块石头堆一起"。
    """
    layers = [
        (0.00, 0.00, 2.55, 2.10, Z_SKIRT, 0.58, 0.00),
        (0.16, 0.10, 2.08, 1.72, 0.20, 0.46, 0.05),
        (-0.10, 0.20, 1.62, 1.30, 0.62, 0.40, 0.04),
        (0.06, 0.26, 1.14, 0.94, 0.92, 0.28, 0.03),
    ]
    rnd = random.Random(4400)
    for i, (cx, cy, rx, ry, z0, h, tl) in enumerate(layers):
        n = 7
        phase = R(11 + i * 33)
        bot, top = [], []
        for k in range(n):
            a = phase + 2 * math.pi * k / n
            rr = 1.0 + rnd.uniform(-0.07, 0.07)
            bot.append((cx + rx * rr * math.cos(a), cy + ry * rr * math.sin(a), z0))
            top.append((cx + rx * 0.90 * rr * math.cos(a),
                        cy + ry * 0.90 * rr * math.sin(a),
                        z0 + h + tl * math.cos(a - phase * 1.7)))
        vs, fs = ring_solid([bot, top])
        K.solid(vs, fs, _rock_role, tag="岩台")
        # 顶面两片薄苔
        if i >= 1:
            for m in range(2):
                mx = cx + rnd.uniform(-0.45, 0.45) * rx * 0.6
                my = cy + rnd.uniform(-0.45, 0.45) * ry * 0.6
                K.solid(*cbox(0.46 - m * 0.12, 0.34 - m * 0.08, 0.05, 0.0),
                        roles="草" if m == 0 else "草暗",
                        M=(Matrix.Translation((mx, my, z0 + h + 0.02))
                           @ Matrix.Rotation(R(rnd.uniform(-30, 30)), 4, 'Z')),
                        tag="苔块")
    for i, (x, y, s) in enumerate(((-1.55, 0.32, 0.36), (1.42, -0.12, 0.32),
                                   (0.42, -1.38, 0.28))):
        _rock_at(K, x, y, s, s * 0.86, s * 0.62, 21 + i * 47, 0, 4490 + i,
                 tag="碎石")
    return K


# ================================================================ 5 松树

def build_pine(K):
    """标志松树：5.34 m，粗硬树干 + 3 层错落切面块状树冠。

    树冠每层都是"下沿锯齿、上沿收口、顶上一尖"的八边块，三层错位 0.06 m、
    转 23°/41°。层与层之间是 0.50~0.72 m 的收口 —— 42° 下每层都留下一道
    自己的亮棱和影子，才读得出"一层一层"，糊在一起就变成一根绿柱子。
    """
    # 根盘 + 4 根板根
    vs, fs = frustum(0.70, 0.70, 0.40, 0.40, 0.30)
    K.solid(vs, fs, "木", Matrix.Translation((0.0, 0.0, 0.15)), tag="根盘")
    for i in range(4):
        bough(K, (0.0, 0.0, 0.30), R(24 + i * 90), 0.52, 0.36, 0.34, "木暗",
              tag="板根")
    # 树干：两段，第二段微微回弯（不是一根笔杆）
    stick(K, (0.0, 0.0, 0.06), (0.10, 0.06, 2.10), 0.27, 0.19, 6, "木", tag="干")
    stick(K, (0.10, 0.06, 2.02), (-0.05, 0.02, 3.10), 0.19, 0.13, 6, "木暗",
          tag="干")

    tiers = [
        (1.45, 1.95, 2.72, 1.20, 0.50, 0.00, 0.00, 0.0),
        (2.60, 1.60, 3.78, 0.96, 0.42, 0.06, 0.05, 23.0),
        (3.64, 1.24, 4.58, 0.68, 0.72, -0.04, 0.03, 41.0),
    ]
    for i, (z0, r0, z1, r1, adz, dx, dy, rot) in enumerate(tiers):
        vs, fs = jagged_cone(8, r0, r1, z0, z1, R(rot), 5500 + i, apex_dz=adz,
                             jitter_r=0.12, jitter_z=0.13, apex=(dx, dy))
        K.solid(vs, fs, _crown_role(0 if i == 0 else (1 if i == 1 else 0)),
                tag="树冠")
    # 破剪影的横枝：贴着最下两层往外扎
    for i in range(5):
        a = R(-64 + i * 72)
        bough(K, (math.cos(a) * 0.32, math.sin(a) * 0.32, 1.72 + (i % 2) * 0.12),
              a, 0.92, 0.44, 0.36, "冠暗", tag="枝")
    for i in range(4):
        a = R(-40 + i * 90)
        bough(K, (math.cos(a) * 0.24, math.sin(a) * 0.24, 2.86),
              a, 0.66, 0.36, 0.30, "冠暗", tag="枝")
    return K


# ================================================================ 6 阔叶树

def build_broadleaf(K):
    """标志阔叶树：4.53 m，微弯硬切树干 + 4 块拼合的多面体圆冠。

    冠不是一整团：主冠 2.95 m 居中最重，左下 / 右中各挂一块 0.9~1.1 的小冠，
    顶上再压一块 0.72 的收头 —— 四块之间有 0.3 m 以上的高低差，42° 下是四团
    不同明度的多面体，不是一颗球。
    """
    stick(K, (0.0, 0.0, 0.04), (0.16, 0.10, 1.62), 0.31, 0.21, 6, "木", tag="干")
    stick(K, (0.14, 0.09, 1.50), (0.02, 0.24, 2.62), 0.21, 0.14, 6, "木暗",
          tag="干")
    stick(K, (0.10, 0.16, 1.75), (-0.52, -0.10, 2.42), 0.13, 0.08, 5, "木暗",
          tag="枝")
    stick(K, (0.08, 0.18, 1.90), (0.62, 0.22, 2.48), 0.12, 0.07, 5, "木暗",
          tag="枝")
    # 基部两根露根的横枝
    for i in range(3):
        bough(K, (0.0, 0.0, 0.26), R(30 + i * 112), 0.44, 0.30, 0.26, "木灰暗",
              tag="板根")

    blobs = [
        (0.08, 0.16, 2.95, 1.52, 1.38, 1.14, 6601, 0),
        (-0.74, -0.14, 2.42, 1.10, 1.02, 0.92, 6602, -1),
        (0.84, 0.22, 2.50, 1.06, 0.98, 0.88, 6603, 1),
        (0.02, 0.10, 3.80, 0.98, 0.92, 0.72, 6604, 1),
    ]
    for (x, y, z, rx, ry, rz, seed, sh) in blobs:
        vs, fs = hull(crown_points(rx, ry, rz, seed))
        K.solid(vs, fs, _crown_role(sh), Matrix.Translation((x, y, z)), tag="树冠")
    return K


# ================================================================ 7 矮灌木

def build_bush(K):
    """下沿矮灌木：**最高 0.76 m**，硬切灌木丛 + 小石子。

    近景下沿只成立两件事：剪影是"碎"的、明度比地面深一档。
    所以三块 0.26~0.40 的多面体冠全歪着放，配两块小石子和三片草叶，
    俯视下只占十几个像素，绝不遮挡战斗。
    """
    blobs = [
        (0.00, 0.00, 0.30, 0.50, 0.46, 0.39, 7701, 0),
        (-0.42, 0.10, 0.22, 0.37, 0.33, 0.29, 7702, -1),
        (0.38, -0.10, 0.23, 0.39, 0.35, 0.30, 7703, 1),
        (0.06, 0.34, 0.18, 0.32, 0.29, 0.25, 7704, 0),
    ]
    for (x, y, z, rx, ry, rz, seed, sh) in blobs:
        vs, fs = hull(crown_points(rx, ry, rz, seed, n=9, jitter=0.20))
        K.solid(vs, fs, _crown_role(sh, base="冠" if sh == 0 else None),
                Matrix.Translation((x, y, z)), tag="灌木")
    for i, (x, y, w) in enumerate(((0.52, 0.22, 0.22), (-0.34, 0.38, 0.18),
                                   (0.18, -0.36, 0.16))):
        K.solid(*cbox(w, w * 0.85, w * 0.62, 0.0),
                roles="岩暗" if i % 2 else "岩",
                M=(Matrix.Translation((x, y, w * 0.25))
                   @ Matrix.Rotation(R(18 + i * 37), 4, 'Z')), tag="小石")
    for i, (x, y, h) in enumerate(((-0.18, -0.28, 0.40), (0.30, 0.30, 0.34),
                                   (-0.52, -0.10, 0.30))):
        _blade(K, x, y, R(20 + i * 61), R(16 + i * 9), h, "草暗")
    return K


# ================================================================ 8 断碑路牌

def build_ruin(K):
    """旷野叙事件：半截风化硬切古石碑（顶面点青苔）+ 歪斜木质岔路牌。

    石碑的"断"靠三件事：断口是一条 25.3° 的斜切面、碑身 6 边每边半径不等、
    碑脚崩了 4 块碎石。路牌靠三件事：杆歪 4°、两块牌一左一右、各再歪 7°/8°。
    总高 2.61 m —— 比人高一头，比兵营矮一大截，正好当"野外叙事件"的标点。
    """
    # ---- 石碑（6 边，25.6° 斜切断口）
    n = 6
    r0, r1 = 0.62, 0.55
    ztop, slope = 1.74, 0.26
    bot, top = [], []
    for i in range(n):
        a = R(12) + 2 * math.pi * i / n
        k = 1.0 + 0.07 * math.cos(a * 2 + 0.5)
        bot.append((r0 * k * math.cos(a), r0 * k * math.sin(a) * 0.82, 0.0))
        top.append((r1 * k * math.cos(a), r1 * k * math.sin(a) * 0.82,
                    ztop + slope * math.cos(a)))
    vs, fs = ring_solid([bot, top])
    K.solid(vs, fs, _rock_role, tag="碑身")
    # 碑座：一圈矮台，把碑"按"在地上
    vs, fs = ngon(0.78, 0.70, 0.18, 6, R(12))
    K.solid(vs, fs, _rock_role, Matrix.Translation((-0.02, 0.0, 0.09)), tag="碑座")

    # ---- 断口上的青苔（贴着 25.6° 斜面）
    ang = math.atan2(slope, r1)
    for i, (dx, dy, w, d) in enumerate(((-0.12, 0.08, 0.50, 0.36),
                                        (0.20, -0.14, 0.32, 0.26))):
        zc = ztop + slope * (dx / r1) + 0.012
        M = (Matrix.Translation((dx, dy, zc))
             @ Matrix.Rotation(-ang, 4, 'Y')
             @ Matrix.Rotation(R(14 + i * 40), 4, 'Z'))
        K.solid(*cbox(w, d, 0.05, 0.0), roles="草" if i == 0 else "草暗",
                M=M, tag="青苔")

    # ---- 倒下的半截柱（歪 13°）与崩块
    vs, fs = ngon(0.34, 0.30, 0.96, 5, 0.4)
    M = (Matrix.Translation((0.58, 0.66, 0.44))
         @ Matrix.Rotation(R(13), 4, 'Y') @ Matrix.Rotation(R(24), 4, 'X'))
    K.solid(vs, fs, _rock_role, M, tag="断柱")
    for i, (x, y, w, rz) in enumerate(((-0.62, 0.44, 0.28, 18), (0.70, -0.28, 0.24, -32),
                                       (0.10, -0.58, 0.20, 47), (-0.44, -0.34, 0.16, 8))):
        K.solid(*cbox(w, w * 0.72, w * 0.46, 0.0), roles="岩" if i % 2 else "岩暗",
                M=(Matrix.Translation((x, y, w * 0.18))
                   @ Matrix.Rotation(R(rz), 4, 'Z')), tag="崩块")

    # ---- 岔路牌（杆歪 4°，两块牌各歪 7°/8°、再各滚 4°/5°）
    stick(K, (1.16, -0.30, 0.0), (1.02, -0.18, 2.34), 0.11, 0.09, 4, "木灰",
          phase=R(45), tag="牌杆")
    vs, fs = pyramid(0.24, 0.24, 0.13)
    K.solid(vs, fs, "木灰暗", Matrix.Translation((1.02, -0.18, 2.34)), tag="杆帽")
    boards = [
        # (z, 长, 高, y 偏, 绕 Y 倾, 绕 X 滚, 朝向翻转)
        (1.50, 1.00, 0.30, 0.06, 7.0, 4.0, 0.0),
        (1.92, 0.86, 0.26, -0.06, -8.0, -5.0, 180.0),
    ]
    for i, (z, L, H, yoff, tilt, roll, flip) in enumerate(boards):
        poly = [(0.0, 0.0), (L * 0.82, 0.0), (L, H * 0.5), (L * 0.82, H),
                (0.0, H)]
        vs, fs = plate(poly, 0.075)
        M = (Matrix.Translation((1.02, -0.18 + yoff, z))
             @ Matrix.Rotation(R(flip), 4, 'Z')
             @ Matrix.Rotation(R(tilt), 4, 'Y')
             @ Matrix.Rotation(R(roll), 4, 'X'))
        K.solid(vs, fs, "木灰", M, tag="牌面")
        for k in (-1, 1):
            K.solid(*cbox(0.06, 0.12, 0.12, 0.0), roles="铁",
                    M=Matrix.Translation((1.04, -0.18 + yoff + k * 0.04,
                                          z + 0.09 + (0.04 if flip else 0.0))),
                    tag="铁钉")
    return K


# ================================================================ 注册表

ITEMS = [
    ("hills_cliff_large",     build_cliff_large, 1600, "主山谷背景墙：3 层退台 + 厚草皮挑檐"),
    ("hills_cliff_medium",    build_cliff_medium, 1000, "侧翼山坡 / 收口：3 层斜坡岩台"),
    ("hills_rock_cluster_a",  build_rock_a,       400, "边缘巨石 A：3 块高耸硬切多面体"),
    ("hills_rock_cluster_b",  build_rock_b,       400, "边缘巨石 B：4 层扁平硬切岩台"),
    ("hills_tree_pine_a",     build_pine,         500, "标志松树：3 层错落切面块状树冠"),
    ("hills_tree_broadleaf_b", build_broadleaf,   500, "标志阔叶树：4 块多面体圆冠"),
    ("hills_bush_low",        build_bush,         250, "下沿矮灌木 + 小石子（≤ 0.8 m）"),
    ("hills_ruin_milestone",  build_ruin,         450, "半截古石碑 + 歪斜木质岔路牌"),
]

# 收底口径：崖 / 石 -0.30，其余 0.00
MIN_Z = {
    "hills_cliff_large": Z_SKIRT,
    "hills_cliff_medium": Z_SKIRT,
    "hills_rock_cluster_a": Z_SKIRT,
    "hills_rock_cluster_b": Z_SKIRT,
    "hills_tree_pine_a": 0.0,
    "hills_tree_broadleaf_b": 0.0,
    "hills_bush_low": 0.0,
    "hills_ruin_milestone": 0.0,
}

_ = (LIP_H, LIP_OUT, Vector)
