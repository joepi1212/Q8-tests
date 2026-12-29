@echo off
setlocal
cd /d "%~dp0"
rem setup-python controls PATH in CI; py -3 can select an unrelated newer runtime.
set "PY=python"
if not defined CI (
  where py >nul 2>nul
  if not errorlevel 1 set "PY=py -3.12"
)
%PY% -c "import sys; print(sys.executable, sys.version); assert sys.version_info[:2] == (3, 12), 'Python 3.12 is required'"
if errorlevel 1 goto fail
echo Build machine only: Python, Go, Node.js and network access required. End users need none.
where go.exe >nul 2>nul
if errorlevel 1 goto fail
where npm.cmd >nul 2>nul
if errorlevel 1 goto fail
pushd mvr-engine
go test ./...
if errorlevel 1 (popd & goto fail)
go build -tags bridge -trimpath -ldflags="-s -w" -o ..\mvr-engine.exe .
if errorlevel 1 (popd & goto fail)
popd
pushd companion-modules\q8-group-controller
call npm.cmd ci --omit=dev --ignore-scripts --no-audit --no-fund
if errorlevel 1 (popd & goto fail)
call npm.cmd test
if errorlevel 1 (popd & goto fail)
popd
%PY% -m venv .buildenv
if errorlevel 1 goto fail
set "Q8_DISABLE_AUTO_DISCOVERY=1"
.buildenv\Scripts\python.exe -m unittest discover -v
if errorlevel 1 goto fail
.buildenv\Scripts\python.exe -m pip install pyinstaller==6.12.0
if errorlevel 1 goto fail
.buildenv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name Q8_Switch_v0.8.2 --add-binary "mvr-engine.exe;." --add-data "companion-modules\q8-group-controller;companion-modules\q8-group-controller" app.py
if errorlevel 1 goto fail
echo Built dist\Q8_Switch_v0.8.2.exe
if not defined CI pause
exit /b 0
:fail
echo Build failed. Read the error above.
if not defined CI pause
exit /b 1
