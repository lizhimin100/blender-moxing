# -*- coding: utf-8 -*-
"""wi_rig_utils.py —— 战争原岛 「骨架借壳 + 调色板材质 + 刚绑 + 干净导出」核心库。

运行环境：Blender 5.2.2 LTS 内置 Python（`import bpy`）。纯库，不含 CLI。

============================================================================
三条必须记住的现场事实（2026-12 在 Blender 5.2.2 LTS 实测，不是推测）
============================================================================
1. **80 面 Icosphere 探针**
   glTF 导入器会把骨骼自定义形状做成一个名为 `Icosphere` 的网格：
   80 个三角面 / 42 顶点 / 0 材质 / 0 顶点组 / 半径 1，挂在世界原点。
   它会把真实包围盒撑成 ±1.0（实测步兵 min_z=-1.0、dims[1]=2.0），
   所以 **必须"先剥探针，再算包围盒/面数"**。判据就是规范给的两条：
   0 材质 且 0 顶点组（不靠名字，名字会被 .001 后缀污染）。

2. **NLA 全 muted 也能导出动画**
   5 个 Donor 的 NLA 轨道全部 mute=True。实测 4 种组合
   （NLA_TRACKS/ACTIONS × mute/unmute）回读都是 12 条动画 / 25 根骨骼，
   字节数几乎一致。→ 不要为了导出动画去改 Donor 的 mute 状态，改了是污染。

3. **渲染引擎名**
   5.x 里是 `BLENDER_EEVEE`，`BLENDER_EEVEE_NEXT` 已经不存在（设了会抛 enum 错）。

============================================================================
朝向约定（全项目统一）
============================================================================
建模期模型面朝 **+Y**；`export_yup=True` 导出后引擎里朝 **-Z**。
因为 glTF 的 Y-up 转换是 (x, y, z)_blender -> (x, z, -y)_gltf，
Blender 的 +Y 正好落到引擎的 -Z。任何灯光/相机"正面"都以 +Y 为准。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import bpy
import bmesh
import mathutils
from mathutils import Matrix, Vector

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

#: 合法材质槽名（顺序即槽位顺序）。新资产只准用这四个。
MAT_MAIN = "主体"
MAT_TEAM = "team"
MAT_TRIM = "team_trim"
MAT_GLOW = "自发光"
CANON_MATS = (MAT_MAIN, MAT_TEAM, MAT_TRIM, MAT_GLOW)

#: 队色标准值（联盟）。失落帝国换成 #743A2E / #A99578。
TEAM_BLUE = "#2E5FB4"
TRIM_GOLD = "#F1CD79"

#: 主体材质的面相（哑光微缩模型）。规范区间 0.65~0.78，取中值偏上。
MAIN_ROUGH = 0.72
TEAM_ROUGH = 0.56
TRIM_ROUGH = 0.44
TRIM_METAL = 0.10

#: 自发光强度区间（PC Forward+ 起辉）
GLOW_MIN, GLOW_MAX = 1.4, 6.0

#: 探针判据
PROBE_MAX_TRIS = 120  # 80 面是标准值，留一点余量以防导入器换形状


# ---------------------------------------------------------------------------
# 场景 / 选择 基础工具
# ---------------------------------------------------------------------------

def ensure_object_mode() -> None:
    """把交互状态踢回 OBJECT，避免 ops 在 EDIT/POSE 下静默失败。"""
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
    except Exception:
        pass


def clean_scene() -> None:
    """清空场景但**不**重置偏好设置。

    禁止用 `wm.read_factory_settings()` 做清场：它会顺手重置插件，
    把 DSH 桥接的 server 对象一起清掉、端口再也连不上（项目里踩过两次）。
    """
    ensure_object_mode()
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials,
                 bpy.data.actions, bpy.data.cameras, bpy.data.lights,
                 bpy.data.images, bpy.data.node_groups):
        for item in list(coll):
            try:
                coll.remove(item, do_unlink=True)
            except Exception:
                pass


def select_only(objs) -> None:
    ensure_object_mode()
    for ob in bpy.data.objects:
        ob.select_set(False)
    objs = list(objs)
    for ob in objs:
        ob.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


# ---------------------------------------------------------------------------
# 颜色
# ---------------------------------------------------------------------------

def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_rgba(hex_str: str, alpha: float = 1.0) -> tuple:
    """`#RRGGBB` -> 线性空间 RGBA（Blender 材质要线性值）。"""
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError("非法颜色：%r（要 #RRGGBB）" % (hex_str,))
    r, g, b = (int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (_srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b), alpha)


# ---------------------------------------------------------------------------
# 探针剥离
# ---------------------------------------------------------------------------

def find_import_probes() -> list:
    """找出 glTF 导入器塞进来的骨骼自定义形状探针。

    判据（规范原文）：0 材质 **且** 0 顶点组。再加两条保险：
    必须是 MESH、面数 <= PROBE_MAX_TRIS。这样不会误杀真正的无材质部件。
    """
    out = []
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH":
            continue
        if len(ob.material_slots) != 0:
            continue
        if len(ob.vertex_groups) != 0:
            continue
        if len(ob.data.polygons) > PROBE_MAX_TRIS:
            continue
        out.append(ob)
    return out


def strip_import_probe(verbose: bool = True) -> list:
    """剥掉探针，返回被删掉的物体名列表。必须在算包围盒之前调用。"""
    probes = find_import_probes()
    names = [ob.name for ob in probes]
    for ob in probes:
        bpy.data.objects.remove(ob, do_unlink=True)
    if verbose and names:
        print("[wi_rig] 剥离导入探针：%s" % ", ".join(names))
    return names


# ---------------------------------------------------------------------------
# 度量
# ---------------------------------------------------------------------------

def tris_of(ob) -> int:
    if ob.type != "MESH":
        return 0
    me = ob.data
    if not me.loop_triangles:
        me.calc_loop_triangles()
    elif len(me.loop_triangles) == 0:
        me.calc_loop_triangles()
    return len(me.loop_triangles)


def total_tris(objs) -> int:
    return sum(tris_of(o) for o in objs if o.type == "MESH")


def iter_world_verts(objs, evaluated: bool = True):
    """逐顶点吐世界坐标。`evaluated=True` 时吃修改器/骨骼形变后的结果。"""
    dg = bpy.context.evaluated_depsgraph_get() if evaluated else None
    for ob in objs:
        if ob.type != "MESH":
            continue
        src = ob.evaluated_get(dg) if evaluated else ob
        me = src.to_mesh()
        mw = ob.matrix_world
        for v in me.vertices:
            yield mw @ v.co
        src.to_mesh_clear()


def compute_bounds(objs, evaluated: bool = True):
    """真实顶点包围盒。返回 (lo, hi) 两个 Vector；无网格返回 None。"""
    lo = Vector((1e18, 1e18, 1e18))
    hi = Vector((-1e18, -1e18, -1e18))
    n = 0
    for w in iter_world_verts(objs, evaluated=evaluated):
        for i in range(3):
            if w[i] < lo[i]:
                lo[i] = w[i]
            if w[i] > hi[i]:
                hi[i] = w[i]
        n += 1
    if n == 0:
        return None
    return lo, hi


def bounds_info(objs, evaluated: bool = True) -> dict:
    bb = compute_bounds(objs, evaluated=evaluated)
    if bb is None:
        return {}
    lo, hi = bb
    return {
        "lo": list(lo),
        "hi": list(hi),
        "dims": [hi[i] - lo[i] for i in range(3)],
        "min_z": lo[2],
        "max_z": hi[2],
        "center_xy": [(lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0],
    }


def visible_area_by_material(objs, down_threshold: float = -0.05) -> dict:
    """按材质名统计**可见面积**。

    "可见"口径沿用项目既有约定：法线朝下（n.z < -0.05）的面不计入分母。
    这条口径是为了修掉「底座 1 m² 的朝下底面把平顶建筑队色占比稀释掉」的老问题。
    返回 {材质名: 面积}，另带一个 "__total__" 键。
    """
    out = {}
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in objs:
        if ob.type != "MESH":
            continue
        src = ob.evaluated_get(dg)
        me = src.to_mesh()
        mw = ob.matrix_world
        nmat = mw.to_3x3().inverted_safe().transposed()
        slots = [ms.material.name if ms.material else "<none>"
                 for ms in ob.material_slots]
        for poly in me.polygons:
            n = (nmat @ poly.normal)
            if n.length > 1e-9:
                n.normalize()
            if n.z < down_threshold:
                continue
            idx = poly.material_index
            name = slots[idx] if idx < len(slots) else "<none>"
            out[name] = out.get(name, 0.0) + poly.area
        src.to_mesh_clear()
    out["__total__"] = sum(v for k, v in out.items() if k != "__total__")
    return out


def team_ratio(objs) -> float:
    """队色（team + team_trim）可见面积占比，0~1。"""
    a = visible_area_by_material(objs)
    tot = a.get("__total__", 0.0)
    if tot <= 1e-12:
        return 0.0
    return (a.get(MAT_TEAM, 0.0) + a.get(MAT_TRIM, 0.0)) / tot


def rigid_weight_report(objs) -> dict:
    """单骨刚性蒙皮体检。

    返回 {"verts": 总顶点数, "blended": 混合权重点数, "multi": 多骨点数,
          "nonunit": 权重不为 1.0 的点数, "unskinned": 无任何权重的点数}
    全部为 0（unskinned 在建筑上应为全部）才算 100% 刚性。
    """
    rep = {"verts": 0, "blended": 0, "multi": 0, "nonunit": 0, "unskinned": 0}
    for ob in objs:
        if ob.type != "MESH":
            continue
        for v in ob.data.vertices:
            rep["verts"] += 1
            ws = [g.weight for g in v.groups if g.weight > 1e-6]
            if not ws:
                rep["unskinned"] += 1
                continue
            if len(ws) > 1:
                rep["multi"] += 1
            if len(ws) > 1 and abs(sum(ws) - 1.0) > 1e-6:
                rep["blended"] += 1
            elif len(ws) == 1 and abs(ws[0] - 1.0) > 1e-6:
                rep["nonunit"] += 1
    return rep


def reset_pose(arm_obj) -> None:
    """把骨架强行拉回静止姿态（这才是真正的 rest）。

    只做"静音 NLA + 清 active action"**不够**：pose bone 的 `matrix_basis` 是
    持久状态，摘掉 action 之后骨头会停在最后一帧的位置上，一动不动。
    实测漏了这一步，假人被 walk 的第 1 帧压到地下 65 mm，接地门禁直接误判。
    """
    if arm_obj is None or arm_obj.type != "ARMATURE":
        return
    ad = arm_obj.animation_data
    if ad:
        for t in ad.nla_tracks:
            t.mute = True
        try:
            ad.action = None
        except Exception:
            pass
        try:
            ad.action_slot = None
        except Exception:
            pass
    ident = Matrix.Identity(4)
    for pb in arm_obj.pose.bones:
        try:
            pb.matrix_basis = ident
        except Exception:
            pb.location = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()


def bone_pose_delta(arm_obj, bone_name: str, action_name: str = "idle",
                    frame: int = 0) -> Matrix:
    """量出某骨在**指定动作第 frame 帧**的形变增量 D = pose_world @ rest_world⁻¹。

    用途：把"世界空间里要摆成什么样"翻译回"rest 空间里该建在哪"。
    刚性绑定的顶点在引擎里走的是 v_world = D @ v_rest，
    所以想让成品动画里呈现 M_world，就必须按 G = D⁻¹ @ M_world 建几何。

    调用前请先 `reset_pose()`；函数内部自己摆姿势、量完再复位，不留副作用。
    """
    ident = Matrix.Identity(4)
    if arm_obj is None or arm_obj.type != "ARMATURE" or bone_name not in arm_obj.pose.bones:
        return ident
    ad = arm_obj.animation_data
    if ad is None:
        return ident
    act = None
    for tr in ad.nla_tracks:
        for st in tr.strips:
            if st.action and st.action.name.split(".")[0].lower() == action_name.lower():
                act = st.action
                break
        if act:
            break
    if act is None:
        return ident
    for tr in ad.nla_tracks:
        tr.mute = True
    ad.action = act
    if hasattr(ad, "action_slot") and getattr(act, "slots", None):
        try:
            ad.action_slot = act.slots[0]
        except Exception:
            pass
    f0 = act.frame_range[0]
    bpy.context.scene.frame_set(int(f0 + frame))
    bpy.context.view_layer.update()
    pb = arm_obj.pose.bones[bone_name]
    delta = pb.matrix.copy() @ pb.bone.matrix_local.inverted()
    ad.action = None
    for pb2 in arm_obj.pose.bones:
        pb2.matrix_basis = ident
    bpy.context.view_layer.update()
    return delta


def armature_summary(arm_obj) -> dict:
    """骨骼数 / 动画数 / NLA 轨道名 / 动画名。"""
    if arm_obj is None or arm_obj.type != "ARMATURE":
        return {"bones": 0, "anims": 0, "actions": [], "tracks": []}
    ad = arm_obj.animation_data
    tracks, act_from_track = [], []
    if ad:
        for t in ad.nla_tracks:
            tracks.append(t.name)
            for s in t.strips:
                if s.action:
                    act_from_track.append(s.action.name)
    # 以"文件里实际存在的 action"为准更稳（NLA 可能为空但 action 还在）
    all_actions = sorted(a.name for a in bpy.data.actions)
    used = sorted(set(act_from_track) | ({ad.action.name} if ad and ad.action else set()))
    return {
        "bones": len(arm_obj.data.bones),
        "anims": len(all_actions),
        "actions": all_actions,
        "used_by_tracks": used,
        "tracks": tracks,
        "bone_names": [b.name for b in arm_obj.data.bones],
    }


# ---------------------------------------------------------------------------
# 1) load_donor_rig
# ---------------------------------------------------------------------------

def load_donor_rig(donor_glb_path, keep_meshes: bool = False,
                   verbose: bool = True) -> dict:
    """导入 Donor GLB，剥探针，保住 Armature + 全部 NLA，删掉 Donor 的可视网格。

    参数
    ----
    donor_glb_path : str | Path
        5 个 Donor 之一（只读，绝不写回）。
    keep_meshes : bool
        调试用。True 时保留 Donor 网格（做尺寸/风格对照）。
    verbose : bool
        打印剥离与统计。

    返回
    ----
    dict
        {"armature": obj, "bones": int, "anims": int, "actions": [...],
         "tracks": [...], "source": str, "stripped_probe": [names]}

    副作用
    ------
    * 调用前不自动清场 —— 由调用方决定要不要 `clean_scene()`。
      这样可以在同一个场景里连续导入 Donor + 新零件（Panel 4 对照要用）。
    """
    path = Path(donor_glb_path)
    if not path.exists():
        raise FileNotFoundError("Donor 不存在：%s" % path)

    before = set(o.name for o in bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    # 按**名字**记新增，不要直接持有 Object 引用：
    # 下面 strip_import_probe 会删掉 Icosphere，旧引用会变成
    # ReferenceError: StructRNA of type Object has been removed。
    added_names = [o.name for o in bpy.data.objects if o.name not in before]

    stripped = strip_import_probe(verbose=verbose)

    added = [bpy.data.objects[n] for n in added_names if n in bpy.data.objects]
    arms = [o for o in added if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError("Donor 里没有 Armature：%s" % path)
    arm = arms[0]

    deleted_meshes = []
    if not keep_meshes:
        # 先快照 (名字, 类型) 再删：删完以后 remaining 列表里的 Object 引用会失效，
        # 继续访问 o.type 就是 ReferenceError（本文件踩过两次）。
        snapshot = [(o.name, o.type) for o in added]
        for name, typ in snapshot:
            if typ != "MESH":
                continue
            deleted_meshes.append(name)
            ob = bpy.data.objects.get(name)
            if ob:
                bpy.data.objects.remove(ob, do_unlink=True)
        # Donor 自带的空物体根节点也清掉，免得导出时多一层空父级
        for name, typ in snapshot:
            if typ != "EMPTY":
                continue
            ob = bpy.data.objects.get(name)
            if ob:
                bpy.data.objects.remove(ob, do_unlink=True)

    # 骨架自身必须是恒等变换，否则后续刚绑的零件会被父级缩放带歪
    arm.matrix_world = Matrix.Identity(4)
    arm.scale = (1.0, 1.0, 1.0)
    arm.rotation_euler = (0.0, 0.0, 0.0)
    arm.location = (0.0, 0.0, 0.0)

    info = armature_summary(arm)
    info.update({
        "armature": arm,
        "source": str(path),
        "stripped_probe": stripped,
        "deleted_meshes": deleted_meshes,
    })
    if verbose:
        print("[wi_rig] Donor %s → %d 骨 / %d 动画 / 删网格 %d 个%s"
              % (path.name, info["bones"], info["anims"], len(deleted_meshes),
                 ("（探针 %s）" % ",".join(stripped)) if stripped else ""))
    return info


# ---------------------------------------------------------------------------
# 2) create_palette_materials
# ---------------------------------------------------------------------------

def _new_mat(name: str):
    mat = bpy.data.materials.get(name)
    if mat:
        bpy.data.materials.remove(mat, do_unlink=True)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (320, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat, nt, bsdf


def _set(bsdf, key: str, val) -> None:
    if key in bsdf.inputs:
        try:
            bsdf.inputs[key].default_value = val
        except Exception:
            pass


def create_palette_materials(team_hex: str = TEAM_BLUE,
                             trim_hex: str = TRIM_GOLD,
                             emission_hex: str = None,
                             emission_strength: float = 0.0,
                             vertex_color_layer: str = "Col") -> dict:
    """建标准四槽材质：主体 / team / team_trim /（可选）自发光。

    * `主体` —— 由顶点色驱动 Base Color 的 Principled BSDF，
      roughness 0.72（规范 0.65~0.78 的哑光微缩模型区间），metallic 0。
      顶点色靠 `ShaderNodeVertexColor`（glTF 导出会写成 COLOR_0，
      引擎里与 baseColorFactor 相乘）。
    * `team` / `team_trim` —— 纯色，roughness 0.56 / 0.44，trim 带 0.10 金属度。
    * `自发光` —— 只有 `emission_hex` 非空且 `emission_strength > 0` 时才建。
      强度钳到 1.4~6.0（低了进引擎不起辉，高了直接过曝成白块）。

    返回 {"主体":mat, "team":mat, "team_trim":mat} / 含 "自发光"
    """
    mats = {}

    # ---- 主体：顶点色 ----
    mat, nt, bsdf = _new_mat(MAT_MAIN)
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.location = (-320, 60)
    # 必须写死图层名。留空虽然视口里照样出颜色，但 glTF 导出器认不出"这个材质用了
    # 顶点色"，会直接跳过 COLOR_0（导出日志会警告 "active Vertex Color will not be
    # exported"），到引擎里就变成一片死白。
    try:
        vc.layer_name = vertex_color_layer or "Col"
    except Exception:
        pass
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    _set(bsdf, "Roughness", MAIN_ROUGH)
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Specular IOR Level", 0.35)
    mat["wi_role"] = "main"
    mats[MAT_MAIN] = mat

    # ---- team ----
    mat, nt, bsdf = _new_mat(MAT_TEAM)
    _set(bsdf, "Base Color", hex_to_rgba(team_hex))
    _set(bsdf, "Roughness", TEAM_ROUGH)
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Specular IOR Level", 0.30)
    mat["wi_role"] = "team"
    mats[MAT_TEAM] = mat

    # ---- team_trim ----
    mat, nt, bsdf = _new_mat(MAT_TRIM)
    _set(bsdf, "Base Color", hex_to_rgba(trim_hex))
    _set(bsdf, "Roughness", TRIM_ROUGH)
    _set(bsdf, "Metallic", TRIM_METAL)
    _set(bsdf, "Specular IOR Level", 0.45)
    mat["wi_role"] = "trim"
    mats[MAT_TRIM] = mat

    # ---- 自发光（可选）----
    if emission_hex and emission_strength and emission_strength > 0.0:
        s = max(GLOW_MIN, min(GLOW_MAX, float(emission_strength)))
        mat, nt, bsdf = _new_mat(MAT_GLOW)
        col = hex_to_rgba(emission_hex)
        _set(bsdf, "Base Color", (col[0] * 0.25, col[1] * 0.25, col[2] * 0.25, 1.0))
        _set(bsdf, "Roughness", 0.5)
        _set(bsdf, "Metallic", 0.0)
        _set(bsdf, "Emission Color", col)
        _set(bsdf, "Emission Strength", s)
        mat["wi_role"] = "glow"
        mat["wi_emission_strength"] = s
        mats[MAT_GLOW] = mat

    return mats


def ensure_material_slots(obj, mats: dict, order=CANON_MATS) -> None:
    """按规范顺序把材质塞进槽位；已有的槽清掉重排，保证槽序稳定。"""
    obj.data.materials.clear()
    for name in order:
        m = mats.get(name)
        obj.data.materials.append(m if m else None)


# ---------------------------------------------------------------------------
# 3) apply_lowpoly_blocky_style
# ---------------------------------------------------------------------------

def apply_lowpoly_blocky_style(obj, bevel_width: float = 0.01,
                               segments: int = 1,
                               apply_scale: bool = True):
    """把任意网格压成"低多边形方块"长相的规范件。

    步骤（顺序不能换）：
      1. 删掉所有 SUBSURF 修改器（Catmull-Clark 会把薄板揉成鹅卵石）；
      2. 删掉 4.1+ 的 "Smooth by Angle" 几何节点修改器（它会偷偷恢复平滑）；
      3. 可选 1 段锐倒角：`segments=1` + `clamp_overlap=True`，
         倒角宽度超过零件最薄处时会被自动夹住，不会翻面；
      4. 100% 平面着色（`use_smooth=False` 遍历所有多边形）；
      5. 应用缩放（把 obj.scale 烘到网格里，回到 1,1,1）。

    `bevel_width <= 0` 时跳过倒角。
    """
    ensure_object_mode()

    # 1+2 清修改器
    doomed = []
    for m in obj.modifiers:
        t = m.type
        name = (m.name or "").lower()
        if t == "SUBSURF" or "smooth by angle" in name or t == "NODES" and "smooth" in name:
            doomed.append(m.name)
    for name in doomed:
        try:
            obj.modifiers.remove(obj.modifiers[name])
        except Exception:
            pass

    # 3 锐倒角
    if bevel_width and bevel_width > 0.0:
        select_only([obj])
        mod = obj.modifiers.new("wi_bevel", "BEVEL")
        mod.width = float(bevel_width)
        mod.segments = int(segments)
        mod.limit_method = "ANGLE"
        mod.angle_limit = 0.5236  # 30°，只倒真正的硬边
        mod.clamp_overlap = True
        mod.harden_normals = False
        mod.miter_outer = "MITER_SHARP"
        try:
            bpy.ops.object.modifier_apply(modifier=mod.name)
        except Exception as exc:
            print("[wi_rig] 倒角应用失败（已跳过）：%r" % (exc,))
            try:
                obj.modifiers.remove(mod)
            except Exception:
                pass

    # 4 平面着色
    me = obj.data
    for p in me.polygons:
        p.use_smooth = False
    # 5.x 里 sharp_face 属性才是真正的"硬边"标记，一并置位
    try:
        attr = me.attributes.get("sharp_face")
        if attr:
            for i in range(len(attr.data)):
                attr.data[i].value = True
    except Exception:
        pass

    # 5 应用缩放
    if apply_scale:
        obj.scale = (1.0, 1.0, 1.0)
    return obj


def normalize_asset(objs, bevel_width: float = 0.0, apply_rot: bool = True):
    """对一个刚导入的资产做全套规范化，返回 {obj: 变更摘要}。

    规范里 QC 的门禁是"scale=(1,1,1) 且 rotation 已应用"，所以这里：
      * 把 armature / mesh 的 rotation 烘进数据（rot 归零）
      * 把 scale 烘进数据（scale 归 1）
      * 平面着色 + 去 SUBSURF
    """
    ensure_object_mode()
    report = {}
    for ob in objs:
        changed = []
        if apply_rot:
            if ob.rotation_mode != "QUATERNION" and any(
                    abs(a) > 1e-6 for a in ob.rotation_euler):
                changed.append("rot")
                ob.rotation_euler = (0.0, 0.0, 0.0)
            elif ob.rotation_mode == "QUATERNION":
                q = ob.rotation_quaternion
                if abs(q.w - 1.0) > 1e-6 or max(abs(q.x), abs(q.y), abs(q.z)) > 1e-6:
                    changed.append("quat")
                    ob.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        if any(abs(s - 1.0) > 1e-6 for s in ob.scale):
            changed.append("scale")
            ob.scale = (1.0, 1.0, 1.0)
        if ob.type == "MESH":
            style = apply_lowpoly_blocky_style(ob, bevel_width=bevel_width)
            if style is not None:
                pass
        report[ob.name] = changed
    return report


# ---------------------------------------------------------------------------
# 4) bind_part_rigid
# ---------------------------------------------------------------------------

def bind_part_rigid(part_obj, armature_obj, bone_name: str):
    """把零件 100% 刚性绑到单根骨骼：所有顶点权重恰好 1.0，零混合。

    为什么不用 `parent_type='ARMATURE'` 的自动权重：自动权重必然产生混合，
    而"刚绑"是方块人的造型命脉（一块一骨，不能有软过渡）。
    这里走正规路径：清空顶点组 → 建单组 → 全量 1.0 → 加 ARMATURE 修改器。
    """
    if part_obj.type != "MESH":
        raise TypeError("bind_part_rigid 只接受 MESH：%s" % part_obj.name)
    if armature_obj is None or armature_obj.type != "ARMATURE":
        raise TypeError("armature_obj 必须是 ARMATURE")
    if bone_name not in armature_obj.data.bones:
        raise KeyError("骨骼不存在：%s（可用：%s ...）"
                       % (bone_name, ", ".join(list(armature_obj.data.bones.keys())[:8])))

    # 清旧组
    part_obj.vertex_groups.clear()
    vg = part_obj.vertex_groups.new(name=bone_name)
    vg.add(list(range(len(part_obj.data.vertices))), 1.0, "REPLACE")

    # 父级：OBJECT 父到骨架（保持世界变换），形变交给修改器
    if part_obj.parent != armature_obj:
        mw = part_obj.matrix_world.copy()
        part_obj.parent = armature_obj
        part_obj.parent_type = "OBJECT"
        part_obj.matrix_parent_inverse = armature_obj.matrix_world.inverted()
        part_obj.matrix_world = mw

    # 只留一个 ARMATURE 修改器，指向目标骨架
    for m in list(part_obj.modifiers):
        if m.type == "ARMATURE":
            part_obj.modifiers.remove(m)
    mod = part_obj.modifiers.new("wi_armature", "ARMATURE")
    mod.object = armature_obj
    mod.use_vertex_groups = True
    mod.use_bone_envelopes = False
    mod.use_deform_preserve_volume = False
    return part_obj


def unbind_rigid(part_obj) -> None:
    """拆掉刚绑（导出前若要走纯静态流程用得上）。"""
    for m in list(part_obj.modifiers):
        if m.type == "ARMATURE":
            part_obj.modifiers.remove(m)
    part_obj.vertex_groups.clear()


# ---------------------------------------------------------------------------
# 5) export_clean_glb
# ---------------------------------------------------------------------------

def join_meshes(mesh_objs, name: str = None):
    """把多个网格合成一个（保留各自材质槽与顶点组）。返回合成后的对象。"""
    mesh_objs = [o for o in mesh_objs if o.type == "MESH"]
    if not mesh_objs:
        raise ValueError("join_meshes 收到空列表")
    if len(mesh_objs) == 1:
        if name:
            mesh_objs[0].name = name
        return mesh_objs[0]

    ensure_object_mode()
    target = mesh_objs[0]
    select_only(mesh_objs)
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.join()
    if name:
        target.name = name
    return target


def export_clean_glb(armature_obj, mesh_objs, output_path, donor_path,
                     join: bool = True, mesh_name: str = None,
                     verbose: bool = True) -> dict:
    """导出干净 GLB。

    硬断言：`output_path` 的解析绝对路径 ≠ `donor_path` 的解析绝对路径。
    这条不是礼貌性检查 —— 项目里 Donor 是"库/_ref"下的共享资产，
    被覆盖一次整条产线全废，所以用 resolve() 比，防止 `./a/../b` 这类绕过。

    导出参数：
        export_yup=True            Blender +Y 正面 → 引擎 -Z
        export_apply=False         保住骨骼/形变（True 会把修改器烘平、动画全丢）
        export_animations=True
        export_nla_strips=True
        export_animation_mode='NLA_TRACKS'
    """
    out = Path(output_path).resolve()
    donor = Path(donor_path).resolve()
    if out == donor:
        raise AssertionError(
            "拒绝写入 Donor 本体！output=%s donor=%s" % (out, donor))
    if out.suffix.lower() != ".glb":
        raise ValueError("输出必须是 .glb：%s" % out)
    out.parent.mkdir(parents=True, exist_ok=True)

    objs = [o for o in list(mesh_objs) if o.type == "MESH"]
    if not objs:
        raise ValueError("没有可导出的网格")
    merged = join_meshes(objs, name=mesh_name) if join else objs

    targets = ([armature_obj] if armature_obj else []) + (
        [merged] if not isinstance(merged, list) else merged)

    ensure_object_mode()
    select_only(targets)

    kw = dict(
        filepath=str(out),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_animations=True,
        export_nla_strips=True,
        export_animation_mode="NLA_TRACKS",
        export_skins=True,
        export_def_bones=False,
        export_optimize_animation_size=False,
        export_reset_pose_bones=True,
        export_materials="EXPORT",
        export_vertex_color="MATERIAL",
        export_normals=True,
        export_tangents=False,
        export_cameras=False,
        export_lights=False,
        export_extras=True,
    )
    # 兼容性：老版本没有某些键时逐个剔除而不是整体失败
    valid = {p.identifier for p in
             bpy.ops.export_scene.gltf.get_rna_type().properties}
    kw = {k: v for k, v in kw.items() if k in valid or k == "filepath"}
    bpy.ops.export_scene.gltf(**kw)

    size = out.stat().st_size if out.exists() else 0
    if size <= 0:
        raise RuntimeError("导出后文件为空：%s" % out)
    if verbose:
        print("[wi_rig] 导出 %s（%.1f KB）" % (out, size / 1024.0))
    return {"path": str(out), "size": size, "tris": total_tris([merged])}


# ---------------------------------------------------------------------------
# 便捷：一次性规范化一个 GLB（供 studio / validator 复用）
# ---------------------------------------------------------------------------

def import_and_normalize(glb_path, bevel_width: float = 0.0,
                         verbose: bool = True) -> dict:
    """导入 → 剥探针 → 规范化（刚性/平面/恒等变换）。返回结构化摘要。

    这是 studio 与 validator 共用的唯一入口，保证两边看到的是同一份数据。
    """
    path = Path(glb_path)
    if not path.exists():
        raise FileNotFoundError("资产不存在：%s" % path)
    bpy.ops.import_scene.gltf(filepath=str(path))
    probes = strip_import_probe(verbose=verbose)
    objs = [o for o in bpy.context.scene.objects]
    # 导入器默认会给骨架挂一个 active action（步兵是 walk）并把骨头摆到第 1 帧。
    # 不先复位就量，量到的是"走路的第 1 帧"而不是出厂静止姿 —— 接地/居中/队色全跟着偏。
    for o in objs:
        if o.type == "ARMATURE":
            reset_pose(o)
    normalize_asset(objs, bevel_width=bevel_width)
    arm = next((o for o in objs if o.type == "ARMATURE"), None)
    meshes = [o for o in objs if o.type == "MESH"]
    info = {
        "source": str(path),
        "stripped_probe": probes,
        "armature": arm,
        "meshes": meshes,
        "tris": total_tris(meshes),
        "bones": len(arm.data.bones) if arm else 0,
        "anims": len(bpy.data.actions) if arm else 0,
        "materials": sorted({ms.material.name for o in meshes
                             for ms in o.material_slots if ms.material}),
    }
    info["bounds"] = bounds_info(meshes)
    info["team_ratio"] = team_ratio(meshes)
    return info


def report_line(info: dict) -> str:
    """一行式摘要，stdout 用。"""
    b = info.get("bounds") or {}
    d = b.get("dims") or [0, 0, 0]
    return ("%s | tris=%d | %.3f×%.3f×%.3f m | min_z=%.4f | team=%.1f%% | "
            "bones=%d | anims=%d"
            % (Path(info.get("source", "?")).name, info.get("tris", 0),
               d[0], d[1], d[2], b.get("min_z", 0.0),
               info.get("team_ratio", 0.0) * 100.0,
               info.get("bones", 0), info.get("anims", 0)))


# ---------------------------------------------------------------------------
# 6) 骨对齐体块（Batch 2.2-R：猛兽骨架上的"自然人形"，不是垂直人类方块）
# ---------------------------------------------------------------------------
#
# 为什么需要这一层
# ----------------
# 前两版豺狼人的躯干是"按 z 值摆的轴对齐方盒"（b.taper(z0, z1)），四肢虽然走了
# 骨向量，但宽度轴取的是 `beam_frame(up=+Y)` 推出的水平轴 —— 对趾行后折的
# shin（从 (x, .196, .75) 折回 (x, −.168, .35)）来说，那根轴的 roll 是随机的，
# 截面会沿骨轴拧一个不可预期的角度，读成"被拧过的毛巾"。
#
# 这里把两件事一次做对：
#   1. **骨轴** 直接读 `bone.head_local → bone.tail_local`（Donor 的真值，不留手抄）；
#   2. **截面朝向** 优先读骨自身的局部旋转矩阵（`bone.matrix_local` 的第 0 列），
#      再朝"水平"归一 —— 骨滚转退化成与骨轴近平行时（世界 X 向的骨），
#      用 `front_hint` 兜底。这样任何一根骨都不会被拧。
#
# 目录（骨局部空间）：原点 = bone.head，**+Y = 骨轴**，+X = 宽度，+Z = 深度。

def _p_box_local(sx0, sy0, sx1, sy1, y0, y1):
    """骨局部空间里的矩形棱台：8 顶点 / 6 四边面 = 12 tri。

    与 `wi_parts.p_taper_box` 的形状完全一致，只是主轴向是 **Y**（骨轴）而不是 Z。
    """
    a0, b0, a1, b1 = sx0 * 0.5, sy0 * 0.5, sx1 * 0.5, sy1 * 0.5
    v = [(-a0, y0, -b0), (a0, y0, -b0), (a0, y0, b0), (-a0, y0, b0),
         (-a1, y1, -b1), (a1, y1, -b1), (a1, y1, b1), (-a1, y1, b1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return v, f


def bone_rest_frame(armature_obj, bone_name: str,
                    front_hint=(0.0, 1.0, 0.0)) -> dict:
    """某骨在 rest 下的正交基（骨局部 → 骨架空间）。

    返回 {"head","tail","axis","length","matrix","x_axis","z_axis","roll_note"}：
      * `matrix` 把 **骨局部空间**（原点 = head，+Y = 骨轴）搬到骨架空间；
      * `roll_note` 记录这一根的截面朝向是"骨自带滚转"还是"水平归一/兜底"，
        出问题时可追溯 —— 不靠肉眼猜。
    """
    if armature_obj is None or armature_obj.type != "ARMATURE":
        raise TypeError("bone_rest_frame 需要 ARMATURE：%r" % (armature_obj,))
    bone = armature_obj.data.bones.get(bone_name)
    if bone is None:
        raise KeyError("骨骼不存在：%s（可用：%s ...）"
                       % (bone_name,
                          ", ".join(list(armature_obj.data.bones.keys())[:8])))

    head = bone.head_local.copy()
    tail = bone.tail_local.copy()
    d = tail - head
    L = d.length
    if L < 1e-9:
        raise ValueError("骨骼 %s 长度为 0，无法建体块" % bone_name)
    y = d / L                                   # 骨轴（单位向量）

    # ① 先信骨自己的局部 X（Donor 的真实滚转）
    bx = Vector(bone.matrix_local.to_3x3().col[0])
    x = bx - y * bx.dot(y)
    note = "bone-roll"
    if x.length < 0.35:
        # 骨滚转退化（骨轴几乎贴着骨局部 X）→ 用 front_hint 叉乘
        f = Vector(front_hint)
        x = f.cross(y)
        if x.length < 1e-6:
            x = Vector((0.0, 0.0, 1.0)).cross(y)
        note = "front-hint"
    x.normalize()

    # ② 朝"水平宽度轴"归一：四肢的截面必须左右水平张开，
    #    否则 shin/thigh 的后折会把矩形截面转成菱形，读成"拧毛巾"。
    hx = Vector((1.0, 0.0, 0.0)) - y * y.x
    if hx.length > 0.35:
        # ★ 一律朝水平归一，不再"骨滚转够近就留用"：
        #   实测上臂骨的 glTF 滚转把截面转了 24°，0.184 宽的盒子在 X 上吃掉 0.12，
        #   手臂横向直接胖到 1.34 m（身高 68%）。水平归一之后宽度就是真宽度。
        hx.normalize()
        x = hx
        note = "level-normalized"
    z = x.cross(y)                              # 深度轴
    if z.length < 1e-6:
        z = Vector((0.0, 0.0, 1.0))
    z.normalize()

    rot = Matrix((x, y, z)).transposed().to_4x4()    # 列向量 = 基
    return {"head": head, "tail": tail, "axis": y, "length": L,
            "matrix": Matrix.Translation(head) @ rot,
            "x_axis": x, "z_axis": z, "roll_note": note}


def build_bone_aligned_box(armature_obj, bone_name: str, width_x: float,
                           depth_y: float, pad_head: float = 0.02,
                           pad_tail: float = 0.02, taper_tail: float = 0.9,
                           taper_head: float = 1.0,
                           front_hint=(0.0, 1.0, 0.0),
                           shift=(0.0, 0.0, 0.0)) -> dict:
    """**严格沿骨轴**的矩形棱台（躯干 / 四肢 / 尾的通用体块）。

    参数
    ----
    width_x / depth_y : 骨头部一端（靠关节）的截面宽 / 深，单位 m。
    pad_head / pad_tail : 沿骨轴两端各越出多少（正值 = 伸进关节，盖住缝）。
        ★ 这就是"干净的重叠指节帽"：相邻两段各越出 2~3cm，
          弯曲时不会露出关节空洞，也不会出现浮空缝隙。
    taper_tail : 尾端截面系数（0.85~0.95 是"肌肉收束"的舒适区）。
    shift : 在**骨局部空间**里平移截面（局部 +X / +Y / +Z），做前后偏心用。

    返回 {"verts","faces","matrix","length","head","tail","axis","roll_note"}
    —— `verts/faces` 在骨局部空间，调用方 `builder.add(v, f, matrix=m)` 即可。
    """
    fr = bone_rest_frame(armature_obj, bone_name, front_hint=front_hint)
    L = fr["length"]
    v, f = _p_box_local(width_x * taper_head, depth_y * taper_head,
                        width_x * taper_tail, depth_y * taper_tail,
                        -float(pad_head), L + float(pad_tail))
    sx, sy, sz = (float(shift[0]), float(shift[1]), float(shift[2]))
    if sx or sy or sz:
        v = [(p[0] + sx, p[1] + sy, p[2] + sz) for p in v]
    out = dict(fr)
    out.update({"verts": v, "faces": f})
    return out


def pose_bone_head(armature_obj, bone_name: str, action_name: str = "idle",
                   frame: int = 0) -> Vector:
    """某骨在指定动作第 frame 帧的**世界 head 位置**（rest 被 D 变换后的真实位置）。

    D = pose_world @ rest_world⁻¹ 是刚性顶点在引擎里真正吃到的变换，
    而 rest 空间的骨 head 就是 rest_world 的平移列，所以 `D @ head_rest` 正好是
    pose 下这根骨 head 的世界位置。
    """
    if armature_obj is None or bone_name not in armature_obj.pose.bones:
        return Vector((0.0, 0.0, 0.0))
    D = bone_pose_delta(armature_obj, bone_name, action_name, frame)
    return D @ armature_obj.pose.bones[bone_name].bone.head_local


def world_rot_from_z(z_axis, up=(0.0, 1.0, 0.0)) -> Matrix:
    """局部 +Z 指向 `z_axis`、局部 +Y 尽量贴近 `up` 的**纯旋转** 4x4。

    与 `wi_parts.shield_world_matrix()` 里那段完全同源（同一套叉乘顺序）——
    盾立得住是因为它，兵器握得住也是因为它，不要再写第三套。
    """
    z = Vector(z_axis)
    if z.length < 1e-9:
        z = Vector((0.0, 0.0, 1.0))
    z.normalize()
    x = Vector(up).cross(z)
    if x.length < 1e-6:
        x = Vector((1.0, 0.0, 0.0)).cross(z)
        if x.length < 1e-6:
            x = Vector((0.0, 0.0, 1.0)).cross(z)
    x.normalize()
    y = z.cross(x)
    return Matrix((x, y, z)).transposed().to_4x4()


def weapon_world_matrix(armature_obj, bone_name: str, desired_world_rot,
                        grip_offset=(0.0, 0.0, 0.0), action_name: str = "idle",
                        frame: int = 0, up_hint=(0.0, 1.0, 0.0)) -> Matrix:
    """把"成品 idle 第 0 帧里兵器该在哪、朝哪"翻译回 **rest 空间** 的建几何矩阵。

    `desired_world_rot` 可以是：
      * 一个 4x4 矩阵（只取旋转部分）；
      * 一个 3 元组 / Vector —— 当成兵器的世界 **+Z 方向**（刃身/杆的走向）。

    ★ 与 `shield_world_matrix()` 是同一套数学，只是握点从"盾心偏移"变成
      "骨 head + grip_offset"：

          D  = pose_idle(bone) @ rest(bone)⁻¹      ← 引擎真正作用在刚性顶点上的变换
          hp = D @ head_rest                        ← idle f0 里这只手的世界握点
          M  = T(hp + offset) @ R_target            ← 世界目标
          G  = D⁻¹ @ M                              ← rest 空间里该建在哪

    这样一来：兵器横向能精确躺在拳心（`WEAPON_GRIP_LOCK` ≤ 4cm 靠它），
    纵向朝向也由我们说了算，不会再"跟着 idle 的手腕随机翻"。
    """
    D = bone_pose_delta(armature_obj, bone_name, action_name, frame)
    if armature_obj is not None and bone_name in armature_obj.pose.bones:
        head_rest = armature_obj.pose.bones[bone_name].bone.head_local
        hp = D @ head_rest
    else:
        hp = Vector((0.0, 0.0, 0.0))

    if isinstance(desired_world_rot, Matrix):
        R = desired_world_rot.copy()
        R.translation = (0.0, 0.0, 0.0)
    else:
        R = world_rot_from_z(desired_world_rot, up=up_hint)

    m_world = Matrix.Translation(hp + Vector(grip_offset)) @ R
    return D.inverted() @ m_world


def grip_lock_distance(meshes, armature_obj, bone_name: str,
                       action_name: str = "idle", frame: int = 0):
    """兵器顶点组到该骨 pose head 的**最近顶点距离**（m）；无几何返回 None。

    这是 `WEAPON_GRIP_LOCK` 的度量口径：先按需摆到指定帧、读**求值后**的网格，
    再逐点量 —— 拿 rest 坐标量等于没量（rest 里兵器和手本来就在一起）。
    """
    if armature_obj is None or bone_name not in armature_obj.pose.bones:
        return None
    ang = armature_obj.animation_data
    prev_action, prev_slot = None, None
    # 摆帧：复用 studio 的姿势冻结逻辑（NLA 静音 + 解绑 action）
    try:
        import wi_studio as _ws
        _ws.pose_armature(armature_obj, [action_name], 0.0)
    except Exception:
        pass
    bpy.context.view_layer.update()
    target = armature_obj.matrix_world @ armature_obj.pose.bones[bone_name].head
    dg = bpy.context.evaluated_depsgraph_get()
    dmin, n = 1e18, 0
    for o in meshes:
        if o.type != "MESH":
            continue
        vg = o.vertex_groups.get(bone_name)
        if vg is None:
            continue
        gi = vg.index
        keep = [v.index for v in o.data.vertices
                if any(g.group == gi and g.weight > 0.5 for g in v.groups)]
        if not keep:
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        for i in keep:
            if i >= len(me.vertices):
                continue
            d = (mw @ me.vertices[i].co - target).length
            if d < dmin:
                dmin = d
            n += 1
        ev.to_mesh_clear()
    if n == 0 or dmin > 1e17:
        return None
    return dmin


# ---------------------------------------------------------------------------
# 7) Batch 2.3 · 史莱姆材质（Godot 4.7 Forward+ 安全三槽）
# ---------------------------------------------------------------------------
#
# 为什么史莱姆要单独一套材质而不是复用四槽调色板
# ---------------------------------------------------------------------------
# 史莱姆的"体积"靠 **半透明外壳** 撑，而 glTF 的 alpha 只有两条路：
#   * BLEND  —— 逐片元混合，Forward+ 里按物体排序；壳**必须**单面（背面剔除），
#               否则前后两层壳互相穿插，引擎的 alpha 排序会闪成一片噪点；
#   * MASK   —— 硬切，透明感直接没了。
# 所以外壳单独一槽 `主体_透明`：BLEND + `use_backface_culling=True`
# （导出后 = 不写 doubleSided），这是 Godot 里不抖的充要条件。
#
# 另外两条硬契约（都是"进引擎就翻车"的现场结论）：
#   1. 眼睛/嘴/獠牙/树叶/岩刺/王冠 **必须** 在不透明的 `主体` 里 ——
#      混进透明槽会被壳体 alpha 二次削弱，256 px 上直接消失；
#   2. 自发光只给"会亮的东西"（气泡 / 内核心 / 大号眼睛），
#      强度 2.6~4.2：低于 2.6 在 Forward+ 里不起辉，高于 4.2 会糊成白团。

MAT_JELLY = "主体_透明"
SLIME_SLOTS = (MAT_MAIN, MAT_JELLY, MAT_GLOW)

#: 自发光强度硬区间（史莱姆专用，比通用 1.4~6.0 更窄）
SLIME_GLOW = (2.6, 4.2)

#: 外壳 alpha 硬区间（SPEC 0.62~0.68，取中值）
JELLY_ALPHA = (0.62, 0.68)


def create_slime_materials(jelly_hex: str, glow_hex: str,
                           emission_strength: float = 3.0,
                           jelly_alpha: float = 0.65,
                           jelly_rough: float = 0.20,
                           jelly_spec: float = 0.65,
                           solid_rough: float = 0.65,
                           vcol_layer: str = "Col") -> dict:
    """建史莱姆三槽材质：主体（不透明顶点色）/ 主体_透明（胶体外壳）/ 自发光。

    `主体_透明` 的六项参数是硬契约（Godot Forward+ 不抖的必要条件）：
      Alpha 0.62~0.68（默认 0.65）· Roughness 0.20 · Specular IOR Level 0.65 ·
      glTF BLEND · `use_backface_culling=True` · 不写 doubleSided。
    """
    mats = {}

    # ---- 主体：不透明，顶点色驱动 ----
    mat, nt, bsdf = _new_mat(MAT_MAIN)
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.location = (-320, 60)
    try:
        vc.layer_name = vcol_layer or "Col"
    except Exception:
        pass
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    _set(bsdf, "Roughness", float(solid_rough))
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Specular IOR Level", 0.32)
    _set(bsdf, "Alpha", 1.0)
    mat["wi_role"] = "main"
    mats[MAT_MAIN] = mat

    # ---- 主体_透明：胶体外壳 ----
    a = max(JELLY_ALPHA[0], min(JELLY_ALPHA[1], float(jelly_alpha)))
    mat, nt, bsdf = _new_mat(MAT_JELLY)
    _set(bsdf, "Base Color", hex_to_rgba(jelly_hex, a))
    _set(bsdf, "Roughness", float(jelly_rough))
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Specular IOR Level", float(jelly_spec))
    _set(bsdf, "Alpha", a)
    mat["wi_role"] = "jelly"
    mat["wi_alpha"] = a
    # 双保险：4.2+ 用 surface_render_method，旧版用 blend_method（5.1 两个都还在）
    for attr, val in (("surface_render_method", "BLENDED"),
                      ("blend_method", "BLEND"),
                      ("use_backface_culling", True)):
        try:
            setattr(mat, attr, val)
        except Exception:
            pass
    mats[MAT_JELLY] = mat

    # ---- 自发光 ----
    s = max(SLIME_GLOW[0], min(SLIME_GLOW[1], float(emission_strength or 3.0)))
    mat, nt, bsdf = _new_mat(MAT_GLOW)
    col = hex_to_rgba(glow_hex)
    _set(bsdf, "Base Color", (col[0] * 0.22, col[1] * 0.22, col[2] * 0.22, 1.0))
    _set(bsdf, "Roughness", 0.45)
    _set(bsdf, "Metallic", 0.0)
    _set(bsdf, "Emission Color", col)
    _set(bsdf, "Emission Strength", s)
    mat["wi_role"] = "glow"
    mat["wi_emission_strength"] = s
    mats[MAT_GLOW] = mat
    return mats


# ---------------------------------------------------------------------------
# 8) Batch 2.3 · 3 骨弹性挤压骨架 + 5 条 NLA 动作
# ---------------------------------------------------------------------------
#
# 骨架只有三根骨，每根骨的职责被切得干干净净：
#   root          (0,0,0)→(0,0,0.18H)   **不参与任何动画**，零根位移；
#   body_squash   (0,0,0)→(0,0,0.92H)   外壳 / 眼嘴眉 / 岩刺 / 顶芽 / 王冠；
#   core_float    (0,0,0.45H)→(+0.18H)  内部发光核 / 气泡 / 悬浮叶片。
#
# ★ 骨局部轴（Blender 的 Y 沿骨、roll=0 时）：
#   local X = 世界 X（左右）· local Y = 世界 Z（上下）· local Z = 世界 −Y（前后）。
#   所以"压扁"= scale.y 变小、scale.x/scale.z 变大；"下蹲/跳起"= location.z
#   （骨局部 +Z 指向世界 −Y，所以**世界前后位移走 location.z**、世界上下走
#   location.y —— 这条不记住，attack 的前冲会变成"往上蹦"）。

SLIME_BONES = ("root", "body_squash", "core_float")

#: 5 条动作名（顺序即 NLA 轨道顺序，导出后就是 glTF 的 5 条 animation）
SLIME_ANIMS = ("idle", "walk", "attack", "hurt", "death")

#: 每条动作的帧长（24 fps）
SLIME_ANIM_LEN = {"idle": 48, "walk": 24, "attack": 24, "hurt": 16, "death": 24}


def _pose_reset(arm) -> None:
    ident = Matrix.Identity(4)
    for pb in arm.pose.bones:
        pb.matrix_basis = ident


def _key(pb, frame: int, scale=None, loc=None, rot=None) -> None:
    """给一根骨在 frame 上打一组关键帧（只打给了的通道）。"""
    if scale is not None:
        pb.scale = scale
        pb.keyframe_insert("scale", frame=frame)
    if loc is not None:
        pb.location = loc
        pb.keyframe_insert("location", frame=frame)
    if rot is not None:
        pb.rotation_euler = rot
        pb.keyframe_insert("rotation_euler", frame=frame)


def _slime_anim_keys(H: float, W: float):
    """5 条动作的关键帧表（世界量已换算到骨局部轴）。

    每个 pose 是 (frame, body_scale, body_loc, body_rot, core_scale, core_loc)：
      body_scale = (x, 竖直, 前后)   body_loc = (x, 竖直, 前后世界 → 局部 z)
    """
    #: 世界上下 → 骨局部 y；世界前后(+Y 前) → 骨局部 −z
    def up(dz):
        return (0.0, float(dz), 0.0)

    def fwd(dy):
        return (0.0, 0.0, -float(dy))

    k_idle = [  # 48f 循环呼吸，第 0 帧 = 中立 (1,1,1)
        (0,  (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
        (10, (1.035, 0.955, 1.035), up(0.004), (0, 0, 0),
             (1.020, 0.975, 1.020), up(0.012)),
        (22, (0.985, 1.020, 0.985), up(0.016), (0, 0, 0),
             (0.985, 1.015, 0.985), up(0.026)),
        (34, (1.015, 0.975, 1.015), up(0.006), (0, 0, 0),
             (1.010, 0.985, 1.010), up(0.010)),
        (48, (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
    ]
    k_walk = [  # 24f 弹跳跳步：蹲 → 起跳 → 滞空 → 落地压扁 → 回弹
        (0,  (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
        (3,  (1.090, 0.860, 1.090), (0, 0, 0), (0, 0, 0),
             (0.930, 1.060, 0.930), up(0.010)),
        (6,  (0.905, 1.150, 0.905), up(0.145), (0, 0, 0),
             (1.050, 0.950, 1.050), up(0.120)),
        (10, (0.955, 1.055, 0.955), up(0.205), (0, 0, 0),
             (1.020, 0.985, 1.020), up(0.190)),
        (14, (0.940, 1.070, 0.940), up(0.105), (0, 0, 0),
             (0.985, 1.020, 0.985), up(0.100)),
        (17, (1.130, 0.825, 1.130), (0, 0, 0), (0, 0, 0),
             (0.900, 1.090, 0.900), (0, 0, 0)),
        (21, (0.975, 1.030, 0.975), up(0.026), (0, 0, 0),
             (1.030, 0.980, 1.030), up(0.020)),
        (24, (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
    ]
    k_attack = [  # 24f 蓄力 → 前扑(+Y) → 撞击压扁 → 收回
        (0,  (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
        (4,  (1.105, 0.865, 1.105), fwd(-0.050), (0.14, 0, 0),
             (0.930, 1.060, 0.930), fwd(-0.040)),
        (8,  (0.900, 1.135, 0.900), fwd(0.300), (-0.20, 0, 0),
             (1.060, 0.945, 1.060), fwd(0.280)),
        (12, (1.120, 0.855, 1.120), fwd(0.255), (0.12, 0, 0),
             (0.920, 1.070, 0.920), fwd(0.240)),
        (18, (1.020, 0.980, 1.020), fwd(0.060), (0.03, 0, 0),
             (1.015, 0.985, 1.015), fwd(0.050)),
        (24, (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
    ]
    k_hurt = [  # 16f 后仰受击 + 两次衰减摇晃
        (0,  (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
        (3,  (0.900, 1.065, 0.900), fwd(-0.110), (0.16, 0, 0),
             (1.070, 0.935, 1.070), fwd(-0.090)),
        (6,  (1.070, 0.930, 1.070), fwd(-0.030), (-0.09, 0, 0),
             (0.955, 1.035, 0.955), fwd(-0.024)),
        (9,  (0.960, 1.030, 0.960), fwd(-0.012), (0.05, 0, 0),
             (1.025, 0.980, 1.025), fwd(-0.010)),
        (12, (1.020, 0.982, 1.020), (0, 0, 0), (-0.02, 0, 0),
             (0.990, 1.008, 0.990), (0, 0, 0)),
        (16, (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
    ]
    k_death = [  # 24f 融化摊平：世界 Z → 0.14（骨局部 y = 0.14）
        (0,  (1.000, 1.000, 1.000), (0, 0, 0), (0, 0, 0),
             (1.000, 1.000, 1.000), (0, 0, 0)),
        (5,  (1.150, 0.800, 1.150), (0, 0, 0), (0, 0, 0),
             (1.060, 0.900, 1.060), up(-0.030)),
        (12, (1.300, 0.420, 1.300), (0, 0, 0), (0, 0, 0),
             (1.120, 0.560, 1.120), up(-0.10)),
        (19, (1.440, 0.185, 1.440), (0, 0, 0), (0, 0, 0),
             (1.180, 0.240, 1.180), up(-0.16)),
        (24, (1.500, 0.140, 1.500), (0, 0, 0), (0, 0, 0),
             (1.220, 0.140, 1.220), up(-0.18)),
    ]
    return {"idle": k_idle, "walk": k_walk, "attack": k_attack,
            "hurt": k_hurt, "death": k_death}


def create_slime_rig_and_anims(H: float, W: float, D: float = None,
                               fps: int = 24, verbose: bool = True) -> dict:
    """建 3 骨弹性挤压骨架 + 5 条 NLA 动作。返回 {"armature", "bones", "anims"}。

    参数
    ----
    H : 胶体主体高度（不含顶芽/王冠），骨骼长度按它给。
    W : 主体宽度（只用于动作幅度校准，不进骨骼）。
    """
    H = float(H)
    W = float(W)
    D = float(D if D is not None else W)
    bpy.context.scene.render.fps = int(fps)

    arm_data = bpy.data.armatures.new("slime_arm")
    arm = bpy.data.objects.new("slime_rig", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    ensure_object_mode()
    bpy.ops.object.mode_set(mode="EDIT")
    eb_root = arm_data.edit_bones.new("root")
    eb_root.head = (0.0, 0.0, 0.0)
    eb_root.tail = (0.0, 0.0, 0.18 * H)
    eb_body = arm_data.edit_bones.new("body_squash")
    eb_body.head = (0.0, 0.0, 0.0)
    eb_body.tail = (0.0, 0.0, 0.92 * H)
    eb_body.parent = eb_root
    eb_core = arm_data.edit_bones.new("core_float")
    eb_core.head = (0.0, 0.0, 0.45 * H)
    eb_core.tail = (0.0, 0.0, 0.63 * H)
    eb_core.parent = eb_root
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = "XYZ"
    bpy.context.view_layer.update()

    ad = arm.animation_data_create()
    keys = _slime_anim_keys(H, W)
    acts = []
    for name in SLIME_ANIMS:
        act = bpy.data.actions.new(name)
        act.use_fake_user = True
        ad.action = act
        # 5.1 是分层/slot 动作：直接 keyframe_insert 会自动建 slot 与层，
        # 这里不要手写 fcurves（5.1 的 Action 已经没有 .fcurves 属性）。
        _pose_reset(arm)
        for (f, bs, bl, br, cs, cl) in keys[name]:
            pb = arm.pose.bones["body_squash"]
            _key(pb, f, scale=bs, loc=bl, rot=br)
            pc = arm.pose.bones["core_float"]
            _key(pc, f, scale=cs, loc=cl)
        act["wi_length"] = SLIME_ANIM_LEN[name]
        ad.action = None
        acts.append(act)
        if verbose:
            print("[wi_rig] 动作 %-7s %2d 帧 · %d 组姿势"
                  % (name, SLIME_ANIM_LEN[name], len(keys[name])))

    # 全部动作挂成独立 NLA 轨道（导出 NLA_TRACKS → 5 条 glTF animation）
    for name, act in zip(SLIME_ANIMS, acts):
        tr = ad.nla_tracks.new()
        tr.name = name
        st = tr.strips.new(name, 0, act)
        st.name = name
        tr.mute = False
    _pose_reset(arm)
    bpy.context.scene.frame_set(0)
    bpy.context.view_layer.update()

    info = {"armature": arm, "bones": len(arm_data.bones),
            "anims": len(acts), "actions": [a.name for a in acts],
            "tracks": [t.name for t in ad.nla_tracks]}
    if verbose:
        print("[wi_rig] 史莱姆骨架 3 骨（%s）· %d 条 NLA 动作 · H=%.3f W=%.3f"
              % ("/".join(SLIME_BONES), len(acts), H, W))
    return info
