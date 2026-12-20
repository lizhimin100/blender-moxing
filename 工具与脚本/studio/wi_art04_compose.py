# -*- coding: utf-8 -*-
"""wi_art04_compose.py —— ART_04 视觉交付合成端（系统 Python 3.12 + Pillow/numpy）。

读取 `_temp_qc/ART_04/_tiles/`、`_masks/`、`meta/`、`qc_*.json` 与正式 PNG 图标；
只做事实陈述型排版与核验，不修改任何 GLB / 图标。输出全部在 `_temp_qc/ART_04/`。
"""
from __future__ import annotations

import hashlib
import json
import struct
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / "_temp_qc"
ART = QC / "ART_04"
TILES = ART / "_tiles"
MASKS = ART / "_masks"
META = ART / "meta"
ASSETS = ROOT / "建筑" / "联盟"
ICON_VERIFY = ART / "ART_04_图标技术核验.json"

FONT_BOLD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_REG = "C:/Windows/Fonts/msyh.ttc"
FONT_MONO = "C:/Windows/Fonts/consola.ttf"

BG = (15, 20, 27)
PANEL = (23, 30, 40)
PANEL2 = (29, 38, 50)
GOLD = (217, 164, 65)
GOLD_L = (238, 205, 136)
TXT = (240, 236, 226)
DIM = (156, 166, 180)
BLUE = (58, 108, 205)
BLUE_L = (120, 166, 240)
TEAL = (104, 177, 188)
GREEN = (88, 173, 114)
RED = (202, 84, 72)

NAMES = ["兵营", "农场", "哨塔", "伐木场", "铁匠铺", "靶场", "民兵营", "骑士营", "礼拜堂",
         "城镇大厅", "驻军堡", "神秘圣地", "箭塔", "蒸汽车坊",
         "初级帐篷", "中等帐篷", "豪华帐篷", "酒馆内部"]
NEW4 = ["骑士营", "民兵营", "靶场", "礼拜堂"]
REFS = ["兵营", "农场", "铁匠铺", "伐木场"]
KEYMAP = {"骑士营": "knight", "民兵营": "militia", "靶场": "archery", "礼拜堂": "chapel",
          "兵营": "barracks", "农场": "farm", "铁匠铺": "blacksmith", "伐木场": "lumber"}

NEW = [
    ("骑士营", "knight", "KNIGHT BARRACKS",
     "紧凑骑士团总部 + 附属战马厩：石砌角塔（垛口/蓝釉尖顶）、蓝釉陡坡山墙大厅（玫瑰窗 + 骑士盾徽）、深板岩马厩翼（两匹在栏、一匹拴马）。"),
    ("民兵营", "militia", "MILITIA CAMP",
     "蓝顶主脊指挥帐（上段 57% 蓝帆布 + 米白檐口）、蓝帽钟形帐、蓝脊 A 字帐；火塘/两根圆木凳、枪架、军需垛，三座帐构成清晰主次。"),
    ("靶场", "archery", "ARCHERY RANGE",
     "两层蓝釉陡坡射术馆（石砌底层 + 木构上层 + 山墙箭靶圆徽/金箭风标）、三面圆靶、阶梯高背挡箭墙、蓝漆射击线与附建军械棚。"),
    ("礼拜堂", "chapel", "CHAPEL",
     "ART_03 已批准建筑原样保留（拉丁十字 / 蓝釉屋顶 / 石钟楼 + 蓝尖塔 / 玫瑰窗与彩窗 / 后殿），仅移除方形院台并重做接地与局部铺石。"),
]

DESC_SHORT = {
    "骑士营": "石砌角塔 + 蓝釉山墙大厅 + 蓝灰板岩马厩翼；高度 10.03 → 18.14 m，占地收紧 28.9%。",
    "民兵营": "三顶帐、主帐蓝顶化并放大主次；占地深度 12.0 → 7.59 m，删去飞布棚/板车/告示牌等 10+ 散件。",
    "靶场": "射术馆成为垂直主体，三靶全部保留在开放靶道；高度 5.73 → 10.84 m，占地收紧 28.0%。",
    "礼拜堂": "建筑本体不改；移除 13.6×13.4 m 院台，改局部石板/踏步/小块苔草，直接落在 z=0 地形。",
}

OLD_STATS = {
    "骑士营": {"tris": 20617, "size": [15.2, 12.2, 10.034], "team": 6.61, "label": "ART_03"},
    "民兵营": {"tris": 18265, "size": [14.474, 12.0, 5.28], "team": 6.92, "label": "ART_03"},
    "靶场": {"tris": 4486, "size": [13.8, 12.0, 5.731], "team": 6.5, "label": "R1"},
    "礼拜堂": {"tris": 19194, "size": [13.6, 13.4, 15.1], "team": 10.2, "label": "ART_03"},
}


def F(size, bold=False, mono=False):
    path = FONT_MONO if mono else (FONT_BOLD if bold else FONT_REG)
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def tw(d, s, font):
    try:
        return d.textlength(s, font=font)
    except Exception:
        return d.textsize(s, font=font)[0]


def rr_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=radius, fill=255)
    return m


def fit_contain(img, size, bg=(0, 0, 0), cover=False):
    img = img.convert("RGB")
    W, H = size
    k = (max if cover else min)(W / img.size[0], H / img.size[1])
    nw, nh = max(1, int(round(img.size[0] * k))), max(1, int(round(img.size[1] * k)))
    out = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (W, H), bg)
    canvas.paste(out, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def paste_round(canvas, img, box, radius=12, border=None):
    x, y, w, h = box
    canvas.paste(img, (x, y), rr_mask(img.size, radius))
    if border:
        ImageDraw.Draw(canvas).rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=radius, outline=border, width=1)


def top_band(canvas, title, sub, tag="WAR_ISLAND · ART_04"):
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, canvas.size[0], 5], fill=GOLD)
    d.text((40, 20), title, font=F(31, True), fill=TXT)
    d.text((40, 64), sub, font=F(13.5), fill=DIM)
    f = F(13, True, mono=True)
    d.text((canvas.size[0] - 40 - tw(d, tag, f), 28), tag, font=f, fill=GOLD_L)
    return d


def badge(d, x, y, text, font, fill=GOLD, fg=(22, 20, 16), padx=9, pady=4, radius=6):
    w = int(tw(d, text, font)) + padx * 2
    h = font.size + pady * 2 + 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=fill)
    d.text((x + padx, y + pady - 1), text, font=font, fill=fg)
    return w, h


