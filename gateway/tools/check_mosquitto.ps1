

param([string]$Ssid = "", [string]$WifiPass = "")
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$cfg = (Get-Content "$PSScriptRoot\..\config.json" -Raw | ConvertFrom-Json).local_mqtt
$sub = "C:\Program Files\mosquitto\mosquitto_sub.exe"
$ok = $true
function Say($tag, $msg) { Write-Host ("[{0}] {1}" -f $tag, $msg) -ForegroundColor @{OK='Green';LOI='Red';'..'='Gray'}[$tag] }

function Get-WifiName {
    @((netsh wlan show interfaces) -match '^\s*SSID\s*:' | ForEach-Object { ($_ -split ':',2)[1].Trim() }) +
    @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | ForEach-Object { $_.Name -replace '\s+\d+$','' })
}
if ($Ssid) {
    $cur = Get-WifiName
    if ($cur -contains $Ssid) { Say OK "PC da o Wi-Fi $Ssid" }
    else {
        Say .. "Dang noi PC vao Wi-Fi $Ssid ..."
        $hex = -join ([Text.Encoding]::UTF8.GetBytes($Ssid) | ForEach-Object { $_.ToString('X2') })
        $esc = [Security.SecurityElement]::Escape($Ssid); $pw = [Security.SecurityElement]::Escape($WifiPass)
        $auth = if ($WifiPass) { "<authEncryption><authentication>WPA2PSK</authentication><encryption>AES</encryption><useOneX>false</useOneX></authEncryption><sharedKey><keyType>passPhrase</keyType><protected>false</protected><keyMaterial>$pw</keyMaterial></sharedKey>" } else { "<authEncryption><authentication>open</authentication><encryption>none</encryption><useOneX>false</useOneX></authEncryption>" }
        $xml = "<?xml version=`"1.0`"?><WLANProfile xmlns=`"http://www.microsoft.com/networking/WLAN/profile/v1`"><name>$esc</name><SSIDConfig><SSID><hex>$hex</hex><name>$esc</name></SSID></SSIDConfig><connectionType>ESS</connectionType><connectionMode>auto</connectionMode><MSM><security>$auth</security></MSM></WLANProfile>"
        $f = Join-Path $env:TEMP "wifi_$hex.xml"; Set-Content $f $xml -Encoding UTF8
        netsh wlan add profile filename="$f" user=current | Out-Null; Remove-Item $f
        netsh wlan connect name="$Ssid" | Out-Null
        $deadline = (Get-Date).AddSeconds(20)
        do { Start-Sleep 1; $cur = Get-WifiName } until (($cur -contains $Ssid) -or (Get-Date) -gt $deadline)
        if ($cur -contains $Ssid) { Say OK "Da noi Wi-Fi $Ssid"; Start-Sleep 3 } else { Say LOI "Khong noi duoc Wi-Fi $Ssid (sai mat khau hoac khong thay mang)"; $ok = $false }
    }
} else { Say .. "Giu Wi-Fi hien tai" }
$ip = py -3.13 -c "import socket; s=socket.socket(2,2); s.connect(('8.8.8.8',80)); print(s.getsockname()[0])" 2>$null
Say .. "IP cua PC: $ip  (mach phai dat MqttHost = IP nay)"

$svc = Get-Service mosquitto -ErrorAction SilentlyContinue
if (-not $svc) { Say LOI "Chua cai Mosquitto (README muc 5.1)"; exit 1 }

$listenAll = netstat -an | Select-String 'LISTENING' | Select-String '0\.0\.0\.0:1883'
if ($svc.Status -eq 'Running' -and $listenAll) { Say .. "Mosquitto dang chay tren 0.0.0.0:1883, khong can khoi dong lai" }
else {
    Say .. "Khoi dong lai Mosquitto ..."
    try { Restart-Service mosquitto -Force -ErrorAction Stop }
    catch {
        Say .. "Can quyen Administrator: bam Yes o hop thoai UAC ..."
        try { Start-Process powershell.exe -Verb RunAs -Wait -WindowStyle Hidden -ArgumentList '-NoProfile','-Command','Restart-Service mosquitto -Force' -ErrorAction Stop }
        catch { Say LOI "Khong restart duoc dich vu (da tu choi UAC?): $($_.Exception.Message)" }
    }
}
Start-Sleep 2
if ((Get-Service mosquitto).Status -eq 'Running') { Say OK "Dich vu mosquitto Running" } else { Say LOI "Dich vu mosquitto khong chay. Xem loi: cd 'C:\Program Files\mosquitto'; .\mosquitto -c mosquitto.conf -v"; $ok = $false }

if (netstat -an | Select-String 'LISTENING' | Select-String '0\.0\.0\.0:1883') { Say OK "Cong 0.0.0.0:1883 dang mo" } else { Say LOI "Khong nghe tren 0.0.0.0:1883 (thieu 'listener 1883 0.0.0.0' trong mosquitto.conf)"; $ok = $false }

foreach ($p in 1883, 8080) {
    $r = Get-NetFirewallRule -DisplayName "*$p*" -ErrorAction SilentlyContinue | Where-Object { "$($_.Enabled)" -eq 'True' -and "$($_.Direction)" -eq 'Inbound' -and "$($_.Action)" -eq 'Allow' } |
         Where-Object { @(($_ | Get-NetFirewallPortFilter).LocalPort) -contains "$p" }
    if ($r) { Say OK "Tuong lua cho phep TCP $p" } else { Say LOI "Tuong lua chua mo TCP $p (README muc 5.1)"; $ok = $false }
}

$out = & $sub -h 127.0.0.1 -p 1883 -u $cfg.username -P $cfg.password -t 'tele/+/LWT' -v -W 4 2>&1 | ForEach-Object { "$_" } | Out-String
if ($out -match 'Not authorized|refused|Connection error') { Say LOI "Dang nhap MQTT that bai voi user '$($cfg.username)': $($out.Trim())"; $ok = $false }
else {
    Say OK "Dang nhap MQTT bang user '$($cfg.username)' thanh cong"
    $rooms = $out -split "`r?`n" | Where-Object { $_ -match '^tele/(\S+)/LWT (\S+)' } | ForEach-Object { "$($Matches[1])=$($Matches[2])" }
    if ($rooms) { Say .. ("Mach: " + ($rooms -join ', ')) } else { Say .. "Chua co mach nao tung ket noi" }
}
if ($Ssid) { Say .. "Cho 12 s de mach ket noi lai ..."; Start-Sleep 12 }
$peers = netstat -an | Select-String "ESTABLISHED" | Select-String ":1883\s" | ForEach-Object { ($_ -split '\s+')[3] } | Where-Object { $_ -notmatch '^127\.' -and $_ -notmatch ':1883$' } | ForEach-Object { ($_ -split ':')[0] } | Sort-Object -Unique
Say .. ("Mach dang noi toi broker luc nay: " + $(if ($peers) { $peers -join ', ' } else { "khong co (doi IP PC? chay B1 voi cong 'mqtt' hoac COM de dat lai MqttHost)" }))

if ($ok) { Say OK "Mosquitto san sang. Tiep theo: A2 chay Gateway" } else { exit 1 }
