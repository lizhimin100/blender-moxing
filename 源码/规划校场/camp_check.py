# -*- coding: utf-8 -*-
"""camp_check.py —— 直接读 GLB 二进制做体检（不依赖 Blender，可单独跑）

口径（一条都不放宽）：
    面数     = 所有 primitive 的三角数（索引数 / 3）
    包围盒   = 把 POSITION 变换到**Blender 坐标**后的 X × Y × Z（米）
    min_z    = 同一套坐标下的最低点，必须 = 0
    Scale    = 根节点的缩放，必须 (1, 1, 1)
    材质槽   = 实际引用到的 material 名，必须 ⊆ {主体, team, team_trim, 自发光}
    骨骼数   = skin.joints 总数，必须 0；同时 animations 必须 0

用法：
    python camp_check.py 装饰品/夯土棋盘             # 扫目录里 8 个 glb
    python camp_check.py a.glb b.glb                  # 指定文件
"""
import json
import os
import struct
import sys
import tempfile

SLOTS = ("主体", "team", "team_trim", "自发光")


# ---------------------------------------------------------------- GLB 读

def parse_glb(path):
    with open(path, "rb") as f:
        data = f.read()
    magic, ver, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError("not a glb: %s" % path)
    off = 12
    js, bin_ = None, b""
    while off < total:
        clen, ctype = struct.unpack_from("<II", data, off)
        chunk = data[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_ = chunk
        off += 8 + clen + ((4 - clen % 4) % 4 if clen % 4 else 0)
    return js, bin_


def read_accessor(js, bin_, idx):
    acc = js["accessors"][idx]
    n = acc["count"]
    ctype = acc["componentType"]
    typ = acc["type"]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[typ]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[ctype]
    size = struct.calcsize(fmt)
    bv = js["bufferViews"][acc["bufferView"]]
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or (size * ncomp)
    out = []
    for i in range(n):
        o = base + i * stride
        out.append(struct.unpack_from("<" + fmt * ncomp, bin_, o))
    return out


def _mat_mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _node_matrix(node):
    if "matrix" in node:
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = node.get("translation", [0, 0, 0])
    r = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    x, y, z, w = r
    rot = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    m = [[0.0] * 4 for _ in range(4)]
    for i in range(3):
        for j in range(3):
            m[i][j] = rot[i][j] * s[j]
    m[0][3], m[1][3], m[2][3] = t[0], t[1], t[2]
    m[3][3] = 1.0
    return m


def _apply(m, p):
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2] + m[0][3],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2] + m[1][3],
            m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2] + m[2][3])


# ---------------------------------------------------------------- 体检

def measure(path):
    js, bin_ = parse_glb(path)
    nodes = js.get("nodes", [])
    meshes = js.get("meshes", [])
    mats = js.get("materials", [])
    tri = 0
    lo = [1e9, 1e9, 1e9]
    hi = [-1e9, -1e9, -1e9]
    used_mats = []
    has_uv = True
    has_norm = True

    def walk(ni, parent):
        nonlocal tri, has_uv, has_norm
        node = nodes[ni]
        world = _mat_mul(parent, _node_matrix(node))
        if "mesh" in node:
            for prim in meshes[node["mesh"]].get("primitives", []):
                attrs = prim.get("attributes", {})
                if "indices" in prim:
                    tri += js["accessors"][prim["indices"]]["count"] // 3
                else:
                    tri += js["accessors"][attrs["POSITION"]]["count"] // 3
                if "material" in prim and prim["material"] is not None:
                    nm = mats[prim["material"]].get("name", "?")
                    if nm not in used_mats:
                        used_mats.append(nm)
                has_uv = has_uv and ("TEXCOORD_0" in attrs)
                has_norm = has_norm and ("NORMAL" in attrs)
                for p in read_accessor(js, bin_, attrs["POSITION"]):
                    w = _apply(world, p)
                    # glTF Y-up → Blender Z-up： (x, y, z)_gltf = (x, -z, y)_blender
                    b = (w[0], -w[2], w[1])
                    for i in range(3):
                        lo[i] = min(lo[i], b[i])
                        hi[i] = max(hi[i], b[i])
        for c in node.get("children", []):
            walk(c, world)

    roots = js["scenes"][js.get("scene", 0)]["nodes"]
    ident = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    for r in roots:
        walk(r, ident)

    joints = sum(len(s.get("joints", [])) for s in js.get("skins", []))
    root_scale = []
    for r in roots:
        s = nodes[r].get("scale", [1, 1, 1])
        root_scale.append(tuple(round(v, 6) for v in s))
    node_names = [n.get("name", "") for n in nodes]

    return {
        "file": os.path.basename(path),
        "path": path.replace("\\", "/"),
        "tri": tri,
        "bbox": [round(hi[i] - lo[i], 4) for i in range(3)],
        "min_z": round(lo[2], 5),
        "max_z": round(hi[2], 4),
        "min_xy": [round(lo[0], 4), round(lo[1], 4)],
        "scale": root_scale,
        "materials": used_mats,
        "joints": joints,
        "skins": len(js.get("skins", [])),
        "animations": len(js.get("animations", [])),
        "nodes": node_names,
        "uv": has_uv,
        "normals": has_norm,
        "bytes": os.path.getsize(path),
    }


