@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (set "PY=python") else (set "PY=py -3")
echo Build machine only: Python, Node.js and network access required. End users need none.
if not exist mvr-engine.exe goto fail
where npm.cmd >nul 2>nul
if errorlevel 1 goto fail
pushd companion-modules\q8-group-controller
if exist package-lock.json (
  call npm.cmd ci --omit=dev --ignore-scripts --no-audit --no-fund
) else (
  call npm.cmd install --omit=dev --ignore-scripts --no-audit --no-fund
)
if errorlevel 1 (popd & goto fail)
call npm.cmd test
if errorlevel 1 (popd & goto fail)
popd
%PY% -m venv .buildenv
if errorlevel 1 goto fail
.buildenv\Scripts\python.exe -m pip install pyinstaller==6.22.3
if errorlevel 1 goto fail
set "Q8_DISABLE_AUTO_DISCOVERY=1"
.buildenv\Scripts\python.exe -m unittest discover -v
if errorlevel 1 goto fail
set "Q8_DISABLE_AUTO_DISCOVERY="
.buildenv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name Q8_Switch_v0.8.0 --add-binary "mvr-engine.exe;." --add-data "companion-modules\q8-group-controller;companion-modules\q8-group-controller" app.py
if errorlevel 1 goto fail
echo Built dist\Q8_Switch_v0.8.0.exe
if not defined CI pause
exit /b 0
:fail
echo Build failed. Read the error above.
if not defined CI pause
exit /b 1
