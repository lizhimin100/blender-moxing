# -*- coding: utf-8 -*-
"""gen_batch_2_2.py —— 战争原岛 Batch 2.2-R：豺狼人六件（战士/斥候/哨兵/掠夺者/萨满/酋长）。

一条命令跑完六件资产的「建模 → 导出 → 门禁 → War3 重彩半身头像 → 四宫格」：

    python 工具与脚本/generators/gen_batch_2_2.py --asset all
    python 工具与脚本/generators/gen_batch_2_2.py --asset 豺狼人酋长 --no-icon
    python 工具与脚本/generators/gen_batch_2_2.py --asset all --self-heal

在 Blender 里（脚本自举的第二段）：

    blender -b --factory-startup --python gen_batch_2_2.py -- \\
        --asset 豺狼人战士 --blender-stage --out <glb> --donor <glb>

本批的七条铁律（都是被前几批教育出来的）
------------------------------------------------
1. **Donor 只读**：`豺狼人战士.glb` / `豺狼人斥候.glb` 一个字节都不改。
   借壳拿的是 26 / 27 根骨 + 6 / 5 段 NLA，几何全部新建。
2. **骨对整体块**：躯干/四肢/尾一律走 `R.build_bone_aligned_box()`，
   截面沿真实骨轴、滚转朝水平归一 —— 猛兽骨架上不许再出现"垂直人类方块"。
3. **100% 单骨刚性**：每顶点 1 骨、权重 1.0、零混合。护肩一律绑 `upperarm_*`。
4. **头部 +4cm 前 / +3cm 上**（`GNOLL_HEAD_OFFSET`）+ 颈圈鬃领过渡。
5. **兵器走世界空间握持**：`R.weapon_world_matrix()`（同一套 bone_pose_delta 数学），
   成品 idle 第 0 帧握点在拳心 → `WEAPON_GRIP_LOCK ≤ 0.04m`。
   ★ 兵器在**缩放之后**才建（局部尺寸就是成品尺寸），不吃 k 的连带缩放。
6. **盾走世界空间立盾**（`up_hint=(0,0,1)`，法线 Z > −0.25）。
7. **六件全部发光兽眼**（`自发光` 槽）：眼窝深炭褐 + 3D 倒角眼块。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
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
ROOT = _ROOT

# ---------------------------------------------------------------------------
# 两套 Phase 0A 调色板（sRGB 原文，别改）
# ---------------------------------------------------------------------------

PAL_A = dict(          # 战士 / 掠夺者 / 酋长：暖赭石鬣狗毛
    fur="#7A4E2E", fur_hi="#9C6B42", fur_dark="#452818",
    iron="#6E5142", steel="#7C8188", steel_bright="#9AA0A8",
    bone="#D8CEB8", leather="#4A3A2C", leather_dark="#2A2018",
    cloth="#4A3A2C", wood="#5A3F28", wood_dark="#3A2618",
)
PAL_B = dict(          # 斥候 / 哨兵 / 萨满：冷灰褐鬣狗毛
    fur="#6B5C4C", fur_hi="#8C7C68", fur_dark="#3A3027",
    iron="#6A5040", steel="#71767D", steel_bright="#8F959C",
    bone="#D8CEB8", leather="#443528", leather_dark="#261C14",
    cloth="#4A4238", wood="#4E3B2A", wood_dark="#33251A",
)
PAL_C = dict(          # 酋长：更暗的老兵毛
    fur="#5C361E", fur_hi="#7A4E2E", fur_dark="#331B0E",
    iron="#5A4236", steel="#767B82", steel_bright="#9AA0A8",
    bone="#D8CEB8", leather="#3E3026", leather_dark="#221A14",
    cloth="#3E3026", wood="#4E3722", wood_dark="#2E2014",
)

TEAM_HEX = "#743A2E"       # 干血锈红
TRIM_HEX = "#A99578"       # 风化石骨褐

# ---------------------------------------------------------------------------
# 六件资产的规格
# ---------------------------------------------------------------------------

SPECS = {
    "豺狼人战士": dict(
        label="豺狼人战士", title="Gnoll Warrior — Frontline Bruiser",
        donor="donor_gnoll_war", cat="gnoll_war",
        glb="敌人/豺狼人/模型/豺狼人战士.glb",
        icon="敌人/豺狼人/图标/豺狼人战士.png",
        qc="_temp_qc/qc_豺狼人战士.png",
        height=1.96, bulk=1.00, palette="A",
        builder="build_warrior", facing="left", faction="gnoll",
        head_top=0.352, shield_upright=True, weapon_len=None,
        eye_hex="#FFB82E", eye_emit=2.6,
        head_fill=None, top_margin=None,
        expect_bones=26, expect_anims=6,
    ),
    "豺狼人斥候": dict(
        label="豺狼人斥候", title="Gnoll Scout — One-Eyed Hooded Assassin",
        donor="donor_gnoll_scout", cat="gnoll_scout",
        glb="敌人/豺狼人/模型/豺狼人斥候.glb",
        icon="敌人/豺狼人/图标/豺狼人斥候.png",
        qc="_temp_qc/qc_豺狼人斥候.png",
        height=1.76, bulk=0.86, palette="B",
        builder="build_scout", facing="left", faction="gnoll",
        head_top=0.334, shield_upright=False, weapon_len=None,
        eye_hex="#B8F238", eye_emit=2.8,
        head_fill=None, top_margin=None,
        expect_bones=27, expect_anims=5,
    ),
    "豺狼人哨兵": dict(
        label="豺狼人哨兵", title="Gnoll Sentry — White-Skull Masked Polearm",
        donor="donor_gnoll_war", cat="gnoll_war",
        glb="敌人/豺狼人/模型/豺狼人哨兵.glb",
        icon="敌人/豺狼人/图标/豺狼人哨兵.png",
        qc="_temp_qc/qc_豺狼人哨兵.png",
        height=1.90, bulk=0.94, palette="B",
        builder="build_sentry", facing="right", faction="gnoll",
        head_top=0.300, shield_upright=False, weapon_len=(2.28, 2.42),
        eye_hex="#FFF0A8", eye_emit=2.8,
        head_fill=None, top_margin=None,
        expect_bones=26, expect_anims=6,
    ),
    "豺狼人掠夺者": dict(
        label="豺狼人掠夺者", title="Gnoll Raider — Broad-Shouldered Iron Bruiser",
        donor="donor_gnoll_war", cat="gnoll_war",
        glb="敌人/豺狼人/模型/豺狼人掠夺者.glb",
        icon="敌人/豺狼人/图标/豺狼人掠夺者.png",
        qc="_temp_qc/qc_豺狼人掠夺者.png",
        height=2.06, bulk=1.22, palette="A",
        builder="build_raider", facing="left", faction="gnoll",
        head_top=0.374, shield_upright=False, weapon_len=None,
        eye_hex="#FF7B1C", eye_emit=3.0,
        head_fill=None, top_margin=None,
        expect_bones=26, expect_anims=6,
    ),
    "豺狼人萨满": dict(
        label="豺狼人萨满", title="Gnoll Shaman — Tribal Antler-Crown Caster",
        donor="donor_gnoll_war", cat="gnoll_war",
        glb="敌人/豺狼人/模型/豺狼人萨满.glb",
        icon="敌人/豺狼人/图标/豺狼人萨满.png",
        qc="_temp_qc/qc_豺狼人萨满.png",
        height=1.86, bulk=0.92, palette="B",
        builder="build_shaman", facing="right", faction="arcane",
        head_top=0.402, shield_upright=False, weapon_len=(1.90, 2.08),
        eye_hex="#38F29C", eye_emit=3.5,
        head_fill=0.80, top_margin=0.012,
        expect_bones=26, expect_anims=6,
    ),
    "豺狼人酋长": dict(
        label="豺狼人酋长", title="Gnoll Chieftain — Towering Horned Warlord",
        donor="donor_gnoll_war", cat="gnoll_war",
        glb="敌人/豺狼人/模型/豺狼人酋长.glb",
        icon="敌人/豺狼人/图标/豺狼人酋长.png",
        qc="_temp_qc/qc_豺狼人酋长.png",
        height=2.22, bulk=1.30, palette="C",
        builder="build_chieftain", facing="left", faction="warboss",
        head_top=0.468, shield_upright=False, weapon_len=None,
        eye_hex="#FF3B1F", eye_emit=3.8,
        head_fill=0.80, top_margin=0.012,
        expect_bones=26, expect_anims=6,
    ),
}

ORDER = ("豺狼人战士", "豺狼人斥候", "豺狼人哨兵", "豺狼人掠夺者",
         "豺狼人萨满", "豺狼人酋长")


def _pal(name: str) -> dict:
    import wi_parts as P
    table = {"A": PAL_A, "B": PAL_B, "C": PAL_C}
    return P.make_palette(**table[name])


def _eyes_opts(spec: dict, bulk: float, **extra) -> dict:
    o = dict(eye_hex=spec["eye_hex"], eye_emission=spec["eye_emit"],
             hide_left=False, hide_right=False)
    o.update(extra)
    return o


# ---------------------------------------------------------------------------
# 资产 1 · 豺狼人战士（暖赭毛 / 1.96 m）
# ---------------------------------------------------------------------------

def build_warrior(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 1.00
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=3, paw_wraps=True, back_hump=True,
                  **_eyes_opts(spec, B)))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    # ---- 头饰：莫西干尖鬃 + 铜鼻环 + 额中铁箍 ----
    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "war_mohawk_ring", pal, mats=mats, hb=hb, bulk=B, top_z=top_z), "head"))

    # ---- 左肩：非对称骨铁护肩（绑 upperarm_L）----
    extras.append((P.build_gnoll_pauldron(
        "asym_bone_iron", "L", pal, mats=mats,
        arm_pt=rp["upperarm_L"]["head"], scale=1.04), "upperarm_L"))

    # ---- 右手：0.92 m 宽背缺齿砍刀 ----
    def w_cleaver(arm_s):
        m = R.weapon_world_matrix(arm_s, "weapon_R", (0.16, 0.34, 0.925),
                                  up_hint=(0.0, 1.0, 0.0))
        return P.build_gnoll_weapon("notched_cleaver", pal, mats=mats,
                                    matrix=m, total=0.92), "weapon_R"

    weapons.append(w_cleaver)

    # ---- 左手：φ0.58 木板铁缘圆盾，世界空间立盾 ----
    def w_buckler(arm_s):
        m = R.weapon_world_matrix(arm_s, "shield_L", (-0.46, 0.88, 0.10),
                                  grip_offset=(0.010, 0.090, -0.120),
                                  up_hint=(0.0, 0.0, 1.0))
        return P.build_gnoll_weapon("gnoll_wood_buckler", pal, mats=mats,
                                    matrix=m, total=0.58), "shield_L"

    weapons.append(w_buckler)
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


# ---------------------------------------------------------------------------
# 资产 2 · 豺狼人斥候（冷灰毛 / 1.76 m / bulk 0.86 / Donor B）
# ---------------------------------------------------------------------------

def build_scout(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 0.86
    # 独眼：camera(az=-35°) 在 −X，所以遮 +X（hide_right），−X 留毒绿发光眼
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=2, paw_wraps=True, back_hump=True, ear_scale=0.0,
                  **_eyes_opts(spec, B, hide_right=True)))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "scout_hood_patch", pal, mats=mats, hb=hb, bulk=B, top_z=top_z), "head"))

    # ---- 破披风（绑 cape；离背 +5cm）----
    extras.append((P.build_gnoll_cape(
        pal, mats=mats, arm=arm, cape_head=rp["cape"]["head"], bulk=B,
        bottom_z=0.62), "cape"))

    # ---- 双匕：右手 + 左手（Donor B 才有 weapon_L）----
    def w_dagger(bone, sgn):
        def _f(arm_s):
            m = R.weapon_world_matrix(arm_s, bone,
                                      (sgn * 0.26, 0.60, 0.76),
                                      up_hint=(0.0, 1.0, 0.0))
            return P.build_gnoll_weapon("serrated_daggers", pal, mats=mats,
                                        matrix=m, total=0.54), bone
        return _f

    weapons.append(w_dagger("weapon_R", 1.0))
    weapons.append(w_dagger("weapon_L", -1.0))

    # ---- 腰侧皮袋（离体 4cm）----
    extras.append((P.build_gnoll_prop(
        "leather_pouch", pal, mats=mats,
        at=(-0.300 * B, 0.148 * B, rp["hips"]["head"].z + 0.010),
        rot=(0, 0, 18), scale=1.0), "hips"))
    extras.append((P.build_gnoll_prop(
        "leather_pouch", pal, mats=mats,
        at=(0.318 * B, -0.060, rp["chest"]["head"].z + 0.150),
        rot=(0, 0, -24), scale=0.62), "chest"))
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


# ---------------------------------------------------------------------------
# 资产 3 · 豺狼人哨兵（冷灰毛 / 1.90 m / 2.35 m 骨矛）
# ---------------------------------------------------------------------------

def build_sentry(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 0.94
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=3, paw_wraps=True, back_hump=True,
                  **_eyes_opts(spec, B, eye_at=(0.030, 0.0),
                               eye_size=(0.080 * B, 0.050, 0.034))))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "sentry_skull_mask", pal, mats=mats, hb=hb, bulk=B, top_z=top_z),
        "head"))
    # ---- 高领破布围巾 + 骨珠项链 ----
    extras.append((P.build_gnoll_mantle(
        "ragged_scarf", pal, mats=mats, rp=rp, bulk=B), "chest"))

    # ---- 右手：2.35 m 骨铁战矛 ----
    def w_spear(arm_s):
        m = R.weapon_world_matrix(arm_s, "weapon_R", (0.10, 0.16, 0.982),
                                  up_hint=(0.0, 1.0, 0.0))
        return P.build_gnoll_weapon("bone_war_spear", pal, mats=mats,
                                    matrix=m, total=2.35), "weapon_R"

    weapons.append(w_spear)

    # ---- 腰挂弯角号（离体 +4cm）----
    extras.append((P.build_gnoll_prop(
        "war_horn", pal, mats=mats,
        at=(-0.290 * B, 0.212 * B, rp["hips"]["head"].z - 0.020),
        rot=(0, 0, -28), scale=1.0), "hips"))
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


# ---------------------------------------------------------------------------
# 资产 4 · 豺狼人掠夺者（暖赭毛 / 2.06 m / bulk 1.22 / 1.45 m 巨剑）
# ---------------------------------------------------------------------------

def build_raider(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 1.22
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=5, paw_wraps=True, back_hump=True,
                  **_eyes_opts(spec, B)))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "raider_iron_helm", pal, mats=mats, hb=hb, bulk=B, top_z=top_z), "head"))

    # ---- 双肩：超大尖刺毛铁护肩 ----
    for side in ("L", "R"):
        extras.append((P.build_gnoll_pauldron(
            "dualspiked_fur_iron", side, pal, mats=mats,
            arm_pt=rp["upperarm_%s" % side]["head"], scale=1.06),
            "upperarm_" + side))

    # ---- 右手：1.45 m 巨型弯刃巨剑 ----
    def w_greatsword(arm_s):
        m = R.weapon_world_matrix(arm_s, "weapon_R", (0.20, 0.38, 0.902),
                                  up_hint=(0.0, 1.0, 0.0))
        return P.build_gnoll_weapon("savage_greatsword", pal, mats=mats,
                                    matrix=m, total=1.45), "weapon_R"

    weapons.append(w_greatsword)

    # ---- 腰挂战利品头骨（+4cm 间隙）----
    extras.append((P.build_gnoll_prop(
        "trophy_skull", pal, mats=mats,
        at=(0.236 * B, 0.290 * B, rp["hips"]["head"].z + 0.012),
        rot=(0, 0, 26), scale=1.05), "hips"))
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


# ---------------------------------------------------------------------------
# 资产 5 · 豺狼人萨满（冷灰毛 / 1.86 m / 鹿角冠 / 1.98 m 骷髅图腾杖）
# ---------------------------------------------------------------------------

def build_shaman(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 0.92
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=2, paw_wraps=False, back_hump=False,
                  **_eyes_opts(spec, B)))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    # ---- 鹿角冠 + 部落羽（头饰顶到 head_top）----
    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "shaman_antler_crown", pal, mats=mats, hb=hb, bulk=B, top_z=top_z),
        "head"))
    # ---- 部落皮布披肩 + 骨饰项链 ----
    extras.append((P.build_gnoll_mantle(
        "tribal_shawl", pal, mats=mats, rp=rp, bulk=B), "chest"))

    # ---- 右手：1.98 m 发光骷髅图腾杖（晶体走 自发光 槽）----
    def w_staff(arm_s):
        m = R.weapon_world_matrix(arm_s, "weapon_R", (0.06, 0.10, 0.993),
                                  up_hint=(0.0, 1.0, 0.0))
        return P.build_gnoll_weapon("skull_totem_staff", pal, mats=mats,
                                    matrix=m, total=1.98), "weapon_R"

    weapons.append(w_staff)
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


# ---------------------------------------------------------------------------
# 资产 6 · 豺狼人酋长（暗老兵毛 / 2.22 m / bulk 1.30 / 铁骨王冠 + 背旗）
# ---------------------------------------------------------------------------

def build_chieftain(mats, arm, rp, spec):
    import wi_parts as P
    import wi_rig_utils as R
    pal = _pal(spec["palette"])
    B = 1.30
    parts = P.build_mc_gnoll_base(
        height_target=spec["height"], bulk_scale=B, palette=pal,
        donor_bones=rp, mats=mats, arm=arm,
        opts=dict(mane=5, paw_wraps=True, back_hump=True,
                  **_eyes_opts(spec, B, fang_r=0.026)))
    head_top = parts.pop("__head_top__", None)
    hb = rp["head"]["head"]
    extras, weapons = [], []

    # ---- 铁骨王冠 + 巨型弯骨角 ----
    top_z = hb.z + P.GNOLL_HEAD_OFFSET[2] + spec["head_top"]
    extras.append((P.build_gnoll_headgear(
        "chieftain_warlord_crown", pal, mats=mats, hb=hb, bulk=B,
        top_z=top_z), "head"))
    # ---- 狼皮披肩 + 队色战披 ----
    extras.append((P.build_gnoll_mantle(
        "wolf_pelt_crimson", pal, mats=mats, rp=rp, bulk=B), "chest"))

    # ---- 非对称史诗护肩：一侧兽颅、一侧阶梯尖铁 ----
    extras.append((P.build_gnoll_pauldron(
        "beast_skull", "L", pal, mats=mats,
        arm_pt=rp["upperarm_L"]["head"], scale=1.10), "upperarm_L"))
    extras.append((P.build_gnoll_pauldron(
        "tiered_spiked_iron", "R", pal, mats=mats,
        arm_pt=rp["upperarm_R"]["head"], scale=1.10), "upperarm_R"))

    # ---- 背挂双面部落战旗（绑 chest，从肩后升起、向外张）----
    extras.append((P.build_gnoll_prop(
        "war_banner", pal, mats=mats,
        at=(0.0, -0.286 * B * 0.86, rp["chest"]["tail"].z - 0.070),
        rot=(0, 0, 0), scale=1.10), "chest"))

    # ---- 腰挂战利品头骨 ----
    extras.append((P.build_gnoll_prop(
        "trophy_skull", pal, mats=mats,
        at=(-0.250 * B, 0.300 * B, rp["hips"]["head"].z + 0.014),
        rot=(0, 0, -24), scale=1.10), "hips"))

    # ---- 左手：尖刺铁爪手甲（绑 hand_L，无盾）----
    hl = rp["hand_L"]["head"]
    ht = rp["hand_L"]["tail"]
    extras.append((P.build_gnoll_prop(
        "claw_gauntlet", pal, mats=mats,
        at=((hl.x + ht.x) * 0.5, (hl.y + ht.y) * 0.5 + 0.020,
            (hl.z + ht.z) * 0.5),
        rot=(-104, 0, 0), scale=1.06), "hand_L"))

    # ---- 右手：1.68 m 酋长巨战斧 ----
    def w_greataxe(arm_s):
        m = R.weapon_world_matrix(arm_s, "weapon_R", (0.16, 0.40, 0.902),
                                  up_hint=(0.0, 1.0, 0.0))
        return P.build_gnoll_weapon("warlord_great_axe", pal, mats=mats,
                                    matrix=m, total=1.68), "weapon_R"

    weapons.append(w_greataxe)
    return {"parts": parts, "extras": extras, "weapons": weapons,
            "head_top": head_top}


BUILDERS = {
    "豺狼人战士": build_warrior,
    "豺狼人斥候": build_scout,
    "豺狼人哨兵": build_sentry,
    "豺狼人掠夺者": build_raider,
    "豺狼人萨满": build_shaman,
    "豺狼人酋长": build_chieftain,
}


# ---------------------------------------------------------------------------
# 度量（与 wi_qc_validator 同口径）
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
    """导出前硬断言：0 细分、100% 平面着色（glTF 一圈导回来所有面都会变 smooth）。"""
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


def measure_shield_normal(objs, arm, bone="shield_L"):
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
    import numpy as np
    pts = _np_points(objs, arm, bone)
    if pts is None or len(pts) < 2:
        return None
    d2 = ((pts[:, None, :] - pts[None, :, :]) ** 2).sum(axis=-1)
    return float(np.sqrt(d2.max()))


def measure_grip(objs, arm, bone="weapon_R"):
    """握点锁：兵器顶点组到该骨 pose head 的最近顶点距离（m）。"""
    import wi_rig_utils as R
    return R.grip_lock_distance(objs, arm, bone, "idle", 0)


# ---------------------------------------------------------------------------
# Blender 段：建模 + 导出
# ---------------------------------------------------------------------------

def main_blender(asset: str, out_glb: str, donor: str, report: str = "") -> int:
    import wi_rig_utils as R
    import wi_parts as P
    import wi_studio as W

    spec = SPECS[asset]
    bpy.context.scene.render.fps = 30
    R.clean_scene()

    rig = R.load_donor_rig(donor)
    arm = rig["armature"]
    R.reset_pose(arm)
    print("[gen] 借壳 %d 骨 / %d 动作（已复位 rest）" % (rig["bones"], rig["anims"]))
    assert rig["bones"] == spec["expect_bones"], \
        "骨骼数 %d ≠ %d" % (rig["bones"], spec["expect_bones"])
    assert rig["anims"] == spec["expect_anims"], \
        "动作数 %d ≠ %d" % (rig["anims"], spec["expect_anims"])

    rp = P.rig_points(arm)
    mats = R.create_palette_materials(team_hex=TEAM_HEX, trim_hex=TRIM_HEX,
                                      emission_hex=spec["eye_hex"],
                                      emission_strength=spec["eye_emit"])
    print("[gen] 材质槽：%s（自发光 %s @ %.1f）"
          % ("/".join(sorted(mats)), spec["eye_hex"], spec["eye_emit"]))

    pack = BUILDERS[asset](mats, arm, rp, spec)
    parts, extras, weapons = pack["parts"], pack["extras"], pack["weapons"]
    head_top = pack["head_top"]

    pairs = [(bone, b) for bone, b in parts.items()]
    pairs += [(bone, b) for b, bone in extras]
    body_objs, used = [], []
    for bone, b in pairs:
        if not getattr(b, "_faces", None):
            continue
        obj = b.build()
        body_objs.append(obj)
        used.append((bone, obj.name, R.tris_of(obj)))

    style = assert_style(body_objs)
    print("[gen] 导出前：%d 面 / %d 平滑 / 细分 %s"
          % (style["faces"], style["smooth_faces"], style["subsurf"] or "无"))
    assert style["smooth_faces"] == 0, "存在平滑着色面：%d" % style["smooth_faces"]
    assert not style["subsurf"], "存在细分修改器：%s" % style["subsurf"]

    # ---- 等比缩放：把 Donor 尺度的几何缩到 SPEC 身高 ----
    bm1 = measure(body_objs)
    h1 = bm1["max_z"] - bm1["min_z"]
    k = float(spec["height"]) / max(h1, 1e-6)
    print("[gen] Donor 尺度身高 %.4f m → 目标 %.3f m → k=%.5f"
          % (h1, spec["height"], k))
    P.scale_armature_rest(arm, k)
    P.scale_mesh_verts(body_objs, k)

    # ---- 兵器：在**缩放之后**才建（局部尺寸 = 成品尺寸，不吃 k）----
    w_objs = []
    for factory in weapons:
        b, bone = factory(arm)
        obj = b.build()
        w_objs.append((bone, obj))
        used.append((bone, obj.name, R.tris_of(obj)))

    objs = body_objs + [o for _b, o in w_objs]
    for obj, (bone, _n, _t) in zip(objs, used):
        R.bind_part_rigid(obj, arm, bone)

    if os.environ.get("WI_BBOX"):
        for bone, name, _t in used:
            o = bpy.data.objects.get(name)
            if o is None:
                continue
            bb = R.bounds_info([o])
            print("[bbox] %-14s %-26s X %+.3f..%+.3f  Y %+.3f..%+.3f  Z %+.3f..%+.3f"
                  % (bone, name, bb["lo"][0], bb["hi"][0], bb["lo"][1],
                     bb["hi"][1], bb["lo"][2], bb["hi"][2]))

    for bone, name, n in sorted(used, key=lambda t: -t[2])[:16]:
        print("[gen] %-14s %-26s %5d tri" % (bone, name, n))

    m = measure(objs)
    bm = measure(body_objs)
    m["body_h"] = bm["max_z"] - bm["min_z"]
    m["scale_k"] = round(k, 5)
    m["head_top_design"] = round(head_top or 0.0, 4)
    m["bones_n"] = rig["bones"]
    m["anims_n"] = rig["anims"]
    m["eye_hex"] = spec["eye_hex"]
    m["eye_emit"] = spec["eye_emit"]
    print("[gen] %s  tris=%d  %.3f×%.3f×%.3fm  身高 %.3fm  min_z=%.4f  "
          "team=%.1f%% (team %.1f + trim %.1f)  slots=%s"
          % (asset, m["tris"], m["dims"][0], m["dims"][1], m["dims"][2],
             m["body_h"], m["min_z"], m["team_pct"], m["team_only_pct"],
             m["trim_pct"], "/".join(m["slots"])))

    # ---- 硬断言 ①：脚必须踩在 z=0 ----
    assert abs(m["min_z"]) <= 0.02, "min_z=%.4f 不在 ±2cm：脚没落地" % m["min_z"]
    # ---- 硬断言 ②：队色面积 ----
    ratio = m["team_pct"] / 100.0
    assert 0.05 <= ratio <= 0.22, "队色 %.1f%% 不在 [5%%, 22%%]" % m["team_pct"]
    # ---- 硬断言 ③：面数 ----
    assert m["tris"] <= 3800, "面数 %d 超 3800" % m["tris"]
    # ---- 硬断言 ④：六个材质槽只能是规范四槽 ----
    bad_slots = [s for s in m["slots"]
                 if s not in ("主体", "team", "team_trim", "自发光")]
    assert not bad_slots, "非法材质槽：%s" % bad_slots
    assert "自发光" in m["slots"], "缺 自发光 槽（发光兽眼没上）"

    # ---- 硬断言 ⑤：盾必须立着 ----
    if spec.get("shield_upright"):
        n = measure_shield_normal(objs, arm, "shield_L")
        assert n is not None, "找不到 shield_L 骨上的几何"
        m["shield_normal"] = [round(v, 4) for v in n]
        print("[gen] 盾面法线（idle f0 世界） = (%+.3f, %+.3f, %+.3f)  Z 门槛 -0.25"
              % (n[0], n[1], n[2]))
        assert n[2] > -0.25, ("盾面朝下：normal_z=%.3f（要求 > -0.25）"
                              % n[2])
    else:
        m["shield_normal"] = None

    # ---- 硬断言 ⑥：兵器全长 ----
    m["weapon_lens"] = {}
    for bn in ("weapon_R", "weapon_L"):
        if any(o.vertex_groups.get(bn) is not None for o in objs):
            L = measure_weapon_len(objs, arm, bn)
            if L:
                m["weapon_lens"][bn] = round(L, 4)
    if spec.get("weapon_len"):
        lo, hi = spec["weapon_len"]
        L = measure_weapon_len(objs, arm, "weapon_R")
        assert L is not None, "找不到 weapon_R 骨上的几何"
        m["weapon_len"] = round(L, 4)
        print("[gen] 兵器全长（idle f0 世界）= %.4f m  区间 [%.2f, %.2f]"
              % (L, lo, hi))
        assert lo <= L <= hi, "兵器长 %.3f m 不在 [%.2f, %.2f]" % (L, lo, hi)
    else:
        m["weapon_len"] = None

    # ---- 硬断言 ⑦：握点锁（WEAPON_GRIP_LOCK ≤ 0.04 m）----
    m["grip"] = {}
    for bn in ("weapon_R", "weapon_L"):
        gd = measure_grip(objs, arm, bn)
        if gd is not None:
            m["grip"][bn] = round(gd, 4)
            print("[gen] 握点锁 %-9s 最近顶点 → 骨 head = %.4f m（门槛 0.040）"
                  % (bn, gd))
            assert gd <= 0.04, "%s 握点锁 %.4f m > 0.04 m：兵器没在手里" % (bn, gd)

    R.reset_pose(arm)   # 握点锁把骨架停在 idle f0，导出前必须回 rest
    info = R.export_clean_glb(arm, objs, out_glb, donor, mesh_name=asset)
    print("[gen] 导出 %s（%d tri，%.1f KB）"
          % (out_glb, info["tris"], info["size"] / 1024.0))

    if report:
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(json.dumps(
            {"asset": asset, "glb": out_glb, "metrics": m, "style": style,
             "donor": os.path.basename(donor),
             "parts": [{"bone": b, "obj": n, "tris": t}
                       for b, n, t in sorted(used, key=lambda x: -x[2])]},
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


def one_asset(asset: str, cfg: dict, exe: str, do_icon=True, do_qc=True) -> dict:
    spec = SPECS[asset]
    glb = str(wi_env.resolve(spec["glb"]))
    icon = str(wi_env.resolve(spec["icon"]))
    qc = str(wi_env.resolve(spec["qc"]))
    donor = str(wi_env.resolve(cfg["assets"][spec["donor"]]))
    rep = str(_ROOT / "_temp_qc" / ("gen_" + asset + ".json"))
    Path(glb).parent.mkdir(parents=True, exist_ok=True)
    Path(icon).parent.mkdir(parents=True, exist_ok=True)

    print("\n=== [1/3] 建模 %s ===" % asset, flush=True)
    rc, so, se = run_blender(Path(__file__).resolve(),
                             ["--asset", asset, "--blender-stage",
                              "--out", glb, "--donor", donor,
                              "--report", rep], exe)
    print(so)
    if rc != 0 or "Traceback" in (se or "") or not os.path.exists(glb):
        print((se or "")[-3000:])
        return {"asset": asset, "stage": "gen", "rc": rc, "ok": False}

    out = {"asset": asset, "glb": glb, "icon": icon, "qc": qc,
           "report": rep, "ok": True, "facing": spec["facing"]}
    out["metrics"] = json.loads(Path(rep).read_text(encoding="utf-8"))["metrics"]

    if do_qc:
        print("\n=== [2/3] 门禁 %s ===" % asset, flush=True)
        qc_args = ["--glb", glb, "--kind", spec["cat"], "--normalize",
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
        try:
            qj = json.loads(Path(qc).with_suffix(".json").read_text("utf-8"))
            out["qc_checks"] = {c["id"]: c for c in qj["checks"]}
            out["qc_result"] = qj["result"]
        except Exception:
            out["qc_result"] = "?"

    if do_icon:
        print("\n=== [3/3] 头像图标 %s ===" % asset, flush=True)
        ic_args = ["--glb", glb, "--out", icon, "--mode", "headshot",
                   "--facing", spec["facing"], "--faction", spec["faction"],
                   "--size", "256"]
        if spec.get("head_fill"):
            ic_args += ["--head_fill", str(spec["head_fill"])]
        if spec.get("top_margin"):
            ic_args += ["--top_margin", str(spec["top_margin"])]
        rc, so, se = run_blender(
            Path(_ROOT / "工具与脚本" / "studio" / "wi_studio.py"),
            ic_args, exe)
        print(so)
        if rc != 0 or "Traceback" in (se or ""):
            print((se or "")[-2000:])
            out["ok"] = False
            out["icon_fail"] = True
    return out


def _fmt_row(r):
    m = r.get("metrics") or {}
    qc = r.get("qc_checks") or {}
    grip = m.get("grip") or {}
    gl = grip.get("weapon_R") if grip.get("weapon_R") is not None else grip.get("weapon_L")
    if gl is None:
        gl = max([v for v in grip.values()] or [0.0])
    wl = m.get("weapon_len")
    if wl is None:
        lens = m.get("weapon_lens") or {}
        wl = max(lens.values()) if lens else None
    sn = m.get("shield_normal")
    status = "PASS" if r.get("ok") else "FAIL"
    return ("| %s | %5d | %.3f m | %s | %.3f m | %s | %.1f%% | %s | %d/%d | %-5s | %s |"
            % (r["asset"], m.get("tris", 0), m.get("body_h", 0.0),
               ("%.3f m" % wl) if wl else "—",
               gl or 0.0,
               ("%+.3f" % sn[2]) if sn else "—",
               m.get("team_pct", 0.0),
               m.get("eye_hex", "—"),
               m.get("bones_n", 0) or 0, m.get("anims_n", 0) or 0,
               r.get("facing", "?"), status))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="all", choices=list(ORDER) + ["all"])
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

    print("\n" + "=" * 148)
    print("| 资产 | 三角面 | 身高 | 兵器全长 | 握持距 | 盾面 Nz | 队色 | 眼自发光 | "
          "骨/动作 | 朝向 | 门禁 |")
    print("|" + "-" * 146 + "|")
    all_ok = True
    for r in results:
        if r.get("stage"):
            print("| %s | 建模失败 rc=%s |" % (r["asset"], r["rc"]))
            all_ok = False
            continue
        all_ok = all_ok and r.get("ok", False)
        print(_fmt_row(r))
    print("=" * 148)
    print("总计 %d 件 · %d PASS · %d FAIL"
          % (len(results), sum(1 for r in results if r.get("ok")),
             sum(1 for r in results if not r.get("ok"))))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