CAPS = {
    "camp_watchtower": 1800,
    "camp_faction_banner": 450,
    "camp_training_dummy": 600,
    "camp_armor_rack": 800,
    "camp_campfire": 500,
    "camp_supplies_cluster": 600,
    "camp_wooden_fence": 300,
    "camp_low_edge_props": 400,
}

NOTES = {
    "camp_watchtower": "总高 14.10 = 兵营 11.75 × 1.20",
    "camp_faction_banner": "旗布独立子节点 BannerCloth",
    "camp_training_dummy": "",
    "camp_armor_rack": "",
    "camp_campfire": "自发光 emission_strength 3.0",
    "camp_supplies_cluster": "四面完整，可 360° 复用",
    "camp_wooden_fence": "X 3.50 m 模数顺接",
    "camp_low_edge_props": "最高点 ≤ 0.6 m",
}


def check_one(r):
    errs = []
    key = os.path.splitext(r["file"])[0]
    cap = CAPS.get(key)
    if cap and r["tri"] > cap:
        errs.append("面数 %d > %d" % (r["tri"], cap))
    if abs(r["min_z"]) > 1e-4:
        errs.append("min_z=%.5f" % r["min_z"])
    for s in r["scale"]:
        if s != (1.0, 1.0, 1.0):
            errs.append("scale=%s" % (s,))
    bad = [m for m in r["materials"] if m not in SLOTS]
    if bad:
        errs.append("非法槽 %s" % bad)
    if r["joints"] or r["skins"]:
        errs.append("有骨骼 %d" % r["joints"])
    if r["animations"]:
        errs.append("有动画 %d" % r["animations"])
    if not r["normals"]:
        errs.append("无 NORMAL")
    if key == "camp_low_edge_props" and r["bbox"][2] > 0.6 + 1e-6:
        errs.append("高度 %.3f > 0.6" % r["bbox"][2])
    if key == "camp_wooden_fence" and abs(r["bbox"][0] - 3.5) > 0.02:
        errs.append("X 宽 %.3f ≠ 3.5" % r["bbox"][0])
    if key == "camp_faction_banner" and "BannerCloth" not in r["nodes"]:
        errs.append("缺 BannerCloth 节点")
    return errs


def details(path):
    """补充体检：BannerCloth 父子关系 / 自发光强度 / 平面着色比例。"""
    js, bin_ = parse_glb(path)
    nodes = js.get("nodes", [])
    parent = None
    for i, n in enumerate(nodes):
        if n.get("mesh") is None:
            continue
        for c in n.get("children", []):
            if nodes[c].get("name") == "BannerCloth":
                parent = n.get("name", "?")
                break
    emit = None
    for m in js.get("materials", []):
        if m.get("name") == "自发光":
            emit = m.get("extensions", {}).get(
                "KHR_materials_emissive_strength", {}).get("emissiveStrength")
    flat = total = 0
    for mesh in js.get("meshes", []):
        for prim in mesh.get("primitives", []):
            at = prim.get("attributes", {})
            if "indices" not in prim or "NORMAL" not in at:
                continue
            pos = read_accessor(js, bin_, at["POSITION"])
            nrm = read_accessor(js, bin_, at["NORMAL"])
            idx = [v[0] for v in read_accessor(js, bin_, prim["indices"])]
            for t in range(0, len(idx), 3):
                a, b, c = pos[idx[t]], pos[idx[t + 1]], pos[idx[t + 2]]
                u = [b[k] - a[k] for k in range(3)]
                v = [c[k] - a[k] for k in range(3)]
                n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                     u[0] * v[1] - u[1] * v[0]]
                L = sum(k * k for k in n) ** 0.5 or 1.0
                n = [k / L for k in n]
                total += 1
                if all(sum(n[k] * nrm[i][k] for k in range(3)) > 0.999
                       for i in (idx[t], idx[t + 1], idx[t + 2])):
                    flat += 1
    return {"banner_parent": parent, "emissive_strength": emit,
            "flat": flat, "tri": total}


def _hsv_s(hexstr):
    h = hexstr.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    mx, mn = max(rgb), min(rgb)
    return 0.0 if mx <= 0 else (mx - mn) / mx


