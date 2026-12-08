"""Read-only access to the standard ACPI Embedded Controller (ports 0x62/0x66).

Uses the official signed PawnIO module ``LpcACPIEC`` which only allows byte
I/O on ports 0x62 and 0x66. The ACPI EC read protocol (command 0x80) is
implemented here in user mode, the same way LibreHardwareMonitor does it,
under the system-wide ``Global\\Access_EC`` mutex shared by hardware
monitoring tools.

This module deliberately exposes NO write path (command 0x81 / register
writes). The only bytes ever sent to the EC are the read command and the
register index, which is exactly what any ACPI EC read requires.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from pathlib import Path

from .pawnio import PawnIOModule

PORT_DATA = 0x62
PORT_CMD = 0x66
CMD_READ = 0x80

STATUS_OBF = 0x01  # output buffer full
STATUS_IBF = 0x02  # input buffer full

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.ReleaseMutex.restype = wintypes.BOOL
_k32.ReleaseMutex.argtypes = [wintypes.HANDLE]

WAIT_OBJECT_0 = 0
WAIT_ABANDONED = 0x80


class EcTimeout(TimeoutError):
    pass


class AcpiEcReader:
    """Read-only ACPI EC client (register space 0x00..0xFF)."""

    def __init__(self, module_path: Path | str, timeout_ms: int = 100) -> None:
        self.mod = PawnIOModule(module_path)
        self.timeout = timeout_ms / 1000.0
        self._mutex = _k32.CreateMutexW(None, False, "Global\\Access_EC")
        if not self._mutex:
            # Fall back to the session-local name used by some tools.
            self._mutex = _k32.CreateMutexW(None, False, "Access_EC")

    # -- raw port helpers -------------------------------------------------
    def _inb(self, port: int) -> int:
        return self.mod.execute("ioctl_pio_read", [port], 1)[0] & 0xFF

    def _outb(self, port: int, value: int) -> None:
        if port not in (PORT_DATA, PORT_CMD):
            raise ValueError("port not allowed")
        self.mod.execute("ioctl_pio_write", [port, value & 0xFF], 0)

    def _wait(self, mask: int, want_set: bool, what: str) -> None:
        # Busy-poll on purpose: each status read already costs ~100 us through
        # the driver, and the OBF window is very short on this machine (the OS
        # EC driver drains the data byte within ~1 ms). Any sleep() here, whose
        # granularity on Windows is >= 1 ms, makes the byte disappear before we
        # see OBF (observed with `probe ecdiag`).
        deadline = time.perf_counter() + self.timeout
        while True:
            st = self._inb(PORT_CMD)
            if bool(st & mask) == want_set:
                return
            if time.perf_counter() > deadline:
                raise EcTimeout(f"EC timeout waiting {what} (status=0x{st:02X})")

    # -- mutex --------------------------------------------------------------
    def _lock(self, ms: int = 200) -> bool:
        r = _k32.WaitForSingleObject(self._mutex, ms)
        return r in (WAIT_OBJECT_0, WAIT_ABANDONED)

    def _unlock(self) -> None:
        _k32.ReleaseMutex(self._mutex)

    # -- public -------------------------------------------------------------
    def read_byte(self, reg: int, retries: int = 3) -> int:
        last: Exception | None = None
        for _ in range(retries):
            try:
                return self._read_byte_once(reg)
            except EcTimeout as e:
                last = e
        assert last is not None
        raise last

    def _read_byte_once(self, reg: int) -> int:
        if not 0 <= reg <= 0xFF:
            raise ValueError("EC register must be 0x00..0xFF")
        if not self._lock():
            raise EcTimeout("could not acquire Access_EC mutex")
        try:
            self._wait(STATUS_IBF, False, "IBF clear before command")
            # Drain a stale output byte if the previous transaction was aborted.
            if self._inb(PORT_CMD) & STATUS_OBF:
                self._inb(PORT_DATA)
            self._outb(PORT_CMD, CMD_READ)
            self._wait(STATUS_IBF, False, "IBF clear after command")
            self._outb(PORT_DATA, reg)
            self._wait(STATUS_OBF, True, f"OBF for reg 0x{reg:02X}")
            return self._inb(PORT_DATA)
        finally:
            self._unlock()

    def dump(self, start: int = 0, end: int = 0x100) -> bytes:
        return bytes(self.read_byte(r) for r in range(start, end))

    # -- diagnostics -----------------------------------------------------------
    def status_histogram(self, samples: int = 400) -> dict[int, int]:
        """Sample the status port without sending anything."""
        hist: dict[int, int] = {}
        for _ in range(samples):
            st = self._inb(PORT_CMD)
            hist[st] = hist.get(st, 0) + 1
        return hist

    def traced_read(self, reg: int, window_s: float = 0.05) -> dict:
        """One read transaction with every status sample recorded (no sleeps).

        Returns the status trace, the data byte read at the end regardless of
        OBF, and whether OBF was ever observed. Used to understand why OBF is
        not seen (e.g. the OS EC driver draining the output buffer first).
        """
        trace: list[tuple[float, int]] = []
        if not self._lock():
            raise EcTimeout("could not acquire Access_EC mutex")
        try:
            t0 = time.perf_counter()
            st0 = self._inb(PORT_CMD)
            trace.append((0.0, st0))
            if st0 & STATUS_OBF:
                self._inb(PORT_DATA)
            self._outb(PORT_CMD, CMD_READ)
            # phase 1: watch IBF clear
            while time.perf_counter() - t0 < window_s:
                st = self._inb(PORT_CMD)
                trace.append((time.perf_counter() - t0, st))
                if not st & STATUS_IBF:
                    break
            self._outb(PORT_DATA, reg)
            t1 = time.perf_counter()
            seen_obf = False
            while time.perf_counter() - t1 < window_s:
                st = self._inb(PORT_CMD)
                trace.append((time.perf_counter() - t0, st))
                if st & STATUS_OBF:
                    seen_obf = True
                    break
            data = self._inb(PORT_DATA)
            st_after = self._inb(PORT_CMD)
            return {
                "reg": reg,
                "seen_obf": seen_obf,
                "data": data,
                "status_after": st_after,
                "samples": len(trace),
                "trace": trace,
            }
        finally:
            self._unlock()

    def close(self) -> None:
        self.mod.close()
