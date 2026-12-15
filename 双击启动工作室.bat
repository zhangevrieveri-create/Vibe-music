@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Maple Cello Studio - 暗夜大提琴 9 轨交互工作室一键启动
echo ============================================================

set "PY_CMD="
where python >nul 2>nul
if not errorlevel 1 set "PY_CMD=python"
if defined PY_CMD goto found_python

where py >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"
if defined PY_CMD goto found_python

echo [错误] 未检测到 Python，请先安装 Python 3.10 或更高版本：
echo        https://www.python.org/downloads/
echo        安装时请务必勾选 "Add Python to PATH"！
pause
exit /b 1

:found_python
echo [1/3] 检查基础依赖 numpy / scipy / PyYAML ...
%PY_CMD% -c "import numpy, scipy, yaml" >nul 2>nul
if not errorlevel 1 goto deps_ok

echo       正在自动安装轻量基础依赖...
%PY_CMD% -m pip install -r requirements.txt
if errorlevel 1 goto deps_fail
goto deps_ok

:deps_fail
echo [错误] Python 依赖安装失败，请检查网络或尝试手动运行：
echo        %PY_CMD% -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
pause
exit /b 1

:deps_ok
set "FLUID_OK=0"
if exist "soundfonts\fluidsynth\fluidsynth-v2.6.4-win10-x64-cpp11\bin\libfluidsynth-3.dll" set "FLUID_OK=1"
if exist "soundfonts\fluidsynth\bin\libfluidsynth-3.dll" set "FLUID_OK=1"
if "%FLUID_OK%"=="1" goto check_sf2
goto run_setup

:check_sf2
if exist "soundfonts\GeneralUser-GS.sf2" goto assets_ok
if exist "soundfonts\MuseScore_General.sf2" goto assets_ok

:run_setup
echo [2/3] 首次运行：正在自动下载 33MB 极速版音频引擎与 261 种真实乐器音色...
echo       提示：如需升级 1.4GB 雅马哈C5+交响旗舰版，可随时运行：
echo             %PY_CMD% setup_assets.py --tier studio
%PY_CMD% setup_assets.py --tier lite
if errorlevel 1 goto setup_fail
goto assets_ok

:setup_fail
echo.
echo [错误] 音色或音频引擎下载未完成，请检查网络后重新双击本脚本（支持自动断点续传）！
pause
exit /b 1

:assets_ok
echo [2/3] 音频引擎与真实采样音色已就绪。
echo [3/3] 正在启动本地工作室，服务就绪后将自动打开浏览器 http://127.0.0.1:8765 ...
echo       使用期间请勿关闭此黑色窗口；按 Ctrl+C 可停止服务。
echo.
%PY_CMD% chord_studio\server.py --open
echo.
echo [提示] 工作室服务已退出。如上方有红色报错，请截图反馈。
pause
