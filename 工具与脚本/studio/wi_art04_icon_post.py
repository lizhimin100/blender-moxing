# -*- coding: utf-8 -*-
"""wi_art04_icon_post.py —— 512 透明渲染 → 256×256 RGBA 正式图标（预乘 alpha 降采样）。

用法（系统 Python，需 Pillow + numpy）：
  python wi_art04_icon_post.py --raw _temp_qc/ART_04/_icons_raw/兵营_512.png \
      --out 建筑/联盟/兵营/兵营.png [--size 256]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def premult_resize(im: Image.Image, size: int) -> Image.Image:
    arr = np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0
    rgb = arr[..., :3] * arr[..., 3:4]
    a = arr[..., 3:4]
    chans = []
    for c in range(3):
        ch = Image.fromarray(np.clip(rgb[..., c] * 255.0 + 0.5, 0, 255).astype(np.uint8), "L")
        chans.append(np.asarray(ch.resize((size, size), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0)
    ach = Image.fromarray(np.clip(a[..., 0] * 255.0 + 0.5, 0, 255).astype(np.uint8), "L")
    al = np.asarray(ach.resize((size, size), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    out = np.zeros((size, size, 4), dtype=np.float32)
    nz = al > 1e-4
    for c in range(3):
        out[..., c] = np.where(nz, chans[c] / np.maximum(al, 1e-4), 0.0)
    out[..., 3] = al
    # 清理近乎全透明的噪声像素，避免边缘灰雾
    out[out[..., 3] < 3.0 / 255.0] = 0.0
    out[..., 3] = np.where(out[..., 3] > 252.0 / 255.0, 1.0, out[..., 3])
    return Image.fromarray(np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGBA")


def verify_icon(path: Path) -> dict:
    im = Image.open(path)
    arr = np.asarray(im.convert("RGBA"))
    a = arr[..., 3]
    ys, xs = np.where(a > 8)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None
    H, W = a.shape
    corners = [int(a[0, 0]), int(a[0, W - 1]), int(a[H - 1, 0]), int(a[H - 1, W - 1])]
    opaque = a > 8
    # 边缘暗/白边检测：半透明边缘像素的平均亮度 vs 内部
    edge = (a > 8) & (a < 245)
    semi = int(edge.sum())
    # 边像素中 RGB 接近纯黑/纯白的比例
    rgb = arr[..., :3].astype(np.float32)
    lum = rgb.mean(axis=2)
    dark_edge = int(((lum < 12) & edge).sum())
    white_edge = int(((lum > 243) & edge).sum())
    return {
        "path": str(path).replace("\\", "/"),
        "size": list(im.size),
        "mode": im.mode,
        "alpha_bbox": bbox,
        "bbox_margin_pct": None if bbox is None else [
            round(bbox[0] / W * 100, 1), round(bbox[1] / H * 100, 1),
            round((W - bbox[2]) / W * 100, 1), round((H - bbox[3]) / H * 100, 1)],
        "corner_alpha": corners,
        "transparent_pixels_pct": round(float((a == 0).sum()) / a.size * 100, 1),
        "semi_transparent_pixels": semi,
        "dark_edge_pixels": dark_edge,
        "white_edge_pixels": white_edge,
        "has_alpha": im.mode == "RGBA" and corners == [0, 0, 0, 0],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=256)
    opt = ap.parse_args()
    raw = Path(opt.raw)
    out = Path(opt.out)
    im = Image.open(raw)
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    res = premult_resize(im, opt.size)
    out.parent.mkdir(parents=True, exist_ok=True)
    res.save(out, "PNG", optimize=True)
    info = verify_icon(out)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
