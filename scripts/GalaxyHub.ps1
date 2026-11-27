Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Text;

public static class GalaxyQrEncoder
{
    private static readonly int[] GfExp = new int[512];
    private static readonly int[] GfLog = new int[256];

    static GalaxyQrEncoder()
    {
        int val = 1;
        for (int i = 0; i < 255; i++)
        {
            GfExp[i] = val;
            GfLog[val] = i;
            val <<= 1;
            if ((val & 0x100) != 0) val ^= 0x11D;
        }
        for (int i = 255; i < 512; i++)
        {
            GfExp[i] = GfExp[i - 255];
        }
    }

    private static int GfMul(int a, int b)
    {
        if (a == 0 || b == 0) return 0;
        return GfExp[GfLog[a] + GfLog[b]];
    }

    private static int[] RsGenerator(int ecLen)
    {
        int[] poly = new int[] { 1 };
        for (int i = 0; i < ecLen; i++)
        {
            int[] nxt = new int[poly.Length + 1];
            int root = GfExp[i];
            for (int j = 0; j < poly.Length; j++)
            {
                nxt[j] ^= poly[j];
                nxt[j + 1] ^= GfMul(poly[j], root);
            }
            poly = nxt;
        }
        return poly;
    }

    private static int[] RsRemainder(int[] data, int ecLen)
    {
        int[] gen = RsGenerator(ecLen);
        int[] rem = new int[data.Length + ecLen];
        Array.Copy(data, rem, data.Length);
        for (int i = 0; i < data.Length; i++)
        {
            int lead = rem[i];
            if (lead != 0)
            {
                for (int j = 1; j < gen.Length; j++)
                {
                    rem[i + j] ^= GfMul(gen[j], lead);
                }
            }
        }
        int[] ec = new int[ecLen];
        Array.Copy(rem, data.Length, ec, 0, ecLen);
        return ec;
    }

    private static int[] PackDataCodewords(byte[] payload, int dataCodewords)
    {
        List<int> bits = new List<int>(dataCodewords * 8);
        for (int s = 3; s >= 0; s--) bits.Add((4 >> s) & 1);
        for (int s = 7; s >= 0; s--) bits.Add((payload.Length >> s) & 1);
        for (int i = 0; i < payload.Length; i++)
        {
            byte b = payload[i];
            for (int s = 7; s >= 0; s--) bits.Add((b >> s) & 1);
        }

        int capBits = dataCodewords * 8;
        int term = Math.Min(4, capBits - bits.Count);
        for (int i = 0; i < term; i++) bits.Add(0);
        while ((bits.Count % 8) != 0) bits.Add(0);

        int[] outCw = new int[dataCodewords];
        int cwCount = bits.Count / 8;
        for (int i = 0; i < cwCount; i++)
        {
            int val = 0;
            for (int b = 0; b < 8; b++) val = (val << 1) | bits[i * 8 + b];
            outCw[i] = val;
        }
        int[] padBytes = new int[] { 0xEC, 0x11 };
        for (int i = cwCount; i < dataCodewords; i++)
        {
            outCw[i] = padBytes[(i - cwCount) % 2];
        }
        return outCw;
    }

    private static int FormatBits(int ecFormatBits, int maskId)
    {
        int data = (ecFormatBits << 3) | maskId;
        int rem = data << 10;
        for (int bit = 14; bit >= 10; bit--)
        {
            if ((rem & (1 << bit)) != 0) rem ^= 0x537 << (bit - 10);
        }
        return ((data << 10) | rem) ^ 0x5412;
    }

