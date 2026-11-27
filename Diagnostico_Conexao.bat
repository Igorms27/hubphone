@echo off
setlocal EnableDelayedExpansion
set "DIR=%~dp0"
set "BIN_DIR=%DIR%bin"
set "ADB_BIN=%BIN_DIR%\adb.exe"
set "SCRCPY_BIN=%BIN_DIR%\scrcpy.exe"

if not exist "%ADB_BIN%" (
    where adb >nul 2>nul
    if !errorlevel!==0 (
        set "ADB_BIN=adb"
    ) else (
        echo [ERRO] adb.exe nao encontrado em "%BIN_DIR%" nem no PATH.
        echo Execute "Baixar scrcpy (Windows).bat" primeiro.
        pause
        exit /b 1
    )
)

if not exist "%SCRCPY_BIN%" (
    where scrcpy >nul 2>nul
    if !errorlevel!==0 (
        set "SCRCPY_BIN=scrcpy"
    ) else (
        echo [ERRO] scrcpy.exe nao encontrado em "%BIN_DIR%" nem no PATH.
        echo Execute "Baixar scrcpy (Windows).bat" primeiro.
        pause
        exit /b 1
    )
)

set "WIFI_IP="
set "WIFI_PORT=5555"
set "DEX_RES=1920x1080/192"
set "HUB_CFG=%DIR%config.json"
for /f "usebackq tokens=1,2,3 delims=|" %%A in (`powershell -NoProfile -Command "$p = $env:HUB_CFG; $ip=''; $port=5555; $res='1920x1080/192'; if (Test-Path $p) { try { $c = Get-Content $p -Raw | ConvertFrom-Json; if ($c.wifiIp) { $ip = [string]$c.wifiIp }; if ($c.wifiPort) { $port = [int]$c.wifiPort }; if ($c.dexResolution) { $res = [string]$c.dexResolution } } catch {} }; Write-Output ($ip + '|' + $port + '|' + $res)"`) do (
    set "WIFI_IP=%%A"
    set "WIFI_PORT=%%B"
    set "DEX_RES=%%C"
)

cls
echo ========================================================
echo       DIAGNOSTICO DE CONEXAO - GALAXY DESKTOP HUB
echo ========================================================
echo.
echo [1/3] Verificando aparelhos conectados via ADB...
"%ADB_BIN%" devices -l
echo.

if not "%WIFI_IP%"=="" (
    echo [2/3] Tentando conectar no Wi-Fi (%WIFI_IP%:%WIFI_PORT%)...
    "%ADB_BIN%" connect "%WIFI_IP%:%WIFI_PORT%"
    echo.
    echo Lista de aparelhos apos tentativa de conexao:
    "%ADB_BIN%" devices -l
) else (
    echo [2/3] Nenhum IP Wi-Fi configurado em config.json (pulando adb connect).
)

set "TARGET_SERIAL="
for /f "usebackq delims=" %%S in (`powershell -NoProfile -Command "$out = & $env:ADB_BIN devices -l 2>$null; $usb=''; $wifi=''; foreach ($l in ($out -split '\r?\n')) { if ($l -match '^\s*([^\s]+)\s+device\b') { $s = $matches[1]; if ($s -match '^\d+\.\d+\.\d+\.\d+:\d+$' -or $s -like '*_adb*') { if (-not $wifi) { $wifi = $s } } else { if (-not $usb) { $usb = $s } } } }; if ($usb) { Write-Output $usb } elseif ($wifi) { Write-Output $wifi }"`) do (
    set "TARGET_SERIAL=%%S"
)

echo.
echo [3/3] Abrindo o scrcpy em modo verbose (feche a janela ou use Ctrl+C para sair):
if not "%TARGET_SERIAL%"=="" (
    "%SCRCPY_BIN%" -s "%TARGET_SERIAL%" --new-display="%DEX_RES%" -Vinfo
) else (
    "%SCRCPY_BIN%" --new-display="%DEX_RES%" -Vinfo
)

echo.
echo ========================================================
echo Se apareceu algum erro acima, copie a mensagem para analisar!
echo ========================================================
pause
