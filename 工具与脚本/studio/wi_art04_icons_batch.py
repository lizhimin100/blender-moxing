# -*- coding: utf-8 -*-
"""wi_art04_icons_batch.py —— 联盟 18 座正式透明图标批处理（512 渲染 → 256 RGBA）。

用法（系统 Python 3.12，需 Pillow + numpy；Blender 路径读 config_paths.json）：
  python 工具与脚本/studio/wi_art04_icons_batch.py            # 全部 18 座
  python 工具与脚本/studio/wi_art04_icons_batch.py --only 骑士营 民兵营
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = ["兵营", "农场", "哨塔", "伐木场", "铁匠铺", "靶场", "民兵营", "骑士营", "礼拜堂",
         "城镇大厅", "驻军堡", "神秘圣地", "箭塔", "蒸汽车坊",
         "初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部"]


def blender_exe() -> str:
    cfg = json.loads((ROOT / "工具与脚本" / "config_paths.json").read_text(encoding="utf-8"))
    p = cfg.get("toolchain", {}).get("blender_exe", "blender")
    return p if Path(p).exists() else "blender"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--samples", type=int, default=48)
    opt = ap.parse_args()
    names = opt.only or NAMES
    raw_dir = ROOT / "_temp_qc" / "ART_04" / "_icons_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    verify = {}
    for cn in names:
        glb = "建筑/联盟/%s/%s.glb" % (cn, cn)
        raw = "_temp_qc/ART_04/_icons_raw/%s_512.png" % cn
        dst = "建筑/联盟/%s/%s.png" % (cn, cn)
        r = subprocess.run([blender_exe(), "-b", "--factory-startup", "--python",
                            str(ROOT / "工具与脚本" / "studio" / "wi_art04_icon.py"), "--",
                            "--glb", glb, "--out", raw, "--samples", str(opt.samples)],
                           cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not (ROOT / raw).exists():
            print("[ICON-FAIL]", cn, (r.stdout or "")[-300:], (r.stderr or "")[-300:])
            sys.exit(1)
        p = subprocess.run([sys.executable, str(ROOT / "工具与脚本" / "studio" / "wi_art04_icon_post.py"),
                            "--raw", raw, "--out", dst], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            print("[POST-FAIL]", cn, p.stderr[-300:])
            sys.exit(1)
        info = json.loads(p.stdout.strip().splitlines()[-1])
        verify[cn] = info
        print("[ICON]", cn, info["size"], info["mode"], info["alpha_bbox"], flush=True)
    # 合并已有核验
    vp = ROOT / "_temp_qc" / "ART_04" / "ART_04_图标技术核验.json"
    old = {}
    if vp.exists() and opt.only:
        old = json.loads(vp.read_text(encoding="utf-8")).get("icons", {})
    old.update(verify)
    vp.write_text(json.dumps({"schema": "WAR_ISLAND_ART_04_ICONS", "count": len(old), "icons": old},
                             ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[ICONS] done %d -> %s" % (len(verify), vp))


if __name__ == "__main__":
    main()
