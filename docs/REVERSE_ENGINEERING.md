# Reverse-engineering notes — Lenovo Yoga Pro 9 16IRP8 (83BY) fans

Findings behind ventilo, measured on a Yoga Pro 9 16IRP8 (machine type **83BY**), BIOS
**KVCN44WW**, Intel Core i9-13905H, RTX 4070 Laptop. Embedded controller: **ITE, chip ID 0x5507**.
Nothing here is guaranteed for any other model.

## 1. Lenovo exposes no fan interface on this model

- **WMI**: `LENOVO_FAN_METHOD`, `LENOVO_OTHER_METHOD` (feature IDs 0x04030001/2, full speed
  0x04020000) and the SmartFan methods 43/44/45 of `LENOVO_GAMEZONE_DATA` are **absent**. The
  GameZone object only implements method IDs 54, 55 (GetThermalMode, read-only), 63-66 (iGPU mode).
- **ACPI / Intel DPTF**: `TFN1._FST` references `\_SB.PC00.LPCB.H_EC.CFSP`, which is never defined in
  any table, so the DPTF fan participant can neither read nor set the fan. `_FSL` is equally broken.
- The DSDT declares the tachometers in the EC shared memory window but **no ACPI method reads them**:
  ```
  OperationRegion (EMOR, SystemMemory, 0xFE0B0000, 0x0700)
  Field (EMOR, ByteAcc, Lock, Preserve) { Offset (0x5A4), FANS, 16, FA2S, 16, FAN1, 8, FAN2, 8 }
  ```
- Linux `ideapad-laptop` / `lenovo-wmi-*` / LenovoLegionLinux have no write path for this model.

## 2. Access path: ITE I2EC through PawnIO

- Driver: [PawnIO](https://pawnio.eu) (Microsoft-signed) + the official signed module **LpcIO**
  (`ioctl_select_slot(1)` = ports 0x4E/0x4F). No WinRing0 (blocked by the Windows driver blocklist).
- ITE indirect "D2" interface: SIO register 0x2E = D2 pointer, 0x2F = D2 data;
  D2[0x11] = EC address high, D2[0x10] = address low, D2[0x12] = data. Read one EC byte:
  ```
  out(0x4E,0x2E) out(0x4F,0x11) out(0x4E,0x2F) out(0x4F, addr>>8)
  out(0x4E,0x2E) out(0x4F,0x10) out(0x4E,0x2F) out(0x4F, addr&0xFF)
  out(0x4E,0x2E) out(0x4F,0x12) out(0x4E,0x2F) value = in(0x4F)
  ```
  No Super-I/O unlock key is needed. Writing = same sequence, last step `out(0x4F, value)`.
- Serialise every sequence with the system mutex `Global\Access_ISABUS.HTP.Method`
  (shared with LibreHardwareMonitor / FanControl).
- Chip ID at EC 0x2000 (high) / 0x2001 (low) = **0x5507**.
- Physical shared window ↔ EC address: `EC = phys − 0xFE0A4000` (0xFE0B0000 ↔ 0xC000).

## 3. Register map (EC address space)

| Address | Meaning | Notes |
|---|---|---|
| 0xC5A4/0xC5A5 | fan 1 speed, RPM, 16-bit LE (DSDT `FANS`) | matches the hardware tach exactly |
| 0xC5A6/0xC5A7 | fan 2 speed, RPM, 16-bit LE (DSDT `FA2S`) | |
| 0xC5A2 / 0xC5A3 | firmware **target** speed fan 1 / fan 2, ×100 RPM | recomputed every cycle: writes are overwritten in < 0.5 s |
| 0xC5A1 | current step of the firmware fan curve | |
| 0xC5A0 | thermal mode (0 = Performance, 3 = Intelligent, 6 = Battery saving) | |
| **0x1808** (PWM DCR6) | **fan 1 duty** | written by ventilo |
| **0x1804** (PWM DCR2) | **fan 2 duty** | written by ventilo |
| 0x180C / 0x180D (PCSSGL/H) | prescaler select, 2 bits per channel = 0xDC / 0x55 | channels 2 and 6 → `01` → CTR1 |
| **0x1841** (CTR1) | **PWM period of both fan channels = 0x9F (159)** | **100 % duty = 159** |
| 0x181E/0x181F, 0x1820/0x1821 | hardware tachometers F1/F2 (period count) | RPM = 2 156 000 / count, valid for both |

Measured: firmware idle ≈ 28-31 % duty (≈ 2 800 RPM under light load); 66 % ≈ 4 900 RPM;
100 % (159) ≈ **6 450-6 550 RPM**.

## 4. How the firmware drives the fans

temperature → curve step (0xC5A1) → target RPM (0xC5A2/3) → closed-loop adjustment of the duty
(0x1804/0x1808). Observed when writing a duty directly:

- the new duty takes effect within ~1.5 s (49 → 109: fan 1 from 2 844 to 4 889 RPM);
- the firmware then walks it back toward its own target by about **5 units per second**
  (104 → 46 in ~12 s).

Consequences used by ventilo: holding a speed only requires rewriting the duty every ~0.3 s, and if
the program stops, the firmware smoothly takes control back within seconds (fail-safe).
The fan curve table itself was not found in EC RAM (0x0000-0x0FFF, 0xC400-0xC5FF); it most likely
lives in EC flash and cannot be edited.

### Pitfall: never write a duty above the period

Writing a duty greater than CTR1 (e.g. 255) drives the PWM output to **0 %**: the fans drop to their
minimum (~400-600 RPM). ventilo reads the period at start-up and hard-caps every write.

### Registers that must never be written

From ITE PWM block documentation in chromium-EC (`chip/it83xx`) and Zephyr: TSWCTLR 0x1848
(write-1-to-clear bits, no read-modify-write), ZTIER 0x1823 (clearing PCCE stops all PWM counters),
PCSGR 0x180F, PCFSR 0x180B, CTR/CTR1-3, pin-function registers GPCRA 0x1610-0x1617. Avoid reading
other SFR blocks (KBC 0x1300, PMC 0x1500, UART, eSPI...) — some have read side effects.
ventilo only ever writes 0x1804 and 0x1808, after verifying model, chip ID and period.

## 5. Thermal mode (Fn+Q) without admin rights

The Lenovo AcpiVpc driver exposes `\\.\EnergyDrv`; IOCTL **0x8310213C** (one DWORD in, one out)
makes the driver run the real ACPI `VPC0.DYTC` method, with all side effects (GNVS, NVIDIA NPCF
tables, DPTF notify). DYTC words: Intelligent 0x000FB001, Performance 0x0012B001,
Battery saving 0x0013B001, reset 0x1FF; read mode with 0x7 → `(ret >> 16) & 0xF`
(2 perf, 3 eco, 15 intelligent). Accessible from a normal user session.
Note: Performance mode also raises the power limits, not only the fan curve.

## 6. Warning: do not poll EC ports 0x62/0x66 continuously

The standard ACPI EC ports are shared with Windows' ACPI driver, which reads the battery through
them without any user-mode lock. Continuously polling them (even read-only) once corrupted a
battery status read: Windows received a false "critical battery" event with ~60 % charge left and
shut down. ventilo's fan control uses only the I2EC path (0x4E/0x4F); `probe monitor` (0x62/0x66
polling) is disabled by default.
