@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo 正在启动桌宠（调试模式）。关闭本窗口即可结束桌宠。
echo.
"%PY%" "desktop_pet.py" %*
echo.
echo 桌宠已退出。
pause
