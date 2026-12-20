# -*- coding: utf-8 -*-
"""wi_qc_validator.py —— 建模资产「硬门禁」体检 + 4 格对照表（v4 / ART_03 实测真值口径）。

六道门，**默认与 `--strict` 都是硬门禁**（v3 起不再有"默认只报建议"的宽松档）：

  1. TRI_BUDGET          三角面上限（剔掉导入器塞的探针网格再数）
                         ★ ART_03：建筑（building / building_new）**不设三角面上限**，
                         只记录实测面数（informational），永不因面数 FAIL/WARN。
  2. ORIGIN_GROUND       脚底落在原点：min_z 卡死 + 水平「脚底中心」卡死
  3. SCALE_CLEAN         网格/骨架的 scale 必须都是 1（导出时没烘过变换；含显式负缩放检查）
  4. MATERIAL_CONTRACT   材质槽必须是工程真值（主体/team/team_trim/自发光），
                         且队伍色面积占比落在 [5%, 22%]
  5. RIG_AND_SKIN        单骨骼刚性蒙皮（每顶点 1 根骨、权重 1.0）+ 骨骼数对得上
  6. NO_FLOATING_ISLANDS 没有相机/灯/孤立碎块（按 5cm 体素连通性判定）

建筑追加门禁（ART_03）
------------------------------------------------------------
  · NORMAL_ATTRIBUTE（仅建筑）：直接解析 GLB 二进制，要求**每个** primitive 都导出
    NORMAL，且 NORMAL accessor 与 POSITION 同 count、VEC3、FLOAT、有限且近似单位长度；
    并回读验证平面着色的角法线与面法线一致（默认 ≤ 5°）。
  · STYLE_CLEAN（建筑增强）：0 SUBSURF 修改器 + 全平面着色；并解析
    `scenes[0].extras.wi_art03_policy`（JSON 字符串），要求
    `subdivision_used == false`、`subdivision_level == 0`、`normals_exported == true`。
    `--kind building_new` 必须带该策略（缺失即 FAIL）；旧 `building` 无策略时跳过
    （advisory），但策略存在且声明的细分违规则照样 FAIL。

用法
------------------------------------------------------------
  blender -b --factory-startup --python Tools/建模/wi_qc_validator.py -- \
      --glb "Content/art/模型/方块人/方块人_联盟步兵.glb" --kind unit \
      --out_qc _qa/qc/步兵_1600x480.png --report_json _qa/qc/步兵.json

  加 `--soft_budget`：**只**给 tower 的三角面开存量资产宽限（报 WARN 不判死）；
  建筑不再需要此开关（建筑面数恒为 informational PASS）。
  加 `--strict`     ：把剩余的"建议项"（队伍色舒适区、骨骼命名约定）升级成硬门禁。
  加 `--ref <glb>`  ：换掉第 4 格的对照基准（默认单位=联盟步兵，建筑=兵营）。
  加 `--no_sheet`   ：只跑门禁、不渲 4 格对照表（反向验证/批量体检时用）。
  加 `--inject k=v` ：**测试注入**：把量到的 min_z / center_x / center_y / team_area /
                      tris 换成给定值再过门禁 —— 用来反着验"门禁真的会 FAIL"。
  加 `--self_test`  ：纯函数自检（不加载任何 GLB），把阈值两头的正反例各跑一遍。

阈值口径（v4）
------------------------------------------------------------
三角面：unit/gnoll ≤ 3800 · slime ≤ 1500 · cavalry ≤ 4500 · tower ≤ 4500 ·
       building / building_new = 无上限（仅记录实测面数，metrics.budget=null）。
落地：单兵族 min_z ∈ [-0.02, +0.02]、脚底中心 max(|x|,|y|) ≤ 0.25m；
      塔/建筑 min_z ∈ [-0.06, +0.01]（齐平 0.000 与埋 5cm 裙边都算过，飘起 >1cm 判死）。
队伍色：硬区间 [5%, 22%]；落在 [10%, 18%] 之外只印一行提示（史莱姆豁免）。
        实测 步兵 16.9% / 兵营 5.1%；单兵族脚底中心实测 步兵 +0.151m，故按 0.25m 卡。

为什么三角面要"剔探针再数"
------------------------------------------------------------
`import_scene.gltf` 在某些环境会额外塞一个 80 面 `Icosphere`（半径 1m，落在原点），
它既没有材质也没有顶点组 —— 按这个特征剔掉，否则包围盒会被撑成 2m³，
脚底中心、min_z、面数三项全错（这坑第一版踩过，步兵被判 min_z=-1.0）。

退出码
------------------------------------------------------------
  0 = 全部 PASS / WARN        1 = 有 FAIL        2 = 参数或文件错误
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import time
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wi_studio as ws  # noqa: E402  （共用渲染/合成/机位，避免两份实现）

# ------------------------------------------------------------------ 规格表

SPEC_ID = "WI_ART04_BUILDING_QC_V5"

#: 建筑类 kind：不设三角面上限（仅在 TRI_BUDGET 里记录实测值）
BUILDING_KINDS = ("building", "building_new")

#: 种类 → 三角面**硬上限**（v3 实测：步兵 3356 / 兵营 17440）。
#: ★ ART_03：building 不设上限（None = informational），不再有 4500 的拒绝阈值。
BUDGETS = {
    "unit": 3800,
    "gnoll": 3800,
    "slime": 1500,
    "cavalry": 4500,
    "tower": 4500,
    "building": None,
}

#: 存量资产面数宽限只对 tower 生效（建筑恒为 informational，不再需要 --soft_budget）
BUDGET_SOFT_KINDS = ("tower",)

#: ART_03 工艺策略：GLB `scenes[0].extras.wi_art03_policy`（JSON 字符串）
POLICY_SCENE_KEY = "wi_art03_policy"

#: NORMAL 长度容差（unit-ish）与回读平面角法线对 face normal 的最大允许夹角
NORMAL_LEN_BAND = (0.95, 1.05)
CORNER_NORMAL_MAX_DEG = 5.0

BONES = {"unit": (25, 25), "gnoll": (26, 27), "cavalry": (41, 41),
         "slime": (3, 3), "tower": (0, 0), "building": (0, 0)}

#: 工程真值材质槽（严格子集：多一个都判死，v3 取消 M_ 前缀宽限）
SLOTS_KNOWN = ("主体", "team", "team_trim", "自发光")
SLOTS_REQUIRE_TEAM = ("team",)             # team 槽必须存在的种类除外：史莱姆

#: ★ Batch 2.3：史莱姆的三槽（没有 team —— 史莱姆不吃阵营色，
#: 队伍色面积门禁对 slime 整类豁免，见 TEAM_AREA_EXEMPT）
SLIME_SLOTS = ("主体", "主体_透明", "自发光")
SLIME_BONE_NAMES = ("root", "body_squash", "core_float")
SLIME_ANIM_NAMES = ("idle", "walk", "attack", "hurt", "death")

TEAM_AREA_HARD = (0.05, 0.22)              # 硬区间
TEAM_AREA_SWEET = (0.10, 0.18)             # 舒适区（越界只印提示）
TEAM_AREA_EXEMPT = ("slime",)

ORIGIN_UNIT = 0.02         # 单兵族 min_z 允许 ±2cm
ORIGIN_CENTER = 0.25       # 单兵族脚底中心允许 ±25cm（实测 步兵 0.151 / 豺狼人 0.183）
SKIRT_RANGE = (-0.06, 0.01)    # 塔/建筑：齐平 0.000 到埋进地里 6cm 都算过
ISLAND_GAP = 0.18          # 孤立碎块离最近邻块的距离阈值（m）
VOXEL = 0.05               # 连通性体素边长（m）

#: 比例对照基准件 —— ★ 移植补丁：原版写死 `Content/art/模型/...`，换机找不到。
#: 现在从 wi_studio 的 ART_ROOT（= 工程根/assets）拼，仍然不出现盘符。
def _ref(rel: str) -> str:
    # 工程实际资产在仓库根下（建筑/…、单位/…）；兼容旧 assets/ 布局。
    for base in (ws.GAME_ROOT, ws.ART_ROOT):
        p = os.path.join(base, rel)
        if os.path.exists(p):
            return p
    return os.path.join(ws.GAME_ROOT, rel)


REF_DEFAULT = {
    "unit": _ref("单位/联盟/联盟步兵/方块人_联盟步兵.glb"),
    "gnoll": _ref("单位/联盟/联盟步兵/方块人_联盟步兵.glb"),
    "cavalry": _ref("单位/联盟/联盟步兵/方块人_联盟步兵.glb"),
    "slime": _ref("单位/联盟/联盟步兵/方块人_联盟步兵.glb"),
    "tower": _ref("建筑/联盟/兵营/兵营_手游_近.glb"),
    "building": _ref("建筑/联盟/兵营/兵营_手游_近.glb"),
}


# ------------------------------------------------------------------ 原始 GLB 解析

_GLB_JSON_CHUNK = 0x4E4F534A
_GLB_BIN_CHUNK = 0x004E4942
_TYPE_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
               "MAT2": 4, "MAT3": 9, "MAT4": 16}
_COMP_FMT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
             5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}


def glb_chunks(path: str):
    """直接读 GLB 容器 → (JSON 块 dict, BIN 块 bytes)。文件层真值，不经导入器。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 12:
        raise ValueError("GLB 过短：%s" % path)
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError("不是 GLB 文件：%s" % path)
    end = min(length, len(data))
    off = 12
    j = {}
    bin_data = b""
    while off + 8 <= end:
        clen, ctype = struct.unpack_from("<II", data, off)
        off += 8
        chunk = data[off:off + clen]
        if ctype == _GLB_JSON_CHUNK:
            j = json.loads(chunk.decode("utf-8"))
        elif ctype == _GLB_BIN_CHUNK:
            bin_data = chunk
        off += clen
    return j, bin_data


def glb_json(path: str) -> dict:
    """直接读 GLB 容器里的 JSON 块 —— 文件层的真值（不受导入器影响）。"""
    return glb_chunks(path)[0]


def _accessor_values(j: dict, bin_data: bytes, idx: int, ncomp: int):
    """按 GLB 二进制块读一个 accessor → list[tuple]；不支持 sparse。"""
    accessors = j.get("accessors") or []
    acc = accessors[idx]
    n = int(acc.get("count", 0))
    if acc.get("sparse") is not None:
        raise ValueError("sparse accessor 不支持")
    bv_i = acc.get("bufferView")
    if bv_i is None:
        return [(0,) * ncomp] * n
    bvs = j.get("bufferViews") or []
    if bv_i < 0 or bv_i >= len(bvs):
        raise ValueError("bufferView 下标 %s 越界" % bv_i)
    bv = bvs[bv_i]
    ct = int(acc.get("componentType", -1))
    if ct not in _COMP_FMT:
        raise ValueError("未知 componentType=%s" % acc.get("componentType"))
    fmt, csize = _COMP_FMT[ct]
    stride = int(bv.get("byteStride") or (csize * ncomp))
    if stride < csize * ncomp:
        raise ValueError("byteStride=%d 小于元素宽度" % stride)
    buffers = j.get("buffers") or [{}]
    buf_idx = int(bv.get("buffer", 0))
    buf_off = 0
    if buf_idx == 0 and buffers:
        buf_off = int(buffers[0].get("byteOffset", 0))
    start = buf_off + int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    need = ((n - 1) * stride + csize * ncomp) if n else 0
    if start < 0 or start + need > len(bin_data):
        raise ValueError("accessor 越界（需 %d 字节，实有 %d）"
                         % (start + need, len(bin_data)))
    if stride == csize * ncomp:
        flat = struct.unpack_from("<%d%s" % (n * ncomp, fmt), bin_data, start)
        return [flat[i * ncomp:(i + 1) * ncomp] for i in range(n)]
    return [struct.unpack_from("<%d%s" % (ncomp, fmt), bin_data, start + i * stride)
            for i in range(n)]


