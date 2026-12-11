# -*- coding: utf-8 -*-
"""tpl_训练假人.py —— 批量发生器的**可运行模板**（也是模块化底座的自证）。

这一份不是为了交付"训练假人"这个资产，而是把"接一座新资产"的完整骨架钉下来：

    clean_scene → load_donor_rig（借壳） → create_palette_materials
      → wi_parts 拼几何 → bind_part_rigid（一块一骨） → export_clean_glb
      → wi_qc_validator 复核

复制这份改名，只改 `build_parts()` 里的几何，就是一台新的发生器。
它跑得通，说明 wi_rig_utils + wi_parts 的接口是自洽的、能独立复用的。

用法（系统 Python，会自动拉起 Blender）：
    python 工具与脚本/generators/tpl_训练假人.py
    python 工具与脚本/generators/tpl_训练假人.py --out _temp_qc/tpl_训练假人.glb
"""

from __future__ import annotations

import argparse
import os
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
    _IN_BPY = True
except Exception:
    _IN_BPY = False

# 设计参数（改这里就能换体型）
PLINTH_W = 0.46
PLINTH_H = 0.10
POST_W = 0.085
BODY_Z0, BODY_Z1 = 0.62, 1.16      # 躯干
BODY_W, BODY_D = 0.40, 0.24
HEAD_Z0, HEAD_Z1 = 1.19, 1.40      # 头
HEAD_W = 0.19
BAR_Z = 1.02                       # 横杆
BAR_LEN = 0.78


def build_parts(mats):
    """几何即代码。返回 [(Builder, 骨骼名)] —— 一块一骨，绝不混合权重。"""
    import wi_parts as P

    out = []

    # 1) 底座 —— 跟 hips
    b = P.Builder("dummy_base", mats=mats)
    b.prism(6, PLINTH_W * 0.5, 0.0, PLINTH_H, phase=0.5236,
            zone=P.MAT_MAIN, color=(0.30, 0.28, 0.26))
    # 底座顶上盖一枚小队徽（不要做整圈色环：实心环的顶面会按整块面积计入队色）
    b.prism(6, PLINTH_W * 0.20, PLINTH_H, PLINTH_H + 0.006, phase=0.5236,
            zone=P.MAT_TRIM)
    out.append((b, "hips"))

    # 2) 立柱 —— 跟 spine
    b = P.Builder("dummy_post", mats=mats)
    b.box_z(POST_W, POST_W, PLINTH_H, BAR_Z + 0.14, zone=P.MAT_MAIN,
            color=(0.31, 0.22, 0.14))
    out.append((b, "spine"))

    # 3) 躯干（草包）—— 跟 chest
    b = P.Builder("dummy_torso", mats=mats)
    b.box_z(BODY_W, BODY_D, BODY_Z0, BODY_Z1, zone=P.MAT_MAIN,
            color=(0.52, 0.44, 0.27))
    # 两道队色薄壁绑带（规范：一件队色横线不超过两道）
    for z in (BODY_Z0 + 0.09, BODY_Z1 - 0.12):
        b.band(BODY_W, BODY_D, z, z + 0.024, thick=0.005, zone=P.MAT_TEAM)
    # 胸口准心（trim 细条）
    b.box_z(0.12, BODY_D * 0.5, BODY_Z0 + 0.24, BODY_Z0 + 0.26,
            zone=P.MAT_TRIM)
    b.box_z(0.014, BODY_D * 0.5, BODY_Z0 + 0.14, BODY_Z0 + 0.36,
            zone=P.MAT_TRIM)
    out.append((b, "chest"))

    # 4) 头 —— 跟 head
    b = P.Builder("dummy_head", mats=mats)
    b.box_z(HEAD_W, HEAD_W, HEAD_Z0, HEAD_Z1, zone=P.MAT_MAIN,
            color=(0.50, 0.42, 0.26))
    b.band(HEAD_W, HEAD_W, HEAD_Z0 + 0.015, HEAD_Z0 + 0.033,
           thick=0.005, zone=P.MAT_TRIM)
    # 眼睛用压暗块，别用整面自发光（图标尺度会糊成一片）
    for sx in (-1, 1):
        b.box(0.035, 0.012, 0.028, at=(sx * 0.045, -HEAD_W * 0.5 - 0.004,
                                       HEAD_Z1 - 0.075),
              zone=P.MAT_MAIN, color=(0.06, 0.05, 0.05))
    out.append((b, "head"))

    # 5) 横杆 —— 跟 chest（假人的"手臂"不动，绑胸口即可）
    b = P.Builder("dummy_bar", mats=mats)
    b.box(BAR_LEN, 0.075, 0.075, at=(0, 0, BAR_Z), zone=P.MAT_MAIN,
          color=(0.31, 0.22, 0.14))
    # 杆端队色箍（薄壁，不用实心块）
    for sx in (-1, 1):
        b.band(0.075, 0.075, BAR_Z - 0.032, BAR_Z + 0.032, thick=0.004,
               at=(sx * (BAR_LEN * 0.5 - 0.05), 0, 0), zone=P.MAT_TEAM)
    out.append((b, "chest"))

    return out