def _tri_area(a, b, c):
    import math
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    cx = u[1] * v[2] - u[2] * v[1]
    cy = u[2] * v[0] - u[0] * v[2]
    cz = u[0] * v[1] - u[1] * v[0]
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def saturation(paths, palette, unit_s=0.4094):
    """按面积加权实测 主体 的 HSV 饱和度。

    口径：每个三角形的 UV 落在图集哪一格 → 取那格的颜色 → 按三角形面积加权。
    对着 `方块人_联盟步兵.glb` 主体贴图的 texel 均值 0.4094 比，
    需求要求低 15%~25%（即 0.307~0.348）。
    """
    cells = {}
    for i, (_, hx) in enumerate(palette):
        # glTF 的 V 自上而下：v_gltf = 1 - v_blender，行号要翻一次
        cells[(i % 8, 7 - i // 8)] = hx
    acc = {}
    total = 0.0
    for p in paths:
        js, bin_ = parse_glb(p)
        mats = js.get("materials", [])
        mi = [i for i, m in enumerate(mats) if m.get("name") == "主体"]
        if not mi:
            continue
        for mesh in js.get("meshes", []):
            for prim in mesh.get("primitives", []):
                if prim.get("material") != mi[0]:
                    continue
                attrs = prim["attributes"]
                pos = read_accessor(js, bin_, attrs["POSITION"])
                uvs = read_accessor(js, bin_, attrs["TEXCOORD_0"])
                idx = [v[0] for v in read_accessor(js, bin_, prim["indices"])]
                for t in range(0, len(idx), 3):
                    i0, i1, i2 = idx[t], idx[t + 1], idx[t + 2]
                    a = _tri_area(pos[i0], pos[i1], pos[i2])
                    u = (uvs[i0][0] + uvs[i1][0] + uvs[i2][0]) / 3.0
                    v = (uvs[i0][1] + uvs[i1][1] + uvs[i2][1]) / 3.0
                    hx = cells.get((min(7, int(u * 8)), min(7, int(v * 8))))
                    if hx:
                        acc[hx] = acc.get(hx, 0.0) + a
                        total += a
    if not total:
        return None
    mean = sum(_hsv_s(h) * a for h, a in acc.items()) / total
    return {
        "口径": "主体面按三角形面积加权，HSV 的 S",
        "主体S": round(mean, 4),
        "作战单位S": unit_s,
        "相对单位": "%+.1f%%" % ((mean / unit_s - 1) * 100),
        "目标区间": "-15% ~ -25%",
        "判定": "PASS" if 0.75 <= mean / unit_s <= 0.85 else "FAIL",
        "主体面积_m2": round(total, 1),
    }


def run(paths, outdir=None, palette=None):
    rows = []
    for p in paths:
        r = measure(p)
        r["cap"] = CAPS.get(os.path.splitext(r["file"])[0], 0)
        r["errors"] = check_one(r)
        r["note"] = NOTES.get(os.path.splitext(r["file"])[0], "")
        rows.append(r)
    sat = saturation(paths, palette) if palette else None
    if outdir:
        with open(os.path.join(outdir, "自检表.json"), "w", encoding="utf-8") as f:
            json.dump({"口径": "直接解 GLB 二进制；坐标已换算回 Blender（X, Y, Z）",
                       "色彩": sat, "assets": rows}, f, ensure_ascii=False, indent=2)
        lines = ["文件,面数,上限,X宽(m),Y深(m),Z高(m),min_z,Scale,材质槽,骨骼数,动画数,判定"]
        for r in rows:
            lines.append("%s,%d,%d,%.3f,%.3f,%.3f,%.4f,%s,%s,%d,%d,%s" % (
                r["file"], r["tri"], r["cap"], r["bbox"][0], r["bbox"][1], r["bbox"][2],
                r["min_z"], "/".join("%g" % v for v in r["scale"][0]) if r["scale"] else "1/1/1",
                "|".join(r["materials"]), r["joints"], r["animations"],
                "PASS" if not r["errors"] else "FAIL:" + "；".join(r["errors"])))
        if sat:
            lines.append("# 主体饱和度（面积加权）= %.4f，作战单位 %.4f，相对 %s（目标 %s）→ %s"
                         % (sat["主体S"], sat["作战单位S"], sat["相对单位"],
                            sat["目标区间"], sat["判定"]))
        with open(os.path.join(outdir, "自检表.csv"), "w", encoding="utf-8-sig") as f:
            f.write("\n".join(lines) + "\n")
    return rows, sat


def table(rows):
    out = []
    out.append("%-22s %5s %5s %-19s %7s %-5s %-20s %2s %s" % (
        "文件", "面数", "上限", "包围盒 X×Y×Z (m)", "min_z", "Scale", "材质槽", "骨", "判定"))
    for r in rows:
        out.append("%-22s %5d %5d %-19s %7.4f %-5s %-20s %2d %s" % (
            r["file"], r["tri"], r["cap"],
            "%.2f×%.2f×%.2f" % tuple(r["bbox"]), r["min_z"],
            "1/1/1" if r["scale"] and r["scale"][0] == (1.0, 1.0, 1.0) else "见json",
            ",".join(r["materials"]), r["joints"],
            "PASS" if not r["errors"] else "FAIL " + "；".join(r["errors"])))
    return "\n".join(out)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        args = [os.path.dirname(os.path.abspath(__file__))]
    files = []
    for a in args:
        if os.path.isdir(a):
            files += [os.path.join(a, f) for f in sorted(os.listdir(a))
                      if f.endswith(".glb")]
        else:
            files.append(a)
    # 自检表永久红线：只出到 %TEMP%，绝不落进资产仓
    rs, _ = run(files, tempfile.gettempdir())
    print(table(rs))
    print("\nFAIL:", sum(1 for r in rs if r["errors"]), "/", len(rs))
