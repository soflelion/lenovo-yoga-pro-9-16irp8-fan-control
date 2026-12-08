# Scan de la zone EC ventilateur dans chaque mode thermique (intelligent/perf/eco),
# AU REPOS, reversible (restaure le mode initial a la fin). Isole la table de consigne.
# A lancer en session ELEVEE (le scan EC via PawnIO exige l'admin ; le changement de
# mode via EnergyDrv, lui, ne l'exige pas) :
#   Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File tools\run-modescan-admin.ps1'
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$out = Join-Path $logDir "modescan_run_$ts.txt"
"=== modescan $ts (au repos, reversible) ===" | Tee-Object -FilePath $out
python -m ventilo.probe modescan 2>&1 | Tee-Object -FilePath $out -Append
"=== fin ===" | Tee-Object -FilePath $out -Append
Write-Host "modescan dans $out"
Start-Sleep -Seconds 3
