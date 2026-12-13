# -*- coding: utf-8 -*-
"""hill_check.py —— 直接读 GLB 二进制做体检（不依赖 Blender，可单独跑）

口径（一条都不放宽）：
    面数     = 所有 primitive 的三角数（索引数 / 3）
    包围盒   = POSITION 变换到 **Blender 坐标** 后的 X × Y × Z（米）
    min_z    = 同一套坐标下的最低点：崖 / 石 = -0.300，其余 = 0.000
    Scale    = 根节点缩放，必须 (1, 1, 1)
    材质槽   = 实际引用到的 material 名，必须只有 `主体`
    骨骼数   = skin.joints 总数，必须 0；animations 必须 0
    Flat     = 每个三角的 3 个顶点法线都等于面法线（dot > 0.995）
    颜色     = 按 UV 落到图集哪一格 → 取该格 sRGB → 按三角形面积加权，
               分别统计 覆草 / 树冠 / 岩壁 三族的明度 L（sRGB Rec.709，与
               gen_albedo.py 的 L_mean 同一条式子）与饱和度 S

用法：
    python hill_check.py 装饰品/丘陵                    # 扫目录里 8 个 glb
    python hill_check.py a.glb b.glb                  # 指定文件
"""
import json
import math
import os
import struct
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hill_palette import (BARRACKS_STONE, CROWN_SET, CROWN_V, GRASS_L,  # noqa: E402
                          GRASS_S, GRASS_SET, MOSS_SET, PALETTE, ROCK_SET,
                          hex_rgb, hsv, luma)

SLOTS = ("主体",)


# ---------------------------------------------------------------- GLB 读

def parse_glb(path):
    with open(path, "rb") as f:
        data = f.read()
    magic, _ver, total = struct.unpack_from("<III", data, 0)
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
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
    fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[
        acc["componentType"]]
    size = struct.calcsize(fmt)
    bv = js["bufferViews"][acc["bufferView"]]
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or (size * ncomp)
    return [struct.unpack_from("<" + fmt * ncomp, bin_, base + i * stride)
            for i in range(n)]


def _mat_mul(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)]
            for r in range(4)]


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
    used_mats, node_names = [], []
    has_uv = has_norm = True
    tri_total = tri_flat = 0
    area = {}          # 族 → 面积
    tone_area = {}     # 角色 → 面积

    for node in nodes:
        if "mesh" in node:
            node_names.append(node.get("name", ""))

    def walk(ni, parent):
        nonlocal tri, has_uv, has_norm, tri_total, tri_flat
        node = nodes[ni]
        world = _mat_mul(parent, _node_matrix(node))
        if "mesh" in node:
            for prim in meshes[node["mesh"]].get("primitives", []):
                attrs = prim.get("attributes", {})
                if "indices" in prim:
                    idx = [v[0] for v in read_accessor(js, bin_, prim["indices"])]
                    tri += len(idx) // 3
                else:
                    idx = None
                    tri += js["accessors"][attrs["POSITION"]]["count"] // 3
                if prim.get("material") is not None:
                    nm = mats[prim["material"]].get("name", "?")
                    if nm not in used_mats:
                        used_mats.append(nm)
                has_uv = has_uv and ("TEXCOORD_0" in attrs)
                has_norm = has_norm and ("NORMAL" in attrs)
                pos = read_accessor(js, bin_, attrs["POSITION"])
                uvs = read_accessor(js, bin_, attrs["TEXCOORD_0"]) if has_uv else None
                nrm = read_accessor(js, bin_, attrs["NORMAL"]) if has_norm else None
                for p in pos:
                    w = _apply(world, p)
                    b = (w[0], -w[2], w[1])      # glTF Y-up → Blender Z-up
                    for i in range(3):
                        lo[i] = min(lo[i], b[i])
                        hi[i] = max(hi[i], b[i])
                if idx is None:
                    idx = list(range(len(pos)))
                for t in range(0, len(idx), 3):
                    i0, i1, i2 = idx[t], idx[t + 1], idx[t + 2]
                    a = [pos[i0], pos[i1], pos[i2]]
                    b = [_apply(world, a[k]) for k in range(3)]
                    b = [(p[0], -p[2], p[1]) for p in b]
                    e1 = [b[1][k] - b[0][k] for k in range(3)]
                    e2 = [b[2][k] - b[0][k] for k in range(3)]
                    cr = [e1[1] * e2[2] - e1[2] * e2[1],
                          e1[2] * e2[0] - e1[0] * e2[2],
                          e1[0] * e2[1] - e1[1] * e2[0]]
                    A = 0.5 * math.sqrt(sum(v * v for v in cr))
                    if A < 1e-9:
                        continue
                    tri_total += 1
                    fn = [v / (2 * A) for v in cr]
                    if nrm is not None:
                        ok = True
                        for k in (i0, i1, i2):
                            nv = nrm[k]
                            nv = (nv[0], -nv[2], nv[1])
                            L = math.sqrt(sum(v * v for v in nv)) or 1.0
                            d = sum(fn[j] * nv[j] / L for j in range(3))
                            if d < 0.995:
                                ok = False
                                break
                        if ok:
                            tri_flat += 1
                    if uvs is not None:
                        u = (uvs[i0][0] + uvs[i1][0] + uvs[i2][0]) / 3.0
                        v = (uvs[i0][1] + uvs[i1][1] + uvs[i2][1]) / 3.0
                        cell = (max(0, min(7, int(u * 8))),
                                max(0, min(7, int(v * 8))))
                        role = CELL_ROLE.get(cell)
                        if role:
                            tone_area[role] = tone_area.get(role, 0.0) + A
                            fam = ("草" if role in GRASS_SET else
                                   "苔" if role in MOSS_SET else
                                   "冠" if role in CROWN_SET else
                                   "岩" if role in ROCK_SET else "其它")
                            area[fam] = area.get(fam, 0.0) + A
        for c in node.get("children", []):
            walk(c, world)

    roots = js["scenes"][js.get("scene", 0)]["nodes"]
    ident = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    for r in roots:
        walk(r, ident)

    return {
        "file": os.path.basename(path),
        "path": path.replace("\\", "/"),
        "tri": tri,
        "bbox": [round(hi[i] - lo[i], 4) for i in range(3)],
        "min_z": round(lo[2], 5),
        "max_z": round(hi[2], 4),
        "min_xy": [round(lo[0], 4), round(lo[1], 4)],
        "scale": [tuple(round(v, 6) for v in nodes[r].get("scale", [1, 1, 1]))
                  for r in roots],
        "materials": used_mats,
        "joints": sum(len(s.get("joints", [])) for s in js.get("skins", [])),
        "skins": len(js.get("skins", [])),
        "animations": len(js.get("animations", [])),
        "nodes": node_names,
        "roots": len(roots),
        "uv": has_uv,
        "normals": has_norm,
        "flat": round(tri_flat / tri_total, 4) if tri_total else 0.0,
        "bytes": os.path.getsize(path),
        "tone_area": {k: round(v, 2) for k, v in sorted(tone_area.items())},
    }


