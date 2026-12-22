# Build standalone teacher-caption-server.exe sidecar using PyInstaller
# and stage it into Desktop/src-tauri/resources/ for `npm run tauri build`.
#
# Run from the project root with your Python environment activated:
#   conda activate sr-project
#   pip install pyinstaller
#   .\backend\build_sidecar.ps1
#   cd Desktop; npm run tauri build

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    pyinstaller `
        --noconfirm `
        --clean `
        --onefile `
        --name teacher-caption-server `
        --distpath backend/dist `
        --workpath backend/build `
        --specpath backend/build `
        --collect-all faster_whisper `
        --collect-all ctranslate2 `
        --collect-all tokenizers `
        --hidden-import uvicorn.logging `
        --hidden-import uvicorn.loops.auto `
        --hidden-import uvicorn.protocols.http.auto `
        --hidden-import uvicorn.protocols.websockets.auto `
        --hidden-import uvicorn.lifespan.on `
        backend/run_server.py

    $OutputExe = Join-Path $Root "backend\dist\teacher-caption-server.exe"
    $ResourcesDir = Join-Path $Root "Desktop\src-tauri\resources"
    New-Item -ItemType Directory -Force -Path $ResourcesDir | Out-Null
    Copy-Item -Path $OutputExe -Destination (Join-Path $ResourcesDir "teacher-caption-server.exe") -Force

    Write-Host ""
    Write-Host "Sidecar staged at: $ResourcesDir\teacher-caption-server.exe" -ForegroundColor Green
    Write-Host "Now run 'cd Desktop; npm run tauri build' to create the Windows installer."
}
finally {
    Pop-Location
}
