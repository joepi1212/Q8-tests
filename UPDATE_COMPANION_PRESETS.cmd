@echo off
setlocal DisableDelayedExpansion
set "DEST=C:\Q8 Controller\companion-modules\q8-group-controller"
echo Quit Companion completely before continuing.
echo Default installed module: %DEST%
set /p "DEST=Press Enter to accept or enter the full installed q8-group-controller folder: "
set "SOURCE=%~dp0companion-modules\q8-group-controller"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $d=$env:DEST.Trim([char]34); $s=$env:SOURCE; $manifest=Get-Content -LiteralPath (Join-Path $d 'companion\manifest.json') -Raw | ConvertFrom-Json; if($manifest.id -ne 'q8-group-controller' -or $manifest.runtime.apiVersion -ne '2.2.0'){throw 'Expected installed Q8 Group Controller API 2.2 module.'}; $p=Join-Path $d 'main.js'; $old=Get-Content -LiteralPath $p -Raw; $new=Get-Content -LiteralPath (Join-Path $s 'main.js') -Raw; $normalized=$old.Replace([string][char]13,''); $expected=($new.Replace([string][char]13,'')); if($normalized -eq $expected){Write-Host 'Already updated.'; exit 0}; if($normalized -notmatch 'Q8 controller module repair 0\.5\.7 starting' -or $normalized -notmatch 'switch_backup' -or $normalized -notmatch 'test_simple'){throw 'Installed module is not the expected working V0.5.7-based module. No changes made.'}; $stamp=Get-Date -Format yyyyMMdd-HHmmss-fff; Copy-Item -LiteralPath $p -Destination ($p+'.'+$stamp+'.bak'); $test=Join-Path $d 'test.js'; if(Test-Path -LiteralPath $test){Copy-Item -LiteralPath $test -Destination ($test+'.'+$stamp+'.bak')}; Copy-Item -LiteralPath (Join-Path $s 'test.js') -Destination $test -Force; Copy-Item -LiteralPath (Join-Path $s 'main.js') -Destination $p -Force; Write-Host 'SUCCESS: diagnostic presets removed. Restart Companion.' -ForegroundColor Green"
if errorlevel 1 (
 echo Update failed. Review the error above.
 pause
 exit /b 1
)
pause
