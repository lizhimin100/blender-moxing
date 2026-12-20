# -*- coding: utf-8 -*-
"""wi_studio.py —— 战争原岛「建模工坊」透明图标管线（WI Studio · Stage 1B）。

一条管线只出一张图：**透明底 256×256 RGBA 图标**。

  · 512×512 EEVEE 64 TAA 渲「原片」（film_transparent=True，主体之外 alpha=0）
  · PIL 合成：4px 描边（512 基准，降到 256 正好 2px）→ 贴地软影（alpha≤0.28 / blur 10）
  · LANCZOS 降到 256×256 RGBA —— 主体与投影之外 alpha 恒为 0，可直接叠在任何 UI 上

用法
------------------------------------------------------------
  blender -b --factory-startup --python Tools/建模/wi_studio.py -- \\
      --glb "Content/art/模型/方块人/方块人_联盟步兵.glb" \\
      --kind unit --faction alliance --out _qa/wi_studio/icon_步兵.png

  --bg spotlight   换成纯径向聚光背板（仍然没有山、没有地面、没有云、没有地平线）
  --dry_run        只算机位、不出图
  --keep_raw       保留 512 原片（调合成参数时用）
  --size 256       输出边长（默认 256，内部按 2 倍超采样渲染）

设计约束（SPEC WI_STAGE1B_TRANSPARENT_ICON_AND_QC_CALIBRATION_V3）
------------------------------------------------------------
1) 渲染只出「原片」：透明底 + 三点光，构图/描边/投影全部交给 PIL。
   渲在 3D 里等于锁死一种用法（换帮派背板、换描边粗细都得重渲）。
2) 灯光是统一手办三点光：暖主光压左前上、冷补光提暗部、帮派色轮廓光把形体从背景剥开。
3) 机位只负责「装得下」：按**真实顶点云**的投影迭代求距离（`solve_frame`），
   不靠包围球半径猜 —— 这批 GLB 导入会塞一个 80 面 `Icosphere` 探针（无材质、无顶点组），
   包围盒会被撑成 2m³，所以先剔杂项，再按真顶点量。
4) 朝向约定：Blender 里模型正面 = **+Y**（Godot 里 = -Z，导出时 Y-up→Z-up 转过去正好对上）。
   方位角 az 从 +Y 起算、向 +X 转：az=0 看正脸，az=+90 看左侧，az=-30 是英雄 3/4。
5) 底部必须留 `BOTTOM_MARGIN` 给接地影 —— 影子被画框裁掉就等于没接地。
6) 只认 `#1E1612` 深暖褐描边：这是把深色模型从深色 UI 上剥开的那圈轮廓，不做帮派化。

依赖
------------------------------------------------------------
· Blender 自带 numpy（兜底用）；PIL 不在 Blender 的 Python 里 →
  合成默认交给**外部带 Pillow 的解释器**（自动找 python / py -3，可用 WI_PYTHON 指定）。
  找不到 Pillow 时退化为「原片直缩」的 RGBA，并在 stdout 打 WARN（不会静默降级）。
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

import bpy
from mathutils import Matrix, Vector

# ------------------------------------------------------------------ 路径与常量

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TOOLS_DIR = os.path.dirname(SCRIPT_DIR)
PROJECT_ROOT = os.path.dirname(TOOLS_DIR)


def _load_cfg() -> dict:
    p = os.path.join(TOOLS_DIR, "config_paths.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


CFG = _load_cfg()

# ★ 移植补丁：原版把根目录写死在 Content/art/模型 与 _qa/，换机就找不到东西。
#   这里改成"以工具目录为准向上两级" + config_paths.json 里登记的输出目录，
#   全项目不再出现任何盘符与仓库外路径。
GAME_ROOT = PROJECT_ROOT
ART_ROOT = os.path.join(GAME_ROOT, "assets")
QA_ROOT = os.path.join(
    GAME_ROOT, (CFG.get("outputs") or {}).get("temp_qc", "_temp_qc"))

# ★ 朝向修正：SPEC 给的三点光 Z 角是按「模型面朝 -Y」写的（Godot 里 -Z 是前，
#   但那是**导入后**的坐标；Blender 里 glTF 原始朝向是 +Y）。整组绕 Z 转 180°
#   才能得到同一套「暖主光压左前上 / 冷补光在右后 / 轮廓光在背后」的相对关系。
#   不转的后果：主光打在背上，正脸一片死灰 —— 第一版就是这么翻车的。
FACING_OFFSET_DEG = 180.0

#: 统一三点光（暖主 / 冷补 / 帮派色轮廓）
LIGHT_KEY = {"name": "主光", "color": (1.00, 0.88, 0.74), "energy": 4.20,
             "rot": (52.0, 0.0, 35.0 + FACING_OFFSET_DEG), "angle": 4.0}
LIGHT_FILL = {"name": "补光", "color": (0.55, 0.72, 1.00), "energy": 0.85,
              "rot": (68.0, 0.0, -115.0 + FACING_OFFSET_DEG), "angle": 18.0}
LIGHT_RIM = {"name": "轮廓光", "energy": 6.50,
             "rot": (22.0, 0.0, 195.0 + FACING_OFFSET_DEG), "angle": 3.0}

#: 帮派色板：只有「轮廓光色 / 强调色 / 聚光背板内-外色」三件事
FACTIONS = {
    "alliance": {"rim": (0.62, 0.80, 1.00), "accent": "#7FB0FF",
                 "bg_top": "#1D3354", "bg_bottom": "#0B1220"},
    "gnoll": {"rim": (1.00, 0.55, 0.26), "accent": "#FFA45C",
              "bg_top": "#4A2618", "bg_bottom": "#180D07"},
    "slime_water": {"rim": (0.35, 0.86, 1.00), "accent": "#5FD0F0",
                    "bg_top": "#144259", "bg_bottom": "#08161D"},
    "slime_leaf": {"rim": (0.55, 1.00, 0.45), "accent": "#8FE07A",
                    "bg_top": "#1F4524", "bg_bottom": "#0A1809"},
    "slime_rock": {"rim": (0.92, 0.86, 0.74), "accent": "#C8C0AE",
                    "bg_top": "#3B3936", "bg_bottom": "#141311"},
    "slime_boss": {"rim": (1.00, 0.88, 0.41), "accent": "#FFE169",
                   "bg_top": "#3C3410", "bg_bottom": "#121005"},
    "blackiron": {"rim": (1.00, 0.44, 0.28), "accent": "#E0653C",
                  "bg_top": "#3D1C14", "bg_bottom": "#120D0C"},
    "arcane": {"rim": (0.42, 1.00, 0.78), "accent": "#38F29C",
               "bg_top": "#123A34", "bg_bottom": "#06120F"},
    "warboss": {"rim": (1.00, 0.30, 0.16), "accent": "#FF3B1F",
                "bg_top": "#45160E", "bg_bottom": "#120705"},
}
DEFAULT_FACTION = "alliance"

#: 合成口径（全部按 512 基准给值，worker 内部按实际渲染边长缩放）
CONTOUR_COLOR = "#1E1612"     # 深暖褐描边：唯一允许的轮廓色
CONTOUR_PX = 4.0              # 512 基准 4px → 256 输出正好 2px
SHADOW_ALPHA = 0.28           # 贴地软影峰值（绝不画成硬黑盘）
SHADOW_BLUR = 10.0            # 512 基准高斯半径
BOTTOM_MARGIN = 0.085         # 画面底部留给接地影的 NDC 比例（≈8.5% 画高）
TOP_MARGIN = 0.035            # 顶部留白（兵器/塔尖别贴着画框）
SIDE_MARGIN = 0.035           # 左右留白

#: 建模物种类 → 判定词（路径/文件名包含即命中）与相机分支
KIND_WORDS = (
    ("slime", ("史莱姆", "slime", "软泥")),
    ("gnoll", ("豺狼", "gnoll", "野怪")),
    ("cavalry", ("骑士", "cavalry", "horse", "战马")),
    ("tower", ("箭塔", "哨塔", "tower", "watchtower")),
    ("building", ("兵营", "农场", "铁匠铺", "大本营", "主堡", "神秘圣地", "蒸汽车坊",
                  "伐木场", "金矿", "barracks", "farm", "blacksmith", "townhall",
                  "sanctum", "workshop", "lumbercamp", "building")),
)

#: 动作优先级（SPEC：attack|guard_attack|dash|roar，取 30% 帧）
ACTION_PRIORITY = ("attack", "guard_attack", "dash", "roar", "roar_attack",
                   "shoot", "reload", "cast", "walk", "idle")

#: 动作别名：弩兵的射击叫 shoot、法师叫 cast —— 卡面统一写 attack，这里翻译
ACTION_ALIASES = {
    "attack": ("attack", "shoot", "cast", "strike", "slash"),
    "guard_attack": ("guard_attack", "attack", "shoot"),
    "roar": ("roar", "cast", "shout"),
    "dash": ("dash", "charge", "run"),
}


# ------------------------------------------------------------------ 小工具

def log(tag: str, msg: str) -> None:
    """统一日志：ASCII 标记 + flush（重定向时中文标记会被吞成 ?）。"""
    print("[%s] %s" % (tag, msg), flush=True)


def ensure_dir(path: str) -> None:
    d = os.path.dirname(os.path.abspath(path))
    if d:
        os.makedirs(d, exist_ok=True)


def infer_kind(path: str) -> str:
    """按路径猜种类；猜不到按单兵处理。

    ★ ART_04 修复：建筑统一放在 `建筑/` 下（如 骑士营 / 民兵营 / 靶场 / 礼拜堂），
      旧逻辑先匹配到 "骑士"→cavalry、其余落 unit；现在只要路径在 `建筑/` 下就先判
      building，再做细类词匹配。单位目录（单位/、敌人/、玩家/）不受影响。
    """
    low = path.replace("\\", "/").lower()
    if "/建筑/" in low or low.startswith("建筑/") or "/建筑" == low[:3]:
        return "building"
    for kind, words in KIND_WORDS:
        for w in words:
            if w.lower() in low:
                return kind
    return "unit"


def infer_faction(path: str) -> str:
    """按路径猜帮派；猜不到给联盟。"""
    low = path.replace("\\", "/").lower()
    if any(w in low for w in ("豺狼", "gnoll")):
        return "gnoll"
    if any(w in low for w in ("史莱姆", "slime", "软泥")):
        if any(w in low for w in ("老大", "boss", "king", "王")):
            return "slime_boss"
        if "水" in low or "water" in low:
            return "slime_water"
        if "叶" in low or "leaf" in low:
            return "slime_leaf"
        return "slime_rock"
    if any(w in low for w in ("黑铁", "blackiron", "魔金")):
        return "blackiron"
    return "alliance"


def faction_palette(name: str) -> dict:
    return FACTIONS.get(name, FACTIONS[DEFAULT_FACTION])


def png_info(path: str) -> dict:
    """不装 Pillow 也能读 PNG 真值：宽/高/位深/颜色类型（6 = RGBA）。

    ★ 这就是"出图成功"的硬证据 —— 只看"文件存在"会把 24 位 RGB 也当成功。
    """
    out = {"w": 0, "h": 0, "depth": 0, "color_type": -1, "rgba": False, "bytes": 0}
    try:
        out["bytes"] = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(33)
    except Exception:
        return out
    if len(head) < 33 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return out
    out["w"], out["h"] = struct.unpack(">II", head[16:24])
    out["depth"] = head[24]
    out["color_type"] = head[25]
    out["rgba"] = (head[25] == 6 and head[24] == 8)
    return out


# ------------------------------------------------------------------ Blender 场景层

class Bundle:
    """一次导入的产物：真实网格 + 骨架 + 包围盒（已剔探针）。"""

    def __init__(self):
        self.meshes = []
        self.armature = None
        self.source = ""
        self.mn = Vector((0.0, 0.0, 0.0))
        self.mx = Vector((0.0, 0.0, 0.0))
        self.junk = []
        self.actions = []

    @property
    def size(self):
        return self.mx - self.mn

    @property
    def height(self):
        return max(self.size.z, 1e-4)


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _is_junk(obj) -> bool:
    """无材质 + 无顶点组 = 导入器塞的探针（80 面 Icosphere），不是模型的一部分。"""
    if obj.type != 'MESH':
        return False
    if len(obj.data.materials) > 0 or len(obj.vertex_groups) > 0:
        return False
    return True


def import_bundle(path: str) -> Bundle:
    """导入 GLB，剔掉探针/相机/灯，按真实顶点算包围盒。"""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    bpy.ops.import_scene.gltf(filepath=path)

    b = Bundle()
    b.source = path
    for obj in list(bpy.context.scene.objects):
        if obj.type in {'CAMERA', 'LIGHT'}:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        if _is_junk(obj):
            b.junk.append(obj.name)
            bpy.data.objects.remove(obj, do_unlink=True)

    b.meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    arms = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    b.armature = arms[0] if arms else None
    b.actions = sorted(a.name for a in bpy.data.actions)

    # ★ 修复：glTF 导入器会给骨架挂一个 active action 并把骨头摆到第 1 帧，
    #   而 pose bone 的 matrix_basis 是**持久状态** —— 不清掉的话，下面量的包围盒
    #   是"某段动画第 1 帧"的姿势，不是出厂静止姿。实测假人被 walk 压到地下 66mm，
    #   接地门禁直接误判。这里复位骨骼，但不碰 NLA 轨道（后面取动作还要用）。
    for arm in arms:
        for pb in arm.pose.bones:
            pb.matrix_basis = Matrix.Identity(4)
    if arms:
        bpy.context.view_layer.update()

    mn, mx = world_bbox(b.meshes)
    b.mn, b.mx = mn, mx

    log("GLB", "%s  mesh=%d  tris=%d  bones=%d  bbox=%.2f×%.2f×%.2f  junk=%s"
        % (os.path.basename(path), len(b.meshes), count_tris(b.meshes),
           len(b.armature.data.bones) if b.armature else 0,
           b.size.x, b.size.y, b.size.z, b.junk or "-"))
    return b


def count_tris(objs) -> int:
    total = 0
    for o in objs:
        if o.type != 'MESH':
            continue
        me = o.data
        me.calc_loop_triangles()
        total += len(me.loop_triangles)
    return total


def _eval_mesh(obj, dg):
    """取骨架形变后的网格（量包围盒要按**摆好姿势**的算）。"""
    try:
        ev = obj.evaluated_get(dg)
        return ev.to_mesh()
    except Exception:
        return None


def world_bbox(objs, z_lo=None):
    """世界坐标包围盒；z_lo 给了就只取 z ≥ z_lo 的顶点。

    ★ 不能用 obj.bound_box：glTF 导入的包围盒会带上空壳，也不含骨架形变。
    """
    dg = bpy.context.evaluated_depsgraph_get()
    mn = Vector((1e18, 1e18, 1e18))
    mx = Vector((-1e18, -1e18, -1e18))
    any_v = False
    for o in objs:
        if o.type != 'MESH':
            continue
        me = _eval_mesh(o, dg)
        tmp = me is not None
        if me is None:
            me = o.data
        mw = o.matrix_world
        for v in me.vertices:
            w = mw @ v.co
            if z_lo is not None and w.z < z_lo:
                continue
            any_v = True
            if w.x < mn.x:
                mn.x = w.x
            if w.y < mn.y:
                mn.y = w.y
            if w.z < mn.z:
                mn.z = w.z
            if w.x > mx.x:
                mx.x = w.x
            if w.y > mx.y:
                mx.y = w.y
            if w.z > mx.z:
                mx.z = w.z
        if tmp:
            o.evaluated_get(dg).to_mesh_clear()
    if not any_v:
        return Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0))
    return mn, mx


def bbox_corners(mn: Vector, mx: Vector):
    return [Vector((x, y, z)) for x in (mn.x, mx.x) for y in (mn.y, mx.y) for z in (mn.z, mx.z)]


def sample_points(objs, limit: int = 1400, z_lo=None):
    """取「剪影点云」：真实顶点的抽样 + 六个轴极值点。

    ★ 构图不能用包围盒 8 角点：俯角一拉开，盒子的上后角在头顶上方的**空气**里，
      按它卡 fill 会把人物缩到画面一半（实测 42° 机位差 0.71 倍）。
      用顶点云卡，量到的就是真剪影。
    """
    dg = bpy.context.evaluated_depsgraph_get()
    allpts = []
    for o in objs:
        if o.type != 'MESH':
            continue
        me = _eval_mesh(o, dg)
        tmp = me is not None
        if me is None:
            me = o.data
        mw = o.matrix_world
        for v in me.vertices:
            w = mw @ v.co
            if z_lo is not None and w.z < z_lo:
                continue
            allpts.append(w)
        if tmp:
            o.evaluated_get(dg).to_mesh_clear()
    if not allpts:
        return []
    # 抽样（保留首尾），再补 6 个轴极值，保证剪影边界不丢
    step = max(1, len(allpts) // max(limit, 1))
    pts = allpts[::step]
    for axis in range(3):
        pts.append(min(allpts, key=lambda p: p[axis]))
        pts.append(max(allpts, key=lambda p: p[axis]))
    return pts


# ---------------------------------------------------------------- 灯光 / 世界 / 地板

def add_sun(spec: dict, color=None) -> None:
    li = bpy.data.lights.new(spec["name"], 'SUN')
    li.energy = spec["energy"]
    li.color = color if color else spec["color"]
    li.angle = math.radians(spec.get("angle", 6.0))
    ob = bpy.data.objects.new(spec["name"], li)
    bpy.context.collection.objects.link(ob)
    ob.rotation_euler = [math.radians(a) for a in spec["rot"]]


def build_light_rig(faction: str) -> None:
    """统一手办三点光：暖主 + 冷补 + 帮派色轮廓（轮廓光要强，负责把形体剥开）。"""
    pal = faction_palette(faction)
    add_sun(LIGHT_KEY)
    add_sun(LIGHT_FILL)
    add_sun(LIGHT_RIM, color=pal["rim"])


def build_world(dark=(0.030, 0.036, 0.048), strength=0.9) -> None:
    """暗底世界：只当环境光用（背板由 PIL 画，所以透明/聚光两种用法共用同一次渲染）。"""
    w = bpy.data.worlds.new("工作室")
    bpy.context.scene.world = w
    try:
        w.use_nodes = True
    except Exception:
        pass
    nt = w.node_tree
    bg = nt.nodes.get("Background")
    if bg is None:
        bg = nt.nodes.new("ShaderNodeBackground")
        out = nt.nodes.new("ShaderNodeOutputWorld")
        nt.links.new(bg.outputs[0], out.inputs[0])
    bg.inputs[0].default_value = (dark[0], dark[1], dark[2], 1.0)
    bg.inputs[1].default_value = strength


def add_grid_floor(center: Vector, span: float, step: float = 1.0) -> None:
    """1m 格地板（QC 第 4 格用）：Brick 纹理画线，UV 比例 = 1 格 1 米。"""
    bpy.ops.mesh.primitive_plane_add(size=span, location=(center.x, center.y, center.z))
    pl = bpy.context.object
    pl.name = "1m格地板"
    mat = bpy.data.materials.new("格地板材质")
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.92
    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.squash = 0.0
    brick.inputs["Scale"].default_value = span / step
    brick.inputs["Mortar Size"].default_value = 0.012
    brick.inputs["Mortar Smooth"].default_value = 0.0
    brick.inputs["Brick Width"].default_value = 1.0
    brick.inputs["Row Height"].default_value = 1.0
    brick.inputs["Color1"].default_value = (0.21, 0.23, 0.26, 1.0)
    brick.inputs["Color2"].default_value = (0.18, 0.20, 0.23, 1.0)
    brick.inputs["Mortar"].default_value = (0.07, 0.08, 0.10, 1.0)
    nt.links.new(tc.outputs["UV"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    pl.data.materials.append(mat)


# ---------------------------------------------------------------- 动作 / 姿势

def actions_of(arm) -> dict:
    """骨架自己带的那批动作。

    ★ 不能直接 `bpy.data.actions.get("attack")`：同一个 GLB 导入两次，
      贡献库会变成 attack / attack.001 / attack.002，取到的是**别人**的动作，
      槽位对不上，摆出来是 rest pose。只有 NLA 条能分清谁是谁的。
    """
    out = {}
    ad = arm.animation_data if arm else None
    if not ad:
        return out
    for track in ad.nla_tracks:
        for strip in track.strips:
            if strip.action:
                out.setdefault(strip.action.name, strip.action)
    if ad.action:
        out.setdefault(ad.action.name, ad.action)
    return out


def _action_base(name: str) -> str:
    """去掉 Blender 的重名后缀：`shoot.001` → `shoot`。"""
    return name.split(".")[0].lower()


def pick_action(arm, names):
    acts = actions_of(arm)
    wanted = []
    for n in names:
        if n not in wanted:
            wanted.append(n)
        for alias in ACTION_ALIASES.get(n, ()):
            if alias not in wanted:
                wanted.append(alias)
    for w in wanted:                       # 1) 去后缀精确匹配
        for name, a in acts.items():
            if _action_base(name) == w.lower():
                return a
    for w in wanted:                       # 2) 前缀匹配（attack_fwd 之类）
        for name, a in acts.items():
            if _action_base(name).startswith(w.lower()):
                return a
    for a in acts.values():                # 3) 兜底：第一个有帧的
        if a.frame_range[1] > a.frame_range[0]:
            return a
    return None


def pose_armature(arm, names, pct: float):
    """把骨架摆到某个动作的 pct 帧，并**冻结**成静态姿势。

    冻结的原因：一次出图只摆一个姿势，但 `frame_set` 是全场景的；
    做法是设帧 → 让 F-Curve 求值写进属性 → 解绑 action，姿势就留在属性里了。
    """
    if arm is None or arm.animation_data is None:
        return None, None
    ad = arm.animation_data
    for track in ad.nla_tracks:
        track.mute = True
    act = pick_action(arm, names)
    if act is None:
        return None, None
    ad.action = act
    if hasattr(ad, "action_slot") and getattr(act, "slots", None):
        try:
            ad.action_slot = act.slots[0]
        except Exception:
            pass
    f0, f1 = act.frame_range
    frame = f0 + (f1 - f0) * max(0.0, min(1.0, pct))
    sc = bpy.context.scene
    sc.frame_set(int(frame), subframe=float(frame - int(frame)))
    bpy.context.view_layer.update()
    ad.action = None                       # 解绑：姿势留在 pose bone 属性里
    bpy.context.view_layer.update()
    return act.name, frame


def apply_pose(b: Bundle, pct: float = 0.30, want=None):
    """挑一个动作摆到 pct 帧。返回 (动作名, 帧号)。

    ★ NLA 轨道必须先全静音：glTF 导入把每个动作都塞成一条 NLA，
      不静音的话 action 被 NLA 覆盖，摆出来的永远是 idle。
    """
    return pose_armature(b.armature, want or ACTION_PRIORITY, pct)


# ---------------------------------------------------------------- 相机

def cam_dir(az_deg: float, pitch_deg: float) -> Vector:
    """从「注视点」指向「相机」的单位向量。

    az=0 → 相机在 +Y（正对模型脸）；az=+90 → 相机在 +X（看模型左侧）。
    """
    az = math.radians(az_deg)
    el = math.radians(pitch_deg)
    return Vector((math.cos(el) * math.sin(az), math.cos(el) * math.cos(az), math.sin(el)))


def _proj(cam, res_w: int, res_h: int):
    """相机投影矩阵（含 lens shift）。

    ★ 必须走 `calc_matrix_camera`：自己用 tan 算 NDC 的话，`shift_y` 根本不参与，
      平移镜头 = 空操作（第 3 版就栽在这，卡面永远压不到下边缘）。
    """
    dg = bpy.context.evaluated_depsgraph_get()
    try:
        return cam.calc_matrix_camera(dg, x=res_w, y=res_h)
    except TypeError:                     # 老版本多两个参数
        return cam.calc_matrix_camera(dg, x=res_w, y=res_h, scale_x=1.0, scale_y=1.0)


def project_ndc(cam, points, res_w: int, res_h: int):
    """世界点 → NDC（x/y ∈ [-1,1]，1 = 画面边缘）。"""
    bpy.context.view_layer.update()
    P = _proj(cam, res_w, res_h)
    V = cam.matrix_world.inverted()
    out = []
    for p in points:
        q = V @ p
        c = P @ Vector((q.x, q.y, q.z, 1.0))
        w = c.w if abs(c.w) > 1e-9 else 1e-9
        out.append((c.x / w, c.y / w))
    return out


def make_camera(name: str, focal: float, res_w: int, res_h: int):
    cam_d = bpy.data.cameras.new(name)
    cam_d.lens = focal
    cam_d.sensor_width = 36.0
    cam_d.sensor_fit = 'AUTO'
    cam = bpy.data.objects.new(name, cam_d)
    bpy.context.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    return cam


def aim(cam, target: Vector) -> None:
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()


def _need_ratio(cam, points, res_w: int, res_h: int, axis="max") -> float:
    """内容在画面里占的「半幅比例」（1.0 = 刚好贴边）。

    axis='y'      只卡高度
    axis='yrange' 卡「投影高度的一半」（＝画面高度的占比 × 1）
    axis='max'    两轴取严（全景，谁先满谁算）
    """
    vals = project_ndc(cam, points, res_w, res_h)
    ys = [v[1] for v in vals]
    if axis == "y":
        return max(abs(y) for y in ys)
    if axis == "yrange":
        return (max(ys) - min(ys)) * 0.5
    return max(max(abs(v[0]) for v in vals), max(abs(y) for y in ys))


def solve_frame(cam, points, target: Vector, az: float, pitch: float,
                fill: float, res_w: int, res_h: int, seed_dist=None,
                axis: str = "max") -> float:
    """迭代求距离，让内容占到画面的 fill（0.88 = 88%）。

    收敛依据：投影尺寸 ∝ 1/距离，所以 dist *= need/fill 两三步就到位。
    """
    d = cam_dir(az, pitch)
    dist = seed_dist
    if not dist:
        extent = 0.0
        for p in points:
            extent = max(extent, (p - target).length)
        dist = max(extent * 2.4, 0.6)
    for _ in range(12):
        cam.location = target + d * dist
        aim(cam, target)
        need = _need_ratio(cam, points, res_w, res_h, axis)
        if need < 1e-6:
            dist *= 0.5
            continue
        ratio = need / max(fill, 1e-4)
        dist *= ratio
        if abs(ratio - 1.0) < 0.003:
            break
    cam.location = target + d * dist
    aim(cam, target)
    return dist


def ndc_y_range(cam, points, res_w: int, res_h: int):
    """投影后的竖向 NDC 范围（-1 底 / +1 顶）。"""
    vals = project_ndc(cam, points, res_w, res_h)
    ys = [v[1] for v in vals]
    return min(ys), max(ys)


def shift_vertical(cam, points, res_w: int, res_h: int, want_lo: float) -> None:
    """平移镜头，让内容下沿落在画面 want_lo（NDC，-1=底, +1=顶）。

    Blender 的 shift_y 单位在不同版本有出入，这里用**数值导数**解，
    不依赖文档口径：测一次 d(ndc)/d(shift)，一步解方程。
    """
    def lo(shift):
        cam.data.shift_y = shift
        return ndc_y_range(cam, points, res_w, res_h)[0]

    base = lo(cam.data.shift_y)
    h = 1e-3
    slope = (lo(cam.data.shift_y + h) - base) / h
    if abs(slope) < 1e-9:
        return
    cam.data.shift_y = cam.data.shift_y + (want_lo - base) / slope
    bpy.context.view_layer.update()


def center_vertical(cam, points, res_w: int, res_h: int) -> None:
    """把内容的**投影**范围摆正居中。

    ★ 3D 包围盒居中 ≠ 画面居中：透视下靠近相机的下沿投影得更低，
      直接按 3D 中心对焦会得到「头上 26% 空白、脚下顶到边」的怪构图。
    """
    lo, hi = ndc_y_range(cam, points, res_w, res_h)
    shift_vertical(cam, points, res_w, res_h, want_lo=-(hi - lo) * 0.5)


def center_horizontal(cam, points, res_w: int, res_h: int) -> None:
    """水平方向居中（同样走 lens shift 的数值导数，不碰几何）。

    35° 方位角的建筑投影天然左重右轻（实测兵营 左 21px / 右 12px），
    只压竖向会把这点不对称放大成"歪着摆"的观感。
    """
    def mid(shift):
        cam.data.shift_x = shift
        xs = [v[0] for v in project_ndc(cam, points, res_w, res_h)]
        return (max(xs) + min(xs)) * 0.5

    base = mid(cam.data.shift_x)
    h = 1e-3
    slope = (mid(cam.data.shift_x + h) - base) / h
    if abs(slope) < 1e-9:
        return
    cam.data.shift_x = cam.data.shift_x - base / slope
    bpy.context.view_layer.update()


def fit_grounded(cam, points, target: Vector, az: float, pitch: float, res: int,
                 side=SIDE_MARGIN, top=TOP_MARGIN, bottom=BOTTOM_MARGIN) -> float:
    """让内容「填满可用画幅带、且底边留出接地影的位置」。

    ★ 不能只用 solve_frame(fill, axis='max')：`max|x|` 只有在内容居中时才等于半跨，
      透视下建筑顶面离相机更近、投影整体上偏，(0.90 目标) 实际只吃到 72%（实测兵营）。
      这里改成对**真实投影跨度**做不动点：span_x/span_y 直接跟可用带宽比，
      超了就推远、空了就拉近，再重新居中 + 重新压底边。
    """
    d = cam_dir(az, pitch)
    dist = solve_frame(cam, points, target, az, pitch, 0.86, res, res, axis="max")
    allow_x = 2.0 - 4.0 * side
    allow_y = (1.0 - 2.0 * top) - (-1.0 + 2.0 * bottom)
    for _ in range(6):
        center_horizontal(cam, points, res, res)
        center_vertical(cam, points, res, res)
        shift_vertical(cam, points, res, res, want_lo=-1.0 + 2.0 * bottom)
        vals = project_ndc(cam, points, res, res)
        xs = [v[0] for v in vals]
        ys = [v[1] for v in vals]
        k = max((max(xs) - min(xs)) / allow_x, (max(ys) - min(ys)) / allow_y)
        if abs(k - 1.0) < 0.004:
            break
        dist *= k
        cam.location = target + d * dist
        aim(cam, target)
    center_horizontal(cam, points, res, res)
    center_vertical(cam, points, res, res)
    shift_vertical(cam, points, res, res, want_lo=-1.0 + 2.0 * bottom)
    return dist


# ---------------------------------------------------------------- 渲染

def setup_render(res_w: int, res_h: int, samples: int = 64,
                 exposure: float = 0.0, transparent: bool = True) -> str:
    sc = bpy.context.scene
    engine = ""
    for name in ('BLENDER_EEVEE_NEXT', 'BLENDER_EEVEE', 'BLENDER_WORKBENCH'):
        try:
            sc.render.engine = name
            engine = name
            break
        except Exception:
            continue
    sc.render.resolution_x = res_w
    sc.render.resolution_y = res_h
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = bool(transparent)
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '8'
    for attr in ("taa_render_samples", "taa_samples"):
        try:
            setattr(sc.eevee, attr, samples)
            break
        except Exception:
            continue
    try:
        sc.view_settings.view_transform = 'Standard'
    except Exception:
        pass
    try:
        sc.view_settings.look = 'None'
    except Exception:
        pass
    sc.view_settings.exposure = exposure
    return engine


def render_to(path: str) -> None:
    path = os.path.abspath(path)
    ensure_dir(path)
    bpy.context.scene.render.filepath = path
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    log("RENDER", "%s  (%.2fs)" % (os.path.basename(path), time.time() - t0))


# ---------------------------------------------------------------- 成像层（PIL 委派）

_PIL_WORKER_SRC = r'''# -*- coding: utf-8 -*-
"""PIL 合成工 — wi_studio.py 自动生成，勿手改。读 job.json，出 PNG。

