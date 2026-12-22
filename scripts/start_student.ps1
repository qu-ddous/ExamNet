$ErrorActionPreference = "SilentlyContinue"
Remove-Item Env:ELECTRON_RUN_AS_NODE
# Free port 18422 if a previous sidecar is still lingering
Get-NetTCPConnection -LocalPort 18422 -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
}
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$desktopDir = Join-Path $repoRoot "desktop"
Set-Location $desktopDir
& ".\node_modules\electron\dist\electron.exe" . --role=student
