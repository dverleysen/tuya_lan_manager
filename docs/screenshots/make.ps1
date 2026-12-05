# Regenerates the README screenshots from demo.html (made-up data) with headless Edge.
# Usage: powershell -ExecutionPolicy Bypass -File docs\screenshots\make.ps1
$ErrorActionPreference = "Continue"
$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edge)) { $edge = "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe" }
$here = $PSScriptRoot
$out = Join-Path (Split-Path $here -Parent) "images"
New-Item -ItemType Directory -Force $out | Out-Null
$profile = Join-Path $env:TEMP "tlm-shots-profile"

# name, page with query string, width, height
$shots = @(
  @("panel",    "demo.html?view=overview", 1440, 1180),
  @("detail",   "demo.html?view=detail",   1440, 760),
  @("progress", "demo.html?view=progress", 1440, 520),
  @("help",     "demo.html?view=help",     1100, 1500),
  @("swtest",   "demo.html?view=swtest",   1100, 720),
  @("mobile",   "phone.html",               458, 1468)
)

foreach ($s in $shots) {
  $file = Join-Path $out ($s[0] + ".png")
  & $edge --headless=new --disable-gpu --hide-scrollbars --user-data-dir="$profile" `
    --allow-file-access-from-files --force-device-scale-factor=2 `
    --window-size="$($s[2]),$($s[3])" --virtual-time-budget=4000 `
    --screenshot="$file" "$(([System.Uri](Join-Path $here 'x')).AbsoluteUri -replace 'x$', $s[1])" 2>$null | Out-Null
  Write-Host "$($s[0]).png"
}
