# Lenovo Yoga Pro 9 16IRP8 (83BY) fan control — Ventilo

**Lenovo Yoga Pro 9 16IRP8** · also sold as **Yoga Pro 9i Gen 8 (16")** · machine type **83BY** · Intel Core i9-13905H / i7-13705H · RTX 4050/4060/4070 · BIOS KVCN44WW · Windows 10/11

Lenovo gives no way to control the fans of the **Yoga Pro 9 16IRP8** (machine type **83BY**):
no WMI fan methods, a broken Intel DPTF fan participant, nothing in Vantage. FanControl,
HWiNFO and NoteBook FanControl do not even see the fans. **Ventilo** reads and drives both fans
directly through the embedded controller, from a small window or a keyboard shortcut.

- Live CPU/GPU temperatures and RPM of both fans.
- Modes: **Auto** (firmware), **Boosted curve** (fans ramp up from 50 °C), **Maximum** (~6 500 RPM),
  **Fixed speed** (30-100 %).
- Designed to fail safe: it can only make the fans spin **faster** than the firmware would, never
  slower, and when it stops (or crashes) the firmware takes back control within seconds.

> **Use at your own risk.** Ventilo writes two registers of the embedded controller. They were
> identified and tested on a Yoga Pro 9 16IRP8 (83BY), BIOS KVCN44WW. On any other model the same
> addresses may control something else, so ventilo **refuses to write** unless it detects an 83BY
> with the expected EC (ITE 0x5507) and PWM period. No warranty.

## Requirements

- Windows 10/11 x64, administrator rights (one UAC prompt to start the driver).
- [PawnIO](https://pawnio.eu) installed (Microsoft-signed driver; FanControl installs it too).
- Python 3.10+ from [python.org](https://www.python.org/) (includes tkinter).
  Optional, for the GPU temperature: `pip install nvidia-ml-py`.

## Install

```powershell
git clone https://github.com/soflelion/lenovo-yoga-pro-9-16irp8-fan-control.git ventilo
cd ventilo
powershell -ExecutionPolicy Bypass -File tools\fetch-modules.ps1     # official signed PawnIO modules, hash-checked
powershell -ExecutionPolicy Bypass -File tools\create-shortcuts.ps1  # desktop shortcuts
```

## Use

- **Ventilo** shortcut (**Ctrl+Alt+F**): the window (interface in French). Buttons Auto / Boosted curve / Maximum,
  a fixed-speed slider, live temperatures and RPM, and "Stop the driver".
- **Ctrl+Alt+V**: cycles Auto → Boosted curve → Maximum, with a 2-second notification.
- The first time you leave Auto after Windows starts, a UAC prompt launches the driver; after that,
  mode changes need no prompt while it runs.

Command line (from `src\`):

```powershell
python -m ventilo.fancontrol set curve      # or auto | max | fixed 70
python -m ventilo.fancontrol set curve 40 70  # boosted curve from 40 C, progression 70 (0 slow - 100 fast)
python -m ventilo.fancontrol status
python -m ventilo.fancontrol stop           # back to firmware control
python -m ventilo.probe fans                # (admin) read both fan speeds once
python -m ventilo.probe mode                # current Fn+Q thermal mode (no admin)
```

The boosted curve is editable in `%LOCALAPPDATA%\ventilo\fancontrol.json`
(`"curve": [[temperature °C, percent], ...]`, linear interpolation).

Optional: `tools\install-fancontrol.ps1` (run once, elevated) registers a scheduled task with
highest privileges so the driver starts at logon and never needs a UAC prompt. This lowers a
security barrier of your system; it is not required.

## How it works

Fan duty registers of the ITE embedded controller are reached through the ITE "I2EC" interface
(Super-I/O ports 0x4E/0x4F) with the official signed PawnIO **LpcIO** module. The firmware keeps
regulating the fans and walks any written duty back toward its own target at about 5 units per
second, so the driver rewrites the desired duty every 0.3 s, only when it is higher than the
firmware's. Full details, register map and pitfalls: [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md).

Safety measures in the code: write whitelist limited to the two duty registers, hardware check
(model 83BY, EC chip 0x5507, PWM period) before any write, hard cap at the PWM period (a higher
duty would stop the fans), watchdog that hands control back to the firmware if a fan stays
abnormally slow, no temperature reading → no write.

## Documentation

| Document | Content |
|---|---|
| [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md) | English summary: why Lenovo exposes nothing, I2EC access, full register map, firmware fan-control behaviour, pitfalls, registers never to write, thermal modes via `EnergyDrv`. |
| [docs/lab-notebook-fr.md](docs/lab-notebook-fr.md) | Complete French lab notebook, chronological: ACPI/DSDT analysis, WMI survey, PawnIO, first reads, register mapping under load, write tests, driver design, mistakes and corrections. |
| [docs/shutdown-investigation-fr.md](docs/shutdown-investigation-fr.md) | French investigation of the sudden power-offs seen on this model (see below). |
| [docs/data/](docs/data/) | Raw measurements: fan logs under load, EC memory snapshots, write-test timeline, PWM block dump. |

## Sudden shutdowns on the Yoga Pro 9 16IRP8?

Ventilo was born from a 16IRP8 that powered off instantly under load (Windows logs
*Kernel-Power 41* with `BugcheckCode = 0`, no minidump, no blue screen). The full investigation is in
[docs/shutdown-investigation-fr.md](docs/shutdown-investigation-fr.md) (French). In short, on that machine:

- the BIOS (already the latest, KVCN44WW) and Intel's Raptor Lake degradation (desktop parts only)
  were ruled out;
- cut-offs happened on AC **and** on battery, and **plugging the charger in powered the laptop off
  about one time in five**, at any battery level. This points to the motherboard power stage
  (DC-in, charger IC, input/VRM capacitors) rather than the CPU; a twin 14IRP8 was documented with
  failed tantalum capacitors in that area;
- the CPU sitting at "100 °C" is not proof of a thermal trip: the digital sensor cannot report more
  than Tjmax, and this chassis reaches 100 °C under turbo even when new;
- what helped: capping CPU power (35-45 W, turbo limited) and stronger cooling. Ventilo provides the
  latter; it does not fix a hardware fault.

The article explains how to check this on your own machine from the Windows event log.

## Other models

The Yoga Pro 9 14IRP8 (83BU), Slim Pro 9 16IRP8 (83C0) and similar Gen 8 machines may share the
same EC firmware, but this is **not verified**. `src/ventilo/fanmap.py` (read-only mapping under
load) and `src/ventilo/fantest.py` (minimal write test with restore) are the tools used to find the
registers. Setting `VENTILO_ALLOW_UNSUPPORTED=1` bypasses the hardware check at your own risk.
Reports and pull requests are welcome.

## Credits

[PawnIO](https://pawnio.eu) and [PawnIO.Modules](https://github.com/namazso/PawnIO.Modules)
(namazso, LGPL-2.1) for the signed kernel access;
[LenovoLegionLinux](https://github.com/johnfanv2/LenovoLegionLinux) and
[FanControl.IdeaPad5Pro16ACH6](https://github.com/GeniusJunP/FanControl.IdeaPad5Pro16ACH6) for the
I2EC protocol; chromium-EC and Zephyr for the ITE PWM register layout.

## Français

Ventilo permet de piloter les deux ventilateurs du **Lenovo Yoga Pro 9 16IRP8 (83BY)**, que Lenovo
n'expose nulle part. Petite fenêtre (Ctrl+Alt+F) ou raccourci (Ctrl+Alt+V) : Auto, Courbe renforcée
(début réglable de 40 à 70 °C, progression lente à rapide, plein régime garanti dès 92 °C et
immédiat dès 93 °C ; lissée pour ne pas pomper, réactivité calme / normale / réactive ; second
ventilateur décalé de 4 % contre le battement), Maximum, vitesse fixe, avec
températures et régimes en direct, graphique de la courbe et alerte de bridage thermique
(PROCHOT). Un journal d'une ligne par seconde (`%LOCALAPPDATA%\ventilo\journal.csv`, 2 Mo au
plus, écrit sur disque à chaque ligne pour survivre à une coupure) et `pics.csv`, un résumé de
chaque épisode au-dessus de 90 °C. Il ne peut qu'accélérer les
ventilateurs et rend la main au firmware s'il s'arrête. Il refuse d'écrire sur tout autre modèle.
Installation : voir « Install » ci-dessus (PawnIO + Python, puis les deux scripts). À vos risques.

## License

MIT for ventilo's code. The PawnIO modules downloaded by `tools/fetch-modules.ps1` are LGPL-2.1.
