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
  python -m ventilo.fancontrol set curve 40 70 # courbe renforcee des 40 C, progression 70 (0 lente, 100 rapide)
  python -m ventilo.fancontrol set fixed 60    # plancher fixe 60 %
  python -m ventilo.fancontrol cycle --notify  # auto -> curve -> max -> auto (raccourci)
  python -m ventilo.fancontrol status

Configuration : %LOCALAPPDATA%\\ventilo\\fancontrol.json
Journal       : %LOCALAPPDATA%\\ventilo\\journal.csv (+ journal.1.csv), 2 Mo au plus ;
                pics.csv : chaque episode au-dessus de PEAK_C ou en bridage thermique.
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ventilo"
CONFIG = DIR / "fancontrol.json"
STATUS = DIR / "fancontrol_status.json"
STOP = DIR / "fancontrol.stop"
JOURNAL = DIR / "journal.csv"
PEAKS = DIR / "pics.csv"
TASK = "VentiloFanControl"
ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"

DCR = {"fan1": 0x1808, "fan2": 0x1804}
PERIOD = 0.3
DEFAULT = {
    "mode": "auto",
    "fixed_pct": 60,
    # Ancienne courbe fixe, gardee pour memoire (plus utilisee) :
    # firmware au repos ~28-31 % (~2800 tr/min) ; 53 % ~ 4450 ; 66 % ~ 4900 tr/min (mesure).
    "curve": [[45, 0], [50, 45], [60, 60], [70, 75], [80, 90], [85, 100]],
    # Courbe renforcee reglable : sous curve_start rien ; a curve_start, START_PCT ;
    # puis montee lineaire jusqu'a 100 %, d'autant plus vite que curve_progress est haut.
    # Les valeurs par defaut reproduisent l'ancienne courbe a 2-3 points pres.
    "curve_start": 45,        # C, de START_MIN a START_MAX
    "curve_progress": 25,     # 0 = lente, 100 = rapide
    "reactivity": "normal",   # calme | normal | reactif (lissage, voir REACTIVITY)
    "fan_offset": True,       # ventilateur 2 un peu plus vite : pas de battement
}
START_MIN, START_MAX = 40, 70
# Firmware au repos ~28-31 % : on demarre juste au-dessus pour que le debut se sente.
START_PCT = 40.0
# Ecart entre le debut et le plein regime : 50 C (progression 0) a 10 C (progression 100).
SPAN_SLOW_C, SPAN_FAST_C = 50.0, 10.0
# Rampe de securite commune a tous les reglages : 0 % a 85 C, 100 % a 92 C (PROCHOT 98 C).
SAFETY_RAMP = [[85, 0], [92, 100]]
# Au-dela, plein regime IMMEDIAT sur la mesure brute, sans attendre le lissage.
BYPASS_C = 93
# Deux ventilateurs a la meme vitesse « battent » (wouwouwou). Le 2e, deja ~5 % plus
# rapide a consigne egale (2105 / 2207 tr/min mesures), recoit FAN2_OFFSET_PCT de plus.
FAN2_OFFSET_PCT = 4.0
# Lissage : (moyenne de temperature en s, attente avant de ralentir en s, baisse en %/s).
REACTIVITY = {
    "calme": (6.0, 20.0, 1.0),
    "normal": (4.0, 10.0, 1.5),
    "reactif": (2.0, 4.0, 3.0),
}
REACTIVITY_LABEL = {"calme": "Calme", "normal": "Normal", "reactif": "Réactif"}
# Journal : une ligne par seconde (max des 3 lectures de la seconde), 1 Mo par fichier, 2 fichiers.
JOURNAL_MAX_BYTES = 1_000_000
PEAK_C = 90          # un episode de pic commence a PEAK_C (ou au bridage thermique)
PEAK_END_C = 85      # et se termine apres PEAK_END_S secondes sous PEAK_END_C
PEAK_END_S = 5.0

MODES = ("auto", "curve", "max")
LABEL = {"auto": "Automatique (firmware)", "curve": "Courbe renforcée",
         "max": "Maximum", "fixed": "Vitesse fixe"}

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
    return curve_pct(temp, *curve_params(cfg))

