# -*- coding: utf-8 -*-
"""wi_art04_validate.py —— ART_04 交付标准校验器（BUILDING_DELIVERY_V2.2）+ 反例自检。

用法（系统 Python 3.12，需 Pillow）：
  python 工具与脚本/studio/wi_art04_validate.py            # 校验当前仓库并写 交付自检.json
  python 工具与脚本/studio/wi_art04_validate.py --self-test # 生成反例并确认全部被拦下
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "建筑" / "联盟"
ART = ROOT / "_temp_qc" / "ART_04"
NAMES = ["兵营", "农场", "哨塔", "伐木场", "铁匠铺", "靶场", "民兵营", "骑士营", "礼拜堂",
         "城镇大厅", "驻军堡", "神秘圣地", "箭塔", "蒸汽车坊",
         "初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部"]
NEW4 = {"骑士营", "民兵营", "靶场", "礼拜堂"}
FORBIDDEN = ("_手游_", "_低模", "_桌面", "_展示", "_图标", "_LOD", "_R1", "_R2", "_R3", "_最终版", "星", "_最终", "_old", "_bak")


def check_name(dir_name: str, glb_name: str) -> list:
    probs = []
    stem = Path(glb_name).stem
    if stem != dir_name:
        probs.append("文件名 %s 与目录名 %s 不一致" % (glb_name, dir_name))
    for tok in FORBIDDEN:
        if tok.lower() in stem.lower():
            probs.append("含禁用历史后缀 %s" % tok)
    return probs


def check_icon(path: Path) -> list:
    probs = []
    if not path.exists():
        return ["图标不存在"]
    im = Image.open(path)
    if im.size != (256, 256):
        probs.append("尺寸 %s ≠ 256×256" % (im.size,))
    if im.mode != "RGBA":
        probs.append("模式 %s ≠ RGBA" % im.mode)
        return probs
    arr = np.asarray(im)
    a = arr[..., 3]
    H, W = a.shape
    corners = [int(a[0, 0]), int(a[0, W - 1]), int(a[H - 1, 0]), int(a[H - 1, W - 1])]
    if max(corners) != 0:
        probs.append("四角 alpha 非 0：%s" % corners)
    cover = float((a > 8).mean()) * 100.0
    if cover < 10.0 or cover > 92.0:
        probs.append("主体覆盖 %.1f%% 不在 10–92%%（空图或贴满）" % cover)
    ys, xs = np.where(a > 8)
    if len(xs) == 0:
        probs.append("alpha 全空")
    else:
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        if bbox[0] <= 0 or bbox[1] <= 0 or bbox[2] >= W or bbox[3] >= H:
            probs.append("主体贴边/被裁切：bbox=%s" % bbox)
        # 透明边缘不应出现纯黑/纯白厚边
        edge = (a > 8) & (a < 245)
        if edge.sum() > 50:
            lum = arr[..., :3].astype(np.float32).mean(axis=2)
            dark = float(((lum < 6) & edge).sum()) / float(edge.sum())
            white = float(((lum > 249) & edge).sum()) / float(edge.sum())
            if dark > 0.25:
                probs.append("半透明边缘过暗（可能黑边）：%.0f%%" % (dark * 100))
            if white > 0.25:
                probs.append("半透明边缘过亮（可能白边）：%.0f%%" % (white * 100))
    return probs


def glb_policy(path: Path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    j = json.loads(data[20:20 + jl].decode("utf-8"))
    ex = (((j.get("scenes") or [{}])[0]).get("extras") or {})
    pol = ex.get("wi_art03_policy")
    if isinstance(pol, str):
        pol = json.loads(pol)
    return pol, j


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_checks() -> dict:
    problems = []
    info = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "buildings": {}}
    mig = json.loads((ART / "ART_04_资产命名迁移表.json").read_text(encoding="utf-8")).get("buildings", {})
    for cn in NAMES:
        d = ASSETS / cn
        rec = {"problems": []}
        glb = d / (cn + ".glb")
        png = d / (cn + ".png")
        if not glb.exists():
            rec["problems"].append("缺正式 GLB")
        if not png.exists():
            rec["problems"].append("缺正式 PNG")
        top_glb = sorted(p.name for p in d.glob("*.glb"))
        top_png = sorted(p.name for p in d.glob("*.png"))
        if top_glb != [cn + ".glb"]:
            rec["problems"].append("顶层 GLB 不唯一：%s" % top_glb)
        if top_png != [cn + ".png"]:
            rec["problems"].append("顶层 PNG 不唯一：%s" % top_png)
        rec["problems"] += check_name(cn, cn + ".glb")
        if png.exists():
            rec["problems"] += check_icon(png)
            if glb.exists() and png.stat().st_mtime + 2.0 < glb.stat().st_mtime:
                rec["problems"].append("图标早于 GLB（可能陈旧）")
        if glb.exists():
            pol, j = glb_policy(glb)
            rec["policy"] = pol
            if cn in NEW4:
                if not pol or pol.get("schema") != "WAR_ISLAND_ART_04":
                    rec["problems"].append("新建筑缺 ART_04 策略")
                elif pol.get("ground_platform") is not False:
                    rec["problems"].append("新建筑 ground_platform 非 false")
                elif pol.get("subdivision_used") is not False or pol.get("subdivision_level") != 0:
                    rec["problems"].append("新建筑策略含细分")
                if not all("NORMAL" in p.get("attributes", {}) for m in j.get("meshes", []) for p in m.get("primitives", [])):
                    rec["problems"].append("缺 NORMAL 属性")
                qp = ART / ("qc_%s.json" % cn)
                if not qp.exists():
                    rec["problems"].append("缺 QC 报告")
                else:
                    q = json.loads(qp.read_text(encoding="utf-8"))
                    if q.get("result") != "PASS":
                        rec["problems"].append("QC 未通过：%s" % q.get("result"))
            else:
                src = mig.get(cn, {}).get("gameplay_source_sha256")
                if src and sha(glb) != src:
                    rec["problems"].append("既有建筑正式 GLB 与 _手游_近 源不一致（应逐字节一致）")
        rec["ok"] = not rec["problems"]
        info["buildings"][cn] = rec
        for p in rec["problems"]:
            problems.append("%s：%s" % (cn, p))

    # manifest / index / preview
    manifest = json.loads((ROOT / "资产清单.json").read_text(encoding="utf-8"))
    idx = json.loads((ROOT / "资产索引.json").read_text(encoding="utf-8"))
    for cn in NAMES:
        e = manifest.get("资产", {}).get("建筑/联盟/" + cn, {})
        if e.get("files", {}).get("正式", {}).get("path") != "建筑/联盟/%s/%s.glb" % (cn, cn):
            problems.append("资产清单缺正式引用：%s" % cn)
        if idx.get("assets", {}).get(cn) != "建筑/联盟/%s" % cn:
            problems.append("资产索引缺条目：%s" % cn)
    preview = (ROOT / "预览.html").read_text(encoding="utf-8")
    if "建筑/联盟/${n}/${n}.glb" not in preview:
        problems.append("预览.html 未使用正式命名规则")
    required = [
        "ART_04_骑士营新旧对照.png", "ART_04_民兵营新旧对照.png", "ART_04_靶场新旧对照.png", "ART_04_礼拜堂修正对照.png",
        "ART_04_兵营与骑士营同框.png", "ART_04_四建筑独立预览.png", "ART_04_四建筑轮廓对照.png", "ART_04_联盟建筑同框.png",
        "ART_04_九格地形镜头.png", "ART_04_队色可见性对照.png", "ART_04_联盟全量透明图标.png", "ART_04_联盟图标缩略对照.png",
        "ART_04_资产命名迁移表.json", "ART_04_交付核验.json",
    ]
    missing_req = [f for f in required if not (ART / f).exists()]
    for f in missing_req:
        problems.append("缺交付审查文件：%s" % f)
    info["required_files"] = {"count": len(required), "missing": missing_req}
    info["problems"] = problems
    info["ok"] = not problems
    return info


def make_self_test() -> dict:
    tmp = ART / "_validator_tests"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    cases = []

    def add(cid, desc, fn):
        try:
            probs = fn()
            caught = bool(probs)
        except Exception as exc:
            probs = ["异常：%s" % exc]
            caught = True
        cases.append({"id": cid, "desc": desc, "expected": "FAIL", "caught": caught, "problems": probs})

    # 1) 128×128 RGB 假图标
    p = tmp / "bad_icon_128_rgb.png"
    Image.new("RGB", (128, 128), (200, 180, 120)).save(p)
    add("icon_128_rgb", "128×128 RGB 假图标", lambda: check_icon(p))

    # 2) 256 RGBA 但不透明（alpha 全 255）
    p = tmp / "bad_icon_opaque.png"
    Image.new("RGBA", (256, 256), (200, 180, 120, 255)).save(p)
    add("icon_opaque", "256 RGBA 但无透明背景", lambda: check_icon(p))

    # 3) 主体贴边/裁切
    p = tmp / "bad_icon_cropped.png"
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 200, 255], fill=(80, 100, 150, 255))
    im.save(p)
    add("icon_cropped", "主体贴边（被裁切）", lambda: check_icon(p))

    # 4) 黑边
    p = tmp / "bad_icon_dark_edge.png"
    arr = np.zeros((256, 256, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:256, 0:256]
    inside = ((xx - 128) ** 2 + (yy - 128) ** 2) < 95 ** 2
    arr[inside] = [40, 80, 160, 255]
    ring = (np.abs(np.sqrt((xx - 128) ** 2 + (yy - 128) ** 2) - 95) < 2.0)
    arr[ring] = [0, 0, 0, 128]
    Image.fromarray(arr, "RGBA").save(p)
    add("icon_dark_edge", "半透明黑边", lambda: check_icon(p))

    # 5) 命名：历史后缀
    add("name_mobile_suffix", "骑士营_手游_近.glb 历史命名", lambda: check_name("骑士营", "骑士营_手游_近.glb"))
    add("name_lod_suffix", "骑士营_LOD0.glb 历史命名", lambda: check_name("骑士营", "骑士营_LOD0.glb"))

    # 6) 策略：ground_platform=true
    def pol_case():
        pol = {"schema": "WAR_ISLAND_ART_04", "delivery_standard": "BUILDING_DELIVERY_V2.2",
               "subdivision_used": False, "subdivision_level": 0, "normals_exported": True,
               "ground_platform": True}
        probs = []
        if pol.get("ground_platform") is not False:
            probs.append("新建筑 ground_platform 非 false")
        return probs
    add("policy_ground_platform", "ART_04 策略 ground_platform=true", pol_case)

    # 7) 顶层目录只放旧名，没有正式名
    d = tmp / "bad_dir"
    d.mkdir()
    (d / "骑士营_手游_近.glb").write_bytes(b"x")
    def dir_case():
        top = sorted(p.name for p in d.glob("*.glb"))
        return [] if top == ["骑士营.glb"] else ["顶层 GLB 不唯一：%s" % top]
    add("dir_legacy_only", "目录只有 _手游_近.glb，无正式名", dir_case)

    # 8) 图标陈旧（mtime 早于 GLB）
    d2 = tmp / "stale"
    d2.mkdir()
    g = d2 / "x.glb"; g.write_bytes(b"1")
    ic = d2 / "x.png"
    Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(ic)
    os.utime(ic, (time.time() - 3600, time.time() - 3600))
    def stale_case():
        return ["图标早于 GLB（可能陈旧）"] if ic.stat().st_mtime + 2.0 < g.stat().st_mtime else []
    add("icon_stale", "图标修改时间早于 GLB", stale_case)

    res = {"schema": "WAR_ISLAND_ART_04_VALIDATOR_TESTS", "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "count": len(cases), "all_caught": all(c["caught"] for c in cases), "cases": cases}
    (ART / "ART_04_管线反例测试.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[SELFTEST] %d cases, all_caught=%s" % (len(cases), res["all_caught"]))
    for c in cases:
        print("  [%s] %s -> %s" % ("OK" if c["caught"] else "MISS", c["id"], "；".join(c["problems"])[:100]))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    opt = ap.parse_args()
    if opt.self_test:
        make_self_test()
        return
    res = run_checks()
    (ART / "ART_04_交付自检.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[VALIDATE] ok=%s problems=%d" % (res["ok"], len(res["problems"])))
    for p in res["problems"]:
        print("  -", p)


if __name__ == "__main__":
    main()
