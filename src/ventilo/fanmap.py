"""Cartographie LECTURE SEULE des registres de commande ventilateur (session elevee).

    python -m ventilo.fanmap

Sous charge CPU legere, prend deux instantanes dans l'etat actuel (A1, A2), active le
bouton ventilateurs (courbe Performance, turbo coupe), attend, prend deux instantanes
(B1, B2), puis restaure. Octets retenus : stables a l'interieur d'un etat mais differents
entre A et B => suivent la vitesse des ventilateurs (duty / consigne / tach).

Zones lues (deja lues sans incident par d'autres projets ; aucune ecriture) :
  0x0000-0x0FFF  RAM du firmware EC (variables ; IdeaPad 5 Pro : manuel 0x4F2, consignes 0x88E/F)
  0x1800-0x183F  module PWM materiel ITE (DCRx duty, tach F1/F2 TLRR/TMRR 0x181E-0x1821)
  0xC400-0xC5FF  RAM partagee (tach FANS/FA2S a 0xC5A4/0xC5A6)
On evite tout autre bloc de SFR (certains registres ont des effets de bord a la lecture).
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

from .boost import boost_off, boost_on, status
from .i2ec import IteEc
from .sensors import CpuTemp

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"
LOGS = ROOT / "logs"
REGIONS = [(0x0000, 0x1000), (0x1800, 0x1840), (0xC400, 0xC600)]
MAX_TEMP = 90


def snap(ec: IteEc) -> dict[int, int]:
    out: dict[int, int] = {}
    for a, b in REGIONS:
        with ec.lpc.locked():
            for addr in range(a, b):
                out[addr] = ec._read_byte_nolock(addr)
    return out


def main() -> int:
    LOGS.mkdir(exist_ok=True)
    ec = IteEc(MODULES / "LpcIO.bin")
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    load = subprocess.Popen([sys.executable, str(ROOT / "tools" / "cpuload.py"), "260"])
    snaps: dict[str, dict] = {}
    info: dict[str, dict] = {}

    def take(tag: str) -> None:
        t = cpu.package_c()
        if t and t >= MAX_TEMP:
            raise RuntimeError(f"temperature {t} C >= {MAX_TEMP} : arret")
        s = snap(ec)
        f = ec.read_fans()
        snaps[tag] = s
        info[tag] = {"time": dt.datetime.now().isoformat(timespec="seconds"), "cpu_c": t,
                     "fan1": f["fans"], "fan2": f["fa2s"]}
        print(f"{tag}: CPU {t} C fan1 {f['fans']} fan2 {f['fa2s']}", flush=True)

    try:
        print("etat initial :", status(), flush=True)
        print("charge legere, attente 90 s (montee des ventilateurs)...", flush=True)
        time.sleep(90)
        take("A1"); time.sleep(8); take("A2")
        print(boost_on(), flush=True)
        time.sleep(45)
        take("B1"); time.sleep(8); take("B2")
    finally:
        load.terminate()
        try:
            print(boost_off(), flush=True)
        except Exception as e:  # noqa: BLE001
            print("restauration :", e, flush=True)
        ec.close()
        cpu.close()

    if len(snaps) < 4:
        return 1
    A1, A2, B1, B2 = (snaps[k] for k in ("A1", "A2", "B1", "B2"))
    cand = []
    for a in A1:
        if A1[a] == A2[a] and B1[a] == B2[a] and A1[a] != B1[a]:
            cand.append((a, A1[a], B1[a]))
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = LOGS / f"fanmap_{ts}.json"
    out.write_text(json.dumps({"info": info, "candidates": cand,
                               "snaps": {k: {f"{a:04X}": v for a, v in s.items()} for k, s in snaps.items()}}),
                   encoding="utf-8")
    print(f"\n{len(cand)} octets stables par etat et differents entre A et B :")
    for a, va, vb in cand:
        zone = "RAM fw" if a < 0x1000 else ("PWM" if a < 0x1900 else "partagee")
        print(f"  0x{a:04X} [{zone:8}] A={va:3d} (0x{va:02X})  B={vb:3d} (0x{vb:02X})")
    print("\nPWM 0x1800-0x183F (A1 / B1) :")
    for base in range(0x1800, 0x1840, 16):
        print(f"  0x{base:04X} A " + " ".join(f"{A1[base+i]:02X}" for i in range(16)))
        print(f"  0x{base:04X} B " + " ".join(f"{B1[base+i]:02X}" for i in range(16)))
    for lbl, s in (("A", A1), ("B", B1)):
        t1 = s[0x181E] | (s[0x181F] << 8)
        t2 = s[0x1820] | (s[0x1821] << 8)
        print(f"tach materiel {lbl}: F1=0x{t1:04X} ({t1}) F2=0x{t2:04X} ({t2}) | "
              f"RAM 0x4F2=0x{s[0x4F2]:02X} 0x88E=0x{s[0x88E]:02X} 0x88F=0x{s[0x88F]:02X}")
    print("enregistre", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
