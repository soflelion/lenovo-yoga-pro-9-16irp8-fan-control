# Downloads the official, Microsoft-signed PawnIO modules used by ventilo and verifies them.
# No admin rights needed. Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File tools\fetch-modules.ps1
# Modules come from https://github.com/namazso/PawnIO.Modules (LGPL-2.1), release 0.2.12.
$ErrorActionPreference = 'Stop'
$root    = Split-Path $PSScriptRoot -Parent
$modules = Join-Path $root 'modules'
$url     = 'https://github.com/namazso/PawnIO.Modules/releases/download/0.2.12/release_0_2_12.zip'
$zipHash = '09698897CE19B92F1043A2E322CFCF0B1FE823E0B576971B178A65244FB0AF9D'
$want = @{
  'LpcIO.bin'     = 'B3896A1CAB0D808FCA31FE2EBCAE045D59DAC690DA87B17C858BB8DA357EB45E'  # I2EC access (fans)
  'IntelMSR.bin'  = '30A5A302283DE1E080DFEE99E686ECA91D7E53E911095CB91A320FB961F1CE12'  # CPU temperature
  'LpcACPIEC.bin' = 'C38FD116E7AFF4D1FDB0A494E296BE0A6708E5A22FC72F14587442FB7F8F7906'  # probe dump only
}
New-Item -ItemType Directory -Force $modules | Out-Null
$tmp = Join-Path $env:TEMP 'pawnio_modules_0_2_12.zip'
Write-Host "Downloading $url"
Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
$h = (Get-FileHash $tmp -Algorithm SHA256).Hash
if ($h -ne $zipHash) { throw "Archive hash mismatch: $h" }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($tmp)
try {
  foreach ($name in @($want.Keys) + 'COPYING') {
    $entry = $zip.Entries | Where-Object { $_.Name -eq $name } | Select-Object -First 1
    if (-not $entry) { if ($name -eq 'COPYING') { continue } else { throw "$name not found in archive" } }
    $dest = Join-Path $modules $name
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
    if ($want.ContainsKey($name)) {
      $fh = (Get-FileHash $dest -Algorithm SHA256).Hash
      if ($fh -ne $want[$name]) { Remove-Item $dest; throw "$name hash mismatch: $fh" }
      Write-Host "OK  $name"
    }
  }
} finally { $zip.Dispose(); Remove-Item $tmp -ErrorAction SilentlyContinue }
Write-Host "Modules ready in $modules"
