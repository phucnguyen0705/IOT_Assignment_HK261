

param([Parameter(Mandatory)][ValidateSet('room1', 'room2')][string]$Room)

$repo = Resolve-Path "$PSScriptRoot\..\.."
$tasmota = Join-Path (Split-Path $repo) 'tasmota'
$envName = @{room1 = 'tasmota32s3-room'; room2 = 'tasmota32s3-room-ble'}[$Room]
$pio = "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"

if (-not (Test-Path "$tasmota\platformio.ini")) {
    "LỖI: không thấy mã nguồn Tasmota ở $tasmota"
    "Tải: git clone https://github.com/arendst/Tasmota `"$tasmota`""
    exit 1
}
if (-not (Test-Path $pio)) {
    "LỖI: chưa có PlatformIO ($pio)"
    "Cài extension PlatformIO IDE trong VS Code (tự cài PlatformIO Core), hoặc: py -3.13 -m pip install platformio"
    exit 1
}

Set-Location $tasmota
Copy-Item "$repo\room1_tasmota\platformio_override.ini" . -Force
Copy-Item "$repo\room1_tasmota\user_config_override.h" tasmota\ -Force
$out = "build_output\firmware\$envName"

"=== Build $envName ($Room) ==="
& $pio run -e $envName
if ($LASTEXITCODE -ne 0) {
    "`n=== Build lỗi, xoá cache rồi build lại một lần ==="
    & $pio run -e $envName -t clean | Out-Null
    & $pio run -e $envName
}

if ($LASTEXITCODE -ne 0) {
    "`n=============== BUILD THẤT BẠI ($envName) ==============="
    "Xem dòng 'error:' đầu tiên ở phía trên. Nguyên nhân hay gặp:"
    "  - Mất mạng khi tải thư viện / toolchain lần đầu  -> nối mạng, chạy lại 2.1"
    "  - Hết dung lượng ổ C (cần ~5 GB)                  -> dọn ổ, chạy lại 2.1"
    "  - Sửa sai user_config_override.h / platformio_override.ini trong room1_tasmota -> sửa lại theo lỗi"
    "  - Cache PlatformIO hỏng                          -> xoá thư mục $tasmota\.pio rồi chạy lại 2.1"
    if (Test-Path "$out.factory.bin") {
        $old = Get-Item "$out.factory.bin"
        "`nVẫn còn bản build cũ: $($old.Name) ($($old.LastWriteTime)). Task 2.2 sẽ nạp bản này nếu bạn chạy tiếp."
    } else {
        "`nChưa có bản build nào cho ${envName}: phải build thành công mới chạy được 2.2."
    }
    exit 1
}

New-Item -ItemType Directory -Force "$repo\gateway\firmware" | Out-Null
Copy-Item "$out.bin" "$repo\gateway\firmware\" -Force
"`n=== Build xong, đã chép $envName.bin vào gateway\firmware (cho OTA 6.4) ==="
Get-Item "$out*.bin" | Format-Table Name, Length, LastWriteTime
"Tiếp theo: task 2.2 (nạp qua USB)"