    private static void PlaceFinder(bool[,] mat, bool[,] res, int size, int top, int left)
    {
        for (int dr = -1; dr <= 7; dr++)
        {
            for (int dc = -1; dc <= 7; dc++)
            {
                int r = top + dr;
                int c = left + dc;
                if (r < 0 || r >= size || c < 0 || c >= size) continue;
                bool dark = false;
                if (dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6)
                {
                    dark = (dr == 0 || dr == 6 || dc == 0 || dc == 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
                }
                mat[r, c] = dark;
                res[r, c] = true;
            }
        }
    }

    private static bool MaskCond(int maskId, int r, int c)
    {
        switch (maskId)
        {
            case 0: return ((r + c) % 2) == 0;
            case 1: return (r % 2) == 0;
            case 2: return (c % 3) == 0;
            case 3: return ((r + c) % 3) == 0;
            case 4: return (((r / 2) + (c / 3)) % 2) == 0;
            case 5: return (((r * c) % 2) + ((r * c) % 3)) == 0;
            case 6: return ((((r * c) % 2) + ((r * c) % 3)) % 2) == 0;
            default: return ((((r + c) % 2) + ((r * c) % 3)) % 2) == 0;
        }
    }

    private static void ApplyFormat(bool[,] mat, int size, int ecFmt, int maskId)
    {
        int fmt = FormatBits(ecFmt, maskId);
        for (int i = 0; i < 6; i++) mat[8, i] = ((fmt >> (14 - i)) & 1) != 0;
        mat[8, 7] = ((fmt >> 8) & 1) != 0;
        mat[8, 8] = ((fmt >> 7) & 1) != 0;
        mat[7, 8] = ((fmt >> 6) & 1) != 0;
        for (int k = 5; k >= 0; k--) mat[k, 8] = ((fmt >> k) & 1) != 0;

        for (int idx = 0; idx < 7; idx++) mat[size - 1 - idx, 8] = ((fmt >> (14 - idx)) & 1) != 0;
        for (int idx = 0; idx < 8; idx++) mat[8, size - 8 + idx] = ((fmt >> (7 - idx)) & 1) != 0;
    }

    private static int Penalty(bool[,] mat, int size)
    {
        int score = 0;
        for (int r = 0; r < size; r++)
        {
            int runR = 1;
            int runC = 1;
            for (int i = 1; i < size; i++)
            {
                if (mat[r, i] == mat[r, i - 1]) runR++;
                else { if (runR >= 5) score += 3 + (runR - 5); runR = 1; }
                if (mat[i, r] == mat[i - 1, r]) runC++;
                else { if (runC >= 5) score += 3 + (runC - 5); runC = 1; }
            }
            if (runR >= 5) score += 3 + (runR - 5);
            if (runC >= 5) score += 3 + (runC - 5);
        }
        for (int r = 0; r < size - 1; r++)
        {
            for (int c = 0; c < size - 1; c++)
            {
                bool v = mat[r, c];
                if (mat[r, c + 1] == v && mat[r + 1, c] == v && mat[r + 1, c + 1] == v) score += 3;
            }
        }
        int dark = 0;
        for (int r = 0; r < size; r++)
        {
            for (int c = 0; c < size; c++)
            {
                if (mat[r, c]) dark++;
            }
        }
        double pct = (dark * 100.0) / (size * size);
        score += ((int)(Math.Abs(pct - 50.0) / 5.0)) * 10;
        return score;
    }

    public static bool[,] Encode(string text)
    {
        byte[] payload = Encoding.UTF8.GetBytes(text);
        int version, size, dataCw, ecCw, alignPos, ecFmt;
        if (payload.Length <= 42)
        {
            version = 3; size = 29; dataCw = 44; ecCw = 26; alignPos = 22; ecFmt = 0;
        }
        else if (payload.Length <= 78)
        {
            version = 4; size = 33; dataCw = 80; ecCw = 20; alignPos = 26; ecFmt = 1;
        }
        else
        {
            throw new ArgumentException("Texto longo demais para QR Code.");
        }

        int[] data = PackDataCodewords(payload, dataCw);
        int[] ec = RsRemainder(data, ecCw);
        int[] totalCw = new int[dataCw + ecCw];
        Array.Copy(data, 0, totalCw, 0, dataCw);
        Array.Copy(ec, 0, totalCw, dataCw, ecCw);

        bool[,] baseMat = new bool[size, size];
        bool[,] res = new bool[size, size];
        PlaceFinder(baseMat, res, size, 0, 0);
        PlaceFinder(baseMat, res, size, 0, size - 7);
        PlaceFinder(baseMat, res, size, size - 7, 0);

        for (int dr = -2; dr <= 2; dr++)
        {
            for (int dc = -2; dc <= 2; dc++)
            {
                baseMat[alignPos + dr, alignPos + dc] = Math.Max(Math.Abs(dr), Math.Abs(dc)) != 1;
                res[alignPos + dr, alignPos + dc] = true;
            }
        }
        for (int i = 8; i < size - 8; i++)
        {
            bool dark = (i % 2) == 0;
            baseMat[6, i] = dark; res[6, i] = true;
            baseMat[i, 6] = dark; res[i, 6] = true;
        }
        baseMat[4 * version + 9, 8] = true;
        res[4 * version + 9, 8] = true;

        for (int i = 0; i < 9; i++)
        {
            if (i != 6) { res[8, i] = true; res[i, 8] = true; }
        }
        for (int i = size - 7; i < size; i++) res[i, 8] = true;
        for (int i = size - 8; i < size; i++) res[8, i] = true;

        List<int> stream = new List<int>(totalCw.Length * 8 + 7);
        for (int i = 0; i < totalCw.Length; i++)
        {
            for (int s = 7; s >= 0; s--) stream.Add((totalCw[i] >> s) & 1);
        }
        for (int i = 0; i < 7; i++) stream.Add(0);

        int bitIdx = 0;
        int col = size - 1;
        bool upward = true;
        while (col > 0)
        {
            if (col == 6) col--;
            for (int step = 0; step < size; step++)
            {
                int r = upward ? (size - 1 - step) : step;
                for (int d = 0; d < 2; d++)
                {
                    int c = col - d;
                    if (!res[r, c])
                    {
                        baseMat[r, c] = (bitIdx < stream.Count) && (stream[bitIdx] != 0);
                        bitIdx++;
                    }
                }
            }
            upward = !upward;
            col -= 2;
        }

        bool[,] best = null;
        int bestScore = int.MaxValue;
        for (int maskId = 0; maskId < 8; maskId++)
        {
            bool[,] cand = new bool[size, size];
            for (int r = 0; r < size; r++)
            {
                for (int c = 0; c < size; c++)
                {
                    cand[r, c] = (!res[r, c] && MaskCond(maskId, r, c)) ? !baseMat[r, c] : baseMat[r, c];
                }
            }
            ApplyFormat(cand, size, ecFmt, maskId);
            int sc = Penalty(cand, size);
            if (sc < bestScore) { bestScore = sc; best = cand; }
        }
        return best;
    }

    public static byte[] RenderBgra32(bool[,] matrix, int scale, int border, out int pixelSize)
    {
        int n = matrix.GetLength(0);
        pixelSize = (n + 2 * border) * scale;
        byte[] buf = new byte[pixelSize * pixelSize * 4];
        for (int i = 0; i < buf.Length; i += 4)
        {
            buf[i] = 255; buf[i + 1] = 255; buf[i + 2] = 255; buf[i + 3] = 255;
        }
        for (int r = 0; r < n; r++)
        {
            for (int c = 0; c < n; c++)
            {
                if (!matrix[r, c]) continue;
                int y0 = (r + border) * scale;
                int x0 = (c + border) * scale;
                for (int dy = 0; dy < scale; dy++)
                {
                    int rowOff = (y0 + dy) * pixelSize;
                    for (int dx = 0; dx < scale; dx++)
                    {
                        int p = (rowOff + x0 + dx) * 4;
                        buf[p] = 0; buf[p + 1] = 0; buf[p + 2] = 0; buf[p + 3] = 255;
                    }
                }
            }
        }
        return buf;
    }
}
'@

$script:PortableRoot = Split-Path -Parent $PSScriptRoot
$script:BinDir = Join-Path $script:PortableRoot "bin"
$script:ConfigFile = Join-Path $script:PortableRoot "config.json"

function Resolve-ToolPath($exeName, $cmdName) {
    $localPath = Join-Path $script:BinDir $exeName
    if (Test-Path $localPath) {
        return $localPath
    }
    $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    return $null
}

$script:AdbBin = Resolve-ToolPath "adb.exe" "adb"
$script:ScrcpyBin = Resolve-ToolPath "scrcpy.exe" "scrcpy"
$script:ScrcpyVbs = Join-Path $script:BinDir "scrcpy-noconsole.vbs"
if (Test-Path $script:BinDir) {
    $env:Path = "$($script:BinDir);$env:Path"
}

$script:CoreCode = @'
$script:DexResolutions = @(
    @{ Code = "1920x1080/192"; Label = "Full HD (1920x1080 / 192 DPI)" }
    @{ Code = "2560x1440/240"; Label = "QHD (2560x1440 / 240 DPI)" }
    @{ Code = "1600x900/160";  Label = "HD+ (1600x900 / 160 DPI)" }
    @{ Code = "1280x720/140";  Label = "HD (1280x720 / 140 DPI)" }
)
$script:VideoCodecs = @("h265", "h264", "av1")
$script:VideoBitrates = @("8M", "12M", "20M", "30M")
$script:RenderDrivers = @(
    @{ Code = "opengl";   Label = "OpenGL (Recomendado)" }
    @{ Code = "auto";     Label = "Automatico (SDL)" }
    @{ Code = "software"; Label = "Software (CPU)" }
)

function Get-DefaultConfig {
    return [ordered]@{
        pin           = ""
        wifiIp        = ""
        wifiPort      = 5555
        dexResolution = "1920x1080/192"
        videoCodec    = "h265"
        videoBitRate  = "20M"
        renderDriver  = "opengl"
        turnScreenOff = $true
        nativeMouse   = $false
        fps120        = $false
        enableAudio   = $true
    }
}

function Load-Config($configPath) {
    $cfg = Get-DefaultConfig
    if (-not (Test-Path $configPath)) {
        return $cfg
    }
    try {
        $raw = Get-Content $configPath -Raw -Encoding UTF8
        $data = $raw | ConvertFrom-Json
        if ($null -eq $data) { return $cfg }

        foreach ($k in @("pin", "wifiIp", "dexResolution", "videoCodec", "videoBitRate", "renderDriver")) {
            if ($null -ne $data.PSObject.Properties[$k]) {
                $val = $data.$k
                if ($null -ne $val -and -not ($val -is [bool])) {
                    $strVal = ([string]$val).Trim()
                    if ($strVal -ne "" -or $k -eq "pin" -or $k -eq "wifiIp") {
                        $cfg[$k] = $strVal
                    }
                }
            }
        }

        if ($null -ne $data.PSObject.Properties["wifiPort"]) {
            $parsedPort = 0
            if ([int]::TryParse(([string]$data.wifiPort), [ref]$parsedPort) -and $parsedPort -ge 1 -and $parsedPort -le 65535) {
                $cfg["wifiPort"] = $parsedPort
            }
        }

        foreach ($k in @("turnScreenOff", "nativeMouse", "fps120", "enableAudio")) {
            if ($null -ne $data.PSObject.Properties[$k] -and ($data.$k -is [bool])) {
                $cfg[$k] = [bool]$data.$k
            }
        }
    } catch {}
    return $cfg
}

function Save-Config($cfg, $configPath) {
    try {
        $json = $cfg | ConvertTo-Json -Depth 4
        $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
        [System.IO.File]::WriteAllText($configPath, ($json + "`n"), $utf8NoBom)
        return $true
    } catch {
        return $false
    }
}

function Get-WifiTarget($cfg) {
    $ip = ([string]$cfg["wifiIp"]).Trim()
    if (-not $ip) { return "" }
    $port = [int]$cfg["wifiPort"]
    if ($port -lt 1 -or $port -gt 65535) { $port = 5555 }
    return "${ip}:${port}"
}

function Invoke-Adb($adbBin, [string[]]$adbArgs) {
    if (-not $adbBin) { return "" }
    try {
        $out = & $adbBin @adbArgs 2>&1
        return (($out | Out-String).TrimEnd())
    } catch {
        return ""
    }
}

function Test-WifiSerial($serial) {
    if (-not $serial) { return $false }
    if ($serial -match "^\d{1,3}(?:\.\d{1,3}){3}:\d+$") { return $true }
    return ($serial -like "*_adb-tls-connect._tcp*") -or ($serial -like "*_adb._tcp*")
}

function Parse-AdbDevices($output) {
    $usb = [System.Collections.Generic.List[string]]::new()
    $wifi = [System.Collections.Generic.List[string]]::new()
    $unauthorized = [System.Collections.Generic.List[string]]::new()
    $offline = [System.Collections.Generic.List[string]]::new()
    $models = @{}

    if ($output) {
        foreach ($rawLine in ($output -split "`r?`n")) {
            $line = $rawLine.Trim()
            if (-not $line -or $line.StartsWith("*") -or $line.ToLower().StartsWith("list of devices")) {
                continue
            }
            $parts = $line -split "\s+"
            if ($parts.Count -lt 2) { continue }
            $serial = $parts[0]
            $state = $parts[1]

            for ($i = 2; $i -lt $parts.Count; $i++) {
                if ($parts[$i].StartsWith("model:")) {
                    $mVal = $parts[$i].Substring(6).Trim()
                    if ($mVal) { $models[$serial] = $mVal }
                    break
                }
            }

            switch ($state) {
                "device" {
                    if (Test-WifiSerial $serial) { $wifi.Add($serial) } else { $usb.Add($serial) }
                }
                "unauthorized" { $unauthorized.Add($serial) }
                "offline" { $offline.Add($serial) }
            }
        }
    }

    return [PSCustomObject]@{
        Usb          = $usb.ToArray()
        Wifi         = $wifi.ToArray()
        Unauthorized = $unauthorized.ToArray()
        Offline      = $offline.ToArray()
        Models       = $models
    }
}

function Parse-BatteryInfo($dumpsysOut) {
    $level = "?"
    $charging = $false
    if ($dumpsysOut) {
        if ($dumpsysOut -match "(?i)\blevel:\s*(\d+)") {
            $level = $matches[1]
        }
        if (($dumpsysOut -match "(?i)\b(?:AC|USB|Wireless|Dock)\s+powered:\s*true\b") -or ($dumpsysOut -match "(?i)\bstatus:\s*2\b")) {
            $charging = $true
        }
    }
    return [PSCustomObject]@{ Level = $level; Charging = $charging }
}

function Parse-ScreenSize($wmOut) {
    if ($wmOut) {
        if ($wmOut -match "(?i)Override size:\s*(\d+)x(\d+)") {
            return @([int]$matches[1], [int]$matches[2])
        }
        if ($wmOut -match "(?i)Physical size:\s*(\d+)x(\d+)") {
            return @([int]$matches[1], [int]$matches[2])
        }
    }
    return @(1080, 2340)
}

function Format-DeviceName($devName, $manufacturer, $model) {
    $d = if ($devName) { $devName.Trim() } else { "" }
    if ($d -and $d.ToLower() -ne "null") { return $d }

    $mfg = if ($manufacturer) { $manufacturer.Trim() } else { "" }
    if ($mfg.ToLower() -eq "null") { $mfg = "" }

    $mdl = if ($model) { $model.Trim().Replace("_", " ") } else { "" }
    if ($mdl.ToLower() -eq "null") { $mdl = "" }

    if ($mfg -and $mdl) {
        if ($mdl.ToLower().StartsWith($mfg.ToLower())) { return $mdl }
        $mfgFmt = if ($mfg -ceq $mfg.ToLower()) { (Get-Culture).TextInfo.ToTitleCase($mfg) } else { $mfg }
        return "$mfgFmt $mdl"
    }
    if ($mdl) { return $mdl }
    if ($mfg) { return $mfg }
    return "Dispositivo Android"
}

function Get-DeviceName($adbBin, [string[]]$targetArgs, $fallbackModel) {
    $cmd = "settings get global device_name 2>/dev/null; echo __GH_SEP__; getprop ro.product.manufacturer 2>/dev/null; echo __GH_SEP__; getprop ro.product.model 2>/dev/null"
    $out = Invoke-Adb $adbBin ($targetArgs + @("shell", $cmd))
    $parts = $out -split "__GH_SEP__"
    if ($parts.Count -ge 3) {
        return Format-DeviceName $parts[0] $parts[1] $parts[2]
    }
    return Format-DeviceName "" "" $fallbackModel
}

function Refresh-WifiIpFromUsb($adbBin, $usbSerial, $cfg, $configPath) {
    if (-not $usbSerial) { return "" }
    $out = Invoke-Adb $adbBin @("-s", $usbSerial, "shell", "ip -f inet addr show wlan0 2>/dev/null")
    if ($out -match "inet\s+(\d+\.\d+\.\d+\.\d+)") {
        $ip = $matches[1]
        if ($cfg["wifiIp"] -ne $ip) {
            $cfg["wifiIp"] = $ip
            Save-Config $cfg $configPath | Out-Null
        }
        return $ip
    }
    return ""
}

function New-QrPairingSession {
    $chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $bytes = New-Object byte[] 16
        $rng.GetBytes($bytes)
        $svcSuffix = -join (0..7 | ForEach-Object { $chars[$bytes[$_] % $chars.Length] })
        $pass = -join (8..15 | ForEach-Object { $chars[$bytes[$_] % $chars.Length] })
    } finally {
        $rng.Dispose()
    }
    $svc = "studio-$svcSuffix"
    return [PSCustomObject]@{
        ServiceName = $svc
        Password    = $pass
        Payload     = "WIFI:T:ADB;S:${svc};P:${pass};;"
    }
}

function Test-MdnsAvailable($adbBin) {
    $out = Invoke-Adb $adbBin @("mdns", "check")
    return ($out -match "(?i)mdns daemon version")
}

function Parse-MdnsServices($output) {
    $list = [System.Collections.Generic.List[object]]::new()
    if (-not $output) { return @() }
    foreach ($rawLine in ($output -split "`r?`n")) {
        $line = $rawLine.Trim()
        if (-not $line -or $line.ToLower().StartsWith("list of discovered")) { continue }
        $parts = $line -split "\s+"
        if ($parts.Count -lt 3) { continue }
        $addr = $parts[2]
        $list.Add([PSCustomObject]@{
            Name        = $parts[0]
            ServiceType = $parts[1].TrimEnd(".")
            Address     = $addr
            IsIpv4      = ($addr -match "^\d{1,3}(?:\.\d{1,3}){3}:\d+$")
        })
    }
    return $list.ToArray()
}

