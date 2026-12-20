# -*- coding: utf-8 -*-
"""wi_batch31_compose.py —— Batch 3.1 R1 评审图合成端（系统 Python + Pillow）。

读取 `_temp_qc/_b31_tiles/` 的 Blender 实拍 tile、`_temp_qc/gen_*.json` 实测统计与
`_temp_qc/baseline_batch31/` 基线证据，只做**事实陈述型**图版排版：
  ART_02_四建筑同框.png / ART_02_旧版与修订对照.png / ART_02_联盟建筑合照.png
  ART_02_九格游戏镜头.png / ART_02_图标缩略对照.png / ART_02_轮廓识别.png
  ART_02_盲审_双剪影.png / ART_02_盲审_泥模.png
不做任何自动审美判定；盲审图版不含建筑名、特征说明、结果徽标或结论文字。
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / "_temp_qc"
TILES = QC / "_b31_tiles"
BASELINE = QC / "baseline_batch31"
FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_REG = "C:/Windows/Fonts/msyh.ttc"
FONT_MONO = "C:/Windows/Fonts/consola.ttf"

C_BG = (15, 20, 27)
C_PANEL = (22, 30, 40)
C_GOLD = (217, 164, 65)
C_GOLD_L = (238, 205, 136)
C_TXT = (240, 236, 226)
C_DIM = (154, 164, 178)
C_TEAL = (108, 178, 188)


def F(size, bold=False, mono=False):
    path = FONT_MONO if mono else (FONT_BOLD if bold else FONT_REG)
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def txt_w(d, s, font):
    try:
        return d.textlength(s, font=font)
    except Exception:
        return d.textsize(s, font=font)[0]


def rr_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def paste_rounded(canvas, img, pos, radius=10, border=None):
    img = img.convert("RGB")
    m = rr_mask(img.size, radius)
    canvas.paste(img, pos, m)
    if border:
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle([pos[0], pos[1], pos[0] + img.size[0] - 1, pos[1] + img.size[1] - 1],
                            radius=radius, outline=border, width=1)


def fit_cover(img, size, resample=Image.Resampling.LANCZOS):
    """等比缩放到目标框内并居中（返回 RGB 图，不裁切）。"""
    img = img.convert("RGB")
    nw, nh = size
    k = min(nw / img.size[0], nh / img.size[1])
    w, h = max(1, int(round(img.size[0] * k))), max(1, int(round(img.size[1] * k)))
    out = Image.new("RGB", (nw, nh), img.getpixel((0, 0)))
    out.paste(img.resize((w, h), resample), ((nw - w) // 2, (nh - h) // 2))
    return out


def paste_silhouette(canvas, sil_path, box, ink=(19, 23, 28)):
    """把 RGBA 剪影 alpha 作纯色蒙版，按框等比居中贴合。"""
    x, y, w, h = box
    im = Image.open(sil_path).convert("RGBA")
    alpha = im.getchannel("A")
    bbox = alpha.getbbox()
    if bbox:
        alpha = alpha.crop(bbox)
    k = min(w / alpha.size[0], h / alpha.size[1])
    nw, nh = max(1, int(alpha.size[0] * k)), max(1, int(alpha.size[1] * k))
    alpha = alpha.resize((nw, nh), Image.Resampling.LANCZOS)
    block = Image.new("RGB", (nw, nh), ink)
    canvas.paste(block, (x + (w - nw) // 2, y + (h - nh) // 2), alpha)


def load_stats():
    out = {}
    for cn in ("靶场", "民兵营", "骑士营", "礼拜堂"):
        p = QC / ("gen_%s.json" % cn)
        if p.exists():
            out[cn] = json.loads(p.read_text(encoding="utf-8"))
    return out


def load_baseline_stats():
    out = {}
    for cn in ("靶场", "民兵营", "骑士营", "礼拜堂"):
        p = BASELINE / ("gen_%s.json" % cn)
        if p.exists():
            out[cn] = json.loads(p.read_text(encoding="utf-8"))
    return out


def top_band(canvas, title, subtitle, tag="BATCH 3.1 · ART_02 · R1"):
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, canvas.size[0], 4], fill=C_GOLD)
    d.text((36, 20), title, font=F(30, True), fill=C_TXT)
    f = F(13, True, mono=True)
    tw = txt_w(d, tag, f)
    d.text((canvas.size[0] - 36 - tw, 30), tag, font=f, fill=C_GOLD_L)
    d.text((36, 62), subtitle, font=F(14), fill=C_DIM)
    return d


ROLES = {
    "靶场": ("ARCHERY RANGE", "室外三靶道 · 三圆靶 / 土草挡箭墙 / 单坡修械棚"),
    "民兵营": ("MILITIA CAMP", "临时征召营 · 双杆脊帐 / 三角睡帐 / 单坡飞布 / 中央火塘"),
    "骑士营": ("KNIGHT STABLES", "L 形低马厩 · 三开放马位 / 庭院静态战马 / 水槽鞍架与石入口"),
    "礼拜堂": ("CHAPEL", "十字翼屋顶 · 多面后殿 / 整合钟楼 / 尖拱门廊与玫瑰窗"),
}
KEY_OF = {"靶场": "archery", "民兵营": "militia", "骑士营": "knight", "礼拜堂": "chapel"}
NAMES = ["靶场", "民兵营", "骑士营", "礼拜堂"]


def make_lineup(stats):
    W, H = 1600, 660
    canvas = Image.new("RGB", (W, H), C_BG)
    d = top_band(canvas, "ART_02 · 四座修订联盟建筑同框（R1）",
                 "统一 3/4 机位（az 32° / el 26°）· 正交 · 统一三点柔光与曝光 · 同正交比例尺 · 由最终生产 GLB 直接渲染")
    for i, cn in enumerate(NAMES):
        x = 22 + i * 396
        tile = Image.open(TILES / ("lineup_%s.png" % KEY_OF[cn])).resize((384, 343), Image.Resampling.LANCZOS)
        paste_rounded(canvas, tile, (x, 98), 10, border=(52, 64, 80))
        d.rounded_rectangle([x + 2, 452, x + 40, 478], radius=6, fill=C_GOLD)
        d.text((x + 8, 455), "%02d" % (i + 1), font=F(14, True, mono=True), fill=(24, 22, 18))
        d.text((x + 50, 447), cn, font=F(23, True), fill=C_TXT)
        en = ROLES[cn][0]
        d.text((x + 50 + txt_w(d, cn, F(23, True)) + 10, 458), en, font=F(11, True, mono=True), fill=C_DIM)
        st = stats[cn]
        d.text((x + 2, 492), "%d tri  ·  %.2f × %.2f × %.2f m" % (st["tris"], *st["size"]),
               font=F(14, True), fill=C_GOLD_L)
        d.text((x + 2, 516), "队色 %.1f%%（team %.1f + trim %.1f）· 材质槽 4 · 0 骨 / 0 动画" % (
            st["team_pct"], st["team_only_pct"], st["trim_pct"]), font=F(12.5), fill=C_DIM)
        d.text((x + 2, 540), ROLES[cn][1], font=F(12.5), fill=(178, 190, 202))
        d.text((x + 2, 562), "低模基元 %d tri → 成品 %d tri · 0 倒角细分 / 0 平滑面" % (
            st["stage"]["lowpoly_tris"], st["stage"]["final_tris"]), font=F(12), fill=(124, 136, 150))
    d.line([(22, 612), (1578, 612)], fill=(41, 51, 64), width=1)
    d.text((22, 622), "流程：低模基元搭骨架 → 4 槽调色板图集（主体 / team / team_trim / 自发光）→ 静态平面着色 GLB（不写 NORMAL）；材质面积按 GLB 三角面实算。",
           font=F(12.5), fill=C_DIM)
    out = QC / "ART_02_四建筑同框.png"
    canvas.save(out)
    print("SAVED", out)


def make_before_after(stats):
    """上排 = 被否决基线 tile（从 _temp_qc/baseline_batch31/ 原样裁出）；下排 = R1 最终 GLB 重渲 tile。"""
    base_sheet = BASELINE / "ART_02_四建筑同框.png"
    if not base_sheet.exists():
        print("SKIP before/after: missing baseline sheet", base_sheet)
        return
    bstats = load_baseline_stats()
    old_src = Image.open(base_sheet).convert("RGB")
    W, H = 1600, 1010
    canvas = Image.new("RGB", (W, H), C_BG)
    d = top_band(canvas, "ART_02 · 旧版与修订版四建筑对照",
                 "上排：修订前基线同框 tile（裁自 _temp_qc/baseline_batch31/ART_02_四建筑同框.png）· 下排：R1 最终 GLB 重渲 tile · 两排均为 az 32° / el 26° 正交、统一光照")
    for row, (tag, label, src_kind) in enumerate((("old", "修订前 · 原交付（基线）", "old"),
                                                    ("new", "修订后 · R1（本批）", "new"))):
        y0 = 92 + row * 452
        d.rounded_rectangle([22, y0, 300, y0 + 28], radius=6,
                            fill=(78, 94, 112) if row == 0 else C_GOLD)
        d.text((32, y0 + 3), label, font=F(14, True), fill=(250, 248, 240) if row else C_TXT)
        for i, cn in enumerate(NAMES):
            x = 22 + i * 396
            ty = y0 + 38
            if src_kind == "old":
                ox = 22 + i * 396
                tile = old_src.crop((ox, 98, ox + 384, 98 + 343)).resize((384, 343), Image.Resampling.LANCZOS)
            else:
                tile = Image.open(TILES / ("lineup_%s.png" % KEY_OF[cn])).resize((384, 343), Image.Resampling.LANCZOS)
            paste_rounded(canvas, tile, (x, ty), 10, border=(52, 64, 80))
            so = bstats.get(cn, {})
            sn = stats[cn]
            d.text((x + 2, ty + 352), cn, font=F(18, True), fill=C_TXT)
            nw = txt_w(d, cn, F(18, True))
            d.text((x + 2 + nw + 8, ty + 357), ROLES[cn][0], font=F(10.5, True, mono=True), fill=C_DIM)
            if so:
                d.text((x + 2, ty + 380), "tri %d → %d  ·  %.2f×%.2f×%.2f → %.2f×%.2f×%.2f m" % (
                    so["tris"], sn["tris"], *so["size"], *sn["size"]), font=F(11.5), fill=C_GOLD_L)
            else:
                d.text((x + 2, ty + 380), "tri %d  ·  %.2f×%.2f×%.2f m" % (sn["tris"], *sn["size"]),
                       font=F(11.5), fill=C_GOLD_L)
    out = QC / "ART_02_旧版与修订对照.png"
    canvas.save(out)
    print("SAVED", out)


def make_family(stats):
    W, H = 1600, 1712
    canvas = Image.new("RGB", (W, H), C_BG)
    d = top_band(canvas, "ART_02 · 联盟建筑家族合照（R1）",
                 "原版参考 5 座（只读导入）+ 修订 4 座 · 统一 3/4 机位（az 32° / el 26°）与三点柔光 · 每格按同一最大边长等比取景")
    cells = [
        ("靶场", "new", "archery"), ("民兵营", "new", "militia"), ("骑士营", "new", "knight"),
        ("礼拜堂", "new", "chapel"), ("原版兵营", "ref", "barracks"), ("原版农场", "ref", "farm"),
        ("原版铁匠铺", "ref", "blacksmith"), ("原版哨塔", "ref", "watchtower"), ("原版伐木场", "ref", "lumber"),
    ]
    en_map = {
        "原版兵营": "BARRACKS · 手游_近.glb", "原版农场": "FARM · 手游_近.glb",
        "原版铁匠铺": "BLACKSMITH · 手游_近.glb", "原版哨塔": "WATCHTOWER · 手游_近.glb",
        "原版伐木场": "LUMBER MILL · 手游_近.glb",
    }
    for i, (cn, kind, key) in enumerate(cells):
        col, row = i % 3, i // 3
        x = 16 + col * 531
        y = 98 + row * 522
        tile = Image.open(TILES / ("family_%s.png" % key)).resize((506, 458), Image.Resampling.LANCZOS)
        paste_rounded(canvas, tile, (x, y), 10, border=(52, 64, 80))
        ly = y + 468
        if kind == "new":
            d.rounded_rectangle([x + 2, ly + 1, x + 50, ly + 23], radius=5, fill=C_GOLD)
            d.text((x + 9, ly + 3), "修订", font=F(12, True), fill=(24, 22, 18))
            d.text((x + 60, ly - 2), cn, font=F(20, True), fill=C_TXT)
            st = stats[cn]
            d.text((x + 60 + txt_w(d, cn, F(20, True)) + 10, ly + 6), ROLES[cn][0], font=F(10.5, True, mono=True), fill=C_DIM)
            d.text((x + 60, ly + 26), "%d tri · 队色 %.1f%% · %.2f×%.2f×%.2f m" % (
                st["tris"], st["team_pct"], *st["size"]), font=F(12.5), fill=C_GOLD_L)
        else:
            d.rounded_rectangle([x + 2, ly + 1, x + 50, ly + 23], radius=5, fill=(58, 78, 102))
            d.text((x + 9, ly + 3), "原版", font=F(12, True), fill=(225, 235, 245))
            d.text((x + 60, ly - 2), cn, font=F(20, True), fill=C_TXT)
            d.text((x + 60, ly + 25), en_map[cn], font=F(12), fill=C_DIM)
    d.line([(16, 1642), (1584, 1642)], fill=(41, 51, 64), width=1)
    d.text((16, 1652), "取景约定：每格按同一最大边长等比取景（只用于同图陈列，不代表真实世界尺寸比）；统一光照与曝光，无逐格后期调色。",
           font=F(12.5), fill=C_DIM)
    d.text((16, 1674), "材质构成：石灰岩 / 夯土基座、深木构与木瓦、灰蓝板岩 / 浅板岩屋面、风化帆布与草捆、蓝金垂旗与纹章、紧凑场地底座；原版 5 座只读参考。",
           font=F(12.5), fill=(166, 178, 192))
    out = QC / "ART_02_联盟建筑合照.png"
    canvas.save(out)
    print("SAVED", out)


def make_nine():
    raw = Image.open(TILES / "ninegrid_raw.png").convert("RGB")
    W, H = raw.size
    canvas = raw.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for y in range(0, 108):
        a = int(205 * max(0.0, 1.0 - y / 108.0) ** 0.85)
        od.line([(0, y), (W, y)], fill=(9, 13, 18, a))
    for y in range(H - 92, H):
        a = int(215 * min(1.0, (y - (H - 92)) / 70.0))
        od.line([(0, y), (W, y)], fill=(9, 13, 18, a))
    canvas = Image.alpha_composite(canvas, ov)
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, W, 3], fill=C_GOLD)
    d.text((28, 14), "ART_02 · 九格玩法构图近似（Blender 预览，非 Godot 实机截图）", font=F(26, True), fill=C_TXT)
    d.text((28, 50), "7 m×7 m 地块 · 中心间距 8.3 m · 下排错半格 · 58° 俯视正交 · 展示占地 2.87 m（41%）· 限高 2.94 m（42%）· 建筑居格内左上、余量为列阵区",
           font=F(13), fill=(198, 206, 218))
    meta = json.loads((TILES / "ninegrid_meta.json").read_text(encoding="utf-8"))
    for p in meta["plots"]:
        cx = p["px_center"][0]
        bottom = p["px_center"][1] + (p["px_front_label"][1] - p["px_center"][1])
        top = int(round(bottom)) + (5 if p["row"] == "A" else 7)
        label = p["label"]
        cn = p["cn"]
        f1 = F(14, True, mono=True)
        f2 = F(14, True)
        w1 = txt_w(d, label, f1)
        w2 = txt_w(d, cn, f2)
        pill_w = w1 + w2 + 30
        x0 = cx - pill_w / 2
        d.rounded_rectangle([x0, top, x0 + pill_w, top + 23], radius=11, fill=(11, 16, 22, 225),
                            outline=(188, 150, 74, 190), width=1)
        d.text((x0 + 11, top + 2), label, font=f1, fill=C_GOLD_L)
        d.text((x0 + 11 + w1 + 8, top + 1), cn, font=f2, fill=(238, 234, 224))
    d.text((28, H - 62), "上排 A：A1 靶场 · A2 原版兵营 · A3 骑士营 · A4 原版哨塔 · A5 礼拜堂", font=F(12.5), fill=(206, 214, 224))
    d.text((28, H - 38), "下排 B：B1 原版农场 · B2 民兵营 · B3 原版铁匠铺 · B4 原版伐木场　｜　格内右上 L 形细线 = 预留列阵区参考", font=F(12.5), fill=(156, 168, 182))
    right = "预览地面 / 网格 / 标线仅用于本图，不写入生产 GLB"
    d.text((W - 28 - txt_w(d, right, F(12.5, True)), H - 38), right, font=F(12.5, True), fill=C_GOLD_L)
    out = QC / "ART_02_九格游戏镜头.png"
    canvas.convert("RGB").save(out)
    print("SAVED", out)


def _fit_icon(img, size):
    if img.mode == "RGBA":
        return img.resize((size, size), Image.Resampling.LANCZOS)
    return img.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)


def make_icons():
    W, H = 1600, 980
    canvas = Image.new("RGB", (W, H), C_BG)
    d = top_band(canvas, "ART_02 · 修订建筑图标缩略对照（256 / 128 / 64 / 48 px）",
                 "原版兵营 / 农场图标为对照基准（旧版 512 不透明底，仅缩放展示）；四座修订图标为 256×256 8-bit RGBA 透明底，按 4 档尺寸直缩对照；本图只陈列结果。")
    items = [
        ("原版兵营", "ref", ROOT / "建筑/联盟/兵营/兵营_图标.png"),
        ("原版农场", "ref", ROOT / "建筑/联盟/农场/农场_图标.png"),
        ("靶场", "new", ROOT / "建筑/联盟/靶场/靶场_图标.png"),
        ("民兵营", "new", ROOT / "建筑/联盟/民兵营/民兵营_图标.png"),
        ("骑士营", "new", ROOT / "建筑/联盟/骑士营/骑士营_图标.png"),
        ("礼拜堂", "new", ROOT / "建筑/联盟/礼拜堂/礼拜堂_图标.png"),
    ]
    cols = [32 + i * 256 for i in range(6)]

    px0, py0, px1, py1 = 16, 96, 1584, 466
    d.rounded_rectangle([px0, py0, px1, py1], radius=14, fill=(230, 226, 216))
    d.text((36, 108), "浅底对照 · 256 px 全尺寸", font=F(15, True), fill=(30, 38, 48))
    note = "左起：原版兵营 / 原版农场 / 靶场 / 民兵营 / 骑士营 / 礼拜堂"
    d.text((px1 - 20 - txt_w(d, note, F(12)), 112), note, font=F(12), fill=(92, 102, 114))
    for i, (cn, kind, ip) in enumerate(items):
        im = _fit_icon(Image.open(ip), 256)
        x = cols[i]
        if im.mode == "RGBA":
            canvas.paste(im, (x, 142), im)
        else:
            canvas.paste(im, (x, 142))
        cx = x + 128
        f1 = F(18, True)
        tw = txt_w(d, cn, f1)
        badge = "基准" if kind == "ref" else "修订"
        total = tw + 44
        sx = cx - total / 2
        d.text((sx, 408), cn, font=f1, fill=(28, 36, 46))
        bcol = (70, 88, 108) if kind == "ref" else (198, 148, 50)
        d.rounded_rectangle([sx + tw + 8, 411, sx + tw + 42, 430], radius=5, fill=bcol)
        d.text((sx + tw + 13, 412), badge, font=F(11, True), fill=(250, 248, 240))
        sub = "原版 512 不透明" if kind == "ref" else "256 RGBA 透明底"
        d.text((cx - txt_w(d, sub, F(11.5)) / 2, 436), sub, font=F(11.5), fill=(96, 106, 118))

    dy0, dy1 = 480, 956
    d.rounded_rectangle([16, dy0, 1584, dy1], radius=14, fill=(25, 35, 47))
    d.text((36, dy0 + 12), "深底对照 · 128 / 64 / 48 px 逐级缩略", font=F(15, True), fill=C_TXT)
    d.text((36, dy0 + 36), "与上方 256 px 图标逐列对应；用于检查 64 / 48 px 下三圆靶、三顶帐篷与火塘、庭院马匹、钟楼花窗是否仍可辨认（不作自动审美判定）。",
           font=F(12), fill=C_DIM)
    rows = [(128, 552, 600, "128 px"), (64, 722, 728, "64 px"), (48, 808, 814, "48 px")]
    for size, iy, ly, lab in rows:
        d.text((1572 - txt_w(d, lab, F(12, True, mono=True)), iy + (size // 2) - 8), lab,
               font=F(12, True, mono=True), fill=C_GOLD_L)
        for i, (cn, kind, ip) in enumerate(items):
            im = _fit_icon(Image.open(ip), size)
            x = cols[i] + (256 - size) // 2
            if im.mode == "RGBA":
                canvas.paste(im, (x, iy), im)
            else:
                canvas.paste(im, (x, iy))
    for i, (cn, kind, ip) in enumerate(items):
        cx = cols[i] + 128
        d.text((cx - txt_w(d, cn, F(12, True)) / 2, 684), cn, font=F(12, True), fill=(208, 216, 226))
    d.text((36, dy1 - 36), "注：原版基准图标为旧版不透明方图，缩小时保留其深色方底；修订图标透明底，在浅 / 深两套面板上边缘均应为透明。",
           font=F(12), fill=(132, 146, 162))
    out = QC / "ART_02_图标缩略对照.png"
    canvas.save(out)
    print("SAVED", out)


SIL_ITEMS = [
    ("原版兵营", "barracks", "BARRACKS (ORIGINAL)"),
    ("原版农场", "farm", "FARM (ORIGINAL)"),
    ("靶场", "archery", "ARCHERY RANGE"),
    ("民兵营", "militia", "MILITIA CAMP"),
    ("骑士营", "knight", "KNIGHT STABLES"),
    ("礼拜堂", "chapel", "CHAPEL"),
]


def make_silhouette(stats):
    """带资产名与实测数据的剪影对照：只陈述事实，不写特征说明 / 审美结论 / 自动判定。"""
    W, H = 1600, 1070
    BG = (232, 228, 218)
    CARD = (243, 240, 232)
    INK = (22, 27, 34)
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, W, 5], fill=(38, 46, 56))
    d.text((36, 22), "ART_02 · 去色剪影对照（标注资产名与实测数据）", font=F(30, True), fill=(24, 31, 40))
    d.text((36, 64), "统一 3/4 机位（az 32° / el 28°）· 纯黑剪影 RGBA · 仅陈列资产名、实测面数/尺寸与渲染条件；本图不含特征说明、审美结论或自动判定",
           font=F(13.5), fill=(88, 97, 108))
    cw, ch = 496, 432
    for i, (cn, key, en) in enumerate(SIL_ITEMS):
        col, row = i % 3, i // 3
        x = 32 + col * 520
        y = 104 + row * 452
        d.rounded_rectangle([x, y, x + cw, y + ch], radius=14, fill=CARD, outline=(203, 196, 183), width=1)
        paste_silhouette(canvas, TILES / ("sil_%s.png" % key), (x + 28, y + 12, cw - 56, 338), ink=INK)
        ly = y + 366
        d.line([(x + 22, ly - 4), (x + cw - 22, ly - 4)], fill=(216, 209, 196), width=1)
        d.text((x + 22, ly + 6), cn, font=F(20, True), fill=(24, 31, 40))
        d.text((x + 22 + txt_w(d, cn, F(20, True)) + 10, ly + 14), en, font=F(10.5, True, mono=True), fill=(104, 112, 122))
        if cn in stats:
            st = stats[cn]
            txt = "tri %d · %.2f×%.2f×%.2f m · team %.1f%% · 含场地底座" % (st["tris"], *st["size"], st["team_pct"])
        else:
            txt = "原版参考件（只读导入，未修改）· 含场地底座"
        d.text((x + 22, ly + 38), txt, font=F(12), fill=(72, 82, 94))
    d.line([(32, 1018), (W - 32, 1018)], fill=(196, 190, 177), width=1)
    d.text((32, 1028), "读图边界：剪影只反映外轮廓，无法显示院内空间组织；去底座纯建筑剪影与中性泥模另见 ART_02_盲审_双剪影.png / ART_02_盲审_泥模.png。",
           font=F(12.5), fill=(64, 74, 86))
    out = QC / "ART_02_轮廓识别.png"
    canvas.save(out)
    print("SAVED", out)


# 盲审匿名顺序（只写入独立映射 JSON，不写进图版）
BLIND_ORDER = [("样本 A", "chapel"), ("样本 B", "archery"), ("样本 C", "knight"), ("样本 D", "militia")]


def make_blind_sheets():
    """无建筑名 / 无特征说明 / 无结果徽标 / 无审美结论的盲审图版。"""
    # ---------- 01 双剪影 ----------
    W, H = 1600, 1000
    BG = (233, 229, 220)
    CARD = (246, 243, 236)
    INK = (18, 22, 27)
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, W, 5], fill=(42, 50, 60))
    d.text((28, 18), "ART_02 · 盲审图版 01 —— 双剪影", font=F(29, True), fill=(22, 29, 38))
    d.text((28, 58), "无建筑名称 / 无特征说明 / 无结果徽标 / 无审美结论 · 上：含场地底座；下：去场地底座的纯建筑剪影（诊断渲染，仅内存剔除 z<0.30 m 网格，不改生产 GLB）· az 32° / el 28° 正交",
           font=F(12.5), fill=(82, 92, 104))
    cw = 378
    for i, (anon, key) in enumerate(BLIND_ORDER):
        x = 22 + i * 390
        y = 96
        ch = 880
        d.rounded_rectangle([x, y, x + cw, y + ch], radius=14, fill=CARD, outline=(205, 198, 185), width=1)
        d.rounded_rectangle([x + 14, y + 14, x + 122, y + 46], radius=8, fill=(36, 44, 54))
        d.text((x + 26, y + 19), anon, font=F(17, True), fill=(246, 243, 235))
        d.text((x + cw - 14 - txt_w(d, "盲审样本", F(11, True)), y + 22), "盲审样本", font=F(11, True), fill=(126, 134, 144))
        d.text((x + 16, y + 64), "01 · 全资产剪影（含底座）", font=F(12.5, True), fill=(54, 64, 76))
        paste_silhouette(canvas, TILES / ("sil_%s.png" % key), (x + 20, y + 92, cw - 40, 318), ink=INK)
        d.line([(x + 18, y + 430), (x + cw - 18, y + 430)], fill=(216, 209, 196), width=1)
        d.text((x + 16, y + 446), "02 · 仅建筑剪影（去底座诊断）", font=F(12.5, True), fill=(54, 64, 76))
        paste_silhouette(canvas, TILES / ("sil_arch_%s.png" % key), (x + 34, y + 480, cw - 68, 330), ink=INK)
    d.text((22, 984), "渲染条件：Cycles 正交 · 透明底纯黑剪影 · 第二视图在 Blender 内存中剔除 z<0.30 m 的公共场地底座，生产 GLB 未改动。",
           font=F(12), fill=(84, 94, 106))
    out = QC / "ART_02_盲审_双剪影.png"
    canvas.save(out)
    print("SAVED", out)

    # ---------- 02 中性泥模 ----------
    W, H = 1600, 1000
    BG2 = (22, 26, 31)
    CARD2 = (31, 36, 43)
    canvas = Image.new("RGB", (W, H), BG2)
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, W, 5], fill=(210, 166, 84))
    d.text((28, 18), "ART_02 · 盲审图版 02 —— 中性泥模", font=F(29, True), fill=(240, 236, 228))
    d.text((28, 58), "无建筑名称 / 无特征说明 / 无结果徽标 / 无审美结论 · 中性灰泥材质（无贴图 / 无阵营色）· Cycles 内置阴影 · 上：3/4（az 32° / el 26°）；下：58° 规划俯视（az 0°）",
           font=F(12.5), fill=(158, 168, 182))
    for i, (anon, key) in enumerate(BLIND_ORDER):
        x = 22 + i * 390
        y = 96
        ch = 880
        d.rounded_rectangle([x, y, x + cw, y + ch], radius=14, fill=CARD2, outline=(58, 68, 82), width=1)
        d.rounded_rectangle([x + 14, y + 14, x + 122, y + 46], radius=8, fill=(210, 166, 84))
        d.text((x + 26, y + 19), anon, font=F(17, True), fill=(25, 23, 18))
        d.text((x + 16, y + 64), "01 · 3/4 中性泥模", font=F(12.5, True), fill=(208, 216, 226))
        im1 = Image.open(TILES / ("clay_%s.png" % key)).convert("RGB").resize((356, 322), Image.Resampling.LANCZOS)
        paste_rounded(canvas, im1, (x + 11, y + 90), 8, border=(62, 72, 86))
        d.line([(x + 18, y + 430), (x + cw - 18, y + 430)], fill=(58, 68, 82), width=1)
        d.text((x + 16, y + 446), "02 · 58° 俯视泥模", font=F(12.5, True), fill=(208, 216, 226))
        im2 = Image.open(TILES / ("clay_plan_%s.png" % key)).convert("RGB").resize((356, 322), Image.Resampling.LANCZOS)
        paste_rounded(canvas, im2, (x + 11, y + 474), 8, border=(62, 72, 86))
        d.text((x + 16, y + 822), "同一资产 · 同一尺度 · 正交", font=F(11.5), fill=(138, 150, 164))
    d.text((22, 984), "渲染条件：Cycles 正交 · 中性泥材质（Base 0.56/0.55/0.52，Roughness 0.88）· 统一三点柔光与阴影，用于观察围合、开间、内腔与功能分区。",
           font=F(12), fill=(146, 158, 172))
    out2 = QC / "ART_02_盲审_泥模.png"
    canvas.save(out2)
    print("SAVED", out2)

    # 独立匿名映射（不进入任何图版）
    mapping = {
        "_note": "盲审图版匿名映射；图版本身不含建筑名/特征说明/结论。",
        "order": [{"label": a, "key": k} for a, k in BLIND_ORDER],
        "legacy_project_order": [k for k in ("archery", "militia", "knight", "chapel")],
    }
    mp = QC / "ART_02_盲审_匿名映射.json"
    mp.write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED", mp)


def main():
    stats = load_stats()
    make_lineup(stats)
    make_before_after(stats)
    make_family(stats)
    make_nine()
    make_icons()
    make_silhouette(stats)
    make_blind_sheets()


if __name__ == "__main__":
    main()
