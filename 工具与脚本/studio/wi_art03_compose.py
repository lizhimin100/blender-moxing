# -*- coding: utf-8 -*-
"""wi_art03_compose.py —— ART_03 视觉交付合成端（系统 Python + Pillow/numpy）。

读取 `_temp_qc/ART_03/_tiles/` 的 Blender 实拍渲染、`_temp_qc/R2/tiles/` 既有 R2 证据、
`_temp_qc/ART_03/qc_*.json` 与正式图标；只做事实陈述型排版与图标技术核验，不做自动审美判定。
输出：
  ART_03_新旧对照.png / ART_03_三建筑同框.png / ART_03_联盟同框.png
  ART_03_九格游戏镜头.png / ART_03_三座独立预览.png
  ART_03_独立预览_骑士营.png / _民兵营.png / _礼拜堂.png
  ART_03_轮廓泥模盲审.png + ART_03_盲审_匿名映射.json
  ART_03_图标缩略对照.png + ART_03_图标技术核验.json
  ART_03_交付核验.json
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
QC = ROOT / "_temp_qc"
ART = QC / "ART_03"
TILES = ART / "_tiles"
R2 = QC / "R2" / "tiles"
ASSETS = ROOT / "建筑" / "联盟"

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
TEAL = (104, 177, 188)
BLUE = (76, 126, 214)
GREEN = (88, 173, 114)

NEW = [
    ("骑士营", "knight", "KNIGHT STABLES", "三开间开放马厩 · 草槽喂食 / 披鞍战马 / 十字山墙门楼 / 八角草料塔与金马风向标"),
    ("民兵营", "militia", "MILITIA CAMP", "主脊指挥帐 / 十边钟形帐 / A 字睡帐 / 单坡飞布棚 · 火塘吊锅 / 枪架 / 军旗 / 双轮板车"),
    ("礼拜堂", "chapel", "CHAPEL", "拉丁十字 + 左前钟楼（金钟可见）/ 蓝釉八角尖塔 / 玫瑰窗与双联彩窗 / 五面后殿 / 柏树墓园"),
]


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


def paste_silhouette(canvas, sil_path, box, ink=(20, 26, 33), bg=(243, 239, 230)):
    x, y, w, h = box
    panel = Image.new("RGB", (w, h), bg)
    canvas.paste(panel, (x, y), rr_mask((w, h), 12))
    im = Image.open(sil_path).convert("RGBA")
    alpha = im.getchannel("A")
    bb = alpha.getbbox()
    if bb:
        alpha = alpha.crop(bb)
    k = min((w - 56) / alpha.size[0], (h - 46) / alpha.size[1])
    nw, nh = max(1, int(alpha.size[0] * k)), max(1, int(alpha.size[1] * k))
    alpha = alpha.resize((nw, nh), Image.Resampling.LANCZOS)
    block = Image.new("RGB", (nw, nh), ink)
    canvas.paste(block, (x + (w - nw) // 2, y + (h - nh) // 2), alpha)


def top_band(canvas, title, sub, tag="WAR_ISLAND · ART_03"):
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, canvas.size[0], 5], fill=GOLD)
    d.text((40, 20), title, font=F(32, True), fill=TXT)
    d.text((40, 66), sub, font=F(14.5), fill=DIM)
    f = F(13, True, mono=True)
    d.text((canvas.size[0] - 40 - tw(d, tag, f), 30), tag, font=f, fill=GOLD_L)
    return d


def badge(d, x, y, text, font, fill=GOLD, fg=(22, 20, 16), padx=9, pady=4, radius=6):
    w = int(tw(d, text, font)) + padx * 2
    h = font.size + pady * 2 + 2
    d.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=fill)
    d.text((x + padx, y + pady - 1), text, font=font, fill=fg)
    return w, h


def load_new_stats():
    out = {}
    for cn in ("骑士营", "民兵营", "礼拜堂"):
        p = QC / ("gen_%s.json" % cn)
        if p.exists():
            out[cn] = json.loads(p.read_text(encoding="utf-8"))
    return out


def load_qc():
    out = {}
    for cn in ("骑士营", "民兵营", "礼拜堂"):
        p = ART / ("qc_%s.json" % cn)
        if p.exists():
            out[cn] = json.loads(p.read_text(encoding="utf-8"))
    return out


def metrics_line(st):
    return "%d tri（信息性） · %.2f × %.2f × %.2f m · 队色 %.1f%% · 4 槽 · 0 骨 / 0 动画" % (
        st["tris"], st["size"][0], st["size"][1], st["size"][2], st["team_pct"])


# ---------------------------------------------------------------------------
def make_old_new(stats):
    W, H = 1900, 1260
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_03 · 新旧对照（R2 旧版 → ART_03 新版）",
                 "左：R2 已交付渲染（既有证据 _temp_qc/R2/tiles） · 右：ART_03 正式 GLB 直出渲染（同 3/4 机位/同三点光） · 三座全部重构主体构图")
    # 列头
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 40 + i * 612
        d.rounded_rectangle([x, 108, x + 588, 152], radius=10, fill=PANEL)
        d.text((x + 16, 116), "%02d  %s" % (i + 1, cn), font=F(21, True), fill=GOLD_L)
        d.text((x + 360, 124), en, font=F(11, True, mono=True), fill=DIM)
        # R2
        old = Image.open(R2 / ("lineup_%s.png" % key)).convert("RGB")
        paste_round(cv, fit_contain(old, (588, 428)), (x, 164, 588, 428), 12, border=(54, 64, 80))
        badge(d, x + 14, 176, "R2 · 旧版（已撤回）", F(13, True), fill=(92, 70, 52), fg=(248, 233, 210))
        # 新版
        newp = TILES / ("lineup_%s.png" % key)
        new = Image.open(newp).convert("RGB") if newp.exists() else Image.open(TILES / ("hero_%s.png" % key))
        paste_round(cv, fit_contain(new, (588, 428)), (x, 608, 588, 428), 12, border=(214, 170, 80))
        badge(d, x + 14, 620, "ART_03 · 新版（正式交付）", F(13, True), fill=GOLD, fg=(24, 22, 18))
        # 指标/要点
        st = stats.get(cn)
        if st:
            d.text((x + 14, 1048), metrics_line(st), font=F(12.5, True), fill=GOLD_L)
        d.text((x + 14, 1074), desc[:27], font=F(12.5), fill=DIM)
        d.text((x + 14, 1096), desc[27:], font=F(12.5), fill=DIM)
    d.line([(40, 1146), (W - 40, 1146)], fill=(48, 58, 72), width=1)
    d.text((40, 1162), "工艺：0 曲面细分 / 选择性低段数倒角 / 全平面着色 / 显式导出 NORMAL（回读最大偏差 < 0.05°） / 单一定义 GLB；三角面仅统计（无 4500 上限）。",
           font=F(13), fill=DIM)
    d.text((40, 1192), "R2 主要问题：重复蓝顶大棚 / 院心展示马与马厩脱节；刚性房屋状帐篷；大块无特征多边形礼拜堂与蓝绿屋面冲突。",
           font=F(13), fill=DIM)
    out = ART / "ART_03_新旧对照.png"
    cv.save(out)
    print("SAVED", out.name)


def make_trio(stats):
    meta = json.loads((TILES / "trio_new_meta.json").read_text(encoding="utf-8"))
    img = Image.open(TILES / "trio_new.png").convert("RGB")
    W, H = img.size
    cv = Image.new("RGB", (W, H + 250), BG)
    d = top_band(cv, "ART_03 · 新联盟三建筑同框", "正式 GLB 直出 · 同机位（az 22° / el 27°）/ 同三点光 / 同真实比例（1 unit = 1 m）· 左→右：骑士营 / 民兵营 / 礼拜堂")
    cv.paste(img, (0, 100))
    # 图像内底部编号徽标
    items = sorted(meta["items"], key=lambda it: it["px"][0])
    key2idx = {"knight": 0, "militia": 1, "chapel": 2}
    for it in items:
        idx = key2idx[it["key"]]
        cx = (it["px_bbox"][0] + it["px_bbox"][2]) * 0.5
        by = min(H - 12, it["px_bbox"][3] + 14)
        lab = "%02d  %s" % (idx + 1, NEW[idx][0])
        w = int(tw(d, lab, F(17, True))) + 26
        d.rounded_rectangle([cx - w // 2, 100 + by - 4, cx + w // 2, 100 + by + 28], radius=8, fill=(18, 23, 31))
        d.rounded_rectangle([cx - w // 2, 100 + by - 4, cx + w // 2, 100 + by + 28], radius=8, outline=GOLD, width=1)
        d.text((cx - w // 2 + 13, 100 + by + 1), lab, font=F(17, True), fill=GOLD_L)
    # 底部三列信息
    y0 = H + 118
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 34 + i * 690
        d.rounded_rectangle([x, y0, x + 660, y0 + 102], radius=12, fill=PANEL)
        st = stats.get(cn, {})
        d.text((x + 18, y0 + 12), "%02d  %s" % (i + 1, cn), font=F(22, True), fill=GOLD_L)
        d.text((x + 18 + 165, y0 + 20), en, font=F(12, True, mono=True), fill=DIM)
        d.text((x + 18, y0 + 48), metrics_line(st), font=F(12.5), fill=TXT)
        d.text((x + 18, y0 + 73), desc, font=F(12.5), fill=DIM)
    out = ART / "ART_03_三建筑同框.png"
    cv.save(out)
    print("SAVED", out.name)


def make_family(stats):
    meta = json.loads((TILES / "family8_meta.json").read_text(encoding="utf-8"))
    img = Image.open(TILES / "family8.png").convert("RGB")
    W, H = img.size
    head, foot = 104, 300
    cv = Image.new("RGB", (W, H + head + foot), BG)
    d = top_band(cv, "ART_03 · 联盟建筑家族同框（原版 4 + 靶场 + ART_03 新 3）",
                 "同一场景 / 同一正交机位（az 16° / el 35°）/ 同一三点光 / 同一真实比例 · 上排：原版兵营 · 铁匠铺 · 农场 · 伐木场；下排：靶场 · 民兵营 · 骑士营 · 礼拜堂")
    cv.paste(img, (0, head - 4))
    labels = {
        "barracks": ("01", "原版兵营", "ORIGINAL"),
        "blacksmith": ("02", "原版铁匠铺", "ORIGINAL"),
        "farm": ("03", "原版农场", "ORIGINAL"),
        "lumber": ("04", "原版伐木场", "ORIGINAL"),
        "archery": ("05", "靶场", "R1 保留"),
        "militia": ("06", "新民兵营", "ART_03"),
        "knight": ("07", "新骑士营", "ART_03"),
        "chapel": ("08", "新礼拜堂", "ART_03"),
    }
    # 图像内底部标签（按 x 排序从左到右 01..08）
    items = sorted(meta["items"], key=lambda it: it["px_bbox"][0])
    for i, it in enumerate(items):
        key = it["key"]
        idx, cn, tag = labels[key]
        if key == "barracks": idx = "01"
        cx = (it["px_bbox"][0] + it["px_bbox"][2]) * 0.5
        by = min(H - 18, it["px_bbox"][3] + 12)
        lab = "%s  %s · %s" % (idx, cn, tag)
        w = int(tw(d, lab, F(14, True))) + 22
        x0 = max(8, min(W - w - 8, int(cx - w / 2)))
        d.rounded_rectangle([x0, head - 4 + by - 2, x0 + w, head - 4 + by + 24], radius=7, fill=(17, 22, 30))
        d.rounded_rectangle([x0, head - 4 + by - 2, x0 + w, head - 4 + by + 24], radius=7, outline=(GOLD if tag == "ART_03" else (105, 115, 130)), width=1)
        d.text((x0 + 11, head - 4 + by + 2), lab, font=F(14, True), fill=GOLD_L if tag == "ART_03" else TXT)
    # 底部图例 2 行 × 4 列
    orig = {
        "barracks": ("17440 tri", "11.08 × 11.60 × 14.73 m", "原版 · 石堡主楼/垛口/垂旗"),
        "blacksmith": ("14614 tri", "9.93 × 11.83 × 11.81 m", "原版 · 深板岩坡顶/炉火/烟囱"),
        "farm": ("10321 tri", "15.35 × 10.11 × 12.75 m", "原版 · 风车/谷仓/垄田"),
        "lumber": ("11324 tri", "16.81 × 7.72 × 10.92 m", "原版 · 水锯/原木/木棚"),
        "archery": ("4486 tri", "13.80 × 12.00 × 5.73 m", "R1 保留 · 三靶位/挡箭土墙/修械棚"),
    }
    order = ["barracks", "blacksmith", "farm", "lumber", "archery", "militia", "knight", "chapel"]
    yb = head - 4 + H + 14
    for i, key in enumerate(order):
        col, row = i % 4, i // 4
        x = 26 + col * (W - 52) // 4
        y = yb + row * 118
        cw = (W - 52) // 4 - 12
        d.rounded_rectangle([x, y, x + cw, y + 106], radius=10, fill=PANEL)
        idx, cn, tag = labels[key]
        d.text((x + 14, y + 10), idx, font=F(15, True, mono=True), fill=GOLD)
        d.text((x + 46, y + 6), cn, font=F(20, True), fill=TXT)
        ctag = F(11, True, mono=True)
        d.text((x + cw - 12 - tw(d, tag, ctag), y + 12), tag, font=ctag, fill=GOLD_L if tag == "ART_03" else DIM)
        if key in ("militia", "knight", "chapel"):
            st = stats.get({"militia": "民兵营", "knight": "骑士营", "chapel": "礼拜堂"}[key], {})
            d.text((x + 14, y + 40), "%d tri（信息性） · %.2f × %.2f × %.2f m · 队色 %.1f%%" % (
                st.get("tris", 0), *st.get("size", [0, 0, 0]), st.get("team_pct", 0)), font=F(12.5, True), fill=GOLD_L)
            desc_full = [n for n in NEW if n[1] == key][0][3]
            d.text((x + 14, y + 64), desc_full[:34], font=F(12), fill=DIM)
            d.text((x + 14, y + 84), "0 细分 · 平面着色 · NORMAL 已导出 · 0 骨/动画", font=F(11.5), fill=DIM)
        else:
            tri, size, note = orig[key]
            d.text((x + 14, y + 40), "%s · %s" % (tri, size), font=F(12.5, True), fill=GOLD_L)
            d.text((x + 14, y + 64), note, font=F(12), fill=DIM)
            d.text((x + 14, y + 84), "历史批准资产（只读引用，未修改）", font=F(11.5), fill=DIM)
    out = ART / "ART_03_联盟同框.png"
    cv.save(out)
    print("SAVED", out.name)


def make_ninegrid():
    raw = TILES / "ninegrid_raw.png"
    meta = json.loads((TILES / "ninegrid_meta.json").read_text(encoding="utf-8"))
    img = Image.open(raw).convert("RGB")
    W, H = img.size
    cv = Image.new("RGB", (W, H + 188), BG)
    d = top_band(cv, "ART_03 · 九格玩法镜头近似（58° 正交俯视 / 7×7 m 地块 / 8.3 m 间距）",
                 "沿用既有九格预览口径：建筑按地块上限等比缩放（占地 ≤ 2.87 m、限高 ≤ 2.94 m），仅用于检验缩略可读性，不代表真实比例。")
    cv.paste(img, (0, 104))
    # 标签（避开模型：放在每格前缘）
    f = F(14, True)
    for p in meta.get("plots", []):
        px, py = p.get("px_front_label", p.get("px_center", [0, 0]))
        lab = "%s  %s" % (p.get("label", "?"), p.get("cn", p.get("key", "?")))
        w = int(tw(d, lab, f)) + 18
        x = int(max(4, min(W - w - 4, px - w / 2)))
        y = int(104 + py - 12)
        d.rounded_rectangle([x, y, x + w, y + 26], radius=7, fill=(18, 23, 31))
        d.rounded_rectangle([x, y, x + w, y + 26], radius=7, outline=(92, 104, 120), width=1)
        d.text((x + 9, y + 4), lab, font=f, fill=TXT)
    yy = 104 + H + 16
    d.text((34, yy), "上排 A1–A5：靶场 / 原版兵营 / 新骑士营 / 原版哨塔 / 新礼拜堂　·　下排 B1–B4：原版农场 / 新民兵营 / 原版铁匠铺 / 原版伐木场",
           font=F(14, True), fill=GOLD_L)
    d.text((34, yy + 28), "九格图为既有 wi_batch31_stage.py 生成（读入本次正式 GLB）；展示比例只用于玩法构图检验，正式尺寸/比例以上方同框图与 QC 数据为准。",
           font=F(13), fill=DIM)
    out = ART / "ART_03_九格游戏镜头.png"
    cv.save(out)
    print("SAVED", out.name)


def make_hero_cards(stats):
    desc_lines = {
        "骑士营": ["三开间开放马厩：披鞍米灰马居中、栗马在低栏草槽进食；", "十字山墙蓝瓦门楼 + 马蹄徽；八角草料塔 + 金马风向标。"],
        "民兵营": ["主脊指挥帐（束带门帘/帷幕/内案）· 十边钟形帐 · A 字睡帐 · 飞布棚；", "火塘吊锅 / 枪架圆盾 / 军旗 / 双轮板车军需；布面用下垂、折痕与卷边表达。"],
        "礼拜堂": ["拉丁十字 + 左前钟楼（正面与侧面尖拱，金钟可见）/ 蓝釉八角尖塔；", "玫瑰窗 / 东端双联彩窗 / 五面后殿 / 柏树墓园与石十字；金十字屋脊。"],
    }
    for i, (cn, key, en, desc) in enumerate(NEW):
        hero = Image.open(TILES / ("hero_%s.png" % key)).convert("RGB")
        W, H = hero.size
        cv = Image.new("RGB", (W, H + 230), BG)
        d = top_band(cv, "ART_03 · 新%s独立预览" % cn, "正式 GLB 直出 · Cycles · 正交 3/4 英雄视角（az 32° / el 26°）· 同机位/同三点光", tag="WAR_ISLAND · ART_03")
        cv.paste(hero, (0, 100))
        y = H + 116
        d.rounded_rectangle([36, y, W - 36, y + 92], radius=12, fill=PANEL)
        st = stats.get(cn, {})
        d.text((54, y + 10), "%s  %s" % (cn, en), font=F(23, True), fill=GOLD_L)
        d.text((54, y + 44), metrics_line(st), font=F(14, True), fill=TXT)
        d.text((54, y + 68), desc, font=F(13), fill=DIM)
        d.text((36, H + 222), "低模手工面 %d tri → %d tri（信息性统计，无 4500 面预算） · 选择性低段数倒角 %d 件 · 曲面细分 0 次 / 0 级 · 显式 NORMAL 导出" % (
            st.get("stage", {}).get("polycount", 0) if False else st.get("stage", {}).get("lowpoly_tris", 0),
            st.get("tris", 0), st.get("stage", {}).get("bevel_ops", 0)), font=F(12), fill=DIM)
        out = ART / ("ART_03_独立预览_%s.png" % cn)
        cv.save(out)
        print("SAVED", out.name)
    # 合集（横排）
    W, H = 1900, 760
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_03 · 三座新建筑独立预览（正式 GLB 直出）", "同一正交 3/4 机位（az 32° / el 26°）· 同三点光与曝光 · 真实比例")
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 30 + i * 620
        im = fit_contain(Image.open(TILES / ("hero_%s.png" % key)).convert("RGB"), (600, 500))
        paste_round(cv, im, (x, 104, 600, 500), 12, border=(54, 64, 80))
        d.text((x + 6, 616), "%02d  %s" % (i + 1, cn), font=F(24, True), fill=GOLD_L)
        d.text((x + 160, 626), en, font=F(12, True, mono=True), fill=DIM)
        st = stats.get(cn, {})
        d.text((x + 6, 654), "%d tri（信息性） · %.2f × %.2f × %.2f m · 队色 %.1f%%" % (
            st.get("tris", 0), *st.get("size", [0, 0, 0]), st.get("team_pct", 0)), font=F(13, True), fill=TXT)
        d.text((x + 6, 680), desc[:36], font=F(12), fill=DIM)
        d.text((x + 6, 700), desc[36:], font=F(12), fill=DIM)
    d.text((30, 734), "说明：三张独立预览原图（1200×1000）另存 _temp_qc/ART_03/_tiles/hero_*.png；本图仅作合集。", font=F(11.5), fill=DIM)
    out = ART / "ART_03_三座独立预览.png"
    cv.save(out)
    print("SAVED", out.name)


def make_anon(stats):
    clay_order = ["chapel", "militia", "knight"]
    sil_order = ["knight", "chapel", "militia"]
    W, H = 1860, 1210
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_03 · 匿名泥模 / 纯建筑剪影（无名称 · 无阵营色）",
                 "上排：中性泥模（az 32° / el 26°）· 下排：剔除公共底座后的纯建筑剪影 · 每座只出现一次；顺序映射另存 JSON，供盲审判断身份是否仍可辨。",
                 tag="UNLABELLED · BLIND CHECK")
    cw, ch = 582, 470
    for i, key in enumerate(clay_order):
        x = 36 + i * 606
        img = fit_contain(Image.open(TILES / ("clay_%s.png" % key)).convert("RGB"), (cw, ch))
        paste_round(cv, img, (x, 112, cw, ch), 12, border=(56, 62, 70))
        badge(d, x + 14, 124, "CLAY · ?", F(13, True, mono=True), fill=(58, 62, 68), fg=(224, 222, 214))
    for i, key in enumerate(sil_order):
        x = 36 + i * 606
        paste_silhouette(cv, TILES / ("sil_arch_%s.png" % key), (x, 610, cw, ch))
        badge(d, x + 14, 622, "SILHOUETTE · ?", F(13, True, mono=True), fill=(225, 219, 207), fg=(29, 33, 39))
    d.text((36, 1102), "请仅凭泥模/剪影判断三座建筑的功能身份（骑兵马厩 / 临时民兵营地 / 西方奇幻礼拜堂）与体量差异 —— 不看名称、不看阵营色、不看预设立场。",
           font=F(14), fill=GOLD_L)
    d.text((36, 1130), "匿名顺序（暂不显示）：上排 / 下排映射见 _temp_qc/ART_03/ART_03_盲审_匿名映射.json；原始 clay_*.png / sil_arch_*.png 保留在 _tiles/ 供复核。",
           font=F(12.5), fill=DIM)
    out = ART / "ART_03_轮廓泥模盲审.png"
    cv.save(out)
    mapping = {
        "note": "匿名盲审顺序；上排为 clay，下排为 sil_arch。仅此文件记录映射，图版本身不显示名称/阵营。",
        "clay_row": clay_order, "silhouette_row": sil_order,
        "answer_key": {"knight": "骑士营（马厩）", "militia": "民兵营（营地）", "chapel": "礼拜堂"},
    }
    (ART / "ART_03_盲审_匿名映射.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED", out.name)


def make_icons():
    W, H = 1700, 820
    cv = Image.new("RGB", (W, H), BG)
    d = top_band(cv, "ART_03 · 官方透明图标缩略对照（由最终正式 GLB 渲染）",
                 "256×256 RGBA 透明底 · 44px 细描边（512 基准 / 4px → 256 为 2px）· 接地软影 · 检查 64 px / 48 px 在深色与浅色 UI 上的可读性")
    report = {}
    for i, (cn, key, en, desc) in enumerate(NEW):
        x = 42 + i * 552
        icon_path = ASSETS / cn / ("%s_图标.png" % cn)
        im = Image.open(icon_path).convert("RGBA")
        # 透明核验
        a = im.getchannel("A")
        hist = a.histogram()
        alpha_vals = {v: hist[v] for v in (0, 255) if hist[v]}
        corners = [a.getpixel(p) for p in ((0, 0), (im.width - 1, 0), (0, im.height - 1), (im.width - 1, im.height - 1))]
        bbox = a.getbbox()
        report[cn] = {
            "path": str(icon_path.relative_to(ROOT)).replace("\\", "/"), "size": list(im.size), "mode": im.mode,
            "bytes": icon_path.stat().st_size, "alpha_zero_px": int(hist[0]), "alpha_full_px": int(hist[255]),
            "alpha_partial_px": int(im.width * im.height - hist[0] - hist[255]),
            "corner_alpha": corners, "alpha_bbox": list(bbox) if bbox else None,
            "sha256": hashlib.sha256(icon_path.read_bytes()).hexdigest(),
            "rgba_256_transparent": bool(im.size == (256, 256) and im.mode == "RGBA" and max(corners) == 0 and bbox),
        }
        # 大图卡
        card = Image.new("RGB", (390, 390), (25, 32, 42))
        # 淡格背景
        dd = ImageDraw.Draw(card)
        for g in range(0, 390, 30):
            dd.line([(g, 0), (g, 389)], fill=(31, 39, 51), width=1)
            dd.line([(0, g), (389, g)], fill=(31, 39, 51), width=1)
        big = im.resize((320, 320), Image.Resampling.LANCZOS)
        card.paste(big, (35, 35), big)
        paste_round(cv, card, (x, 108, 390, 390), 12, border=(56, 67, 84))
        d.text((x + 406, 118), "%02d" % (i + 1), font=F(15, True, mono=True), fill=GOLD)
        d.text((x + 406, 146), cn, font=F(26, True), fill=TXT)
        d.text((x + 406, 186), "ART_03 正式图标", font=F(13, True), fill=GOLD_L)
        for ln in ("256×256 RGBA PNG", "透明底 / 无边框 / 无文字", "48 px 与 64 px 见下方"):
            d.text((x + 406, 212 + 20 * (("256×256 RGBA PNG", "透明底 / 无边框 / 无文字", "48 px 与 64 px 见下方").index(ln))), ln, font=F(12.5), fill=DIM)
        # 缩略检查：64 / 48 × 深/浅底
        yy = 522
        d.text((x, yy), "64 px / 48 px 实际显示尺寸（深色 UI 与浅色羊皮纸）：", font=F(12.5), fill=DIM)
        yy += 28
        for sz in (64, 48):
            small = im.resize((sz, sz), Image.Resampling.LANCZOS)
            for j, (bgc, tag) in enumerate((((17, 23, 31), "dark"), ((231, 224, 209), "light"))):
                px = x + (0 if sz == 64 else 310) + j * (96 if sz == 64 else 92)
                chip = Image.new("RGB", (84, 80), bgc)
                chip.paste(small, ((84 - sz) // 2, (80 - sz) // 2), small)
                paste_round(cv, chip, (px, yy, 84, 80), 8, border=(70, 80, 96) if tag == "dark" else (176, 166, 148))
            d.text((x + 270, yy + 12), "64 px" if sz == 64 else "48 px", font=F(12, True, mono=True), fill=GOLD_L)
            d.text((x + 270, yy + 30), "→ 1:4 / 1:5.3 缩略" if sz == 64 else "→ 小图标 / 列表", font=F(11), fill=DIM)
            yy += 92
        d.text((x, yy + 6), "alpha 0(px) %d · 全透明角 %s · 围包 %s" % (hist[0], max(corners) == 0, ",".join(map(str, bbox)) if bbox else "-"),
               font=F(11, mono=True), fill=DIM)
    d.line([(42, 758), (W - 42, 758)], fill=(48, 58, 72), width=1)
    d.text((42, 770), "透明合成使用官方 256 PNG 原图；64/48 px 为 LANCZOS 实缩，透明通道完整保留，可叠在任意 UI 底色上。核验数据：ART_03_图标技术核验.json",
           font=F(12.5), fill=DIM)
    out = ART / "ART_03_图标缩略对照.png"
    cv.save(out)
    (ART / "ART_03_图标技术核验.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED", out.name)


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
        pol = json.loads(pol)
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


def make_delivery(stats, qc):
    out = {"schema": "WAR_ISLAND_ART_03_DELIVERY_CHECK", "assets": {}}
    for i, (cn, key, en, desc) in enumerate(NEW):
        folder = ASSETS / cn
        files = sorted(p.name for p in folder.iterdir() if p.is_file())
        glb = folder / ("%s_手游_近.glb" % cn)
        icon = folder / ("%s_图标.png" % cn)
        q = qc.get(cn, {})
        checks = {c["id"]: c["status"] for c in q.get("checks", [])}
        out["assets"][cn] = {
            "glb": str(glb.relative_to(ROOT)).replace("\\", "/"),
            "icon": str(icon.relative_to(ROOT)).replace("\\", "/"),
            "folder_files": files,
            "two_file_delivery": files == sorted(["%s_手游_近.glb" % cn, "%s_图标.png" % cn]),
            "glb_bytes": glb.stat().st_size,
            "glb_sha256": hashlib.sha256(glb.read_bytes()).hexdigest(),
            "icon_bytes": icon.stat().st_size,
            "icon_sha256": hashlib.sha256(icon.read_bytes()).hexdigest(),
            "triangles_informational": stats.get(cn, {}).get("tris"),
            "size_xyz_m": stats.get(cn, {}).get("size"),
            "team_pct": stats.get(cn, {}).get("team_pct"),
            "materials": stats.get(cn, {}).get("materials"),
            "qc_result": q.get("result"),
            "qc_checks": checks,
            "qc_warn": [c["line"] for c in q.get("checks", []) if c["status"] == "WARN"],
            "glb_binary_inspection": glb_policy(glb),
        }
    (ART / "ART_03_交付核验.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SAVED ART_03_交付核验.json")


def main():
    stats = load_new_stats()
    qc = load_qc()
    make_old_new(stats)
    make_trio(stats)
    make_family(stats)
    make_ninegrid()
    make_hero_cards(stats)
    make_anon(stats)
    make_icons()
    make_delivery(stats, qc)


if __name__ == "__main__":
    main()
