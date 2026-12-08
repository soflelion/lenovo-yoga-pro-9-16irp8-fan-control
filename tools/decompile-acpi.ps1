# Décompile les tables ACPI (DSDT + SSDT) extraites du registre de cette machine.
# Utilise iasl (ACPICA 20260408, SHA256 vérifié contre la page Intel :
# 121F5E4F30B1DF63D09052294E4A605D4DEE2DFB9599FA24AF4AC6015DF02B70).
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$zip  = Join-Path $PSScriptRoot 'iasl-win-20260408.zip'
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
if ($hash -ne '121F5E4F30B1DF63D09052294E4A605D4DEE2DFB9599FA24AF4AC6015DF02B70') { throw "Hash iasl inattendu: $hash" }
Expand-Archive $zip -DestinationPath (Join-Path $PSScriptRoot 'iasl') -Force
$iasl = (Get-ChildItem (Join-Path $PSScriptRoot 'iasl') -Recurse -Filter iasl.exe | Select-Object -First 1).FullName
$amlDir = Join-Path $root 'acpi\aml'
Set-Location $amlDir
$all = Get-ChildItem *.aml
foreach ($f in $all) {
    $others = ($all | Where-Object Name -ne $f.Name | ForEach-Object { $_.Name }) -join ','
    Write-Host "== $($f.Name)"
    & $iasl -e $others -d $f.Name 2>&1 | Select-String -Pattern 'Error|Warning|Disassembly completed' | Select-Object -First 3
}
Get-ChildItem *.dsl | Select-Object Name, Length | Format-Table -AutoSize
