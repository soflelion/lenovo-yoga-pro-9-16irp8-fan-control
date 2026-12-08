# Creates desktop shortcuts for ventilo (no admin rights needed):
#   "Ventilo"                         -> fan control window      (Ctrl+Alt+F)
#   "Ventilo - cycle fan mode"        -> Auto / Boosted / Max     (Ctrl+Alt+V)
#   "Ventilo - stop driver"           -> back to firmware control
# Run from the repository root: powershell -ExecutionPolicy Bypass -File tools\create-shortcuts.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$src  = Join-Path $root 'src'
$pyw  = Join-Path (Split-Path (Get-Command python).Source) 'pythonw.exe'
if (-not (Test-Path $pyw)) { throw "pythonw.exe not found next to python.exe" }
$desktop = [Environment]::GetFolderPath('Desktop')
$ws = New-Object -ComObject WScript.Shell
$icon = "$env:SystemRoot\System32\imageres.dll,109"
$items = @(
  @{ Name = 'Ventilo';                  Args = '-m ventilo.gui';                         Key = 'CTRL+ALT+F' },
  @{ Name = 'Ventilo - cycle fan mode'; Args = '-m ventilo.fancontrol cycle --notify';   Key = 'CTRL+ALT+V' },
  @{ Name = 'Ventilo - stop driver';    Args = '-m ventilo.fancontrol stop --notify';    Key = '' }
)
foreach ($it in $items) {
  $s = $ws.CreateShortcut((Join-Path $desktop ($it.Name + '.lnk')))
  $s.TargetPath = $pyw; $s.Arguments = $it.Args; $s.WorkingDirectory = $src
  $s.IconLocation = $icon; if ($it.Key) { $s.Hotkey = $it.Key }
  $s.Save()
  Write-Host "Created: $($it.Name) $($it.Key)"
}
