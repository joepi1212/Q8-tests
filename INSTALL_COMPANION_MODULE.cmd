@echo off
setlocal
cd /d "%~dp0companion-modules\q8-group-controller"
where npm.cmd >nul 2>nul
if errorlevel 1 (
 echo Install Node.js 22 LTS from https://nodejs.org/ then rerun this script.
 pause
 exit /b 1
)
call npm.cmd install --omit=dev --ignore-scripts --no-audit --no-fund
if errorlevel 1 goto fail
call npm.cmd test
if errorlevel 1 goto fail
echo.
echo In Companion launcher settings, set Developer modules path to:
for %%I in (..) do echo %%~fI
echo Restart Companion and add Q8 Group Controller under Connections.
pause
exit /b 0
:fail
echo Module dependency installation or tests failed. See errors above.
pause
exit /b 1
