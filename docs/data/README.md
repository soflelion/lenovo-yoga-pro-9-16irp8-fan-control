# Raw measurements (Yoga Pro 9 16IRP8, 83BY, BIOS KVCN44WW, EC ITE 0x5507)

All captured on 2026-12-08 on one machine. Temperatures in °C, speeds in RPM.

| File | What it is |
|---|---|
| `fanmon_light-load_eco.csv` | `probe fanmon`, 2 s period, light all-core CPU load in Battery-saving (eco) mode: firmware steps the fans from ~2 120/2 250 to ~2 232/2 555 RPM once the CPU stays above ~50 °C, and keeps them there after the load ends (hysteresis). |
| `fanmon_eco-vs-performance-mode.csv` + `_events.txt` | Same load, 120 s in eco mode then 120 s in Performance mode with Windows turbo disabled: fan 1 ~2 260 → ~2 770 RPM at equal CPU temperature. |
| `fanmap_ec-ram-under-load.json` | `python -m ventilo.fanmap`: four full read-only snapshots (EC RAM 0x0000-0x0FFF, PWM block 0x1800-0x183F, shared RAM 0xC400-0xC5FF), two per fan-speed state, plus the bytes that track fan speed (`candidates`). |
| `fantest_duty-write-timeline.json` | `python -m ventilo.fantest`: one write to each duty register (0x1804 +60, 0x1808 +60) and to the firmware target 0xC5A2, sampled every ~0.25 s: shows which register drives which fan and how the firmware walks the duty back (~5 units/s). |
| `pwm-block_0x1800-0x184F.txt` | PWM block including CTR1 = 0x9F at 0x1841 (the period of both fan channels). |