CELL_ROLE = {}
for _i, (_n, _hx, _d) in enumerate(PALETTE):
    CELL_ROLE[(_i % 8, 7 - _i // 8)] = _n


SPEC = {
    "hills_cliff_large": dict(cap=1600, x=(14.0, 18.0), y=(8.0, 11.0), z=(6.0, 8.0),
                              min_z=-0.30,
                              note="主山谷背景墙：3 层退台 + 厚草皮挑檐"),
    "hills_cliff_medium": dict(cap=1000, x=(8.0, 10.0), y=(6.0, 8.0), z=(3.5, 5.0),
                               min_z=-0.30, note="侧翼山坡 / 收口"),
    "hills_rock_cluster_a": dict(cap=400, z=(1.5, 2.5), min_z=-0.30,
                                 note="3 块高耸硬切多面体巨石"),
    "hills_rock_cluster_b": dict(cap=400, z=(1.0, 1.6), min_z=-0.30,
                                 note="扁平层叠硬切岩台"),
    "hills_tree_pine_a": dict(cap=500, z=(4.5, 6.0), min_z=0.0,
                              note="3 层错落切面块状树冠"),
    "hills_tree_broadleaf_b": dict(cap=500, z=(4.0, 5.2), min_z=0.0,
                                   note="微弯树干 + 多面体圆冠"),
    "hills_bush_low": dict(cap=250, z=(0.0, 0.8), min_z=0.0,
                           note="高度死锁 ≤ 0.8 m"),
    "hills_ruin_milestone": dict(cap=450, z=(1.8, 3.2), min_z=0.0,
                                 note="断碑 + 歪斜岔路牌"),
}


def check_one(r):
    errs = []
    key = os.path.splitext(r["file"])[0]
    sp = SPEC.get(key)
    if sp is None:
        return ["未登记的资产"]
    if r["tri"] > sp["cap"]:
        errs.append("面数 %d > %d" % (r["tri"], sp["cap"]))
    for axis, k in (("X宽", 0), ("Y深", 1), ("Z高", 2)):
        rng = sp.get({0: "x", 1: "y", 2: "z"}[k])
        if rng and not (rng[0] - 1e-6 <= r["bbox"][k] <= rng[1] + 1e-6):
            errs.append("%s %.3f 越界 %.1f~%.1f" % (axis, r["bbox"][k], rng[0], rng[1]))
    if abs(r["min_z"] - sp["min_z"]) > 5e-3:
        errs.append("min_z=%.4f 应 %.2f" % (r["min_z"], sp["min_z"]))
    for s in r["scale"]:
        if s != (1.0, 1.0, 1.0):
            errs.append("scale=%s" % (s,))
    if r["materials"] != ["主体"]:
        errs.append("材质槽=%s" % r["materials"])
    if r["joints"] or r["skins"]:
        errs.append("有骨骼 %d" % r["joints"])
    if r["animations"]:
        errs.append("有动画 %d" % r["animations"])
    if not r["normals"]:
        errs.append("无 NORMAL")
    if not r["uv"]:
        errs.append("无 TEXCOORD_0")
    if r["flat"] < 0.9999:
        errs.append("非 Flat %.4f" % r["flat"])
    if r["roots"] != 1:
        errs.append("根节点 %d 个" % r["roots"])
    return errs


def color_audit(paths):
    """三族面积加权色彩：覆草 / 树冠 / 岩壁，逐件 + 汇总。

    明度按 **sRGB Rec.709 加权 L** 判（与 `gen_albedo.py` 的 L_mean 同一条式子），
    不再用 HSB 明度 V 顶替 —— 覆草这一族现在是"和地表贴图同色"，
    两条口径必须一模一样，不然贴图和模型各测各的，同步就白同步了。
    """
    rows = []
    for p in paths:
        m = measure(p)
        ta = m["tone_area"]
        ta = {k: v for k, v in ta.items() if v > 1e-6}
        if not ta:
            continue

        def agg(names):
            a = sum(ta.get(n, 0.0) for n in names)
            if a <= 0:
                return None
            s = sum(PALETTE_HSV[n][1] * ta.get(n, 0.0) for n in names) / a
            L = sum(PALETTE_LUMA[n] * ta.get(n, 0.0) for n in names) / a
            v = sum(PALETTE_HSV[n][2] * ta.get(n, 0.0) for n in names) / a
            return (round(s, 4), round(L, 4), round(v, 4), round(a, 2))

        rows.append({"file": m["file"],
                     "覆草": agg(GRASS_SET), "苔带": agg(MOSS_SET),
                     "树冠": agg(CROWN_SET), "岩壁": agg(ROCK_SET)})
    grass = [r["覆草"] for r in rows if r["覆草"]]
    crown = [r["树冠"] for r in rows if r["树冠"]]
    rock = [r["岩壁"] for r in rows if r["岩壁"]]
    stone_mid = hsv(BARRACKS_STONE[0])[2]
    stone_dark = hsv(BARRACKS_STONE[1])[2]

    def wmean(vals, k):
        tot = sum(v[3] for v in vals)
        return sum(v[k] * v[3] for v in vals) / tot if tot else None

    out = {
        "口径": "按 UV 落格 → 取格色 sRGB → 按三角形面积加权；"
                "明度取 sRGB Rec.709 加权 L（#6D7C50 的 L=0.4613）",
        "覆草": {
            "L": round(wmean(grass, 1), 4) if grass else None,
            "S": round(wmean(grass, 0), 4) if grass else None,
            "V_ref": round(wmean(grass, 2), 4) if grass else None,
            "面积_m2": round(sum(v[3] for v in grass), 2),
            "目标": "L %.2f~%.2f / S %.2f~%.2f" % (GRASS_L[0], GRASS_L[1],
                                                 GRASS_S[0], GRASS_S[1]),
        },
        "树冠": {
            "L": round(wmean(crown, 1), 4) if crown else None,
            "S": round(wmean(crown, 0), 4) if crown else None,
            "V": round(wmean(crown, 2), 4) if crown else None,
            "面积_m2": round(sum(v[3] for v in crown), 2),
            "目标": "V %.2f~%.2f" % CROWN_V,
        },
        "岩壁": {
            "L": round(wmean(rock, 1), 4) if rock else None,
            "S": round(wmean(rock, 0), 4) if rock else None,
            "V": round(wmean(rock, 2), 4) if rock else None,
            "面积_m2": round(sum(v[3] for v in rock), 2),
            "兵营 stone_mid V": stone_mid,
            "兵营 stone_dark V": stone_dark,
        },
        "逐件": rows,
    }
    out["覆草"]["判定"] = (
        "PASS" if out["覆草"]["L"] is not None
        and GRASS_L[0] <= out["覆草"]["L"] <= GRASS_L[1]
        and GRASS_S[0] <= out["覆草"]["S"] <= GRASS_S[1] else "FAIL")
    out["树冠"]["判定"] = (
        "PASS" if out["树冠"]["V"] is not None
        and CROWN_V[0] <= out["树冠"]["V"] <= CROWN_V[1] else "FAIL")
    rv = out["岩壁"]["V"]
    out["岩壁"]["判定"] = (
        "PASS" if rv is not None and stone_dark < rv < stone_mid
        and rv <= stone_mid * 0.90 else "FAIL")
    return out


PALETTE_HSV = {n: hsv(hx) for n, hx, _d in PALETTE}
PALETTE_LUMA = {n: luma(hx) for n, hx, _d in PALETTE}


def run(paths, outdir=None):
    order = {k: i for i, k in enumerate(SPEC)}
    paths = sorted(paths, key=lambda p: order.get(
        os.path.splitext(os.path.basename(p))[0], 99))
    rows = []
    for p in paths:
        r = measure(p)
        r["cap"] = SPEC.get(os.path.splitext(r["file"])[0], {}).get("cap", 0)
        r["errors"] = check_one(r)
        r["note"] = SPEC.get(os.path.splitext(r["file"])[0], {}).get("note", "")
        rows.append(r)
    audit = color_audit(paths)
    if outdir:
        with open(os.path.join(outdir, "自检表.json"), "w", encoding="utf-8") as f:
            json.dump({"口径": "直接解 GLB 二进制；坐标已换算回 Blender（X, Y, Z）",
                       "色彩": audit, "assets": rows}, f, ensure_ascii=False, indent=2)
        lines = ["文件,面数,上限,X宽(m),Y深(m),Z高(m),min_z,Scale,材质槽,骨骼数,动画数,Flat,判定"]
        for r in rows:
            lines.append("%s,%d,%d,%.3f,%.3f,%.3f,%.4f,%s,%s,%d,%d,%.4f,%s" % (
                r["file"], r["tri"], r["cap"], r["bbox"][0], r["bbox"][1],
                r["bbox"][2], r["min_z"],
                "/".join("%g" % v for v in r["scale"][0]) if r["scale"] else "1/1/1",
                "|".join(r["materials"]), r["joints"], r["animations"], r["flat"],
                "PASS" if not r["errors"] else "FAIL:" + "；".join(r["errors"])))
        lines.append("# 覆草 L=%.4f S=%.4f（目标 L %.2f~%.2f / S %.2f~%.2f）→ %s" % (
            audit["覆草"]["L"], audit["覆草"]["S"], GRASS_L[0], GRASS_L[1],
            GRASS_S[0], GRASS_S[1], audit["覆草"]["判定"]))
        lines.append("# 树冠 V=%.4f（目标 %.2f~%.2f）→ %s" % (
            audit["树冠"]["V"], CROWN_V[0], CROWN_V[1], audit["树冠"]["判定"]))
        lines.append("# 岩壁 V=%.4f（兵营 stone_mid %.3f / stone_dark %.3f）→ %s" % (
            audit["岩壁"]["V"], audit["岩壁"]["兵营 stone_mid V"],
            audit["岩壁"]["兵营 stone_dark V"], audit["岩壁"]["判定"]))
        with open(os.path.join(outdir, "自检表.csv"), "w", encoding="utf-8-sig") as f:
            f.write("\n".join(lines) + "\n")
    return rows, audit


def table(rows, audit=None):
    out = ["%-26s %6s %5s  %-20s %8s %-6s %-8s %-4s %5s %s" % (
        "文件", "面数", "上限", "包围盒 X×Y×Z (m)", "min_z", "Scale", "材质槽",
        "骨", "Flat", "判定")]
    for r in rows:
        out.append("%-26s %6d %5d  %-20s %8.4f %-6s %-8s %4d %5.2f %s" % (
            r["file"], r["tri"], r["cap"],
            "%.2f×%.2f×%.2f" % tuple(r["bbox"]), r["min_z"],
            "1,1,1" if r["scale"] and r["scale"][0] == (1.0, 1.0, 1.0) else "见json",
            ",".join(r["materials"]), r["joints"], r["flat"],
            "PASS" if not r["errors"] else "FAIL " + "；".join(r["errors"])))
    if audit:
        out.append("覆草 L=%.4f S=%.4f → %s   |   树冠 V=%.4f → %s   |   岩壁 V=%.4f → %s"
                   % (audit["覆草"]["L"], audit["覆草"]["S"], audit["覆草"]["判定"],
                      audit["树冠"]["V"], audit["树冠"]["判定"],
                      audit["岩壁"]["V"], audit["岩壁"]["判定"]))
    return "\n".join(out)


if __name__ == "__main__":
    import tempfile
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
    rs, au = run(files, tempfile.gettempdir())
    print(table(rs, au))
    print("\nFAIL:", sum(1 for r in rs if r["errors"]), "/", len(rs))
