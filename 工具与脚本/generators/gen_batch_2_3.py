# -*- coding: utf-8 -*-
"""gen_batch_2_3.py —— 战争原岛 Batch 2.3：十只元素史莱姆（水/叶/岩 × 小中大 + 老大）。

一条命令跑完十件资产的「建模 → 导出 → 门禁 → War3 半身特写头像 → 四宫格」：

    python 工具与脚本/generators/gen_batch_2_3.py --asset all
    python 工具与脚本/generators/gen_batch_2_3.py --asset 小型史莱姆_水 --no-icon
    python 工具与脚本/generators/gen_batch_2_3.py --clean-only     # 只清场

在 Blender 里（脚本自举的第二段）：

    blender -b --factory-startup --python gen_batch_2_3.py -- \\
        --asset 小型史莱姆_水 --blender-stage --out <glb> --report <json>

本批的六条铁律（每条都对应一次返工）
------------------------------------------------
1. **三槽不是四槽**：主体（不透明脸/叶/岩刺/王冠）/ 主体_透明（胶体壳）/ 自发光（气泡/核/瞳）。
   壳的顶点色必须纯白 —— glTF 里 COLOR_0 会无条件乘进 baseColorFactor。
2. **壳必须 BLEND + 背面剔除**：Alpha 0.65 / Roughness 0.20 / Specular 0.65。
   导出后 `alphaMode=BLEND` 且**不写** doubleSided，Forward+ 里才不闪。
3. **3 骨 5 动作**：root（零位移）/ body_squash（壳+脸+顶件）/ core_float（体内件），
   idle 第 0 帧必须 (1,1,1) 中立 —— 半身特写锁死这一帧。
4. **每只都必须有眼睛和嘴**：眼在 0.56~0.68H，嘴在 0.34~0.46H，嘴是真凹腔（棱台）+ 唇沿。
5. **顶元素签名**：水=水滴冠 / 叶=顶芽 / 岩=晶棱 / 老大=金铁王冠。顶件净高决定取景顶界。
6. **低模纪律**：0 SUBSURF、100% 平面着色、tris ≤ 1500、min_z ∈ ±2cm。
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

ROOT = _ROOT

#: 并排对照基准（四宫格第 4 格）
BENCH_GLB = "单位/联盟/联盟步兵/方块人_联盟步兵.glb"

# ---------------------------------------------------------------------------
# 十件资产规格
# ---------------------------------------------------------------------------

SPECS = {
    "小型史莱姆_水": dict(
        title="Small Water Slime — Round Gem Drop",
        element="water", tier="small", size=(0.88, 0.76, 0.88),
        facing="left", faction="slime_water", glow="#A8F2FF", emit=3.0,
        jelly="#3AA8E8",
        glb="敌人/史莱姆/模型/小型史莱姆_水.glb",
        icon="敌人/史莱姆/图标/小型史莱姆_水.png",
        qc="_temp_qc/qc_小型史莱姆_水.png",
        brief="圆润宝石体 + 水裙 + 3 颗发光气泡 + 小嘴",
    ),
    "小型史莱姆_树叶": dict(
        title="Small Leaf Slime — Crisp Cube Sprout",
        element="leaf", tier="small", size=(0.88, 0.76, 0.88),
        facing="right", faction="slime_leaf", glow="#9BFF5E", emit=3.2,
        jelly="#4E9E3C",
        glb="敌人/史莱姆/模型/小型史莱姆_树叶.glb",
        icon="敌人/史莱姆/图标/小型史莱姆_树叶.png",
        qc="_temp_qc/qc_小型史莱姆_树叶.png",
        brief="脆方块 + 体内 3 片悬浮叶 + 双叶顶芽",
    ),
    "小型史莱姆_岩石": dict(
        title="Small Rock Slime — Chipped Block",
        element="rock", tier="small", size=(0.90, 0.78, 0.90),
        facing="left", faction="slime_rock", glow="#FF9D3B", emit=3.2,
        jelly="#7D8288",
        glb="敌人/史莱姆/模型/小型史莱姆_岩石.glb",
        icon="敌人/史莱姆/图标/小型史莱姆_岩石.png",
        qc="_temp_qc/qc_小型史莱姆_岩石.png",
        brief="凿面方块 + 4 根表面岩刺 + 小琥珀核",
    ),
    "中型史莱姆_水": dict(
        title="Medium Water Slime — Plump Dome",
        element="water", tier="medium", size=(1.32, 1.14, 1.32),
        facing="right", faction="slime_water", glow="#A8F2FF", emit=3.0,
        jelly="#3AA8E8",
        glb="敌人/史莱姆/模型/中型史莱姆_水.glb",
        icon="敌人/史莱姆/图标/中型史莱姆_水.png",
        qc="_temp_qc/qc_中型史莱姆_水.png",
        brief="圆润穹顶 + 斜眼坏笑 + 发光水核 + 6 气泡 + 侧面水珠",
    ),
    "中型史莱姆_树叶": dict(
        title="Medium Leaf Slime — Interior Foliage",
        element="leaf", tier="medium", size=(1.32, 1.14, 1.32),
        facing="left", faction="slime_leaf", glow="#9BFF5E", emit=3.2,
        jelly="#4E9E3C",
        glb="敌人/史莱姆/模型/中型史莱姆_树叶.glb",
        icon="敌人/史莱姆/图标/中型史莱姆_树叶.png",
        qc="_temp_qc/qc_中型史莱姆_树叶.png",
        brief="脆方块 + 坏笑 + 5 片体内叶/枝 + 三叶顶芽",
    ),
    "中型史莱姆_岩石": dict(
        title="Medium Rock Slime — Jagged Bruiser",
        element="rock", tier="medium", size=(1.35, 1.16, 1.35),
        facing="right", faction="slime_rock", glow="#FF9D3B", emit=3.2,
        jelly="#7D8288",
        glb="敌人/史莱姆/模型/中型史莱姆_岩石.glb",
        icon="敌人/史莱姆/图标/中型史莱姆_岩石.png",
        qc="_temp_qc/qc_中型史莱姆_岩石.png",
        brief="重凿方体 + 锯齿坏笑 + 7 根外伸岩刺 + 琥珀核",
    ),
    "大型史莱姆_水": dict(
        title="Large Water Slime — Wave-Skirt Dome",
        element="water", tier="large", size=(1.88, 1.58, 1.88),
        facing="left", faction="slime_water", glow="#A8F2FF", emit=3.0,
        jelly="#3AA8E8",
        glb="敌人/史莱姆/模型/大型史莱姆_水.glb",
        icon="敌人/史莱姆/图标/大型史莱姆_水.png",
        qc="_temp_qc/qc_大型史莱姆_水.png",
        brief="巨浪裙穹顶 + 咆哮嘴 + 冰青发光瞳 + 巨水核 + 9 气泡",
    ),
    "大型史莱姆_树叶": dict(
        title="Large Leaf Slime — Terraced Canopy",
        element="leaf", tier="large", size=(1.88, 1.58, 1.88),
        facing="right", faction="slime_leaf", glow="#9BFF5E", emit=3.2,
        jelly="#4E9E3C",
        glb="敌人/史莱姆/模型/大型史莱姆_树叶.glb",
        icon="敌人/史莱姆/图标/大型史莱姆_树叶.png",
        qc="_temp_qc/qc_大型史莱姆_树叶.png",
        brief="三层厚台阶 + 藤牙咆哮嘴 + 荧光瞳 + 体内枝干 8 叶 + 五叶冠",
    ),
    "大型史莱姆_岩石": dict(
        title="Large Rock Slime — Monolithic Spike Block",
        element="rock", tier="large", size=(1.92, 1.62, 1.92),
        facing="left", faction="slime_rock", glow="#FF9D3B", emit=3.2,
        jelly="#5E646B",
        glb="敌人/史莱姆/模型/大型史莱姆_岩石.glb",
        icon="敌人/史莱姆/图标/大型史莱姆_岩石.png",
        qc="_temp_qc/qc_大型史莱姆_岩石.png",
        brief="独石方体 + 岩牙咆哮嘴 + 琥珀瞳 + 11 根巨岩刺 + 熔岩核",
    ),
    "史莱姆老大": dict(
        title="Slime Boss — Emerald Warlord with Golden Crown",
        element="boss", tier="boss", size=(2.45, 2.08, 2.45),
        facing="left", faction="slime_boss", glow="#FFE047", emit=4.0,
        jelly="#2BA668",
        glb="敌人/史莱姆/模型/史莱姆老大.glb",
        icon="敌人/史莱姆/图标/史莱姆老大.png",
        qc="_temp_qc/qc_史莱姆老大.png",
        brief="皇家翡翠胶体 + 4 獠牙军阀巨口 + 金芒瞳 + 金铁王冠 + 双生核",
    ),
}

ORDER = ("小型史莱姆_水", "小型史莱姆_树叶", "小型史莱姆_岩石",
         "中型史莱姆_水", "中型史莱姆_树叶", "中型史莱姆_岩石",
         "大型史莱姆_水", "大型史莱姆_树叶", "大型史莱姆_岩石",
         "史莱姆老大")

#: 尺寸容差（脚本自己量出来的 bbox 与 SPEC 的偏差）
SIZE_TOL = 0.05


# ---------------------------------------------------------------------------
# STEP 0 · 清场（幂等覆盖，零重复）
# ---------------------------------------------------------------------------

def clean_slate(targets=None, verbose: bool = True) -> dict:
    """物理删掉上一轮的史莱姆产物：模型 / 图标 / QC 表 / 任何 *.raw.png。

    `targets` 只删这些资产的文件（`--asset X` 时不会顺手把别的九件删了）；
    传 None 时清全部十件。不建 v2/_old/backup。
    """
    killed = {"glb": [], "png": [], "raw": [], "json": []}
    dirs = [wi_env.resolve("敌人/史莱姆/模型"),
            wi_env.resolve("敌人/史莱姆/图标"),
            wi_env.qc_dir()]
    names = set(SPECS.keys()) if not targets else set(targets)
    for d in dirs:
        if not d.exists():
            continue
        for f in d.iterdir():
            if not f.is_file():
                continue
            stem = f.name.split(".")[0]
            if f.name.endswith(".raw.png") or stem in names or (
                    stem.startswith("qc_") and any(n in stem for n in names)) or (
                    stem.startswith("gen_") and any(n in stem for n in names)):
                try:
                    f.unlink()
                    key = ("raw" if f.name.endswith(".raw.png")
                           else "json" if f.suffix.lower() == ".json"
                           else "glb" if f.suffix.lower() == ".glb" else "png")
                    killed[key].append(f.name)
                except Exception as exc:
                    print("[clean] 删除失败 %s：%r" % (f.name, exc))
    if verbose:
        print("[clean] 清场 %d 件：%d glb / %d png / %d raw / %d json"
              % (len(names), len(killed["glb"]), len(killed["png"]),
                 len(killed["raw"]), len(killed["json"])))
    return killed


# ---------------------------------------------------------------------------
# 度量 / 断言（与门禁同口径）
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
    return {
        "tris": tris,
        "slots": sorted(area.keys()),
        "area": {k: round(v, 4) for k, v in area.items()},
        "area_total": round(tot, 4),
        "glow_pct": round(100.0 * area.get("自发光", 0.0) / tot, 2),
        "jelly_pct": round(100.0 * area.get("主体_透明", 0.0) / tot, 2),
        "dims": [hi[k] - lo[k] for k in range(3)],
        "min_z": lo[2],
        "max_z": hi[2],
        "center_xy": [(lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5],
    }


def assert_style(objs) -> dict:
    """导出前硬断言：0 细分、100% 平面着色（glTF 一圈导回来会丢这个真值）。"""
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


# ---------------------------------------------------------------------------
# Blender 段：建模 + 导出
# ---------------------------------------------------------------------------

def main_blender(asset: str, out_glb: str, report: str = "") -> int:
    import wi_rig_utils as R
    import wi_parts as P
    import wi_studio as W

    spec = SPECS[asset]
    W_, H_, D_ = (float(v) for v in spec["size"])
    bpy.context.scene.render.fps = 24
    R.clean_scene()

    pal = P.SLIME_PAL[spec["element"]]
    mats = R.create_slime_materials(spec["jelly"], spec["glow"], spec["emit"])
    print("[gen] 材质槽：%s（壳 %s a=%.2f / 自发光 %s @ %.1f）"
          % ("/".join(R.SLIME_SLOTS), spec["jelly"],
             mats[R.MAT_JELLY]["wi_alpha"], spec["glow"], spec["emit"]))

    pack = P.build_slime(spec["element"], spec["tier"], W_, H_, D_, mats)
    info = pack["info"]
    H_body = float(info["H_body"])

    rig = R.create_slime_rig_and_anims(H_body, W_, D_)
    arm = rig["armature"]
    assert rig["bones"] == 3, "骨骼数 %d ≠ 3" % rig["bones"]
    assert rig["anims"] == 5, "动作数 %d ≠ 5" % rig["anims"]

    objs, used = [], []
    for key, bone in (("body_squash", "body_squash"), ("core_float", "core_float")):
        b = pack[key]
        st = b.stats()
        if not st["tris"]:
            print("[gen] WARN %s 是空的（%s 只会有顶件）" % (key, asset))
            continue
        obj = b.build()
        R.bind_part_rigid(obj, arm, bone)
        objs.append(obj)
        used.append((bone, obj.name, R.tris_of(obj)))
        print("[gen] %-12s %-14s %5d tri  %s"
              % (bone, obj.name, st["tris"], st["faces_per_zone"]))

    style = assert_style(objs)
    print("[gen] 导出前：%d 面 / %d 平滑 / 细分 %s"
          % (style["faces"], style["smooth_faces"], style["subsurf"] or "无"))
    assert style["smooth_faces"] == 0, "存在平滑着色面：%d" % style["smooth_faces"]
    assert not style["subsurf"], "存在细分修改器：%s" % style["subsurf"]

    m = measure(objs)
    m["H_body"] = round(H_body, 4)
    m["H_total"] = round(float(info["H_total"]), 4)
    m["element"] = spec["element"]
    m["tier"] = spec["tier"]
    m["glow_hex"] = spec["glow"]
    m["emit"] = spec["emit"]
    m["bones_n"] = rig["bones"]
    m["anims_n"] = rig["anims"]
    print("[gen] %s  tris=%d  %.3f×%.3f×%.3fm  H_body=%.3f  min_z=%.4f  "
          "壳 %.1f%% / 发光 %.1f%%  slots=%s"
          % (asset, m["tris"], m["dims"][0], m["dims"][1], m["dims"][2],
             H_body, m["min_z"], m["jelly_pct"], m["glow_pct"],
             "/".join(m["slots"])))

    # ---- 硬断言 ----
    assert abs(m["min_z"]) <= 0.02, "min_z=%.4f 不在 ±2cm：没贴地" % m["min_z"]
    assert m["tris"] <= 1500, "面数 %d 超 1500" % m["tris"]
    want = [W_, D_, H_]
    bad = [("%s 实得 %.3f 目标 %.3f" % (ax, m["dims"][i], want[i]))
           for i, ax in enumerate("XYZ")
           if abs(m["dims"][i] - want[i]) / want[i] > SIZE_TOL]
    assert not bad, "尺寸偏差 > %.0f%%：%s" % (SIZE_TOL * 100, "；".join(bad))
    assert sorted(m["slots"]) == sorted(R.SLIME_SLOTS), \
        "材质槽必须正好是 %s：%s" % (R.SLIME_SLOTS, m["slots"])
    cen = max(abs(m["center_xy"][0]), abs(m["center_xy"][1]))
    assert cen <= 0.25, "占地中心偏 %.3f m" % cen

    # ---- 动作自检：idle f0 中立 + death 末帧压到 0.14 ----
    W.pose_armature(arm, ["idle"], 0.0)
    pb = arm.pose.bones["body_squash"]
    s0 = [round(float(v), 4) for v in pb.scale]
    print("[gen] idle f0  body_squash.scale = %s" % s0)
    assert max(abs(v - 1.0) for v in s0) <= 0.02, "idle f0 不是中立：%s" % s0
    W.pose_armature(arm, ["death"], 1.0)
    sd = [round(float(v), 4) for v in pb.scale]
    print("[gen] death 末帧 body_squash.scale = %s（世界 Z 应 ~0.14）" % sd)
    assert abs(sd[1] - 0.14) <= 0.02, "death 没压到 0.14：%s" % sd
    R.reset_pose(arm)
    for tr in arm.animation_data.nla_tracks:
        tr.mute = False

    info2 = R.export_clean_glb(arm, objs, out_glb,
                               str(wi_env.resolve(BENCH_GLB)), mesh_name=asset)
    print("[gen] 导出 %s（%d tri，%.1f KB）"
          % (out_glb, info2["tris"], info2["size"] / 1024.0))

    if report:
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text(json.dumps(
            {"asset": asset, "glb": out_glb, "metrics": m, "style": style,
             "brief": spec["brief"], "size_spec": list(spec["size"]),
             "parts": [{"bone": b, "obj": n, "tris": t} for b, n, t in used]},
            ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


# ---------------------------------------------------------------------------
# 系统 Python 段：编排 gen → qc → icon
# ---------------------------------------------------------------------------

_NOISE = re.compile(r"^\s*\d\d:\d\d:\d\d \| INFO:|^Blender \d|^Read prefs|"
                    r"^found bundled|^Info: |^Saved:|^Fra:|^Time:|^Blender quit|"
                    r"^(INFO|DEBUG) ")


def _clean(so: str) -> str:
    return "\n".join(l for l in (so or "").splitlines()
                     if l.strip() and not _NOISE.search(l))


def run_blender(script: Path, args, exe: str, timeout: int = 1200):
    rc, so, se = wi_env.run_in_blender(script, args, exe=exe, timeout=timeout)
    return rc, _clean(so), se


def one_asset(asset: str, cfg: dict, exe: str, do_icon=True, do_qc=True) -> dict:
    spec = SPECS[asset]
    glb = str(wi_env.resolve(spec["glb"]))
    icon = str(wi_env.resolve(spec["icon"]))
    qc = str(wi_env.resolve(spec["qc"]))
    rep = str(wi_env.qc_dir() / ("gen_" + asset + ".json"))
    Path(glb).parent.mkdir(parents=True, exist_ok=True)
    Path(icon).parent.mkdir(parents=True, exist_ok=True)

    print("\n=== [1/3] 建模 %s · %s ===" % (asset, spec["brief"]), flush=True)
    rc, so, se = run_blender(Path(__file__).resolve(),
                             ["--asset", asset, "--blender-stage",
                              "--out", glb, "--report", rep], exe)
    print(so)
    if rc != 0 or "Traceback" in (se or "") or not os.path.exists(glb):
        print((se or "")[-3000:])
        return {"asset": asset, "stage": "gen", "rc": rc, "ok": False}

    out = {"asset": asset, "glb": glb, "icon": icon, "qc": qc,
           "report": rep, "ok": True, "facing": spec["facing"],
           "faction": spec["faction"]}
    try:
        out["metrics"] = json.loads(Path(rep).read_text(encoding="utf-8"))["metrics"]
    except Exception:
        out["metrics"] = {}

    if do_qc:
        print("\n=== [2/3] 门禁 %s ===" % asset, flush=True)
        qc_args = ["--glb", glb, "--kind", "slime_mc", "--normalize",
                   "--ref", str(wi_env.resolve(BENCH_GLB)),
                   "--out_qc", qc,
                   "--report_json", str(Path(qc).with_suffix(".json"))]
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
        print("\n=== [3/3] 半身特写头像 %s ===" % asset, flush=True)
        ic_args = ["--glb", glb, "--out", icon, "--mode", "slime_portrait",
                   "--facing", spec["facing"], "--faction", spec["faction"],
                   "--size", "256"]
        rc, so, se = run_blender(
            Path(_ROOT / "工具与脚本" / "studio" / "wi_studio.py"),
            ic_args, exe, timeout=600)
        print(so)
        if rc != 0 or "Traceback" in (se or "") or not os.path.exists(icon):
            print((se or "")[-2000:])
            out["ok"] = False
            out["icon_fail"] = True
    return out


def _fmt_row(r):
    """验收表一行：| 资产 | 三角面 | 尺寸 X×H×Y | 骨/动作 | 材质槽 | 朝向 | 门禁 | 输出路径 |"""
    m = r.get("metrics") or {}
    d = m.get("dims") or [0, 0, 0]
    status = r.get("qc_result", "?")
    if not r.get("ok"):
        status = "FAIL"
    paths = "%s · %s · %s" % (r["glb"], r["icon"], r["qc"])
    try:
        paths = "%s · %s · %s" % (
            os.path.relpath(r["glb"], _ROOT).replace("\\", "/"),
            os.path.relpath(r["icon"], _ROOT).replace("\\", "/"),
            os.path.relpath(r["qc"], _ROOT).replace("\\", "/"))
    except Exception:
        pass
    return ("| %s | %5d | %.2f×%.2f×%.2f | %d/%d | %s | %-5s | %-4s | %s |"
            % (r["asset"], m.get("tris", 0), d[0], d[2], d[1],
               m.get("bones_n", 0) or 0, m.get("anims_n", 0) or 0,
               "/".join(R_SLOTS), r.get("facing", "?"), status, paths))


R_SLOTS = ("主体", "主体_透明", "自发光")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="all", choices=list(ORDER) + ["all"])
    ap.add_argument("--out", default="")
    ap.add_argument("--report", default="")
    ap.add_argument("--blender-stage", action="store_true")
    ap.add_argument("--no-icon", action="store_true")
    ap.add_argument("--no-qc", action="store_true")
    ap.add_argument("--clean-only", action="store_true")
    args = ap.parse_args(
        wi_env.script_args() if (_IN_BPY and "--" in sys.argv) else sys.argv[1:])

    cfg = wi_env.load_config()

    if _IN_BPY:
        if not args.out:
            print("[FAIL] Blender 段需要 --out")
            return 2
        try:
            return main_blender(args.asset, args.out, args.report)
        except Exception:
            import traceback
            traceback.print_exc()
            return 4

    # STEP 0：清场（幂等覆盖）
    todo = ORDER if args.asset == "all" else (args.asset,)
    print("=== [0/3] 清场（幂等覆盖，零重复）===", flush=True)
    clean_slate(None if args.asset == "all" else todo)
    if args.clean_only:
        return 0

    exe = wi_env.find_blender(cfg)
    if not exe:
        print("找不到 Blender：先跑 wi_env.bootstrap_discovery() 或设 WI_BLENDER")
        return 2

    results = []
    for a in todo:
        results.append(one_asset(a, cfg, exe, do_icon=not args.no_icon,
                                 do_qc=not args.no_qc))

    print("\n" + "=" * 190)
    print("| 资产 | 三角面 | 尺寸 X×H×Y (m) | 骨/动作 | 材质槽 | 朝向 | 门禁 | 输出路径 |")
    print("|" + "-" * 188 + "|")
    all_ok = True
    for r in results:
        if r.get("stage"):
            print("| %s | 建模失败 rc=%s |" % (r["asset"], r["rc"]))
            all_ok = False
            continue
        all_ok = all_ok and r.get("ok", False)
        print(_fmt_row(r))
    print("=" * 190)
    print("总计 %d 件 · %d PASS · %d FAIL"
          % (len(results), sum(1 for r in results if r.get("ok")),
             sum(1 for r in results if not r.get("ok"))))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