三种 job：
  icon  透明底图标：4px 描边（主体之后）+ 贴地软影 + LANCZOS 降到 256
  spot  聚光背板图标：径向渐变背板（没有山/地面/云/地平线）+ 同一套描边/软影
  sheet QC 四格对照表（只有 wi_qc_validator 用）
"""
import json
import math
import os
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

try:
    R = Image.Resampling
except AttributeError:          # Pillow < 9
    R = Image
LANCZOS = getattr(R, "LANCZOS", 1)
BILINEAR = getattr(R, "BILINEAR", 2)
NEAREST = getattr(R, "NEAREST", 0)


def rgb(t):
    if isinstance(t, str):
        t = t.lstrip("#")
        return (int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16))
    return tuple(int(max(0, min(255, c))) for c in t[:3])


def vgrad(w, h, stops):
    """竖向渐变：stops=[(位置0~1, 颜色)]。1 像素宽再横向拉满，零插值噪点。"""
    stops = sorted([(float(p), rgb(c)) for p, c in stops], key=lambda s: s[0])
    col = Image.new("RGB", (1, h))
    data = []
    for y in range(h):
        t = y / float(max(h - 1, 1))
        if t <= stops[0][0]:
            data.append(stops[0][1])
            continue
        if t >= stops[-1][0]:
            data.append(stops[-1][1])
            continue
        for i in range(len(stops) - 1):
            p0, c0 = stops[i]
            p1, c1 = stops[i + 1]
            if p0 <= t <= p1:
                k = (t - p0) / max(p1 - p0, 1e-6)
                k = k * k * (3 - 2 * k)          # smoothstep：过渡不生硬
                data.append(tuple(int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3)))
                break
    col.putdata(data)
    return col.resize((w, h), NEAREST)


def radial(w, h, inner, outer, power=1.0):
    """径向渐变：中心=inner，四角=outer。"""
    m = Image.radial_gradient("L").resize((w, h), BILINEAR)
    if power != 1.0:
        m = m.point(lambda v: int(255 * ((v / 255.0) ** power)))
    return Image.composite(Image.new("RGB", (w, h), rgb(outer)),
                           Image.new("RGB", (w, h), rgb(inner)), m)


def clean_alpha(alpha, floor=6):
    """把 EEVEE 透明片的 8bit 毛边收干净：<=floor 归 0，其余保留（不硬切，保抗锯齿）。"""
    return alpha.point(lambda v: 0 if v <= floor else v)


def contour_layer(alpha, px, color):
    """外描边：膨胀 alpha - 原 alpha = 一圈边。px 支持小数（两次膨胀叠透明度）。"""
    px = float(px)
    if px <= 0:
        return None
    k = int(math.ceil(px))
    size = 2 * k + 1
    dil = alpha.filter(ImageFilter.MaxFilter(size))
    if px < k:                              # 小数：按比例混一次小一号的膨胀
        inner = alpha.filter(ImageFilter.MaxFilter(2 * (k - 1) + 1)) if k > 1 else alpha
        dil = Image.blend(inner, dil, px - (k - 1))
    ring = ImageChops.subtract(dil, alpha)
    layer = Image.new("RGBA", alpha.size, rgb(color) + (0,))
    layer.putalpha(ring)
    return layer


def ellipse_shadow(w, h, cx, cy, rx, ry, color, alpha, blur):
    """贴地软影：4× 超采样画椭圆，再模糊 —— 永远不是硬黑盘。"""
    ss = 4
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).ellipse([(cx - rx) * ss, (cy - ry) * ss,
                              (cx + rx) * ss, (cy + ry) * ss], fill=255)
    m = m.resize((w, h), LANCZOS)
    if blur > 0:
        m = m.filter(ImageFilter.GaussianBlur(blur))
    m = m.point(lambda v: int(v * alpha))
    layer = Image.new("RGBA", (w, h), rgb(color) + (0,))
    layer.putalpha(m)
    return layer


def vignette(im, strength):
    if strength <= 0:
        return im
    w, h = im.size
    m = Image.radial_gradient("L").resize((w, h), BILINEAR)
    a = m.point(lambda v: int(255 * (1.0 - strength * (v / 255.0) ** 1.4)))
    mult = Image.merge("RGB", (a, a, a))
    rgbim = ImageChops.multiply(im.convert("RGB"), mult)
    out = im.copy()
    out.paste(rgbim, (0, 0))
    return out


def load_font(size, bold=False):
    cands = []
    if os.name == "nt":
        base = os.environ.get("WINDIR", r"C:\Windows") + r"\Fonts"
        cands += [os.path.join(base, "msyhbd.ttc" if bold else "msyh.ttc"),
                  os.path.join(base, "segoeuib.ttf" if bold else "segoeui.ttf"),
                  os.path.join(base, "arialbd.ttf" if bold else "arial.ttf")]
    cands += ["/System/Library/Fonts/PingFang.ttc",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for p in cands:
        try:
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def fit_text(draw, text, font, max_w):
    """超宽就截断加省略号。"""
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def open_fg(path, w, h):
    im = Image.open(path)
    im.load()
    return im.convert("RGBA").resize((w, h), LANCZOS)


# ------------------------------------------------------------------ 主体：描边 + 软影

def subject_layer(job):
    """原片 → (干净主体, 干净剪影)。alpha 门槛统一在这里，三条出口共用。"""
    src = Image.open(job["src"])
    src.load()
    src = src.convert("RGBA")
    W, H = src.size
    a = clean_alpha(src.getchannel("A"))
    src = src.copy()
    src.putalpha(a)
    solid = a.point(lambda v: 255 if v >= 128 else 0)
    return src, solid, W, H


def grounded(job, src, solid, W, H):
    """透明画布：贴地软影（最底）→ 4px 描边 → 主体。"""
    k = W / 512.0                                   # 512 基准 → 实际边长
    box = solid.getbbox()
    if box is None:
        raise SystemExit("EMPTY_SILHOUETTE")
    l, t, r, b = box
    sw = max(r - l, 1)
    blur = float(job.get("shadow_blur", 10.0)) * k
    rx = max(sw * 0.30, 6.0 * k)
    ry = max(sw * 0.060, 5.0 * k)
    cy = b - ry * 0.20                              # 压在脚跟线上：一半盖住脚、一半拖在外面
    cy = min(cy, H - ry - blur * 1.25)              # ★ 影子不许被画框裁掉（裁掉=没接地）
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out = Image.alpha_composite(out, ellipse_shadow(
        W, H, (l + r) * 0.5, cy, rx, ry,
        job.get("shadow_color", "#0B0806"),
        float(job.get("shadow_alpha", 0.28)), blur))
    cl = contour_layer(solid, float(job.get("contour_px", 4.0)) * k,
                       job.get("contour", "#1E1612"))
    if cl is not None:
        out = Image.alpha_composite(out, cl)
    return Image.alpha_composite(out, src)


def do_icon(job):
    """透明 RGBA：主体与投影之外 alpha 恒为 0。"""
    src, solid, W, H = subject_layer(job)
    out = grounded(job, src, solid, W, H)
    n = int(job.get("out_size", 256))
    out = out.resize((n, n), LANCZOS)
    out.save(job["dst"], "PNG", optimize=True)
    return "icon"


def do_spot(job):
    """纯径向聚光背板（不是风景）：没有山、没有地面、没有云、没有地平线。"""
    src, solid, W, H = subject_layer(job)
    box = solid.getbbox() or (0, 0, W, H)
    l, t, r, b = box
    # 光心对准人物胸口（纵向 42% 处），比死板的画布中心更像"打光"
    glow = radial(W, H, job["bg_top"], job["bg_bottom"],
                  power=float(job.get("spot_power", 1.15))).convert("RGBA")
    dx = int(round((l + r) * 0.5 - W * 0.5))
    dy = int(round((t + (b - t) * 0.42) - H * 0.5))
    glow = ImageChops.offset(glow, dx, dy)
    glow = vignette(glow, float(job.get("vignette", 0.18)))
    out = Image.alpha_composite(glow, grounded(job, src, solid, W, H))
    n = int(job.get("out_size", 256))
    out = out.resize((n, n), LANCZOS)
    out.save(job["dst"], "PNG", optimize=True)
    return "spot"


def do_sheet(job):
    """4 格对照表：顶栏 HUD + 4 张图 + 每格角标（QC 专用）。"""
    W, H = job["w"], job["h"]
    hud = int(job.get("hud", 80))
    out = Image.new("RGB", (W, H), rgb(job["bg"]))
    draw = ImageDraw.Draw(out)
    draw.rectangle([0, 0, W, hud - 1], fill=rgb(job["bar"]))
    draw.rectangle([0, hud - 1, W, hud], fill=rgb(job["accent"]))

    ok = bool(job.get("pass", False))
    badge = "PASS" if ok else "FAIL"
    f_badge = load_font(18, bold=True)
    f_hud = load_font(19)
    bw = int(draw.textlength(badge, font=f_badge)) + 22
    col = rgb(job["ok_color"] if ok else job["fail_color"])
    draw.rounded_rectangle([14, 16, 14 + bw, hud - 20], radius=7, fill=col)
    draw.text((14 + 11, hud // 2), badge, font=f_badge, fill=(12, 14, 18), anchor="lm")

    text = job.get("hud_text", "")
    text = fit_text(draw, text, f_hud, W - (14 + bw) - 40)
    draw.text((14 + bw + 14, hud // 2), text, font=f_hud, fill=rgb(job["fg"]), anchor="lm")

    pw = W // 4
    ph = H - hud
    f_tag = load_font(14, bold=True)
    for i, src in enumerate(job["panels"]):
        x = i * pw
        tile = vgrad(pw, ph, [(0.0, job["panel_top"]), (1.0, job["panel_bottom"])]).convert("RGBA")
        im = open_fg(src, pw, ph)
        tile = Image.alpha_composite(tile, im)
        tile = vignette(tile, 0.22).convert("RGB")
        out.paste(tile, (x, hud))
        if i:
            draw.rectangle([x, hud, x, H], fill=rgb(job["divider"]))
        tag = job.get("tags", [""] * 4)[i]
        if tag:
            tw = int(draw.textlength(tag, font=f_tag)) + 12
            draw.rectangle([x + 8, hud + 8, x + 8 + tw, hud + 26], fill=(10, 13, 18))
            draw.text((x + 14, hud + 17), tag, font=f_tag, fill=rgb(job["accent"]), anchor="lm")
    out.save(job["dst"], "PNG", optimize=True)
    return "sheet"


# ======================================================================
# War3 重彩半身像（Heavy-Painterly Pure Headshot）—— 4 段滤镜
# ======================================================================
#
# 口径（全部可调，默认值就是验收值）：
#   Stage 0  6px 颜色外扩（RGB/Alpha 分离）—— 不先做这步，任何空间滤波都会
#            把透明区的黑混进剪影边缘，256 px 上是一圈脏灰边。
#   Stage 1  Kuwahara r=3，与原始 RGB 按 78/22 混合 —— 大块笔触 + 保留微倒角高光。
#   Stage 2  亮度 Sobel → 暖褐墨线（#1A110C），只压内部结构折痕，38~45% 乘算。
#   Stage 3  S 曲线 + 分离调色（高光偏金 / 暗部偏靛）+ 饱和 +20%
#            + 自发光溢出（luma>0.88 高斯 r=10，45% screen）。
#   Stage 4  画布织纹 4.5% → 还原原始 alpha → Lanczos 降采样 256
#            → UnsharpMask(1.0/85/2) → 2px 外描边 #1C1410。**不画接地影**。

def _w_shift(x, dy, dx):
    """整数平移，越界补 0（不用 np.roll：跨边会把对侧颜色卷进来）。"""
    import numpy as np
    out = np.zeros_like(x)
    h, w = x.shape[:2]
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[yd, xd] = x[ys, xs]
    return out


def _w_luma(px):
    return px[..., 0] * 0.2126 + px[..., 1] * 0.7152 + px[..., 2] * 0.0722


def _w_bleed(px, a, n):
    """Stage 0：把剪影内的颜色向透明区外扩 n 像素。"""
    import numpy as np
    known = a > 0.02
    if not known.any():
        return px
    out = px * known[..., None]
    k = known.copy()
    for _ in range(int(n)):
        acc = np.zeros_like(out)
        cnt = np.zeros(k.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                acc += _w_shift(out, dy, dx) * _w_shift(k, dy, dx)[..., None]
                cnt += _w_shift(k, dy, dx).astype(np.float32)
        new = (~k) & (cnt > 0)
        if not new.any():
            break
        out[new] = acc[new] / cnt[new][:, None]
        k = k | new
    return out


def _w_kuwahara(px, r):
    """向量化 Kuwahara（4 象限取方差最小者）。r=3 → 7×7 窗，四象限各 4×4。"""
    import numpy as np
    h, w, _ = px.shape
    pad = r + 1
    P = np.pad(px, ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    S = np.zeros((P.shape[0] + 1, P.shape[1] + 1, 3), np.float64)
    S[1:, 1:] = P.cumsum(0).cumsum(1)
    S2 = np.zeros_like(S)
    S2[1:, 1:] = (P * P).cumsum(0).cumsum(1)
    ys = np.arange(h) + pad - r
    xs = np.arange(w) + pad - r
    n = float((r + 1) * (r + 1))
    means, vars_ = [], []
    for dy in (0, r + 1):
        for dx in (0, r + 1):
            y0, x0 = ys + dy, xs + dx
            y1, x1 = y0 + (r + 1), x0 + (r + 1)
            s = (S[y1][:, x1] - S[y0][:, x1] - S[y1][:, x0] + S[y0][:, x0])
            s2 = (S2[y1][:, x1] - S2[y0][:, x1] - S2[y1][:, x0] + S2[y0][:, x0])
            m = s / n
            v = s2 / n - m * m
            means.append(m.astype(np.float32))
            vars_.append(v.mean(axis=2))
    stack = np.stack(means, 0)
    var = np.stack(vars_, 0)
    idx = var.argmin(0)
    return np.take_along_axis(stack, idx[None, :, :, None], 0)[0]


def _w_conv3(a, k):
    import numpy as np
    p = np.pad(a, 1, mode="edge")
    out = np.zeros_like(a)
    for i in range(3):
        for j in range(3):
            out = out + k[i, j] * p[i:i + a.shape[0], j:j + a.shape[1]]
    return out


def _w_sobel(l):
    import numpy as np
    kx = np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]], np.float32) / 8.0
    gx = _w_conv3(l, kx)
    gy = _w_conv3(l, kx.T.copy())
    return np.sqrt(gx * gx + gy * gy)


def _w_scurve(px, k):
    import numpy as np
    x = np.clip(px, 0.0, 1.0)
    s = x * x * (3.0 - 2.0 * x)
    return np.clip(x + k * (s - x), 0.0, 1.0)


def _w_split_tone(px, warm, cool):
    import numpy as np
    l = _w_luma(px)[..., None]
    hi = np.clip((l - 0.5) / 0.5, 0.0, 1.0)
    lo = np.clip((0.5 - l) / 0.5, 0.0, 1.0)
    hi = hi * hi * (3 - 2 * hi)
    lo = lo * lo * (3 - 2 * lo)
    wv = np.array([0.95, 0.55, -0.30], np.float32)
    cv = np.array([-0.22, 0.02, 1.00], np.float32)
    return px + hi * warm * wv + lo * cool * cv


def _w_saturate(px, s):
    l = _w_luma(px)[..., None]
    return l + (px - l) * s


def _w_bloom(px, thr, radius, strength):
    import numpy as np
    l = _w_luma(px)
    m = np.clip((l - thr) / max(1.0 - thr, 1e-6), 0.0, 1.0)[..., None]
    bright = np.clip(px, 0.0, None) * m
    im = Image.fromarray((np.clip(bright, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    im = im.filter(ImageFilter.GaussianBlur(float(radius)))
    bl = np.asarray(im).astype(np.float32) / 255.0
    return 1.0 - (1.0 - np.clip(px, 0.0, 1.0)) * (1.0 - bl * strength)


def _w_canvas(px, op):
    import numpy as np
    h, w, _ = px.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    weave = 0.5 + 0.5 * np.sin(xx * math.pi * 0.5) * np.sin(yy * math.pi * 0.5)
    rng = np.random.default_rng(20261208)
    noise = rng.random((h, w), dtype=np.float32)
    g = 0.62 * weave + 0.38 * noise
    return px * (1.0 - op + 2.0 * op * g)[..., None]


def _w_stroke(im, px, color):
    """外描边：只在剪影外侧加一圈，绝不压进主体。"""
    a = im.getchannel("A")
    dil = a.filter(ImageFilter.MaxFilter(2 * int(px) + 1))
    ring = ImageChops.subtract(dil, a)
    layer = Image.new("RGBA", im.size, rgb(color) + (0,))
    layer.putalpha(ring)
    return Image.alpha_composite(layer, im)


def do_war3(job):
    """War3 重彩半身像：512 原片 → 256 透明 RGBA 图标。"""
    import numpy as np
    src = Image.open(job["src"])
    src.load()
    src = src.convert("RGBA")
    arr = np.asarray(src).astype(np.float32)
    px = arr[:, :, :3] / 255.0
    alpha = arr[:, :, 3]
    a = np.where(alpha <= float(job.get("alpha_floor", 6)), 0.0, alpha) / 255.0
    # ★ 半透明胶体：外壳 alpha 只有 0.65，直接落盘会得到一张"半透的图标"。
    #   头像是一张**画**，不是透明模型 —— 这里按 gain 把内部压满，
    #   边缘仍保留抗锯齿梯度（0.65×2.6 = 1.0，0.2×2.6 = 0.52）。
    gain = float(job.get("alpha_gain", 1.0) or 1.0)
    if gain != 1.0:
        a = np.clip(a * gain, 0.0, 1.0)

    # Stage 0 —— 颜色外扩（必须先于任何空间滤波）
    px = _w_bleed(px, a, int(job.get("bleed_px", 6)))

    # Stage 1 —— 厚笔触色块
    kuw = _w_kuwahara(px, int(job.get("kuwahara_r", 3)))
    mix = float(job.get("kuwahara_mix", 0.78))
    px = mix * kuw + (1.0 - mix) * px

    # Stage 2 —— 内部折痕墨线
    mag = _w_sobel(_w_luma(px))
    lo, hi = float(job.get("ink_lo", 0.050)), float(job.get("ink_hi", 0.260))
    t = np.clip((mag - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    ink = (t * float(job.get("ink_strength", 0.42)))[..., None]
    ink_c = np.array(rgb(job.get("ink_color", "#1A110C")), np.float32) / 255.0
    px = px * (1.0 - ink) + ink_c[None, None, :] * ink

    # Stage 3 —— 重彩调色 + 自发光溢出
    px = _w_scurve(px, float(job.get("s_curve", 0.42)))
    px = _w_split_tone(px, float(job.get("warm", 0.055)),
                       float(job.get("cool", 0.070)))
    px = _w_saturate(px, float(job.get("saturation", 1.20)))
    px = _w_bloom(px, float(job.get("bloom_thr", 0.88)),
                  float(job.get("bloom_radius", 10.0)),
                  float(job.get("bloom_strength", 0.45)))

    # Stage 4 —— 画布纹 + 还原 alpha + 降采样 + 锐化 + 外描边
    px = _w_canvas(px, float(job.get("canvas", 0.045)))
    rgba = np.dstack([np.clip(px, 0.0, 1.0) * 255.0, a * 255.0])
    im = Image.fromarray(rgba.astype(np.uint8), "RGBA")
    n = int(job.get("out_size", 256))
    rgb_im = im.convert("RGB").resize((n, n), LANCZOS)
    a_im = im.getchannel("A").resize((n, n), LANCZOS)
    rgb_im = rgb_im.filter(ImageFilter.UnsharpMask(
        radius=float(job.get("sharpen_radius", 1.0)),
        percent=int(job.get("sharpen_percent", 85)),
        threshold=int(job.get("sharpen_threshold", 2))))
    out = rgb_im.convert("RGBA")
    a_im = a_im.point(lambda v: 0 if v <= 8 else v)
    out.putalpha(a_im)
    out = _w_stroke(out, int(job.get("stroke_px", 2)),
                    job.get("stroke", "#1C1410"))
    out.save(job["dst"], "PNG", optimize=True)
    return "war3"


def main():
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        job = json.load(f)
    mode = job.get("mode")
    fn = {"icon": do_icon, "spot": do_spot, "sheet": do_sheet,
          "war3": do_war3}.get(mode)
    if fn is None:
        print("BAD_MODE %s" % mode)
        return 2
    kind = fn(job)
    # ★ 只打 ASCII：Windows 上 stdout 被重定向时是 cp936，中文路径会让 worker 崩掉
    print("OK %s" % kind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''

_PIL_PY = None          # 缓存：带 Pillow 的解释器（None=还没找，[]=没找到）
_PIL_WORKER = None      # 缓存：worker 临时文件路径


def _probe_python(argv):
    try:
        r = subprocess.run(argv + ["-c", "import PIL;print(PIL.__version__)"],
                           capture_output=True, timeout=20)
        return r.returncode == 0 and r.stdout.strip() != b""
    except Exception:
        return False


def find_pil_python():
    """找一个能 `import PIL` 的解释器。优先 WI_PYTHON，其次 PATH 上的 python。"""
    global _PIL_PY
    if _PIL_PY is not None:
        return _PIL_PY
    cands = []
    env = os.environ.get("WI_PYTHON")
    if env:
        cands.append([env])
    for name in ("python", "python3"):
        p = shutil.which(name)
        if p:
            cands.append([p])
    p = shutil.which("py")
    if p:
        cands += [[p, "-3"], [p]]
    cands.append([sys.executable])          # Blender 自带（通常没 Pillow，兜底）
    for argv in cands:
        if _probe_python(argv):
            _PIL_PY = argv
            log("PIL", "合成解释器 = %s" % " ".join(argv))
            return _PIL_PY
    _PIL_PY = []
    log("WARN", "找不到带 Pillow 的 Python（可设 WI_PYTHON 指定），改用原片直缩兜底")
    return _PIL_PY


def _worker_path() -> str:
    global _PIL_WORKER
    if _PIL_WORKER and os.path.exists(_PIL_WORKER):
        return _PIL_WORKER
    d = os.path.join(tempfile.gettempdir(), "wi_studio_pil")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "wi_pil_worker.py")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(_PIL_WORKER_SRC)
    _PIL_WORKER = p
    return p


def composite(job: dict) -> bool:
    """把 job 交给 PIL 工合成。返回 True=成功。

    ★ 路径必须转绝对：Blender 在 Windows 上跑 `-b` 时自己的 CWD 可能是 C:\\，
      相对路径会在 C 盘根下凭空造目录（踩过一次）。
    """
    job = dict(job)
    for k in ("src", "dst"):
        if job.get(k):
            job[k] = os.path.abspath(job[k])
    ensure_dir(job["dst"])
    py = find_pil_python()
    if py:
        d = os.path.join(tempfile.gettempdir(), "wi_studio_pil")
        os.makedirs(d, exist_ok=True)
        jp = os.path.join(d, "job_%d.json" % int(time.time() * 1000))
        with open(jp, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        try:
            r = subprocess.run(py + [_worker_path(), jp], capture_output=True, timeout=300)
            out = (r.stdout or b"").decode("utf-8", "replace").strip()
            err = (r.stderr or b"").decode("utf-8", "replace").strip()
            if r.returncode == 0 and os.path.exists(job["dst"]):
                log("COMPOSE", out or "ok")
                return True
            log("FAIL", "PIL 合成失败 rc=%d %s %s" % (r.returncode, out, err[-400:]))
        except Exception as exc:
            log("FAIL", "PIL 合成异常：%s" % exc)
        finally:
            try:
                os.remove(jp)
            except Exception:
                pass
    return _plain_rgba_resize(job)


def _plain_rgba_resize(job: dict) -> bool:
    """兜底：不装 Pillow 时把 512 原片直接缩到出图尺寸（无描边/无软影，仍是真 RGBA）。"""
    src = job.get("src")
    dst = job["dst"]
    if not src or not os.path.exists(src):
        return False
    img = bpy.data.images.load(src)
    try:
        n = int(job.get("out_size", 256))
        img.scale(n, n)
        img.filepath_raw = os.path.abspath(dst)
        img.file_format = 'PNG'
        img.save()
    finally:
        bpy.data.images.remove(img)
    log("WARN", "Pillow 缺失 → 原片直缩 %s（无描边/无接地影）" % os.path.basename(dst))
    return os.path.exists(dst)


# ---------------------------------------------------------------- 图标机位

def _icon_shot(kind: str) -> dict:
    """按种类给机位参数（全身手办位：脚下要留出接地影的位置）。

    ★ 不再做半身裁切：透明图标要"站在影子上"，半身的底边是画框裁切线，
      接地影无处可落、落上去像脏点。四个兵种统一全身，角度/焦距按体型微调。
    填充率不在这里给：`fit_grounded` 会按真实投影跨度吃满可用画幅带。
    """
    if kind == "cavalry":
        return dict(focal=60.0, az=-32.0, pitch=8.0, target_z=0.50)
    if kind in ("unit", "gnoll"):
        return dict(focal=62.0, az=-30.0, pitch=9.0, target_z=0.50)
    if kind == "slime":
        return dict(focal=55.0, az=-28.0, pitch=16.0, target_z=0.45)
    return dict(focal=48.0, az=38.0, pitch=24.0, target_z=0.50)


def render_icon(glb: str, out: str, kind=None, faction=None, action=None,
                frame_pct=0.30, size=256, bg="transparent", exposure=-0.10,
                supersample=2, dry=False, keep_raw=False) -> dict:
    kind = kind or infer_kind(glb)
    faction = faction or infer_faction(glb)
    out = os.path.abspath(out)
    res = size * supersample
    reset_scene()
    b = import_bundle(glb)
    if not b.meshes:
        raise RuntimeError("没有可用网格：%s" % glb)

    act, frame = apply_pose(b, frame_pct, [action] if action else None)
    if act:
        log("POSE", "%s @ f%.1f" % (act, frame or 0.0))

    shot = _icon_shot(kind)
    h = b.height
    mn, mx = world_bbox(b.meshes)
    target = Vector(((mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5,
                     b.mn.z + h * shot["target_z"]))
    pts = sample_points(b.meshes, 1400) or bbox_corners(mn, mx)

    build_world()
    build_light_rig(faction)
    cam = make_camera("图标机位", shot["focal"], res, res)
    # 填满可用画幅带 + 底边留出接地影（fit_grounded 自己会居中/压底边）
    dist = fit_grounded(cam, pts, target, shot["az"], shot["pitch"], res)

    info = dict(kind=kind, faction=faction, bg=bg, action=act, frame=frame,
                cam_dist=round(dist, 3), focal=shot["focal"], az=shot["az"],
                pitch=shot["pitch"], bbox=[round(v, 3) for v in (mx - mn)],
                height=round(h, 3), size=size)
    if dry:
        log("DRY", json.dumps(info, ensure_ascii=False))
        return info

    engine = setup_render(res, res, 64, exposure, True)
    log("ENGINE", engine)
    tmp = out + ".raw.png"
    render_to(tmp)
    pal = faction_palette(faction)
    job = {
        "mode": "icon" if bg == "transparent" else "spot",
        "src": tmp, "dst": out, "out_size": size,
        "contour": CONTOUR_COLOR, "contour_px": CONTOUR_PX,
        "shadow_color": "#0B0806", "shadow_alpha": SHADOW_ALPHA,
        "shadow_blur": SHADOW_BLUR,
        "bg_top": pal["bg_top"], "bg_bottom": pal["bg_bottom"],
    }
    ok = composite(job)
    if not keep_raw:
        try:
            os.remove(tmp)
        except Exception:
            pass
    info["out"] = out
    info["ok"] = ok
    info["png"] = png_info(out)
    return info


# ---------------------------------------------------------------- War3 重彩半身像
#
# 一条口径：**纯半身像**。idle 第 0 帧、兵器与盾在渲染期临时隐藏、85mm 长焦、
# 头+盔占画高 58~68%、上胸与画框下缘齐平。所有"戏剧性"只存在于这一次临时渲染里，
# 导出的 .glb 一个字节都不改。

HEADSHOT = dict(
    focal=85.0,
    head_fill=0.63,        # 头+盔占画高（SPEC 58~68% 的中值）
    top_margin=0.035,      # 盔顶到画框顶 3.5% 画高
    lead=0.06,             # 鼻尖方向留白（黄金分割前导空间）
    aim_z=0.81,            # 机位注视高度 = 0.81 × H_body
    key_irr=5.60,          # 主光在主体处的辐照度（标定值，见 _area_power）
)

#: 朝向 → 方位角（从 +Y 正面起算，向 +X 转）
FACING_AZ = {"right": 35.0, "left": -35.0}

#: 按种类收窄方位角：**长吻兽头**在 35° 上会被投影成 1.7 个画幅宽，
#: 只能靠缩小 head_fill 保命（脸跟着变小）。收到 26° 后宽度与高度同时成立。
#: 方块人（正方形脸）不受影响，保持 35°。
AZ_SCALE = {"gnoll": 0.86}
FACING_EL = 1.0            # 仰角 -2° ~ +3°

#: 头像横向安全边距（NDC）：长吻兽头 + 35° 方位角投影极宽，
#: 只卡竖向会用"吻部贴边/切冠"换来大脸，这里强制留 10% 侧边。
HEAD_SAFE_X = 0.10

#: 帮派曝光补偿：黑铁/豺狼人的固有色接近黑，按联盟的曝光量会糊成一团墨。
PORTRAIT_EV = {"blackiron": 0.92, "gnoll": 0.35, "arcane": 0.42, "warboss": 0.46,
               "slime_water": 0.02, "slime_leaf": 0.02, "slime_rock": 0.10,
               "slime_boss": 0.06}

#: 帮派轮廓光（War3 重彩：冷天光 + 金边 / 熔炉橙 / 沙漠琥珀 / 秘法翠青 / 熔红）
PORTRAIT_RIM = {
    "alliance": ("#7CC4FF", "#FFE08A"),
    "blackiron": ("#FF6A24", None),
    "gnoll": ("#FF9E44", None),
    "arcane": ("#38F29C", "#B9FFE4"),
    "warboss": ("#FF3B1F", "#FFB08A"),
    "slime_water": ("#6CE6FF", None),
    "slime_leaf": ("#8BFF6E", None),
    "slime_rock": ("#FFB45C", None),
    "slime_boss": ("#FFE169", None),
}


def _s2l(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_lin(h: str):
    s = (h or "#FFFFFF").lstrip("#")
    return tuple(_s2l(int(s[i:i + 2], 16) / 255.0) for i in (0, 2, 4))


def kelvin_rgb(k: float):
    """色温 → 线性 RGB（Tanner Helland 近似，画光够用）。

    ★ 蓝通道的系数是 **138.5177**，不是绿通道的 99.4708 —— 抄错这一个数，
      4200K 会被算成 (255,211,255)：一盏洋红主光。整组头像全部发紫，
      而"紫"在滤镜里又会被当成冷暗部继续加强，越调越紫（实测栽过）。
    """
    t = max(1000.0, min(15000.0, float(k))) / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * ((t - 60.0) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60.0) ** -0.0755148492)
    if t >= 66.0:
        b = 255.0
    elif t <= 19.0:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    return tuple(_s2l(max(0.0, min(255.0, v)) / 255.0) for v in (r, g, b))


def infer_facing(path: str, facing: str = "auto") -> str:
    """auto：玩家/ → right（望向观者右前），敌人/ → left（望向观者左前）。"""
    if facing in ("right", "left"):
        return facing
    low = path.replace("\\", "/")
    if "敌人" in low or "/enemy" in low.lower() or "enemies" in low.lower():
        return "left"
    return "right"


def add_area(name: str, target: Vector, az: float, el: float, dist: float,
             size: float, energy: float, color) -> None:
    li = bpy.data.lights.new(name, 'AREA')
    li.energy = float(energy)
    li.color = color
    li.shape = 'SQUARE'
    li.size = float(size)
    ob = bpy.data.objects.new(name, li)
    bpy.context.collection.objects.link(ob)
    ob.location = target + cam_dir(az, el) * float(dist)
    ob.rotation_euler = (target - ob.location).to_track_quat('-Z', 'Y').to_euler()


def _area_power(irradiance: float, dist: float) -> float:
    """把"主体处的辐照度"换成面光源功率。

    面光源是**半球**发射：L = P/(S²π)，立体角 Ω = S²/d²，所以 E = L·Ω = P/(πd²)。
    ★ 不是点光源的 4πd² —— 用错这个常数，整张图会正好过曝 4 倍（实测踩过：
      顶部 1/4 画幅 85% 像素打爆，还以为是轮廓光的锅）。
    """
    return float(irradiance) * math.pi * float(dist) ** 2


def build_portrait_rig(faction: str, az: float, target: Vector,
                       rim_gain: float = 1.0) -> None:
    """高反差伦勃朗手办光：暖主光 45° 侧上 + 冷补光 20% + 帮派色轮廓光 1.8×。

    `rim_gain`：轮廓光倍率。史莱姆是**半透明胶体**，边缘会把轮廓光"吃"掉一半，
    所以它的两条贴边长光要给到 1.5× 才和方块人同样亮（实测 1.0 时剪影发灰）。
    """
    rim0, rim1 = PORTRAIT_RIM.get(faction, PORTRAIT_RIM["alliance"])
    irr = HEADSHOT["key_irr"]
    gain = max(0.1, float(rim_gain))
    # 主光：镜头轴 +45°、仰角 35°，打在朝镜头那半边脸上
    # 主光：镜头轴 +30°、仰角 32°。为什么不是教科书式的 +45°：
    # 方块人的脸是**一个平面**，+45° 会让正面只剩 cos(80°)≈0.17 的光，
    # 脸整片发灰、只有侧脸亮 —— 实测第一版就是这样。+30° 才是"亮脸 + 暗侧"。
    add_area("肖像主光", target, az + 26.0, 34.0, 2.30, 1.10,
             _area_power(irr, 2.30), kelvin_rgb(4200))
    # 补光：另一侧、仰角 12°，只给 20% —— 让暗面掉进冷蓝而不是脏灰
    add_area("肖像补光", target, az - 58.0, 8.0, 3.20, 2.20,
             _area_power(irr * 0.20, 3.20), kelvin_rgb(7800))
    # 轮廓光：背后偏一侧、仰角 40°，1.8× 主光，把剪影从暗底上切出来
    # 轮廓光压到仰角 18°：40° 会把帽顶整片打爆（实测顶部 1/4 画幅 85% 过曝），
    # 真正要的是"侧后方一条边"，不是"第二盏主光"。
    # 轮廓光：眼平机位 + 方块人只有两个可见面，"背后打边"在几何上打不到可见面，
    # 所以拆成两条**贴着剪影走**的窄光：暖金贴亮侧外缘、冷天光贴帽顶后缘。
    add_area("肖像轮廓光", target, az + 122.0, 20.0, 2.10, 0.28,
             _area_power(irr * 1.25 * gain, 2.10), hex_lin(rim1 or rim0))
    add_area("肖像冷边", target, az - 158.0, 42.0, 2.20, 0.30,
             _area_power(irr * 0.30 * gain, 2.20), hex_lin(rim0))


def icon_hidden(b) -> set:
    """要在这张头像里藏起来的顶点集合（兵器 / 盾）。

    三条判据，命中任一即藏：
      1) 对象名以 `wep_` / `shd_` 开头；
      2) 对象自定义属性 `wi_icon_hide = True`；
      3) 顶点刚性绑在 `weapon_*` / `shield_*` / `wep` / `shd` 骨上。
    ★ 第 3 条是为"导出时已合并成单网格"准备的 —— 那时对象名早没了，只剩顶点组。
    """
    hid = set()
    for o in b.meshes:
        if o.type != 'MESH':
            continue
        low = o.name.lower()
        if o.get("wi_icon_hide") or low.startswith("wep_") or low.startswith("shd_"):
            for v in o.data.vertices:
                hid.add((o.name, v.index))
            continue
        want = set()
        for g in o.vertex_groups:
            n = g.name.lower()
            if n.startswith("weapon") or n.startswith("shield") or n in ("wep", "shd"):
                want.add(g.index)
        if not want:
            continue
        for v in o.data.vertices:
            for gg in v.groups:
                if gg.group in want and gg.weight > 0.5:
                    hid.add((o.name, v.index))
                    break
    return hid


def mask_icon_parts(b, hidden) -> int:
    """把隐藏顶点所在的面在内存里删掉（只在这次渲染的临时场景里）。

    为什么不用 MASK 修改器：修改器会改变顶点数，后面所有"按真实顶点云取景"
    的下标就全错位了。先取景、后删面，顺序反了就是一堆莫名其妙的构图。
    """
    import bmesh
    n = 0
    for o in b.meshes:
        idx = {i for (nm, i) in hidden if nm == o.name}
        if not idx:
            continue
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        doomed = [f for f in bm.faces if all(v.index in idx for v in f.verts)]
        n += len(doomed)
        if doomed:
            bmesh.ops.delete(bm, geom=doomed, context='FACES')
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
        bm.to_mesh(o.data)
        bm.free()
        o.data.update()
    return n


def collect_points(b, hidden=None):
    """(全部可见顶点, 头骨顶点) 两套世界点云。

    头骨点云来自顶点组 `head`（头盔/帽子也绑在这根骨上，所以"头+盔"天然齐全）。
    """
    dg = bpy.context.evaluated_depsgraph_get()
    allp, headp = [], []
    for o in b.meshes:
        if o.type != 'MESH':
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        hg = o.vertex_groups.get("head")
        gi = hg.index if hg else -1
        orig = o.data.vertices
        for i, v in enumerate(me.vertices):
            if hidden and (o.name, i) in hidden:
                continue
            p = mw @ v.co
            allp.append(p)
            if gi >= 0 and i < len(orig):
                for g in orig[i].groups:
                    if g.group == gi and g.weight > 0.5:
                        headp.append(p)
                        break
        ev.to_mesh_clear()
    return allp, headp


def center_horizontal_to(cam, points, res_w: int, res_h: int, want_mid: float) -> None:
    """把内容投影的水平中点挪到 want_mid（NDC）。同样走 lens shift 数值导数。"""
    def mid(shift):
        cam.data.shift_x = shift
        xs = [v[0] for v in project_ndc(cam, points, res_w, res_h)]
        return (max(xs) + min(xs)) * 0.5

    base = mid(cam.data.shift_x)
    h = 1e-3
    slope = (mid(cam.data.shift_x + h) - base) / h
    if abs(slope) < 1e-9:
        return
    cam.data.shift_x = cam.data.shift_x + (want_mid - base) / slope
    bpy.context.view_layer.update()


def fit_headshot(cam, head_pts, res: int, az: float, el: float, h_body: float,
                 fill=None, top=None):
    """把头+盔装到画高 head_fill、盔顶留 top_margin、下缘切在上胸。

    `fill` / `top` 可由 CLI 覆盖（`--head_fill` / `--top_margin`）：
    萨满的高鹿角、酋长的巨王冠 +1.14× 头顶高度，用默认 0.63 会被"齐刷刷切头"，
    所以这两件允许把 fill 抬到 0.80、top 收到 0.012 —— 冠/角完整、脸还够大。

    ★ 横向约束（豺狼人专用补丁）：鬣狗头**长吻**，35° 方位角把 0.5m 深的头
      投影成 1.7 个 NDC 宽（> 画幅），只按"竖向占 63%"取景必然把吻部切掉
      （实测第一版 warrior 头横向 [-0.74, +0.98] 直接顶到右边缘）。
      所以竖向取景之后再量一次横向：溢出就把 fill 按溢出比例收回来，
      宁可脸小一点，也不许切吻/切冠。
    """
    fill = float(HEADSHOT["head_fill"] if fill is None else fill)
    top = float(HEADSHOT["top_margin"] if top is None else top)
    target = Vector((0.0, 0.0, HEADSHOT["aim_z"] * h_body))
    dist = solve_frame(cam, head_pts, target, az, el, fill, res, res,
                       axis="yrange")
    avail = 2.0 * 0.86
    xs = [v[0] for v in project_ndc(cam, head_pts, res, res)]
    span = max(xs) - min(xs)
    if span > avail * 0.995 and span > 1e-6:
        fill2 = max(0.30, fill * avail / span)
        log("FRAME", "横向溢出 %.2f > %.2f NDC → fill %.3f → %.3f"
            % (span, avail, fill, fill2))
        dist = solve_frame(cam, head_pts, target, az, el, fill2, res, res,
                           axis="yrange", seed_dist=dist)
    want_lo = (1.0 - 2.0 * top) - 2.0 * fill
    shift_vertical(cam, head_pts, res, res, want_lo=want_lo)
    return dist, want_lo


def apply_lead(cam, head_pts, res: int, nose=(0.0, 1.0, 0.0)) -> float:
    """鼻尖方向留 6% 画宽的前导空间（人往哪看，哪边就多留白）。

    ★ 前导空间**不许把内容顶出画幅**：长吻 + 35° 方位角时头的横向跨度本来就
      接近满幅，再加 6% 前导就切边。这里先量一下"加了前导之后会不会越界"，
      越界就把前导按剩余额度缩回去。
    """
    c = Vector((0.0, 0.0, 0.0))
    for p in head_pts:
        c += p
    c /= float(len(head_pts))
    v = project_ndc(cam, [c, c + Vector(nose) * 0.12], res, res)
    dx = v[1][0] - v[0][0]
    sgn = 1.0 if dx >= 0.0 else -1.0
    want_mid = -sgn * HEADSHOT["lead"] * 2.0
    # 预算：内容半幅 + 前导 ≤ 0.965（留 3.5% 侧边距）
    xs = [p[0] for p in project_ndc(cam, head_pts, res, res)]
    half = (max(xs) - min(xs)) * 0.5
    room = max(0.0, 0.90 - half)
    lim = min(abs(want_mid), room)
    want_mid = -sgn * lim
    center_horizontal_to(cam, head_pts, res, res, want_mid)
    return want_mid


def setup_portrait_render(res: int, samples: int = 64, exposure: float = -0.18) -> str:
    """EEVEE 64 TAA + 透明片 + 收紧的 AO（盔沿/甲缝自然压暗成手绘折痕）。"""
    engine = setup_render(res, res, samples, exposure, True)
    log("VIEW", "view_transform=%s look=%s exposure=%.2f"
        % (bpy.context.scene.view_settings.view_transform,
           bpy.context.scene.view_settings.look,
           bpy.context.scene.view_settings.exposure))
    ee = bpy.context.scene.eevee
    for attr, val in (("use_fast_gi", True), ("fast_gi_distance", 0.12),
                      ("fast_gi_quality", 0.75), ("use_shadows", True)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
    return engine


def render_portrait(glb: str, out: str, facing: str = "auto", faction: str = None,
                    size: int = 256, exposure: float = -0.18, supersample: int = 2,
                    dry: bool = False, keep_raw: bool = False,
                    head_fill: float = None, top_margin: float = None) -> dict:
    """出一张 War3 重彩半身像（256 透明 RGBA）。"""
    out = os.path.abspath(out)
    res = int(size) * int(supersample)
    reset_scene()
    b = import_bundle(glb)
    if not b.meshes:
        raise RuntimeError("没有可用网格：%s" % glb)

    face = infer_facing(glb, facing)
    kind_hint = infer_kind(glb)
    az = FACING_AZ[face] * float(AZ_SCALE.get(kind_hint, 1.0))
    fac = faction or infer_faction(glb)

    # ★ 姿势锁死 idle 第 0 帧：头像不许出现 attack/roar/dash 的拧身
    act, frame = apply_pose(b, 0.0, ["idle"])
    log("POSE", "idle @ f%.1f（头像只认这一帧）" % (frame or 0.0))

    hid = icon_hidden(b)
    allp, headp = collect_points(b, hid)
    if not headp:
        raise RuntimeError("head 骨上没有顶点，做不了半身像：%s" % glb)
    h_body = max(p.z for p in allp)

    build_world(dark=(0.014, 0.018, 0.028), strength=0.30)
    cam = make_camera("头像机位", HEADSHOT["focal"], res, res)
    dist, want_lo = fit_headshot(cam, headp, res, az, FACING_EL, h_body,
                                 head_fill, top_margin)
    build_portrait_rig(fac, az, Vector((0.0, 0.0, HEADSHOT["aim_z"] * h_body)))
    lead = apply_lead(cam, headp, res)

    lo, hi = ndc_y_range(cam, headp, res, res)
    xs = [v[0] for v in project_ndc(cam, headp, res, res)]
    info = dict(mode="headshot", facing=face, az=az, faction=fac, action=act,
                frame=frame, h_body=round(h_body, 4),
                cam_dist=round(dist, 3), focal=HEADSHOT["focal"],
                head_span_pct=round((hi - lo) * 50.0, 2),
                head_top_pct=round((hi + 1.0) * 50.0, 2),
                head_x=[round(min(xs), 3), round(max(xs), 3)],
                lead=round(lead, 3), hidden=len(hid), size=size)
    log("FRAME", "头+盔占画高 %.1f%% · 盔顶在 %.1f%% · 头横向 [%.2f, %.2f] · 藏起 %d 顶点"
        % (info["head_span_pct"], info["head_top_pct"],
           info["head_x"][0], info["head_x"][1], len(hid)))
    if dry:
        log("DRY", json.dumps(info, ensure_ascii=False))
        return info

    n_faces = mask_icon_parts(b, hid)
    log("HIDE", "渲染期临时删除 %d 个面（兵器/盾，不落盘）" % n_faces)

    engine = setup_portrait_render(res, 64, exposure + PORTRAIT_EV.get(fac, 0.0))
    log("ENGINE", engine)
    tmp = out + ".raw.png"
    render_to(tmp)

    job = {
        "mode": "war3", "src": tmp, "dst": out, "out_size": int(size),
        "bleed_px": 6, "alpha_floor": 6,
        "kuwahara_r": 3, "kuwahara_mix": 0.78,
        "ink_color": "#1A110C", "ink_strength": 0.45,
        "ink_lo": 0.050, "ink_hi": 0.260,
        "s_curve": 0.55, "warm": 0.055, "cool": 0.055, "saturation": 1.20,
        "bloom_thr": 0.88, "bloom_radius": 10.0, "bloom_strength": 0.45,
        "canvas": 0.045, "stroke": "#1C1410", "stroke_px": 2,
        "sharpen_radius": 1.0, "sharpen_percent": 85, "sharpen_threshold": 2,
    }
    ok = composite(job)
    if not keep_raw:
        try:
            os.remove(tmp)
        except Exception:
            pass
    info["out"] = out
    info["ok"] = ok
    info["png"] = png_info(out)
    return info


# ---------------------------------------------------------------- War3 史莱姆半身特写
#
# 口径："框一半、保眼嘴、绝不全框"。
#   · 取景包围盒只从**脸 + 上半身核心**算：Z ∈ [0.22H, 1.08H]（尖顶件到 1.18H），
#     横向收到 |X| ≤ 0.42W、纵深 |Y| ≤ 0.44D —— 这个"收"就是推镜头的动作本身；
#   · 下缘**必须**正好压在 z = 0.22H 上：小腹下 22% 和远侧轮廓全在画外，
#     躯干平着切断画框底边（和联盟步兵/豺狼人头像一样"立在底边上"）；
#   · 脸（双眼 + 嘴 + 眉）和顶元素签名单独作为**保护区**再验一次：
#     横向溢出就按溢出比收 fill —— 宁可少推一点，也不许切掉一只眼。

SLIME_SHOT = dict(
    focal=82.0,          # 82mm 中长焦：把小体量拍出 boss 的存在感
    el=6.0,              # +6° 近眼平：面对面，不是俯视玩具
    az=30.0,             # ±30° 戏剧性 3/4
    fill=0.96,           # 竖向占画高（下缘齐平后，顶部留 4% 余量）
    crop_lo=0.22,        # 下缘裁切线 = 0.22H（裁掉小腹下 22%）
    crop_hi=1.08,        # 常规顶界（水/岩的顶芽多半落在 1.04~1.06H）
    crop_hi_tall=1.18,   # 冠/树冠顶界（顶件净高 ≥ 0.09H 时自动切这档）
    core_x=0.42,         # 取景核心横向收窄（× W）
    core_y=0.44,         # 取景核心纵深收窄（× D）
    protect_x=0.30,      # 保护区横向（× W）：眼圈/嘴/顶芽都在里面
    safe=0.94,           # 保护区允许的最大 |NDC|
    rim_gain=1.55,       # 半透明胶体会吃掉一半轮廓光
    face_aim=0.30,       # 注视点沿 +Y 前移（× D）：盯着脸，不是盯着体心
)


def slime_metrics(b) -> dict:
    """解出胶体主体真值 H / W / D 与点云。

    ★ H 的定义：**`主体_透明`（外壳）的最高点 − 最低点**，不含顶芽/王冠/岩刺。
      按包围盒量会把王冠算进"头高"，取景立刻软掉 15%（boss 最明显）。
      没有透明材质时退回整体包围盒（老资产兜底）。
    """
    dg = bpy.context.evaluated_depsgraph_get()
    jelly, solid, allp = [], [], []
    for o in b.meshes:
        if o.type != 'MESH':
            continue
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        slots = [m.name if m else "" for m in o.data.materials]
        jv, sv = set(), set()
        for poly in me.polygons:
            idx = poly.material_index
            name = slots[idx] if 0 <= idx < len(slots) else ""
            if name == "主体_透明":
                jv.update(poly.vertices)
            elif name:
                sv.update(poly.vertices)
        mw = o.matrix_world
        for i, v in enumerate(me.vertices):
            p = mw @ v.co
            allp.append(p)
            if i in jv:
                jelly.append(p)
            if i in sv:
                solid.append(p)
        # ★ 取景点云必须补**边中点**：低模的环之间只隔几条棱，
        #   0.22H 的裁切线经常正落在两条环线之间（实测 0.107→0.272 之间没有顶点），
        #   只按顶点取景会让"下缘锚点"整段落空，裁切线错位 14%。
        for e in me.edges:
            a = mw @ me.vertices[e.vertices[0]].co
            b = mw @ me.vertices[e.vertices[1]].co
            allp.append((a + b) * 0.5)
        ev.to_mesh_clear()
    if not jelly:
        jelly = list(allp)
    if not jelly:
        return {}
    xs = [p.x for p in jelly]
    ys = [p.y for p in jelly]
    zs = [p.z for p in jelly]
    za = [p.z for p in allp]
    return {
        "H": max(zs) - min(zs), "W": max(xs) - min(xs), "D": max(ys) - min(ys),
        "z0": min(zs), "z_top": max(za),
        "cx": (max(xs) + min(xs)) * 0.5, "cy": (max(ys) + min(ys)) * 0.5,
        "jelly": jelly, "solid": solid, "all": allp,
    }


def render_slime_portrait(glb: str, out: str, facing: str = "auto",
                          faction: str = None, size: int = 256,
                          exposure: float = -0.18, supersample: int = 2,
                          dry: bool = False, keep_raw: bool = False,
                          top_extend: float = None) -> dict:
    """出一张 War3 重彩 **史莱姆半身特写**（256 透明 RGBA，下缘齐平裁切）。"""
    out = os.path.abspath(out)
    res = int(size) * int(supersample)
    reset_scene()
    # ★ 取景前先把渲染分辨率设成 res×res：`calc_matrix_camera` 的 sensor_fit=AUTO
    #   会读场景宽高比，场景还停在出厂 1920×1080 时量到的竖向 NDC 是错的
    #   （实测差 18%，嘴被压到画框底边上）。
    bpy.context.scene.render.resolution_x = res
    bpy.context.scene.render.resolution_y = res
    bpy.context.scene.render.resolution_percentage = 100
    b = import_bundle(glb)
    if not b.meshes:
        raise RuntimeError("没有可用网格：%s" % glb)

    face = infer_facing(glb, facing)
    fac = faction or infer_faction(glb)
    az = FACING_AZ[face] * (SLIME_SHOT["az"] / 35.0)
    act, frame = apply_pose(b, 0.0, ["idle"])
    log("POSE", "idle @ f%.1f（半身特写只认这一帧）" % (frame or 0.0))

    m = slime_metrics(b)
    if not m or m["H"] < 1e-6:
        raise RuntimeError("量不到胶体主体：%s" % glb)
    H, W, D = m["H"], m["W"], m["D"]
    z0, cx, cy = m["z0"], m["cx"], m["cy"]
    # 顶元素净高 ≥ 9% H（王冠 / 大号树冠）→ 顶界放到 1.18H
    reach = (m["z_top"] - (z0 + H)) / max(H, 1e-6)
    top_ext = float(top_extend) if top_extend else (
        SLIME_SHOT["crop_hi_tall"] if reach >= 0.09 else SLIME_SHOT["crop_hi"])
    z_lo = z0 + SLIME_SHOT["crop_lo"] * H
    z_hi = z0 + top_ext * H

    # ★ 两套点云，用途不同，千万别混：
    #   band  = 只按 Z 带筛（竖向取景 + 下缘锚点用）——
    #           八边旋体在 0.22H 那一圈的顶点正好落在 |Y| = 0.443D，
    #           被核心的 0.44D 横向收紧钉在门外，于是"核心最低点"被抬到 0.36H，
    #           下缘裁切线整整错位 14%（实测：嘴被切掉、脸压到画框底边）。
    #   core  = 再按 SPEC 的 |X| ≤ 0.42W / |Y| ≤ 0.44D 收紧（只负责横向推镜）。
    band = [p for p in m["all"] if z_lo <= p.z <= z_hi]
    core = [p for p in band
            if abs(p.x - cx) <= SLIME_SHOT["core_x"] * W
            and abs(p.y - cy) <= SLIME_SHOT["core_y"] * D]
    if not core:
        core = band or list(m["all"])
    # 保护区 = **脸（不透明件）+ 顶元素签名**。
    # ★ 不能把胶体壳算进来：壳的表皮本来就该被切，算进去只会把镜头一路推远
    #   （实测 fill 从 0.96 掉到 0.61，整只史莱姆缩成小图标）。
    face_pts = [p for p in m["solid"]
                if z0 + 0.28 * H <= p.z <= z0 + 0.80 * H
                and abs(p.x - cx) <= SLIME_SHOT["protect_x"] * W]
    top_pts = [p for p in m["all"]
               if p.z >= z0 + 0.95 * H and abs(p.x - cx) <= 0.36 * W]
    prot = face_pts + top_pts
    if not prot:
        prot = face_pts or core

    build_world(dark=(0.014, 0.018, 0.028), strength=0.30)
    cam = make_camera("史莱姆特写机位", SLIME_SHOT["focal"], res, res)
    # ★ 机位注视点要往前挪 0.30D（"脸锚点"），不是体心：
    #   史莱姆 W≈D，30° 方位角下"盯着体心"会把远侧那只眼推到画面外 1.48 倍 ——
    #   自动回退只能把 fill 砍到 0.61，整只史莱姆缩水一圈（实测）。
    #   盯着脸，脸就落在画面中央，代价只是近侧身体被切得更多（那正是要的）。
    target = Vector((cx, cy + SLIME_SHOT["face_aim"] * D, z0 + 0.62 * H))
    fill = float(SLIME_SHOT["fill"])
    dist = solve_frame(cam, band, target, az, SLIME_SHOT["el"], fill,
                       res, res, axis="yrange")
    # ★ 下缘锚点必须取**前壁下沿**（脸所在的那个面），不能取整个核心的投影最低点：
    #   腰最宽处的"近侧"顶点离镜头更近，投影比前壁低一大截，拿它当锚点
    #   会把整张脸往下推 0.14 NDC（实测：嘴被压到画框底边、只剩上半截）。
    anchor = [p for p in band
              if p.z <= z_lo + 0.05 * H and (p.y - cy) >= 0.20 * D
              and abs(p.x - cx) <= 0.42 * W]
    if not anchor:
        anchor = band
    shift_vertical(cam, anchor, res, res, want_lo=-1.0)

    # 保护区复验：眼/嘴/顶签名溢出就收 fill（最多 4 轮）
    safe = float(SLIME_SHOT["safe"])
    over = 1.0
    for _ in range(4):
        vals = project_ndc(cam, prot, res, res)
        mx = max(abs(v[0]) for v in vals)
        my = max(v[1] for v in vals)
        over = max(mx / safe, my / safe)
        if over <= 1.005:
            break
        fill = max(0.55, fill / over)
        log("FRAME", "保护件溢出 %.2f → fill 收到 %.3f" % (over, fill))
        dist = solve_frame(cam, band, target, az, SLIME_SHOT["el"], fill,
                           res, res, axis="yrange", seed_dist=dist)
        shift_vertical(cam, anchor, res, res, want_lo=-1.0)

    build_portrait_rig(fac, az, target, rim_gain=SLIME_SHOT["rim_gain"])

    lo, hi = ndc_y_range(cam, band, res, res)
    fv = project_ndc(cam, face_pts, res, res) if face_pts else [(0.0, 0.0)]
    tv = project_ndc(cam, top_pts, res, res) if top_pts else [(0.0, 0.0)]
    info = dict(mode="slime_portrait", facing=face, az=round(az, 2), faction=fac,
                action=act, frame=frame,
                H=round(H, 4), W=round(W, 4), D=round(D, 4),
                top_extend=top_ext, crop_pct=round(SLIME_SHOT["crop_lo"] * 100, 1),
                cam_dist=round(dist, 3), focal=SLIME_SHOT["focal"],
                core_pct=round((hi - lo) * 50.0, 2), over=round(over, 3),
                face_ndc=[round(min(v[0] for v in fv), 3), round(max(v[0] for v in fv), 3),
                          round(min(v[1] for v in fv), 3), round(max(v[1] for v in fv), 3)],
                top_ndc=[round(max(v[1] for v in tv), 3)],
                core_pts=len(core), protect_pts=len(prot), size=size)
    log("FRAME", "胶体 H=%.3f W=%.3f D=%.3f · 裁掉下缘 %.0f%% · 顶界 %.2fH · "
                 "核占画高 %.1f%% · 保护区 %.3f"
        % (H, W, D, SLIME_SHOT["crop_lo"] * 100, top_ext,
           info["core_pct"], over))
    log("FRAME", "脸 NDC x[%.2f, %.2f] y[%.2f, %.2f] · 顶件 y_max=%.2f"
        % (info["face_ndc"][0], info["face_ndc"][1],
           info["face_ndc"][2], info["face_ndc"][3], info["top_ndc"][0]))
    if os.environ.get("WI_FRAME_DEBUG"):
        order = sorted(range(len(face_pts)),
                       key=lambda i: fv[i][1])[:4]
        for i in order:
            log("DBG", "低点 z=%.3f y=%.3f x=%.3f → ndc_y=%.3f"
                % (face_pts[i].z, face_pts[i].y, face_pts[i].x, fv[i][1]))
        av = project_ndc(cam, anchor, res, res)
        ai = min(range(len(anchor)), key=lambda i: av[i][1])
        log("DBG", "锚点最低 z=%.3f y=%.3f x=%.3f → ndc_y=%.3f"
            % (anchor[ai].z, anchor[ai].y, anchor[ai].x, av[ai][1]))
    if dry:
        log("DRY", json.dumps(info, ensure_ascii=False))
        return info

    engine = setup_portrait_render(res, 64, exposure + PORTRAIT_EV.get(fac, 0.0))
    log("ENGINE", engine)
    tmp = out + ".raw.png"
    render_to(tmp)

    job = {
        "mode": "war3", "src": tmp, "dst": out, "out_size": int(size),
        "bleed_px": 6, "alpha_floor": 6, "alpha_gain": 2.60,
        "kuwahara_r": 3, "kuwahara_mix": 0.78,
        "ink_color": "#17100B", "ink_strength": 0.45,
        "ink_lo": 0.050, "ink_hi": 0.260,
        "s_curve": 0.55, "warm": 0.055, "cool": 0.055, "saturation": 1.22,
        "bloom_thr": 0.88, "bloom_radius": 10.0, "bloom_strength": 0.50,
        "canvas": 0.045, "stroke": "#1C1410", "stroke_px": 2,
        "sharpen_radius": 1.0, "sharpen_percent": 85, "sharpen_threshold": 2,
    }
    ok = composite(job)
    if not keep_raw:
        try:
            os.remove(tmp)
        except Exception:
            pass
    info["out"] = out
    info["ok"] = ok
    info["png"] = png_info(out)
    return info


# ---------------------------------------------------------------- CLI

def _parse():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opt = {"mode": None, "glb": [], "out": None, "kind": None, "faction": None,
           "action": None, "frame_pct": 0.30, "size": 256, "bg": "transparent",
           "dry": False, "keep_raw": False, "facing": "auto",
           "head_fill": None, "top_margin": None, "top_extend": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--mode", "-m"):
            opt["mode"] = argv[i + 1]; i += 2
        elif a == "--head_fill":
            opt["head_fill"] = float(argv[i + 1]); i += 2
        elif a == "--top_margin":
            opt["top_margin"] = float(argv[i + 1]); i += 2
        elif a == "--top_extend":
            opt["top_extend"] = float(argv[i + 1]); i += 2
        elif a == "--facing":
            opt["facing"] = argv[i + 1]; i += 2
        elif a == "--glb":
            i += 1
            while i < len(argv) and not argv[i].startswith("--"):
                opt["glb"].append(argv[i]); i += 1
        elif a == "--out":
            opt["out"] = argv[i + 1]; i += 2
        elif a == "--kind":
            opt["kind"] = argv[i + 1]; i += 2
        elif a == "--faction":
            opt["faction"] = argv[i + 1]; i += 2
        elif a == "--action":
            opt["action"] = argv[i + 1]; i += 2
        elif a == "--frame_pct":
            opt["frame_pct"] = float(argv[i + 1]); i += 2
        elif a == "--size":
            opt["size"] = int(argv[i + 1]); i += 2
        elif a == "--bg":
            opt["bg"] = argv[i + 1]; i += 2
        elif a == "--dry_run":
            opt["dry"] = True; i += 1
        elif a == "--keep_raw":
            opt["keep_raw"] = True; i += 1
        elif a in ("-h", "--help"):
            print(__doc__)
            return None
        else:
            log("WARN", "未知参数 %s" % a)
            i += 1
    return opt


def main() -> int:
    opt = _parse()
    if opt is None:
        return 0
    mode = (opt["mode"] or "headshot").lower()
    if mode not in ("headshot", "icon", "bust", "slime_portrait"):
        log("FAIL", "只支持 --mode headshot（默认）/ slime_portrait / icon（旧全身手办位）")
        return 2
    if not opt["glb"]:
        log("FAIL", "需要 --glb <path>")
        return 2
    if opt["bg"] not in ("transparent",):
        log("FAIL", "--bg 只允许 transparent（透明底是硬契约）")
        return 2
    if opt["facing"] not in ("auto", "right", "left"):
        log("FAIL", "--facing 只允许 auto|right|left")
        return 2

    bad = 0
    for g in opt["glb"]:
        dst = opt["out"]
        if dst is None or len(opt["glb"]) > 1 or os.path.isdir(dst or ""):
            d = dst or os.path.join(QA_ROOT, "wi_studio")
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, "icon_" + os.path.splitext(os.path.basename(g))[0] + ".png")
        if mode == "slime_portrait":
            info = render_slime_portrait(g, dst, opt["facing"], opt["faction"],
                                         opt["size"], -0.18, 2, opt["dry"],
                                         opt["keep_raw"], opt["top_extend"])
        elif mode == "headshot":
            info = render_portrait(g, dst, opt["facing"], opt["faction"],
                                   opt["size"], -0.18, 2, opt["dry"],
                                   opt["keep_raw"], opt["head_fill"],
                                   opt["top_margin"])
        else:
            info = render_icon(g, dst, opt["kind"], opt["faction"], opt["action"],
                               opt["frame_pct"], opt["size"], opt["bg"], -0.10, 2,
                               opt["dry"], opt["keep_raw"])
        if opt["dry"]:
            continue
        png = info.get("png") or {}
        good = (info.get("ok") and png.get("w") == opt["size"]
                and png.get("h") == opt["size"] and png.get("rgba"))
        if good:
            log("OK", "%s → %s  %dx%d RGBA"
                % (os.path.basename(g), dst, png["w"], png["h"]))
        else:
            bad += 1
            log("FAIL", "%s → %s  期望 %dx%d RGBA，实得 %s"
                % (os.path.basename(g), dst, opt["size"], opt["size"], png))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
