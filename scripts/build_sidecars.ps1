# Build standalone Python sidecar directories (--onedir) with PyInstaller for instant (<0.5s) startup
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
$distOut = Join-Path $repoRoot "desktop\sidecars"

if (Test-Path $distOut) {
    Remove-Item -Recurse -Force $distOut
}
New-Item -ItemType Directory -Force -Path $distOut | Out-Null

Push-Location (Join-Path $repoRoot "backend")
try {
    & $venvPython -m PyInstaller --noconfirm --onedir --name "examnet-teacher-service" `
        --distpath $distOut `
        --paths "." `
        examnet_teacher\api\app.py

    & $venvPython -m PyInstaller --noconfirm --onedir --name "examnet-student-agent" `
        --distpath $distOut `
        --paths "." `
        examnet_student\api\app.py
}
finally {
    Pop-Location
}

Write-Host "Instant --onedir sidecars built in $distOut"