def wrap(d, text, font, max_w):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur); cur = ""; continue
        if tw(d, cur + ch, font) > max_w and cur:
            lines.append(cur); cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def load_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def load_stats():
    return {n: load_json(META / ("gen_%s.json" % n), {}) for n in NEW4}


def load_qc():
    return {n: load_json(ART / ("qc_%s.json" % n), {}) for n in NAMES}


def load_masks():
    out = {}
    for n in NEW4 + REFS:
        out[n] = {}
        for tag in ("icon512", "icon64", "icon48", "game512"):
            out[n][tag] = load_json(MASKS / ("%s_%s.json" % (n, tag)), {})
    out["_old"] = {}
    for n in NEW4:
        out["_old"][n] = {}
        for tag in ("icon512", "game512"):
            out["_old"][n][tag] = load_json(MASKS / ("旧_%s_%s.json" % (n, tag)), {})
    return out


def hratio(new, old):
    return new / old * 100.0


def footprint(size):
    return size[0] * size[1]


# ---------------------------------------------------------------------------
# 1. 四张新旧对照
# ---------------------------------------------------------------------------

def make_old_new(stats, masks):
    for i, (cn, key, en, desc) in enumerate(NEW):
        W, H = 1900, 1120
        cv = Image.new("RGB", (W, H), BG)
        kindtxt = "修正对照" if cn == "礼拜堂" else "新旧对照"
        d = top_band(cv, "ART_04 · %s%s（%s → ART_04）" % (cn, kindtxt, OLD_STATS[cn]["label"]),
                     "同一正交 3/4 机位（az 32° / el 26°）/ 同一三点光与曝光 / 同一取景（新旧并集）/ 临时草地地面仅作预览，不写入 GLB")
        x0, x1, pw, ph = 40, 970, 890, 748
        for j, (tag, path, col) in enumerate((("old", "old_%s.png" % key, (92, 70, 52)),
                                              ("new", "new_%s.png" % key, GOLD))):
            x = x0 if j == 0 else x1
            img = fit_contain(Image.open(TILES / path).convert("RGB"), (pw, ph))
            paste_round(cv, img, (x, 108, pw, ph), 12, border=col)
            if j == 0:
                badge(d, x + 14, 122, "%s 旧版（已归档至 _历史版本/）" % OLD_STATS[cn]["label"], F(13, True),
                      fill=(86, 68, 54), fg=(245, 232, 212))
            else:
                badge(d, x + 14, 122, "ART_04 正式版（正式交付）", F(13, True), fill=GOLD, fg=(24, 22, 18))
        st = stats[cn]
        old = OLD_STATS[cn]
        new_sz, old_sz = st["size"], old["size"]
        m_new, m_old = masks[cn], masks["_old"][cn]
        # 三张数据卡
        y = 878
        cards = [
            ("体量与占地", [
                "高度：%.2f → %.2f m（%+.1f%%）" % (old_sz[2], new_sz[2], (new_sz[2] / old_sz[2] - 1) * 100),
                "占地：%.2f × %.2f → %.2f × %.2f m" % (old_sz[0], old_sz[1], new_sz[0], new_sz[1]),
                "占地投影面积：%+.1f%% · 三角面 %d → %d（信息性）" % (
                    (footprint(new_sz) / footprint(old_sz) - 1) * 100, old["tris"], st["tris"]),
            ]),
            ("可见队色（渲染掩码）", [
                "图标视角：%.1f%% → %.1f%%（team+trim）" % (m_old["icon512"].get("team_plus_trim_pct", 0), m_new["icon512"].get("team_plus_trim_pct", 0)),
                "玩法 58°：%.1f%% → %.1f%%（team+trim）" % (m_old["game512"].get("team_plus_trim_pct", 0), m_new["game512"].get("team_plus_trim_pct", 0)),
                "网格表面积队色：%.1f%% → %.1f%%（仅参考）" % (old["team"], st.get("team_pct", 0)),
            ]),
            ("本批实际改动", [DESC_SHORT[cn]]),
        ]
        cw = 590
        for k, (head, lines) in enumerate(cards):
            cx = 40 + k * 610
            d.rounded_rectangle([cx, y, cx + cw, y + 172], radius=12, fill=PANEL)
            d.text((cx + 18, y + 12), head, font=F(17, True), fill=GOLD_L)
            yy = y + 46
            for ln in lines:
                for seg in wrap(d, ln, F(14), cw - 36):
                    d.text((cx + 18, yy), seg, font=F(14), fill=TXT if k != 2 else (214, 220, 228))
                    yy += 26
        d.text((40, 1070), "说明：旧版渲染使用各建筑 _历史版本/ 内归档 GLB；新版渲染使用正式 <建筑名>.glb。队色百分比为可见像素占比（不含透明背景），详见 ART_04_队色可见性对照.png。",
               font=F(12.5), fill=DIM)
        out = ART / ("ART_04_%s修正对照.png" % cn if cn == "礼拜堂" else "ART_04_%s新旧对照.png" % cn)
        cv.save(out)
        print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 2. 四建筑独立预览
# ---------------------------------------------------------------------------

def make_hero4(stats):
    W, H = 1900, 800
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_04 · 四座修订建筑独立预览（正式 GLB 直出）",
                 "同一正交 3/4 机位（az 32° / el 26°）· 同三点光与曝光 · 同真实比例（1 unit = 1 m）· 无展示院台，临时草地仅作预览")
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 26 + i * 464
        im = fit_contain(Image.open(TILES / ("hero_%s.png" % key)).convert("RGB"), (444, 370))
        paste_round(cv, im, (x, 104, 444, 370), 12, border=(54, 64, 80))
        d.text((x + 4, 488), "%02d  %s" % (i + 1, cn), font=F(23, True), fill=GOLD_L)
        d.text((x + 150, 497), en, font=F(10.5, True, mono=True), fill=DIM)
        st = stats[cn]
        d.text((x + 4, 526), "%d tri（信息性） · %.2f × %.2f × %.2f m" % (st["tris"], *st["size"]), font=F(12.5, True), fill=TXT)
        d.text((x + 4, 548), "队色（网格面积）%.1f%% · 0 细分 · 0 骨/动画" % st["team_pct"], font=F(12.5), fill=DIM)
        yy = 574
        for seg in wrap(d, desc, F(12.5), 438)[:5]:
            d.text((x + 4, yy), seg, font=F(12.5), fill=(196, 204, 214))
            yy += 22
    d.text((26, 760), "原图（1200×1000）另存 _temp_qc/ART_04/_tiles/hero_*.png；本图仅作合集。四座均无方形/圆形展示底座，建筑构件直接落在 z=0 地形。",
           font=F(12), fill=DIM)
    out = ART / "ART_04_四建筑独立预览.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 3. 兵营与骑士营同框
