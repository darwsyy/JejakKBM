$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$flet = Join-Path $PSScriptRoot ".venv\Scripts\flet.exe"

if (-not (Test-Path $python) -or -not (Test-Path $flet)) {
    throw "Virtual environment belum siap. Jalankan instalasi requirements-dev.txt terlebih dahulu."
}

& $python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "Instalasi dependency build gagal." }

$env:PYTHONPATH = Join-Path $PSScriptRoot "backend"
$tzdataPath = & $python -c "import pathlib, tzdata; print(pathlib.Path(tzdata.__file__).parent)"
if ($LASTEXITCODE -ne 0) { throw "Paket tzdata tidak ditemukan." }
$tzdataData = "$($tzdataPath);tzdata"

Remove-Item -Recurse -Force (Join-Path $PSScriptRoot "build\JejakKBM"), (Join-Path $PSScriptRoot "dist\JejakKBM") -ErrorAction SilentlyContinue
Remove-Item -Force (Join-Path $PSScriptRoot "JejakKBM.spec") -ErrorAction SilentlyContinue

$arguments = @(
    "pack", "desktop_runtime.py",
    "--name", "JejakKBM",
    "--distpath", "dist",
    "--onedir",
    "--product-name", "JejakKBM",
    "--file-description", "JejakKBM - Jurnal Kegiatan Belajar Mengajar",
    "--product-version", "0.1.0",
    "--file-version", "0.1.0.0",
    "--hidden-import", "app",
    "--hidden-import", "app.main",
    "--hidden-import", "app.models",
    "--hidden-import", "app.schemas",
    "--hidden-import", "app.auth",
    "--hidden-import", "app.database",
    "--hidden-import", "tzdata",
    "--add-data", $tzdataData,
    "--yes"
)

& $flet @arguments
if ($LASTEXITCODE -ne 0) { throw "Build EXE gagal." }

Write-Host ""
Write-Host "Build selesai: $PSScriptRoot\dist\JejakKBM\JejakKBM.exe" -ForegroundColor Green
Write-Host "Salin seluruh folder dist\JejakKBM, jangan hanya file EXE."
