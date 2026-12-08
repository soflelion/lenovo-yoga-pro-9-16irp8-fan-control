"""Low-level wrapper around the signed PawnIO ``LpcIO`` module.

``LpcIO`` is a Microsoft-signed module (shipped in PawnIO.Modules 0.2.12) that
exposes raw and indexed 8-bit port I/O on a Super-I/O / EC "debug" index/data
port pair. We use it to reach the ITE EC's indirect-memory interface on ports
0x4E/0x4F in order to READ the fan tachometers, which this firmware exposes
nowhere else (no WMI, no ACPI method; see docs/REVERSE_ENGINEERING.md).

IOCTL interface of LpcIO 0.2.12 (verified against the module source):

    ioctl_select_slot  in[0]=slot (0 => 0x2E/0x2F, 1 => 0x4E/0x4F)   out: -
    ioctl_pio_inb      in[0]=port                                    out[0]=byte
    ioctl_pio_outb     in[0]=port, in[1]=value                       out: -
    ioctl_superio_inb  in[0]=reg                                     out[0]=byte
    ioctl_superio_inw  in[0]=reg  (=> (inb(reg)<<8)|inb(reg+1))       out[0]=word
    ioctl_superio_outb in[0]=reg, in[1]=value                        out: -

Rules enforced by the module:
  * ``select_slot`` must be called first; before it, every I/O ioctl returns
    STATUS_DEVICE_NOT_READY. After ``select_slot(1)`` only 0x4E and 0x4F are
    permitted ports (plus the always-allowed ASUS 0x25C/0x25D).
  * The module takes NO lock itself. The caller must hold the system mutex
    ``Global\\Access_ISABUS.HTP.Method`` around any index/data sequence so it
    does not interleave with other Super-I/O consumers (LibreHardwareMonitor,
    vendor tools). Use the :meth:`locked` context manager.
  * The module does NOT send any Super-I/O "enter config" unlock knock; if the
    chip needs one it must be sent explicitly via :meth:`pio_outb`.

This wrapper writes ONLY address-pointer / config-index bytes required to READ.
No EC data value is ever written. There is no EC-write method here on purpose.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path

from .pawnio import PawnIOModule

SLOT_2E = 0
SLOT_4E = 1

PORT_INDEX_4E = 0x4E
PORT_DATA_4F = 0x4F

_MUTEX_NAME = "Global\\Access_ISABUS.HTP.Method"

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.ReleaseMutex.restype = wintypes.BOOL
_k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]

_WAIT_OBJECT_0 = 0
_WAIT_ABANDONED = 0x80


class LpcIoError(OSError):
    pass


class _MutexGuard:
    def __init__(self, handle: wintypes.HANDLE, timeout_ms: int) -> None:
        self._h = handle
        self._ms = timeout_ms
        self._held = False

    def __enter__(self) -> "_MutexGuard":
        r = _k32.WaitForSingleObject(self._h, self._ms)
        if r not in (_WAIT_OBJECT_0, _WAIT_ABANDONED):
            raise LpcIoError(f"could not acquire {_MUTEX_NAME} (wait=0x{r:X})")
        self._held = True
        return self

    def __exit__(self, *exc) -> None:
        if self._held:
            _k32.ReleaseMutex(self._h)
            self._held = False


class LpcIO:
    """Indexed 8-bit I/O on a Super-I/O / EC debug port pair via signed LpcIO."""

    def __init__(self, module_path: Path | str, slot: int = SLOT_4E,
                 mutex_timeout_ms: int = 500) -> None:
        self.mod = PawnIOModule(module_path)
        self._mutex = _k32.CreateMutexW(None, False, _MUTEX_NAME)
        if not self._mutex:
            raise LpcIoError("CreateMutexW(Access_ISABUS.HTP.Method) failed")
        self._timeout = mutex_timeout_ms
        self.slot = slot
        # Select the port pair once; the driver keeps this per handle.
        self.mod.execute("ioctl_select_slot", [slot], 0)

    # -- transaction lock ---------------------------------------------------
    def locked(self) -> _MutexGuard:
        """Context manager holding Global\\Access_ISABUS.HTP.Method.

        Wrap every index-then-data sequence in this so it cannot interleave
        with another Super-I/O consumer.
        """
        return _MutexGuard(self._mutex, self._timeout)

    # -- raw primitives (caller must already hold .locked()) ----------------
    def pio_inb(self, port: int) -> int:
        return self.mod.execute("ioctl_pio_inb", [port & 0xFFFF], 1)[0] & 0xFF

    def pio_outb(self, port: int, value: int) -> None:
        self.mod.execute("ioctl_pio_outb", [port & 0xFFFF, value & 0xFF], 0)

    def superio_inb(self, reg: int) -> int:
        return self.mod.execute("ioctl_superio_inb", [reg & 0xFF], 1)[0] & 0xFF

    def superio_inw(self, reg: int) -> int:
        return self.mod.execute("ioctl_superio_inw", [reg & 0xFF], 1)[0] & 0xFFFF

    def superio_outb(self, reg: int, value: int) -> None:
        self.mod.execute("ioctl_superio_outb", [reg & 0xFF, value & 0xFF], 0)

    def close(self) -> None:
        self.mod.close()
        if self._mutex:
            _k32.CloseHandle(self._mutex)
            self._mutex = wintypes.HANDLE()

    def __enter__(self) -> "LpcIO":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
