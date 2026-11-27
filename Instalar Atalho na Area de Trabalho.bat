@echo off
setlocal
set "HUB_DIR=%~dp0"
echo =======================================================
echo   Instalando atalho HubPhone na Area de Trabalho...
echo =======================================================
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dir = $env:HUB_DIR; $q = [char]34; $ws = New-Object -ComObject WScript.Shell; $d = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut((Join-Path $d 'HubPhone.lnk')); $s.TargetPath = 'wscript.exe'; $s.Arguments = $q + (Join-Path $dir 'HubPhone.vbs') + $q; $s.WorkingDirectory = $dir; $exe = Join-Path $dir 'bin\scrcpy.exe'; if (Test-Path $exe) { $s.IconLocation = $exe + ',0' } else { $s.IconLocation = 'shell32.dll,15' }; $s.Description = 'HubPhone - Android & Samsung DeX Control Center'; $s.Save()"
echo.
echo Atalho HubPhone criado com sucesso na Area de Trabalho!
echo.
timeout /t 3 >nul
exit