function Get-MdnsServices($adbBin) {
    return Parse-MdnsServices (Invoke-Adb $adbBin @("mdns", "services"))
}

function Find-MdnsPairingService($adbBin, $serviceName) {
    $svcs = Get-MdnsServices $adbBin | Where-Object { $_.Name -eq $serviceName -and $_.ServiceType -eq "_adb-tls-pairing._tcp" }
    if (-not $svcs) { return "" }
    $v4 = $svcs | Where-Object { $_.IsIpv4 } | Select-Object -First 1
    if ($v4) { return $v4.Address }
    return ($svcs | Select-Object -First 1).Address
}

function Find-MdnsConnectService($adbBin, $preferredIp) {
    $svcs = Get-MdnsServices $adbBin | Where-Object { $_.ServiceType -eq "_adb-tls-connect._tcp" }
    if (-not $svcs) { return "" }
    if ($preferredIp) {
        $pref = $svcs | Where-Object { $_.IsIpv4 -and $_.Address.StartsWith("${preferredIp}:") } | Select-Object -First 1
        if ($pref) { return $pref.Address }
    }
    $v4 = $svcs | Where-Object { $_.IsIpv4 } | Select-Object -First 1
    if ($v4) { return $v4.Address }
    return ($svcs | Select-Object -First 1).Address
}

function Save-Ipv4Target($cfg, $addr, $configPath) {
    if ($addr -match "^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$") {
        $ip = $matches[1]
        $port = [int]$matches[2]
        if ($port -ge 1 -and $port -le 65535 -and ($cfg["wifiIp"] -ne $ip -or $cfg["wifiPort"] -ne $port)) {
            $cfg["wifiIp"] = $ip
            $cfg["wifiPort"] = $port
            Save-Config $cfg $configPath | Out-Null
        }
    }
}

function Promote-WifiToTcpip($adbBin, $cfg, $configPath, $serial, $tcpPort = 5555) {
    if (-not $serial) { return $serial }

    $ip = ""
    $isV4Port = $false
    if ($serial -match "^(\d{1,3}(?:\.\d{1,3}){3}):(\d+)$") {
        $isV4Port = $true
        $ip = $matches[1]
        if ([int]$matches[2] -eq $tcpPort) {
            Save-Ipv4Target $cfg $serial $configPath
            return $serial
        }
    } else {
        $out = Invoke-Adb $adbBin @("-s", $serial, "shell", "ip -f inet addr show wlan0 2>/dev/null")
        if ($out -match "inet\s+(\d+\.\d+\.\d+\.\d+)") {
            $ip = $matches[1]
        } else {
            $ip = ([string]$cfg["wifiIp"]).Trim()
        }
    }

    if ($ip -notmatch "^\d{1,3}(?:\.\d{1,3}){3}$") { return $serial }

    $fixedTarget = "${ip}:${tcpPort}"
    $tcpOut = Invoke-Adb $adbBin @("-s", $serial, "tcpip", "$tcpPort")
    if ($tcpOut -notmatch "(?i)restarting") {
        return $serial
    }
    Start-Sleep -Milliseconds 800
    $connOut = Invoke-Adb $adbBin @("connect", $fixedTarget)
    if ($connOut -match "(?i)connected to") {
        if ($isV4Port -and $serial -ne $fixedTarget) {
            Invoke-Adb $adbBin @("disconnect", $serial) | Out-Null
        }
        Save-Ipv4Target $cfg $fixedTarget $configPath
        return $fixedTarget
    }
    return $serial
}

