# Giai nen models_ung_dung.zip vao thu muc models cua ung dung va kiem tra.
# Cach de nhat: bam dup cai_mo_hinh.bat (nam cung thu muc).
# Hoac trong PowerShell:  powershell -ExecutionPolicy Bypass -File .\cai_mo_hinh.ps1 [-Zip "duong\dan\models_ung_dung.zip"]
param([string]$Zip = "")

$ErrorActionPreference = "Stop"
$App = (Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "..\..")).Path
Set-Location $App
Start-Transcript -Path (Join-Path $App "cai_mo_hinh_log.txt") -Force | Out-Null

function Done($msg, $color) {
    Write-Host ""
    Write-Host $msg -ForegroundColor $color
    Stop-Transcript | Out-Null
    Read-Host "Bam Enter de dong cua so"
}

try {
    Write-Host "Thu muc ung dung: $App"
    if (-not (Test-Path (Join-Path $App "app\main.py"))) {
        Done "[LOI] Hay dat cai_mo_hinh.ps1 trong thu muc ung dung (scripts\windows trong repo)." Red; return
    }

    if (-not $Zip) {
        $dirs = @((Join-Path $env:USERPROFILE "Downloads"), $App) | Where-Object { Test-Path $_ }
        $cands = @(Get-ChildItem -Path $dirs -Filter "models_ung_dung*.zip" -File -ErrorAction SilentlyContinue |
                   Sort-Object LastWriteTime -Descending)
        if ($cands.Count -eq 0) {
            Done ("[LOI] Khong tim thay models_ung_dung*.zip trong:`n  " + ($dirs -join "`n  ") +
                  "`nHay chay notebook 08_dong_goi_mo_hinh tren Colab va tai tep ve, hoac chay lai voi -Zip `"duong dan tep`".") Red; return
        }
        $Zip = $cands[0].FullName
    }
    if (-not (Test-Path $Zip)) { Done "[LOI] Khong co tep: $Zip" Red; return }
    $sizeMB = [math]::Round((Get-Item $Zip).Length / 1MB)
    Write-Host "Tep zip: $Zip ($sizeMB MB)"

    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [System.IO.Compression.ZipFile]::OpenRead($Zip)
    try {
        $names = $z.Entries | ForEach-Object { $_.FullName }
        if (-not ($names | Where-Object { $_ -like "models/*" })) {
            Done "[LOI] Tep zip khong co thu muc models/ ben trong - co the tai nham tep hoac tep bi loi khi tai." Red; return
        }
        # xoa mo hinh cu de tranh lan phien ban
        foreach ($d in "phobert_cam_xuc", "phobert_chu_de") {
            $p = Join-Path $App "models\$d"
            if (Test-Path $p) { Remove-Item $p -Recurse -Force }
        }
        Get-ChildItem (Join-Path $App "models") -Filter "svm_*.joblib" -ErrorAction SilentlyContinue | Remove-Item -Force

        Write-Host "Dang giai nen $($z.Entries.Count) tep..."
        foreach ($e in $z.Entries) {
            if ($e.FullName.EndsWith("/")) { continue }
            $dest = Join-Path $App ($e.FullName -replace "/", "\")
            $dir = Split-Path -Parent $dest
            if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dest, $true)
            Write-Host ("  " + $e.FullName)
        }
    } finally { $z.Dispose() }

    Write-Host ""
    Write-Host "Kiem tra thu muc models:"
    $ok = $true
    foreach ($m in @(@("cam xuc", "models\phobert_cam_xuc\config.json", "models\svm_cam_xuc.joblib"),
                     @("chu de",  "models\phobert_chu_de\config.json",  "models\svm_chu_de.joblib"))) {
        if (Test-Path (Join-Path $App $m[1]))     { Write-Host ("  [OK] {0}: PhoBERT" -f $m[0]) -ForegroundColor Green }
        elseif (Test-Path (Join-Path $App $m[2])) { Write-Host ("  [OK] {0}: SVM (chua co PhoBERT)" -f $m[0]) -ForegroundColor Yellow }
        else { Write-Host ("  [THIEU] {0}" -f $m[0]) -ForegroundColor Red; $ok = $false }
    }

    $pv = Join-Path $App "models\phien_ban.json"
    $pip = Join-Path $App ".venv\Scripts\pip.exe"
    if (Test-Path $pv) {
        $ver = (Get-Content $pv -Raw -Encoding UTF8 | ConvertFrom-Json).scikit_learn
        if (Test-Path $pip) {
            Write-Host "Cai scikit-learn==$ver cho khop voi Colab..."
            & $pip install -q "scikit-learn==$ver"
            if ($LASTEXITCODE -ne 0) { Write-Host "  (khong cai duoc ban $ver - ung dung van chay duoc voi PhoBERT)" -ForegroundColor Yellow }
        } else {
            Write-Host "Chua co .venv: lan dau bam dup chay_ung_dung.bat se tu cai thu vien; sau do chay lai cai_mo_hinh.bat mot lan de khop scikit-learn $ver."
        }
    }
    if ($ok) { Done "XONG! Bam dup chay_ung_dung.bat de mo ung dung." Green } else { Done "Con thieu mo hinh - xem cac dong [THIEU] o tren." Red }
}
catch {
    Done ("[LOI] " + $_.Exception.Message + "`n(Chi tiet da luu trong cai_mo_hinh_log.txt)") Red
}
