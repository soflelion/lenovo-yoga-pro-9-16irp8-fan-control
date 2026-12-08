"""Lecture seule de la RAM interne de l'EC ITE par l'interface I2EC (ports 0x4E/0x4F).

S'appuie sur le module signe ``LpcIO`` (voir :mod:`ventilo.lpcio`). Le firmware du
83BY n'expose les tachymetres ni en WMI ni par une methode ACPI ; ils ne sont
lisibles que dans la RAM partagee de l'EC (docs/REVERSE_ENGINEERING.md). Cette classe atteint
cette RAM par l'interface indirecte "D2" de l'EC ITE :

    registre SIO 0x2E = pointeur D2 ; registre SIO 0x2F = donnee D2
    D2[0x10] = adresse EC basse ; D2[0x11] = adresse EC haute ; D2[0x12] = donnee

Pour lire un octet a l'adresse EC-interne 16 bits ADDR, la sequence (identique
dans FanControl.IdeaPad5Pro16ACH6 et LenovoLegionLinux) est :

    out(0x4E,0x2E); out(0x4F,0x11); out(0x4E,0x2F); out(0x4F, ADDR>>8)   # addr haute
    out(0x4E,0x2E); out(0x4F,0x10); out(0x4E,0x2F); out(0x4F, ADDR&0xFF) # addr basse
    out(0x4E,0x2E); out(0x4F,0x12); out(0x4E,0x2F); value = in(0x4F)     # donnee (LECTURE)

Aucune cle d'unlock Super-I/O n'est envoyee (la machine a cle exige un 0x87 de
tete, jamais emis ici). On n'ecrit JAMAIS un octet de donnee EC : la seule chose
qui muterait l'EC serait out(0x4F, v) avec le pointeur D2 sur 0x12, ce que cette
classe ne fait pas. Il n'y a volontairement aucune methode d'ecriture EC.

Mapping d'adresse (verifie byte-for-byte par LenovoLegionLinux) : la fenetre
physique 0xFE0B0000 correspond a l'adresse EC-interne 0xC000. D'ou les tachs.
"""

from __future__ import annotations

import os
import winreg
from pathlib import Path

from .lpcio import SLOT_4E, LpcIO

# --- Materiel supporte pour l'ECRITURE ------------------------------------------
# Les adresses ecrites (0x1804/0x1808) ont ete identifiees sur ce modele uniquement.
# Sur un autre portable elles peuvent designer tout autre chose : on refuse d'ecrire.
SUPPORTED_PRODUCTS = {"83BY": "Lenovo Yoga Pro 9 16IRP8"}
EXPECTED_CHIP_ID = 0x5507
EXPECTED_CTR = 0x9F
ALLOW_ENV = "VENTILO_ALLOW_UNSUPPORTED"  # =1 : a vos risques, pour d'autres modeles


class UnsupportedHardware(RuntimeError):
    pass


