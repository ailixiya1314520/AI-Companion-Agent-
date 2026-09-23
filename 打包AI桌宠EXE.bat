@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
echo [1/2] 安装 / 更新 PyInstaller ...
"%PY%" -m pip install --upgrade pyinstaller
echo.
echo [2/2] 打包 desktop_pet.py ...
"%PY%" -m PyInstaller --noconfirm --onefile --console --name "AIAgentPet" --distpath "dist_pet" --workpath "build_pet" --specpath "build_pet" "desktop_pet.py"
echo.
echo 打包完成： dist_pet\AIAgentPet.exe
echo 请把该 exe 复制到项目根目录（与 conf.yaml、frontend 同级）后双击运行。
echo.
pause
