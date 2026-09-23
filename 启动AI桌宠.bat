@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYW=pythonw.exe"
if exist ".venv\Scripts\pythonw.exe" set "PYW=.venv\Scripts\pythonw.exe"
if exist ".venv\Scripts\python.exe" if not exist ".venv\Scripts\pythonw.exe" set "PYW=.venv\Scripts\python.exe"

REM 位置可通过编辑 启动AI桌宠.cfg 里的 position= 来改，或在这行后追加 --position xxx：
REM   top-left  左上      top-right     右上
REM   bottom-left 左下   bottom-right  右下（默认）
REM   center     居中
start "" "%PYW%" "desktop_pet.py" %*