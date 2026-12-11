# -*- coding: utf-8 -*-
"""wi_env.py —— 路径发现 + config_paths.json 读写 + Blender 拉起。

为什么单独一层
--------------
规范要求"脚本 100% 可移植、不许硬编码盘符"。但 Blender 本体和 Python 解释器
本来就在工程目录之外，总得有条路找到它们。这里把这件事收敛成一条链：

    环境变量  →  config_paths.json 里的缓存  →  PATH 查找  →  常见安装根目录扫描

工程内的所有资产路径则一律相对 `config_paths.json` 的 `project_root` 存，
脚本里不出现任何绝对路径。第一次运行时 `--discover` 会把找到的绝对路径
写进 `toolchain`（这是**机器本地缓存**，换机重跑 `--discover` 即可）。
"""

from __future__ import annotations

import json
import os
import shutil
import string
import subprocess
import sys
from pathlib import Path

#: 本文件位于  <root>/工具与脚本/lib/wi_env.py
LIB_DIR = Path(__file__).resolve().parent
TOOLS_DIR = LIB_DIR.parent
ROOT = TOOLS_DIR.parent
CONFIG_PATH = TOOLS_DIR / "config_paths.json"
TEMP_QC = ROOT / "_temp_qc"


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

DEFAULT_CONFIG = {
    "schema": 1,
    "_note": ("路径全部相对 project_root；toolchain 段是机器本地缓存，"
              "由 `wi_studio.py --discover` 补齐，换机重跑即可。"),
    "project_root": ".",
    "assets": {
        "donor_infantry": "assets/单位/联盟/联盟步兵/方块人_联盟步兵.glb",
        "donor_barracks": "assets/建筑/联盟/兵营/兵营.glb",
        "donor_gnoll_war": "assets/单位/野怪/豺狼人/豺狼人战士/豺狼人战士.glb",
        "donor_gnoll_scout": "assets/单位/野怪/豺狼人/豺狼人斥候/豺狼人斥候.glb",
        "donor_knight": "assets/单位/联盟/骑士/骑士.glb",
    },
    "benchmarks": {
        "unit": "assets/单位/联盟/联盟步兵/方块人_联盟步兵.glb",
        "building": "assets/建筑/联盟/兵营/兵营.glb",
    },
    "outputs": {
        "temp_qc": "_temp_qc",
        "renders": "_temp_qc/_renders",
    },
    "toolchain": {
        "blender_mode": "cli",
        "blender_exe": "",
        "blender_version": "",
        "bridge_port": 9876,
        "bridge_script": "build/bl_act.py",
        "system_python": "",
        "has_pillow": None,
    },
    "render": {
        "engine": "BLENDER_EEVEE",
        "icon_px": 512,
        "icon_out_px": 256,
        "taa_samples": 64,
        "panel_w": 400,
        "panel_h": 444,
        "sheet_w": 1600,
        "sheet_h": 480,
    },
}


def load_config() -> dict:
    """读配置；缺项用默认值补齐（不覆盖已有值）。"""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            print("[wi_env] 配置损坏，按默认值继续：%r" % (exc,))
            raw = {}
        _deep_update(cfg, raw)
    return cfg


def _deep_update(dst: dict, src: dict) -> dict:
    for k, v in (src or {}).items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_update(dst[k], v)
        else:
            dst[k] = v
    return dst


def save_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rel(path) -> str:
    """尽量转成相对工程根的正斜杠路径（打印用）。"""
    try:
        p = Path(path).resolve()
        return p.relative_to(ROOT).as_posix()
    except Exception:
        return str(path).replace("\\", "/")


def resolve(rel_path: str) -> Path:
    p = Path(rel_path)
    return p if p.is_absolute() else (ROOT / p)


# ---------------------------------------------------------------------------
# Blender 发现
# ---------------------------------------------------------------------------

def _blender_version(exe: str) -> str:
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True,
                             timeout=25).stdout
        for line in out.splitlines():
            if line.strip().lower().startswith("blender"):
                return line.strip()
    except Exception:
        pass
    return ""


