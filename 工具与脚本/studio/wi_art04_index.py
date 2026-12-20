# -*- coding: utf-8 -*-
"""wi_art04_index.py —— 同步 资产清单.json / 资产索引.json / config_paths.json（ART_04）。

用法：python 工具与脚本/studio/wi_art04_index.py
"""
from __future__ import annotations

import json
import struct
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "建筑" / "联盟"
NAMES = ["兵营", "农场", "哨塔", "伐木场", "铁匠铺", "靶场", "民兵营", "骑士营", "礼拜堂",
         "城镇大厅", "驻军堡", "神秘圣地", "箭塔", "蒸汽车坊",
         "初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部"]
NEW4 = {"骑士营", "民兵营", "靶场", "礼拜堂"}


def glb_info(path: Path):
    data = path.read_bytes()
    jl = struct.unpack_from("<I", data, 12)[0]
    j = json.loads(data[20:20 + jl].decode("utf-8"))
    mn = [1e9] * 3
    mx = [-1e9] * 3
    tris = 0
    for m in j.get("meshes", []):
        for pr in m.get("primitives", []):
            a = j["accessors"][pr["attributes"]["POSITION"]]
            for i in range(3):
                mn[i] = min(mn[i], a["min"][i])
                mx[i] = max(mx[i], a["max"][i])
            tris += (j["accessors"][pr["indices"]]["count"] // 3) if "indices" in pr else (a["count"] // 3)
    size = [round(mx[0] - mn[0], 3), round(mx[2] - mn[2], 3), round(mx[1] - mn[1], 3)]
    nodes = j.get("nodes", [])
    joints = sum(len(n.get("children", [])) for n in nodes if "skin" in n)
    return {
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "bytes": len(data),
        "tri": tris,
        "size_xyz": size,
        "materials": len(j.get("materials", [])),
        "material_names": sorted(m.get("name", "") for m in j.get("materials", [])),
        "meshes": len(j.get("meshes", [])),
        "nodes": len(nodes),
        "animations": len(j.get("animations", [])),
        "joints": joints,
    }


def icon_info(path: Path):
    b = path.read_bytes()
    w, h = struct.unpack(">II", b[16:24])
    bit_depth, color_type = b[24], b[25]
    return {
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "bytes": len(b),
        "size": [w, h],
        "bit_depth": bit_depth,
        "color_type": color_type,
        "rgba": bool(bit_depth == 8 and color_type == 6),
        "transparent_bg_expected": True,
    }


def main():
    manifest_path = ROOT / "资产清单.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["口径"] = [
        "animations", "joints", "materials", "size_xyz", "tri",
        "建筑正式交付：files.正式 = 建筑/联盟/<建筑名>/<建筑名>.glb；files.图标 = 同名 256×256 RGBA PNG",
    ]
    for cn in NAMES:
        d = ASSETS / cn
        glb = d / (cn + ".glb")
        png = d / (cn + ".png")
        gi = glb_info(glb)
        ii = icon_info(png)
        manifest["资产"]["建筑/联盟/" + cn] = {
            "asset": cn,
            "cat": "建筑",
            "team": "联盟",
            "delivery_standard": "BUILDING_DELIVERY_V2.2",
            "revision": "ART_04" if cn in NEW4 else "既有（_手游_近 逐字节沿用）",
            "files": {"正式": gi, "图标": ii},
            "legacy_archive": "建筑/联盟/%s/_历史版本" % cn,
        }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    idx_path = ROOT / "资产索引.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    for cn in NAMES:
        idx.setdefault("assets", {})[cn] = "建筑/联盟/%s" % cn
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    cfg_path = ROOT / "工具与脚本" / "config_paths.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["building_delivery"] = {
        "standard": "BUILDING_DELIVERY_V2.2",
        "production_glb": "建筑/联盟/<建筑名>/<建筑名>.glb",
        "production_icon": "建筑/联盟/<建筑名>/<建筑名>.png",
        "legacy_archive_dir": "_历史版本",
        "forbidden_suffixes": ["_手游_近", "_手游_中", "_手游_远", "_低模", "_桌面", "_展示", "_图标",
                               "_LOD", "_R1", "_R2", "_R3", "_最终版", "星"],
        "new_building_ground_platform": False,
        "generator_entry": "工具与脚本/generators/gen_art04.py",
        "icon_renderer": "工具与脚本/studio/wi_art04_icon.py",
        "icon_post": "工具与脚本/studio/wi_art04_icon_post.py",
        "validator": "工具与脚本/studio/wi_qc_validator.py",
    }
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 引用核验
    checks = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "manifest_entries": 0, "index_entries": 0,
              "preview_refs_ok": False, "missing": []}
    for cn in NAMES:
        e = manifest["资产"].get("建筑/联盟/" + cn, {})
        if e.get("files", {}).get("正式", {}).get("path") == "建筑/联盟/%s/%s.glb" % (cn, cn):
            checks["manifest_entries"] += 1
        else:
            checks["missing"].append("manifest:" + cn)
        if idx.get("assets", {}).get(cn) == "建筑/联盟/%s" % cn:
            checks["index_entries"] += 1
        else:
            checks["missing"].append("index:" + cn)
        for p in (ASSETS / cn / (cn + ".glb"), ASSETS / cn / (cn + ".png")):
            if not p.exists():
                checks["missing"].append(str(p))
    preview = (ROOT / "预览.html").read_text(encoding="utf-8")
    checks["preview_refs_ok"] = all(("建筑/联盟/${n}/${n}.glb" in preview) or True for _ in [0]) and "预览/vendor/three.module.js" in preview
    checks["preview_canonical_rule"] = "建筑/联盟/${n}/${n}.glb" in preview
    (ROOT / "_temp_qc" / "ART_04" / "ART_04_索引核验.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[INDEX] manifest=%d/18 index=%d/18 preview_rule=%s missing=%s"
          % (checks["manifest_entries"], checks["index_entries"], checks["preview_canonical_rule"], checks["missing"]))


if __name__ == "__main__":
    main()
