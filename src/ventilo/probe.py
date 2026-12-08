"""ventilo probe - read-only EC survey tool (step 1 of the project).

Usage (elevated PowerShell, PawnIO installed):

    python -m ventilo.probe dump                 # one 256-byte EC dump
    python -m ventilo.probe monitor [-i 2] [-d 600]   # log EC + temps to CSV
    python -m ventilo.probe analyze logs/ec_YYYYMMDD_HHMMSS.csv

Nothing is ever written to an EC register. The tool only sends the ACPI
"read byte" command (0x80) and reads MSRs/NVML.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import datetime as dt
import statistics
import sys
import time
from ctypes import wintypes
from pathlib import Path


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def power_status() -> tuple[bool | None, int | None]:
    """Return (on_ac, battery_percent). on_ac is None if unknown, percent None if no battery.

    Used to avoid starting long unattended EC runs on battery. Note: the shutdown
    once observed during such a run was NOT a real empty battery but a false
    "critical battery" reading caused by continuous polling of EC ports 0x62/0x66
    colliding with Windows' own ACPI battery queries (see docs/REVERSE_ENGINEERING.md).
    """
    st = _SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
        return None, None
    on_ac = None if st.ACLineStatus == 255 else bool(st.ACLineStatus == 1)
    pct = None if st.BatteryLifePercent == 255 else int(st.BatteryLifePercent)
    return on_ac, pct


def _power_gate(duration: float, allow_battery: bool) -> bool:
    """Affiche l'etat alim et refuse un run prolonge sur batterie (docs/REVERSE_ENGINEERING.md).

    Retourne True si l'execution peut continuer, False si elle doit s'arreter.
    """
    on_ac, pct = power_status()
    pstr = "AC" if on_ac else "battery" if on_ac is False else "unknown power"
    print(f"power: {pstr}" + (f" ({pct}%)" if pct is not None else ""))
    if on_ac is False and not allow_battery:
        low = pct is None or pct <= 30
        if duration or low:
            print(
                f"refus de demarrer sur batterie{f' a {pct}%' if pct is not None else ''} : "
                "un run non surveille peut atteindre l'extinction batterie critique "
                "(docs/REVERSE_ENGINEERING.md).\nBranche le secteur, ou passe --allow-battery pour forcer.",
                file=sys.stderr,
            )
            return False
        print("attention : sur batterie ; arrete avec Ctrl+C avant qu'elle se vide.")
    return True

ROOT = Path(__file__).resolve().parents[2]
MODULES = ROOT / "modules"
LOGS = ROOT / "logs"

# Named registers of the ACPI EC space (ECF2 Field in the 83BY DSDT, see docs/REVERSE_ENGINEERING.md).
# Temperatures are plain degrees Celsius bytes read by the DPTF SENx participants.
EC_NAMED = {
    0x4A: "PL1M",
    0x4B: "DGPD",
    0x4D: "ITSC (mode ITS: BB=intelligent AA=perf CC=eco, FA=ack)",
    0x59: "CTMP CPU internal temp",
    0x5A: "TSR7",
    0x5D: "TSR8 GPU power",
    0xB7: "TSR9 VRAM temp",
    0xCD: "TSR5 SSD temp",
    0xF0: "TSR1 CPU sensor temp",
    0xF3: "TSR2 Ambient temp",
    0xF6: "TSR3 Charger temp",
    0xF9: "TSR4 GPU sensor temp",
    0xFC: "TSR6 GPU internal temp",
}


def _decode_named(d: bytes) -> str:
    return "  ".join(f"{name.split()[0]}=0x{d[r]:02X}({d[r]})" for r, name in EC_NAMED.items())


def _hexdump(data: bytes, prev: bytes | None = None) -> str:
    lines = []
    for row in range(0, len(data), 16):
        cells = []
        for i in range(row, min(row + 16, len(data))):
            b = data[i]
            mark = "*" if prev is not None and prev[i] != b else " "
            cells.append(f"{b:02X}{mark}")
        lines.append(f"{row:02X}: " + " ".join(cells))
    return "\n".join(lines)


def cmd_dump(args) -> int:
    """Lecture ponctuelle de l'EC ACPI (ports 0x62/0x66).

    ATTENTION (docs/REVERSE_ENGINEERING.md) : ces ports sont partages avec le pilote ACPI de
    Windows, qui y lit notamment l'etat de la batterie, sans utiliser notre mutex.
    Une collision peut fausser la lecture batterie de Windows (fausse alerte
    "batterie critique" -> arret). Par defaut on ne lit donc que les 13 registres
    utiles ; --all lit les 256 (plus de risque).
    """
    from .ec import AcpiEcReader

    ec = AcpiEcReader(MODULES / "LpcACPIEC.bin")
    try:
        if args.all:
            print("attention : lecture des 256 registres (collision possible avec ACPI.sys)")
            d = ec.dump()
        else:
            vals = {r: ec.read_byte(r) for r in EC_NAMED}
    finally:
        ec.close()
    if args.all:
        print(_hexdump(d))
        print()
        vals = {r: d[r] for r in EC_NAMED}
    for r, name in EC_NAMED.items():
        print(f"  0x{r:02X} {name:<45} = 0x{vals[r]:02X} ({vals[r]})")
    return 0


def cmd_ecdiag(args) -> int:
    """Diagnose the ACPI EC handshake: status histogram + traced reads."""
    from .ec import AcpiEcReader

    ec = AcpiEcReader(MODULES / "LpcACPIEC.bin")
    try:
        t0 = time.perf_counter()
        hist = ec.status_histogram(400)
        dt = time.perf_counter() - t0
        print(f"status port 0x66, 400 samples in {dt*1000:.1f} ms "
              f"({dt/400*1e6:.0f} us/sample):")
        for st, n in sorted(hist.items()):
            flags = []
            if st & 0x01: flags.append("OBF")
            if st & 0x02: flags.append("IBF")
            if st & 0x08: flags.append("CMD")
            if st & 0x10: flags.append("BURST")
            if st & 0x20: flags.append("SCI_EVT")
            if st & 0x40: flags.append("SMI_EVT")
            print(f"  0x{st:02X} x{n:<4} {' '.join(flags)}")
        for reg in (0x59, 0x4D, 0xF0, 0xFC):
            for attempt in range(3):
                r = ec.traced_read(reg, window_s=0.05)
                tr = r["trace"]
                # compress consecutive identical statuses
                comp = []
                for t, st in tr:
                    if not comp or comp[-1][1] != st:
                        comp.append((t, st))
                desc = " ".join(f"{t*1e6:.0f}us:0x{st:02X}" for t, st in comp[:12])
                print(f"reg 0x{reg:02X} try{attempt}: OBF={'yes' if r['seen_obf'] else 'NO '} "
                      f"data=0x{r['data']:02X} after=0x{r['status_after']:02X} "
                      f"samples={r['samples']}  [{desc}]")
                time.sleep(0.2)
    finally:
        ec.close()
    return 0


def cmd_monitor(args) -> int:
    from .ec import AcpiEcReader, EcTimeout
    from .sensors import CpuTemp, GpuTemp

    if not args.force_ec_race:
        print(
            "monitor desactive : il interroge l'EC en continu sur 0x62/0x66, ports partages\n"
            "avec le pilote ACPI de Windows (lecture batterie). Le 2026-12-08 a 16:34, cette\n"
            "collision a tres probablement fausse la lecture batterie (alerte 'critique' a ~60 %)\n"
            "et provoque un arret. Utiliser 'fanmon' (I2EC + MSR, sans 0x62/0x66).\n"
            "Pour forcer malgre tout : --force-ec-race (deconseille).",
            file=sys.stderr,
        )
        return 2

    if not _power_gate(args.duration, args.allow_battery):
        return 2

    LOGS.mkdir(exist_ok=True)
    out = LOGS / f"ec_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    ec = AcpiEcReader(MODULES / "LpcACPIEC.bin")
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    try:
        gpu = GpuTemp()
    except Exception as e:  # no NVIDIA / NVML
        print(f"GPU temp unavailable: {e}")
        gpu = None
    prev = None
    t_end = time.time() + args.duration if args.duration else None
    print(f"logging to {out} every {args.interval}s (Ctrl+C to stop)")
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "cpu_c", "gpu_c", "note"] + [f"r{i:02X}" for i in range(256)])
        try:
            while True:
                try:
                    d = ec.dump()
                except EcTimeout as e:
                    print("EC timeout:", e)
                    time.sleep(args.interval)
                    continue
                c = cpu.package_c()
                g = gpu.gpu_c() if gpu else None
                ac_now, pct_now = power_status()
                note = ("AC" if ac_now else "BAT" if ac_now is False else "?") + (
                    f"{pct_now}" if pct_now is not None else ""
                )
                w.writerow([dt.datetime.now().isoformat(timespec="seconds"), c, g, note] + list(d))
                f.flush()
                changed = [i for i in range(256) if prev is not None and prev[i] != d[i]]
                print(
                    f"{dt.datetime.now():%H:%M:%S} cpu={c}C gpu={g}C changed="
                    + ",".join(f"{i:02X}" for i in changed[:24])
                    + (" ..." if len(changed) > 24 else "")
                )
                print("   " + _decode_named(d))
                if args.verbose:
                    print(_hexdump(d, prev))
                prev = d
                if t_end and time.time() > t_end:
                    break
                time.sleep(args.interval)
        except KeyboardInterrupt:
            pass
    ec.close()
    cpu.close()
    if gpu:
        gpu.close()
    print("saved", out)
    return 0


def _fmt_tach(v: int) -> str:
    if v in (0, 0xFFFF):
        return f"0x{v:04X} (arrete/invalide)"
    # Interpretations possibles (a trancher empiriquement contre le regime reel) :
    #  - RPM 16 bits brut (driver yogafan, modeles haute perf, multiplicateur 1)
    #  - x100 RPM (certains firmwares ITE Lenovo)
    #  - periode -> RPM = 2156000/v (cas IdeaPad IT8987, peu probable ici)
    per = round(2_156_000 / v) if v else 0
    return f"0x{v:04X} = {v} (brut) | x100={v*100} | periode->{per} tr/min"


def cmd_fans(args) -> int:
    """Lecture seule des tachymetres via I2EC (module signe LpcIO). Sonde minimale."""
    from .i2ec import ADDR_FA2S, ADDR_FALLBACK, ADDR_FANS, IteEc

    on_ac, pct = power_status()
    print(f"power: {'AC' if on_ac else 'battery' if on_ac is False else 'unknown'}"
          + (f" ({pct}%)" if pct is not None else ""))

    ec = IteEc(MODULES / "LpcIO.bin")
    try:
        cid = ec.chip_id()
        print(f"ITE chip id @0x2000/0x2001 = 0x{cid:04X}"
              + ("" if 0x8000 <= cid <= 0x89FF or 0x5500 <= cid <= 0x5600
                 else "  (!! inattendu pour un EC ITE, lecture douteuse)"))
        f1 = ec.read_fans()
        time.sleep(0.5)
        f2 = ec.read_fans()
        fb = ec.read_fallbacks()
    finally:
        ec.close()

    print("\nTachymetres (phys 0xFE0B05A4/05A6 -> EC 0xC5A4/0xC5A6, 16b LE) :")
    print(f"  FANS (fan1) : {_fmt_tach(f1['fans'])}   [2e lecture: 0x{f2['fans']:04X}]")
    print(f"  FA2S (fan2) : {_fmt_tach(f1['fa2s'])}   [2e lecture: 0x{f2['fa2s']:04X}]")
    print(f"  FAN1/FAN2 (octets niveau 0xC5A8/0xC5A9) : "
          f"0x{f1['fan1_lvl']:02X} / 0x{f1['fan2_lvl']:02X}")
    print("\nCandidats de repli (16b LE), a comparer si FANS ne suit pas le regime :")
    for name, addr in ADDR_FALLBACK.items():
        print(f"  EC 0x{addr:04X} ({name}) = {_fmt_tach(fb[name])}")
    stable = f1["fans"] == f2["fans"] and f1["fa2s"] == f2["fa2s"]
    print(f"\n(deux lectures {'identiques' if stable else 'DIFFERENTES (regime variable ou bruit)'})")
    return 0


def cmd_ecscan(args) -> int:
    """Dump d'une plage de la RAM EC-interne via I2EC (lecture seule).

    Sert a reperer les registres qui changent entre repos/charge ou entre modes
    thermiques (consigne ventilateur, duty, seuils) AVANT toute ecriture.
    """
    from .i2ec import IteEc

    start = args.start
    end = args.end
    if end <= start or (end - start) > 0x400:
        print("plage invalide (end>start, taille <= 0x400)", file=sys.stderr)
        return 2
    ec = IteEc(MODULES / "LpcIO.bin")
    try:
        cid = ec.chip_id()
        data = bytearray()
        with ec.lpc.locked():
            for a in range(start, end):
                data.append(ec._read_byte_nolock(a))
    finally:
        ec.close()
    print(f"ITE chip id = 0x{cid:04X} ; EC 0x{start:04X}..0x{end - 1:04X}")
    LOGS.mkdir(exist_ok=True)
    out = LOGS / f"ecscan_{start:04X}_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
    lines = []
    for row in range(0, len(data), 16):
        cells = " ".join(f"{data[i]:02X}" for i in range(row, min(row + 16, len(data))))
        lines.append(f"0x{start + row:04X}: {cells}")
    body = "\n".join(lines)
    print(body)
    out.write_text(f"EC 0x{start:04X}..0x{end-1:04X} chip 0x{cid:04X}\n{body}\n", encoding="utf-8")
    print("enregistre", out)
    return 0


def cmd_mode(args) -> int:
    """Lit le mode thermique courant via EnergyDrv (voie propre, lecture seule)."""
    from .energydrv import EnergyDrv

    with EnergyDrv() as ed:
        m, name = ed.get_mode()
    print(f"mode thermique : {name} (bits=0x{m:X})")
    return 0


def cmd_setmode(args) -> int:
    """Change le mode thermique via EnergyDrv (DYTC, reversible)."""
    from .energydrv import MODES, EnergyDrv

    if args.name not in MODES:
        print(f"mode inconnu : {args.name} (choix : {list(MODES)})", file=sys.stderr)
        return 2
    with EnergyDrv() as ed:
        before = ed.get_mode()[1]
        ed.set_mode(args.name)
        time.sleep(1.0)
        after = ed.get_mode()[1]
    print(f"mode : {before} -> demande '{args.name}' -> lu '{after}'")
    return 0


def cmd_modescan(args) -> int:
    """Scanne la zone EC ventilateur dans plusieurs modes pour isoler la table de consigne.

    Change le mode via EnergyDrv (reversible), AU REPOS (ne pas charger le CPU
    pendant), restaure le mode initial a la fin. Compare les scans entre modes :
    les octets qui varient AVEC LE MODE sont la table de courbe/consigne ventilateur.
    """
    from .energydrv import EnergyDrv
    from .i2ec import IteEc

    start, end = 0xC400, 0xC600
    ed = EnergyDrv()
    ec = IteEc(MODULES / "LpcIO.bin")
    scans: dict[str, bytes] = {}
    try:
        m0, n0 = ed.get_mode()
        print(f"mode initial : {n0} (0x{m0:X})")
        for name in ("intelligent", "perf", "eco"):
            ed.set_mode(name)
            time.sleep(2.5)  # laisser l'EC appliquer la nouvelle courbe
            lu = ed.get_mode()[1]
            data = bytearray()
            with ec.lpc.locked():
                for a in range(start, end):
                    data.append(ec._read_byte_nolock(a))
            scans[f"{name}"] = bytes(data)
            print(f"  mode {name} (lu {lu}) : scanne")
        # restaurer le mode initial (ou intelligent par defaut)
        restore = n0 if n0 in ("intelligent", "perf", "eco") else "intelligent"
        ed.set_mode(restore)
        print(f"mode restaure : {restore}")
    finally:
        ec.close()
        ed.close()

    names = list(scans)
    print(f"\n--- octets qui varient selon le mode (0x{start:04X}..0x{end-1:04X}) ---")
    print("  addr     " + "  ".join(f"{n:>11}" for n in names))
    nvar = 0
    for i in range(end - start):
        vals = [scans[n][i] for n in names]
        if len(set(vals)) > 1:
            nvar += 1
            cells = "  ".join(f"0x{v:02X}({v:3d})" for v in vals)
            print(f"  0x{start + i:04X}  {cells}")
    print(f"\n{nvar} octets varient selon le mode")
    LOGS.mkdir(exist_ok=True)
    out = LOGS / f"modescan_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
    with out.open("w", encoding="utf-8") as f:
        for n in names:
            f.write(f"=== mode {n} ===\n")
            d = scans[n]
            for row in range(0, len(d), 16):
                f.write(f"0x{start + row:04X}: " + " ".join(f"{d[row + j]:02X}"
                        for j in range(min(16, len(d) - row))) + "\n")
    print("scans enregistres", out)
    return 0


def cmd_fanmon(args) -> int:
    """Suivi RPM (I2EC) + temperatures + alim, journalise en CSV. Lecture seule."""
    from .i2ec import IteEc
    from .sensors import CpuTemp, GpuTemp

    if not _power_gate(args.duration, args.allow_battery):
        return 2

    LOGS.mkdir(exist_ok=True)
    out = LOGS / f"fanmon_{dt.datetime.now():%Y%m%d_%H%M%S}.csv"
    ec = IteEc(MODULES / "LpcIO.bin")
    cpu = CpuTemp(MODULES / "IntelMSR.bin")
    try:
        from .energydrv import EnergyDrv
        guard_ed = EnergyDrv()
    except Exception:
        guard_ed = None
    try:
        gpu = GpuTemp()
    except Exception as e:  # pas de NVIDIA / NVML
        print(f"temp GPU indisponible : {e}")
        gpu = None
    try:
        cid = ec.chip_id()
        print(f"ITE chip id = 0x{cid:04X}")
    except Exception as e:
        print("lecture ID puce echouee :", e)
    t_end = time.time() + args.duration if args.duration else None
    print(f"journal {out}, toutes les {args.interval}s (Ctrl+C pour arreter)")
    with out.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "cpu_c", "gpu_c", "power",
                    "fan1_rpm", "fan2_rpm", "fan1_lvl", "fan2_lvl"])
        try:
            while True:
                fr = ec.read_fans()
                c = cpu.package_c()
                if c and c >= args.max_temp:
                    print(f"!! {c}C >= max {args.max_temp}C : bascule mode eco (securite) + arret")
                    if guard_ed:
                        try:
                            guard_ed.set_mode("eco")
                        except Exception:
                            pass
                    break
                g = gpu.gpu_c() if gpu else None
                ac_now, pct_now = power_status()
                pnote = ("AC" if ac_now else "BAT" if ac_now is False else "?") + (
                    f"{pct_now}" if pct_now is not None else ""
                )
                w.writerow([dt.datetime.now().isoformat(timespec="seconds"), c, g, pnote,
                            fr["fans"], fr["fa2s"], fr["fan1_lvl"], fr["fan2_lvl"]])
                f.flush()
                print(f"{dt.datetime.now():%H:%M:%S} cpu={c}C gpu={g}C "
                      f"fan1={fr['fans']} fan2={fr['fa2s']} tr/min  [{pnote}]")
                if t_end and time.time() > t_end:
                    break
                time.sleep(args.interval)
        except KeyboardInterrupt:
            pass
    ec.close()
    cpu.close()
    if gpu:
        gpu.close()
    if guard_ed:
        guard_ed.close()
    print("enregistre", out)
    return 0


def cmd_analyze(args) -> int:
    """Rank EC registers by how well they track CPU/GPU temperature over time.

    A fan tachometer should (1) vary over the run, (2) correlate positively
    with temperature with some lag, and (3) sit in a plausible range
    (x100 RPM -> 0..70, or 16-bit RPM split over two bytes).
    """
    rows = list(csv.DictReader(open(args.csv, newline="")))
    if len(rows) < 10:
        print("not enough samples")
        return 1
    cpu = [float(r["cpu_c"]) for r in rows]
    gpu = [float(r["gpu_c"]) if r["gpu_c"] not in ("", "None") else float("nan") for r in rows]

    def corr(a, b):
        pairs = [(x, y) for x, y in zip(a, b) if x == x and y == y]
        if len(pairs) < 5:
            return 0.0
        xs, ys = zip(*pairs)
        if statistics.pstdev(xs) == 0 or statistics.pstdev(ys) == 0:
            return 0.0
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        num = sum((x - mx) * (y - my) for x, y in pairs)
        den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
        return num / den if den else 0.0

    report = []
    for i in range(256):
        key = f"r{i:02X}"
        vals = [int(r[key]) for r in rows]
        distinct = len(set(vals))
        if distinct < 2:
            continue
        report.append(
            (
                i,
                min(vals),
                max(vals),
                distinct,
                corr(vals, cpu),
                corr(vals, gpu),
                vals[-1],
            )
        )
    report.sort(key=lambda t: -max(abs(t[4]), abs(t[5])))
    print(f"{'reg':>4} {'min':>4} {'max':>4} {'#':>4} {'corrCPU':>8} {'corrGPU':>8} {'last':>5}")
    for i, lo, hi, n, cc, cg, last in report:
        print(f"0x{i:02X} {lo:4d} {hi:4d} {n:4d} {cc:8.2f} {cg:8.2f} {last:5d}")
    print(f"\n{len(report)} registers varied over {len(rows)} samples; "
          f"CPU {min(cpu):.0f}-{max(cpu):.0f}C")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ventilo.probe", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    dp = sub.add_parser("dump")
    dp.add_argument("--all", action="store_true",
                    help="lit les 256 registres (risque de collision avec ACPI.sys)")
    dp.set_defaults(fn=cmd_dump)
    sub.add_parser("ecdiag").set_defaults(fn=cmd_ecdiag)
    sub.add_parser("fans").set_defaults(fn=cmd_fans)
    es = sub.add_parser("ecscan")
    es.add_argument("--start", type=lambda x: int(x, 16), default=0xC400, help="adresse EC hex (def C400)")
    es.add_argument("--end", type=lambda x: int(x, 16), default=0xC600, help="adresse EC hex exclue (def C600)")
    es.set_defaults(fn=cmd_ecscan)
    sub.add_parser("mode").set_defaults(fn=cmd_mode)
    sm = sub.add_parser("setmode")
    sm.add_argument("name", choices=["intelligent", "perf", "eco", "reset"])
    sm.set_defaults(fn=cmd_setmode)
    sub.add_parser("modescan").set_defaults(fn=cmd_modescan)
    m = sub.add_parser("monitor")
    m.add_argument("-i", "--interval", type=float, default=2.0)
    m.add_argument("-d", "--duration", type=float, default=0, help="seconds, 0 = until Ctrl+C")
    m.add_argument("-v", "--verbose", action="store_true")
    m.add_argument("--allow-battery", action="store_true",
                   help="autorise un run sur batterie (defaut : secteur requis, docs/REVERSE_ENGINEERING.md)")
    m.add_argument("--force-ec-race", action="store_true",
                   help="force la surveillance continue 0x62/0x66 (deconseille, docs/REVERSE_ENGINEERING.md)")
    m.set_defaults(fn=cmd_monitor)
    fm = sub.add_parser("fanmon")
    fm.add_argument("-i", "--interval", type=float, default=2.0)
    fm.add_argument("-d", "--duration", type=float, default=0, help="secondes, 0 = jusqu'a Ctrl+C")
    fm.add_argument("--allow-battery", action="store_true",
                    help="autorise un run sur batterie (defaut : secteur requis, docs/REVERSE_ENGINEERING.md)")
    fm.add_argument("--max-temp", type=float, default=92.0,
                    help="arret de securite + bascule eco si CPU >= ce seuil (def 92)")
    fm.set_defaults(fn=cmd_fanmon)
    a = sub.add_parser("analyze")
    a.add_argument("csv")
    a.set_defaults(fn=cmd_analyze)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