def main_blender(out_path: str, donor: str) -> int:
    import wi_rig_utils as R
    import wi_qc_validator as QCV

    bpy.context.scene.render.fps = 30
    R.clean_scene()

    rig = R.load_donor_rig(donor)
    arm = rig["armature"]
    print("[tpl] 借壳：%d 骨 / %d 动画" % (rig["bones"], rig["anims"]))

    mats = R.create_palette_materials(team_hex=R.TEAM_BLUE,
                                      trim_hex=R.TRIM_GOLD)
    objs = []
    total = 0
    for builder, bone in build_parts(mats):
        obj = builder.build()
        R.bind_part_rigid(obj, arm, bone)
        n = P_tris(obj)
        total += n
        objs.append(obj)
        print("[tpl] %-14s → %-8s tris=%d" % (obj.name, bone, n))

    out = Path(out_path)
    # 注意：export_clean_glb 内部会 join，join 之后 objs 里的引用就失效了，
    # 所以面数必须**在这里先用掉**，别等导出后再去问对象。
    info = R.export_clean_glb(arm, objs, out, donor, mesh_name="训练假人")
    print("[tpl] 导出 %s（%d tri，%.1f KB）"
          % (out.name, info["tris"], info["size"] / 1024.0))

    # 复核：交给原版校验器（现在它是唯一口径），只跑门禁不渲四宫格。
    # 注意 --normalize 语义：模板产出的件本来就是平面着色，这里带上是"管线内部口径"。
    out_qc = str(out.with_name(out.stem + "_qc.png"))
    return QCV.run(str(out), "unit_mc", out_qc, None, no_sheet=True, normalize=True)


def P_tris(o):
    o.data.calc_loop_triangles()
    return len(o.data.loop_triangles)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_temp_qc/tpl_训练假人.glb")
    ap.add_argument("--donor", default="")
    ap.add_argument("--blender-stage", action="store_true")
    args = ap.parse_args(
        wi_env.script_args() if (_IN_BPY and "--" in sys.argv) else sys.argv[1:])

    cfg = wi_env.load_config()
    donor = args.donor or str(wi_env.resolve(cfg["assets"]["donor_infantry"]))
    out = str(wi_env.resolve(args.out))
    Path(out).parent.mkdir(parents=True, exist_ok=True)

    if _IN_BPY:
        try:
            return main_blender(out, donor)
        except Exception:
            import traceback
            traceback.print_exc()
            return 4

    exe = wi_env.find_blender()
    if not exe:
        print("找不到 Blender")
        return 2
    rc, so, se = wi_env.run_in_blender(
        Path(__file__).resolve(),
        ["--out", out, "--donor", donor, "--blender-stage"], exe=exe, timeout=900)
    import re
    noise = re.compile(r"^\s*\d\d:\d\d:\d\d \| INFO:|^Blender \d|^Read prefs|"
                       r"^found bundled|^Info: |^Warning: |^Saved:|^Fra:|"
                       r"^Time:|^Blender quit|\|\s*(render|Saved|Fra:|Time:)\b")
    print("\n".join(l for l in (so or "").splitlines()
                    if l.strip() and not noise.search(l)))
    if rc != 0 or "Traceback" in (se or ""):
        print((se or "")[-2500:])
        return rc or 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
