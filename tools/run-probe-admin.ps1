# Lance le relevé EC en lecture seule (dump + monitor) depuis une session élevée.
# Usage : Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File tools\run-probe-admin.ps1 [-Duration 240]'
param([int]$Duration = 240, [double]$Interval = 2)
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$out = Join-Path $logDir "dump_$ts.txt"
"=== ventilo probe dump $ts ===" | Out-File $out -Encoding utf8
python -m ventilo.probe dump 2>&1 | Tee-Object -FilePath $out -Append
"" | Out-File $out -Append
"=== monitor ($Duration s, every $Interval s) ===" | Tee-Object -FilePath $out -Append
# monitor (0x62/0x66 en continu) est desactive : collision avec la lecture batterie de Windows (docs/REVERSE_ENGINEERING.md)
python -m ventilo.probe fanmon -i $Interval -d $Duration 2>&1 | Tee-Object -FilePath (Join-Path $logDir "fanmon_$ts.txt")
"=== done ===" | Out-File $out -Append
Write-Host "Terminé. Fichiers dans $logDir"
Start-Sleep -Seconds 3
