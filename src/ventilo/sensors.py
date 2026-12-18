"""Read-only temperature sources that do not touch the EC.

- CPU package temperature: MSR IA32_PACKAGE_THERM_STATUS (0x1B1) and
  IA32_TEMPERATURE_TARGET (0x1A2) via the official signed PawnIO module
  ``IntelMSR`` (read-only MSRs only).
- GPU temperature: NVIDIA NVML (user mode, no driver needed).
"""

from __future__ import annotations

from pathlib import Path

from .pawnio import PawnIOModule

MSR_IA32_THERM_STATUS = 0x19C
MSR_IA32_TEMPERATURE_TARGET = 0x1A2
MSR_IA32_PACKAGE_THERM_STATUS = 0x1B1


class CpuTemp:
    def __init__(self, module_path: Path | str) -> None:
        self.mod = PawnIOModule(module_path)
        tgt = self.mod.execute("ioctl_read_msr", [MSR_IA32_TEMPERATURE_TARGET], 1)[0]
        self.tjmax = (tgt >> 16) & 0xFF or 100
        self.throttling = False

    def package_c(self) -> int:
        v = self.mod.execute("ioctl_read_msr", [MSR_IA32_PACKAGE_THERM_STATUS], 1)[0]
        # bit 0 : le processeur est en ce moment au seuil de bridage thermique (TCC / PROCHOT)
        self.throttling = bool(v & 1)
        return self.tjmax - ((v >> 16) & 0x7F)

    def close(self) -> None:
        self.mod.close()


class GpuTemp:
    def __init__(self) -> None:
        import pynvml  # nvidia-ml-py

        self._nv = pynvml
        self._nv.nvmlInit()
        self._h = self._nv.nvmlDeviceGetHandleByIndex(0)
        self.name = self._nv.nvmlDeviceGetName(self._h)

    def gpu_c(self) -> int | None:
        try:
            return int(self._nv.nvmlDeviceGetTemperature(self._h, 0))
        except Exception:
            return None  # dGPU asleep

    def close(self) -> None:
        try:
            self._nv.nvmlShutdown()
        except Exception:
            pass
