"""Minimal ctypes wrapper around PawnIOLib.dll (PawnIO >= 2.x).

PawnIO is a Microsoft-signed kernel driver that executes small signed
modules. One executor handle holds exactly one loaded module; a module
exposes functions named ``ioctl_*`` taking/returning arrays of uint64.

Only the official, signed modules shipped in ``modules/`` are used here.
"""

from __future__ import annotations

import ctypes
import os
import winreg
from ctypes import wintypes
from pathlib import Path

HRESULT = ctypes.c_long


class PawnIOError(OSError):
    pass


def _check(hr: int, what: str) -> None:
    if hr < 0:
        raise PawnIOError(f"{what} failed: HRESULT 0x{hr & 0xFFFFFFFF:08X}")


def find_pawnio_dir() -> Path:
    """Locate the PawnIO installation (registry first, then Program Files)."""
    for hive_flag in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO",
                0,
                winreg.KEY_READ | hive_flag,
            ) as key:
                loc, _ = winreg.QueryValueEx(key, "InstallLocation")
                if loc and Path(loc).is_dir():
                    return Path(loc)
        except OSError:
            pass
    default = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PawnIO"
    if default.is_dir():
        return default
    raise PawnIOError("PawnIO is not installed (https://pawnio.eu)")


class PawnIOLib:
    _instance: "PawnIOLib | None" = None

    def __init__(self) -> None:
        dll_path = find_pawnio_dir() / "PawnIOLib.dll"
        self.dll = ctypes.WinDLL(str(dll_path))
        d = self.dll
        d.pawnio_version.restype = HRESULT
        d.pawnio_version.argtypes = [ctypes.POINTER(wintypes.ULONG)]
        d.pawnio_open.restype = HRESULT
        d.pawnio_open.argtypes = [ctypes.POINTER(wintypes.HANDLE)]
        d.pawnio_load.restype = HRESULT
        d.pawnio_load.argtypes = [wintypes.HANDLE, ctypes.c_char_p, ctypes.c_size_t]
        d.pawnio_execute.restype = HRESULT
        d.pawnio_execute.argtypes = [
            wintypes.HANDLE,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_uint64),
            ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        d.pawnio_close.restype = HRESULT
        d.pawnio_close.argtypes = [wintypes.HANDLE]

    @classmethod
    def get(cls) -> "PawnIOLib":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def version(self) -> tuple[int, int, int]:
        v = wintypes.ULONG(0)
        _check(self.dll.pawnio_version(ctypes.byref(v)), "pawnio_version")
        return (v.value >> 16) & 0xFF, (v.value >> 8) & 0xFF, v.value & 0xFF


class PawnIOModule:
    """One executor with one loaded module blob."""

    def __init__(self, blob_path: Path | str) -> None:
        self.lib = PawnIOLib.get()
        self.path = Path(blob_path)
        blob = self.path.read_bytes()
        self.handle = wintypes.HANDLE()
        _check(self.lib.dll.pawnio_open(ctypes.byref(self.handle)), "pawnio_open")
        try:
            _check(
                self.lib.dll.pawnio_load(self.handle, blob, len(blob)),
                f"pawnio_load({self.path.name})",
            )
        except PawnIOError:
            self.close()
            raise

    def execute(self, name: str, inputs: list[int], out_count: int) -> list[int]:
        in_arr = (ctypes.c_uint64 * max(1, len(inputs)))(*inputs)
        out_arr = (ctypes.c_uint64 * max(1, out_count))()
        ret = ctypes.c_size_t(0)
        _check(
            self.lib.dll.pawnio_execute(
                self.handle,
                name.encode("ascii"),
                in_arr,
                len(inputs),
                out_arr,
                out_count,
                ctypes.byref(ret),
            ),
            f"{self.path.stem}.{name}",
        )
        return list(out_arr)[: ret.value]

    def close(self) -> None:
        if self.handle and self.handle.value:
            self.lib.dll.pawnio_close(self.handle)
            self.handle = wintypes.HANDLE()

    def __enter__(self) -> "PawnIOModule":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
