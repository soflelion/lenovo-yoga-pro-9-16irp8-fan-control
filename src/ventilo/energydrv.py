r"""Voie propre pour lire/changer le mode thermique Fn+Q via le pilote Lenovo AcpiVpc.

Le device `\\.\EnergyDrv` (cree par AcpiVpc.sys, present sur le 83BY) relaie
l'IOCTL 0x8310213C vers la VRAIE methode ACPI `VPC0.DYTC`. Le pilote fait donc
tous les effets de bord corrects (drapeaux GNVS, tables NPCF du GPU NVIDIA,
Notify DPTF, ecriture ITSC + acquittement). C'est reversible et coherent avec
Vantage / l'OSD Fn+Q, contrairement a une ecriture brute d'ITSC. Admin requis.

Protocole (confirme par OpenLenovoSettings, LoQ_Control_Center, LenovoLegionToolkit,
ThinkBookToolkit ; concorde avec la DSDT et ideapad-laptop) :
  IOCTL 0x8310213C, METHOD_BUFFERED, 1 DWORD in (mot DYTC LE) / 1 DWORD out (retour).

Mots DYTC (83BY) :
  intelligent (auto) 0x000FB001 -> ITSC 0xBB
  perf               0x0012B001 -> ITSC 0xAA
  eco                0x0013B001 -> ITSC 0xCC
  reset -> auto      0x000001FF
Lecture du mode : cmd=7 -> (retour >> 16) & 0xF : 2=perf, 3=eco, 15=intelligent.

ATTENTION : le mode "perf" RELACHE aussi l'enveloppe de puissance (DPTF/NPCF),
il ne se limite pas a accelerer les ventilos. Pour "ventilos plus tot SANS plus
de watts", ce n'est pas suffisant seul (voir docs/REVERSE_ENGINEERING.md).
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

IOCTL_DYTC = 0x8310213C
_GENERIC_RW, _SHARE_RW, _OPEN_EXISTING, _FNORMAL = 0xC0000000, 3, 3, 0x80
_INVALID = ctypes.c_void_p(-1).value

MODES = {
    "intelligent": 0x000FB001,
    "perf": 0x0012B001,
    "eco": 0x0013B001,
    "reset": 0x000001FF,
}
_MODE_BITS = {2: "perf", 3: "eco", 15: "intelligent"}

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                             ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.DeviceIoControl.restype = wintypes.BOOL
_k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                 ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


class EnergyDrvError(OSError):
    pass


class EnergyDrv:
    """Client du pilote AcpiVpc pour les commandes DYTC (mode thermique)."""

    def __init__(self, path: str = r"\\.\EnergyDrv") -> None:
        self.h = _k32.CreateFileW(path, _GENERIC_RW, _SHARE_RW, None,
                                  _OPEN_EXISTING, _FNORMAL, None)
        if self.h == _INVALID or not self.h:
            err = ctypes.get_last_error()
            self.h = _k32.CreateFileW(path + "0", _GENERIC_RW, _SHARE_RW, None,
                                      _OPEN_EXISTING, _FNORMAL, None)
            if self.h == _INVALID or not self.h:
                raise EnergyDrvError(
                    f"ouverture {path} impossible (err {err}) ; admin requis + pilote AcpiVpc")
        self._last_set = 0.0

    def dytc(self, word: int) -> int:
        inb = ctypes.c_uint32(word & 0xFFFFFFFF)
        outb = ctypes.c_uint32(0)
        ret = wintypes.DWORD(0)
        ok = _k32.DeviceIoControl(self.h, IOCTL_DYTC, ctypes.byref(inb), 4,
                                  ctypes.byref(outb), 4, ctypes.byref(ret), None)
        if not ok:
            raise EnergyDrvError(
                f"DeviceIoControl DYTC 0x{word:08X} echoue (err {ctypes.get_last_error()})")
        return outb.value

    def get_mode(self) -> tuple[int, str]:
        ret = self.dytc(0x7)
        m = (ret >> 16) & 0xF
        return m, _MODE_BITS.get(m, f"?0x{m:X}")

    def set_mode(self, name: str) -> int:
        if name not in MODES:
            raise ValueError(f"mode inconnu : {name} (choix : {list(MODES)})")
        dt = time.perf_counter() - self._last_set
        if dt < 0.5:  # garde >= 500 ms entre deux set
            time.sleep(0.5 - dt)
        r = self.dytc(MODES[name])
        self._last_set = time.perf_counter()
        return r

    def close(self) -> None:
        if self.h and self.h != _INVALID:
            _k32.CloseHandle(self.h)
            self.h = None

    def __enter__(self) -> "EnergyDrv":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