function Connect-WifiAddress($adbBin, $cfg, $configPath, $connectAddr) {
    $addr = ([string]$connectAddr).Trim()
    if ($addr -notmatch "^([^:\s]+):(\d{1,5})$" -or [int]$matches[2] -lt 1 -or [int]$matches[2] -gt 65535) {
        return [PSCustomObject]@{ Ok = $false; Message = "Endereco de conexao invalido. Use IP:Porta (ex.: 192.168.1.50:41234)."; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }
    $connRes = Invoke-Adb $adbBin @("connect", $addr)
    if ($connRes -match "(?i)connected to") {
        Save-Ipv4Target $cfg $addr $configPath
        $finalTarget = Promote-WifiToTcpip $adbBin $cfg $configPath $addr
        return [PSCustomObject]@{ Ok = $true; Message = "Conectado em $finalTarget"; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }
    $err = if ($connRes) { $connRes } else { "Falha ao conectar em $addr." }
    return [PSCustomObject]@{ Ok = $false; Message = $err; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
}

function Complete-QrPairing($adbBin, $cfg, $configPath, $serviceName, $password, $pairingAddr) {
    $res = Invoke-Adb $adbBin @("pair", $pairingAddr, $password)
    if ($res -notmatch "(?i)(successfully paired|paired to)") {
        $msg = if ($res) { $res } else { "Falha ao parear via QR Code." }
        return [PSCustomObject]@{ Ok = $false; Connected = $false; Message = $msg; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }

    $pairIp = ""
    if ($pairingAddr -match "^(\d{1,3}(?:\.\d{1,3}){3}):\d+$") {
        $pairIp = $matches[1]
        if ($cfg["wifiIp"] -ne $pairIp) {
            $cfg["wifiIp"] = $pairIp
            Save-Config $cfg $configPath | Out-Null
        }
    }

    $deadline = (Get-Date).AddSeconds(5)
    while ($true) {
        $parsed = Parse-AdbDevices (Invoke-Adb $adbBin @("devices", "-l"))
        if ($parsed.Wifi.Count -gt 0) {
            $finalSerial = Promote-WifiToTcpip $adbBin $cfg $configPath $parsed.Wifi[0]
            Save-Ipv4Target $cfg $finalSerial $configPath
            return [PSCustomObject]@{ Ok = $true; Connected = $true; Message = "Pareado e conectado via Wi-Fi ($finalSerial)!"; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
        }
        $connAddr = Find-MdnsConnectService $adbBin $pairIp
        if ($connAddr) {
            $cRes = Connect-WifiAddress $adbBin $cfg $configPath $connAddr
            if ($cRes.Ok) {
                return [PSCustomObject]@{ Ok = $true; Connected = $true; Message = "Pareado e conectado! $($cRes.Message)"; WifiIp = $cRes.WifiIp; WifiPort = $cRes.WifiPort }
            }
        }
        if ((Get-Date) -ge $deadline) { break }
        Start-Sleep -Milliseconds 600
    }
    return [PSCustomObject]@{ Ok = $true; Connected = $false; Message = "Pareado com sucesso! Desligue e ligue a chave 'Depuracao por Wi-Fi' no celular e clique em Atualizar."; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
}

function Format-WifiConnLabel($serial) {
    if (-not $serial) { return "Wi-Fi" }
    if (($serial -like "*_adb-tls-connect._tcp*") -or ($serial -like "*_adb._tcp*")) {
        return "Wi-Fi (Automatico)"
    }
    return "Wi-Fi ($serial)"
}

function Get-ConnectionInfo($adbBin, $cfg, $configPath) {
    $parsed = Parse-AdbDevices (Invoke-Adb $adbBin @("devices", "-l"))

    $mdnsAddr = ""
    if ($parsed.Usb.Count -eq 0 -and $parsed.Wifi.Count -eq 0 -and $parsed.Unauthorized.Count -eq 0) {
        $mdnsAddr = Find-MdnsConnectService $adbBin $cfg["wifiIp"]
        if ($mdnsAddr) {
            $cOut = Invoke-Adb $adbBin @("connect", $mdnsAddr)
            if ($cOut -match "(?i)connected to") {
                Save-Ipv4Target $cfg $mdnsAddr $configPath
            }
            $parsed = Parse-AdbDevices (Invoke-Adb $adbBin @("devices", "-l"))
        }
    }

    if ($parsed.Usb.Count -eq 0 -and $parsed.Wifi.Count -eq 0 -and $parsed.Unauthorized.Count -eq 0) {
        $wTarget = Get-WifiTarget $cfg
        if ($wTarget -and $wTarget -ne $mdnsAddr) {
            if ($parsed.Offline -contains $wTarget) {
                Invoke-Adb $adbBin @("disconnect", $wTarget) | Out-Null
            }
            Invoke-Adb $adbBin @("connect", $wTarget) | Out-Null
            $parsed = Parse-AdbDevices (Invoke-Adb $adbBin @("devices", "-l"))
        }
    }

    $state = "disconnected"
    $targetArgs = @()
    $connType = "none"
    $conn = "Desconectado"
    $serial = ""

    if ($parsed.Usb.Count -gt 0) {
        $serial = $parsed.Usb[0]
        Refresh-WifiIpFromUsb $adbBin $serial $cfg $configPath | Out-Null
        $state = "connected"
        $targetArgs = @("-s", $serial)
        $connType = "usb"
        $conn = "Cabo USB (Zero Latencia)"
    } elseif ($parsed.Wifi.Count -gt 0) {
        $fixed = $parsed.Wifi | Where-Object { $_.EndsWith(":5555") } | Select-Object -First 1
        $serial = if ($fixed) { $fixed } else { $parsed.Wifi[0] }
        $serial = Promote-WifiToTcpip $adbBin $cfg $configPath $serial
        $state = "connected"
        $targetArgs = @("-s", $serial)
        $connType = "wifi"
        $conn = Format-WifiConnLabel $serial
    } elseif ($parsed.Unauthorized.Count -gt 0) {
        $serial = $parsed.Unauthorized[0]
        $state = "unauthorized"
        $conn = "Aguardando autorizacao USB"
    } elseif ($parsed.Offline.Count -gt 0) {
        $serial = $parsed.Offline[0]
        $state = "offline"
        $conn = "Dispositivo offline"
    }

    $battery = "?"
    $charging = $false
    $deviceName = "Dispositivo Android"
    if ($state -eq "connected") {
        $batt = Parse-BatteryInfo (Invoke-Adb $adbBin ($targetArgs + @("shell", "dumpsys", "battery")))
        $battery = $batt.Level
        $charging = $batt.Charging
        $fallback = if ($parsed.Models.ContainsKey($serial)) { $parsed.Models[$serial] } else { "" }
        $deviceName = Get-DeviceName $adbBin $targetArgs $fallback
    }

    $isRunning = [bool](Get-Process scrcpy -ErrorAction SilentlyContinue)

    return [PSCustomObject]@{
        State      = $state
        TargetArgs = $targetArgs
        ConnType   = $connType
        Conn       = $conn
        DeviceName = $deviceName
        Battery    = $battery
        Charging   = $charging
        IsRunning  = $isRunning
        Serial     = $serial
        WifiIp     = $cfg["wifiIp"]
    }
}

function Format-AndroidInputText($text) {
    $escaped = $text.Replace(" ", "%s").Replace("'", "'\''")
    return "'$escaped'"
}

function Unlock-Device($adbBin, [string[]]$targetArgs, $pin, [bool]$force) {
    if (-not $targetArgs -or $targetArgs.Count -eq 0) { return $false }

    Invoke-Adb $adbBin ($targetArgs + @("shell", "input", "keyevent", "224")) | Out-Null
    $win = Invoke-Adb $adbBin ($targetArgs + @("shell", "dumpsys", "window"))
    $trust = Invoke-Adb $adbBin ($targetArgs + @("shell", "dumpsys", "trust"))
    $isLocked = $force -or ($win -match "isKeyguardShowing=true") -or ($trust -match "deviceLocked=1")

    if ($isLocked) {
        $size = Parse-ScreenSize (Invoke-Adb $adbBin ($targetArgs + @("shell", "wm", "size")))
        $x = [int]($size[0] / 2)
        $yStart = [int]($size[1] * 0.78)
        $yEnd = [int]($size[1] * 0.25)
        Invoke-Adb $adbBin ($targetArgs + @("shell", "input", "keyevent", "82")) | Out-Null
        Invoke-Adb $adbBin ($targetArgs + @("shell", "input", "swipe", "$x", "$yStart", "$x", "$yEnd", "150")) | Out-Null
        if ($pin) {
            Start-Sleep -Milliseconds 400
            $safePin = Format-AndroidInputText $pin
            Invoke-Adb $adbBin ($targetArgs + @("shell", "input", "text", $safePin)) | Out-Null
            Invoke-Adb $adbBin ($targetArgs + @("shell", "input", "keyevent", "66")) | Out-Null
            Start-Sleep -Milliseconds 500
        }
    }
    return $true
}

function Enable-WifiViaUsb($adbBin, $cfg, $configPath) {
    $parsed = Parse-AdbDevices (Invoke-Adb $adbBin @("devices", "-l"))
    if ($parsed.Usb.Count -eq 0) {
        return [PSCustomObject]@{ Kind = "nousb"; Message = "Nenhum aparelho detectado via cabo USB."; WifiIp = $cfg["wifiIp"] }
    }

    $usbSerial = $parsed.Usb[0]
    $port = [int]$cfg["wifiPort"]
    if ($port -lt 1 -or $port -gt 65535) { $port = 5555 }

    Invoke-Adb $adbBin @("-s", $usbSerial, "tcpip", "$port") | Out-Null
    Start-Sleep -Milliseconds 800

    $ip = Refresh-WifiIpFromUsb $adbBin $usbSerial $cfg $configPath
    if (-not $ip) {
        return [PSCustomObject]@{ Kind = "noip"; Message = "Nao foi possivel obter o IP Wi-Fi do celular. Verifique se o Wi-Fi esta ligado."; WifiIp = $cfg["wifiIp"] }
    }

    $res = Invoke-Adb $adbBin @("connect", "${ip}:${port}")
    if ($res -match "(?i)connected to") {
        return [PSCustomObject]@{ Kind = "ok"; Message = $res; WifiIp = $ip }
    }
    return [PSCustomObject]@{ Kind = "fail"; Message = $res; WifiIp = $ip }
}

function Pair-WifiDevice($adbBin, $cfg, $configPath, $pairAddr, $pairCode, $connectAddr) {
    $pAddr = ([string]$pairAddr).Trim()
    $pCode = ([string]$pairCode).Trim()
    $cAddr = ([string]$connectAddr).Trim()

    if ($pAddr -notmatch "^([^:\s]+):(\d{1,5})$" -or [int]$matches[2] -lt 1 -or [int]$matches[2] -gt 65535) {
        return [PSCustomObject]@{ Ok = $false; Message = "Endereco de pareamento invalido. Use IP:Porta (ex.: 192.168.1.50:37123)."; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }
    if ($pCode -notmatch "^\d{4,}$") {
        return [PSCustomObject]@{ Ok = $false; Message = "Codigo de pareamento invalido. Informe os digitos exibidos no celular."; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }
    $cHost = ""
    $cPort = 0
    if ($cAddr) {
        if ($cAddr -notmatch "^([^:\s]+):(\d{1,5})$" -or [int]$matches[2] -lt 1 -or [int]$matches[2] -gt 65535) {
            return [PSCustomObject]@{ Ok = $false; Message = "Endereco de conexao invalido. Use IP:Porta (ex.: 192.168.1.50:41234)."; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
        }
        $cHost = $matches[1]
        $cPort = [int]$matches[2]
    }

    $res = Invoke-Adb $adbBin @("pair", $pAddr, $pCode)
    if ($res -notmatch "(?i)(successfully paired|paired to)") {
        $msg = if ($res) { $res } else { "Falha ao parear via Wi-Fi. Verifique IP, porta e codigo." }
        return [PSCustomObject]@{ Ok = $false; Message = $msg; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }

    if ($cAddr) {
        $connRes = Invoke-Adb $adbBin @("connect", $cAddr)
        if ($connRes -notmatch "(?i)connected to") {
            return [PSCustomObject]@{ Ok = $false; Message = "Pareado, mas falhou ao conectar em ${cAddr}: $connRes"; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
        }
        if ($cHost -match "^\d{1,3}(?:\.\d{1,3}){3}$") {
            $cfg["wifiIp"] = $cHost
            $cfg["wifiPort"] = $cPort
            Save-Config $cfg $configPath | Out-Null
        }
        return [PSCustomObject]@{ Ok = $true; Message = "$res`n$connRes"; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
    }

    return [PSCustomObject]@{ Ok = $true; Message = $res; WifiIp = $cfg["wifiIp"]; WifiPort = $cfg["wifiPort"] }
}

function Build-ScrcpyArgs($targetArgs, $connType, $mode, $cfg, $deviceName) {
    $argsList = [System.Collections.Generic.List[string]]::new()
    foreach ($t in $targetArgs) { $argsList.Add($t) }

    if ($connType -eq "usb") {
        $argsList.Add("--video-buffer=20")
    } else {
        $argsList.Add("--video-buffer=40")
        $argsList.Add("--audio-buffer=80")
    }

    if ($mode -eq "dex") {
        $res = if ($cfg["dexResolution"]) { $cfg["dexResolution"] } else { "1920x1080/192" }
        $argsList.Add("--new-display=$res")
    }

    $driver = ([string]$cfg["renderDriver"]).Trim()
    if ($driver -and $driver -ne "auto") {
        $argsList.Add("--render-driver=$driver")
    }

    $codec = if ($cfg["videoCodec"]) { $cfg["videoCodec"] } else { "h265" }
    $bitrate = if ($cfg["videoBitRate"]) { $cfg["videoBitRate"] } else { "20M" }
    $argsList.Add("--video-codec=$codec")
    $argsList.Add("--video-bit-rate=$bitrate")
    $argsList.Add("--stay-awake")
    $argsList.Add($(if ($cfg["fps120"]) { "--max-fps=120" } else { "--max-fps=60" }))

    if ($cfg["turnScreenOff"]) { $argsList.Add("--turn-screen-off") }
    if ($cfg["nativeMouse"]) { $argsList.Add("--mouse=uhid") }
    if (-not $cfg["enableAudio"]) { $argsList.Add("--no-audio") }

    $title = if ($deviceName) { $deviceName } else { "Galaxy Desktop Hub" }
    if ($mode -eq "dex") { $title = "$title (DeX)" }
    $argsList.Add("--window-title=$title")
    return $argsList.ToArray()
}

function Start-ScrcpyMode($adbBin, $scrcpyBin, $scrcpyVbs, $binDir, $mode, $cfg, $configPath) {
    Get-Process scrcpy -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Milliseconds 300

    $info = Get-ConnectionInfo $adbBin $cfg $configPath
    if ($info.State -eq "unauthorized") {
        return [PSCustomObject]@{ Ok = $false; Message = "Dispositivo aguardando autorizacao.`n`nDesbloqueie o celular e toque em 'Permitir depuracao USB'." }
    }
    if ($info.State -eq "offline") {
        return [PSCustomObject]@{ Ok = $false; Message = "Dispositivo offline no ADB. Reconecte o cabo USB ou reinicie a Depuracao USB." }
    }
    if ($info.TargetArgs.Count -eq 0) {
        return [PSCustomObject]@{ Ok = $false; Message = "Nenhum dispositivo Android detectado por cabo ou Wi-Fi.`n`nDica: conecte o cabo USB ou use 'Conectar / Parear Wi-Fi'." }
    }

    Unlock-Device $adbBin $info.TargetArgs $cfg["pin"] $false | Out-Null
    $argsList = Build-ScrcpyArgs $info.TargetArgs $info.ConnType $mode $cfg $info.DeviceName

    $quotedArgs = ($argsList | ForEach-Object {
        if ($_ -match "\s") { "`"$_`"" } else { $_ }
    }) -join " "

    if ((Test-Path $scrcpyVbs) -and ($scrcpyBin.StartsWith($binDir, [System.StringComparison]::OrdinalIgnoreCase))) {
        $vbsArg = "`"$scrcpyVbs`" $quotedArgs"
        Start-Process "wscript.exe" -ArgumentList $vbsArg -WorkingDirectory $binDir
    } else {
        Start-Process -FilePath $scrcpyBin -ArgumentList $quotedArgs
    }

    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 100
        if (Get-Process scrcpy -ErrorAction SilentlyContinue) {
            return [PSCustomObject]@{ Ok = $true; Message = "" }
        }
    }

    $devs = Invoke-Adb $adbBin @("devices", "-l")
    return [PSCustomObject]@{
        Ok      = $false
        Message = "O scrcpy nao conseguiu iniciar.`n`nAparelhos detectados:`n$devs`n`nDica: execute 'Diagnostico_Conexao.bat' na pasta do app para ver os logs completos."
    }
}
'@

. ([scriptblock]::Create($script:CoreCode))
$script:Config = Load-Config $script:ConfigFile
$script:Busy = $false
$script:IsLoading = $true

$xaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Galaxy Desktop Hub (Portable)" Width="450" SizeToContent="Height"
        WindowStartupLocation="CenterScreen" ResizeMode="NoResize"
        Background="#18181b" Foreground="#f4f4f5" FontFamily="Segoe UI">
    <Window.Resources>
        <Style TargetType="Button">
            <Setter Property="Foreground" Value="#ffffff"/>
            <Setter Property="FontSize" Value="14"/>
            <Setter Property="FontWeight" Value="SemiBold"/>
            <Setter Property="Cursor" Value="Hand"/>
            <Setter Property="BorderThickness" Value="0"/>
            <Setter Property="Template">
                <Setter.Value>
                    <ControlTemplate TargetType="Button">
                        <Border x:Name="border" Background="{TemplateBinding Background}" CornerRadius="10" Padding="{TemplateBinding Padding}">
                            <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
                        </Border>
                        <ControlTemplate.Triggers>
                            <Trigger Property="IsMouseOver" Value="True">
                                <Setter TargetName="border" Property="Opacity" Value="0.88"/>
                            </Trigger>
                            <Trigger Property="IsPressed" Value="True">
                                <Setter TargetName="border" Property="Opacity" Value="0.75"/>
                            </Trigger>
                            <Trigger Property="IsEnabled" Value="False">
                                <Setter TargetName="border" Property="Opacity" Value="0.55"/>
                            </Trigger>
                        </ControlTemplate.Triggers>
                    </ControlTemplate>
                </Setter.Value>
            </Setter>
        </Style>
    </Window.Resources>

    <Grid Margin="22">
        <Grid.RowDefinitions>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="*"/>
            <RowDefinition Height="Auto"/>
            <RowDefinition Height="Auto"/>
        </Grid.RowDefinitions>

        <!-- Header -->
        <Grid Grid.Row="0" Margin="0,0,0,14">
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="Auto"/>
                <ColumnDefinition Width="8"/>
                <ColumnDefinition Width="Auto"/>
            </Grid.ColumnDefinitions>
            <StackPanel Grid.Column="0">
                <TextBlock x:Name="TxtTitle" Text="Galaxy Desktop Hub" FontSize="21" FontWeight="Bold" Foreground="#ffffff"/>
                <TextBlock Text="Central de Controle sem Fio e USB" FontSize="12" Foreground="#a1a1aa" Margin="0,2,0,0"/>
            </StackPanel>
            <Button x:Name="BtnHelp" Grid.Column="1" Content="?" Background="#3f3f46" Width="38" Height="38" ToolTip="Como preparar o celular (passo a passo)"/>
            <Button x:Name="BtnSettings" Grid.Column="3" Content="&#x2699;" Background="#3f3f46" Width="38" Height="38" ToolTip="Configuracoes"/>
        </Grid>

        <!-- Status Card -->
        <Border Grid.Row="1" Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="15,14" Margin="0,0,0,14">
            <Grid>
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width="*"/>
                    <ColumnDefinition Width="Auto"/>
                </Grid.ColumnDefinitions>
                <StackPanel Grid.Column="0" VerticalAlignment="Center">
                    <TextBlock x:Name="TxtConnection" Text="Detectando conexao..." FontSize="13" FontWeight="Bold" Foreground="#38bdf8"/>
                    <TextBlock x:Name="TxtDetails" Text="Aguarde..." FontSize="11" Foreground="#a1a1aa" Margin="0,3,0,0" TextWrapping="Wrap"/>
                </StackPanel>
                <Button x:Name="BtnRefresh" Grid.Column="1" Content="&#x21BB;" Background="#3f3f46" Width="36" Height="36" ToolTip="Atualizar Status"/>
            </Grid>
        </Border>

        <!-- Main Action Buttons -->
        <StackPanel Grid.Row="2">
            <Button x:Name="BtnDeX" Background="#2563eb" Height="64" Margin="0,0,0,10" Padding="16,8">
                <Grid Width="360">
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="40"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <TextBlock Grid.Column="0" Text="&#x1F5A5;" FontSize="22" VerticalAlignment="Center" HorizontalAlignment="Center"/>
                    <StackPanel Grid.Column="1" VerticalAlignment="Center">
                        <TextBlock Text="Modo Desktop (DeX)" FontSize="15" FontWeight="Bold"/>
                        <TextBlock x:Name="TxtDexSub" Text="Area de trabalho 1920x1080/192" FontSize="11" Foreground="#dbeafe"/>
                    </StackPanel>
                </Grid>
            </Button>

            <Button x:Name="BtnMirror" Background="#059669" Height="64" Margin="0,0,0,10" Padding="16,8">
                <Grid Width="360">
                    <Grid.ColumnDefinitions>
                        <ColumnDefinition Width="40"/>
                        <ColumnDefinition Width="*"/>
                    </Grid.ColumnDefinitions>
                    <TextBlock Grid.Column="0" Text="&#x1F4F1;" FontSize="22" VerticalAlignment="Center" HorizontalAlignment="Center"/>
                    <StackPanel Grid.Column="1" VerticalAlignment="Center">
                        <TextBlock Text="Espelhar Tela" FontSize="15" FontWeight="Bold"/>
                        <TextBlock Text="Espelhamento direto na resolucao nativa do celular" FontSize="11" Foreground="#d1fae5"/>
                    </StackPanel>
                </Grid>
            </Button>

            <Grid Margin="0,0,0,8">
                <Grid.ColumnDefinitions>
                    <ColumnDefinition Width="*"/>
                    <ColumnDefinition Width="10"/>
                    <ColumnDefinition Width="*"/>
                </Grid.ColumnDefinitions>
                <Button x:Name="BtnUnlock" Grid.Column="0" Background="#3f3f46" Height="40" Padding="10,2" ToolTip="Acorda a tela e envia o PIN configurado nas configuracoes (opcional)">
                    <StackPanel Orientation="Horizontal" HorizontalAlignment="Center">
                        <TextBlock Text="&#x1F513;" FontSize="14" VerticalAlignment="Center" Margin="0,0,6,0"/>
                        <TextBlock Text="Desbloquear" FontSize="13" VerticalAlignment="Center"/>
                    </StackPanel>
                </Button>
                <Button x:Name="BtnWifiPair" Grid.Column="2" Background="#3f3f46" Height="40" Padding="10,2" ToolTip="Conectar via QR Code, Cabo USB ou IP:Porta">
                    <StackPanel Orientation="Horizontal" HorizontalAlignment="Center">
                        <TextBlock Text="&#x1F4F6;" FontSize="14" VerticalAlignment="Center" Margin="0,0,6,0"/>
                        <TextBlock Text="Parear Wi-Fi" FontSize="13" VerticalAlignment="Center"/>
                    </StackPanel>
                </Button>
            </Grid>

            <Button x:Name="BtnStop" Background="#dc2626" Height="38" Margin="0,0,0,4" Padding="12,2" Visibility="Collapsed">
                <StackPanel Orientation="Horizontal" HorizontalAlignment="Center">
                    <TextBlock Text="&#x23F9;" FontSize="14" VerticalAlignment="Center" Margin="0,0,8,0"/>
                    <TextBlock Text="Encerrar Sessao Ativa do scrcpy" FontSize="12" VerticalAlignment="Center"/>
                </StackPanel>
            </Button>
        </StackPanel>

        <!-- Options Card -->
        <Border Grid.Row="3" Background="#202024" BorderBrush="#2e2e33" BorderThickness="1" CornerRadius="12" Padding="14,12" Margin="0,6,0,12">
            <StackPanel>
                <TextBlock Text="OPCOES RAPIDAS" FontSize="10" FontWeight="Bold" Foreground="#71717a" Margin="0,0,0,8"/>
                <CheckBox x:Name="ChkTurnOff" IsChecked="True" Foreground="#e4e4e7" FontSize="12" Cursor="Hand" Margin="0,0,0,6">
                    <TextBlock Text="Apagar a tela fisica do celular ao iniciar" Margin="4,0,0,0"/>
                </CheckBox>
                <CheckBox x:Name="ChkEnableAudio" IsChecked="True" Foreground="#e4e4e7" FontSize="12" Cursor="Hand" Margin="0,0,0,6">
                    <TextBlock Text="Transmitir audio do celular para o PC" Margin="4,0,0,0"/>
                </CheckBox>
                <CheckBox x:Name="ChkNativeMouse" IsChecked="False" Foreground="#e4e4e7" FontSize="12" Cursor="Hand" Margin="0,0,0,6">
                    <TextBlock Text="Mouse nativo com hover (solte com Alt)" Margin="4,0,0,0"/>
                </CheckBox>
                <CheckBox x:Name="Chk120Fps" IsChecked="False" Foreground="#e4e4e7" FontSize="12" Cursor="Hand">
                    <TextBlock Text="Modo fluido 120 FPS (desative se videos travarem)" Margin="4,0,0,0"/>
                </CheckBox>
                <TextBlock Text="Dica: Pressione F11 na janela do celular para Tela Cheia" FontSize="11" Foreground="#38bdf8" Margin="0,8,0,0"/>
            </StackPanel>
        </Border>

        <!-- Footer -->
        <TextBlock x:Name="TxtStatus" Grid.Row="4" Text="Selecione um modo acima para iniciar." FontSize="11" Foreground="#a1a1aa" HorizontalAlignment="Center"/>
    </Grid>
</Window>
"@

$reader = [System.Xml.XmlReader]::Create([System.IO.StringReader]::new($xaml))
$window = [System.Windows.Markup.XamlReader]::Load($reader)

$txtTitle = $window.FindName("TxtTitle")
$txtConnection = $window.FindName("TxtConnection")
$txtDetails = $window.FindName("TxtDetails")
$txtDexSub = $window.FindName("TxtDexSub")
$txtStatus = $window.FindName("TxtStatus")
$btnHelp = $window.FindName("BtnHelp")
$btnSettings = $window.FindName("BtnSettings")
$btnRefresh = $window.FindName("BtnRefresh")
$btnDeX = $window.FindName("BtnDeX")
$btnMirror = $window.FindName("BtnMirror")
$btnUnlock = $window.FindName("BtnUnlock")
$btnWifiPair = $window.FindName("BtnWifiPair")
$btnStop = $window.FindName("BtnStop")
$chkTurnOff = $window.FindName("ChkTurnOff")
$chkEnableAudio = $window.FindName("ChkEnableAudio")
$chkNativeMouse = $window.FindName("ChkNativeMouse")
$chk120Fps = $window.FindName("Chk120Fps")

$chkTurnOff.IsChecked = [bool]$script:Config["turnScreenOff"]
$chkEnableAudio.IsChecked = [bool]$script:Config["enableAudio"]
$chkNativeMouse.IsChecked = [bool]$script:Config["nativeMouse"]
$chk120Fps.IsChecked = [bool]$script:Config["fps120"]
$script:IsLoading = $false

$interactiveButtons = @($btnSettings, $btnRefresh, $btnDeX, $btnMirror, $btnUnlock, $btnWifiPair, $btnStop)

function Update-DexSubtitle {
    $txtDexSub.Text = "Area de trabalho $($script:Config['dexResolution']) - $($script:Config['videoCodec']) - $($script:Config['renderDriver'])"
}

function Sync-ConfigFromCheckboxes {
    $script:Config["turnScreenOff"] = [bool]$chkTurnOff.IsChecked
    $script:Config["enableAudio"] = [bool]$chkEnableAudio.IsChecked
    $script:Config["nativeMouse"] = [bool]$chkNativeMouse.IsChecked
    $script:Config["fps120"] = [bool]$chk120Fps.IsChecked
}

function Set-BusyState([bool]$isBusy) {
    $script:Busy = $isBusy
    foreach ($b in $interactiveButtons) {
        $b.IsEnabled = (-not $isBusy)
    }
}

function Set-ConnectionColor($hex) {
    $txtConnection.Foreground = [System.Windows.Media.BrushConverter]::new().ConvertFromString($hex)
}

function Apply-ConnectionInfo($info) {
    if ($info.WifiIp -and $script:Config["wifiIp"] -ne $info.WifiIp) {
        $script:Config["wifiIp"] = $info.WifiIp
    }
    switch ($info.State) {
        "connected" {
            $txtTitle.Text = if ($info.DeviceName) { $info.DeviceName } else { "Galaxy Desktop Hub" }
            $txtConnection.Text = "● Conectado: $($info.Conn)"
            Set-ConnectionColor "#4ade80"
            $bolt = if ($info.Charging) { "⚡" } else { "" }
            $runText = if ($info.IsRunning) { " • [scrcpy em execucao]" } else { " • Pronto" }
            $txtDetails.Text = "Bateria: $($info.Battery)%$bolt$runText"
        }
        "unauthorized" {
            $txtTitle.Text = "Galaxy Desktop Hub"
            $txtConnection.Text = "● Aguardando autorizacao USB"
            Set-ConnectionColor "#fbbf24"
            $txtDetails.Text = "Desbloqueie o celular e toque em 'Permitir depuracao USB'"
        }
        "offline" {
            $txtTitle.Text = "Galaxy Desktop Hub"
            $txtConnection.Text = "● Dispositivo offline"
            Set-ConnectionColor "#fbbf24"
            $txtDetails.Text = "Reconecte o cabo USB ou reinicie a Depuracao USB"
        }
        default {
            $txtTitle.Text = "Galaxy Desktop Hub"
            $txtConnection.Text = "● Desconectado"
            Set-ConnectionColor "#f87171"
            $txtDetails.Text = "Conecte o cabo USB ou ative o Wi-Fi"
        }
    }
    $btnStop.Visibility = if ($info.IsRunning) { [System.Windows.Visibility]::Visible } else { [System.Windows.Visibility]::Collapsed }
}

function Invoke-BgWork([string]$workScript, [hashtable]$params, [scriptblock]$onDone) {
    if ($script:Busy) { return $false }
    Set-BusyState $true

    $ps = [PowerShell]::Create()
    $null = $ps.AddScript($script:CoreCode)
    $null = $ps.AddStatement()
    $null = $ps.AddScript($workScript)
    if ($params) {
        $null = $ps.AddParameters($params)
    }
    $asyncResult = $ps.BeginInvoke()

    $timer = [System.Windows.Threading.DispatcherTimer]::new()
    $timer.Interval = [TimeSpan]::FromMilliseconds(50)
    $timer.Add_Tick({
        if (-not $asyncResult.IsCompleted) { return }
        $timer.Stop()
        $res = $null
        $errMsg = $null
        try {
            $res = $ps.EndInvoke($asyncResult)
            if ($ps.Streams.Error.Count -gt 0) {
                $errMsg = ($ps.Streams.Error | ForEach-Object { $_.ToString() }) -join "`n"
            }
        } catch {
            $errMsg = $_.Exception.Message
        } finally {
            $ps.Dispose()
            Set-BusyState $false
        }

        if ($errMsg) {
            [System.Windows.MessageBox]::Show($errMsg, "Erro inesperado", "OK", "Error") | Out-Null
            return
        }
        $val = if ($res -and $res.Count -gt 0) { $res[$res.Count - 1] } else { $null }
        if ($onDone) {
            & $onDone $val
        }
    })
    $timer.Start()
    return $true
}

function Request-Refresh($statusMessage) {
    $work = 'param($adbBin, $cfg, $configPath) Get-ConnectionInfo $adbBin $cfg $configPath'
    $cfgCopy = @{} + $script:Config
    Invoke-BgWork $work @{ adbBin = $script:AdbBin; cfg = $cfgCopy; configPath = $script:ConfigFile } {
        param($info)
        if ($info) { Apply-ConnectionInfo $info }
        if ($statusMessage) { $txtStatus.Text = $statusMessage }
    } | Out-Null
}

function Start-ModeAsync($mode) {
    Sync-ConfigFromCheckboxes
    Save-Config $script:Config $script:ConfigFile | Out-Null
    $txtStatus.Text = if ($mode -eq "dex") { "Iniciando Modo DeX..." } else { "Iniciando Espelhamento..." }
    $work = 'param($adbBin, $scrcpyBin, $scrcpyVbs, $binDir, $mode, $cfg, $configPath) Start-ScrcpyMode $adbBin $scrcpyBin $scrcpyVbs $binDir $mode $cfg $configPath'
    $cfgCopy = @{} + $script:Config
    Invoke-BgWork $work @{
        adbBin     = $script:AdbBin
        scrcpyBin  = $script:ScrcpyBin
        scrcpyVbs  = $script:ScrcpyVbs
        binDir     = $script:BinDir
        mode       = $mode
        cfg        = $cfgCopy
        configPath = $script:ConfigFile
    } {
        param($res)
        if ($res -and $res.Ok) {
            $window.Close()
        } else {
            $txtStatus.Text = "Erro ao iniciar o scrcpy."
            $msg = if ($res) { $res.Message } else { "Falha desconhecida ao abrir o scrcpy." }
            [System.Windows.MessageBox]::Show($msg, "Atencao", "OK", "Warning") | Out-Null
        }
    } | Out-Null
}

function Open-HelpModal {
    $hXaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Como preparar o celular" Width="440" SizeToContent="Height"
        WindowStartupLocation="CenterOwner" ResizeMode="NoResize"
        Background="#18181b" Foreground="#f4f4f5" FontFamily="Segoe UI">
    <StackPanel Margin="20">
        <TextBlock Text="Primeira vez? Siga estes 3 passos no celular" FontSize="14" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,12"/>

        <Border Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="14,12" Margin="0,0,0,10">
            <StackPanel>
                <TextBlock Text="1. Ativar as Opcoes do Desenvolvedor" FontSize="13" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,4"/>
                <TextBlock Text="Abra Configuracoes -&gt; Sobre o telefone -&gt; Informacoes do software e toque 7 vezes seguidas em 'Numero de compilacao' (confirme seu PIN se pedir)." FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap"/>
            </StackPanel>
        </Border>

        <Border Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="14,12" Margin="0,0,0,10">
            <StackPanel>
                <TextBlock Text="2. Ligar a Depuracao" FontSize="13" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,4"/>
                <TextBlock Text="Volte para Configuracoes, role ate o final em 'Opcoes do desenvolvedor' e ative 'Depuracao USB' (e 'Depuracao por Wi-Fi' se quiser usar sem cabo)." FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap"/>
            </StackPanel>
        </Border>

        <Border Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="14,12" Margin="0,0,0,14">
            <StackPanel>
                <TextBlock Text="3. Conectar ao HubPhone" FontSize="13" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,4"/>
                <TextBlock Text="- Sem cabo: clique em 'Parear Wi-Fi' aqui no app e escaneie o QR Code na tela.&#x0a;- Com cabo USB: conecte o cabo e toque em 'Permitir' no aviso exibido no celular." FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap"/>
            </StackPanel>
        </Border>

        <Button x:Name="BtnHelpOk" Content="Entendi" Background="#2563eb" Foreground="#ffffff" Padding="18,7" FontWeight="SemiBold" HorizontalAlignment="Right"/>
    </StackPanel>
</Window>
"@
    $hReader = [System.Xml.XmlReader]::Create([System.IO.StringReader]::new($hXaml))
    $dlg = [System.Windows.Markup.XamlReader]::Load($hReader)
    $dlg.Owner = $window
    $btnOk = $dlg.FindName("BtnHelpOk")
    $btnOk.Add_Click({ $dlg.Close() })
    $dlg.ShowDialog() | Out-Null
}

function Open-SettingsModal {
    $sXaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Configuracoes" Width="420" SizeToContent="Height"
        WindowStartupLocation="CenterOwner" ResizeMode="NoResize"
        Background="#18181b" Foreground="#f4f4f5" FontFamily="Segoe UI">
    <StackPanel Margin="20">
        <TextBlock Text="Preferencias do Dispositivo e Video" FontSize="14" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,12"/>

        <TextBlock Text="PIN / Senha da tela de bloqueio (opcional)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
        <PasswordBox x:Name="BoxPin" Background="#27272a" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4" Margin="0,0,0,10"/>

        <Grid Margin="0,0,0,10">
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="10"/>
                <ColumnDefinition Width="95"/>
            </Grid.ColumnDefinitions>
            <StackPanel Grid.Column="0">
                <TextBlock Text="IP Wi-Fi do celular" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
                <TextBox x:Name="TxtWifiIp" Background="#27272a" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4"/>
            </StackPanel>
            <StackPanel Grid.Column="2">
                <TextBlock Text="Porta ADB" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
                <TextBox x:Name="TxtWifiPort" Background="#27272a" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4"/>
            </StackPanel>
        </Grid>

        <TextBlock Text="Resolucao do Modo Desktop (DeX)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
        <ComboBox x:Name="CmbRes" Margin="0,0,0,10" Padding="6,4"/>

        <Grid Margin="0,0,0,10">
            <Grid.ColumnDefinitions>
                <ColumnDefinition Width="*"/>
                <ColumnDefinition Width="10"/>
                <ColumnDefinition Width="*"/>
            </Grid.ColumnDefinitions>
            <StackPanel Grid.Column="0">
                <TextBlock Text="Codec de Video" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
                <ComboBox x:Name="CmbCodec" Padding="6,4"/>
            </StackPanel>
            <StackPanel Grid.Column="2">
                <TextBlock Text="Bitrate" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
                <ComboBox x:Name="CmbBitrate" Padding="6,4"/>
            </StackPanel>
        </Grid>

        <TextBlock Text="Driver de Renderizacao (SDL)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,4"/>
        <ComboBox x:Name="CmbDriver" Margin="0,0,0,12" Padding="6,4"/>

        <TextBlock x:Name="TxtModalErr" Foreground="#f87171" FontSize="11" Visibility="Collapsed" Margin="0,0,0,8" TextWrapping="Wrap"/>

        <StackPanel Orientation="Horizontal" HorizontalAlignment="Right">
            <Button x:Name="BtnCancel" Content="Cancelar" Background="#3f3f46" Foreground="#ffffff" Padding="14,6" Margin="0,0,8,0"/>
            <Button x:Name="BtnSave" Content="Salvar" Background="#2563eb" Foreground="#ffffff" Padding="16,6" FontWeight="SemiBold"/>
        </StackPanel>
    </StackPanel>
</Window>
"@
    $sReader = [System.Xml.XmlReader]::Create([System.IO.StringReader]::new($sXaml))
    $dlg = [System.Windows.Markup.XamlReader]::Load($sReader)
    $dlg.Owner = $window

    $boxPin = $dlg.FindName("BoxPin")
    $txtIp = $dlg.FindName("TxtWifiIp")
    $txtPort = $dlg.FindName("TxtWifiPort")
    $cmbRes = $dlg.FindName("CmbRes")
    $cmbCodec = $dlg.FindName("CmbCodec")
    $cmbBitrate = $dlg.FindName("CmbBitrate")
    $cmbDriver = $dlg.FindName("CmbDriver")
    $txtErr = $dlg.FindName("TxtModalErr")
    $btnCancel = $dlg.FindName("BtnCancel")
    $btnSave = $dlg.FindName("BtnSave")

    $boxPin.Password = [string]$script:Config["pin"]
    $txtIp.Text = [string]$script:Config["wifiIp"]
    $txtPort.Text = [string]$script:Config["wifiPort"]

    function Populate-Combo($cmb, $items, $current) {
        $selectedIdx = 0
        $idx = 0
        $found = $false
        foreach ($it in $items) {
            $code = if ($it -is [hashtable]) { $it.Code } else { $it }
            $label = if ($it -is [hashtable]) { $it.Label } else { $it.ToUpper() }
            $ci = [System.Windows.Controls.ComboBoxItem]::new()
            $ci.Content = $label
            $ci.Tag = $code
            $cmb.Items.Add($ci) | Out-Null
            if ($code -eq $current) { $selectedIdx = $idx; $found = $true }
            $idx++
        }
        if (-not $found -and $current) {
            $ci = [System.Windows.Controls.ComboBoxItem]::new()
            $ci.Content = $current
            $ci.Tag = $current
            $cmb.Items.Add($ci) | Out-Null
            $selectedIdx = $idx
        }
        $cmb.SelectedIndex = $selectedIdx
    }

    Populate-Combo $cmbRes $script:DexResolutions $script:Config["dexResolution"]
    Populate-Combo $cmbCodec $script:VideoCodecs $script:Config["videoCodec"]
    Populate-Combo $cmbBitrate $script:VideoBitrates $script:Config["videoBitRate"]
    Populate-Combo $cmbDriver $script:RenderDrivers $script:Config["renderDriver"]

    $btnCancel.Add_Click({ $dlg.Close() })
    $btnSave.Add_Click({
        $pTxt = $txtPort.Text.Trim()
        if (-not $pTxt) { $pTxt = "5555" }
        $pNum = 0
        if (-not [int]::TryParse($pTxt, [ref]$pNum) -or $pNum -lt 1 -or $pNum -gt 65535) {
            $txtErr.Text = "Porta invalida. Informe um numero entre 1 e 65535."
            $txtErr.Visibility = [System.Windows.Visibility]::Visible
            return
        }

        $script:Config["pin"] = $boxPin.Password.Trim()
        $script:Config["wifiIp"] = $txtIp.Text.Trim()
        $script:Config["wifiPort"] = $pNum
        $script:Config["dexResolution"] = [string]$cmbRes.SelectedItem.Tag
        $script:Config["videoCodec"] = [string]$cmbCodec.SelectedItem.Tag
        $script:Config["videoBitRate"] = [string]$cmbBitrate.SelectedItem.Tag
        $script:Config["renderDriver"] = [string]$cmbDriver.SelectedItem.Tag
        Sync-ConfigFromCheckboxes
        Save-Config $script:Config $script:ConfigFile | Out-Null
        Update-DexSubtitle
        $txtStatus.Text = "Configuracoes salvas!"
        $dlg.Close()
    })

    $dlg.ShowDialog() | Out-Null
}

function Open-WifiModal {
    $wXaml = @"
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Conectar / Parear Wi-Fi" Width="455" SizeToContent="Height"
        WindowStartupLocation="CenterOwner" ResizeMode="NoResize"
        Background="#18181b" Foreground="#f4f4f5" FontFamily="Segoe UI">
    <ScrollViewer MaxHeight="680" VerticalScrollBarVisibility="Auto">
    <StackPanel Margin="20">
        <Border Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="14" Margin="0,0,0,12">
            <StackPanel>
                <TextBlock Text="1. Parear por QR Code (Recomendado - Sem Cabo)" FontSize="13" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,4"/>
                <TextBlock Text="No celular: Opcoes do desenvolvedor -&gt; Depuracao por Wi-Fi -&gt; Parear o dispositivo com um QR code." FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap" Margin="0,0,0,10"/>
                <Border Background="#ffffff" CornerRadius="14" Padding="10" HorizontalAlignment="Center" Margin="0,0,0,8">
                    <Image x:Name="ImgQr" Width="195" Height="195" RenderOptions.BitmapScalingMode="NearestNeighbor"/>
                </Border>
                <TextBlock x:Name="TxtQrStatus" Text="Aguardando leitura do QR Code..." FontSize="11" Foreground="#38bdf8" TextAlignment="Center" TextWrapping="Wrap" Margin="0,0,0,8"/>
                <Button x:Name="BtnRegenQr" Content="Gerar novo QR" Background="#3f3f46" Foreground="#ffffff" Padding="12,6" HorizontalAlignment="Center"/>
            </StackPanel>
        </Border>

        <Border Background="#27272a" BorderBrush="#333338" BorderThickness="1" CornerRadius="12" Padding="14" Margin="0,0,0,10">
            <StackPanel>
                <TextBlock Text="2. Ativar via Cabo USB (Porta 5555)" FontSize="13" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,4"/>
                <TextBlock Text="Conecte o cabo USB uma vez para habilitar o Wi-Fi tradicional." FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap" Margin="0,0,0,10"/>
                <Button x:Name="BtnUsbWifi" Content="Ativar Wi-Fi pelo Cabo USB" Background="#2563eb" Foreground="#ffffff" Padding="12,8" FontWeight="SemiBold"/>
            </StackPanel>
        </Border>

        <Expander Header="Outras opcoes (codigo manual ou IP:Porta)" Foreground="#e4e4e7" Margin="0,0,0,10">
            <Border Background="#27272a" CornerRadius="10" Padding="14" Margin="0,6,0,0">
                <StackPanel>
                    <TextBlock Text="Conectar direto (aparelho ja pareado)" FontSize="12" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,6"/>
                    <Grid Margin="0,0,0,12">
                        <Grid.ColumnDefinitions>
                            <ColumnDefinition Width="*"/>
                            <ColumnDefinition Width="8"/>
                            <ColumnDefinition Width="Auto"/>
                        </Grid.ColumnDefinitions>
                        <TextBox x:Name="TxtDirectAddr" Grid.Column="0" Background="#18181b" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4"/>
                        <Button x:Name="BtnDirectConn" Grid.Column="2" Content="Conectar" Background="#2563eb" Foreground="#ffffff" Padding="12,5" FontWeight="SemiBold"/>
                    </Grid>

                    <TextBlock Text="Parear com codigo de 6 digitos" FontSize="12" FontWeight="Bold" Foreground="#ffffff" Margin="0,0,0,6"/>
                    <TextBlock Text="IP e Porta de Pareamento (ex.: 192.168.1.50:37123)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,3"/>
                    <TextBox x:Name="TxtPairAddr" Background="#18181b" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4" Margin="0,0,0,8"/>

                    <TextBlock Text="Codigo de Pareamento (6 digitos)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,3"/>
                    <TextBox x:Name="TxtPairCode" Background="#18181b" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4" Margin="0,0,0,8"/>

                    <TextBlock Text="IP e Porta de Conexao (opcional, ex.: 192.168.1.50:41234)" FontSize="11" Foreground="#a1a1aa" Margin="0,0,0,3"/>
                    <TextBox x:Name="TxtConnAddr" Background="#18181b" Foreground="#f4f4f5" BorderBrush="#3f3f46" Padding="6,4" Margin="0,0,0,10"/>

                    <Button x:Name="BtnPairWifi" Content="Parear e Conectar" Background="#059669" Foreground="#ffffff" Padding="12,8" FontWeight="SemiBold"/>
                </StackPanel>
            </Border>
        </Expander>

        <TextBlock x:Name="TxtWifiMsg" FontSize="11" Foreground="#a1a1aa" TextWrapping="Wrap" Visibility="Collapsed" Margin="0,0,0,8"/>
        <Button x:Name="BtnCloseWifi" Content="Fechar" Background="#3f3f46" Foreground="#ffffff" Padding="14,6" HorizontalAlignment="Right"/>
    </StackPanel>
    </ScrollViewer>
</Window>
"@
    $wReader = [System.Xml.XmlReader]::Create([System.IO.StringReader]::new($wXaml))
    $dlg = [System.Windows.Markup.XamlReader]::Load($wReader)
    $dlg.Owner = $window

    $imgQr = $dlg.FindName("ImgQr")
    $txtQrStatus = $dlg.FindName("TxtQrStatus")
    $btnRegenQr = $dlg.FindName("BtnRegenQr")
    $btnUsb = $dlg.FindName("BtnUsbWifi")
    $txtDirectAddr = $dlg.FindName("TxtDirectAddr")
    $btnDirectConn = $dlg.FindName("BtnDirectConn")
    $btnPair = $dlg.FindName("BtnPairWifi")
    $btnClose = $dlg.FindName("BtnCloseWifi")
    $txtPairAddr = $dlg.FindName("TxtPairAddr")
    $txtPairCode = $dlg.FindName("TxtPairCode")
    $txtConnAddr = $dlg.FindName("TxtConnAddr")
    $txtMsg = $dlg.FindName("TxtWifiMsg")

    if ($script:Config["wifiIp"]) {
        $presetAddr = "$($script:Config['wifiIp']):$($script:Config['wifiPort'])"
        $txtConnAddr.Text = $presetAddr
        $txtDirectAddr.Text = $presetAddr
    }

    $qrPoll = @{
        Active    = $true
        Session   = $null
        MdnsOk    = $null
        PendingPs = $null
        PendingAr = $null
        Timer     = $null
        NextCheck = (Get-Date)
    }

    function Stop-QrPoll {
        $qrPoll.Active = $false
        if ($qrPoll.Timer) { $qrPoll.Timer.Stop() }
        if ($qrPoll.PendingPs) {
            try { $qrPoll.PendingPs.Stop() } catch {}
            try { $qrPoll.PendingPs.Dispose() } catch {}
            $qrPoll.PendingPs = $null
            $qrPoll.PendingAr = $null
        }
    }

    function Start-QrSession {
        Stop-QrPoll
        $qrPoll.Active = $true
        $qrPoll.MdnsOk = $null
        $session = New-QrPairingSession
        $qrPoll.Session = $session

        $matrix = [GalaxyQrEncoder]::Encode($session.Payload)
        $pxSize = 0
        $pixels = [GalaxyQrEncoder]::RenderBgra32($matrix, 6, 4, [ref]$pxSize)
        $bmp = [System.Windows.Media.Imaging.WriteableBitmap]::new(
            $pxSize, $pxSize, 96, 96, [System.Windows.Media.PixelFormats]::Bgra32, $null
        )
        $bmp.WritePixels([System.Windows.Int32Rect]::new(0, 0, $pxSize, $pxSize), $pixels, $pxSize * 4, 0)
        $imgQr.Source = $bmp
        $txtQrStatus.Text = "Aguardando leitura do QR Code..."
        $qrPoll.NextCheck = (Get-Date)

        $timer = [System.Windows.Threading.DispatcherTimer]::new()
        $timer.Interval = [TimeSpan]::FromMilliseconds(200)
        $timer.Add_Tick({
            if (-not $qrPoll.Active) { return }
            if ($qrPoll.PendingPs) {
                if (-not $qrPoll.PendingAr.IsCompleted) { return }
                $ps = $qrPoll.PendingPs
                $ar = $qrPoll.PendingAr
                $qrPoll.PendingPs = $null
                $qrPoll.PendingAr = $null
                $res = $null
                try {
                    $out = $ps.EndInvoke($ar)
                    if ($out -and $out.Count -gt 0) { $res = $out[$out.Count - 1] }
                } catch {} finally {
                    $ps.Dispose()
                }
                $qrPoll.NextCheck = (Get-Date).AddMilliseconds(800)

                if (-not $res) { return }
                if (-not $res.MdnsOk) {
                    Stop-QrPoll
                    $txtQrStatus.Text = "mDNS indisponivel no ADB. Use o codigo manual ou cabo USB abaixo."
                    return
                }
                if ($res.Found) {
                    Stop-QrPoll
                    if ($res.Ok) {
                        if ($res.WifiIp) { $script:Config["wifiIp"] = $res.WifiIp }
                        if ($res.WifiPort) { $script:Config["wifiPort"] = $res.WifiPort }
                        $txtStatus.Text = "Dispositivo pareado via QR Code!"
                        $dlg.Close()
                        [System.Windows.MessageBox]::Show($res.Message, "Pareamento concluido", "OK", "Information") | Out-Null
                        Request-Refresh ""
                    } else {
                        $txtQrStatus.Text = $res.Message
                    }
                }
                return
            }

            if ((Get-Date) -lt $qrPoll.NextCheck) { return }
            if (-not $script:AdbBin) {
                Stop-QrPoll
                $txtQrStatus.Text = "ADB nao encontrado."
                return
            }

            $ps = [PowerShell]::Create()
            $null = $ps.AddScript($script:CoreCode)
            $null = $ps.AddStatement()
            $null = $ps.AddScript(@'
param($adbBin, $cfg, $configPath, $serviceName, $password)
if (-not (Test-MdnsAvailable $adbBin)) {
    return [PSCustomObject]@{ MdnsOk = $false; Found = $false }
}
$addr = Find-MdnsPairingService $adbBin $serviceName
if (-not $addr) {
    return [PSCustomObject]@{ MdnsOk = $true; Found = $false }
}
$pRes = Complete-QrPairing $adbBin $cfg $configPath $serviceName $password $addr
return [PSCustomObject]@{ MdnsOk = $true; Found = $true; Ok = $pRes.Ok; Message = $pRes.Message; WifiIp = $pRes.WifiIp; WifiPort = $pRes.WifiPort }
'@)
            $cfgCopy = @{} + $script:Config
            $null = $ps.AddParameters(@{
                adbBin      = $script:AdbBin
                cfg         = $cfgCopy
                configPath  = $script:ConfigFile
                serviceName = $qrPoll.Session.ServiceName
                password    = $qrPoll.Session.Password
            })
            $qrPoll.PendingPs = $ps
            $qrPoll.PendingAr = $ps.BeginInvoke()
        })
        $qrPoll.Timer = $timer
        $timer.Start()
    }

    function Set-ModalBusy([bool]$b) {
        $btnRegenQr.IsEnabled = (-not $b)
        $btnUsb.IsEnabled = (-not $b)
        $btnDirectConn.IsEnabled = (-not $b)
        $btnPair.IsEnabled = (-not $b)
        $btnClose.IsEnabled = (-not $b)
    }

    $btnRegenQr.Add_Click({ Start-QrSession })
    $btnClose.Add_Click({ $dlg.Close() })
    $dlg.Add_Closed({ Stop-QrPoll })

    $btnUsb.Add_Click({
        $txtMsg.Text = "Ativando porta TCP/IP pelo cabo USB..."
        $txtMsg.Visibility = [System.Windows.Visibility]::Visible
        Set-ModalBusy $true
        $work = 'param($adbBin, $cfg, $configPath) Enable-WifiViaUsb $adbBin $cfg $configPath'
        $cfgCopy = @{} + $script:Config
        $started = Invoke-BgWork $work @{ adbBin = $script:AdbBin; cfg = $cfgCopy; configPath = $script:ConfigFile } {
            param($res)
            Set-ModalBusy $false
            if (-not $res) { return }
            if ($res.WifiIp) { $script:Config["wifiIp"] = $res.WifiIp }
            switch ($res.Kind) {
                "nousb" {
                    $txtMsg.Text = $res.Message
                    [System.Windows.MessageBox]::Show("Conecte o cabo USB no computador e no celular, e tente novamente.", "Conecte o Cabo USB", "OK", "Information") | Out-Null
                }
                "noip" { $txtMsg.Text = $res.Message }
                "ok" {
                    Stop-QrPoll
                    $txtStatus.Text = "Wi-Fi pronto ($($res.WifiIp)). Pode desplugar o cabo!"
                    $dlg.Close()
                    [System.Windows.MessageBox]::Show("Pareado via Wi-Fi no IP $($res.WifiIp).`n`nVoce ja pode desplugar o cabo USB!", "Wi-Fi Ativado!", "OK", "Information") | Out-Null
                    Request-Refresh ""
                }
                default {
                    $txtMsg.Text = "Resposta do ADB: $($res.Message)"
                    Request-Refresh ""
                }
            }
        }
        if (-not $started) { Set-ModalBusy $false }
    })

    $btnDirectConn.Add_Click({
        $cAddr = $txtDirectAddr.Text.Trim()
        $txtMsg.Text = "Conectando em $cAddr..."
        $txtMsg.Visibility = [System.Windows.Visibility]::Visible
        Set-ModalBusy $true
        $work = 'param($adbBin, $cfg, $configPath, $cAddr) Connect-WifiAddress $adbBin $cfg $configPath $cAddr'
        $cfgCopy = @{} + $script:Config
        $started = Invoke-BgWork $work @{ adbBin = $script:AdbBin; cfg = $cfgCopy; configPath = $script:ConfigFile; cAddr = $cAddr } {
            param($res)
            Set-ModalBusy $false
            if (-not $res) { return }
            if ($res.Ok) {
                Stop-QrPoll
                if ($res.WifiIp) { $script:Config["wifiIp"] = $res.WifiIp }
                if ($res.WifiPort) { $script:Config["wifiPort"] = $res.WifiPort }
                $txtStatus.Text = "Conectado em $cAddr!"
                $dlg.Close()
                Request-Refresh ""
            } else {
                $txtMsg.Text = $res.Message
            }
        }
        if (-not $started) { Set-ModalBusy $false }
    })

    $btnPair.Add_Click({
        $txtMsg.Text = "Pareando via Wi-Fi..."
        $txtMsg.Visibility = [System.Windows.Visibility]::Visible
        Set-ModalBusy $true
        $work = 'param($adbBin, $cfg, $configPath, $pairAddr, $pairCode, $connAddr) Pair-WifiDevice $adbBin $cfg $configPath $pairAddr $pairCode $connAddr'
        $cfgCopy = @{} + $script:Config
        $started = Invoke-BgWork $work @{
            adbBin     = $script:AdbBin
            cfg        = $cfgCopy
            configPath = $script:ConfigFile
            pairAddr   = $txtPairAddr.Text
            pairCode   = $txtPairCode.Text
            connAddr   = $txtConnAddr.Text
        } {
            param($res)
            Set-ModalBusy $false
            if (-not $res) { return }
            if ($res.Ok) {
                Stop-QrPoll
                if ($res.WifiIp) { $script:Config["wifiIp"] = $res.WifiIp }
                if ($res.WifiPort) { $script:Config["wifiPort"] = $res.WifiPort }
                $txtStatus.Text = "Dispositivo pareado via Wi-Fi!"
                $dlg.Close()
                [System.Windows.MessageBox]::Show($res.Message, "Pareamento concluido", "OK", "Information") | Out-Null
                Request-Refresh ""
            } else {
                $txtMsg.Text = $res.Message
            }
        }
        if (-not $started) { Set-ModalBusy $false }
    })

    Start-QrSession
    $dlg.ShowDialog() | Out-Null
}

foreach ($chk in @($chkTurnOff, $chkEnableAudio, $chkNativeMouse, $chk120Fps)) {
    $onToggle = {
        if (-not $script:IsLoading) {
            Sync-ConfigFromCheckboxes
            Save-Config $script:Config $script:ConfigFile | Out-Null
        }
    }
    $chk.Add_Checked($onToggle)
    $chk.Add_Unchecked($onToggle)
}

$btnHelp.Add_Click({ Open-HelpModal })
$btnSettings.Add_Click({ Open-SettingsModal })
$btnRefresh.Add_Click({ Request-Refresh "Status atualizado!" })
$btnDeX.Add_Click({ Start-ModeAsync "dex" })
$btnMirror.Add_Click({ Start-ModeAsync "mirror" })

$btnUnlock.Add_Click({
    $pin = [string]$script:Config["pin"]
    $work = 'param($adbBin, $cfg, $configPath, $pin) $info = Get-ConnectionInfo $adbBin $cfg $configPath; if ($info.TargetArgs.Count -eq 0) { return $info.State }; Unlock-Device $adbBin $info.TargetArgs $pin $true | Out-Null; return "ok"'
    $cfgCopy = @{} + $script:Config
    $txtStatus.Text = "Enviando comando de desbloqueio..."
    Invoke-BgWork $work @{ adbBin = $script:AdbBin; cfg = $cfgCopy; configPath = $script:ConfigFile; pin = $pin } {
        param($res)
        if ($res -eq "ok") {
            $txtStatus.Text = if ($pin) { "Comando de desbloqueio enviado!" } else { "Tela acordada (configure um PIN nas configuracoes se necessario)." }
        } elseif ($res -eq "unauthorized") {
            $txtStatus.Text = "Erro: autorize a depuracao USB na tela do celular."
        } else {
            $txtStatus.Text = "Erro: aparelho nao detectado."
        }
    } | Out-Null
})

$btnWifiPair.Add_Click({ Open-WifiModal })

$btnStop.Add_Click({
    Get-Process scrcpy -ErrorAction SilentlyContinue | Stop-Process -Force
    Request-Refresh "Sessao do scrcpy encerrada."
})

Update-DexSubtitle

$window.Add_Loaded({
    if (-not $script:AdbBin -or -not $script:ScrcpyBin) {
        $setupScript = Join-Path $PSScriptRoot "setup_windows.ps1"
        $ans = [System.Windows.MessageBox]::Show(
            "Primeira execucao detectada! O scrcpy e o adb ainda nao estao na pasta 'bin\'.`n`nDeseja baixar e instalar automaticamente a versao oficial agora? (~15 segundos)",
            "Configuracao Inicial - HubPhone",
            "YesNo",
            "Question"
        )
        if ($ans -eq "Yes" -and (Test-Path $setupScript)) {
            $txtConnection.Text = "● Baixando scrcpy oficial..."
            Set-ConnectionColor "#38bdf8"
            $txtDetails.Text = "Aguarde alguns segundos, baixando e extraindo para 'bin\'..."
            $txtStatus.Text = "Baixando dependencias do GitHub..."
            $work = 'param($setupPath) & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $setupPath 2>&1 | Out-String; return $LASTEXITCODE'
            Invoke-BgWork $work @{ setupPath = $setupScript } {
                param($code)
                $script:AdbBin = Resolve-ToolPath "adb.exe" "adb"
                $script:ScrcpyBin = Resolve-ToolPath "scrcpy.exe" "scrcpy"
                if ($script:AdbBin -and $script:ScrcpyBin) {
                    $env:Path = "$($script:BinDir);$env:Path"
                    Request-Refresh "scrcpy baixado e pronto para uso!"
                } else {
                    $txtConnection.Text = "● Falha no download automatico"
                    Set-ConnectionColor "#f87171"
                    $txtDetails.Text = "Verifique sua internet ou execute 'Baixar scrcpy (Windows).bat'"
                    [System.Windows.MessageBox]::Show("Nao foi possivel concluir o download automatico. Verifique sua conexao com a internet ou execute 'Baixar scrcpy (Windows).bat'.", "Erro no Download", "OK", "Warning") | Out-Null
                }
            } | Out-Null
            return
        }

        $txtConnection.Text = "● Faltam programas"
        Set-ConnectionColor "#f87171"
        $txtDetails.Text = "Execute 'Baixar scrcpy (Windows).bat' para baixar bin\scrcpy.exe e bin\adb.exe"
        return
    }
    Request-Refresh ""
})

$window.ShowDialog() | Out-Null
