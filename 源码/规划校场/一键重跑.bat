@echo off
chcp 65001 >nul
rem 规划校场 8 件道具：重建 → 导 8 个 .glb → 自检表 → 58° 对照图
rem 加 --no-shot 只出模型和表（不出图）
cd /d "%~dp0"
"D:\blender\blender.exe" --background --factory-startup --python "%~dp0build_camp.py" -- %*
if errorlevel 1 pause