def machine_product() -> str:
    """Type machine Lenovo (ex. '83BY'), lu dans la cle de registre BIOS (SystemProductName)."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
            return str(winreg.QueryValueEx(k, "SystemProductName")[0]).strip()
    except OSError:
        return ""

# Interface indirecte "D2"
_SIO_D2_PTR = 0x2E   # registre SIO : pointeur D2
_SIO_D2_DAT = 0x2F   # registre SIO : donnee D2
_D2_ADDR_LO = 0x10
_D2_ADDR_HI = 0x11
_D2_DATA = 0x12
_IDX = 0x4E
_DAT = 0x4F

# ID puce ITE (gros-boutiste : 0x2000 = octet haut, 0x2001 = octet bas)
ADDR_CHIP_ID_HI = 0x2000
ADDR_CHIP_ID_LO = 0x2001

# Mapping phys -> EC-interne : ec = phys - 0xFE0A4000  (0xFE0B0000 <-> 0xC000)
PHYS_TO_EC = 0xFE0A4000

# Tachymetres (16 bits little-endian) ; phys 0xFE0B05A4 / 05A6 (DSDT FANS/FA2S)
ADDR_FANS = 0xC5A4   # fan 1
ADDR_FA2S = 0xC5A6   # fan 2
ADDR_FAN1_LVL = 0xC5A8  # FAN1 (octet, niveau/duty probable)
ADDR_FAN2_LVL = 0xC5A9  # FAN2

# Candidats de repli si 0xC5A4/05A6 ne suit pas le regime reel
ADDR_FALLBACK = {
    "C406": 0xC406,
    "C408": 0xC408,
    "C4FE": 0xC4FE,
}


def phys_to_ec(phys: int) -> int:
    """Convertit une adresse physique de la fenetre EC en adresse EC-interne."""
    return phys - PHYS_TO_EC


class IteEc:
    """Lecteur read-only de la RAM EC ITE via I2EC (module signe LpcIO)."""

    def __init__(self, lpcio_module_path: Path | str) -> None:
        self.lpc = LpcIO(lpcio_module_path, slot=SLOT_4E)
        self.hw_verified = False
        self.duty_max: dict[int, int] = {}

    # -- primitives bas niveau (mutex suppose deja tenu) --------------------
    def _point_d2(self, d2_reg: int) -> None:
        # Laisse l'index SIO sur 0x2F, pointant D2[d2_reg].
        self.lpc.pio_outb(_IDX, _SIO_D2_PTR)
        self.lpc.pio_outb(_DAT, d2_reg)
        self.lpc.pio_outb(_IDX, _SIO_D2_DAT)

    def _write_d2(self, d2_reg: int, value: int) -> None:
        # Ecrit un registre D2 (uniquement le pointeur d'adresse 0x10/0x11 ici).
        self._point_d2(d2_reg)
        self.lpc.pio_outb(_DAT, value & 0xFF)

    def _read_byte_nolock(self, addr: int) -> int:
        self._write_d2(_D2_ADDR_HI, (addr >> 8) & 0xFF)
        self._write_d2(_D2_ADDR_LO, addr & 0xFF)
        self._point_d2(_D2_DATA)
        return self.lpc.pio_inb(_DAT)

    def _read_word_le_nolock(self, addr: int) -> int:
        lo = self._read_byte_nolock(addr)
        hi = self._read_byte_nolock(addr + 1)
        return lo | (hi << 8)

    # -- API publique (chaque appel tient le mutex sur toute la sequence) ---
    def read_byte(self, addr: int) -> int:
        with self.lpc.locked():
            return self._read_byte_nolock(addr)

    def read_word_le(self, addr: int) -> int:
        with self.lpc.locked():
            return self._read_word_le_nolock(addr)

    def chip_id(self) -> int:
        """ID puce ITE (gros-boutiste). Sonde sure, sans effet de bord."""
        with self.lpc.locked():
            hi = self._read_byte_nolock(ADDR_CHIP_ID_HI)
            lo = self._read_byte_nolock(ADDR_CHIP_ID_LO)
        return (hi << 8) | lo

    def read_fans(self) -> dict[str, int]:
        """Lit les deux tachs (16b LE) et les deux octets de niveau, mutex tenu."""
        with self.lpc.locked():
            fans = self._read_word_le_nolock(ADDR_FANS)
            fa2s = self._read_word_le_nolock(ADDR_FA2S)
            lvl1 = self._read_byte_nolock(ADDR_FAN1_LVL)
            lvl2 = self._read_byte_nolock(ADDR_FAN2_LVL)
        return {"fans": fans, "fa2s": fa2s, "fan1_lvl": lvl1, "fan2_lvl": lvl2}

    def read_fallbacks(self) -> dict[str, int]:
        """Lit les adresses candidates de repli (16b LE) pour comparaison."""
        out: dict[str, int] = {}
        with self.lpc.locked():
            for name, addr in ADDR_FALLBACK.items():
                out[name] = self._read_word_le_nolock(addr)
        return out

    # -- ECRITURE (liste blanche stricte) -----------------------------------
    # Seules ces adresses, identifiees par cartographie (logs/fanmap_*.json), peuvent
    # etre ecrites, et seulement apres verify_hardware(). Voir docs/REVERSE_ENGINEERING.md.
    WRITABLE = {
        0x1804: "PWM DCR2 (duty ventilateur)",
        0x1808: "PWM DCR6 (duty ventilateur)",
    }

    # Plafond dur des registres de duty : les voies 2 et 6 utilisent la base de temps
    # CTR1 (0x1841) = 0x9F (159). Une duty > CTR fait tomber la sortie a 0 % : le
    # ventilateur RALENTIT a son minimum (constate le 2026-12-08 avec 255 -> ~400 tr/min).
    DUTY_MAX = {0x1804: 0x9F, 0x1808: 0x9F}

    def verify_hardware(self) -> str:
        """Verifie modele, EC et periode PWM avant toute ecriture. Leve UnsupportedHardware.

        Fixe aussi le plafond reel de chaque registre de duty (= periode CTR de sa voie,
        borne par DUTY_MAX) : une duty superieure a la periode arreterait le ventilateur.
        """
        force = os.environ.get(ALLOW_ENV) == "1"
        problems = []
        product = machine_product()
        if product not in SUPPORTED_PRODUCTS:
            problems.append(f"modele '{product or '?'}' non supporte (attendu : 83BY)")
        cid = self.chip_id()
        if cid != EXPECTED_CHIP_ID:
            problems.append(f"EC 0x{cid:04X} (attendu 0x{EXPECTED_CHIP_ID:04X})")
        ctr_addr = {0: 0x1801, 1: 0x1841, 2: 0x1842, 3: 0x1843}
        duty_max = {}
        for addr in self.WRITABLE:
            ch = addr - 0x1802
            sel = (self.read_byte(0x180C if ch < 4 else 0x180D) >> (2 * (ch % 4))) & 3
            ctr = self.read_byte(ctr_addr[sel])
            if ctr != EXPECTED_CTR:
                problems.append(f"periode PWM 0x{addr:04X} = {ctr} (attendu {EXPECTED_CTR})")
            if not 60 <= ctr <= 0xFF:
                raise UnsupportedHardware(f"periode PWM incoherente pour 0x{addr:04X} : {ctr}")
            duty_max[addr] = min(ctr, self.DUTY_MAX[addr])
        if problems and not force:
            raise UnsupportedHardware("ecriture refusee : " + " ; ".join(problems)
                                      + f" (pour forcer a vos risques : {ALLOW_ENV}=1)")
        self.duty_max = duty_max
        self.hw_verified = True
        name = SUPPORTED_PRODUCTS.get(product, product)
        return f"{name}, EC 0x{cid:04X}" + (" [NON SUPPORTE, FORCE]" if problems else "")

    def write_byte_checked(self, addr: int, value: int) -> int:
        """Ecrit un octet dans une adresse de la liste blanche et renvoie la relecture."""
        if not self.hw_verified:
            raise PermissionError("verify_hardware() doit reussir avant toute ecriture")
        if addr not in self.WRITABLE:
            raise PermissionError(f"adresse 0x{addr:04X} hors liste blanche")
        if not 0 <= value <= 0xFF:
            raise ValueError("valeur hors 0..255")
        cap = min(self.DUTY_MAX.get(addr, 0xFF), self.duty_max.get(addr, 0xFF))
        if value > cap:
            raise ValueError(f"duty {value} > plafond {cap} pour 0x{addr:04X}")
        with self.lpc.locked():
            self._write_d2(_D2_ADDR_HI, (addr >> 8) & 0xFF)
            self._write_d2(_D2_ADDR_LO, addr & 0xFF)
            self._point_d2(_D2_DATA)
            self.lpc.pio_outb(_DAT, value & 0xFF)
            return self._read_byte_nolock(addr)

    def close(self) -> None:
        self.lpc.close()

    def __enter__(self) -> "IteEc":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
