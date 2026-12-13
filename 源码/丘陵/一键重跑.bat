@echo off
chcp 65001 >nul
rem 青绿丘陵 8 件地形套件：重建 → 导 8 个 .glb 到 装饰品\丘陵\ → 自检表/对照图进 %TEMP%
rem 加 --no-shot 只出模型和表（不出图）
cd /d "%~dp0"
"D:\blender\blender.exe" --background --factory-startup --python "%~dp0build_hills.py" -- %*
if errorlevel 1 pause
