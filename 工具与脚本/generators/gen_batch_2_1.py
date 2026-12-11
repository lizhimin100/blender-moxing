# -*- coding: utf-8 -*-
"""gen_batch_2_1.py —— 战争原岛 Batch 2.1（返工版）：民兵 / 长枪兵 / 黑铁战士。

一条命令跑完三件资产的"建模 → 导出 → 门禁 → 头像图标 → 四宫格"：

    python 工具与脚本/generators/gen_batch_2_1.py --asset all        # 全套
    python 工具与脚本/generators/gen_batch_2_1.py --asset 民兵       # 只做一件
    python 工具与脚本/generators/gen_batch_2_1.py --asset all --no-icon

在 Blender 里（脚本自举的第二段）：

    blender -b --factory-startup --python gen_batch_2_1.py -- \
        --asset 民兵 --blender-stage --out <glb> --donor <glb>

本版（返工）改了什么
--------------------
1. **盾改成"世界空间立盾"**。零件在 rest 姿态下建好、再刚绑到骨上，而 idle 第 0 帧
   的 `shield` 骨自带旋转 —— 上一版直接按 rest 摆，动画一播盾就翻成"端盘子"。
   现在先量 `D = pose_idle(shield) @ rest(shield)⁻¹`，再按 `G = D⁻¹ @ M_world` 建几何，
   保证成品动画里盾面法线是 `(-0.65, +0.75, +0.10)`（立着、朝前外侧）。
2. **民兵的兵器从三齿草叉换成短柄农斧**（`farm_hatchet`，全长 0.52 m）：
   草叉的 1.95 m 杆在头像里只会捅穿画框，且"草叉"读不出"民兵"。
3. **长枪兵的矛从 2.85 m 收到 2.18 m**（严格 2.12~2.25）：杆径 7 cm 八棱、
   刃 0.36×0.13×0.045、旗 0.28×0.20×0.035。上一版 3.04 m 的矛让图标里人只占 58% 画幅。
4. **草帽后仰 12°**（`tilt_deg=12`）：檐口压眉 = 整张脸落进檐影，256 px 上是个黑洞。
   帽冠高度按"倾斜后帽顶仍落在 1.720"反解，不再靠手调。
5. **黑铁战士肩宽 1.20 → 1.25**，塔盾同走世界空间立盾。
6. 两条新硬断言进生成器：盾面法线 Z > -0.25、矛长 ∈ [2.12, 2.25]。
   与 `wi_qc_validator.py` 的 `check_shield_upright` / `check_weapon_len` 同口径。

设计要点（都是被返工教育出来的）
--------------------------------
1. **借壳**：三件资产共用 Donor `方块人_联盟步兵.glb` 的 25 骨 / 12 动作，
   100% 单骨刚性绑定。几何一律按 Donor 的**骨节真值**摆放（见 wi_parts.SKEL），
   绝不为"好看"去挪关节 —— 刚性件一离开自己的骨节，动画第一帧就脱节。
2. **`load_donor_rig` 之后必须 `reset_pose`**：glTF 导入器会给骨架挂上 walk 的
   第 1 帧，量到的、绑定用的都是"迈开腿的那一帧"。
3. **护肩一律绑 upperarm**（SPEC 硬契约），披风/裙甲离腿 ≥4cm。
4. **面数**：三件都在 3800 tri 硬上限内，倒角盒 44 tri / 素盒 12 tri。
5. **队色面积**：按"全部三角面"算（与 wi_qc_validator.material_area 同口径），
   硬区间 5~22%，本批目标 民兵 10~16 / 枪兵 12~18 / 黑铁 10~16。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent.parent
for _p in (str(_ROOT / "工具与脚本" / "lib"), str(_ROOT / "工具与脚本" / "studio")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import wi_env  # noqa: E402

try:
    import bpy  # type: ignore
    from mathutils import Matrix, Vector  # type: ignore
    _IN_BPY = True
except Exception:
    _IN_BPY = False

D2R = math.pi / 180.0

# ---------------------------------------------------------------------------
# 三件资产的规格（路径相对工程根；颜色是 sRGB）
# ---------------------------------------------------------------------------

SPECS = {
    "民兵": dict(
        label="民兵",
        faction="联盟",
        glb="玩家/联盟/模型/民兵.glb",
        icon="玩家/联盟/图标/民兵.png",
        qc="_temp_qc/qc_民兵.png",
        team="#2E5FB4", trim="#F1CD79", glow=None, glow_strength=0.0,
        height=1.72,
        bone_kind="unit_mc",
        builder="build_militia",
        facing="right",
        shield_upright=True,
        team_band=(0.10, 0.16),
        weapon_len=None,
    ),
    "长枪兵": dict(
        label="长枪兵",
        faction="联盟",
        glb="玩家/联盟/模型/长枪兵.glb",
        icon="玩家/联盟/图标/长枪兵.png",
        qc="_temp_qc/qc_长枪兵.png",
        team="#2E5FB4", trim="#F1CD79", glow=None, glow_strength=0.0,
        height=1.78,
        bone_kind="unit_mc",
        builder="build_spearman",
        facing="right",
        shield_upright=False,
        team_band=(0.12, 0.18),
        weapon_len=(2.12, 2.25),
    ),
    "黑铁战士": dict(
        label="黑铁战士",
        faction="黑铁",
        glb="敌人/黑铁/模型/黑铁战士.glb",
        icon="敌人/黑铁/图标/黑铁战士.png",
        qc="_temp_qc/qc_黑铁战士.png",
        team="#9E2A22", trim="#C97A2B", glow="#FF5A1F", glow_strength=5.5,
        height=1.68,
        bone_kind="unit_mc",
        builder="build_blackiron",
        facing="left",
        shield_upright=True,
        team_band=(0.10, 0.16),
        weapon_len=None,
    ),
}

ORDER = ("民兵", "长枪兵", "黑铁战士")


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _outward_frame(az_deg: float):
    """把"局部 +Y 朝外"映射到绕 Z 转 az 度的朝向。az 从 +Y（正面）起算逆时针。"""
    az = az_deg * D2R
    out = Vector((math.sin(az), math.cos(az), 0.0))
    return Vector((0.0, 1.0, 0.0)).rotation_difference(out).to_matrix().to_4x4()


def skirt_plate(b, az_deg, r, z0, h, w0, w1, thick, tilt_deg,
                zone, color, mats=None):
    """裙甲片：绕腰一圈摆一片，底缘外扩。

    `tilt_deg > 0` 时片体上端内收、下端外扩（正面看是"张开的铁裙"）。
    外扩量 ≈ h·sin(tilt)，标准值 4cm，正好是 SPEC 要求的腿部间隙。
    """
    import wi_parts as P
    m = (Matrix.Translation(Vector((0.0, 0.0, z0)))
         @ _outward_frame(az_deg)
         @ Matrix.Rotation(tilt_deg * D2R, 4, "X"))
    geo = P.p_taper_box(w0, thick, w1, thick, 0.0, h)
    return b.add(*geo, zone=zone, color=color,
                 matrix=m @ Matrix.Translation(Vector((0.0, r, 0.0))))


def shield_rest_matrix(arm, bone: str, offset, normal, up=(0.0, 0.0, 1.0)):
    """把"idle 第 0 帧里盾该在哪、朝哪"翻译成 rest 空间的建几何矩阵。

    D = pose_idle(bone) @ rest(bone)⁻¹ 是引擎里真正作用在刚性顶点上的变换，
    所以 rest 空间里要建 G = D⁻¹ @ M_world，成品动画里才呈现 M_world。
    """
    import wi_parts as P
    if arm is None:
        return P.shield_world_matrix(Vector(offset), normal, up)
    import wi_rig_utils as R
    D = R.bone_pose_delta(arm, bone, "idle", 0)
    head_rest = arm.pose.bones[bone].bone.head_local
    pos_world = D @ Vector(head_rest) + Vector(offset)
    m_world = P.shield_world_matrix(pos_world, normal, up)
    return D.inverted() @ m_world


# ---------------------------------------------------------------------------
# 资产 1 · 民兵
# ---------------------------------------------------------------------------

def build_militia(mats, arm=None):
    """草帽（后仰 12°）+ 亚麻短衫 + 蓝领巾/披肩 + 短柄农斧 + 木圆盾。目标高 1.72 m。

    面数预算：底座 ~1.25k + 帽 ~0.40k + 领巾披肩 ~0.15k + 斧 ~0.18k + 盾 ~0.34k ≈ 2.3k。
    """
    import wi_parts as P

    pal = P.make_palette(
        body="#C8BCA6", body_dark="#9E9078",
        skin="#C99A72", skin_dark="#96694A",     # 脸必须比"暗部"亮两档，
        skin_light="#E0B98F",                    # 但别用近白：面板一亮，脸就成粉板
        leather="#4E3726", leather_dark="#3A2818",
        trouser="#8E7C60",
        boot="#6B4B2E", boot_dark="#4A3320",
        metal="#8D949E", metal_dark="#585E66", metal_edge="#B5BDC7",
        wood="#7D5A3C", wood_dark="#5A4028",
        straw="#D4B26A", straw_dark="#9E7C3E", brass="#C89F48",
        steel_bright="#C3CAD3",
    )
    parts = P.build_mc_humanoid_base(
        height_scale=1.0, shoulder_width_scale=1.02, torso_depth_scale=1.00,
        palette=pal, mats=mats,
        opts=dict(tunic_skirt=True, sleeve="full", head_w=0.316, head_d=0.290,
                  head_h=0.222, foot_len=0.296, skirt_w=0.520, skirt_d=0.450,
                  trouser="trouser", brows=True, face="open"),
    )
    extras = []

    # ---- 草帽（绑 head；檐口后仰 12°，帽顶仍落在 1.720）----
    extras.append((P.build_helmet("straw_hat", pal, mats, head_z=1.222,
                                  head_h=0.222, head_w=0.316,
                                  tilt_deg=12.0, height=1.720), "head"))

    # ---- 领巾 + 披肩（绑 chest）----
    b = P.Builder("mantle", mats=mats)
    # ① 领巾：两圈叠压的布领。**半身头像的下缘正好落在这里** ——
    #    这圈蓝是头像里"阵营"的第一眼，不能省。
    b.taper(0.298, 0.260, 0.358, 0.306, 1.148, 1.204, zone=P.MAT_TEAM)
    b.taper(0.358, 0.306, 0.406, 0.338, 1.106, 1.152, zone=P.MAT_TEAM)
    # ② 肩披（盖住双肩的一片，宽度只比胸口宽 5cm，不许做成"横搁的箱子"）
    b.taper(0.468, 0.328, 0.432, 0.298, 1.056, 1.108, zone=P.MAT_TEAM)
    # ③ 下缘金边（1cm 窄带；用 taper 不用 box，避免与披肩共面）
    b.taper(0.470, 0.330, 0.468, 0.328, 1.046, 1.058, zone=P.MAT_TRIM)
    # ④ 前后垂片（蓝罩衫的前襟/后襟，垂到腰带上沿，是队色的第二个大面）
    for sy in (-1, 1):
        b.box(0.226, 0.026, 0.192, at=(0.0, sy * 0.150, 1.040),
              zone=P.MAT_TEAM)
        b.box(0.234, 0.022, 0.018, at=(0.0, sy * 0.150, 0.936),
              zone=P.MAT_TRIM)
    extras.append((b, "chest"))

    # ---- 短柄农斧（绑 weapon_R）：厚、短、钝，刃口一条亮钢 ----
    extras.append((P.build_weapon("farm_hatchet", 0.520, pal, mats=mats,
                                  grip=P.SKEL["grip"], grip_frac=0.30,
                                  tilt_deg=16.0, roll_deg=6.0, yaw_deg=9.0),
                   "weapon_R"))

    # ---- 木圆盾（绑 shield 骨）：世界空间立盾，φ0.56 / 厚 0.055 ----
    # 法线 (-0.65, +0.75, +0.10)：朝前外侧、立着（对地 84.3°，落 78~85° 区间）。
    extras.append((P.build_shield(
        "wood_round_buckler", 0.560, pal, mats=mats, thickness=0.055,
        matrix=shield_rest_matrix(arm, "shield", (-0.052, 0.022, -0.006),
                                  (-0.65, 0.75, 0.10))), "shield"))
    return parts, extras


# ---------------------------------------------------------------------------
# 资产 2 · 长枪兵
# ---------------------------------------------------------------------------

def build_spearman(mats, arm=None):
    """尖顶盔（护鼻/眉脊/颊甲/金缘）+ 层叠胸甲 + 不对称护肩 + 2.18m 战旗矛。
    目标高 1.78 m（本体）。

    面数预算：底座 ~1.30k + 盔 ~0.45k + 胸甲 ~0.22k + 双肩 ~0.40k
              + 矛 ~0.40k + 护腕 ~0.10k ≈ 2.9k。
    """
    import wi_parts as P

    pal = P.make_palette(
        body="#31425E", body_dark="#23303F",
        skin="#D3AA82", skin_dark="#A0764F", skin_light="#EDD0A8",
        leather="#4E3726", leather_dark="#3A2818",
        boot="#3B4757", boot_dark="#26313D",
        metal="#9FA3A6", metal_dark="#5B5E63", metal_edge="#BCC0C4",
        wood="#6B4A30", wood_dark="#4C3320",
        steel_bright="#C6CDD7",
    )
    parts = P.build_mc_humanoid_base(
        height_scale=1.0, shoulder_width_scale=1.0, torso_depth_scale=0.98,
        palette=pal, mats=mats,
        opts=dict(tunic_skirt=True, sleeve="full", head_w=0.286, head_d=0.264,
                  head_h=0.222, foot_len=0.300, skirt_w=0.480, skirt_d=0.420,
                  brows=True, face="open"),
    )
    extras = []

    # ---- 尖顶盔（1.369 → 1.779；height 把盔尖顶到 1.78）----
    extras.append((P.build_helmet("pointed_sallet", pal, mats, head_z=1.222,
                                  head_h=0.222, head_w=0.300, height=0.396),
                   "head"))

    # ---- 层叠胸甲（绑 chest）----
    b = P.Builder("breastplate", mats=mats)
    c_m = P._c(pal, "metal")
    c_md = P._c(pal, "metal_dark")
    # 上片：胸口以上，略窄
    b.taper(0.388, 0.272, 0.404, 0.286, 1.062, 1.148, color=c_m)
    # 下片：包住腰腹，比上片更低更外扩（叠层感靠错位，不靠加厚）
    b.taper(0.396, 0.280, 0.388, 0.272, 0.980, 1.068, color=c_md)
    # 胸口护心镜（trim 金环 + 中心凸脐）
    b.ring(8, 0.058, 0.076, 1.086, 1.104, at=(0, 0.148, 0),
           phase=0.3927, zone=P.MAT_TRIM)
    b.prism(8, 0.040, 1.090, 1.116, at=(0, 0.150, 0), phase=0.3927, color=c_md)
    # 腹甲压条（三道横棱）
    for dz in (-0.020, 0.026):
        b.box(0.360, 0.020, 0.014, at=(0, 0.144, 1.006 + dz), color=c_md)
    extras.append((b, "chest"))

    # ---- 不对称护肩：左 3 层（持盾侧更厚），右 2 层 ----
    extras.append((P.build_pauldron("layered_plate", "L", pal, mats,
                                    layers=3, scale=1.06), "upperarm_L"))
    extras.append((P.build_pauldron("layered_plate", "R", pal, mats,
                                    layers=2, scale=0.96), "upperarm_R"))

    # ---- 上臂队色袖箍（绑 upperarm）：队色必须"跟着关节走"才不会在动画里脱节 ----
    for s, sfx in ((-1, "L"), (1, "R")):
        c = P.Builder("cuff_" + sfx, mats=mats)
        c.box(0.160, 0.178, 0.040, at=(s * 0.3134, 0.018, 0.880),
              zone=P.MAT_TEAM)
        c.box(0.166, 0.184, 0.010, at=(s * 0.3134, 0.018, 0.856),
              zone=P.MAT_TRIM)
        extras.append((c, "upperarm_" + sfx))

    # ---- 腰部战裙（team 主承载，前后两片垂到大腿中段）----
    b = P.Builder("tabard", mats=mats)
    for sy in (-1, 1):
        # 前襟 / 后襟：**贴着裙摆斜着往下挂**（不斜就会埋进裙子里）
        m = P.mat_trs((0.0, sy * 0.204, 0.740), (sy * 6.0, 0.0, 0.0))
        b.add(*P.p_taper_box(0.400, 0.026, 0.352, 0.026, -0.230, 0.230),
              zone=P.MAT_TEAM, matrix=m)
        # 下缘金边
        m2 = P.mat_trs((0.0, sy * 0.234, 0.518), (sy * 6.0, 0.0, 0.0))
        b.add(*P.p_taper_box(0.408, 0.022, 0.360, 0.022, -0.016, 0.016),
              zone=P.MAT_TRIM, matrix=m2)
        # 侧片（窄，从 3/4 视角看才不是两片纸）
        b.box(0.030, 0.250, 0.360, at=(sy * 0.212, 0.0, 0.756),
              zone=P.MAT_TEAM)
    # 腰带（皮带 + 金扣，压住裙腰）
    b.box(0.386, 0.276, 0.058, at=(0.0, 0.0, 0.930),
          color=P._c(pal, "leather"))
    b.bvbox(0.090, 0.030, 0.062, at=(0.0, 0.146, 0.930), bevel=0.006,
            zone=P.MAT_TRIM)
    extras.append((b, "hips"))

    # ---- 胫甲 + 铁头靴（绑 shin / foot）----
    for s, sfx in ((1, "R"), (-1, "L")):
        g = P.Builder("greave_" + sfx, mats=mats)
        g.bvbox(0.180, 0.070, 0.230, at=(s * 0.1245, 0.116, 0.400),
                bevel=0.010, color=P._c(pal, "metal"))
        g.box(0.150, 0.030, 0.030, at=(s * 0.1245, 0.150, 0.512),
              color=P._c(pal, "metal_dark"))
        extras.append((g, "shin_" + sfx))

        f = P.Builder("toecap_" + sfx, mats=mats)
        f.bvbox(0.170, 0.110, 0.078, at=(s * 0.1245, 0.204, 0.044),
                bevel=0.010, color=P._c(pal, "metal_dark"))
        extras.append((f, "foot_" + sfx))

    # ---- 左小臂护腕（SPEC：tidy left forearm bracer）----
    g = P.Builder("bracer_L", mats=mats)
    g.bvbox(0.156, 0.172, 0.124, at=(-0.3134, 0.060, 0.746), bevel=0.010,
            color=P._c(pal, "metal"))
    g.box(0.162, 0.178, 0.020, at=(-0.3134, 0.060, 0.806),
          color=P._c(pal, "metal_dark"))
    g.box(0.164, 0.030, 0.030, at=(-0.3134, 0.150, 0.746),
          zone=P.MAT_TRIM)
    extras.append((g, "forearm_L"))

    # ---- 2.18m 战旗长矛（绑 weapon_R）：杆径 7cm 八棱 + 厚刃 + 小三角旗 ----
    # `length` 只是**杆长**；矛头（套筒+刃尖）再加 0.412、钢包尾 0.008，
    # 所以 total = shaft + 0.420。要 total=2.180，杆只能给 1.760。
    # grip_frac 0.266 → 矛尾离地 0.62 - 0.468·cos9° ≈ 0.15 m，
    # 矛尖高出盔顶 0.62 + 1.712·cos9° - 1.78 ≈ 0.53 m。
    _SPEAR_TOTAL, _SPEAR_HEAD = 2.180, 0.420
    _shaft = _SPEAR_TOTAL - _SPEAR_HEAD
    extras.append((P.build_weapon("flagged_spear", _shaft, pal, mats=mats,
                                  grip=P.SKEL["grip"], grip_frac=0.266,
                                  tilt_deg=9.0, roll_deg=11.0, yaw_deg=-4.0),
                   "weapon_R"))
    return parts, extras


# ---------------------------------------------------------------------------
# 资产 3 · 黑铁战士
# ---------------------------------------------------------------------------

def build_blackiron(mats, arm=None):
    """平顶铁桶盔（发光目缝）+ 重层甲 + 尖刺护肩 + 胡须战斧 + 塔盾。
    目标高 1.68 m、肩宽 ×1.25（矮壮、横向压人一等）。

    面数预算：底座 ~1.40k + 盔 ~0.45k + 胸甲 ~0.28k + 双肩 ~0.34k
              + 裙甲 ~0.42k + 斧 ~0.26k + 塔盾 ~0.42k ≈ 3.6k（最紧的一件）。
    """
    import wi_parts as P

    pal = P.make_palette(
        body="#2F3238", body_dark="#1E2024",
        metal="#2F3238", metal_dark="#1E2024", metal_edge="#4A4F59",
        skin="#8A7E72", skin_dark="#5E554C",     # 几乎全身覆甲，只留极窄的颈部
        leather="#3A2A20", leather_dark="#241A13",
        boot="#26292E", boot_dark="#161A1E",
        wood="#3E2E22", wood_dark="#2A1E16",
        brass="#C97A2B", steel_bright="#AEB6C0",
    )
    parts = P.build_mc_humanoid_base(
        height_scale=1.0, shoulder_width_scale=1.25, torso_depth_scale=1.10,
        palette=pal, mats=mats,
        opts=dict(tunic_skirt=False, sleeve="armor", face="covered",
                  head_w=0.300, head_d=0.278, head_h=0.215, foot_len=0.312),
    )
    extras = []

    # ---- 平顶铁桶盔（1.352 → 1.68；目缝自发光 #FF5A1F @5.5）----
    extras.append((P.build_helmet("iron_bucket_visor", pal, mats, head_z=1.222,
                                  head_h=0.215, head_w=0.300, height=0.307),
                   "head"))

    # ---- 重层胸甲（三片叠压 + 胸口炉口自发光）----
    b = P.Builder("iron_chest", mats=mats)
    c_m = P._c(pal, "metal")
    c_md = P._c(pal, "metal_dark")
    c_me = P._c(pal, "metal_edge")
    # 上片最宽（肩胸），下片逐级内收 —— 反向叠层，读"从下往上扣"。
    b.taper(0.478, 0.312, 0.508, 0.330, 1.070, 1.156, color=c_m)
    b.taper(0.470, 0.306, 0.482, 0.316, 0.984, 1.076, color=c_md)
    b.taper(0.452, 0.296, 0.472, 0.308, 0.898, 0.990, color=c_m)
    # 缘板（三道倒角亮条，把三层分开）
    for z, w, dp in ((1.064, 0.492, 0.324), (0.980, 0.480, 0.314),
                     (0.894, 0.462, 0.302)):
        b.box(w, dp, 0.014, at=(0.0, 0.0, z), color=c_me)
    # 胸口炉口：八角金唇 + 铁炉膛 + 三道炉栅（炉膛是自发光）
    b.prism(8, 0.078, 1.108, 1.136, at=(0, 0.170, 0), phase=0.3927,
            zone=P.MAT_TRIM)
    b.box(0.092, 0.022, 0.092, at=(0.0, 0.176, 0.996), zone=P.MAT_GLOW)
    for dz in (-0.026, 0.0, 0.026):
        b.box(0.108, 0.016, 0.009, at=(0.0, 0.184, 0.996 + dz), color=c_md)
    # 队色胸带（横向一道，压在叠层之间）
    b.box(0.492, 0.028, 0.042, at=(0.0, 0.164, 1.040), zone=P.MAT_TEAM)
    extras.append((b, "chest"))

    # ---- 尖刺护肩（绑 upperarm，左右对称放大）----
    extras.append((P.build_pauldron("spiked_blackiron", "L", pal, mats,
                                    layers=2, scale=1.06), "upperarm_L"))
    extras.append((P.build_pauldron("spiked_blackiron", "R", pal, mats,
                                    layers=2, scale=1.06), "upperarm_R"))

    # ---- 裙甲：6 片外扩（底缘外扩 4cm，保证大腿不顶穿）----
    b = P.Builder("iron_skirt", mats=mats)
    c_me = P._c(pal, "metal_edge")
    for az in (0.0, 60.0, 120.0, 180.0, 240.0, 300.0):
        # r=0.264：大腿几何外沿 0.2215，留 4cm 才符合"裙甲外扩防穿"的契约
        skirt_plate(b, az, 0.264, 0.606, 0.340, 0.222, 0.248, 0.048, 11.0,
                    P.MAT_MAIN, P._c(pal, "metal") if int(az) % 120 else
                    P._c(pal, "metal_dark"))
    # 腰部铁箍（压住裙甲根，防止上缘露缝）
    b.ring(8, 0.244, 0.264, 0.910, 0.958, at=(0, 0, 0), phase=0.3927,
           color=c_me)
    # 队色腰封（正面一道）
    b.box(0.300, 0.032, 0.048, at=(0.0, 0.264, 0.934), zone=P.MAT_TEAM)
    # 前后绯色战裙（垂在裙甲之上、腰带之下；铁甲阵营靠这抹红认人）
    for sy in (-1, 1):
        m = P.mat_trs((0.0, sy * 0.236, 0.756), (sy * 5.0, 0.0, 0.0))
        b.add(*P.p_taper_box(0.306, 0.026, 0.276, 0.026, -0.196, 0.196),
              zone=P.MAT_TEAM, matrix=m)
        m2 = P.mat_trs((0.0, sy * 0.262, 0.545), (sy * 5.0, 0.0, 0.0))
        b.add(*P.p_taper_box(0.298, 0.022, 0.294, 0.022, -0.015, 0.015),
              zone=P.MAT_TRIM, matrix=m2)
    extras.append((b, "hips"))

    # ---- 胡须战斧（绑 weapon_R）----
    extras.append((P.build_weapon("bearded_axe", 1.350, pal, mats=mats,
                                  grip=P.SKEL["grip"], grip_frac=0.34,
                                  tilt_deg=7.0, roll_deg=2.0, yaw_deg=6.0),
                   "weapon_R"))

    # ---- 塔盾（绑 shield 骨）：与民兵同一套世界空间立盾，法线朝前外侧 ----
    extras.append((P.build_shield(
        "heavy_iron_tower", 0.640, pal, mats=mats, thickness=0.052,
        matrix=shield_rest_matrix(arm, "shield", (-0.070, 0.026, -0.018),
                                  (-0.66, 0.74, 0.11))), "shield"))
    return parts, extras


BUILDERS = {
    "民兵": build_militia,
    "长枪兵": build_spearman,
    "黑铁战士": build_blackiron,
}


# ---------------------------------------------------------------------------
# 度量（与 wi_qc_validator 同口径，便于提前把队色调到区间里）
# ---------------------------------------------------------------------------

def measure(objs) -> dict:
    area = {}
    tris = 0
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in objs:
        me = o.data
        me.calc_loop_triangles()
        mw = o.matrix_world
        names = [m.name if m else "<none>" for m in me.materials]
        for t in me.loop_triangles:
            tris += 1
            idx = t.material_index
            name = names[idx] if idx < len(names) else "<none>"
            p0 = mw @ me.vertices[t.vertices[0]].co
            p1 = mw @ me.vertices[t.vertices[1]].co
            p2 = mw @ me.vertices[t.vertices[2]].co
            area[name] = area.get(name, 0.0) + (p1 - p0).cross(p2 - p0).length * 0.5
            for p in (p0, p1, p2):
                for k in range(3):
                    lo[k] = min(lo[k], p[k])
                    hi[k] = max(hi[k], p[k])
    tot = sum(area.values()) or 1e-9
    team = sum(v for k, v in area.items() if k in ("team", "team_trim"))
    return {
        "tris": tris,
        "team_pct": 100.0 * team / tot,
        "team_only_pct": 100.0 * area.get("team", 0.0) / tot,
        "trim_pct": 100.0 * area.get("team_trim", 0.0) / tot,
        "area_total": tot,
        "slots": sorted(area.keys()),
        "dims": [hi[k] - lo[k] for k in range(3)],
        "min_z": lo[2],
        "max_z": hi[2],
        "center_xy": [(lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5],
    }


def assert_style(objs) -> dict:
    """导出前的硬断言：0 细分、100% 平面着色。

    为什么要自己断言：glTF 一圈导回来，Blender 会把所有面标成 use_smooth=True
    （真值在拆分法线里），所以 `--normalize` 之后的 STYLE_CLEAN 对任何 GLB 都过。
    真正的"没有细分/没有平滑"只能在**导出前**这份数据上验。
    """
    subs = []
    smooth = 0
    faces = 0
    for o in objs:
        for m in o.modifiers:
            if m.type == "SUBSURF":
                subs.append("%s.%s" % (o.name, m.name))
        for p in o.data.polygons:
            faces += 1
            if p.use_smooth:
                smooth += 1
    return {"subsurf": subs, "smooth_faces": smooth, "faces": faces}


def _np_points(objs, arm, bone):
    """某根骨在 idle 第 0 帧的世界点云（numpy Nx3）。"""
    import numpy as np
    import wi_rig_utils as R
    D = R.bone_pose_delta(arm, bone, "idle", 0)
    pts = []
    for o in objs:
        if o.type != "MESH":
            continue
        if o.vertex_groups.get(bone) is None:
            continue
        mw = o.matrix_world
        for v in o.data.vertices:
            p = D @ (mw @ v.co)
            pts.append((p.x, p.y, p.z))
    return np.array(pts, dtype="float64") if pts else None


def measure_shield_normal(objs, arm, bone="shield"):
    """量 idle 第 0 帧盾面的世界法线 Z 分量。

    判据：盾是平板，点云协方差的最小特征向量就是板法线（PCA）；
    符号按"背离身体中线"定向 —— 盾挂在体侧，正面必然朝外。
    这条是"盾有没有翻成端盘子"的唯一硬证据，肉眼看不出来，必须量。
    """
    import numpy as np
    pts = _np_points(objs, arm, bone)
    if pts is None or len(pts) < 8:
        return None
    c = pts - pts.mean(axis=0)
    cov = c.T @ c / float(len(c))
    w, v = np.linalg.eigh(cov)
    n = v[:, 0]
    n = n / max(float(np.linalg.norm(n)), 1e-9)
    if n[0] * float(pts[:, 0].mean()) < 0.0:
        n = -n
    return [float(n[0]), float(n[1]), float(n[2])]


def measure_weapon_len(objs, arm, bone="weapon_R"):
    """量 idle 第 0 帧兵器的最远两点距离（= 杆长）。"""
    import numpy as np
    pts = _np_points(objs, arm, bone)
    if pts is None or len(pts) < 2:
        return None
    d2 = ((pts[:, None, :] - pts[None, :, :]) ** 2).sum(axis=-1)
    return float(np.sqrt(d2.max()))


# ---------------------------------------------------------------------------
# Blender 段：建模 + 导出
# ---------------------------------------------------------------------------

def main_blender(asset: str, out_glb: str, donor: str, report: str = "") -> int:
    import wi_rig_utils as R

    spec = SPECS[asset]
    bpy.context.scene.render.fps = 30
    R.clean_scene()

    rig = R.load_donor_rig(donor)
    arm = rig["armature"]
    # ★ 必须复位：导入器把骨架摆在 walk 第 1 帧，不复位就按"迈步"的姿势摆零件。
    R.reset_pose(arm)
    print("[gen] 借壳 %d 骨 / %d 动作（已复位 rest）" % (rig["bones"], rig["anims"]))

    mats = R.create_palette_materials(
        team_hex=spec["team"], trim_hex=spec["trim"],
        emission_hex=spec["glow"], emission_strength=spec["glow_strength"])
    print("[gen] 材质槽：%s" % "/".join([m for m in mats]))

    parts, extras = BUILDERS[asset](mats, arm)
    # parts 是 {骨名: Builder}，extras 是 [(Builder, 骨名)] —— 统一成 (骨名, Builder)
    pairs = list(parts.items()) + [(bone, b) for b, bone in extras]
    objs = []
    used = []
    for bone, b in pairs:
        if not b._faces:
            continue
        obj = b.build()
        R.bind_part_rigid(obj, arm, bone)
        objs.append(obj)
        used.append((bone, obj.name, R.tris_of(obj)))
    for bone, name, n in sorted(used, key=lambda t: -t[2]):
        print("[gen] %-12s %-22s %5d tri" % (bone, name, n))

    style = assert_style(objs)
    print("[gen] 导出前：%d 面 / %d 平滑 / 细分 %s"
          % (style["faces"], style["smooth_faces"], style["subsurf"] or "无"))
    assert style["smooth_faces"] == 0, "存在平滑着色面：%d" % style["smooth_faces"]
    assert not style["subsurf"], "存在细分修改器：%s" % style["subsurf"]

    m = measure(objs)
    # 身高（不含兵器）：兵器的最高点会把 bbox 拽高，报"人有多高"要看本体
    body_objs = [o for (bone, _n, _t), o in zip(used, objs)
                 if not bone.startswith("weapon")]
    bm = measure(body_objs)
    m["body_h"] = bm["max_z"] - bm["min_z"]
    print("[gen] %s  tris=%d  %.3f×%.3f×%.3fm  身高 %.3fm  min_z=%.4f  "
          "team=%.1f%% (team %.1f + trim %.1f)  slots=%s"
          % (asset, m["tris"], m["dims"][0], m["dims"][1], m["dims"][2],
             m["body_h"], m["min_z"], m["team_pct"], m["team_only_pct"],
             m["trim_pct"], "/".join(m["slots"])))

    # ---- 硬断言 ①：盾必须立着（法线 Z > -0.25）----
    if spec.get("shield_upright"):
        n = measure_shield_normal(objs, arm)
        assert n is not None, "找不到 shield 骨上的几何"
        m["shield_normal"] = [round(v, 4) for v in n]
        print("[gen] 盾面法线（idle f0 世界） = (%+.3f, %+.3f, %+.3f)  Z 门槛 -0.25"
              % (n[0], n[1], n[2]))
        assert n[2] > -0.25, ("盾面朝下：normal_z=%.3f（要求 > -0.25）→ "
                              "世界空间立盾没生效" % n[2])
    else:
        m["shield_normal"] = None

    # ---- 硬断言 ②：矛长必须落在 [2.12, 2.25] ----
    if spec.get("weapon_len"):
        lo, hi = spec["weapon_len"]
        L = measure_weapon_len(objs, arm)
        assert L is not None, "找不到 weapon_R 骨上的几何"
        m["weapon_len"] = round(L, 4)
        print("[gen] 矛长（idle f0 世界）= %.4f m  区间 [%.2f, %.2f]" % (L, lo, hi))
        assert lo <= L <= hi, "矛长 %.3f m 不在 [%.2f, %.2f]" % (L, lo, hi)
    else:
        m["weapon_len"] = None

    info = R.export_clean_glb(arm, objs, out_glb, donor, mesh_name=asset)
    print("[gen] 导出 %s（%d tri，%.1f KB）"
          % (out_glb, info["tris"], info["size"] / 1024.0))

    if report:
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(json.dumps(
            {"asset": asset, "glb": out_glb, "metrics": m,
             "style": style, "parts": [{"bone": b, "obj": n, "tris": t}
                                       for b, n, t in used]},
            ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


# ---------------------------------------------------------------------------
# 系统 Python 段：编排 gen → qc → icon
# ---------------------------------------------------------------------------

_NOISE = re.compile(r"^\s*\d\d:\d\d:\d\d \| INFO:|^Blender \d|^Read prefs|"
                    r"^found bundled|^Info: |^Saved:|^Fra:|^Time:|^Blender quit")


def _clean(so: str) -> str:
    return "\n".join(l for l in (so or "").splitlines()
                     if l.strip() and not _NOISE.search(l))


def run_blender(script: Path, args, exe: str, timeout: int = 900):
    rc, so, se = wi_env.run_in_blender(script, args, exe=exe, timeout=timeout)
    return rc, _clean(so), se


def one_asset(asset: str, cfg: dict, exe: str, do_icon=True,
              do_qc=True) -> dict:
    spec = SPECS[asset]
    glb = str(wi_env.resolve(spec["glb"]))
    icon = str(wi_env.resolve(spec["icon"]))
    qc = str(wi_env.resolve(spec["qc"]))
    donor = str(wi_env.resolve(cfg["assets"]["donor_infantry"]))
    rep = str(_ROOT / "_temp_qc" / ("gen_" + asset + ".json"))
    Path(glb).parent.mkdir(parents=True, exist_ok=True)
    Path(icon).parent.mkdir(parents=True, exist_ok=True)

    print("\n=== [1/3] 建模 %s ===" % asset, flush=True)
    rc, so, se = run_blender(Path(__file__).resolve(),
                             ["--asset", asset, "--blender-stage",
                              "--out", glb, "--donor", donor,
                              "--report", rep], exe)
    print(so)
    if rc != 0 or "Traceback" in (se or ""):
        print((se or "")[-3000:])
        return {"asset": asset, "stage": "gen", "rc": rc, "ok": False}

    out = {"asset": asset, "glb": glb, "icon": icon, "qc": qc,
           "report": rep, "ok": True, "facing": spec["facing"]}
    out["metrics"] = json.loads(Path(rep).read_text(encoding="utf-8"))["metrics"]

    if do_qc:
        print("\n=== [2/3] 门禁 %s ===" % asset, flush=True)
        qc_args = ["--glb", glb, "--kind", spec["bone_kind"], "--normalize",
                   "--out_qc", qc,
                   "--report_json", str(Path(qc).with_suffix(".json"))]
        if spec.get("shield_upright"):
            qc_args.append("--expect_shield")
        if spec.get("weapon_len"):
            lo, hi = spec["weapon_len"]
            qc_args += ["--expect_weapon_len", "%.2f,%.2f" % (lo, hi)]
        rc, so, se = run_blender(
            Path(_ROOT / "工具与脚本" / "studio" / "wi_qc_validator.py"),
            qc_args, exe)
        print(so)
        if rc != 0 or "Traceback" in (se or ""):
            print((se or "")[-3000:])
            out["ok"] = False
            out["qc_fail"] = True

    if do_icon:
        print("\n=== [3/3] 头像图标 %s ===" % asset, flush=True)
        rc, so, se = run_blender(
            Path(_ROOT / "工具与脚本" / "studio" / "wi_studio.py"),
            ["--glb", glb, "--out", icon, "--mode", "headshot",
             "--facing", spec["facing"], "--faction",
             "alliance" if spec["faction"] == "联盟" else "blackiron",
             "--size", "256"], exe)
        print(so)
        if rc != 0 or "Traceback" in (se or ""):
            print((se or "")[-2000:])
            out["ok"] = False
            out["icon_fail"] = True
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="all",
                    choices=list(ORDER) + ["all"])
    ap.add_argument("--out", default="")
    ap.add_argument("--donor", default="")
    ap.add_argument("--report", default="")
    ap.add_argument("--blender-stage", action="store_true")
    ap.add_argument("--no-icon", action="store_true")
    ap.add_argument("--no-qc", action="store_true")
    args = ap.parse_args(
        wi_env.script_args() if (_IN_BPY and "--" in sys.argv) else sys.argv[1:])

    cfg = wi_env.load_config()

    if _IN_BPY:
        if not args.out:
            print("[FAIL] Blender 段需要 --out")
            return 2
        try:
            return main_blender(args.asset, args.out, args.donor, args.report)
        except Exception:
            import traceback
            traceback.print_exc()
            return 4

    exe = wi_env.find_blender(cfg)
    if not exe:
        print("找不到 Blender：先跑 wi_env.bootstrap_discovery() 或设 WI_BLENDER")
        return 2

    todo = ORDER if args.asset == "all" else (args.asset,)
    results = []
    for a in todo:
        results.append(one_asset(a, cfg, exe, do_icon=not args.no_icon,
                                 do_qc=not args.no_qc))

    print("\n" + "=" * 118)
    print("| 资产 | 三角面 | 身高 | 兵器长 | 盾面法线 Z | 队色 | 图标朝向 | 门禁 | 输出 |")
    print("|" + "-" * 116 + "|")
    all_ok = True
    for r in results:
        if r.get("stage"):
            print("| %s | 建模失败 rc=%s" % (r["asset"], r["rc"]))
            all_ok = False
            continue
        m = r.get("metrics") or {}
        gate = "PASS" if r.get("ok") else "FAIL"
        all_ok = all_ok and r.get("ok", False)
        wl = m.get("weapon_len")
        sn = m.get("shield_normal")
        print("| %-4s | %5d | %.3f m | %s | %s | %.1f%% | %-5s | %s | %s"
              % (r["asset"], m.get("tris", 0), m.get("body_h", 0.0),
                 ("%.3f m" % wl) if wl else "—",
                 ("%+.3f" % sn[2]) if sn else "—",
                 m.get("team_pct", 0.0), r.get("facing", "?"), gate,
                 os.path.relpath(r.get("glb", ""), str(_ROOT)).replace("\\", "/")))
    print("=" * 118)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
