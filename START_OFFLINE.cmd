@echo off
setlocal
cd /d "%~dp0"
rem Offline lab: suppress normal startup frame discovery, keep Local Machine available.
set "Q8_DISABLE_AUTO_DISCOVERY=1"
call START_Q8.cmd
endlocal
