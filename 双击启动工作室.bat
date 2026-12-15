@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Maple Cello Studio - 暗夜大提琴 9 轨交互工作室一键启动
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ (https://www.python.org)
    pause
    exit /b 1
)

echo [1/3] 检查基础依赖 (numpy / scipy / PyYAML)...
python -c "import numpy, scipy, yaml" >nul 2>nul
if errorlevel 1 (
    pip install -r requirements.txt
)

if not exist "soundfonts\fluidsynth\fluidsynth-v2.6.4-win10-x64-cpp11\bin\libfluidsynth-3.dll" (
    echo [2/3] 首次运行：正在自动下载 33MB 极速版音频引擎与 261 种乐器音色...
    echo       (如需升级 1.4GB 雅马哈C5+交响旗舰版，可随时运行: python setup_assets.py --tier studio)
    python setup_assets.py --tier lite
) else (
    echo [2/3] 音频引擎与真实采样音色已就绪。
)

echo [3/3] 正在启动本地工作室并打开浏览器 http://127.0.0.1:8765 ...
start "" "http://127.0.0.1:8765"
python chord_studio\server.py
pause