def eval_normals_payload(j: dict, bin_data: bytes):
    """GLB 层 NORMAL 属性校验 → (ok, problems, data)。纯函数，自检与门禁共用。

    判据（每个 mesh primitive）：
      · 必须有 attributes.NORMAL；
      · NORMAL accessor 与 POSITION accessor 的 count 相等、type=VEC3、componentType=FLOAT；
      · 实读二进制：全部有限、长度落在 NORMAL_LEN_BAND（近似单位法线）。
    """
    problems = []
    meshes = j.get("meshes") or []
    accessors = j.get("accessors") or []
    n_prims = 0
    n_with = 0
    missing = []
    bad_acc = []
    min_len = None
    max_len = None
    nonfinite = 0
    bad_len = 0
    lo_len, hi_len = NORMAL_LEN_BAND

    for mi, mesh in enumerate(meshes):
        for pi, prim in enumerate(mesh.get("primitives") or []):
            n_prims += 1
            tag = "%s[%d].prim[%d]" % (mesh.get("name", "mesh"), mi, pi)
            attrs = prim.get("attributes") or {}
            if "NORMAL" not in attrs:
                missing.append(tag)
                continue
            n_with += 1
            if "POSITION" not in attrs:
                bad_acc.append("%s 缺 POSITION 对照" % tag)
                continue
            try:
                nidx = int(attrs["NORMAL"])
                pidx = int(attrs["POSITION"])
                acc_n = accessors[nidx]
                acc_p = accessors[pidx]
            except Exception:
                bad_acc.append("%s accessor 下标无效" % tag)
                continue
            why = []
            if acc_n.get("type") != "VEC3":
                why.append("type=%s≠VEC3" % acc_n.get("type"))
            if int(acc_n.get("componentType", -1)) != 5126:
                why.append("componentType=%s≠FLOAT(5126)" % acc_n.get("componentType"))
            if int(acc_n.get("count", -1)) != int(acc_p.get("count", -2)):
                why.append("count=%s≠POSITION.count=%s"
                           % (acc_n.get("count"), acc_p.get("count")))
            if why:
                bad_acc.append("%s NORMAL %s" % (tag, "、".join(why)))
                continue
            try:
                vecs = _accessor_values(j, bin_data, nidx, 3)
            except Exception as exc:
                bad_acc.append("%s NORMAL 读取失败：%s" % (tag, exc))
                continue
            want_n = int(acc_n.get("count", 0))
            if vecs is None or len(vecs) != want_n:
                bad_acc.append("%s NORMAL 实读 %s ≠ count %d"
                               % (tag, "None" if vecs is None else len(vecs), want_n))
                continue
            for x, y, z in vecs:
                if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                    nonfinite += 1
                    continue
                L = math.sqrt(x * x + y * y + z * z)
                if min_len is None or L < min_len:
                    min_len = L
                if max_len is None or L > max_len:
                    max_len = L
                if not (lo_len <= L <= hi_len):
                    bad_len += 1

    if n_prims == 0:
        problems.append("GLB 无 mesh primitive")
    if missing:
        problems.append("%d/%d 个 primitive 缺 NORMAL 属性：%s"
                        % (len(missing), n_prims, ", ".join(missing[:4])))
    if bad_acc:
        problems.append("NORMAL accessor 不符合契约：%s" % "；".join(bad_acc[:4]))
    if nonfinite:
        problems.append("NORMAL 含 %d 个非有限值" % nonfinite)
    if bad_len:
        problems.append("NORMAL 有 %d 个非单位向量（长度需在 %.2f~%.2f）"
                        % (bad_len, lo_len, hi_len))
    data = {"primitives": n_prims, "with_normal": n_with,
            "missing": missing, "accessor_problems": bad_acc,
            "nonfinite": nonfinite, "bad_length": bad_len,
            "min_length": None if min_len is None else round(min_len, 5),
            "max_length": None if max_len is None else round(max_len, 5),
            "length_band": [lo_len, hi_len]}
    return (not problems), problems, data


def eval_building_policy(raw, require: bool = False):
    """ART_03 建筑工艺策略判定 → (status, problems, info)。

    status ∈ PASS / FAIL / SKIP（SKIP=旧 building 资产没有策略且不强制）。
    策略存在时，任何细分使用（subdivision_used != false / subdivision_level != 0）
    或 normals_exported != true 一律 FAIL。
    """
    if raw is None:
        if require:
            return "FAIL", ["scene.extras.%s 缺失（building_new 必须写入工艺策略）"
                            % POLICY_SCENE_KEY], {}
        return "SKIP", [], {}
    try:
        if isinstance(raw, dict):
            pol = raw
        elif isinstance(raw, str):
            pol = json.loads(raw)
            if not isinstance(pol, dict):
                raise ValueError("策略 JSON 不是对象")
        else:
            raise ValueError("策略类型 %s 不可解析" % type(raw).__name__)
    except Exception as exc:
        return "FAIL", ["%s 不是合法 JSON 对象：%s" % (POLICY_SCENE_KEY, exc)], {}
    problems = []
    sub_used = pol.get("subdivision_used", None)
    sub_level = pol.get("subdivision_level", None)
    normals = pol.get("normals_exported", None)
    if sub_used is not False:
        problems.append("subdivision_used=%r（必须为 false：ART_03 禁止细分）" % (sub_used,))
    if (isinstance(sub_level, bool) or not isinstance(sub_level, (int, float))
            or sub_level != 0):
        problems.append("subdivision_level=%r（必须为 0：ART_03 禁止细分）" % (sub_level,))
    if normals is not True:
        problems.append("normals_exported=%r（必须为 true）" % (normals,))
    schema = pol.get("schema")
    if schema not in ("WAR_ISLAND_ART_03", "WAR_ISLAND_ART_04"):
        problems.append("schema=%r（只认 WAR_ISLAND_ART_03 / WAR_ISLAND_ART_04）" % (schema,))
    ground_platform = pol.get("ground_platform", None)
    standard = pol.get("delivery_standard", None)
    if schema == "WAR_ISLAND_ART_04":
        if ground_platform is not False:
            problems.append("ground_platform=%r（ART_04 新建筑必须直接落地：false）" % (ground_platform,))
        if standard != "BUILDING_DELIVERY_V2.2":
            problems.append("delivery_standard=%r（必须为 BUILDING_DELIVERY_V2.2）" % (standard,))
    info = {"schema": schema,
            "subdivision_used": sub_used,
            "subdivision_level": sub_level,
            "normals_exported": normals,
            "bevel_policy": pol.get("bevel_policy"),
            "triangle_budget": pol.get("triangle_budget"),
            "ground_platform": ground_platform,
            "delivery_standard": standard}
    if problems:
        return "FAIL", problems, info
    return "PASS", [], info


# ------------------------------------------------------------------ 几何测量

def _mesh_objs(b) -> list:
    return [o for o in b.meshes if o.type == 'MESH']


def tri_count(b) -> int:
    return ws.count_tris(_mesh_objs(b))


def material_area(b) -> dict:
    """按材质算**表面积**（三角面真实面积，不是面数）。"""
    out = {}
    for o in _mesh_objs(b):
        me = o.data
        me.calc_loop_triangles()
        mw = o.matrix_world
        names = [m.name if m else "<none>" for m in me.materials]
        for t in me.loop_triangles:
            idx = t.material_index
            name = names[idx] if idx < len(names) else "<none>"
            p0 = mw @ me.vertices[t.vertices[0]].co
            p1 = mw @ me.vertices[t.vertices[1]].co
            p2 = mw @ me.vertices[t.vertices[2]].co
            area = ((p1 - p0).cross(p2 - p0)).length * 0.5
            out[name] = out.get(name, 0.0) + area
    return out


