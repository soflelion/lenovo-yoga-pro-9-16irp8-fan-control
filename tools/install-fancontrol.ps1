# Installe le pilote de ventilateurs comme tache planifiee "privileges les plus eleves".
# A lancer UNE fois en session elevee :
#   Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File tools\install-fancontrol.ps1'
# Ensuite : demarrage automatique a l'ouverture de session (en mode Automatique = aucune ecriture),
# et lancement sans UAC par "schtasks /run /tn VentiloFanControl" (utilise par Ctrl+Alt+V).
# Desinstaller : Unregister-ScheduledTask -TaskName VentiloFanControl -Confirm:$false
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$src  = Join-Path $root 'src'
$pyw  = Join-Path (Split-Path (Get-Command python).Source) 'pythonw.exe'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action    = New-ScheduledTaskAction -Execute $pyw -Argument '-m ventilo.fancontrol daemon' -WorkingDirectory $src
$trigger   = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
             -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'VentiloFanControl' -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Description 'Pilote ventilateurs Yoga Pro 9 (ventilo)' -Force | Out-Null
Start-ScheduledTask -TaskName 'VentiloFanControl'
Start-Sleep -Seconds 3
$t = Get-ScheduledTask -TaskName 'VentiloFanControl'
"Tache installee pour $user : etat = $($t.State)" | Tee-Object -FilePath (Join-Path $root 'logs\install-fancontrol.txt')
Start-Sleep -Seconds 3