def _int_in(v, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default

def curve_params(cfg: dict) -> tuple[int, int]:
    """(debut en C, progression 0-100), bornes appliquees."""
    return (_int_in(cfg.get("curve_start"), START_MIN, START_MAX, DEFAULT["curve_start"]),
            _int_in(cfg.get("curve_progress"), 0, 100, DEFAULT["curve_progress"]))

def reactivity_of(cfg: dict) -> str:
    r = cfg.get("reactivity")
    return r if r in REACTIVITY else "normal"

def full_temp(start: int, progress: int) -> float:
    """Temperature ou la courbe atteint 100 % (avant garde-fou)."""
    return start + SPAN_SLOW_C + (SPAN_FAST_C - SPAN_SLOW_C) * progress / 100

def _interp(curve: list, temp: float) -> float:
    pts = sorted((float(t), float(p)) for t, p in curve)
    if temp <= pts[0][0]:
        return pts[0][1]
    for (t0, p0), (t1, p1) in zip(pts, pts[1:]):
        if temp <= t1:
            return p0 + (p1 - p0) * (temp - t0) / (t1 - t0)
    return pts[-1][1]

def curve_pct(temp: float, start: int, progress: int) -> float:
    """Courbe renforcee : rien sous `start`, START_PCT a `start`, 100 % a full_temp()."""
    full = full_temp(start, progress)
    pct = 0.0 if temp < start else _interp([[start, START_PCT], [full, 100.0]], temp)
    # Garde-fou : quel que soit le reglage, plein regime avant PROCHOT (98 C).
    pct = max(pct, _interp(SAFETY_RAMP, temp))
    return max(0.0, min(100.0, pct))

def fan_targets(pct: float, maxduty: dict, offset: bool) -> dict:
    """Consigne de chaque ventilateur en unites PWM. Le 2e un peu plus haut si `offset`."""
    out = {}
    for name in DCR:
        p = pct + (FAN2_OFFSET_PCT if offset and name == "fan2" and pct > 0 else 0.0)
        p = max(0.0, min(100.0, p))
        out[name] = min(maxduty[name], round(p / 100 * maxduty[name]))
    return out

class Smoother:
    """Lissage de la courbe renforcee, pour que les ventilateurs ne pompent pas.

    La temperature du CPU saute de 10 a 30 C en une seconde (turbo) : suivie telle
    quelle, elle allume et eteint les ventilateurs sans arret autour du seuil.
      * temperature moyennee : un pic d'une seconde passe inapercu ;
      * hysteresis : actif des `curve_start`, coupe seulement sous `curve_start - HYST_C` ;
      * montee immediate, mais descente retardee puis limitee en %/s ;
      * exception : mesure brute >= BYPASS_C => plein regime tout de suite.
    Ne s'applique qu'au mode courbe ; les autres modes repondent tout de suite.
    """
    HYST_C = 3.0

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.temp: float | None = None
        self.last: float | None = None
        self.active = False
        self.out = 0.0
        self.low_since: float | None = None

    def step(self, cfg: dict, temp: float, now: float) -> float:
        if cfg["mode"] != "curve":
            self.reset()
            return pct_for(cfg, temp)
        tau, hold, down = REACTIVITY[reactivity_of(cfg)]
        dt = 0.0 if self.last is None else max(0.0, now - self.last)
        self.last = now
        if self.temp is None:
            self.temp = temp
        else:
            self.temp += (temp - self.temp) * (1 - math.exp(-dt / tau))
        if temp >= BYPASS_C:
            self.out = 100.0
            self.low_since = None
            return self.out
        start, progress = curve_params(cfg)
        if self.temp >= start:
            self.active = True
        elif self.temp < start - self.HYST_C:
            self.active = False
        t = max(self.temp, start) if self.active else self.temp
        target = curve_pct(t, start, progress)
        if target >= self.out:
            self.out = target
            self.low_since = None
        else:
            if self.low_since is None:
                self.low_since = now
            if now - self.low_since >= hold:
                self.out = max(target, self.out - down * dt)
        return self.out

def curve_summary(start: int, progress: int) -> str:
    """Resume lisible du reglage."""
    full = min(full_temp(start, progress), 92.0)
    mid = round(start + (full - start) / 2)
    return (f"{round(START_PCT)} % dès {start} °C, {round(curve_pct(mid, start, progress))} % à {mid} °C, "
            f"plein régime dès {round(full)} °C")

# --------------------------------------------------------------- journal ---
class Journal:
    """Journal compact : une ligne par seconde, deux fichiers d'1 Mo au plus.

    Chaque ligne garde le MAX des lectures de la seconde, pour ne pas rater un pic.
    Ecrite et forcee sur disque a chaque ligne : apres une coupure brutale, les
    dernieres secondes sont la. pics.csv recoit un resume par episode chaud.
    """
    HEADER = "heure,cpu_max_c,gpu_c,temp_lissee_c,plancher_pct,ventilo1_tr_min,ventilo2_tr_min,bridage\n"

    def __init__(self, directory: Path = DIR) -> None:
        self.path = directory / JOURNAL.name
        self.old = directory / "journal.1.csv"
        self.peaks = directory / PEAKS.name
        self.f = None
        self.sec_cpu: int | None = None
        self.sec_throttle = False
        self.peak: dict | None = None
        self.cool_since: float | None = None

    def sample(self, cpu: int | None, throttle: bool) -> None:
        """A chaque lecture (0,3 s)."""
        if cpu is not None:
            self.sec_cpu = cpu if self.sec_cpu is None else max(self.sec_cpu, cpu)
        self.sec_throttle = self.sec_throttle or throttle

    def write_second(self, now: float, gpu, smooth, pct, rpm1, rpm2) -> None:
        """Une fois par seconde."""
        cpu, thr = self.sec_cpu, self.sec_throttle
        self.sec_cpu, self.sec_throttle = None, False
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        line = (f"{stamp},{'' if cpu is None else cpu},{'' if gpu is None else gpu},"
                f"{'' if smooth is None else round(smooth, 1)},{round(pct)},{rpm1},{rpm2},{int(thr)}\n")
        try:
            if self.f is None or self.f.tell() >= JOURNAL_MAX_BYTES:
                self._rotate()
            self.f.write(line)
            self.f.flush()
            os.fsync(self.f.fileno())
        except OSError:
            self.close()
        self._peak(now, stamp, cpu, thr)

    def _rotate(self) -> None:
        if self.f is not None:
            self.f.close()
            self.f = None
        if self.path.exists() and self.path.stat().st_size >= JOURNAL_MAX_BYTES:
            self.path.replace(self.old)
        new = not self.path.exists()
        self.f = open(self.path, "a", encoding="utf-8")
        if new:
            self.f.write(self.HEADER)

    def _peak(self, now: float, stamp: str, cpu: int | None, thr: bool) -> None:
        hot = thr or (cpu is not None and cpu >= PEAK_C)
        if hot:
            self.cool_since = None
            if self.peak is None:
                self.peak = {"debut": stamp, "t0": now, "max": cpu or 0, "bridage": thr}
            else:
                self.peak["max"] = max(self.peak["max"], cpu or 0)
                self.peak["bridage"] = self.peak["bridage"] or thr
            return
        if self.peak is None:
            return
        if cpu is not None and cpu < PEAK_END_C:
            self.cool_since = self.cool_since or now
            if now - self.cool_since >= PEAK_END_S:
                self._close_peak(now)
        else:
            self.cool_since = None

    def _close_peak(self, now: float) -> None:
        p, self.peak, self.cool_since = self.peak, None, None
        try:
            new = not self.peaks.exists()
            with open(self.peaks, "a", encoding="utf-8") as f:
                if new:
                    f.write("debut,duree_s,cpu_max_c,bridage\n")
                f.write(f"{p['debut']},{round(now - p['t0'])},{p['max']},{int(p['bridage'])}\n")
        except OSError:
            pass

    def close(self) -> None:
        if self.peak is not None:
            self._close_peak(time.time())
        if self.f is not None:
            try:
                self.f.close()
            except OSError:
                pass
            self.f = None

# ---------------------------------------------------------------- daemon ---
BLIND_REOPEN_S = 2.0   # lecture aveugle depuis 2 s => on rouvre l'acces EC
BAD_WRITES_MAX = 5     # ecritures consecutives non relues => idem
FIGHT_MAX = 3          # ecritures remises a 0 par le firmware, de suite => on n'insiste plus
HOLD_OFF_S = 60.0      # ... pendant 60 s, ou jusqu'a ce que le firmware relance lui-meme

def _reopen_ec(ec):
    """Ferme et rouvre l'acces EC, verification materielle comprise."""
    from .i2ec import IteEc
    try:
        ec.close()
    except Exception:  # noqa: BLE001
        pass
    new = IteEc(MODULES / "LpcIO.bin")
    new.verify_hardware()
    return new

def daemon() -> int:
    from .i2ec import EXPECTED_CHIP_ID, IteEc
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
    ec.verify_hardware()  # refuse tout autre modele / EC / periode PWM
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    try:
        from .sensors import GpuTemp
        gpu = GpuTemp()
    except Exception:  # noqa: BLE001
        gpu = None
    # Periode PWM reelle de chaque voie : PCSSG (0x180C/0x180D, 2 bits par voie)
    # choisit CTR0 (0x1801) ou CTR1..3 (0x1841..0x1843). 100 % = cette valeur.
    maxduty = {name: ec.duty_max[addr] for name, addr in DCR.items()}
    # Lecture aveugle : incident du 2026-12-18, une instance a lu 0 tr/min et une duty 0
    # sur les deux ventilateurs des son demarrage, et ecrivait quand meme ; les ventilateurs
    # s'allumaient et s'eteignaient a tour de role. Le firmware ne descend jamais sous
    # ~2100 tr/min : deux regimes a 0 = acces EC perdu. On cesse alors d'ecrire, et on
    # rouvre l'acces au bout de BLIND_REOPEN_S.
    blind_since: float | None = None
    bad_writes = 0
    # Arret des ventilateurs par le firmware : si ce qu'on ecrit retombe a 0 au tour suivant
    # FIGHT_MAX fois de suite, on le laisse faire HOLD_OFF_S (ou jusqu'a ce qu'il relance).
    wrote: dict[str, bool] = {}
    fight = {n: 0 for n in DCR}
    hold_off_until = 0.0
    last_status = 0.0
    errors = 0
    low_since = None  # chien de garde : regime anormalement bas malgre une forte demande
    smooth = Smoother()
    journal = Journal()
    peak_60s: list[tuple[float, int]] = []  # (instant, temp) pour le max de la derniere minute
    last_throttle_at = 0.0
    try:
        while True:
            if STOP.exists():
                STOP.unlink(missing_ok=True)
                STATUS.unlink(missing_ok=True)
                break
            cfg = load_cfg()
            t_cpu = t_gpu = None
            throttle = False
            try:
                t_cpu = cpu.package_c()
                throttle = cpu.throttling
                t_gpu = gpu.gpu_c() if gpu else None
            except Exception:  # noqa: BLE001
                pass
            journal.sample(t_cpu, throttle)
            now = time.time()
            if throttle:
                last_throttle_at = now
            if t_cpu is not None:
                peak_60s.append((now, t_cpu))
            peak_60s = [(ts, t) for ts, t in peak_60s if now - ts <= 60]
            temps = [t for t in (t_cpu, t_gpu) if t and 0 < t < 115]
            temp = max(temps) if temps else None
            if temp is None:  # pas de temperature => pas d'ecriture
                smooth.reset()
                pct = 0.0
            else:
                pct = smooth.step(cfg, temp, time.monotonic())
            pct = max(0.0, min(100.0, pct))
            want = fan_targets(pct, maxduty, bool(cfg.get("fan_offset", True)))
            cur = {}
            blind = fans_off = respect = False
            try:
                f = ec.read_fans()
                # Deux regimes a 0 : soit le firmware a arrete les ventilateurs (CPU froid,
                # sous ~37-40 C : etat normal), soit l'acces EC est perdu. L'ID de la puce
                # tranche : relu juste, l'acces est bon.
                fans_off = f["fans"] == 0 and f["fa2s"] == 0
                blind = (fans_off and ec.chip_id() != EXPECTED_CHIP_ID) or bad_writes >= BAD_WRITES_MAX
                if blind:  # aucune ecriture ; on rouvre l'acces au bout de BLIND_REOPEN_S
                    blind_since = blind_since or now
                    if now - blind_since >= BLIND_REOPEN_S:
                        ec = _reopen_ec(ec)
                        maxduty = {name: ec.duty_max[addr] for name, addr in DCR.items()}
                        blind_since, bad_writes = None, 0
                else:
                    blind_since = None
                    for name, addr in DCR.items():
                        cur[name] = ec.read_byte(addr)
                        # firmware en « ventilateurs arretes » : il remet aussitot a 0 ce qu'on ecrit
                        if cur[name] == 0 and wrote.get(name):
                            fight[name] += 1
                        elif cur[name] > 0:
                            fight[name] = 0
                    if any(cur[n] > 0 for n in DCR) and not any(wrote.values()):
                        hold_off_until = 0.0  # le firmware a relance les ventilateurs lui-meme
                    if max(fight.values()) >= FIGHT_MAX:
                        # on n'insiste pas : sinon les ventilateurs partent et s'arretent sans fin
                        hold_off_until = now + HOLD_OFF_S
                        fight = {n: 0 for n in DCR}
                    respect = now < hold_off_until and (temp or 0) < BYPASS_C
                    # chien de garde : forte demande mais un ventilateur sous 1500 tr/min pendant 3 s
                    if pct >= 50 and not respect and min(f["fans"], f["fa2s"]) < 1500:
                        low_since = low_since or time.time()
                        if time.time() - low_since > 3:
                            cfg["mode"] = "auto"
                            save_cfg(cfg)
                            low_since = None
                            continue
                    else:
                        low_since = None
                    wrote = {}
                    for name, addr in DCR.items():
                        if want[name] > cur[name] and not respect:
                            back = ec.write_byte_checked(addr, want[name])
                            wrote[name] = True
                            # relecture : le firmware peut deja l'avoir retouchee de 1-2 unites
                            bad_writes = 0 if abs(back - want[name]) <= 3 else bad_writes + 1
                errors = 0
            except Exception:  # noqa: BLE001
                errors += 1
                if errors > 20:
                    raise
            if now - last_status > 1.0:
                last_status = now
                try:
                    f = ec.read_fans()
                    journal.write_second(now, t_gpu, smooth.temp, pct, f["fans"], f["fa2s"])
                    st = {"ts": now, "mode": cfg["mode"], "temp_cpu": t_cpu, "temp_gpu": t_gpu,
                          "temp_smooth": round(smooth.temp, 1) if smooth.temp is not None else None,
                          "cpu_max_60s": max((t for _, t in peak_60s), default=None),
                          "throttle_ago_s": round(now - last_throttle_at) if last_throttle_at else None,
                          "pct_floor": round(pct), "duty_fw": cur, "duty_want": want,
                          "fw_fans_off": fans_off, "respect_fw": respect, "blind": blind,
                          "duty_max": maxduty,
                          "fan1_rpm": f["fans"], "fan2_rpm": f["fa2s"], "pid": os.getpid()}
                    tmp = STATUS.with_suffix(".tmp")
                    tmp.write_text(json.dumps(st), encoding="utf-8")
                    tmp.replace(STATUS)
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(PERIOD)
    finally:
        journal.close()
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
        return "Pilote déjà arrêté."
    DIR.mkdir(parents=True, exist_ok=True)
    STOP.write_text("stop", encoding="utf-8")
    for _ in range(20):
        if not daemon_alive():
            return "Pilote arrêté : ventilateurs en automatique."
        time.sleep(0.3)
    return "Arrêt demandé."

def mode_label(cfg: dict) -> str:
    label = LABEL.get(cfg["mode"], cfg["mode"])
    if cfg["mode"] == "fixed":
        label += f" {cfg['fixed_pct']} %"
    elif cfg["mode"] == "curve":
        start, progress = curve_params(cfg)
        label += f" (dès {start} °C, progression {progress})"
    return label

def status_text() -> str:
    cfg = load_cfg()
    mode = mode_label(cfg)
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
            print("usage : set auto|max | set curve [debut_C [progression_0-100]] | set fixed <pourcent>",
                  file=sys.stderr)
            return 2
        cfg["mode"] = argv[1]
        if argv[1] == "fixed":
            cfg["fixed_pct"] = max(0, min(100, int(argv[2]) if len(argv) > 2 else cfg["fixed_pct"]))
        if argv[1] == "curve" and len(argv) > 2:
            cfg["curve_start"] = max(START_MIN, min(START_MAX, int(argv[2])))
        if argv[1] == "curve" and len(argv) > 3:
            cfg["curve_progress"] = max(0, min(100, int(argv[3])))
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
