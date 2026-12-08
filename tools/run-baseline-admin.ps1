# Baseline LECTURE SEULE de l'EC (mode thermique, temperatures, tachs, zone ventilateur).
# A lancer en session ELEVEE :
#   Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File tools\run-baseline-admin.ps1'
# Tout est journalise dans logs\baseline_<horodatage>.txt (relu ensuite par Claude).
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$out = Join-Path $logDir "baseline_$ts.txt"
"=== BASELINE $ts ===" | Tee-Object -FilePath $out
"--- EC ACPI 0x00-0xFF (LpcACPIEC) : mode ITSC 0x4D, temperatures ---" | Tee-Object -FilePath $out -Append
python -m ventilo.probe dump 2>&1 | Tee-Object -FilePath $out -Append
"--- tachymetres (I2EC) ---" | Tee-Object -FilePath $out -Append
python -m ventilo.probe fans 2>&1 | Tee-Object -FilePath $out -Append
"--- ecscan 0xC400..0xC600 (I2EC, zone ventilateur) ---" | Tee-Object -FilePath $out -Append
python -m ventilo.probe ecscan --start C400 --end C600 2>&1 | Tee-Object -FilePath $out -Append
"=== fin ===" | Tee-Object -FilePath $out -Append
Write-Host "Baseline dans $out"
Start-Sleep -Seconds 3
