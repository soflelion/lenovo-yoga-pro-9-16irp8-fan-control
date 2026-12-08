# Lit les tachymetres ventilateur via I2EC (module signe LpcIO), en LECTURE SEULE.
# A lancer depuis une session ELEVEE :
#   Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File tools\run-fans-admin.ps1'
# La sortie est journalisee dans logs\fans_<horodatage>.txt (relu ensuite par Claude).
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$out = Join-Path $logDir "fans_$ts.txt"
"=== ventilo fans $ts ===" | Tee-Object -FilePath $out
python -m ventilo.probe fans 2>&1 | Tee-Object -FilePath $out -Append
"=== fin ===" | Tee-Object -FilePath $out -Append
Write-Host ""
Write-Host "Resultat enregistre dans : $out"
Start-Sleep -Seconds 4
