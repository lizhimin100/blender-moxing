# 工具与脚本 · 战争原岛资产管线（Stage 1B）

**底座是 `战争原岛_跨机工具包.zip` 里的原版 `wi_studio.py` / `wi_qc_validator.py`（已接管），
本目录只做了"让它在本仓库跑 + 补齐本任务 SPEC"的补丁，没有另起一套。**

```bash
# 出图标（透明底 256×256 RGBA）
blender -b --factory-startup --python 工具与脚本/studio/wi_studio.py -- \
  --glb "assets/单位/联盟/联盟步兵/方块人_联盟步兵.glb" \
  --out _temp_qc/smoke_步兵_icon.png --kind unit --size 256

# 出门禁 + 四宫格（1600×480）
blender -b --factory-startup --python 工具与脚本/studio/wi_qc_validator.py -- \
  --glb "assets/单位/联盟/联盟步兵/方块人_联盟步兵.glb" \
  --kind unit_mc --normalize --out_qc _temp_qc/smoke_步兵_qc.png

# 模块化底座自证：从骨架生成一件新资产并自检
python 工具与脚本/generators/tpl_训练假人.py

# 反着验：往干净资产里注入故障，看门禁是否都叫
blender -b --factory-startup --python 工具与脚本/studio/wi_qc_validator.py -- --self_test
```

---

## 相对原版改了什么（全部有据，逐条可查）

### `wi_studio.py`
| # | 补丁 | 原因 |
|---|---|---|
| 1 | `ART_ROOT` / `QA_ROOT` 改为"工具目录上两级 + config_paths.json" | 原版写死 `Content/art/模型` 与 `_qa/`，换机即失效 |
| 2 | `--bg` 只接受 `transparent` | 本 SPEC 硬契约；`spotlight` 模式下线 |
| 3 | **导入后复位 `pose.bones[].matrix_basis`** | 原版漏了这步：glTF 导入器挂 active action 摆到第 1 帧，量到的是"某段动画第 1 帧"。实测模板假人被 walk 压到地下 66 mm，接地门禁误判 |
| 4 | 全局异常兜底返回非 0 | Blender 在脚本抛异常时仍返回 0（经典陷阱） |

### `wi_qc_validator.py`
| # | 补丁 | 原因 |
|---|---|---|
| 1 | 新增 `CATEGORY_SPEC` + `check_spec()` | 本 SPEC 要求按变体精确匹配骨骼/动作数（gnoll_war 26/6 vs gnoll_scout 27/5），原版按族给区间 |
| 2 | 新增 `check_style()` | 本 SPEC 的两条硬门禁：0 SUBSURF、全平面着色 |
| 3 | 新增 `--normalize` | 默认口径仍是"你交什么我量什么"；管线内部带此开关，先压实再判 |
| 4 | 第 4 格去掉 1 m 格地板 | 本 SPEC 禁止任何程序化地面/地景 |
| 5 | `REF_DEFAULT` 改从 `ws.ART_ROOT` 拼 | 原版写死 `Content/art/模型`，基准件永远找不到 |

原版的 6 项门禁（TRI_BUDGET / ORIGIN_GROUND / SCALE_CLEAN / MATERIAL_CONTRACT / RIG_AND_SKIN /
NO_FLOATING_ISLANDS）**一行未改**，本任务的两项追加在其后（`metrics` 按下标取，位置不动）。

---

## 保留的原版硬货（这些是重写会丢的东西）

- **探针判据**：无材质 + 无顶点组 = 导入器塞的 80 面 `Icosphere`，先剔再量。
- **顶点云取景**：不用 8 角点 AABB（俯角一拉开，盒子上后角在头顶空气里，实测 42° 机位差 0.71 倍）。
- **体素孤岛判据**：5 cm 体素 + **26 邻域**（6 邻域会把兵营切成 2193 块）+ 沿边 0.45 体素补采样；
  判"离**最近的其他块**都 > 18 cm"，不是只跟主体比（塔的旗子挂阳台、阳台挂塔身）。
