[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$portableRoot = Split-Path -Parent $PSScriptRoot
$binDir = Join-Path $portableRoot "bin"
$apiUrl = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   INSTALADOR PORTATIL DO SCRCPY / ADB (WINDOWS)" -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Consultando a versao mais recente do scrcpy no GitHub..."

try {
    $headers = @{ "User-Agent" = "Galaxy-Desktop-Hub-Setup" }
    $release = Invoke-RestMethod -Uri $apiUrl -Headers $headers -TimeoutSec 30
} catch {
    Write-Host "Erro ao consultar a API do GitHub: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

$asset = $release.assets | Where-Object { $_.name -match "^scrcpy-win64-v.*\.zip$" } | Select-Object -First 1
if (-not $asset) {
    Write-Host "Nao foi possivel localizar o pacote scrcpy-win64 na release $($release.tag_name)." -ForegroundColor Red
    exit 1
}

$tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("scrcpy-setup-" + [Guid]::NewGuid().ToString("N"))
$zipPath = Join-Path $tempDir $asset.name
$extractDir = Join-Path $tempDir "extract"

try {
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    New-Item -ItemType Directory -Path $binDir -Force | Out-Null

    Write-Host "Baixando $($asset.name) ($($release.tag_name))..."
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zipPath -Headers $headers -UseBasicParsing

    Write-Host "Extraindo arquivos para '$binDir'..."
    Expand-Archive -Path $zipPath -DestinationPath $extractDir -Force

    $innerDir = Get-ChildItem -Path $extractDir -Directory | Select-Object -First 1
    $sourceDir = if ($innerDir) { $innerDir.FullName } else { $extractDir }

    Get-ChildItem -Path $sourceDir -Force | ForEach-Object {
        $dest = Join-Path $binDir $_.Name
        Copy-Item -Path $_.FullName -Destination $dest -Recurse -Force
    }

    Write-Host ""
    Write-Host "Sucesso! scrcpy $($release.tag_name) e adb foram instalados em '$binDir'." -ForegroundColor Green
} catch {
    Write-Host "Erro durante o download/extracao: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path $tempDir) {
        Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
