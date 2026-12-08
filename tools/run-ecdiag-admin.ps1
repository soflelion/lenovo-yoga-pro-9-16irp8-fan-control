# Diagnostic du handshake EC (lecture seule) depuis une session élevée.
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location (Join-Path $root 'src')
$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = Join-Path $root "logs\ecdiag_$ts.txt"
$env:PYTHONIOENCODING = 'utf-8'
python -m ventilo.probe ecdiag 2>&1 | Out-String -Width 400 | Set-Content -Path $out -Encoding utf8
Get-Content $out
Start-Sleep -Seconds 2
