@echo off
setlocal DisableDelayedExpansion
set "DEST=C:\Q8 Controller\companion-modules\q8-group-controller"
echo Completely quit Companion before proceeding.
set /p "DEST=Press Enter for default, or enter installed q8-group-controller folder: "
set "SOURCE=%~dp0companion-modules\q8-group-controller"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $d=$env:DEST.Trim([char]34); $s=$env:SOURCE; $m=Get-Content -LiteralPath (Join-Path $d 'companion\manifest.json') -Raw | ConvertFrom-Json; if($m.id -ne 'q8-group-controller' -or $m.runtime.apiVersion -ne '2.2.0'){throw 'Incorrect module folder'}; if(!(Test-Path -LiteralPath (Join-Path $d 'node_modules\@companion-module\base\package.json'))){throw 'SDK missing. Use existing working module folder.'}; $p=Join-Path $d 'main.js'; $old=Get-Content -LiteralPath $p -Raw; if($old -notmatch 'switch_backup' -or $old -notmatch 'Q8 controller module repair 0\.5\.7 starting'){throw 'Unexpected module; not changed'}; Copy-Item -LiteralPath $p -Destination ($p+'.'+(Get-Date -Format yyyyMMdd-HHmmss-fff)+'.bak'); Copy-Item -LiteralPath (Join-Path $s 'main.js') -Destination $p -Force; $l=Join-Path $d 'logic.js'; if(Test-Path -LiteralPath $l){Copy-Item -LiteralPath $l -Destination ($l+'.'+(Get-Date -Format yyyyMMdd-HHmmss-fff)+'.bak')}; Copy-Item -LiteralPath (Join-Path $s 'logic.js') -Destination $l -Force; Write-Host 'SUCCESS - restart Companion' -ForegroundColor Green"
if errorlevel 1 (echo Update failed & pause & exit /b 1)
pause
