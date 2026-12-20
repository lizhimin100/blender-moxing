# -*- coding: utf-8 -*-
"""wi_art04_migrate.py —— BUILDING_DELIVERY_V2.2 命名迁移（可恢复、可审计）。

把联盟 18 座建筑统一为：
    建筑/联盟/<建筑名>/<建筑名>.glb
    （图标由 ART_04 管线另行重出：<建筑名>.png）

迁移规则
--------
1. 旧资产（ART_04 之前已存在的 14 座）：游戏实际使用的是 `<名>_手游_近.glb`。
   先把它逐字节复制为正式名 `<名>.glb`，再把原 `<名>.glb`（历史展示/高模版）
   与全部 `<名>_*.glb`、`<名>_*.png` 移入 `<建筑目录>/_历史版本/`，不删除任何文件。
2. 本批修订的 4 座（骑士营/民兵营/靶场/礼拜堂）：旧 ART_03/R1 模型移入
   `_历史版本/<名>_ART03.glb`（靶场为 `_R1.glb`），供新旧对照与回溯；正式名由
   ART_04 生成器重新产出。
3. 全部旧图标（含 512 RGB 不透明图标）移入 `_历史版本/`，由 ART_04 统一重出
   256×256 RGBA 透明图标到 `<名>.png`。
4. 只动 `建筑/联盟/<名>/` 下的 GLB/PNG 交付文件；.blend、图集目录、文档不动。

运行：python 工具与脚本/studio/wi_art04_migrate.py [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLIANCE = ROOT / "建筑" / "联盟"
OUT_JSON = ROOT / "_temp_qc" / "ART_04" / "ART_04_资产命名迁移表.json"

NAMES = [
    "兵营", "农场", "哨塔", "伐木场", "铁匠铺", "靶场", "民兵营", "骑士营", "礼拜堂",
    "城镇大厅", "驻军堡", "神秘圣地", "箭塔", "蒸汽车坊",
    "初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部",
]
REVISED = {"骑士营", "民兵营", "靶场", "礼拜堂"}
OLD_REV = {"骑士营": "ART03", "民兵营": "ART03", "礼拜堂": "ART03", "靶场": "R1"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def unique_dest(arch: Path, filename: str) -> Path:
    p = arch / filename
    if not p.exists():
        return p
    stem, suf = p.stem, p.suffix
    k = 2
    while True:
        q = arch / ("%s_%d%s" % (stem, k, suf))
        if not q.exists():
            return q
        k += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    table = {
        "schema": "WAR_ISLAND_ART_04_NAMING_MIGRATION",
        "standard": "BUILDING_DELIVERY_V2.2",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dry_run": bool(args.dry_run),
        "rule": "canonical=<建筑名>.glb + <建筑名>.png；历史文件移入各建筑 _历史版本/，不删除",
        "buildings": {},
    }
    moves = []

    for name in NAMES:
        d = ALLIANCE / name
        if not d.is_dir():
            table["buildings"][name] = {"error": "directory_missing"}
            continue
        arch = d / "_历史版本"
        rec = {
            "dir": str(d.relative_to(ROOT)).replace("\\", "/"),
            "revised_in_art04": name in REVISED,
            "archive_dir": str(arch.relative_to(ROOT)).replace("\\", "/"),
            "canonical_glb": "%s/%s.glb" % (rec_dir(d), name),
            "canonical_icon": "%s/%s.png" % (rec_dir(d), name),
            "migrated": [],
            "preserved_legacy": [],
            "gameplay_source_verified": None,
            "note": "",
        }
        if not args.dry_run:
            arch.mkdir(exist_ok=True)

        # ---- 1) 旧资产：先保留正式 gameplay 模型字节 ----
        near = d / (name + "_手游_近.glb")
        if name not in REVISED:
            if not near.exists():
                rec["error"] = "missing_%s_手游_近.glb" % name
                table["buildings"][name] = rec
                continue
            src_bytes = near.read_bytes()
            src_sha = hashlib.sha256(src_bytes).hexdigest()
            rec["gameplay_source"] = str(near.relative_to(ROOT)).replace("\\", "/")
            rec["gameplay_source_sha256"] = src_sha
            rec["gameplay_source_tris_note"] = "见交付核验 JSON"
        else:
            src_bytes = None
            rec["gameplay_source"] = None
            rec["note"] = "ART_04 重新生成正式模型；旧版归档为 _历史版本/%s_%s.glb" % (name, OLD_REV[name])

        # ---- 2) 历史展示版 <名>.glb 先挪走 ----
        canon = d / (name + ".glb")
        if canon.exists():
            tag = "历史展示版" if name not in REVISED else "旧正式版"
            dest = unique_dest(arch, "%s_%s.glb" % (name, tag))
            moves.append((canon, dest, name, "historical_canonical"))
            if not args.dry_run:
                shutil.move(str(canon), str(dest))

        # ---- 3) 其余历史 GLB / PNG（含 _手游_* / _低模 / _图标 ...）----
        for p in sorted(d.iterdir()):
            if not p.is_file():
                continue
            if p.suffix.lower() not in (".glb", ".png"):
                continue
            # 正式图标 <名>.png 若存在也归档（旧图标全部重出）
            dest_name = p.name
            if p.name == name + ".png":
                dest_name = name + "_旧图标.png"
            elif name in REVISED and p.name == name + "_手游_近.glb":
                dest_name = "%s_%s.glb" % (name, OLD_REV[name])
            elif name in REVISED and p.name == name + "_图标.png":
                dest_name = "%s_%s_图标.png" % (name, OLD_REV[name])
            dest = unique_dest(arch, dest_name)
            moves.append((p, dest, name, "legacy_archive"))
            if not args.dry_run:
                shutil.move(str(p), str(dest))

        # ---- 4) 旧资产：写回正式名（gameplay 模型逐字节复制）----
        if src_bytes is not None and not args.dry_run:
            canon.write_bytes(src_bytes)
            assert sha256(canon) == rec["gameplay_source_sha256"]

        if not args.dry_run:
            # 归档记录
            rec["preserved_legacy"] = sorted(
                str(x.relative_to(ROOT)).replace("\\", "/")
                for x in arch.glob("*") if x.is_file()
            )
            if name not in REVISED:
                rec["gameplay_source_verified"] = (canon.exists()
                                                   and sha256(canon) == rec["gameplay_source_sha256"])
                rec["note"] = ("正式 <名>.glb = 原 <名>_手游_近.glb（游戏实际使用版）；"
                               "原 <名>.glb 展示版与 LOD/变体全部归档到 _历史版本/")
        table["buildings"][name] = rec

    table["move_count"] = len(moves)
    table["moves"] = [
        {"from": str(a.relative_to(ROOT)).replace("\\", "/"),
         "to": str(b.relative_to(ROOT)).replace("\\", "/"),
         "building": n, "kind": k}
        for a, b, n, k in moves
    ]
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    if not args.dry_run:
        OUT_JSON.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[MIGRATE] %s  buildings=%d moves=%d -> %s"
          % ("DRY" if args.dry_run else "DONE", len(NAMES), len(moves), OUT_JSON), flush=True)
    for m in moves[:12]:
        print("  %s -> %s" % (m[0].name, m[1].relative_to(ROOT)), flush=True)
    return 0


def rec_dir(d: Path) -> str:
    return str(d.relative_to(ROOT)).replace("\\", "/")


if __name__ == "__main__":
    raise SystemExit(main())
