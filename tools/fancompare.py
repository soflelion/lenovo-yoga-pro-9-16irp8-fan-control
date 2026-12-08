"""Mesure l'effet du bouton ventilateurs sous charge (pilote la charge et le bouton, sans admin).

A lancer AVANT `probe fanmon` (session elevee) : attend l'apparition du CSV fanmon,
puis enchaine :
  phase A (120 s) : etat actuel, charge CPU legere sur tous les coeurs
  phase B (120 s) : bouton ON (Performance + turbo coupe), meme charge
puis bouton OFF (restauration) et arret de la charge. Horodatages dans
logs/fancompare_events.txt. Charge Python legere (plafonnait ~58 C) ; fanmon garde
son arret de securite a 92 C.
"""
import math
import multiprocessing as mp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
LOGS = ROOT / "logs"
EVENTS = LOGS / "fancompare_events.txt"
PHASE = 120


def burn(t_end: float) -> None:
    x = 1.0001
    while time.time() < t_end:
        for _ in range(300000):
            x = math.sqrt(x * 1.0000001) + 1.1
        if x > 1e6:
            x = 1.0001


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}"
    print(line, flush=True)
    with EVENTS.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> int:
    from ventilo import boost

    LOGS.mkdir(exist_ok=True)
    t0 = time.time()
    log("attente du demarrage de fanmon (max 180 s)")
    while time.time() - t0 < 180:
        if any(p.stat().st_mtime > t0 for p in LOGS.glob("fanmon_*.csv")):
            break
        time.sleep(1)
    else:
        log("fanmon non detecte, abandon")
        return 1
    time.sleep(6)
    t_end = time.time() + 2 * PHASE
    procs = [mp.Process(target=burn, args=(t_end,)) for _ in range(mp.cpu_count())]
    try:
        log(f"PHASE A debut (etat actuel) | {boost.status()}")
        for p in procs:
            p.start()
        time.sleep(PHASE)
        log(f"PHASE B debut | {boost.boost_on()}")
        time.sleep(PHASE)
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        log(f"FIN | {boost.boost_off()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