def find_blender(cfg: dict = None, deep: bool = True) -> str:
    """按 环境变量 → 配置缓存 → PATH → 安装根目录扫描 的顺序找 Blender。"""
    cfg = cfg or load_config()

    cand = os.environ.get("WI_BLENDER", "").strip()
    if cand and Path(cand).exists():
        return cand

    cached = (cfg.get("toolchain") or {}).get("blender_exe", "").strip()
    if cached and Path(cached).exists():
        return cached

    w = shutil.which("blender")
    if w:
        return w

    if not deep:
        return ""

    pats = []
    for base in (os.environ.get("ProgramFiles", ""),
                 os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        if base and Path(base).exists():
            pats.append(Path(base) / "Blender Foundation")
            pats.append(Path(base) / "Programs" / "Blender Foundation")

    hits = []
    for base in pats:
        if not base.exists():
            continue
        hits += sorted(base.glob("*/blender.exe"), reverse=True)

    # 兜底：扫各盘根下一层 `<drive>/<任意目录>/blender.exe`（不写死盘符）
    if not hits and os.name == "nt":
        for letter in string.ascii_uppercase:
            root = Path("%s:/" % letter)
            if not root.exists():
                continue
            try:
                hits += sorted(root.glob("*/blender.exe"))
            except Exception:
                continue
            if hits:
                break

    return str(hits[0]) if hits else ""


def has_module(py_exe: str, mod: str) -> bool:
    try:
        r = subprocess.run([py_exe, "-c", "import %s" % mod],
                           capture_output=True, timeout=25)
        return r.returncode == 0
    except Exception:
        return False


def system_python() -> str:
    return sys.executable


def bootstrap_discovery(verbose: bool = True) -> dict:
    """把找到的工具链写回 config_paths.json，返回配置。"""
    cfg = load_config()
    exe = find_blender(cfg)
    tc = cfg.setdefault("toolchain", {})
    if exe:
        tc["blender_exe"] = str(Path(exe).resolve())
        tc["blender_version"] = _blender_version(exe)
        tc["blender_mode"] = "cli"
    py = system_python()
    tc["system_python"] = py
    tc["has_pillow"] = has_module(py, "PIL")
    tc["has_numpy"] = has_module(py, "numpy")

    for key in ("temp_qc", "renders"):
        d = resolve(cfg["outputs"][key])
        d.mkdir(parents=True, exist_ok=True)

    missing = [name for name, p in cfg["assets"].items() if not resolve(p).exists()]
    save_config(cfg)
    if verbose:
        print("[wi_env] 工程根：%s" % ROOT)
        print("[wi_env] Blender：%s  %s" % (tc["blender_exe"] or "<未找到>",
                                            tc["blender_version"]))
        print("[wi_env] Python：%s  Pillow=%s numpy=%s"
              % (py, tc["has_pillow"], tc.get("has_numpy")))
        if missing:
            print("[wi_env] 缺失 Donor：%s" % ", ".join(missing))
    return cfg


# ---------------------------------------------------------------------------
# 在 Blender 里跑脚本
# ---------------------------------------------------------------------------

def run_in_blender(script_path, args=(), exe: str = "", timeout: int = 900,
                   capture: bool = True):
    """`blender -b --factory-startup --python <script> -- <args>`"""
    exe = exe or find_blender()
    if not exe:
        raise RuntimeError("找不到 Blender：请设 WI_BLENDER 或跑 --discover")
    cmd = [exe, "-b", "--factory-startup", "--python", str(script_path), "--"]
    cmd += [str(a) for a in args]
    if capture:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, r.stdout or "", r.stderr or ""
    return subprocess.run(cmd, timeout=timeout).returncode, "", ""


def in_blender() -> bool:
    try:
        import bpy  # noqa: F401
        return True
    except Exception:
        return False


def script_args() -> list:
    """取 `--` 之后的参数（Blender 会把它们留在 sys.argv 里）。"""
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1:]
    return sys.argv[1:]


def ensure_lib_on_path() -> None:
    """让 `import wi_rig_utils` 在任何启动方式下都能找到。"""
    d = str(LIB_DIR)
    if d not in sys.path:
        sys.path.insert(0, d)


def qc_dir(cfg: dict = None) -> Path:
    cfg = cfg or load_config()
    d = resolve(cfg["outputs"]["temp_qc"])
    d.mkdir(parents=True, exist_ok=True)
    return d


def render_dir(cfg: dict = None) -> Path:
    cfg = cfg or load_config()
    d = resolve(cfg["outputs"]["renders"])
    d.mkdir(parents=True, exist_ok=True)
    return d