# ---------------------------------------------------------------------------

def make_pair_bk(stats, masks):
    meta = load_json(TILES / "pair_bk_meta.json", {"items": []})
    img = Image.open(TILES / "pair_barracks_knight.png").convert("RGB")
    W, H = img.size
    head, foot = 104, 232
    cv = Image.new("RGB", (W, H + head + foot), BG)
    d = top_band(cv, "ART_04 · 兵营与骑士营同框（同机位 / 同光 / 同真实比例）",
                 "左：既有兵营（正式 GLB 逐字节复制，未改几何）· 右：ART_04 骑士营 · 正交 az 26° / el 27° · 检验骑士团总部是否比普通兵营更具军事体量与垂直存在感")
    cv.paste(img, (0, head - 4))
    for it in meta.get("items", []):
        key = it["key"]
        cx = (it["px_bbox"][0] + it["px_bbox"][2]) * 0.5
        by = min(H - 16, it["px_bbox"][3] + 12)
        cn = it["cn"]
        tag = "既有 · 未改" if key == "barracks" else "ART_04"
        lab = "%s · %s" % (cn, tag)
        w = int(tw(d, lab, F(17, True))) + 28
        x0 = max(10, min(W - w - 10, int(cx - w / 2)))
        yy = head - 4 + by - 4
        d.rounded_rectangle([x0, yy, x0 + w, yy + 34], radius=8, fill=(17, 22, 30))
        d.rounded_rectangle([x0, yy, x0 + w, yy + 34], radius=8, outline=(GOLD if key == "knight" else (110, 120, 136)), width=1)
        d.text((x0 + 14, yy + 5), lab, font=F(17, True), fill=GOLD_L if key == "knight" else TXT)
    # 底部对比
    bk = {"h": 11.60, "foot": 11.08 * 14.73, "tris": 17440, "icon": masks["兵营"]["icon512"].get("team_plus_trim_pct", 0),
          "game": masks["兵营"]["game512"].get("team_plus_trim_pct", 0)}
    kn = stats["骑士营"]
    km = masks["骑士营"]
    meta_items = {it["key"]: it for it in meta.get("items", [])}
    app_b = (meta_items.get("barracks", {}).get("px_bbox", [0, 0, 0, 1])[3] - meta_items.get("barracks", {}).get("px_bbox", [0, 0, 0, 1])[1])
    app_k = (meta_items.get("knight", {}).get("px_bbox", [0, 0, 0, 1])[3] - meta_items.get("knight", {}).get("px_bbox", [0, 0, 0, 1])[1])
    app_ratio = app_k / max(1.0, app_b) * 100.0
    y0 = head - 4 + H + 14
    cards = [
        ("同机位表观高度（目标 110–120%）", "兵营 %.0f px → 骑士营 %.0f px（%.1f%%）· 包围盒高度 %.2f → %.2f m" % (
            app_b, app_k, app_ratio, bk["h"], kn["size"][2]),
         "表观高度按同机位投影像素计；更高体量来自角塔与山墙大厅本体，不是靠加长旗杆或导出缩放。"),
        ("占地与面数", "兵营 11.08×14.73 m / 17440 tri → 骑士营 %.2f×%.2f m / %d tri" % (kn["size"][0], kn["size"][1], kn["tris"]),
         "占地投影面积约为兵营的 %.0f%%（比 ART_03 骑士营小 28.9%%）；三角面仅作信息统计（无固定预算）。" % (footprint(kn["size"]) / bk["foot"] * 100)),
        ("可见队色（渲染掩码）", "图标视角 %.1f%% → %.1f%% · 玩法 58° %.1f%% → %.1f%%" % (
            bk["icon"], km["icon512"].get("team_plus_trim_pct", 0), bk["game"], km["game512"].get("team_plus_trim_pct", 0)),
         "蓝釉屋顶 + 角塔尖顶 + 垂旗/盾徽/蓝漆门；team 与 team_trim 分别计量。"),
    ]
    cw = (W - 80 - 24) // 3
    for k, (head_t, l1, l2) in enumerate(cards):
        cx = 40 + k * (cw + 12)
        d.rounded_rectangle([cx, y0, cx + cw, y0 + 178], radius=12, fill=PANEL)
        d.text((cx + 18, y0 + 12), head_t, font=F(17, True), fill=GOLD_L)
        for j, seg in enumerate(wrap(d, l1, F(14, True), cw - 36)[:2]):
            d.text((cx + 18, y0 + 44 + j * 24), seg, font=F(14, True), fill=TXT)
        yy = y0 + 44 + 48
        for seg in wrap(d, l2, F(12.5), cw - 36)[:3]:
            d.text((cx + 18, yy), seg, font=F(12.5), fill=DIM)
            yy += 21
    out = ART / "ART_04_兵营与骑士营同框.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 4. 四建筑轮廓 / 泥模对照
# ---------------------------------------------------------------------------

