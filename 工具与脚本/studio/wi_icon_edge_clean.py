# -*- coding: utf-8 -*-
"""wi_icon_edge_clean.py —— 透明图标边缘收尾（Pillow）。

wi_studio.py 产出的 256 RGBA 图标在接地软影拖尾处偶尔会在画布最外 1~2 px 留下
alpha=1~2/255 的近透明雾边（视觉不可见，但会让 alpha 包围盒顶到画布边缘）。
本脚本只把这些「外缘 2 px 且 alpha ≤ 3」的像素归零，保证 256×256 四边有干净的
全透明安全边；不改动主体与投影任何可见像素，也不改尺寸/颜色模式。

用法：python 工具与脚本/studio/wi_icon_edge_clean.py --in <png> [--in ...] [--px 2] [--thr 3]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image


def clean(path: Path, px: int = 2, thr: int = 3) -> int:
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    a = im.getchannel("A")
    ap = a.load()
    n = 0
    for y in range(h):
        for x in range(w):
            if (x < px or x >= w - px or y < px or y >= h - px) and 0 < ap[x, y] <= thr:
                ap[x, y] = 0
                n += 1
    im.putalpha(a)
    im.save(path, "PNG", optimize=True)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inputs", action="append", required=True)
    ap.add_argument("--px", type=int, default=2)
    ap.add_argument("--thr", type=int, default=3)
    ns = ap.parse_args()
    for p in ns.inputs:
        path = Path(p)
        n = clean(path, ns.px, ns.thr)
        im = Image.open(path)
        print("[ICON-EDGE] %s  清除外缘低 alpha 像素 %d · %s %s" % (path.name, n, im.size, im.mode))


if __name__ == "__main__":
    main()
