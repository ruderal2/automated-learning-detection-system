param(
    [switch]$SkipTests,
    [switch]$SkipZip
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Missing .venv. Create it and install requirements first."
}

if (-not $SkipTests) {
    Write-Host "== Running tests ==" -ForegroundColor Cyan
    $env:PYTHONPATH = $PSScriptRoot
    $env:QT_QPA_PLATFORM = "offscreen"
    & $python -m pytest tests -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed; build aborted." }
}

Write-Host "== Cleaning build ==" -ForegroundColor Cyan
foreach ($name in @("build", "dist")) {
    $path = Join-Path $PSScriptRoot $name
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

Write-Host "== PyInstaller ==" -ForegroundColor Cyan
& $python -m PyInstaller --noconfirm --clean StudyTrace.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$distRoot = Join-Path $PSScriptRoot "dist"
$appDir = Get-ChildItem $distRoot -Directory | Select-Object -First 1
if (-not $appDir) { throw "No dist application folder was produced." }
$exe = Get-ChildItem $appDir.FullName -Filter "*.exe" -File | Select-Object -First 1
if (-not $exe) { throw "No .exe was produced in $($appDir.FullName)." }

# PySide6's QtWidgets hook also pulls optional Qml/Quick runtime pieces.
# This is a Widgets-only app; prune them.
Get-ChildItem $appDir.FullName -Recurse -File -Include "Qt6Qml*.dll", "Qt6Quick*.dll" -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
$qmlDir = Join-Path $appDir.FullName "_internal\PySide6\Qt\qml"
if (Test-Path $qmlDir) { Remove-Item -Recurse -Force $qmlDir }

# Optional Qt payload not used by a native Widgets app.
Get-ChildItem $appDir.FullName -Recurse -File -Filter "opengl32sw.dll" -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem $appDir.FullName -Recurse -File -Filter "Qt6VirtualKeyboard.dll" -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue
$vkb = Join-Path $appDir.FullName "_internal\PySide6\plugins\platforminputcontexts"
if (Test-Path $vkb) { Remove-Item -Recurse -Force $vkb }
$trans = Join-Path $appDir.FullName "_internal\PySide6\translations"
if (Test-Path $trans) {
    Get-ChildItem $trans -File | Where-Object { $_.Name -notmatch "zh_CN|_en\.qm$" } |
        Remove-Item -Force -ErrorAction SilentlyContinue
}

$bad = Get-ChildItem $appDir.FullName -Recurse -File | Where-Object { $_.Name -match "WebEngine" }
if ($bad) { throw "WebEngine artifacts leaked into dist." }

Write-Host "== Assembling release ==" -ForegroundColor Cyan
$releaseRoot = Join-Path $PSScriptRoot "release"
 # Preserve older builds and portable data.
New-Item -ItemType Directory -Force $releaseRoot | Out-Null
$releaseDir = Join-Path $releaseRoot "StudyTrace-1.10.0-win64"
if (Test-Path $releaseDir) { throw "Release already exists. Choose a new version or archive it first." }
New-Item -ItemType Directory -Force $releaseDir | Out-Null
Copy-Item -Recurse -Force (Join-Path $appDir.FullName "*") $releaseDir
Copy-Item -Force (Join-Path $PSScriptRoot "README.md"), (Join-Path $PSScriptRoot "PRIVACY.md") $releaseDir
$zip = Join-Path $releaseRoot "StudyTrace-1.10.0-win64.zip"
if (-not $SkipZip) {
    if (Test-Path $zip) { Remove-Item -Force $zip }
    Compress-Archive -Path $releaseDir -DestinationPath $zip -CompressionLevel Optimal
}

$totalMb = [math]::Round(((Get-ChildItem $releaseDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
Write-Host ""
Write-Host "Built: $($exe.FullName)" -ForegroundColor Green
Write-Host "Release folder: $releaseDir ($totalMb MB)"
if (-not $SkipZip) {
    $zipMb = [math]::Round(((Get-Item $zip).Length / 1MB), 1)
    Write-Host "Zip: $zip ($zipMb MB)"
}
