"""Charge CPU legere (Python, plafonnait ~58-61 C) pendant N secondes : python cpuload.py 200"""
import math
import multiprocessing as mp
import sys
import time


def burn(t_end: float) -> None:
    x = 1.0001
    while time.time() < t_end:
        for _ in range(300000):
            x = math.sqrt(x * 1.0000001) + 1.1
        if x > 1e6:
            x = 1.0001


if __name__ == "__main__":
    dur = float(sys.argv[1]) if len(sys.argv) > 1 else 120
    t_end = time.time() + dur
    ps = [mp.Process(target=burn, args=(t_end,)) for _ in range(mp.cpu_count())]
    for p in ps:
        p.start()
    for p in ps:
        p.join()
