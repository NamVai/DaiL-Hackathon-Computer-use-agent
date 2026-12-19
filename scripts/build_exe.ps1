# Build dist/PhantomAgent.exe in a dedicated .venv-launcher using PyInstaller.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "==> Creating .venv-launcher"
python -m venv .venv-launcher
$VenvPy = Join-Path $Root ".venv-launcher\Scripts\python.exe"

Write-Host "==> Installing PyInstaller"
& $VenvPy -m pip install --quiet --upgrade pip
& $VenvPy -m pip install --quiet pyinstaller

Write-Host "==> Building PhantomAgent.exe (onefile, no console)"
& $VenvPy -m PyInstaller --onefile --noconsole --name PhantomAgent launcher\phantom_launcher.py

$Exe = Join-Path $Root "dist\PhantomAgent.exe"
if (Test-Path $Exe) {
    Write-Host "PASS: $Exe"
} else {
    Write-Host "FAIL: exe not produced"
    exit 1
}