def footprint_center(b, frac: float = 0.08):
    """**脚底**中心：只取最底下 frac 高度的顶点。

    为什么不用整体包围盒中心：举起来的兵器/盾牌会把 bbox 中心拽偏（步兵 +11cm），
    那是"造型"不是"没落地"。落地判据要看脚踩在哪。
    """
    h = max(b.height, 1e-6)
    z_lo = b.mn.z + h * frac
    mn, mx = ws.world_bbox(_mesh_objs(b), z_lo=z_lo)
    if mn.x > mx.x:
        return Vector((0.0, 0.0, 0.0))
    return Vector(((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5, mn.z))


def rigid_weights(b):
    """(混杂顶点数, 最多影响骨骼数)。刚性蒙皮要求每顶点恰好 1 根骨、权重 1.0。"""
    blended = 0
    worst = 0
    for o in _mesh_objs(b):
        if not o.vertex_groups:
            continue
        for v in o.data.vertices:
            gs = [g for g in v.groups if g.weight > 1e-6]
            if len(gs) > 1:
                blended += 1
                worst = max(worst, len(gs))
            elif gs and abs(gs[0].weight - 1.0) > 1e-4:
                blended += 1
                worst = max(worst, 1)
    return blended, worst


def clusters(b, voxel: float = VOXEL):
    """把几何按 5cm 体素做连通聚类，返回 [(体素数, mn, mx, 名字)]。

    ★ 这批模型是**平面着色 + 按面拆点**导出的：一个 3356 面的步兵有 1500+ 个
      "按边连通"的孤岛。所以按拓扑判孤岛等于全判失败 —— 只能按**空间连通性**判：
      把顶点和边采样进体素，6 邻域 flood fill，谁连不到主体谁就是碎块。
    """
    occupied = {}
    for o in _mesh_objs(b):
        name = o.name
        me = o.data
        mw = o.matrix_world
        inv = 1.0 / voxel
        cache = {}

        def cell(p):
            c = (int(math.floor(p.x * inv)), int(math.floor(p.y * inv)),
                 int(math.floor(p.z * inv)))
            return c

        for v in me.vertices:
            c = cell(mw @ v.co)
            occupied[c] = name
        step = voxel * 0.45
        for e in me.edges:
            a = mw @ me.vertices[e.vertices[0]].co
            bb = mw @ me.vertices[e.vertices[1]].co
            d = bb - a
            n = int(d.length / step) + 1
            for i in range(1, n):
                c = cell(a + d * (i / float(n)))
                occupied.setdefault(c, name)

    seen = set()
    out = []
    for start in occupied:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        cnt = 0
        mn = [1e18] * 3
        mx = [-1e18] * 3
        while stack:
            c = stack.pop()
            cnt += 1
            for k in range(3):
                if c[k] < mn[k]:
                    mn[k] = c[k]
                if c[k] > mx[k]:
                    mx[k] = c[k]
            x, y, z = c
            # ★ 26 邻域，不是 6：两个面"贴着"时，体素格往往只在对角相邻，
            #   6 邻域会把一整面墙判成上百块碎渣（实测兵营被切成 2193 块）。
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        if not (dx or dy or dz):
                            continue
                        nb = (x + dx, y + dy, z + dz)
                        if nb in occupied and nb not in seen:
                            seen.add(nb)
                            stack.append(nb)
        out.append((cnt, Vector(mn) * voxel, Vector(mx) * voxel, occupied[start]))
    out.sort(key=lambda t: -t[0])
    return out


def _aabb_gap(a_mn, a_mx, b_mn, b_mx) -> float:
    """两个 AABB 的最近距离（重叠算 0）。"""
    d = 0.0
    for k in range(3):
        d = max(d, a_mn[k] - b_mx[k], b_mn[k] - a_mx[k])
    return max(d, 0.0)


def floating_islands(b, exempt_prefix=("Bubble", "Effect")):
    """找**真正孤立**的碎块：它到"最近的其他块"都 > 0.18m。

    ★ 不能只跟"最大块"比：塔的旗子挂在阳台、阳台挂在塔身，旗子离塔身 0.55m
      却离阳台 0 —— 只跟主体比会把正常挂件判成碎片。要判的是"谁都不挨着"。
    """
    cl = clusters(b)
    if len(cl) <= 1:
        return 0.0, [], len(cl)
    gaps = []
    for i, (cnt, mn, mx, name) in enumerate(cl):
        best = 1e18
        for j, (c2, mn2, mx2, _n2) in enumerate(cl):
            if i == j:
                continue
            best = min(best, _aabb_gap(mn, mx, mn2, mx2))
            if best <= 0.0:
                break
        gaps.append((best, cnt, mn, mx, name))

    worst = 0.0
    bad = []
    for gap, cnt, mn, mx, name in gaps:
        if name.startswith(exempt_prefix):
            continue
        worst = max(worst, gap)
        if gap > ISLAND_GAP:
            bad.append({"voxels": cnt, "gap": round(gap, 3), "mesh": name,
                        "at": [round(v, 2) for v in ((mn + mx) * 0.5)]})
    bad.sort(key=lambda d: -d["gap"])
    return worst, bad[:3], len(cl)


# ------------------------------------------------------------------ 检查项

class Check:
    def __init__(self, cid, status, line, data=None, advisory=False):
        self.id = cid
        self.status = status        # PASS / WARN / FAIL
        self.line = line
        self.data = data or {}
        self.advisory = advisory

    def as_dict(self):
        return {"id": self.id, "status": self.status, "line": self.line,
                "advisory": self.advisory, "data": self.data}


def _fmt(v, n=2):
    return ("%%.%df" % n) % v


# ---- 纯阈值判定：门禁与自检共用同一份实现，杜绝"两套口径" ----

def tri_budget(kind: str):
    """该 kind 的三角面硬上限；建筑返回 None（不设上限，仅记录 informational）。"""
    if kind in BUILDING_KINDS:
        return None
    return BUDGETS.get(kind, BUDGETS["unit"])


def eval_tri(tris: int, kind: str, soft: bool):
    """三角面判定 → (ok, status, msg)。

    · 建筑（building / building_new）：无上限，恒 PASS（informational，仅记录面数）；
    · 其余类别：超过硬上限判 FAIL；`soft` 只给 tower 开 WARN 宽限。
    """
    cap = tri_budget(kind)
    if cap is None:
        return True, "PASS", ("tris %d · 建筑不设三角面上限（informational 仅记录）" % tris)
    if tris <= cap:
        return True, "PASS", ("tris %d / 上限 %d · %d%%"
                              % (tris, cap, round(100.0 * tris / cap)))
    if soft and kind in BUDGET_SOFT_KINDS:
        return True, "WARN", ("tris %d 超上限 %d（存量资产宽限）· %.1f 倍"
                              % (tris, cap, tris / float(cap)))
    return False, "FAIL", ("tris %d 超上限 %d（%.1f 倍）→ 减面或拆件"
                           % (tris, cap, tris / float(cap)))


def eval_origin(min_z: float, cx: float, cy: float, kind: str):
    """落地判定 → (ok, problems)。塔/建筑只看 min_z；单兵族还要看脚底中心。"""
    static = (kind == "tower") or (kind in BUILDING_KINDS)
    problems = []
    if static:
        if not (SKIRT_RANGE[0] <= min_z <= SKIRT_RANGE[1]):
            problems.append(
                "min_z=%s 不在 %.2f~%.2f：飘起或陷太深（齐平 0.000 与埋 5cm 裙边都算过）"
                % (_fmt(min_z, 3), SKIRT_RANGE[0], SKIRT_RANGE[1]))
    else:
        if abs(min_z) > ORIGIN_UNIT:
            problems.append("min_z=%s 超出 ±%.2fm：脚没踩在原点平面"
                            % (_fmt(min_z, 3), ORIGIN_UNIT))
        if max(abs(cx), abs(cy)) > ORIGIN_CENTER:
            problems.append("脚底中心 (%.3f, %.3f) 偏离原点 >%.2fm"
                            % (cx, cy, ORIGIN_CENTER))
    return (not problems), problems


def eval_team_area(ratio: float, kind: str):
    """队伍色面积 → (ok, note)。史莱姆豁免；舒适区外只提示、不判死。"""
    if kind in TEAM_AREA_EXEMPT:
        return True, ""
    lo, hi = TEAM_AREA_HARD
    if not (lo <= ratio <= hi):
        return False, ("队伍色面积 %.1f%% 不在硬区间 %.0f~%.0f%%"
                       % (ratio * 100, lo * 100, hi * 100))
    slo, shi = TEAM_AREA_SWEET
    if not (slo <= ratio <= shi):
        return True, ("队伍色面积 %.1f%% 在硬区间内但不舒服（舒适区 %.0f~%.0f%%）"
                      % (ratio * 100, slo * 100, shi * 100))
    return True, ""


def eval_slots(slots, kind: str):
    """材质槽判定 → (ok, problems)。严格子集 + team 必填（史莱姆除外）。

    ★ Batch 2.3：史莱姆换用三槽 {主体, 主体_透明, 自发光}，且三槽**必须齐全**：
      没有 `主体_透明` 就没有胶体壳，没有 `自发光` 就没有体内气泡/瞳孔，
      两者缺一都不是这只怪，是"换色的方块"。
    """
    allowed = SLIME_SLOTS if kind == "slime" else SLOTS_KNOWN
    problems = []
    unknown = sorted(s for s in slots if s not in allowed)
    if unknown:
        problems.append("未知材质槽 %s（只认 %s）"
                        % (unknown, "/".join(allowed)))
    if kind == "slime":
        for need in SLIME_SLOTS:
            if need not in slots:
                problems.append("史莱姆缺槽 %s（三槽必须齐全）" % need)
    elif not any(s in slots for s in SLOTS_REQUIRE_TEAM):
        problems.append("缺 team 槽（队伍色必须走 team，不能画死在贴图里）")
    return (not problems), problems


def eval_grip(dist: float, limit: float = 0.04):
    """握点锁判定 → (ok, msg)。纯函数，自检与门禁共用同一份实现。"""
    if dist is None:
        return False, "兵器几何为空，量不到握点"
    if dist <= limit:
        return True, "最近顶点 %.4f m ≤ %.3f m（兵器在手里）" % (dist, limit)
    return False, "最近顶点 %.4f m > %.3f m（兵器飘在手外）" % (dist, limit)


def check_tri(b, kind, soft, strict=False, inj=None):
    cap = tri_budget(kind)
    n = int((inj or {}).get("tris", tri_count(b)))
    ok, status, msg = eval_tri(n, kind, soft)
    if cap is None:
        # 建筑：只记录实测面数；budget/cap/ratio 全为 null，不做任何除法
        data = {"tris": n, "budget": None, "cap": None, "ratio": None,
                "policy": "informational", "junk": b.junk,
                "soft": bool(soft), "injected": "tris" in (inj or {})}
    else:
        data = {"tris": n, "budget": cap, "cap": cap,
                "ratio": round(n / float(cap), 3), "policy": "hard_cap",
                "junk": b.junk, "soft": bool(soft),
                "injected": "tris" in (inj or {})}
    return Check("TRI_BUDGET", status, msg, data, advisory=(status != "PASS"))


def check_origin(b, kind, soft, strict=False, inj=None):
    """落地判据（v3 全是硬门禁）：

    · 单兵族：min_z ∈ [-0.02,+0.02] 且脚底中心 max(|x|,|y|) ≤ 0.25m。
      中心用**脚底**（最低 8% 高度的顶点）而不是整体包围盒 —— 举起的兵器/拖地披风
      会把 bbox 中心拽偏，那是造型不是没落地（实测步兵 0.151m / 豺狼人 0.183m）。
    · 塔/建筑：只看 min_z ∈ [-0.06,+0.01]，**不卡水平中心**（占地形状本来就偏心）。
    """
    inj = inj or {}
    static = (kind == "tower") or (kind in BUILDING_KINDS)
    min_z = float(inj.get("min_z", b.mn.z))
    fc = footprint_center(b, 1.0 if static else 0.08)
    cx = float(inj.get("center_x", fc.x))
    cy = float(inj.get("center_y", fc.y))
    data = {"min_z": round(min_z, 4),
            "center_bbox": [round((b.mn.x + b.mx.x) * 0.5, 4),
                            round((b.mn.y + b.mx.y) * 0.5, 4)],
            "center_foot": [round(cx, 4), round(cy, 4)],
            "limit": {"min_z": list(SKIRT_RANGE) if static else [-ORIGIN_UNIT, ORIGIN_UNIT],
                      "center": None if static else ORIGIN_CENTER},
            "injected": bool(inj)}

    ok, problems = eval_origin(min_z, cx, cy, kind)
    if ok:
        return Check("ORIGIN_GROUND", "PASS",
                     "min_z=%s · %s中心 (%.3f, %.3f)"
                     % (_fmt(min_z, 3), "占地" if static else "脚底", cx, cy), data)
    return Check("ORIGIN_GROUND", "FAIL", "；".join(problems), data)


def check_scale(b):
    bad = []
    neg = []
    for o in list(b.meshes) + ([b.armature] if b.armature else []):
        s = o.scale
        if min(s[0], s[1], s[2]) < -1e-6:
            neg.append("%s=(%.4f,%.4f,%.4f)" % (o.name, s[0], s[1], s[2]))
        elif max(abs(s[0] - 1.0), abs(s[1] - 1.0), abs(s[2] - 1.0)) > 1e-4:
            bad.append("%s=(%.4f,%.4f,%.4f)" % (o.name, s[0], s[1], s[2]))
    if bad or neg:
        msgs = []
        if neg:
            msgs.append("存在负缩放（镜像未烘）：%s" % "; ".join(neg[:4]))
        if bad:
            msgs.append("变换没烘：%s → 导出前 apply scale" % "; ".join(bad[:4]))
        return Check("SCALE_CLEAN", "FAIL", "；".join(msgs),
                     {"bad": bad, "negative_scales": neg})
    return Check("SCALE_CLEAN", "PASS",
                 "%d 个网格 + 骨架 scale 都是 1（无负缩放）" % len(_mesh_objs(b)),
                 {"objects": len(_mesh_objs(b)), "negative_scales": []})


def check_material(b, kind, soft, strict=False, inj=None):
    """材质契约（v3 全硬）：槽严格子集 {主体/team/team_trim/自发光}、team 必填（史莱姆除外）、
    队伍色面积 ∈ [5%, 22%]（舒适区 [10%, 18%] 之外只印提示）。
    """
    inj = inj or {}
    slots = set()
    for o in _mesh_objs(b):
        for m in o.data.materials:
            if m:
                slots.add(m.name)
    area = material_area(b)
    total = sum(area.values()) or 1e-9
    team = sum(v for k, v in area.items() if k in ("team", "team_trim"))
    ratio = float(inj.get("team_area", team / total))
    ok_slots, slot_problems = eval_slots(slots, kind)
    ok_area, area_note = eval_team_area(ratio, kind)
    data = {"slots": sorted(slots), "team_area": round(ratio, 4),
            "team_area_pct": round(ratio * 100, 1),
            "team_only_pct": round(100 * area.get("team", 0.0) / total, 1),
            "trim_pct": round(100 * area.get("team_trim", 0.0) / total, 1),
            "hard_band": [TEAM_AREA_HARD[0] * 100, TEAM_AREA_HARD[1] * 100],
            "sweet_band": [TEAM_AREA_SWEET[0] * 100, TEAM_AREA_SWEET[1] * 100],
            "exempt": kind in TEAM_AREA_EXEMPT,
            "injected": "team_area" in inj}

    if slot_problems:
        return Check("MATERIAL_CONTRACT", "FAIL", "；".join(slot_problems), data)
    if not ok_area:
        return Check("MATERIAL_CONTRACT", "FAIL", area_note, data)
    if area_note:                                     # 只在舒适区外：提示，不判死
        return Check("MATERIAL_CONTRACT", "WARN", area_note, data, advisory=True)
    tail = " · 面积豁免" if kind in TEAM_AREA_EXEMPT else ""
    return Check("MATERIAL_CONTRACT", "PASS",
                 "槽 %s · 队伍色 %.1f%%（team %.1f%% + trim %.1f%%）%s"
                 % ("/".join(sorted(slots)), ratio * 100,
                    data["team_only_pct"], data["trim_pct"], tail), data)


def check_rig(b, kind, soft):
    blended, worst = rigid_weights(b)
    n_bones = len(b.armature.data.bones) if b.armature else 0
    lo, hi = BONES.get(kind, BONES["unit"])
    names = [bn.name for bn in b.armature.data.bones] if b.armature else []
    data = {"bones": n_bones, "expect": [lo, hi], "blended": blended,
            "worst_influences": worst, "bone_names": names[:60]}

    problems = []
    if blended:
        problems.append("%d 个顶点是混合权重（最多 %d 根骨）→ 必须单骨刚性"
                        % (blended, worst))
    if not (lo <= n_bones <= hi):
        want = "%d" % lo if lo == hi else "%d~%d" % (lo, hi)
        problems.append("骨骼数 %d ≠ 规范 %s（对照 %s）" % (n_bones, want,
                     {"unit": "方块人_联盟步兵", "gnoll": "豺狼人（+tail_01/02）",
                      "cavalry": "骑士（horse_* + r_*）", "slime": "root/body_squash/core_float",
                      "tower": "静态", "building": "静态"}.get(kind, "?")))

    soft_names = []
    if kind == "gnoll" and n_bones:
        if not (any(n.startswith("tail_01") for n in names) and
                any(n.startswith("tail_02") for n in names)):
            soft_names.append("缺 tail_01/tail_02")
        if not (any(n.endswith("_L") for n in names) and any(n.endswith("_R") for n in names)):
            soft_names.append("缺 _L/_R 对称命名")
    if kind == "cavalry" and n_bones:
        if not any(n.startswith("horse_") for n in names):
            soft_names.append("缺 horse_* 骨")
        if not any(n.startswith("r_") for n in names):
            soft_names.append("缺 r_* 骑士骨")

    if problems:
        return Check("RIG_AND_SKIN", "FAIL", "；".join(problems), data)
    if soft_names:
        return Check("RIG_AND_SKIN", "WARN", "命名约定：%s" % "；".join(soft_names),
                     data, advisory=True)
    return Check("RIG_AND_SKIN", "PASS",
                 "骨骼 %d · 刚性蒙皮 0 混杂（%d 顶点全单骨）" % (n_bones, _vert_total(b)), data)


def _vert_total(b) -> int:
    return sum(len(o.data.vertices) for o in _mesh_objs(b))


def check_junk(b, glb_path):
    j = glb_json(glb_path)
    cams = j.get("cameras") or []
    lights = []
    for n in j.get("nodes", []):
        ext = n.get("extensions") or {}
        if "KHR_lights_punctual" in ext:
            lights.append(n.get("name", "?"))
        if n.get("camera") is not None:
            cams.append(n.get("name", "?"))
    if "KHR_lights_punctual" in (j.get("extensionsUsed") or []):
        lights.append("KHR_lights_punctual")

    worst, bad, n_cl = floating_islands(b)
    data = {"cameras": len(cams), "lights": len(lights), "clusters": n_cl,
            "max_gap": round(worst, 3), "islands": bad, "import_junk": b.junk}

    problems = []
    if cams:
        problems.append("GLB 里有 %d 个相机" % len(cams))
    if lights:
        problems.append("GLB 里有 %d 个灯" % len(lights))
    if worst > ISLAND_GAP:
        problems.append("有碎块离最近的块还有 %.2fm（阈值 %.2fm）：%s"
                        % (worst, ISLAND_GAP, bad[:2]))
    if problems:
        return Check("NO_FLOATING_ISLANDS", "FAIL", "；".join(problems), data)
    return Check("NO_FLOATING_ISLANDS", "PASS",
                 "%d 个空间连通块 · 最远孤立块 %s m · 无相机/灯" % (n_cl, _fmt(worst, 3)), data)


#: ★ SPEC 补丁：本任务的类别表。原版按 kind（unit/gnoll/...）分族，
#: 同一族里骨骼数是区间（豺狼人 26~27）。本任务要求**逐变体精确匹配**，
#: 且动作数也是硬门禁，所以额外加一张精确表 + 两条检查，不改原有 6 项。
CATEGORY_SPEC = {
    "unit_mc":      dict(kind="unit",    bones=(25, 25), anims=(12, 12)),
    "gnoll_war":    dict(kind="gnoll",   bones=(26, 26), anims=(6, 6)),
    "gnoll_scout":  dict(kind="gnoll",   bones=(27, 27), anims=(5, 5)),
    "gnoll_mc":     dict(kind="gnoll",   bones=(26, 27), anims=(5, 6)),
    "knight_mc":    dict(kind="cavalry", bones=(41, 41), anims=(6, 6)),
    "slime_mc":     dict(kind="slime",   bones=(3, 3),   anims=(5, 5)),
    "building_new": dict(kind="building", bones=(0, 0),  anims=(0, 0)),
}


def check_spec(b, cat):
    """骨骼数 / 动作数逐变体精确匹配（本任务硬门禁）。"""
    sp = CATEGORY_SPEC[cat]
    nb = len(b.armature.data.bones) if b.armature else 0
    na = len(b.actions)
    blo, bhi = sp["bones"]
    alo, ahi = sp["anims"]
    ok_b = blo <= nb <= bhi
    ok_a = alo <= na <= ahi
    data = {"category": cat, "bones": nb, "anims": na,
            "expect_bones": [blo, bhi], "expect_anims": [alo, ahi]}
    if ok_b and ok_a:
        return Check("SPEC_COUNTS", "PASS",
                     "骨 %d / 动作 %d（%s 精确匹配）" % (nb, na, cat), data)

    def rng(lo, hi):
        return ("%d" % lo) if lo == hi else ("%d~%d" % (lo, hi))

    bad = []
    if not ok_b:
        bad.append("骨骼 %d ≠ %s" % (nb, rng(blo, bhi)))
    if not ok_a:
        bad.append("动作 %d ≠ %s" % (na, rng(alo, ahi)))
    return Check("SPEC_COUNTS", "FAIL", "；".join(bad), data)


def check_style(b, glb_path=None, kind=None, cat=None):
    """0 SUBSURF + 全平面着色（本任务硬门禁）+ 建筑 ART_03 工艺策略。

    Catmull-Clark 会把薄板揉成鹅卵石；平滑着色会让方块件的棱线糊掉，
    这两项在渲染里是"一眼假"的来源，所以直接判死。

    ★ ART_03 建筑增强：GLB 导出带 export_normals=True 时，平面着色面在 Blender 5.1.2
      回读仍为 `polygon.use_smooth == False`（见 _temp_qc/ART_03/_probe 实测）。
      同时解析 `scenes[0].extras.wi_art03_policy`：
        - 要求 subdivision_used == False、subdivision_level == 0、normals_exported == True；
        - `building_new` 必须存在该策略（缺失 FAIL）；
        - 旧 `building` 无策略时跳过（advisory，不破坏存量资产）；策略存在但违规仍 FAIL。
    """
    subs = []
    smooth = 0
    total = 0
    per = []
    flag_smooth = 0
    for o in _mesh_objs(b):
        for m in o.modifiers:
            if m.type == "SUBSURF":
                subs.append("%s.%s" % (o.name, m.name))
        me = o.data
        flag_smooth += sum(1 for p in me.polygons if p.use_smooth)
        cn = getattr(me, "corner_normals", None)
        s = 0
        for p in me.polygons:
            # 只对非退化面（面积 > 1e-6 m²）做可视平面判定：角法线须贴合面法线（≤1°）。
            # 不能直接用 polygon.use_smooth：带 NORMAL 导出再回读时，共面三角形也会被标 True，
            # 但实际角法线仍等于面法线，视觉上是平面着色。
            if p.area <= 1e-6:
                continue
            pn = p.normal
            if pn.length < 1e-9:
                continue
            smoothed = False
            if cn is not None:
                pn = pn.normalized()
                for li in p.loop_indices:
                    v = cn[li].vector
                    if v.length < 1e-9:
                        continue
                    d = max(-1.0, min(1.0, v.normalized().dot(pn)))
                    if math.degrees(math.acos(d)) > 1.0:
                        smoothed = True
                        break
            else:
                smoothed = bool(p.use_smooth)
            if smoothed:
                s += 1
        smooth += s
        total += len(me.polygons)
        if s:
            per.append("%s(%d/%d)" % (o.name, s, len(me.polygons)))
    data = {"subsurf": subs, "smooth_faces": smooth, "faces": total,
            "use_smooth_flag_faces": flag_smooth,
            "criterion": "corner normal vs face normal > 1deg on non-sliver faces; polygon.use_smooth flag is informational"}
    probs = []
    if subs:
        probs.append("存在细分修改器 %s" % subs)
    if smooth:
        probs.append("%d/%d 个面实际平滑着色（角法线偏离面法线 >1°）：%s"
                     % (smooth, total, ", ".join(per[:4])))

    is_building = (kind in BUILDING_KINDS) or (cat == "building_new")
    policy_status = None
    if is_building and glb_path:
        require = (cat == "building_new") or (kind == "building_new")
        data["policy_required"] = require
        try:
            j = glb_json(glb_path)
            scenes = j.get("scenes") or []
            extras = (scenes[0].get("extras") or {}) if scenes else {}
            raw = extras.get(POLICY_SCENE_KEY) if isinstance(extras, dict) else None
        except Exception as exc:
            raw = None
            policy_status = "FAIL"
            data["policy_status"] = "FAIL"
            data["policy"] = None
            probs.append("无法读取 GLB scene.extras：%s" % exc)
        if policy_status != "FAIL":
            status, pol_probs, info = eval_building_policy(raw, require)
            policy_status = status
            data["policy_status"] = status
            data["policy"] = None if status == "SKIP" else info
            if status == "FAIL":
                probs.extend(pol_probs)

    if probs:
        return Check("STYLE_CLEAN", "FAIL", "；".join(probs), data)
    tail = ""
    if policy_status == "PASS":
        tail = " · 策略 0 细分/法线已导出"
    elif policy_status == "SKIP":
        tail = " · 旧资产无 wi_art03_policy（跳过）"
    return Check("STYLE_CLEAN", "PASS",
                 "0 SUBSURF · %d 个面全部平面着色%s" % (total, tail), data)


def check_normal_attribute(b, glb_path, kind):
    """NORMAL_ATTRIBUTE（仅建筑；非建筑返回 None 不改变检查集）。

    文件层：每个 primitive 都含 NORMAL，且 NORMAL accessor 与 POSITION 同 count、
    VEC3、FLOAT、全部有限且长度近似 1。
    回读层：平面着色多边形的角法线必须贴合面法线（默认 ≤ CORNER_NORMAL_MAX_DEG）。
    """
    if kind not in BUILDING_KINDS:
        return None
    try:
        j, bin_data = glb_chunks(glb_path)
    except Exception as exc:
        return Check("NORMAL_ATTRIBUTE", "FAIL", "GLB 解析失败：%s" % exc, {})
    ok, problems, data = eval_normals_payload(j, bin_data)

    checked = 0
    bad_corners = 0
    max_dev = 0.0
    for o in _mesh_objs(b):
        me = o.data
        cn = getattr(me, "corner_normals", None)
        if cn is None:
            continue
        for p in me.polygons:
            # 面积 ≤ 1e-6 m² 的针状/退化三角面法线数值无意义（已由导出清理删主要退化面）
            if p.area <= 1e-6:
                continue
            pn = p.normal
            if pn.length < 1e-9:
                continue
            for li in p.loop_indices:
                checked += 1
                v = cn[li].vector
                d = max(-1.0, min(1.0, v.x * pn.x + v.y * pn.y + v.z * pn.z))
                ang = math.degrees(math.acos(d))
                if ang > max_dev:
                    max_dev = ang
                if ang > CORNER_NORMAL_MAX_DEG:
                    bad_corners += 1
    data["corner_flat_checked"] = checked
    data["corner_flat_max_dev_deg"] = round(max_dev, 4)
    data["corner_flat_bad"] = bad_corners
    data["corner_flat_limit_deg"] = CORNER_NORMAL_MAX_DEG
    if checked == 0:
        data["corner_flat_note"] = "无平面着色面可回读（平滑面由 STYLE_CLEAN 判）"
    elif bad_corners:
        problems = list(problems) + [
            "回读平面角法线偏离面法线：%d/%d 个角 > %.1f°（最大 %.2f°）"
            % (bad_corners, checked, CORNER_NORMAL_MAX_DEG, max_dev)]
        ok = False

    if not ok:
        return Check("NORMAL_ATTRIBUTE", "FAIL", "；".join(problems), data)
    lo = data.get("min_length")
    hi = data.get("max_length")
    len_txt = ("%.3f~%.3f" % (lo, hi)) if (lo is not None and hi is not None) else "n/a"
    return Check("NORMAL_ATTRIBUTE", "PASS",
                 "%d/%d primitive 含 NORMAL（count=POSITION/VEC3/FLOAT，长度 %s）· "
                 "平面角法线最大偏差 %s（%d 角）"
                 % (data["with_normal"], data["primitives"], len_txt,
                    ("%.3f°" % max_dev) if checked else "n/a", checked), data)


# ------------------------------------------------------------------ 姿态相关门禁

def _bone_cloud(b, bone: str):
    """某骨在 idle 第 0 帧的世界点云（numpy Nx3）；没几何返回 None。

    ★ 必须读**形变后**的网格（depsgraph 求值），不是 `obj.data.vertices`：
      后者是 rest 坐标，而盾在 rest 里是躺着的、在 idle 里才立起来 ——
      拿 rest 坐标量，这条门禁等于没写（实测 rest 法线 (0.05,1.00,0.01)）。
    """
    import numpy as np
    if b.armature is None:
        return None
    objs = [o for o in _mesh_objs(b) if o.vertex_groups.get(bone) is not None]
    if not objs:
        return None
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in objs:
        # ★ 必须按顶点组**筛点**：导出的 GLB 是单网格 25 组，
        #   不筛就等于把整个身体当成盾（PCA 会给出一个"平均法线"）。
        gi = o.vertex_groups[bone].index
        keep = set()
        for v in o.data.vertices:
            for g in v.groups:
                if g.group == gi and g.weight > 0.5:
                    keep.add(v.index)
                    break
        if not keep:
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        # 骨骼形变不改拓扑 → 求值网格的下标与原网格一一对应
        for i in keep:
            if i >= len(me.vertices):
                continue
            p = mw @ me.vertices[i].co
            pts.append((p.x, p.y, p.z))
        ev.to_mesh_clear()
    if not pts:
        return None
    return np.array(pts, dtype="float64")


def shield_normal(b, bone: str = "shield"):
    """盾面世界法线（PCA 最小主轴 + 朝外定向）。返回 (nx,ny,nz) 或 None。"""
    import numpy as np
    pts = _bone_cloud(b, bone)
    if pts is None or len(pts) < 8:
        return None
    c = pts - pts.mean(axis=0)
    cov = c.T @ c / float(len(c))
    w, v = np.linalg.eigh(cov)
    n = v[:, 0]
    n = n / max(float(np.linalg.norm(n)), 1e-9)
    if n[0] * float(pts[:, 0].mean()) < 0.0:
        n = -n
    return [float(n[0]), float(n[1]), float(n[2])]


def _has_bone_geo(b, bone: str) -> bool:
    """该骨上**真的有顶点**吗？（合并网格里 25 个组永远都在，空组不算有件）"""
    for o in _mesh_objs(b):
        vg = o.vertex_groups.get(bone)
        if vg is None:
            continue
        gi = vg.index
        for v in o.data.vertices:
            for g in v.groups:
                if g.group == gi and g.weight > 0.5:
                    return True
    return False


def _pick_bone(b, names):
    """按顺序找第一根**真的有几何**的骨（方块人 shield / 豺狼人 shield_L）。"""
    for n in names:
        if _has_bone_geo(b, n):
            return n
    return None


def check_shield_upright(b, kind, expect):
    """盾必须立着：idle 第 0 帧盾面法线 Z > -0.25。

    为什么这条要进硬门禁：盾是按 rest 姿态建、再刚绑到骨上的，
    骨在 idle 里的旋转会把盾整个翻过去 —— 渲染图上看是"盾在端盘子"，
    但 rest 姿态里一切正常，肉眼永远抓不到。

    ★ Batch 2.2：豺狼人（26 骨）的盾骨叫 `shield_L`（挂在 hand_L 下），
      方块人是 `shield`。这里两种都认，别只认一个名字。
    """
    bone = _pick_bone(b, ("shield", "shield_L", "shield_R"))
    if bone is None:
        if expect:
            return Check("SHIELD_UPRIGHT", "FAIL", "要求立盾，但 shield 骨上没有几何",
                         {"has_shield": False})
        return Check("SHIELD_UPRIGHT", "PASS", "无盾件（跳过）", {"has_shield": False})
    n = shield_normal(b, bone)
    if n is None:
        return Check("SHIELD_UPRIGHT", "FAIL", "盾几何为空", {"has_shield": True})
    data = {"has_shield": True, "bone": bone, "normal": [round(v, 4) for v in n],
            "normal_z": round(n[2], 4), "limit": -0.25}
    if n[2] <= -0.25:
        return Check("SHIELD_UPRIGHT", "FAIL",
                     "盾面朝下：法线 (%.2f, %.2f, %.2f)，Z=%.3f ≤ -0.25"
                     % (n[0], n[1], n[2], n[2]), data)
    return Check("SHIELD_UPRIGHT", "PASS",
                 "盾面法线 (%.2f, %.2f, %.2f) · Z=%+.3f > -0.25（骨 %s）"
                 % (n[0], n[1], n[2], n[2], bone), data)


def check_gnoll_head_clear(b, kind):
    """豺狼人专属：吻部不许插进胸腔（idle f0 与 roar 中段两帧都量）。

    为什么不能只用 AABB 或"头最低点 > 胸最高点"：鬃领是绑在 chest 上的、
    围在脖子四周的一圈毛，它的最高点比下颚**还高** 2cm —— 按 z 值判，
    这条门禁永远红。真正要判的是"吻部点云到躯干点云的最近距离"。
    吻部取 head 点云里最靠前 30% 的点（含面具/帽檐前缘）。
    """
    if kind != "gnoll":
        return None
    import numpy as np

    def gap_now():
        head = _bone_cloud(b, "head")
        if head is None:
            return None
        parts = [c for c in (_bone_cloud(b, "chest"), _bone_cloud(b, "spine"))
                 if c is not None]
        if not parts:
            return None
        torso = np.vstack(parts)
        ythr = float(np.percentile(head[:, 1], 70.0))
        muzzle = head[head[:, 1] >= ythr]
        if len(muzzle) == 0:
            return None
        d2 = ((muzzle[:, None, :] - torso[None, :, :]) ** 2).sum(axis=-1)
        return float(np.sqrt(d2.min()))

    g_idle = gap_now()
    ws.pose_armature(b.armature, ["roar", "attack"], 0.55)
    g_roar = gap_now()
    ws.pose_armature(b.armature, ["idle"], 0.0)
    if g_idle is None and g_roar is None:
        return None
    lo = 0.005
    data = {"gap_idle": None if g_idle is None else round(g_idle, 4),
            "gap_roar": None if g_roar is None else round(g_roar, 4),
            "limit": lo}
    bad = [g for g in (g_idle, g_roar) if g is not None and g < lo]
    if bad:
        return Check("GNOLL_HEAD_CLEAR", "FAIL",
                     "吻部插进胸腔：最近距离 %.3f m < %.3f m（idle %.3f / roar %.3f）"
                     % (min(bad), lo, g_idle or -1, g_roar or -1), data)
    return Check("GNOLL_HEAD_CLEAR", "PASS",
                 "吻部离胸 %.3f m（roar %.3f m）· 门槛 %.3f m"
                 % (g_idle if g_idle is not None else -1,
                    g_roar if g_roar is not None else -1, lo), data)


def weapon_length(b, bone: str = "weapon_R"):
    """兵器最远两点距离（= 杆长），m。"""
    import numpy as np
    pts = _bone_cloud(b, bone)
    if pts is None or len(pts) < 2:
        return None
    d2 = ((pts[:, None, :] - pts[None, :, :]) ** 2).sum(axis=-1)
    return float(np.sqrt(d2.max()))


def check_weapon_len(b, kind, band):
    """矛长必须落在给定区间（只在该资产声明了区间时启用）。"""
    if not band:
        return None
    bone = None
    for cand in ("weapon_R", "weapon_L"):
        if any(o.vertex_groups.get(cand) is not None for o in _mesh_objs(b)):
            bone = cand
            break
    if bone is None:
        return Check("WEAPON_LENGTH", "FAIL", "要求验矛长，但 weapon_* 骨上没有几何",
                     {"band": list(band)})
    L = weapon_length(b, bone)
    lo, hi = band
    data = {"bone": bone, "length": round(L, 4) if L else None,
            "band": [lo, hi]}
    if L is None:
        return Check("WEAPON_LENGTH", "FAIL", "兵器几何为空", data)
    if not (lo <= L <= hi):
        return Check("WEAPON_LENGTH", "FAIL",
                     "矛长 %.3f m 不在 [%.2f, %.2f]" % (L, lo, hi), data)
    return Check("WEAPON_LENGTH", "PASS",
                 "矛长 %.3f m ∈ [%.2f, %.2f]" % (L, lo, hi), data)


def weapon_grip_distance(b, bone: str, limit: float = 0.04):
    """兵器顶点组到该骨 **pose head** 的最近顶点距离（m）。

    ★ 度量口径的两个关键点（漏一个这条门禁就等于没写）：
      1. 必须读**求值后**（idle 第 0 帧形变过）的网格 —— rest 坐标里兵器和手
         本来就画在一起，量 rest 永远 0；
      2. 必须按**顶点组筛点** —— 导出后是单网格，不筛就是拿整个身体去量。
    """
    import numpy as np
    if b.armature is None or bone not in b.armature.pose.bones:
        return None
    pts = _bone_cloud(b, bone)
    if pts is None or len(pts) == 0:
        return None
    hp = b.armature.matrix_world @ b.armature.pose.bones[bone].head
    d = np.sqrt(((pts - np.array([hp.x, hp.y, hp.z])) ** 2).sum(axis=1))
    return float(d.min())


def check_weapon_grip_lock(b, kind, limit: float = 0.04, enable: bool = True):
    """**WEAPON_GRIP_LOCK**：兵器必须真的在手里。

    判据：idle 第 0 帧，兵器顶点组到对应骨（weapon_R / weapon_L）世界 head 的
    **最近顶点距离 ≤ 0.04 m**。0.04 m 是"拳心能包住握把"的物理上限：
    超过它就只可能是"兵器飘在手边/挂在肘上/插在背后"。

    这条门禁是上一版"刀飘着、矛举在半空"的直接对策 —— 肉眼看渲染图只能看到
    "好像有点远"，量出来才知道是 8cm。
    """
    if not enable:
        return None
    if b.armature is None:
        return None
    rows = {}
    for bone in ("weapon_R", "weapon_L"):
        if not _has_bone_geo(b, bone):
            continue
        d = weapon_grip_distance(b, bone, limit)
        if d is not None:
            rows[bone] = round(d, 4)
    data = {"limit": limit, "bones": rows,
            "worst": max(rows.values()) if rows else None}
    if not rows:
        return Check("WEAPON_GRIP_LOCK", "PASS", "无兵器几何（跳过）", data)
    worst = max(rows.values())
    txt = " · ".join("%s %.4f m" % (k, v) for k, v in sorted(rows.items()))
    ok, msg = eval_grip(worst, limit)
    data["msg"] = msg
    if not ok:
        return Check("WEAPON_GRIP_LOCK", "FAIL",
                     "兵器没在手里：%s（门槛 %.3f m）" % (txt, limit), data)
    return Check("WEAPON_GRIP_LOCK", "PASS",
                 "握点锁 %s ≤ %.3f m" % (txt, limit), data)


# ------------------------------------------------------------------ 史莱姆专属契约

def check_slime_contract(b, glb_path):
    """**SLIME_CONTRACT**：3 骨弹性挤压 + 5 动作 + idle 中立 + 透明材质 GLB 真值。

    为什么这些必须进硬门禁（每一条都对应一次翻车）
    ------------------------------------------------------------
    1. **骨名精确**：`root / body_squash / core_float` 是三段挤压的分工边界
       （根不漂 / 壳整体压 / 内核独立浮）。多一根少一根，引擎里的挤压就散架。
    2. **动作名精确**：`idle/walk/attack/hurt/death` 是游戏侧的接线契约，
       多一个 `idle.001` 就是一条永远不会被播放的轨道。
    3. **idle 第 0 帧 = 中立 (1,1,1)**：半身特写锁死这一帧；这里一旦有挤压，
       头像和游戏里的待机就不是同一只怪（而且会连带把取景算歪）。
    4. **透明材质必须写进 GLB**：Blender 里的 `alpha` 只影响视口，
       真正进 Godot 的是 `alphaMode: BLEND` + `baseColorFactor.a` + 不写 doubleSided。
       这三条任一不成立，Forward+ 里就是"一块不透明的蓝砖"或"闪成噪点的双面壳"。
    """
    import mathutils
    problems = []
    data = {}

    # ---- 1) 骨名 ----
    names = [bn.name for bn in b.armature.data.bones] if b.armature else []
    data["bones"] = names
    if sorted(names) != sorted(SLIME_BONE_NAMES):
        problems.append("骨骼必须正好是 %s，实得 %s"
                        % ("/".join(SLIME_BONE_NAMES), "/".join(names) or "<无>"))

    # ---- 2) 动作名 ----
    acts = sorted({a.name.split(".")[0] for a in bpy.data.actions})
    data["actions"] = acts
    if acts != sorted(SLIME_ANIM_NAMES):
        problems.append("动作必须正好是 %s，实得 %s"
                        % ("/".join(SLIME_ANIM_NAMES), "/".join(acts) or "<无>"))

    # ---- 3) idle 第 0 帧中立 ----
    pb = b.armature.pose.bones.get("body_squash") if b.armature else None
    if pb is not None:
        ws.pose_armature(b.armature, ["idle"], 0.0)
        sc = [float(v) for v in pb.scale]
        lc = [float(v) for v in pb.location]
        data["idle_f0_scale"] = [round(v, 4) for v in sc]
        data["idle_f0_loc"] = [round(v, 4) for v in lc]
        if max(abs(v - 1.0) for v in sc) > 0.02:
            problems.append("idle 第 0 帧 body_squash 缩放 %s ≠ (1,1,1)"
                            % [round(v, 3) for v in sc])
        if max(abs(v) for v in lc) > 0.01:
            problems.append("idle 第 0 帧 body_squash 位移 %s ≠ 0"
                            % [round(v, 3) for v in lc])
        for p in b.armature.pose.bones:
            p.matrix_basis = mathutils.Matrix.Identity(4)
        bpy.context.view_layer.update()

    # ---- 4) GLB 材质真值（文件层）----
    j = glb_json(glb_path)
    mats = {m.get("name"): m for m in (j.get("materials") or [])}
    jelly = mats.get("主体_透明") or {}
    main = mats.get("主体") or {}
    glow = mats.get("自发光") or {}
    data["glb_materials"] = sorted(mats)

    jf = (jelly.get("pbrMetallicRoughness") or {}).get("baseColorFactor") or [1, 1, 1, 1]
    j_alpha = float(jf[3]) if len(jf) > 3 else 1.0
    j_mode = jelly.get("alphaMode", "OPAQUE")
    j_double = bool(jelly.get("doubleSided", False))
    j_rough = float((jelly.get("pbrMetallicRoughness") or {}).get("roughnessFactor", 0.5))
    data["jelly"] = {"alphaMode": j_mode, "alpha": round(j_alpha, 3),
                     "doubleSided": j_double, "roughness": round(j_rough, 3)}
    if not jelly:
        problems.append("GLB 里没有 `主体_透明` 材质")
    else:
        if j_mode != "BLEND":
            problems.append("主体_透明 alphaMode=%s（必须 BLEND）" % j_mode)
        if not (0.55 <= j_alpha <= 0.75):
            problems.append("主体_透明 alpha=%.3f 不在 0.55~0.75" % j_alpha)
        if j_double:
            problems.append("主体_透明 doubleSided=true（必须背面剔除：BLEND+双面=双向壳闪烁）")
        if abs(j_rough - 0.20) > 0.08:
            problems.append("主体_透明 roughness=%.2f ≠ 0.20" % j_rough)

    if main:
        m_mode = main.get("alphaMode", "OPAQUE")
        mf = (main.get("pbrMetallicRoughness") or {}).get("baseColorFactor") or [1, 1, 1, 1]
        m_a = float(mf[3]) if len(mf) > 3 else 1.0
        data["main"] = {"alphaMode": m_mode, "alpha": round(m_a, 3)}
        if m_mode != "OPAQUE" or abs(m_a - 1.0) > 1e-3:
            problems.append("主体 必须不透明（实得 %s / alpha=%.3f）" % (m_mode, m_a))
    else:
        problems.append("GLB 里没有 `主体` 材质")

    if glow:
        ef = [float(v) for v in (glow.get("emissiveFactor") or [0, 0, 0])]
        es = float((glow.get("extensions") or {})
                   .get("KHR_materials_emissive_strength", {})
                   .get("emissiveStrength", 1.0))
        data["glow"] = {"emissive": [round(v, 3) for v in ef], "strength": round(es, 2)}
        if max(ef) <= 1e-4:
            problems.append("自发光 emissiveFactor 全 0（进引擎不起辉）")
        if not (2.6 - 1e-3 <= es <= 4.2 + 1e-3):
            problems.append("自发光强度 %.2f 不在 2.6~4.2" % es)
    else:
        problems.append("GLB 里没有 `自发光` 材质")

    if problems:
        return Check("SLIME_CONTRACT", "FAIL", "；".join(problems), data)
    return Check("SLIME_CONTRACT", "PASS",
                 "3 骨（root/body_squash/core_float）· 5 动作 · idle f0 中立 · "
                 "壳 BLEND a=%.2f 背面剔除 r=%.2f · 自发光 ×%.1f"
                 % (j_alpha, j_rough, data.get("glow", {}).get("strength", 0.0)), data)


# ------------------------------------------------------------------ 4 格对照表
def _panel_shot(kind, idx):
    """四格机位表。单位走英雄特写，建筑走俯视全景。"""
    unit_like = kind in ("unit", "gnoll", "cavalry", "slime")
    if unit_like:
        return {
            0: dict(focal=65.0, az=-45.0, pitch=18.0, fill=0.86, axis="yrange",
                    target_z=0.62, z_lo=0.0, tag="1 45° 英雄特写"),
            1: dict(focal=31.0, az=-34.0, pitch=42.0, fill=0.52, axis="yrange",
                    target_z=0.55, z_lo=0.0, tag="2 42° 战斗机位 18m"),
            2: dict(focal=26.0, az=-28.0, pitch=58.0, fill=0.52, axis="yrange",
                    target_z=0.50, z_lo=0.0, tag="3 58° 规划机位 32m"),
        }[idx]
    return {
        0: dict(focal=52.0, az=40.0, pitch=24.0, fill=0.84, axis="max",
                target_z=0.50, z_lo=0.0, tag="1 40° 英雄视角"),
        1: dict(focal=35.0, az=34.0, pitch=42.0, fill=0.62, axis="max",
                target_z=0.50, z_lo=0.0, tag="2 42° 战斗机位 18m"),
        2: dict(focal=28.0, az=30.0, pitch=58.0, fill=0.58, axis="max",
                target_z=0.50, z_lo=0.0, tag="3 58° 规划机位 32m"),
    }[idx]


def _place_camera(cam, objs, shot, res):
    mn, mx = ws.world_bbox(objs, z_lo=shot["z_lo"] if shot.get("bust") else None)
    if shot["axis"] == "y":
        target = Vector((0.0, 0.0, mn.z + (mx.z - mn.z) * shot["target_z"]))
    else:
        target = Vector(((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5,
                         mn.z + (mx.z - mn.z) * shot["target_z"]))
    cam.data.lens = shot["focal"]
    pts = ws.sample_points(objs, 1400, z_lo=shot["z_lo"] if shot.get("bust") else None) \
        or ws.bbox_corners(mn, mx)
    dist = ws.solve_frame(cam, pts, target, shot["az"], shot["pitch"],
                          shot["fill"], res, res, axis=shot["axis"])
    if shot["axis"] in ("y", "yrange", "max"):
        ws.center_vertical(cam, pts, res, res)
    return dist


def render_sheet(b, kind, faction, out_qc, result, metrics, ref_path, soft, size=400):
    """四格 1600×480：三视角 + 一格 1m 格基准对照。"""
    res = size * 2
    ws.build_world()
    ws.build_light_rig(faction)
    cam = ws.make_camera("QC机位", 65.0, res, res)
    ws.setup_render(res, res, 48, exposure=-0.05)

    panels = []
    tags = []
    import tempfile
    tmpdir = os.path.join(tempfile.gettempdir(), "wi_qc_raw")
    os.makedirs(tmpdir, exist_ok=True)

    for i in range(3):
        shot = _panel_shot(kind, i)
        _place_camera(cam, _mesh_objs(b), shot, res)
        p = os.path.join(tmpdir, "p%d.png" % (i + 1))
        ws.render_to(p)
        panels.append(p)
        tags.append(shot["tag"])

    # 第 4 格：1m 格地板 + 同框参考件（真尺寸对比，不许缩放）
    ref_label = "步兵"
    if ref_path:
        ref_label = os.path.basename(ref_path).replace("_手游_近.glb", "").replace(".glb", "")
    shot4 = dict(focal=50.0, az=-36.0, pitch=16.0, fill=0.80, axis="max",
                 target_z=0.5, z_lo=0.0, tag="4 并排比例对照（基准：%s）" % ref_label)
    ref = os.path.abspath(ref_path) if ref_path else ""
    if ref and os.path.exists(ref):
        before = set(bpy.context.scene.objects)
        bpy.ops.import_scene.gltf(filepath=ref)
        # ★ 只清**这次导入**带进来的探针：顺手清全场景会把 QC 相机和三点光删掉
        fresh = [o for o in bpy.context.scene.objects if o not in before]
        for o in list(fresh):
            if o.type in {'CAMERA', 'LIGHT'} or ws._is_junk(o):
                bpy.data.objects.remove(o, do_unlink=True)
                fresh.remove(o)
        rm = [o for o in fresh if o.type == 'MESH']
        cand = _mesh_objs(b)
        rmn, rmx = ws.world_bbox(rm)
        cmn, cmx = ws.world_bbox(cand)
        cw, rw = cmx.x - cmn.x, rmx.x - rmn.x
        gap = max(cw, rw) * 0.5
        # 参考件中心推到候选件右边：二者并排、都贴地
        want_cx = (cmx.x + cmn.x) * 0.5 + gap + rw * 0.5 + cw * 0.5
        dx = want_cx - (rmn.x + rmx.x) * 0.5
        for r in [o for o in fresh if o.parent is None or o.parent not in fresh]:
            r.location = Vector(r.location) + Vector((dx, 0.0, 0.0))
        bpy.context.view_layer.update()
        ref_shown = True
    else:
        ref_shown = False
        if ref:
            print("[WARN] 参考件不存在：%s" % ref)

    objs4 = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    # ★ SPEC 补丁：不再铺 1m 格地板。规范禁止任何程序化地面/地景，
    #   比例对照靠"并排站基准件"本身来读，不靠地板格子。
    frame_objs = objs4
    _place_camera(cam, frame_objs, shot4, res)
    p4 = os.path.join(tmpdir, "p4.png")
    ws.render_to(p4)
    panels.append(p4)
    tags.append(shot4["tag"] if ref_shown else "4 并排对照（缺基准件）")

    m = metrics
    if m.get("budget") is None:
        tri_hud = "Tris %d (info)" % m["tris"]
    else:
        tri_hud = "Tris %d/%d" % (m["tris"], m["budget"])
    hud = "%s | %s | %.2f×%.2f×%.2fm | Team %.1f%% | Bones %d | Anims %d" % (
        os.path.basename(b.source), tri_hud,
        m["size"][0], m["size"][1], m["size"][2], m["team_pct"], m["bones"], m["anims"])
    if soft and m.get("budget") is not None:
        hud += " | SOFT"
    ok = result == "PASS"
    pal = ws.faction_palette(faction)
    ws.composite({
        "mode": "sheet", "dst": out_qc, "w": 1600, "h": 480, "hud": 80,
        "panels": panels, "tags": tags,
        "hud_text": hud, "pass": ok,
        "bg": "#12151C", "bar": "#1A1F29", "fg": "#E8EDF5", "accent": "#D9B55C",
        "divider": "#2A3240", "panel_top": "#2E3644", "panel_bottom": "#141820",
        "ok_color": "#3FA35C", "fail_color": "#C8433B",
    })
    return out_qc


def check_delivery_name(glb_path, kind):
    """ART_04 正式命名门禁：<建筑名>/<建筑名>.glb，禁止历史后缀。"""
    if kind not in BUILDING_KINDS:
        return None
    p = Path(glb_path)
    stem, parent = p.stem, p.parent.name
    bad_tokens = ("_手游_", "_低模", "_桌面", "_展示", "_图标", "_LOD", "_R1", "_R2", "_R3",
                  "_最终版", "星", "_最终", "_final", "_old", "_bak")
    probs = []
    if stem != parent:
        probs.append("文件名 %s 与目录名 %s 不一致（正式名必须=<建筑名>.glb）" % (p.name, parent))
    for tok in bad_tokens:
        if tok.lower() in stem.lower():
            probs.append("文件名含历史后缀 %s" % tok)
    if probs:
        return Check("DELIVERY_NAME", "FAIL", "；".join(probs), {"stem": stem, "parent": parent})
    return Check("DELIVERY_NAME", "PASS", "正式命名 %s/%s" % (parent, p.name), {"stem": stem, "parent": parent})


# ------------------------------------------------------------------ 主流程

def run(glb, kind, out_qc, report_json, soft=False, ref=None, strict=False,
        inject=None, no_sheet=False, normalize=False, expect_shield=False,
        expect_weapon_len=None, grip_lock=0.04, no_grip_lock=False):
    glb = os.path.abspath(glb)
    if not os.path.exists(glb):
        print("[FAIL] 文件不存在：%s" % glb)
        return 2
    kind = kind or ws.infer_kind(glb)
    # ★ SPEC 补丁：把 unit_mc / gnoll_war / ... 这类精确类别名翻成原版的分族 kind
    cat = kind if kind in CATEGORY_SPEC else None
    if cat:
        kind = CATEGORY_SPEC[cat]["kind"]
    faction = ws.infer_faction(glb)
    inject = inject or {}

    ws.reset_scene()
    b = ws.import_bundle(glb)
    if not b.meshes:
        print("[FAIL] 没有可用网格：%s" % glb)
        return 1

    if normalize:
        # ★ SPEC 补丁：管线内部对导入件做平面/去细分规范化后再判，
        #   等价于"出图前已经压实过"。默认关 —— 默认口径是"你交什么我量什么"。
        n_flat = 0
        n_sub = 0
        for o in b.meshes:
            if o.type != 'MESH':
                continue
            for m in list(o.modifiers):
                if m.type == "SUBSURF":
                    o.modifiers.remove(m)
                    n_sub += 1
            for p_ in o.data.polygons:
                if p_.use_smooth:
                    p_.use_smooth = False
                    n_flat += 1
        print("[NORMALIZE] 去细分 %d 个 · 压平 %d 个面" % (n_sub, n_flat), flush=True)

    if inject:
        print("[INJECT] %s（测试注入：过门禁的是给定值，不是实测值）"
              % json.dumps(inject, ensure_ascii=False), flush=True)

    checks = [
        check_tri(b, kind, soft, strict, inject),
        check_origin(b, kind, soft, strict, inject),
        check_scale(b),
        check_material(b, kind, soft, strict, inject),
        check_rig(b, kind, soft),
        check_junk(b, glb),
        check_style(b, glb, kind=kind, cat=cat),
    ]
    # 原版 6 项保持在前（metrics 按下标取），本任务的精确类别检查追加在后
    if cat:
        checks.append(check_spec(b, cat))
    cdel = check_delivery_name(glb, kind)
    if cdel is not None:
        checks.append(cdel)
    # ★ ART_03：建筑 NORMAL 属性（GLB 文件层 + 回读平面角法线）
    cnorm = check_normal_attribute(b, glb, kind)
    if cnorm is not None:
        checks.append(cnorm)
    # ★ Batch 2.3：史莱姆的三槽 / 3 骨 / 5 动作 / idle 中立 / 透明材质 GLB 真值
    if cat == "slime_mc":
        checks.append(check_slime_contract(b, glb))

    # ★ 姿态门禁：必须在 idle 第 0 帧上量 —— rest 姿态下这些项永远是对的。
    ws.pose_armature(b.armature, ["idle"], 0.0)
    cs = check_shield_upright(b, kind, expect_shield)
    if cs is not None:
        checks.append(cs)
    cw = check_weapon_len(b, kind, expect_weapon_len)
    if cw is not None:
        checks.append(cw)
    # ★ Batch 2.2-R：兵器必须真的握在手里（近顶点距 ≤ grip_lock）
    cg = check_weapon_grip_lock(b, kind, grip_lock, not no_grip_lock)
    if cg is not None:
        checks.append(cg)
    # ★ Batch 2.2：豺狼人专属 —— 吻部不许插胸（idle f0 + roar 中段）
    ch = check_gnoll_head_clear(b, kind)
    if ch is not None:
        checks.append(ch)
    # --strict：把剩余的"建议项"（舒适区提示、骨骼命名约定）一并升级成硬门禁
    if strict:
        for c in checks:
            if c.status == "WARN" and c.advisory:
                c.status = "FAIL"
                c.line = c.line + "（--strict 升级为硬门禁）"
                c.advisory = False
    fails = [c for c in checks if c.status == "FAIL"]
    warns = [c for c in checks if c.status == "WARN"]
    result = "FAIL" if fails else "PASS"

    for c in checks:
        tag = c.status
        print("[%s] %-22s %s" % (tag, c.id, c.line), flush=True)
    print("QC %s %d 通过 / %d 警告 / %d 失败 · %s · kind=%s"
          % (result, len(checks) - len(fails) - len(warns), len(warns), len(fails),
             os.path.basename(glb), kind), flush=True)

    size = b.size
    # 量完姿态门禁先把骨架复位，metrics 沿用 rest 口径（与 ORIGIN_GROUND 一致）
    from mathutils import Matrix as _M
    if b.armature:
        for pb in b.armature.pose.bones:
            pb.matrix_basis = _M.Identity(4)
        bpy.context.view_layer.update()
    fc = footprint_center(b, 1.0 if kind in ("tower", "building") else 0.08)
    tri_n = tri_count(b)
    tri_cap = tri_budget(kind)
    metrics = {
        "tris": tri_n, "budget": tri_cap,
        "tri_policy": "informational" if tri_cap is None else "hard_cap",
        "size": [round(size.x, 3), round(size.y, 3), round(size.z, 3)],
        "min_z": round(b.mn.z, 4),
        "center_foot": [round(fc.x, 3), round(fc.y, 3)],
        "bones": len(b.armature.data.bones) if b.armature else 0,
        "anims": len(b.actions), "team_pct": checks[3].data.get("team_area_pct", 0.0),
        "blended": checks[4].data.get("blended", 0),
        "islands": checks[5].data.get("clusters", 0),
        "max_island_gap": checks[5].data.get("max_gap", 0.0),
        "injected": inject or None,
    }

    sheet_ok = False
    if no_sheet:
        print("[SKIP] 不渲 4 格对照表（--no_sheet）", flush=True)
    else:
        try:
            # ★ SPEC：四宫格必须是**全身 idle 第 0 帧、兵器与盾都在**。
            ws.pose_armature(b.armature, ["idle"], 0.0)
            render_sheet(b, kind, faction, out_qc, result, metrics,
                         ref or REF_DEFAULT.get(kind), soft)
            sheet_ok = os.path.exists(out_qc)
            print("[SHEET] %s" % out_qc, flush=True)
        except Exception as exc:
            print("[FAIL] 4 格对照表渲染失败：%s" % exc, flush=True)
            import traceback
            traceback.print_exc()

    if report_json:
        os.makedirs(os.path.dirname(os.path.abspath(report_json)) or ".", exist_ok=True)
        rep = {
            "tool": "wi_qc_validator", "version": 2, "spec": SPEC_ID,
            "blender": bpy.app.version_string,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "glb": glb, "kind": kind, "faction": faction,
            "soft_budget": soft, "strict": strict, "inject": inject or None,
            "result": result, "metrics": metrics,
            "checks": [c.as_dict() for c in checks],
            "sheet": out_qc if sheet_ok else None,
        }
        with open(report_json, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
        print("[REPORT] %s" % report_json, flush=True)

    return 0 if result == "PASS" else 1


# ------------------------------------------------------------------ 自检（反着验）

def self_test() -> int:
    """把阈值两头的正反例跑一遍：**故意用错的一组**必须判负，用对的一组必须判正。

    这就是"反着验"落到代码里的样子 —— 门禁改坏了，这里立刻红。
    """
    def mini_glb(with_normal=True, count=3, comp=5126, typ="VEC3",
                 vecs=None, n_count=None):
        """最小 GLB JSON+BIN，供 NORMAL_ATTRIBUTE 纯函数自检。"""
        if vecs is None:
            vecs = [(0.0, 0.0, 1.0)] * count
        raw = b"".join(struct.pack("<3f", *v) for v in vecs)
        pos_raw = b"".join(struct.pack("<3f", float(i), 0.0, 0.0)
                           for i in range(count))
        bin_data = pos_raw + raw
        attrs = {"POSITION": 0}
        accs = [{"bufferView": 0, "componentType": 5126,
                 "count": count, "type": "VEC3"}]
        bvs = [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos_raw)}]
        if with_normal:
            attrs["NORMAL"] = 1
            bvs.append({"buffer": 0, "byteOffset": len(pos_raw),
                        "byteLength": len(raw)})
            accs.append({"bufferView": 1, "componentType": comp,
                         "count": count if n_count is None else n_count,
                         "type": typ})
        j = {"asset": {"version": "2.0"},
             "meshes": [{"name": "mini",
                         "primitives": [{"attributes": attrs}]}],
             "accessors": accs, "bufferViews": bvs}
        return j, bin_data

    pol_ok = json.dumps({"schema": "WAR_ISLAND_ART_03",
                         "subdivision_used": False, "subdivision_level": 0,
                         "normals_exported": True})
    pol_sub = json.dumps({"schema": "WAR_ISLAND_ART_03",
                          "subdivision_used": True, "subdivision_level": 1,
                          "normals_exported": True})
    pol_lvl = json.dumps({"schema": "WAR_ISLAND_ART_03",
                          "subdivision_used": False, "subdivision_level": 1,
                          "normals_exported": True})
    pol_nrm = json.dumps({"schema": "WAR_ISLAND_ART_03",
                          "subdivision_used": False, "subdivision_level": 0,
                          "normals_exported": False})
    pol_a4_ok = json.dumps({"schema": "WAR_ISLAND_ART_04",
                            "delivery_standard": "BUILDING_DELIVERY_V2.2",
                            "subdivision_used": False, "subdivision_level": 0,
                            "normals_exported": True, "ground_platform": False})
    pol_a4_platform = json.dumps({"schema": "WAR_ISLAND_ART_04",
                                  "delivery_standard": "BUILDING_DELIVERY_V2.2",
                                  "subdivision_used": False, "subdivision_level": 0,
                                  "normals_exported": True, "ground_platform": True})
    pol_a4_std = json.dumps({"schema": "WAR_ISLAND_ART_04",
                             "subdivision_used": False, "subdivision_level": 0,
                             "normals_exported": True, "ground_platform": False})

    cases = [
        # (说明, 实际值, 期望)
        ("tri 3356/unit 过", eval_tri(3356, "unit", False)[0], True),
        ("tri 17440/building → PASS(informational)", eval_tri(17440, "building", False)[1], "PASS"),
        ("tri 17440/building 无上限", tri_budget("building"), None),
        ("tri 50000/building → PASS(informational)", eval_tri(50000, "building", False)[1], "PASS"),
        ("tri 50000/building ok", eval_tri(50000, "building", False)[0], True),
        ("tri 17440/building_new → PASS", eval_tri(17440, "building_new", False)[0], True),
        ("tri 17440/unit 判死", eval_tri(17440, "unit", False)[0], False),
        ("tri 17440/unit --soft 不宽限", eval_tri(17440, "unit", True)[0], False),
        ("tri 5000/tower 判死", eval_tri(5000, "tower", False)[0], False),
        ("tri 5000/tower --soft 宽限 WARN", eval_tri(5000, "tower", True)[1], "WARN"),
        ("tri 17440/slime 判死", eval_tri(17440, "slime", False)[0], False),

        ("策略 合法/building_new → PASS", eval_building_policy(pol_ok, True)[0], "PASS"),
        ("策略 subdivision_used=true → FAIL", eval_building_policy(pol_sub, True)[0], "FAIL"),
        ("策略 subdivision_level=1 → FAIL", eval_building_policy(pol_lvl, False)[0], "FAIL"),
        ("策略 normals_exported=false → FAIL", eval_building_policy(pol_nrm, True)[0], "FAIL"),
        ("策略 缺失/building_new → FAIL", eval_building_policy(None, True)[0], "FAIL"),
        ("策略 缺失/旧 building → SKIP", eval_building_policy(None, False)[0], "SKIP"),
        ("策略 非法 JSON → FAIL", eval_building_policy("{bad", True)[0], "FAIL"),
        ("策略 ART_04 合法 → PASS", eval_building_policy(pol_a4_ok, True)[0], "PASS"),
        ("策略 ART_04 ground_platform=true → FAIL", eval_building_policy(pol_a4_platform, True)[0], "FAIL"),
        ("策略 ART_04 缺 delivery_standard → FAIL", eval_building_policy(pol_a4_std, True)[0], "FAIL"),
        ("命名 骑士营/骑士营.glb → PASS", check_delivery_name("x/骑士营/骑士营.glb", "building_new").status, "PASS"),
        ("命名 骑士营/骑士营_手游_近.glb → FAIL", check_delivery_name("x/骑士营/骑士营_手游_近.glb", "building_new").status, "FAIL"),

        ("NORMAL 齐全且单位 → PASS", eval_normals_payload(*mini_glb())[0], True),
        ("NORMAL 缺失 → FAIL", eval_normals_payload(*mini_glb(with_normal=False))[0], False),
        ("NORMAL count≠POSITION → FAIL", eval_normals_payload(*mini_glb(n_count=2))[0], False),
        ("NORMAL 非 VEC3 → FAIL", eval_normals_payload(*mini_glb(typ="VEC2"))[0], False),
        ("NORMAL 非 FLOAT → FAIL", eval_normals_payload(*mini_glb(comp=5123))[0], False),
        ("NORMAL 零向量 → FAIL", eval_normals_payload(*mini_glb(vecs=[(0.0, 0.0, 0.0)] * 3))[0], False),
        ("NORMAL NaN → FAIL", eval_normals_payload(*mini_glb(vecs=[(float("nan"), 0.0, 1.0)] * 3))[0], False),

        ("落地 0.0014/unit 过", eval_origin(0.0014, 0.024, 0.151, "unit")[0], True),
        ("落地 +0.05/unit 飘 → 判死", eval_origin(0.05, 0.0, 0.0, "unit")[0], False),
        ("落地 -0.05/unit 陷 → 判死", eval_origin(-0.05, 0.0, 0.0, "unit")[0], False),
        ("脚底中心 0.30/unit → 判死", eval_origin(0.0, 0.0, 0.30, "unit")[0], False),
        ("脚底中心 0.25/unit 边界过", eval_origin(0.0, 0.0, 0.25, "unit")[0], True),
        ("落地 0.000/building 齐平过", eval_origin(0.0, -3.7, 4.8, "building")[0], True),
        ("落地 -0.05/building 裙边过", eval_origin(-0.05, 0.0, 0.0, "building")[0], True),
        ("落地 +0.05/building 飘 → 判死", eval_origin(0.05, 0.0, 0.0, "building")[0], False),
        ("落地 0.000/building_new 齐平过（不按单兵中心）", eval_origin(0.0, 4.9, 0.5, "building_new")[0], True),
        ("落地 +0.05/building_new 飘 → 判死", eval_origin(0.05, 0.0, 0.0, "building_new")[0], False),

        ("队伍色 0.02/unit → 判死", eval_team_area(0.02, "unit")[0], False),
        ("队伍色 0.169/unit 过", eval_team_area(0.169, "unit")[0], True),
        ("队伍色 0.24/unit → 判死", eval_team_area(0.24, "unit")[0], False),
        ("队伍色 0.02/slime 豁免", eval_team_area(0.02, "slime")[0], True),

        ("槽 主体+team/unit 过", eval_slots({"主体", "team"}, "unit")[0], True),
        ("槽 M_team/unit → 判死", eval_slots({"主体", "M_team"}, "unit")[0], False),
        ("槽缺 team/unit → 判死", eval_slots({"主体"}, "unit")[0], False),
        ("槽 三槽齐/slime 过", eval_slots({"主体", "主体_透明", "自发光"}, "slime")[0], True),
        ("槽 缺 主体_透明/slime → 判死", eval_slots({"主体", "自发光"}, "slime")[0], False),
        ("槽 混 team/slime → 判死", eval_slots({"主体", "主体_透明", "自发光", "team"}, "slime")[0], False),

        ("握点 0.028/0.04 过", eval_grip(0.028, 0.04)[0], True),
        ("握点 0.040/0.04 边界过", eval_grip(0.040, 0.04)[0], True),
        ("握点 0.079/0.04 飘 → 判死", eval_grip(0.079, 0.04)[0], False),
    ]
    bad = 0
    for label, got, want in cases:
        ok = (got == want)
        if not ok:
            bad += 1
        print("[%s] self_test  %-34s 期望 %s 实得 %s"
              % ("OK" if ok else "FAIL", label, want, got), flush=True)
    print("SELF_TEST %s %d 通过 / %d 失败"
          % ("PASS" if not bad else "FAIL", len(cases) - bad, bad), flush=True)
    return 0 if not bad else 1


def _parse():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opt = {"glb": None, "kind": None, "out_qc": None, "report_json": None,
           "soft": False, "ref": None, "strict": False, "inject": {},
           "no_sheet": False, "self_test": False, "expect_shield": False,
           "expect_weapon_len": None, "grip_lock": 0.04, "no_grip_lock": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--glb":
            opt["glb"] = argv[i + 1]; i += 2
        elif a in ("--kind", "--category"):
            opt["kind"] = argv[i + 1]; i += 2
        elif a == "--grip_lock":
            opt["grip_lock"] = float(argv[i + 1]); i += 2
        elif a == "--no_grip_lock":
            opt["no_grip_lock"] = True; i += 1
        elif a == "--expect_weapon_len":
            lo, _, hi = argv[i + 1].partition(",")
            opt["expect_weapon_len"] = (float(lo), float(hi or lo)); i += 2
        elif a == "--expect_shield":
            opt["expect_shield"] = True; i += 1
        elif a == "--out_qc":
            opt["out_qc"] = argv[i + 1]; i += 2
        elif a == "--report_json":
            opt["report_json"] = argv[i + 1]; i += 2
        elif a == "--ref":
            opt["ref"] = argv[i + 1]; i += 2
        elif a == "--inject":
            k, _, v = argv[i + 1].partition("=")
            opt["inject"][k.strip()] = float(v)
            i += 2
        elif a == "--soft_budget":
            opt["soft"] = True; i += 1
        elif a == "--strict":
            opt["strict"] = True; i += 1
        elif a == "--no_sheet":
            opt["no_sheet"] = True; i += 1
        elif a == "--normalize":
            opt["normalize"] = True; i += 1
        elif a == "--self_test":
            opt["self_test"] = True; i += 1
        elif a in ("-h", "--help"):
            print(__doc__)
            return None
        else:
            print("[WARN] 未知参数 %s" % a, flush=True); i += 1
    return opt


def main() -> int:
    opt = _parse()
    if opt is None:
        return 0
    if opt["self_test"]:
        return self_test()
    if not opt["glb"]:
        print("[FAIL] 需要 --glb <path>", flush=True)
        return 2
    out_qc = opt["out_qc"] or os.path.join(
        ws.QA_ROOT, "qc", os.path.splitext(os.path.basename(opt["glb"]))[0] + "_1600x480.png")
    return run(opt["glb"], opt["kind"], os.path.abspath(out_qc),
               os.path.abspath(opt["report_json"]) if opt["report_json"] else None,
               opt["soft"], opt["ref"], opt["strict"], opt["inject"], opt["no_sheet"],
               opt.get("normalize", False), opt["expect_shield"],
               opt["expect_weapon_len"], opt["grip_lock"], opt["no_grip_lock"])


if __name__ == "__main__":
    sys.exit(main())
