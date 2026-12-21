# Build standalone Python sidecar executables with PyInstaller for offline Electron bundling
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
$distOut = Join-Path $repoRoot "desktop\sidecars"

New-Item -ItemType Directory -Force -Path $distOut | Out-Null

Push-Location (Join-Path $repoRoot "backend")
try {
    & $venvPython -m PyInstaller --noconfirm --onefile --name "examnet-teacher-service" `
        --distpath $distOut `
        --paths "." `
        examnet_teacher\api\app.py

    & $venvPython -m PyInstaller --noconfirm --onefile --name "examnet-student-agent" `
        --distpath $distOut `
        --paths "." `
        examnet_student\api\app.py
}
finally {
    Pop-Location
}

Write-Host "Sidecars built in $distOut"
