# Scan EC (zone ventilateur) SOUS CHARGE, en LECTURE SEULE, pour comparer au repos.
# Attend $Wait secondes (le temps que la charge CPU externe fasse monter les ventilos)
# puis scanne. A lancer en session ELEVEE, APRES avoir demarre la charge CPU.
param([int]$Wait = 50)
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$out = Join-Path $logDir "ecscan_load_$ts.txt"
"=== ecscan SOUS CHARGE $ts (attente $Wait s) ===" | Tee-Object -FilePath $out
Start-Sleep -Seconds $Wait
python -m ventilo.probe dump 2>&1 | Tee-Object -FilePath $out -Append
python -m ventilo.probe fans 2>&1 | Tee-Object -FilePath $out -Append
python -m ventilo.probe ecscan --start C400 --end C600 2>&1 | Tee-Object -FilePath $out -Append
"=== fin ===" | Tee-Object -FilePath $out -Append
Write-Host "Scan sous charge dans $out"
Start-Sleep -Seconds 2
