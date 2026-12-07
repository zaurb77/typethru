# Build typethru Windows executables (with the app icons baked in).
#
# Icons (in icons\, made from icons\ico-*.png by tools\make_icon.py):
#     icons\typethru-gui.ico  -> typethru-gui.exe and its window
#     icons\typethru-cli.ico  -> typethru.exe
#
# Usage (from the repo folder):
#     powershell -ExecutionPolicy Bypass -File build.ps1
#
# Produces:
#     dist\typethru-gui.exe   (GUI)
#     dist\typethru.exe       (command line)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "Installing dependencies..." -ForegroundColor Cyan
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller

Write-Host "Cleaning previous build..." -ForegroundColor Cyan
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
Remove-Item -Force *.spec -ErrorAction SilentlyContinue

Write-Host "Building GUI..." -ForegroundColor Cyan
pyinstaller --onefile --windowed --noconfirm `
    --name typethru-gui `
    --icon icons\typethru-gui.ico `
    --add-data "icons\typethru-gui.ico;icons" `
    --add-data "icons\typethru-gui.png;icons" `
    typethru_gui.py

Write-Host "Building CLI..." -ForegroundColor Cyan
pyinstaller --onefile --noconfirm `
    --name typethru `
    --icon icons\typethru-cli.ico `
    typethru.py

Write-Host "`nDone:" -ForegroundColor Green
Write-Host "  dist\typethru-gui.exe"
Write-Host "  dist\typethru.exe"