- **脚底中心**：只取最底下 8% 的顶点判居中（举起的兵器会把整体 bbox 中心拽偏 11 cm，那是造型不是歪）。
- **动作取法**：走 NLA 轨道，不用 `bpy.data.actions.get("attack")`（同文件导入两次会变 attack.001）。
- **PNG 头直读**：不看"文件存在"，读 IHDR 确认真是 8bit RGBA。

---

## 本任务新增（原包里没有）

| 文件 | 作用 |
|---|---|
| `lib/wi_rig_utils.py` | 借壳（`load_donor_rig`）/ 调色板材质 / 低模压实 / 刚绑 / 干净导出（`export_clean_glb` 带 Donor 覆盖硬断言） |
| `lib/wi_parts.py` | 低模零件库：盒/棱柱/楔/弧带/**薄壁色带** `band()` |
| `lib/wi_env.py` | 路径发现 + `config_paths.json` 读写 + 拉起 Blender（原版靠手敲命令行，没有这层） |
| `generators/tpl_训练假人.py` | 可运行的发生器模板，也是模块化底座的自证 |
| `config_paths.json` | 工程内路径（相对）+ 工具链缓存（机器本地） |

---

## 验收实测（Blender 5.2.2 LTS）

| 资产 | 结果 |
|---|---|
| 方块人_联盟步兵（`--kind unit_mc --normalize`） | **PASS 8/8**，3356 tri / 25 骨 / 12 动 / min_z 0.001 / 队色 16.9% |
| tpl_训练假人（模板生成） | **PASS 8/8**，376 tri / 25 骨 / 12 动 / min_z −0.000 / 队色 16.6% |
| 豺狼人战士（`--kind gnoll_war`） | **FAIL 3 项**：17352 tri（超 4.6 倍）/ 未知材质槽 / 3911 面平滑着色 |
| `--bg spotlight` | 被拒，退出码 2 |

---

## 已知未做的两条（需要你拍板）

1. **图标取景：半身 vs 全身** —— **已解决（2026-12-08）**：新增 `--mode headshot`
   为默认档，纯半身、头+盔占画高 63%、下缘切上胸、无接地影；旧全身位保留为 `--mode icon`。
   原版的"半身底边是裁切线、接地影无处可落"问题，在"头像本来就不该有接地影"的前提下不成立。

2. **四宫格顶栏高度**
   SPEC 写 36 px，原版是 80 px（信息量相同：PASS 徽标 + 名称/tri/尺寸/队色/骨/动作）。
   当前保留 80 px。要严格 36 px 我可以改，但字号得一起缩。

---

## Batch 2.1 追加（2026-12-07）

零件库扩成"工厂"，发生器和资产解耦：

| 文件 | 作用 |
|---|---|
| `lib/wi_parts.py`（追加段） | `p_bevel_box`（解析切角盒 44 tri）/ `p_taper_box` / `p_ngon_ring` / `p_blade` / `p_flag_local` / `beam_matrix`；Builder 追加 `bvbox / taper / ring / beam / beambox / blade`；零件工厂 `build_mc_humanoid_base / build_helmet / build_pauldron / build_shield / build_weapon` |
| `generators/gen_batch_2_1.py` | 民兵 / 长枪兵 / 黑铁战士三件；自带 `measure()`（与门禁同口径的队色面积）、`assert_style()`（导出前验 0 细分 / 0 平滑）、`--asset all` 时串联 建模 → 门禁 → 图标 → 汇总表 |

```bash
python 工具与脚本/generators/gen_batch_2_1.py --asset all        # 三件全套
python 工具与脚本/generators/gen_batch_2_1.py --asset 民兵 --no-icon
```

**两条环境事实（都是本轮实测）**

1. `load_donor_rig()` 之后必须 `reset_pose(armature)`：glTF 导入器会把骨架摆在
   walk 第 1 帧，不复位就按"迈步"的姿势摆零件（大腿会跑到中轴线上）。
2. glTF 导出再导入，所有面都会被标成 `use_smooth=True`（真值在拆分法线里），
   所以 `--normalize` 后的 `STYLE_CLEAN` 恒过；这条门禁只能在**导出前**验。

**实测（Blender 5.2.2 LTS）**

| 资产 | 三角面 | 身高 | 队色 | 骨/动作 | 门禁 |
|---|---|---|---|---|---|
| 民兵 | 1960 | 1.723 m | 10.5% | 25/12 | PASS 8/8 |
| 长枪兵 | 2844 | 1.779 m | 12.3% | 25/12 | PASS 8/8 |
| 黑铁战士（含自发光 5.5） | 2900 | 1.682 m | 10.3% | 25/12 | PASS 8/8 |

---

## Batch 2.1 返工 + War3 重彩半身头像（2026-12-08）

### 头像从"全身手办位"改成"纯半身像"

`wi_studio.py` 默认档变成 `--mode headshot`（`--mode icon` 保留旧的全身位）：

```bash
blender -b --factory-startup --python 工具与脚本/studio/wi_studio.py -- \
  --glb "玩家/联盟/模型/民兵.glb" --out 玩家/联盟/图标/民兵.png \
  --mode headshot --facing right --faction alliance --size 256
```

- **姿势锁死 idle 第 0 帧**，`attack/roar/dash` 的切换代码整段删除。
- **兵器/盾只在渲染期消失**：`icon_hidden()` 按三条判据找顶点（对象名 `wep_`/`shd_`、
  自定义属性 `wi_icon_hide`、顶点组 `weapon_*`/`shield_*`），`mask_icon_parts()`
  在内存里删面；`.glb` 不动。**先取景、后删面** —— 顺序反了，顶点下标全错位。
- **85mm 长焦 3/4**，方位角 ±35°（`--facing auto` 按 玩家/→right、敌人/→left），
  仰角 +1°，头+盔占画高 63%（硬区间 58~68%），盔顶留 3.5%，
  下缘切在上胸（鼻尖方向另留 6% 前导空间）。
- **伦勃朗手办光**：4200K 暖主光（镜头轴 +30°、仰角 34°）、7800K 冷补光 20%、
  帮派色轮廓光 1.25×（联盟金 `#FFE08A`）+ 冷边 0.3×（天光 `#7CC4FF`）、
  黑铁额外 +0.92 EV（固有色接近黑，按联盟的曝光会糊成墨）。
- **四段滤镜**（`_PIL_WORKER_SRC.do_war3`，Blender 无 Pillow 时委派系统解释器）：
  6px 颜色外扩 → Kuwahara r=3 混 78% → Sobel 墨线 `#1A110C` 42~45% →
  S 曲线 + 分离调色 + 饱和 1.2 + 自发光溢出（luma>0.88, r=10, 45%）→
  画布纹 4.5% → 还原 alpha → Lanczos 256 → UnsharpMask → 2px 外描边 `#1C1410`。
  边缘暗环实测：腐蚀 0~3 层亮度 92/93/93/92 —— 没有脏边。

### 门禁新增两条

| 检查 | 判据 |
|---|---|
| `SHIELD_UPRIGHT` | idle 第 0 帧盾面法线 Z > −0.25（无盾件则跳过） |
| `WEAPON_LENGTH` | `--expect_weapon_len lo,hi`，量 weapon_* 骨上几何的最远两点距离 |

两条都先把骨架摆到 idle 第 0 帧、再读**求值后**的网格 —— 读 `obj.data.vertices`
拿到的是 rest 坐标，这条门禁等于没写（实测 rest 盾面法线 (0.05,1.00,0.01)）。
`--category` 是 `--kind` 的别名。

### 造型返工

- 民兵：草叉 → **短柄农斧 0.52 m**；草帽后仰 **12°**（帽冠高度按"倾斜后帽顶仍落在
  1.720"反解，含顶环半径的 9 mm）；木圆盾 **φ0.56 / 厚 0.055**、正面补四道木板拼缝；
  蓝领巾两圈（半身像下缘正好落在领巾上）+ 帽箍金结；补眉毛。
- 长枪兵：矛 **2.85 → 2.180 m**（杆 1.760 + 矛头 0.420），杆径 **7 cm 八棱**、
  刃 0.36×0.13×0.045、旗 0.28×0.20×0.035；盔改"鼓肩 + 短尖"、檐抬到 z0−0.060、
  补眉脊；左小臂护腕；上臂队色袖箍（队色 12.1% → 14.4%）。
- 黑铁战士：肩宽 ×1.20 → **×1.25**；塔盾与民兵同一套世界空间立盾（法线 (−0.66,0.74,0.11)）；
  护肩补锻铜包边。

### 实测（Blender 5.2.2 LTS）

| 资产 | 三角面 | 身高 | 兵器长 | 盾面法线 Z | 队色 | 门禁 |
|---|---|---|---|---|---|---|
| 民兵 | 2228 | 1.720 m | 斧 0.52 m | +0.100 | 14.4% | PASS 9/9 |
| 长枪兵 | 3136 | 1.779 m | **2.180 m** | —（无盾） | 14.4% | PASS 10/10 |
| 黑铁战士 | 2988 | 1.682 m | 斧 1.35 m | +0.110 | 12.7% | PASS 9/9 |


---

## Batch 2.2 豺狼人四件（2026-12-08）

`lib/wi_parts.py` 末段追加「Batch 2.2 · 豺狼人」一节（`build_mc_gnoll_base` /
`build_gnoll_headgear` / `build_gnoll_pauldron` / `build_gnoll_weapons_and_props` /
`build_gnoll_prop` / `build_gnoll_cape`），`generators/gen_batch_2_2.py` 负责挑件 + 摆位。
四件借 `豺狼人战士.glb`（26 骨 / 6 动作）与 `豺狼人斥候.glb`（27 骨 / 5 动作）的壳，
**Donor 只读，一个字节不改**。

```bash
python 工具与脚本/generators/gen_batch_2_2.py --asset all
python 工具与脚本/generators/gen_batch_2_2.py --asset 豺狼人哨兵 --no-icon
```

### 与 Batch 2.1 的四个不同

1. **等比缩放骨架**：几何在 Donor 尺度下建完，导出前对「骨架 rest head/tail + 顶点」
   同乘 k（`wi_parts.scale_armature_rest` / `scale_mesh_verts`）。
   相似变换下动画仍然成立 —— 这和"逐骨改比例"是两件事。实测 k = 0.923~0.977。
2. **`p_extrude_xz` + `p_frustum_y` + `beam_frame`** 三个新原语：
   凹多边形刃口、沿 +Y 的斜棱台（吻部）、显式 up 的正交基（矩形截面肢体不歪）。
3. **`GNOLL_HEAD_CLEAR` 门禁**：吻部点云到躯干点云的最近距离 ≥ 5 mm（idle f0 + roar 55%）。
   不能用 AABB 或"头最低点 > 胸最高点"——鬃领绑在 chest 上，最高点比下颚还高 2 cm。
4. **盾骨名 `shield_L`**：门禁 `SHIELD_UPRIGHT` 改成 `_pick_bone(b, ("shield","shield_L","shield_R"))`，
   方块人与豺狼人共用同一条判据。

### 实测（Blender 5.2.2 LTS）

| 资产 | 三角面 | 身高 | 兵器长 | 盾面法线 Z | 队色 | 骨/动作 | 门禁 |
|---|---|---|---|---|---|---|---|
| 豺狼人战士 | 3034 | 1.980 m | 砍刀 1.01 m | +0.081 | 10.2% | 26/6 | PASS 10/10 |
| 豺狼人斥候 | 3300 | 1.780 m | 双匕 0.58 / 0.58 m | — | 11.6% | 27/5 | PASS 10/10 |
| 豺狼人哨兵 | 2934 | 1.920 m | **2.308 m** | — | 17.0% | 26/6 | PASS 11/11 |
| 豺狼人掠夺者 | 3320 | 2.080 m | 巨剑 1.45 m | — | 12.3% | 26/6 | PASS 10/10 |

细节与踩坑：`docs/10-规范/豺狼人四件_v1.md`。
