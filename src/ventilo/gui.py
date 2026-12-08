"""Petite fenetre pour piloter les ventilateurs.

    pythonw -m ventilo.gui

Boutons Auto / Courbe renforcee / Maximum, curseur de vitesse fixe, affichage en direct
des temperatures et des regimes. S'appuie sur ventilo.fancontrol (memes securites :
plancher uniquement, plafond 159, retour automatique si le pilote s'arrete).
Le premier passage hors Auto lance le pilote via une invite UAC.
"""
from __future__ import annotations

import json
import threading
import tkinter as tk
from tkinter import ttk

from . import fancontrol as fc

MAXRPM = 6600
MODES = (("auto", "Auto"), ("curve", "Courbe renforcée"), ("max", "Maximum"))


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Ventilo")
        root.resizable(False, False)
        style = ttk.Style(root)
        for theme in ("vista", "clam"):
            try:
                style.theme_use(theme)
                break
            except tk.TclError:
                continue
        style.configure("Big.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Mode.TButton", font=("Segoe UI", 10), padding=6)
        style.configure("Active.TButton", font=("Segoe UI", 10, "bold"), padding=6)
        style.configure("Hint.TLabel", foreground="#777777")

        main = ttk.Frame(root, padding=14)
        main.grid()
        self.mode_lbl = ttk.Label(main, style="Big.TLabel")
        self.mode_lbl.grid(row=0, column=0, columnspan=3, sticky="w")
        self.temp_lbl = ttk.Label(main)
        self.temp_lbl.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 10))

        self.bars: dict[str, tuple[ttk.Progressbar, ttk.Label]] = {}
        for i, (key, name) in enumerate((("fan1_rpm", "Ventilateur 1"), ("fan2_rpm", "Ventilateur 2"))):
            ttk.Label(main, text=name).grid(row=2 + i, column=0, sticky="w")
            pb = ttk.Progressbar(main, length=190, maximum=MAXRPM)
            pb.grid(row=2 + i, column=1, padx=8, pady=3)
            lb = ttk.Label(main, text="—", width=12, anchor="e")
            lb.grid(row=2 + i, column=2, sticky="e")
            self.bars[key] = (pb, lb)

        btns = ttk.Frame(main)
        btns.grid(row=4, column=0, columnspan=3, pady=(14, 4))
        self.mode_btns: dict[str, ttk.Button] = {}
        for j, (mode, txt) in enumerate(MODES):
            b = ttk.Button(btns, text=txt, style="Mode.TButton", command=lambda m=mode: self.set_mode(m))
            b.grid(row=0, column=j, padx=3)
            self.mode_btns[mode] = b

        fx = ttk.Frame(main)
        fx.grid(row=5, column=0, columnspan=3, pady=(10, 0), sticky="we")
        ttk.Label(fx, text="Vitesse fixe :").grid(row=0, column=0, sticky="w")
        self.fixed = tk.IntVar(value=int(fc.load_cfg().get("fixed_pct", 60)))
        ttk.Scale(fx, from_=30, to=100, variable=self.fixed, length=160,
                  command=lambda v: self.fixed_lbl.config(text=f"{int(float(v))} %")).grid(row=0, column=1, padx=6)
        self.fixed_lbl = ttk.Label(fx, text=f"{self.fixed.get()} %", width=5)
        self.fixed_lbl.grid(row=0, column=2)
        self.fixed_btn = ttk.Button(fx, text="Appliquer", style="Mode.TButton",
                                    command=lambda: self.set_mode("fixed", int(self.fixed.get())))
        self.fixed_btn.grid(row=0, column=3, padx=(6, 0))

        ttk.Button(main, text="Arrêter le pilote", command=self.stop).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(14, 0))
        self.msg = ttk.Label(main, wraplength=360, justify="left")
        self.msg.grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(main, style="Hint.TLabel", justify="left",
                  text="Le pilote ne peut qu'accélérer les ventilateurs. Si le firmware\n"
                       "demande plus, il garde la main. Arrêt = retour automatique.").grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.busy = False
        self._result: str | None = None
        self.refresh()

    # -- actions -----------------------------------------------------------
    def set_mode(self, mode: str, fixed: int | None = None) -> None:
        if self.busy:
            return
        cfg = fc.load_cfg()
        cfg["mode"] = mode
        if fixed is not None:
            cfg["fixed_pct"] = max(0, min(100, fixed))
        fc.save_cfg(cfg)
        if mode == "auto":
            self.msg.config(text="Automatique : le firmware pilote seul les ventilateurs.")
        elif fc.daemon_alive():
            self.msg.config(text="Mode appliqué.")
        else:
            self.busy = True
            self.msg.config(text="Démarrage du pilote : accepte l'invite UAC…")
            threading.Thread(target=self._start, daemon=True).start()
        self.refresh(reschedule=False)

    # Les fils d'arriere-plan ne touchent jamais a tkinter : ils deposent leur
    # resultat dans self._result, que refresh() (fil principal) affiche.
    def _start(self) -> None:
        extra = fc.ensure_daemon()
        self._result = "Pilote actif." if not extra else extra.strip(" ()").capitalize() + "."

    def stop(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.msg.config(text="Arrêt du pilote…")

        def work() -> None:
            self._result = fc.stop_daemon()
        threading.Thread(target=work, daemon=True).start()

    # -- affichage ---------------------------------------------------------
    def refresh(self, reschedule: bool = True) -> None:
        if self._result is not None:
            self.msg.config(text=self._result)
            self._result = None
            self.busy = False
        cfg = fc.load_cfg()
        mode = cfg["mode"]
        label = fc.LABEL.get(mode, mode) + (f" {cfg['fixed_pct']} %" if mode == "fixed" else "")
        st = None
        if fc.daemon_alive():
            try:
                st = json.loads(fc.STATUS.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                st = None
        suffix = "" if st or mode == "auto" else "   (pilote arrêté)"
        self.mode_lbl.config(text=f"Mode : {label}{suffix}")
        if st:
            self.temp_lbl.config(text=f"CPU {st.get('temp_cpu')} °C    GPU {st.get('temp_gpu')} °C    "
                                      f"plancher {st.get('pct_floor')} %")
        else:
            self.temp_lbl.config(text="Températures et régimes affichés quand le pilote tourne.")
        for key, (pb, lb) in self.bars.items():
            rpm = int(st.get(key, 0)) if st else 0
            pb["value"] = rpm
            lb.config(text=f"{rpm} tr/min" if st else "—")
        for m, b in self.mode_btns.items():
            b.configure(style="Active.TButton" if m == mode else "Mode.TButton")
        self.fixed_btn.configure(style="Active.TButton" if mode == "fixed" else "Mode.TButton")
        if reschedule:
            self.root.after(1000, self.refresh)


def main() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