def make_clay_sil():
    W, H = 1900, 1150
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_04 · 四建筑轮廓对照（中性泥模 + 纯剪影）",
                 "上排：中性泥模（无阵营色/无材质区分，az 32° / el 26°）· 下排：纯黑剪影（透明底）· 用于独立检验主体轮廓、体量层级与功能身份")
    cw, ch = 438, 372
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 36 + i * 460
        img = fit_contain(Image.open(TILES / ("clay_%s.png" % key)).convert("RGB"), (cw, ch))
        paste_round(cv, img, (x, 108, cw, ch), 12, border=(56, 62, 70))
        badge(d, x + 12, 120, "CLAY · %s" % cn, F(13, True), fill=(58, 62, 68), fg=(228, 226, 218))
        # 剪影
        panel = Image.new("RGB", (cw, ch), (235, 230, 218))
        sil = Image.open(TILES / ("sil_%s.png" % key)).convert("RGBA")
        alpha = sil.getchannel("A")
        bb = alpha.getbbox()
        if bb:
            alpha = alpha.crop(bb)
        k = min((cw - 50) / alpha.size[0], (ch - 44) / alpha.size[1])
        nw, nh = max(1, int(alpha.size[0] * k)), max(1, int(alpha.size[1] * k))
        alpha = alpha.resize((nw, nh), Image.Resampling.LANCZOS)
        block = Image.new("RGB", (nw, nh), (24, 29, 36))
        panel.paste(block, ((cw - nw) // 2, (ch - nh) // 2), alpha)
        paste_round(cv, panel, (x, 512, cw, ch), 12, border=(96, 90, 80))
        badge(d, x + 12, 524, "SILHOUETTE · %s" % cn, F(13, True), fill=(225, 219, 207), fg=(29, 33, 39))
        d.text((x + 4, 902), "%02d  %s" % (i + 1, cn), font=F(22, True), fill=GOLD_L)
        d.text((x + 4, 932), desc[:26], font=F(12.5), fill=DIM)
        d.text((x + 4, 953), desc[26:52], font=F(12.5), fill=DIM)
    d.line([(36, 1010), (W - 36, 1010)], fill=(48, 58, 72), width=1)
    d.text((36, 1026), "轮廓结论：骑士营=高角塔 + 陡山墙 + 低马厩翼的「总部+马厩」三级体量；民兵营=一主两副的布面帐篷群；靶场=高射术馆 + 低靶墙/靶架的对比；礼拜堂=钟楼 + 十字坡顶的已批准轮廓。",
           font=F(13.5), fill=GOLD_L)
    d.text((36, 1056), "泥模与剪影仅用于轮廓审查；材质/队色/材质分离见四建筑独立预览与队色可见性对照。原始 clay_*.png / sil_*.png 在 _temp_qc/ART_04/_tiles/。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_04_四建筑轮廓对照.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 5. 联盟建筑同框（8 座核心，真实比例）
# ---------------------------------------------------------------------------

def make_lineup(stats, masks):
    meta = load_json(TILES / "lineup8_meta.json", {"items": []})
    img = Image.open(TILES / "lineup8.png").convert("RGB")
    W, H = img.size
    head, foot = 104, 286
    cv = Image.new("RGB", (W, H + head + foot), BG)
    d = top_band(cv, "ART_04 · 联盟建筑家族同框（既有 4 座 + ART_04 修订 4 座）",
                 "同一场景 / 同一正交机位（az 18° / el 32°）/ 同一太阳 + 三点光 / 同真实比例（1 unit = 1 m）· 上排：兵营 · 农场 · 铁匠铺 · 伐木场；下排：靶场 · 民兵营 · 骑士营 · 礼拜堂")
    cv.paste(img, (0, head - 4))
    tag_map = {"barracks": "既有 · 未改", "farm": "既有 · 未改", "blacksmith": "既有 · 未改", "lumber": "既有 · 未改",
               "archery": "ART_04", "militia": "ART_04", "knight": "ART_04", "chapel": "ART_04"}
    for it in meta.get("items", []):
        key = it["key"]
        cx = (it["px_bbox"][0] + it["px_bbox"][2]) * 0.5
        by = min(H - 14, it["px_bbox"][3] + 12)
        lab = "%s · %s" % (it["cn"], tag_map.get(key, ""))
        w = int(tw(d, lab, F(15, True))) + 24
        x0 = max(8, min(W - w - 8, int(cx - w / 2)))
        yy = head - 4 + by - 4
        d.rounded_rectangle([x0, yy, x0 + w, yy + 30], radius=8, fill=(17, 22, 30))
        d.rounded_rectangle([x0, yy, x0 + w, yy + 30], radius=8,
                            outline=(GOLD if tag_map.get(key) == "ART_04" else (108, 118, 134)), width=1)
        d.text((x0 + 12, yy + 4), lab, font=F(15, True), fill=GOLD_L if tag_map.get(key) == "ART_04" else TXT)
    # 底部 4×2 说明卡
    order = ["barracks", "farm", "blacksmith", "lumber", "archery", "militia", "knight", "chapel"]
    notes = {
        "barracks": ("17440 tri · 11.08×14.73×11.60 m", "既有石堡主楼/垛口/垂旗；正式名=原 _手游_近，几何未改"),
        "farm": ("10321 tri · 15.35×12.75×10.11 m", "既有风车/谷仓/垄田；正式名=原 _手游_近，几何未改"),
        "blacksmith": ("14614 tri · 9.93×11.81×11.83 m", "既有深板岩坡顶/炉火/烟囱；正式名=原 _手游_近，几何未改"),
        "lumber": ("11324 tri · 16.81×10.92×7.73 m", "既有水锯/原木/木棚；正式名=原 _手游_近，几何未改"),
        "archery": ("%d tri · %.2f×%.2f×%.2f m" % (stats["靶场"]["tris"], *stats["靶场"]["size"]), "两层射术馆 + 三圆靶 + 高背挡箭墙；无院台"),
        "militia": ("%d tri · %.2f×%.2f×%.2f m" % (stats["民兵营"]["tris"], *stats["民兵营"]["size"]), "蓝顶主帐 + 蓝帽钟形帐 + 蓝脊 A 字帐；无院台"),
        "knight": ("%d tri · %.2f×%.2f×%.2f m" % (stats["骑士营"]["tris"], *stats["骑士营"]["size"]), "角塔 + 蓝釉山墙大厅 + 深板岩马厩翼；无院台"),
        "chapel": ("%d tri · %.2f×%.2f×%.2f m" % (stats["礼拜堂"]["tris"], *stats["礼拜堂"]["size"]), "ART_03 已批准建筑保留；仅移除院台与重做接地"),
    }
    yb = head - 4 + H + 12
    for i, key in enumerate(order):
        col, row = i % 4, i // 4
        cw = (W - 52) // 4 - 12
        x = 26 + col * (cw + 12)
        y = yb + row * 126
        d.rounded_rectangle([x, y, x + cw, y + 112], radius=10, fill=PANEL)
        cn = meta["items"][0]["cn"] if False else {"barracks": "兵营", "farm": "农场", "blacksmith": "铁匠铺", "lumber": "伐木场",
                                                   "archery": "靶场", "militia": "民兵营", "knight": "骑士营", "chapel": "礼拜堂"}[key]
        d.text((x + 14, y + 9), "%02d  %s" % (i + 1, cn), font=F(20, True), fill=TXT)
        tag = tag_map[key]
        ft = F(11.5, True, mono=True)
        d.text((x + cw - 14 - tw(d, tag, ft), y + 14), tag, font=ft, fill=GOLD_L if tag == "ART_04" else DIM)
        d.text((x + 14, y + 42), notes[key][0], font=F(13, True), fill=GOLD_L)
        d.text((x + 14, y + 66), notes[key][1], font=F(12), fill=DIM)
        if key in ("archery", "militia", "knight", "chapel"):
            m = masks[{"archery": "靶场", "militia": "民兵营", "knight": "骑士营", "chapel": "礼拜堂"}[key]]
            d.text((x + 14, y + 88), "可见队色：图标 %.1f%% · 玩法 58° %.1f%%（team+trim）" % (
                m["icon512"].get("team_plus_trim_pct", 0), m["game512"].get("team_plus_trim_pct", 0)), font=F(11.5), fill=DIM)
        else:
            d.text((x + 14, y + 88), "历史批准资产：仅统一正式命名 + 重出透明图标，未改几何", font=F(11.5), fill=DIM)
    out = ART / "ART_04_联盟建筑同框.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 6. 九格地形镜头
# ---------------------------------------------------------------------------

def make_ninegrid():
    raw = TILES / "ninegrid_raw.png"
    meta = load_json(TILES / "ninegrid_meta.json", {})
    img = Image.open(raw).convert("RGB")
    W, H = img.size
    head, foot = 104, 128
    cv = Image.new("RGB", (W, H + head + foot), BG)
    d = top_band(cv, "ART_04 · 九格地形镜头（58° 玩法相机近似 / 7×7 m 地块 / 8.3 m 间距）",
                 "中立草地 + 九块浅色地块（临时预览地形，不写入 GLB）· 建筑按地块上限等比缩放（占地 ≤ 2.87 m、限高 ≤ 2.94 m）· 仅检验缩略可读性与相对视觉重量")
    cv.paste(img, (0, head - 4))
    f = F(14, True)
    for p in meta.get("plots", []):
        px, py = p.get("front_label_px", p.get("center_px", [0, 0]))
        lab = "%s  %s" % (p.get("label", "?"), p.get("cn", p.get("key", "?")))
        w = int(tw(d, lab, f)) + 18
        x = int(max(6, min(W - w - 6, px - w / 2)))
        y = int(head - 4 + py - 12)
        d.rounded_rectangle([x, y, x + w, y + 26], radius=7, fill=(18, 23, 31))
        d.rounded_rectangle([x, y, x + w, y + 26], radius=7, outline=(92, 104, 120), width=1)
        d.text((x + 9, y + 4), lab, font=f, fill=TXT)
    yy = head - 4 + H + 12
    d.text((34, yy), "上排 A1–A5：靶场 / 既有兵营 / ART_04 骑士营 / 既有哨塔 / ART_04 礼拜堂　·　下排 B1–B4：既有农场 / ART_04 民兵营 / 既有铁匠铺 / 既有伐木场",
           font=F(14, True), fill=GOLD_L)
    d.text((34, yy + 28), "九格图为 58° 正交俯视近似（非游戏内实拍）；建筑相对大小按地块缩放规则归一，不代表真实世界比例。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_04_九格地形镜头.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 7. 队色可见性对照
# ---------------------------------------------------------------------------

def make_teamcolor(stats, masks, qc):
    W, H = 1900, 1220
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_04 · 队色可见性对照（渲染材质掩码实测，不含透明背景）",
                 "掩码编码：红=team · 绿=team_trim · 蓝=其他主体材质 · 透明=背景；统计 A>0.5 的可见像素。分别量 512/64/48 px 图标视角与 58° 玩法俯视。")
    # 表头
    cols = [("建筑", 40), ("图标视角掩码", 250), ("图标 512 可见占比", 410), ("占比条（0–45%）", 720),
            ("64px 合计", 1040), ("48px 合计", 1170), ("玩法 58° 可见占比", 1300), ("玩法条", 1580)]
    for txt, x in cols:
        d.text((x, 108), txt, font=F(12.5, True, mono=False), fill=GOLD_L)
    d.line([(40, 132), (W - 40, 132)], fill=(52, 62, 78), width=1)

    mesh_team = {"骑士营": stats["骑士营"]["team_pct"], "民兵营": stats["民兵营"]["team_pct"],
                 "靶场": stats["靶场"]["team_pct"], "礼拜堂": stats["礼拜堂"]["team_pct"],
                 "兵营": 5.1, "农场": 3.2, "铁匠铺": 2.1, "伐木场": 3.2}
    rows = NEW4 + REFS
    y0 = 144
    rh = 114
    max_pct = 45.0
    for i, cn in enumerate(rows):
        y = y0 + i * rh
        if i % 2 == 0:
            d.rectangle([32, y - 6, W - 32, y + rh - 10], fill=(19, 25, 34))
        key = KEYMAP[cn]
        is_new = cn in NEW4
        d.text((44, y + 6), cn, font=F(21, True), fill=GOLD_L if is_new else TXT)
        tag = "ART_04" if is_new else "既有参照"
        d.text((44, y + 38), tag, font=F(11.5, True, mono=True), fill=GOLD if is_new else DIM)
        d.text((44, y + 60), "网格队色 %.1f%%" % mesh_team[cn], font=F(11.5), fill=DIM)
        # 掩码缩略图
        mp = MASKS / ("%s_icon512.png" % cn)
        if mp.exists():
            mk = Image.open(mp).convert("RGBA")
            bgm = Image.new("RGB", (104, 104), (30, 37, 48))
            mk2 = mk.resize((104, 104), Image.Resampling.LANCZOS)
            bgm.paste(mk2, (0, 0), mk2)
            paste_round(cv, bgm, (250, y + 2, 104, 104), 8, border=(64, 74, 90))
        m512 = masks[cn]["icon512"]
        m64 = masks[cn]["icon64"]
        m48 = masks[cn]["icon48"]
        mg = masks[cn]["game512"]
        # 512 数字
        d.text((410, y + 8), "team  %.1f%%" % m512.get("team_pct", 0), font=F(15, True), fill=BLUE_L)
        d.text((410, y + 34), "trim  %.1f%%" % m512.get("trim_pct", 0), font=F(15, True), fill=GOLD_L)
        d.text((410, y + 62), "合计  %.1f%%" % m512.get("team_plus_trim_pct", 0), font=F(19, True), fill=TXT)
        # 512 堆叠条
        bx, bw, bh = 720, 270, 20
        d.rounded_rectangle([bx, y + 22, bx + bw, y + 22 + bh], radius=5, fill=(45, 54, 68))
        t = m512.get("team_pct", 0) / max_pct * bw
        tr = m512.get("trim_pct", 0) / max_pct * bw
        d.rounded_rectangle([bx, y + 22, bx + max(2, int(t)), y + 22 + bh], radius=5, fill=BLUE)
        if tr > 1:
            d.rounded_rectangle([bx + int(t), y + 22, bx + int(t + tr), y + 22 + bh], radius=4, fill=GOLD)
        # 网格线 10/20/30/40
        for g in (10, 20, 30, 40):
            gx = bx + int(g / max_pct * bw)
            d.line([(gx, y + 16), (gx, y + 48)], fill=(72, 82, 98), width=1)
            d.text((gx - 8, y + 52), "%d" % g, font=F(9, mono=True), fill=(100, 110, 124))
        d.text((bx, y + 72), "红/蓝=team，金=trim；0–45%% 标尺" % (), font=F(10.5), fill=DIM)
        # 64/48
        d.text((1040, y + 22), "%.1f%%" % m64.get("team_plus_trim_pct", 0), font=F(20, True), fill=TXT)
        d.text((1040, y + 52), "team %.1f" % m64.get("team_pct", 0), font=F(11), fill=DIM)
        d.text((1170, y + 22), "%.1f%%" % m48.get("team_plus_trim_pct", 0), font=F(20, True), fill=TXT)
        d.text((1170, y + 52), "team %.1f" % m48.get("team_pct", 0), font=F(11), fill=DIM)
        # 玩法
        d.text((1300, y + 8), "team  %.1f%%" % mg.get("team_pct", 0), font=F(15, True), fill=BLUE_L)
        d.text((1300, y + 34), "trim  %.1f%%" % mg.get("trim_pct", 0), font=F(15, True), fill=GOLD_L)
        d.text((1300, y + 62), "合计  %.1f%%" % mg.get("team_plus_trim_pct", 0), font=F(19, True), fill=TXT)
        bx2 = 1580
        bw2 = 230
        d.rounded_rectangle([bx2, y + 22, bx2 + bw2, y + 42], radius=5, fill=(45, 54, 68))
        t2 = mg.get("team_pct", 0) / max_pct * bw2
        tr2 = mg.get("trim_pct", 0) / max_pct * bw2
        d.rounded_rectangle([bx2, y + 22, bx2 + max(2, int(t2)), y + 42], radius=5, fill=BLUE)
        if tr2 > 1:
            d.rounded_rectangle([bx2 + int(t2), y + 22, bx2 + int(t2 + tr2), y + 42], radius=4, fill=GOLD)
        d.text((bx2, y + 52), "58° 俯视，屋顶可见面积更大", font=F(10.5), fill=DIM)
    yy = y0 + len(rows) * rh + 8
    d.line([(40, yy), (W - 40, yy)], fill=(52, 62, 78), width=1)
    gmin = min(masks[n]["game512"].get("team_plus_trim_pct", 0) for n in NEW4)
    gmax = max(masks[n]["game512"].get("team_plus_trim_pct", 0) for n in NEW4)
    rmin = min(masks[n]["game512"].get("team_plus_trim_pct", 0) for n in REFS)
    rmax = max(masks[n]["game512"].get("team_plus_trim_pct", 0) for n in REFS)
    d.text((40, yy + 14), "读法：民兵营图标可见队色 %.1f%% → %.1f%%，靶场 %.1f%% → %.1f%%，骑士营 %.1f%% → %.1f%%；玩法 58° 下四座新建筑为 %.1f–%.1f%%，既有参照仅 %.1f–%.1f%%。" % (
        masks["_old"]["民兵营"]["icon512"].get("team_plus_trim_pct", 0), masks["民兵营"]["icon512"].get("team_plus_trim_pct", 0),
        masks["_old"]["靶场"]["icon512"].get("team_plus_trim_pct", 0), masks["靶场"]["icon512"].get("team_plus_trim_pct", 0),
        masks["_old"]["骑士营"]["icon512"].get("team_plus_trim_pct", 0), masks["骑士营"]["icon512"].get("team_plus_trim_pct", 0),
        gmin, gmax, rmin, rmax), font=F(14, True), fill=GOLD_L)
    d.text((40, yy + 42), "说明：网格表面积队色（check_material 口径）与可见队色不是同一件事 —— 例如民兵营网格 17.6%，但 58° 可见 27.5%（蓝顶正对俯视相机）。本表只作诊断，不设强制百分比门槛。",
           font=F(12.5), fill=DIM)
    d.text((40, yy + 66), "数据源：_temp_qc/ART_04/_masks/*.json；掩码原图 *_icon512.png / *_game512.png 保留供复核。图标 48/64 px 为同机位直接渲染分辨率，不是由 512 缩略估算。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_04_队色可见性对照.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 8. 全量透明图标 + 缩略对照
# ---------------------------------------------------------------------------

def checker(size, cell=16, a=(176, 182, 190), b=(122, 128, 138)):
    im = Image.new("RGB", (size, size), a)
    d = ImageDraw.Draw(im)
    for y in range(0, size, cell):
        for x in range(0, size, cell):
            if (x // cell + y // cell) % 2 == 0:
                d.rectangle([x, y, x + cell - 1, y + cell - 1], fill=b)
    return im


def make_icons_all():
    cols, rows = 6, 3
    cw, ch = 300, 356
    W, H = 60 + cols * cw, 118 + rows * ch + 64
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_04 · 联盟全量透明图标（18 座 · 256×256 RGBA）",
                 "全部由各自正式 <建筑名>.glb 在干净场景中直出 512 透明渲染，再以预乘 alpha 的 Lanczos 降到 256 · 棋盘格仅用于展示透明区域")
    for i, cn in enumerate(NAMES):
        col, row = i % cols, i // cols
        x = 30 + col * cw
        y = 112 + row * ch
        icon_path = ASSETS / cn / (cn + ".png")
        im = Image.open(icon_path).convert("RGBA")
        ck = checker(256)
        ck.paste(im, (0, 0), im)
        paste_round(cv, ck, (x, y, 256, 256), 10, border=(70, 80, 96))
        d.text((x + 2, y + 264), "%02d  %s" % (i + 1, cn), font=F(18, True), fill=TXT)
        d.text((x + 2, y + 292), "256×256 RGBA · 透明角 0 · 无边框/文字/底座", font=F(10.5), fill=DIM)
        if cn in NEW4:
            badge(d, x + 196, y + 262, "ART_04", F(10.5, True, mono=True), fill=GOLD, fg=(24, 22, 18), padx=6, pady=2)
    d.text((30, H - 42), "核验：18/18 为 256×256 RGBA，四角 alpha=0，透明背景；原始 512 渲染在 _temp_qc/ART_04/_icons_raw/，逐项数据见 ART_04_图标技术核验.json。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_04_联盟全量透明图标.png"
    cv.save(out)
    print("SAVED", out.name)


def make_icons_thumb():
    cols, rows = 3, 6
    cw, ch = 610, 152
    W, H = 30 + cols * cw + 20, 112 + rows * ch + 56
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_04 · 联盟图标缩略对照（64 px / 48 px · 深色与浅色 UI）",
                 "每格直接使用正式 256×256 RGBA PNG 以 LANCZOS 缩到 64/48 px 实际显示；不描边、不加底色、不加投影")
    for i, cn in enumerate(NAMES):
        col, row = i % cols, i // cols
        x = 30 + col * cw
        y = 112 + row * ch
        d.rounded_rectangle([x, y, x + cw - 14, y + ch - 14], radius=12, fill=PANEL)
        im = Image.open(ASSETS / cn / (cn + ".png")).convert("RGBA")
        d.text((x + 14, y + 10), "%02d  %s" % (i + 1, cn), font=F(18, True), fill=GOLD_L if cn in NEW4 else TXT)
        if cn in NEW4:
            badge(d, x + 176, y + 10, "ART_04", F(10, True, mono=True), fill=GOLD, fg=(24, 22, 18), padx=6, pady=2)
        # 64 dark/light, 48 dark/light
        px = x + 14
        for sz in (64, 48):
            sm = im.resize((sz, sz), Image.Resampling.LANCZOS)
            for bgc, border in (((17, 23, 31), (72, 82, 98)), ((234, 227, 212), (180, 170, 150))):
                chip = Image.new("RGB", (84, 84), bgc)
                chip.paste(sm, ((84 - sz) // 2, (84 - sz) // 2), sm)
                paste_round(cv, chip, (px, y + 48, 84, 84), 8, border=border)
                px += 92
            px += 4
        d.text((x + 392, y + 48), "64 px / 48 px", font=F(12.5, True), fill=GOLD_L)
        d.text((x + 392, y + 70), "深色 / 浅色底", font=F(11.5), fill=DIM)
        d.text((x + 392, y + 92), "透明通道完整", font=F(11.5), fill=DIM)
        d.text((x + 392, y + 114), "256 RGBA 原图", font=F(11.5), fill=DIM)
    d.text((30, H - 38), "缩略检查目的：48 px 下仍能区分「骑士营=高塔+蓝顶」「民兵营=蓝顶大帐」「靶场=蓝顶馆+三圆靶」「礼拜堂=钟楼+十字坡顶」；既有建筑保持原识别轮廓。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_04_联盟图标缩略对照.png"
    cv.save(out)
    print("SAVED", out.name)


# ---------------------------------------------------------------------------
# 9. 命名迁移表 + 交付核验 JSON
# ---------------------------------------------------------------------------

def glb_policy(path):
    data = path.read_bytes()
    magic, ver, length = struct.unpack_from("<III", data, 0)
    off = 12
    j = {}
    while off < length:
        clen, ctype = struct.unpack_from("<II", data, off)
        off += 8
        if ctype == 0x4E4F534A:
            j = json.loads(data[off:off + clen].decode("utf-8"))
            break
        off += clen
    ex = (((j.get("scenes") or [{}])[0]).get("extras") or {})
    pol = ex.get("wi_art03_policy")
    if isinstance(pol, str):
        try:
            pol = json.loads(pol)
        except Exception:
            pass
    prims = [p for m in j.get("meshes", []) for p in m.get("primitives", [])]
    return {
        "policy": pol,
        "meshes": len(j.get("meshes", [])),
        "materials": sorted(m.get("name") for m in j.get("materials", [])),
        "animations": len(j.get("animations", [])),
        "skins": len(j.get("skins", [])),
        "all_primitives_have_normal": all("NORMAL" in p.get("attributes", {}) for p in prims),
        "primitives": len(prims),
    }


def glb_stats(path):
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
            if "indices" in pr:
                tris += j["accessors"][pr["indices"]]["count"] // 3
            else:
                tris += a["count"] // 3
    # glTF Y-up → Blender/世界 Z-up: size = (x, z, y)
    size = [round(mx[0] - mn[0], 3), round(mx[2] - mn[2], 3), round(mx[1] - mn[1], 3)]
    return {"tris": tris, "size_xyz_m": size, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def make_migration(stats, qc):
    mig = load_json(ART / "ART_04_资产命名迁移表.json", {})
    mig["schema"] = "WAR_ISLAND_ART_04_NAMING_MIGRATION"
    mig["standard"] = "BUILDING_DELIVERY_V2.2"
    mig["verified_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    for cn in NAMES:
        d = ASSETS / cn
        glb = d / (cn + ".glb")
        rec = mig.get("buildings", {}).get(cn, {})
        rec["canonical_glb"] = str(glb.relative_to(ROOT)).replace("\\", "/")
        rec["canonical_icon"] = str((d / (cn + ".png")).relative_to(ROOT)).replace("\\", "/")
        rec["top_level_glb"] = sorted(p.name for p in d.glob("*.glb"))
        rec["top_level_png"] = sorted(p.name for p in d.glob("*.png"))
        rec["legacy_archive_files"] = sorted(p.name for p in (d / "_历史版本").glob("*")) if (d / "_历史版本").exists() else []
        rec["legacy_archive_count"] = len(rec["legacy_archive_files"])
        if glb.exists():
            gs = glb_stats(glb)
            rec["canonical_tri"] = gs["tris"]
            rec["canonical_size_xyz_m"] = gs["size_xyz_m"]
            rec["canonical_sha256"] = gs["sha256"]
        rec["canonical_only"] = (rec["top_level_glb"] == [cn + ".glb"])
        if cn not in NEW4:
            rec["gameplay_source_verified"] = bool(rec.get("gameplay_source_sha256") == rec.get("canonical_sha256"))
            rec["note"] = "正式 <名>.glb = 原 <名>_手游_近.glb（逐字节一致，游戏实际使用版）；原 <名>.glb 展示版、LOD、变体、旧图标均归档到 _历史版本/"
        else:
            rec["note"] = "ART_04 重新生成正式 <名>.glb；%s 旧版归档为 _历史版本/%s_%s.glb，供新旧对照" % (
                OLD_STATS[cn]["label"], cn, {"骑士营": "ART03", "民兵营": "ART03", "礼拜堂": "ART03", "靶场": "R1"}[cn])
        mig["buildings"][cn] = rec
    (ART / "ART_04_资产命名迁移表.json").write_text(json.dumps(mig, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED ART_04_资产命名迁移表.json")


def make_delivery(stats, qc, masks):
    icon_verify = load_json(ICON_VERIFY, {"icons": {}}).get("icons", {})
    mig = load_json(ART / "ART_04_资产命名迁移表.json", {})
    out = {
        "schema": "WAR_ISLAND_ART_04_DELIVERY_CHECK",
        "standard": "BUILDING_DELIVERY_V2.2",
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "workspace": str(ROOT).replace("\\", "/"),
        "buildings": {},
    }
    forbidden = ("_手游_", "_低模", "_桌面", "_展示", "_图标", "_LOD", "_R1", "_R2", "_R3", "_最终版", "星")
    all_ok = True
    for cn in NAMES:
        d = ASSETS / cn
        glb = d / (cn + ".glb")
        icon = d / (cn + ".png")
        gs = glb_stats(glb) if glb.exists() else {}
        iv = icon_verify.get(cn, {})
        q = qc.get(cn, {})
        checks = {c["id"]: c["status"] for c in q.get("checks", [])}
        top_glb = sorted(p.name for p in d.glob("*.glb"))
        top_png = sorted(p.name for p in d.glob("*.png"))
        policy = glb_policy(glb) if glb.exists() else {}
        rec = {
            "canonical_glb": str(glb.relative_to(ROOT)).replace("\\", "/"),
            "canonical_icon": str(icon.relative_to(ROOT)).replace("\\", "/"),
            "revision": "ART_04" if cn in NEW4 else "既有（逐字节沿用 _手游_近）",
            "triangles_informational": gs.get("tris"),
            "size_xyz_m": gs.get("size_xyz_m"),
            "glb_bytes": gs.get("bytes"),
            "glb_sha256": gs.get("sha256"),
            "icon": iv,
            "icon_source": "_temp_qc/ART_04/_icons_raw/%s_512.png → 预乘 alpha Lanczos 256" % cn,
            "canonical_only_glb": top_glb == [cn + ".glb"],
            "canonical_only_png": top_png == [cn + ".png"],
            "top_level_glb": top_glb,
            "top_level_png": top_png,
            "legacy_archive_count": mig.get("buildings", {}).get(cn, {}).get("legacy_archive_count", 0),
            "forbidden_suffix_in_canonical": any(tok.lower() in (cn + ".glb").lower() for tok in forbidden),
            "materials": policy.get("materials"),
            "policy": policy.get("policy"),
            "glb_binary_inspection": policy,
            "qc_result": q.get("result"),
            "qc_checks": checks,
            "qc_warn": [c["line"] for c in q.get("checks", []) if c["status"] == "WARN"],
            "qc_fail": [c["line"] for c in q.get("checks", []) if c["status"] == "FAIL"],
        }
        if cn in NEW4:
            rec["qc_scope"] = "ART_04 严格门禁（building_new）"
            rec["legacy_exception"] = False
            rec["team_visibility"] = {k: masks[cn][k] for k in ("icon512", "icon64", "icon48", "game512")}
            rec["old_visibility"] = masks["_old"][cn]
        else:
            rec["qc_scope"] = "既有资产参照体检（building；几何不改）"
            rec["legacy_exception"] = q.get("result") != "PASS"
            rec["legacy_note"] = "严格门禁的失败/警告来自历史批准模型的既有特征（低队色网格面积、部分旧式软法线），本批按任务要求保留几何不改；仅统一正式名并重出透明图标。"
        out["buildings"][cn] = rec
        ok = rec["canonical_only_glb"] and rec["canonical_only_png"] and iv.get("has_alpha") and iv.get("size") == [256, 256]
        if cn in NEW4:
            ok = ok and q.get("result") == "PASS"
        all_ok = all_ok and ok
    pm = load_json(TILES / "pair_bk_meta.json", {"items": []})
    pmap = {it["key"]: it for it in pm.get("items", [])}
    def _ph(k):
        b = pmap.get(k, {}).get("px_bbox", [0, 0, 0, 1])
        return round(b[3] - b[1], 1)
    hb, hk = _ph("barracks"), _ph("knight")
    out["same_camera_height"] = {
        "camera": "ortho az 26 / el 27, pair_barracks_knight.png",
        "barracks_px_height": hb, "knight_px_height": hk,
        "knight_over_barracks_pct": round(hk / max(1.0, hb) * 100.0, 1),
        "target_band_pct": [110.0, 120.0],
        "barracks_bbox_height_m": 11.60, "knight_bbox_height_m": stats["骑士营"]["size"][2],
        "note": "表观高度按同机位投影像素计；兵营实际 Blender bbox 高度为 11.60 m（14.73 m 是占地深度）。",
    }
    out["summary"] = {
        "building_count": len(NAMES),
        "revised_art04": NEW4,
        "unchanged_legacy": [n for n in NAMES if n not in NEW4],
        "all_canonical_named": all(v["canonical_only_glb"] and v["canonical_only_png"] for v in out["buildings"].values()),
        "all_icons_256_rgba_transparent": all(v["icon"].get("has_alpha") and v["icon"].get("size") == [256, 256] for v in out["buildings"].values()),
        "art04_strict_qc_pass": {n: out["buildings"][n]["qc_result"] for n in NEW4},
        "legacy_qc_exceptions": [n for n in NAMES if n not in NEW4 and out["buildings"][n]["legacy_exception"]],
        "pipeline_tests": load_json(ART / "ART_04_管线反例测试.json", {"note": "见 ART_04_管线反例测试.json"}),
        "overall_delivery_ok": bool(all_ok),
    }
    (ART / "ART_04_交付核验.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED ART_04_交付核验.json  overall_delivery_ok=", all_ok)


def main():
    stats = load_stats()
    qc = load_qc()
    masks = load_masks()
    make_old_new(stats, masks)
    make_hero4(stats)
    make_pair_bk(stats, masks)
    make_clay_sil()
    make_lineup(stats, masks)
    make_ninegrid()
    make_teamcolor(stats, masks, qc)
    make_icons_all()
    make_icons_thumb()
    make_migration(stats, qc)
    make_delivery(stats, qc, masks)


if __name__ == "__main__":
    main()
