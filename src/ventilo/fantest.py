"""Test d'ecriture minimal des commandes ventilateur (session elevee, AU REPOS).

    python -m ventilo.fantest

Pour chaque adresse de la liste blanche testee : lit la valeur d'origine, ecrit une
valeur plus haute, relit toutes les 0,25 s pendant ~12 s (valeur du registre, regimes,
cible firmware), puis RESTAURE la valeur d'origine. Repond a deux questions :
  - quel registre pilote quel ventilateur ;
  - le firmware ecrase-t-il l'ecriture, et en combien de temps.
Garde : arret si CPU >= 85 C. Restauration dans un finally.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

from .i2ec import IteEc
from .sensors import CpuTemp

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"
LOGS = ROOT / "logs"
WATCH = {"dcr2": 0x1804, "dcr6": 0x1808, "cib1": 0xC5A2, "cib2": 0xC5A3, "palier": 0xC5A1}
TESTS = [  # (adresse, delta, duree s)
    (0x1804, +60, 12),
    (0x1808, +60, 12),
    # 0xC5A2 (cible firmware) teste le 2026-12-08 : ecrase en < 0,5 s, retire de la liste blanche
]
MAX_TEMP = 85


def main() -> int:
    LOGS.mkdir(exist_ok=True)
    ec = IteEc(MODULES / "LpcIO.bin")
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    timeline: list[dict] = []
    originals: dict[int, int] = {}
    print("materiel :", ec.verify_hardware(), flush=True)

    def sample(tag: str, t0: float) -> dict:
        v = {k: ec.read_byte(a) for k, a in WATCH.items()}
        f = ec.read_fans()
        row = {"t": round(time.perf_counter() - t0, 2), "tag": tag, **v,
               "fan1": f["fans"], "fan2": f["fa2s"], "cpu": cpu.package_c()}
        timeline.append(row)
        return row

    try:
        for addr, delta, dur in TESTS:
            t = cpu.package_c()
            if t and t >= MAX_TEMP:
                raise RuntimeError(f"CPU {t} C >= {MAX_TEMP} : arret")
            orig = ec.read_byte(addr)
            originals[addr] = orig
            new = max(0, min(0xFF, orig + delta))
            t0 = time.perf_counter()
            for _ in range(8):  # 2 s de reference
                sample(f"ref 0x{addr:04X}", t0); time.sleep(0.25)
            rb = ec.write_byte_checked(addr, new)
            print(f"0x{addr:04X} ({ec.WRITABLE[addr]}) : {orig} -> ecrit {new}, relu {rb}", flush=True)
            end = time.perf_counter() + dur
            while time.perf_counter() < end:
                r = sample(f"apres 0x{addr:04X}", t0)
                if r["cpu"] and r["cpu"] >= MAX_TEMP:
                    raise RuntimeError("temperature trop haute")
                time.sleep(0.25)
            ec.write_byte_checked(addr, orig)
            originals.pop(addr, None)
            print(f"  restaure {orig}", flush=True)
            time.sleep(10)
    finally:
        for addr, orig in originals.items():
            try:
                ec.write_byte_checked(addr, orig)
                print(f"restauration de secours 0x{addr:04X} = {orig}", flush=True)
            except Exception as e:  # noqa: BLE001
                print("restauration impossible", hex(addr), e, flush=True)
        ec.close()
        cpu.close()

    out = LOGS / f"fantest_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(timeline), encoding="utf-8")
    # resume lisible
    for addr, _, _ in TESTS:
        rows = [r for r in timeline if r["tag"].endswith(f"0x{addr:04X}")]
        if not rows:
            continue
        print(f"\n=== 0x{addr:04X} ===  t | dcr2 dcr6 | cible1 cible2 | palier | fan1 fan2 | cpu")
        for r in rows[::2]:
            print(f"  {r['t']:5.2f} {r['tag'][:5]} | {r['dcr2']:3d} {r['dcr6']:3d} | {r['cib1']:3d} {r['cib2']:3d} | "
                  f"{r['palier']} | {r['fan1']:4d} {r['fan2']:4d} | {r['cpu']}")
    print("enregistre", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
