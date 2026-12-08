"""Pilotage des ventilateurs du Yoga Pro 9 16IRP8 (83BY).

Le firmware EC regle lui-meme la puissance (duty PWM) des ventilateurs :
  0x1808 = DCR6 -> ventilateur 1 ; 0x1804 = DCR2 -> ventilateur 2   (docs/REVERSE_ENGINEERING.md)
100 % = periode CTR1 (0x1841) = 159 ; au-dela la sortie tombe a 0 % (ventilo ralenti).
Une ecriture est prise en compte immediatement ; le firmware la fait ensuite
redescendre d'environ 5 unites/s vers son propre regime cible. Le demon reecrit donc
la valeur voulue toutes les 0,3 s.

SECURITE PAR CONSTRUCTION
  * Plancher uniquement : on n'ecrit que si la valeur voulue est SUPERIEURE a celle du
    firmware. On ne ralentit jamais les ventilateurs sous l'automatique.
  * Si le demon s'arrete, plante ou perd la temperature, il n'ecrit plus : le firmware
    reprend la main en quelques secondes.
  * Seules les deux adresses DCR de la liste blanche (i2ec.IteEc.WRITABLE) sont ecrites.

Utilisation
  python -m ventilo.fancontrol daemon          # (eleve) boucle de pilotage
  python -m ventilo.fancontrol set auto|curve|max
  python -m ventilo.fancontrol set fixed 60    # plancher fixe 60 %
  python -m ventilo.fancontrol cycle --notify  # auto -> curve -> max -> auto (raccourci)
  python -m ventilo.fancontrol status

Configuration : %LOCALAPPDATA%\\ventilo\\fancontrol.json (courbe modifiable :
liste [temperature C, puissance %], interpolee lineairement).
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ventilo"
CONFIG = DIR / "fancontrol.json"
STATUS = DIR / "fancontrol_status.json"
STOP = DIR / "fancontrol.stop"
TASK = "VentiloFanControl"
ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"

DCR = {"fan1": 0x1808, "fan2": 0x1804}
PERIOD = 0.3
DEFAULT = {
    "mode": "auto",
    "fixed_pct": 60,
    # Courbe renforcee, en % de la puissance max reelle (CTR1 = 159) :
    # firmware au repos ~28-31 % (~2800 tr/min) ; 53 % ~ 4450 ; 66 % ~ 4900 tr/min (mesure).
    "curve": [[45, 0], [50, 45], [60, 60], [70, 75], [80, 90], [85, 100]],
}
MODES = ("auto", "curve", "max")
LABEL = {"auto": "Automatique (firmware)", "curve": "Courbe renforcee",
         "max": "Maximum", "fixed": "Plancher fixe"}


# ---------------------------------------------------------------- config ---
def load_cfg() -> dict:
    try:
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cfg = {}
    out = dict(DEFAULT)
    out.update({k: v for k, v in cfg.items() if k in DEFAULT})
    return out


def save_cfg(cfg: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG)


def pct_for(cfg: dict, temp: float) -> float:
    mode = cfg["mode"]
    if mode == "max":
        return 100.0
    if mode == "fixed":
        return float(cfg["fixed_pct"])
    if mode != "curve":
        return 0.0
    pts = sorted((float(t), float(p)) for t, p in cfg["curve"])
    if temp <= pts[0][0]:
        return pts[0][1]
    for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
        if temp <= t1:
            return p0 + (p1 - p0) * (temp - t0) / (t1 - t0)
    return pts[-1][1]


# ---------------------------------------------------------------- daemon ---
def daemon() -> int:
    from .i2ec import IteEc
    from .sensors import CpuTemp

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    mtx = k32.CreateMutexW(None, True, "Global\\VentiloFanControlDaemon")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS : une instance tourne deja
        return 0
    DIR.mkdir(parents=True, exist_ok=True)
    ec = IteEc(MODULES / "LpcIO.bin")
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    try:
        from .sensors import GpuTemp
        gpu = GpuTemp()
    except Exception:  # noqa: BLE001
        gpu = None
    # Periode PWM reelle de chaque voie : PCSSG (0x180C/0x180D, 2 bits par voie)
    # choisit CTR0 (0x1801) ou CTR1..3 (0x1841..0x1843). 100 % = cette valeur.
    ec.verify_hardware()  # refuse tout autre modele / EC / periode PWM
    maxduty = {name: ec.duty_max[addr] for name, addr in DCR.items()}
    last_status = 0.0
    errors = 0
    low_since = None  # chien de garde : regime anormalement bas malgre une forte demande
    try:
        while True:
            if STOP.exists():
                STOP.unlink(missing_ok=True)
                STATUS.unlink(missing_ok=True)
                break
            cfg = load_cfg()
            t_cpu = t_gpu = None
            try:
                t_cpu = cpu.package_c()
                t_gpu = gpu.gpu_c() if gpu else None
            except Exception:  # noqa: BLE001
                pass
            temps = [t for t in (t_cpu, t_gpu) if t and 0 < t < 115]
            temp = max(temps) if temps else None
            pct = pct_for(cfg, temp) if temp is not None else 0.0  # pas de temperature => pas d'ecriture
            pct = max(0.0, min(100.0, pct))
            want = {n: min(maxduty[n], round(pct / 100 * maxduty[n])) for n in DCR}
            cur = {}
            try:
                f = ec.read_fans()
                # chien de garde : forte demande mais un ventilateur sous 1500 tr/min pendant 3 s
                if pct >= 50 and min(f["fans"], f["fa2s"]) < 1500:
                    low_since = low_since or time.time()
                    if time.time() - low_since > 3:
                        cfg["mode"] = "auto"
                        save_cfg(cfg)
                        low_since = None
                        continue
                else:
                    low_since = None
                for name, addr in DCR.items():
                    cur[name] = ec.read_byte(addr)
                    if want[name] > cur[name]:
                        ec.write_byte_checked(addr, want[name])
                errors = 0
            except Exception:  # noqa: BLE001
                errors += 1
                if errors > 20:
                    raise
            now = time.time()
            if now - last_status > 1.0:
                last_status = now
                try:
                    f = ec.read_fans()
                    st = {"ts": now, "mode": cfg["mode"], "temp_cpu": t_cpu, "temp_gpu": t_gpu,
                          "pct_floor": round(pct), "duty_fw": cur, "duty_want": want,
                          "duty_max": maxduty,
                          "fan1_rpm": f["fans"], "fan2_rpm": f["fa2s"], "pid": os.getpid()}
                    tmp = STATUS.with_suffix(".tmp")
                    tmp.write_text(json.dumps(st), encoding="utf-8")
                    tmp.replace(STATUS)
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(PERIOD)
    finally:
        ec.close()
        cpu.close()
        if gpu:
            gpu.close()
        if mtx:
            k32.CloseHandle(ctypes.c_void_p(mtx))


# ------------------------------------------------------------ utilisateur ---
def daemon_alive() -> bool:
    try:
        st = json.loads(STATUS.read_text(encoding="utf-8"))
        return time.time() - float(st["ts"]) < 5
    except Exception:  # noqa: BLE001
        return False


def ensure_daemon() -> str:
    """Demarre le pilote s'il ne tourne pas.

    Si la tache planifiee optionnelle existe (tools/install-fancontrol.ps1, a installer
    soi-meme), on l'utilise (pas d'UAC). Sinon : une invite UAC pour lancer le pilote ;
    les changements de mode suivants n'en demandent plus tant qu'il tourne.
    """
    if daemon_alive():
        return ""
    STOP.unlink(missing_ok=True)
    r = subprocess.run(["schtasks", "/run", "/tn", TASK], capture_output=True, text=True,
                       creationflags=0x08000000)
    if r.returncode != 0:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(pyw),
                                                 "-m ventilo.fancontrol daemon",
                                                 str(ROOT / "src"), 0)
        if rc <= 32:
            return " (demarrage du pilote annule : ventilateurs en automatique)"
    for _ in range(100):  # laisse le temps de valider l'UAC
        if daemon_alive():
            return ""
        time.sleep(0.3)
    return " (pilote pas encore demarre)"


def stop_daemon() -> str:
    if not daemon_alive():
        return "Pilote deja arrete."
    DIR.mkdir(parents=True, exist_ok=True)
    STOP.write_text("stop", encoding="utf-8")
    for _ in range(20):
        if not daemon_alive():
            return "Pilote arrete : ventilateurs en automatique."
        time.sleep(0.3)
    return "Arret demande."


def status_text() -> str:
    cfg = load_cfg()
    mode = LABEL.get(cfg["mode"], cfg["mode"])
    if cfg["mode"] == "fixed":
        mode += f" {cfg['fixed_pct']} %"
    if not daemon_alive():
        return f"Mode : {mode} | pilote arrete (ventilateurs en automatique)"
    st = json.loads(STATUS.read_text(encoding="utf-8"))
    return (f"Mode : {mode} | CPU {st['temp_cpu']} C GPU {st['temp_gpu']} C | "
            f"ventilo1 {st['fan1_rpm']} tr/min, ventilo2 {st['fan2_rpm']} tr/min | plancher {st['pct_floor']} %")


def _notify(text: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxTimeoutW(None, text, "Ventilo", 0x40 | 0x40000, 0, 2500)
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    notify = "--notify" in argv
    argv = [a for a in argv if a != "--notify"]
    cmd = argv[0] if argv else "status"
    if cmd == "daemon":
        return daemon()
    cfg = load_cfg()
    extra = ""
    if cmd == "set":
        if len(argv) < 2 or argv[1] not in (*MODES, "fixed"):
            print("usage : set auto|curve|max | set fixed <pourcent>", file=sys.stderr)
            return 2
        cfg["mode"] = argv[1]
        if argv[1] == "fixed":
            cfg["fixed_pct"] = max(0, min(100, int(argv[2]) if len(argv) > 2 else cfg["fixed_pct"]))
        save_cfg(cfg)
        extra = ensure_daemon() if cfg["mode"] != "auto" else ""
    elif cmd == "cycle":
        cur = cfg["mode"] if cfg["mode"] in MODES else "auto"
        cfg["mode"] = MODES[(MODES.index(cur) + 1) % len(MODES)]
        save_cfg(cfg)
        extra = ensure_daemon() if cfg["mode"] != "auto" else ""
        time.sleep(1.2)
    elif cmd == "stop":
        cfg["mode"] = "auto"
        save_cfg(cfg)
        msg = stop_daemon()
        print(msg)
        if notify:
            _notify(msg)
        return 0
    elif cmd != "status":
        print("commandes : daemon, set, cycle, stop, status", file=sys.stderr)
        return 2
    msg = status_text() + extra
    print(msg)
    if notify:
        _notify(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
