"""Bouton « ventilateurs » : courbe ventilateur Performance + turbo coupé, sans droits admin.

    python -m ventilo.boost on       # ventilos en mode Performance, turbo coupé
    python -m ventilo.boost off      # restaure exactement l'état d'avant
    python -m ventilo.boost toggle   # bascule (utilisé par le raccourci clavier)
    python -m ventilo.boost status

Pourquoi les deux en même temps : le mode Lenovo « Performance » (DYTC via le
pilote AcpiVpc / EnergyDrv) fait réagir les ventilateurs plus tôt et plus fort,
mais il relâche aussi l'enveloppe de puissance. On coupe donc le turbo au niveau
de Windows (réglage d'alimentation PERFBOOSTMODE = 0) : ventilos agressifs ET
watts bridés. Aucun accès EC, aucun pilote PawnIO, aucun droit admin.

L'état d'origine (mode thermique + PERFBOOSTMODE secteur/batterie) est sauvegardé
dans %LOCALAPPDATA%\\ventilo\\boost_state.json et restauré par « off ».
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .energydrv import MODES, EnergyDrv

STATE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ventilo" / "boost_state.json"
_NOWIN = 0x08000000  # CREATE_NO_WINDOW


def _powercfg(*args: str) -> str:
    r = subprocess.run(["powercfg", *args], capture_output=True, text=True,
                       creationflags=_NOWIN)
    if r.returncode != 0:
        raise RuntimeError(f"powercfg {' '.join(args)} a echoue : {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def get_boost() -> tuple[int, int]:
    """PERFBOOSTMODE (secteur, batterie) du schéma actif. Réglage masqué => /qh."""
    out = _powercfg("/qh", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE")
    vals = re.findall(r":\s*(0x[0-9a-fA-F]{8})\s*$", out, flags=re.M)
    if len(vals) < 2:
        raise RuntimeError("lecture PERFBOOSTMODE impossible")
    return int(vals[-2], 16), int(vals[-1], 16)


def set_boost(ac: int, dc: int) -> None:
    _powercfg("/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", str(ac))
    _powercfg("/setdcvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", str(dc))
    _powercfg("/setactive", "SCHEME_CURRENT")


def is_on() -> bool:
    return STATE.exists()


def boost_on() -> str:
    with EnergyDrv() as ed:
        if not is_on():
            mode = ed.get_mode()[1]
            ac, dc = get_boost()
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"mode": mode, "boost_ac": ac, "boost_dc": dc}), encoding="utf-8")
        # D'abord brider (turbo coupé), ensuite seulement relever la courbe ventilateur.
        set_boost(0, 0)
        ed.set_mode("perf")
        lu = ed.get_mode()[1]
    return f"Ventilateurs ACTIVES : mode {lu}, turbo coupe."


def boost_off() -> str:
    if not is_on():
        return "Deja en mode normal."
    st = json.loads(STATE.read_text(encoding="utf-8"))
    mode = st.get("mode") if st.get("mode") in MODES else "intelligent"
    with EnergyDrv() as ed:
        ed.set_mode(mode)
        lu = ed.get_mode()[1]
    set_boost(int(st.get("boost_ac", 2)), int(st.get("boost_dc", 2)))
    STATE.unlink(missing_ok=True)
    return f"Retour a la normale : mode {lu}, turbo restaure."


def status() -> str:
    with EnergyDrv() as ed:
        mode = ed.get_mode()[1]
    ac, dc = get_boost()
    etat = "ACTIF" if is_on() else "inactif"
    return f"Bouton ventilateurs : {etat} | mode thermique : {mode} | turbo Windows : secteur={ac} batterie={dc} (0 = coupe)"


def _notify(text: str) -> None:
    """Petite fenêtre qui se ferme seule après 2,5 s (utile via le raccourci clavier)."""
    try:
        f = ctypes.windll.user32.MessageBoxTimeoutW
        f(None, text, "Ventilo", 0x40 | 0x40000, 0, 2500)  # MB_ICONINFORMATION | MB_TOPMOST
    except Exception:
        ctypes.windll.user32.MessageBoxW(None, text, "Ventilo", 0x40)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    notify = "--notify" in argv
    argv = [a for a in argv if a != "--notify"]
    cmd = argv[0] if argv else "status"
    try:
        if cmd == "on":
            msg = boost_on()
        elif cmd == "off":
            msg = boost_off()
        elif cmd == "toggle":
            msg = boost_off() if is_on() else boost_on()
        elif cmd == "status":
            msg = status()
        else:
            msg = f"commande inconnue : {cmd} (on, off, toggle, status)"
            print(msg, file=sys.stderr)
            return 2
    except Exception as e:  # noqa: BLE001
        msg = f"Erreur : {e}"
        if notify:
            _notify(msg)
        print(msg, file=sys.stderr)
        return 1
    if notify:
        _notify(msg)
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
