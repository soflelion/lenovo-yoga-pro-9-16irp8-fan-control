"""Petite fenetre pour piloter les ventilateurs.

    pythonw -m ventilo.gui

Modes Auto / Courbe renforcee / Maximum / Vitesse fixe, temperatures et regimes en
direct, graphique de la courbe avec la temperature actuelle. S'appuie sur
ventilo.fancontrol (memes securites : plancher uniquement, plafond 159, retour
automatique si le pilote s'arrete). Le premier passage hors Auto lance le pilote
(tache planifiee, sinon invite UAC).
"""
from __future__ import annotations

import json
import os
import threading
import tkinter as tk
from tkinter import ttk

from . import fancontrol as fc

MAXRPM = 6600

BG = "#15171c"
CARD = "#1f232b"
CARD2 = "#272c36"
FG = "#e8eaed"
MUTED = "#8b93a1"
ACCENT = "#4f9cf9"
OK = "#3ecf8e"
WARN = "#f5a524"
HOT = "#ef4444"
FONT = "Segoe UI"


def temp_color(t) -> str:
    if t is None:
        return MUTED
    return HOT if t >= 90 else WARN if t >= 75 else FG


class Segmented(tk.Frame):
    """Rangee de boutons dont un seul est actif."""

    def __init__(self, master, options, command, **kw) -> None:
        super().__init__(master, bg=kw.pop("bg", CARD), **kw)
        self.buttons: dict[str, tk.Label] = {}
        self.value = None
        self.command = command
        for i, (key, text) in enumerate(options):
            b = tk.Label(self, text=text, bg=CARD2, fg=FG, font=(FONT, 10), padx=12, pady=6,
                         cursor="hand2")
            b.grid(row=0, column=i, padx=(0 if i == 0 else 3, 0), sticky="nsew")
            self.columnconfigure(i, weight=1)
            b.bind("<Button-1>", lambda _e, k=key: self.command(k))
            b.bind("<Enter>", lambda _e, w=b: w.configure(bg=self._hover(w)))
            b.bind("<Leave>", lambda _e: self.set(self.value))
            self.buttons[key] = b

    def _hover(self, w) -> str:
        return ACCENT if w.cget("bg") == ACCENT else "#323846"

    def set(self, value) -> None:
        self.value = value
        for k, b in self.buttons.items():
            on = k == value
            b.configure(bg=ACCENT if on else CARD2, fg="#ffffff" if on else FG,
                        font=(FONT, 10, "bold" if on else "normal"))


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Ventilo")
        root.configure(bg=BG)
        root.resizable(False, False)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Dark.Horizontal.TScale", background=CARD, troughcolor=CARD2,
                        bordercolor=CARD, lightcolor=ACCENT, darkcolor=ACCENT)
        style.map("Dark.Horizontal.TScale", background=[("active", ACCENT)])

        main = tk.Frame(root, bg=BG, padx=14, pady=12)
        main.grid()

        # -- en-tete ----------------------------------------------------------
        head = tk.Frame(main, bg=BG)
        head.grid(row=0, column=0, sticky="we")
        tk.Label(head, text="Ventilo", bg=BG, fg=FG, font=(FONT, 16, "bold")).pack(side="left")
        self.dot = tk.Label(head, text="●", bg=BG, fg=MUTED, font=(FONT, 11))
        self.dot.pack(side="right")
        self.mode_lbl = tk.Label(head, bg=BG, fg=MUTED, font=(FONT, 10))
        self.mode_lbl.pack(side="right", padx=(0, 6))

        # -- temperatures -----------------------------------------------------
        temps = tk.Frame(main, bg=BG)
        temps.grid(row=1, column=0, sticky="we", pady=(10, 0))
        temps.columnconfigure((0, 1), weight=1, uniform="t")
        self.cpu_val, self.cpu_sub = self._temp_card(temps, "CPU", 0)
        self.gpu_val, self.gpu_sub = self._temp_card(temps, "GPU", 1)
        self.alert = tk.Label(main, bg="#3a1d22", fg=HOT, font=(FONT, 9, "bold"), anchor="w",
                              padx=10, pady=4)
        self.alert.grid(row=2, column=0, sticky="we", pady=(8, 0))
        self.alert.grid_remove()

        # -- ventilateurs -----------------------------------------------------
        fans = self._card(main, 3)
        self.fan_bars = {}
        for i, (key, name) in enumerate((("fan1_rpm", "Ventilateur 1"), ("fan2_rpm", "Ventilateur 2"))):
            tk.Label(fans, text=name, bg=CARD, fg=MUTED, font=(FONT, 9)).grid(row=i, column=0, sticky="w")
            cv = tk.Canvas(fans, width=210, height=10, bg=CARD2, highlightthickness=0)
            cv.grid(row=i, column=1, padx=10, pady=4)
            lb = tk.Label(fans, text="—", bg=CARD, fg=FG, font=(FONT, 10), width=11, anchor="e")
            lb.grid(row=i, column=2, sticky="e")
            self.fan_bars[key] = (cv, lb)

        # -- mode -------------------------------------------------------------
        self.modes = Segmented(main, (("auto", "Auto"), ("curve", "Courbe"), ("max", "Maximum"),
                                      ("fixed", "Fixe")), self.on_mode, bg=BG)
        self.modes.grid(row=4, column=0, sticky="we", pady=(12, 0))

        # -- courbe renforcee -------------------------------------------------
        cfg = fc.load_cfg()
        start, progress = fc.curve_params(cfg)
        self.curve_card = self._card(main, 5)
        self.graph = tk.Canvas(self.curve_card, width=420, height=150, bg=CARD, highlightthickness=0)
        self.graph.grid(row=0, column=0, columnspan=3, pady=(0, 6))
        self.start = tk.IntVar(value=start)
        self.progress = tk.IntVar(value=progress)
        self.start_lbl = self._slider(self.curve_card, 1, "Démarre à", self.start,
                                      fc.START_MIN, fc.START_MAX)
        self.progress_lbl = self._slider(self.curve_card, 2, "Progression", self.progress, 0, 100)
        self.curve_hint = tk.Label(self.curve_card, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
        self.curve_hint.grid(row=3, column=0, columnspan=3, sticky="we", pady=(4, 6))
        tk.Label(self.curve_card, text="Réactivité", bg=CARD, fg=MUTED, font=(FONT, 9)).grid(
            row=4, column=0, sticky="w")
        self.react = Segmented(self.curve_card, [(k, v) for k, v in fc.REACTIVITY_LABEL.items()],
                               self.on_react)
        self.react.grid(row=4, column=1, columnspan=2, sticky="we", pady=2)
        self.react_hint = tk.Label(self.curve_card, bg=CARD, fg=MUTED, font=(FONT, 8), justify="left",
                                   anchor="w", wraplength=420)
        self.react_hint.grid(row=5, column=0, columnspan=3, sticky="we", pady=(2, 0))
        self.react.set(fc.reactivity_of(cfg))
        self._react_hint()
        self.offset = tk.BooleanVar(value=bool(cfg.get("fan_offset", True)))
        tk.Checkbutton(self.curve_card, text="Décaler légèrement les deux ventilateurs (anti-battement)",
                       variable=self.offset, command=self.on_offset, bg=CARD, fg=FG,
                       selectcolor=CARD2, activebackground=CARD, activeforeground=FG,
                       font=(FONT, 9), anchor="w").grid(row=6, column=0, columnspan=3, sticky="w",
                                                        pady=(6, 0))
        self.apply_btn = tk.Label(self.curve_card, text="Appliquer la courbe", bg=ACCENT, fg="#ffffff",
                                  font=(FONT, 10, "bold"), padx=12, pady=6, cursor="hand2")
        self.apply_btn.grid(row=7, column=0, columnspan=3, sticky="we", pady=(8, 0))
        self.apply_btn.bind("<Button-1>", lambda _e: self.apply_curve())

        # -- vitesse fixe -----------------------------------------------------
        self.fixed_card = self._card(main, 6)
        self.fixed = tk.IntVar(value=int(cfg.get("fixed_pct", 60)))
        self.fixed_lbl = self._slider(self.fixed_card, 0, "Vitesse fixe", self.fixed, 30, 100)
        fbtn = tk.Label(self.fixed_card, text="Appliquer la vitesse", bg=ACCENT, fg="#ffffff",
                        font=(FONT, 10, "bold"), padx=12, pady=6, cursor="hand2")
        fbtn.grid(row=1, column=0, columnspan=3, sticky="we", pady=(8, 0))
        fbtn.bind("<Button-1>", lambda _e: self.set_mode("fixed", fixed=int(self.fixed.get())))

        # -- pied -------------------------------------------------------------
        foot = tk.Frame(main, bg=BG)
        foot.grid(row=7, column=0, sticky="we", pady=(10, 0))
        stop = tk.Label(foot, text="Arrêter le pilote", bg=BG, fg=MUTED, font=(FONT, 9, "underline"),
                        cursor="hand2")
        stop.pack(side="left")
        stop.bind("<Button-1>", lambda _e: self.stop())
        logs = tk.Label(foot, text="Journal", bg=BG, fg=MUTED, font=(FONT, 9, "underline"),
                        cursor="hand2")
        logs.pack(side="right")
        logs.bind("<Button-1>", lambda _e: self.open_logs())
        self.msg = tk.Label(main, bg=BG, fg=FG, font=(FONT, 9), wraplength=380, justify="left", anchor="w")
        self.msg.grid(row=8, column=0, sticky="we", pady=(2, 0))
        tk.Label(main, bg=BG, fg=MUTED, font=(FONT, 8), justify="left", anchor="w",
                 text="Ventilo ne peut qu'accélérer les ventilateurs : si le firmware demande plus, "
                      "il garde la main.\nPlein régime garanti dès 92 °C, immédiat dès 93 °C. "
                      "Arrêt = retour automatique.").grid(row=9, column=0, sticky="we", pady=(6, 0))

        self.busy = False
        self._result: str | None = None
        self.st: dict | None = None
        self._on_slider()
        self.refresh()

    # -- construction --------------------------------------------------------
    def _card(self, master, row: int) -> tk.Frame:
        f = tk.Frame(master, bg=CARD, padx=12, pady=10)
        f.grid(row=row, column=0, sticky="we", pady=(10, 0))
        return f

    def _temp_card(self, master, name: str, col: int):
        f = tk.Frame(master, bg=CARD, padx=12, pady=8)
        f.grid(row=0, column=col, sticky="we", padx=(0, 5) if col == 0 else (5, 0))
        tk.Label(f, text=name, bg=CARD, fg=MUTED, font=(FONT, 9)).grid(row=0, column=0, sticky="w")
        val = tk.Label(f, text="—", bg=CARD, fg=FG, font=(FONT, 22, "bold"))
        val.grid(row=1, column=0, sticky="w")
        sub = tk.Label(f, text="", bg=CARD, fg=MUTED, font=(FONT, 8))
        sub.grid(row=2, column=0, sticky="w")
        return val, sub

    def _slider(self, master, row: int, text: str, var: tk.IntVar, lo: int, hi: int) -> tk.Label:
        tk.Label(master, text=text, bg=CARD, fg=MUTED, font=(FONT, 9), width=11, anchor="w").grid(
            row=row, column=0, sticky="w")
        ttk.Scale(master, from_=lo, to=hi, variable=var, length=250, style="Dark.Horizontal.TScale",
                  command=self._on_slider).grid(row=row, column=1, padx=6, pady=3)
        lbl = tk.Label(master, bg=CARD, fg=FG, font=(FONT, 10, "bold"), width=8, anchor="e")
        lbl.grid(row=row, column=2, sticky="e")
        return lbl

    # -- reactions -----------------------------------------------------------
    def _on_slider(self, _v=None) -> None:
        start = int(round(float(self.start.get())))
        progress = int(round(float(self.progress.get()) / 5) * 5)
        fixed = int(round(float(self.fixed.get())))
        self.start.set(start)
        self.progress.set(progress)
        self.fixed.set(fixed)
        self.start_lbl.config(text=f"{start} °C")
        self.progress_lbl.config(text="lente" if progress < 34 else "moyenne" if progress < 67 else "rapide")
        self.fixed_lbl.config(text=f"{fixed} %")
        self.curve_hint.config(text=fc.curve_summary(start, progress))
        self.draw_graph()

    def on_mode(self, mode: str) -> None:
        if mode == "curve":
            self.apply_curve()
        elif mode == "fixed":
            self.set_mode("fixed", fixed=int(self.fixed.get()))
        else:
            self.set_mode(mode)

    REACT_HINTS = {
        "calme": "Calme : ignore les pics de quelques secondes et redescend lentement "
                 "(~75 s après un pic). Le plus silencieux, le bruit varie peu.",
        "normal": "Normal : le compromis. Ignore les pics très brefs, redescend en ~45 s après un pic.",
        "reactif": "Réactif : suit la température de près et redescend en ~25 s. "
                   "Refroidit plus vite, mais le bruit change plus souvent.",
    }

    def _react_hint(self) -> None:
        self.react_hint.config(text="Vitesse à laquelle les ventilateurs suivent la température.\n"
                                    + self.REACT_HINTS[self.react.value or "normal"])

    def on_react(self, key: str) -> None:
        self.react.set(key)
        self._react_hint()
        self._save(reactivity=key)

    def on_offset(self) -> None:
        self._save(fan_offset=bool(self.offset.get()))

    def _save(self, **kw) -> None:
        cfg = fc.load_cfg()
        cfg.update(kw)
        fc.save_cfg(cfg)
        self.msg.config(text="Réglage enregistré.")

    def apply_curve(self) -> None:
        self.set_mode("curve", curve=(self.start.get(), self.progress.get()))

    # -- actions -----------------------------------------------------------
    def set_mode(self, mode: str, fixed: int | None = None,
                 curve: tuple[int, int] | None = None) -> None:
        if self.busy:
            return
        cfg = fc.load_cfg()
        cfg["mode"] = mode
        if fixed is not None:
            cfg["fixed_pct"] = max(0, min(100, fixed))
        if curve is not None:
            cfg["curve_start"] = max(fc.START_MIN, min(fc.START_MAX, int(curve[0])))
            cfg["curve_progress"] = max(0, min(100, int(curve[1])))
        cfg["reactivity"] = self.react.value or "normal"
        cfg["fan_offset"] = bool(self.offset.get())
        fc.save_cfg(cfg)
        if mode == "auto":
            self.msg.config(text="Automatique : le firmware pilote seul les ventilateurs.")
        elif fc.daemon_alive():
            self.msg.config(text="Mode appliqué.")
        else:
            self.busy = True
            self.msg.config(text="Démarrage du pilote…")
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

    def open_logs(self) -> None:
        fc.DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(fc.DIR)  # noqa: S606 - ouvre le dossier du journal dans l'explorateur

    # -- graphique -----------------------------------------------------------
    def draw_graph(self) -> None:
        g = self.graph
        g.delete("all")
        w, h = int(g.cget("width")), int(g.cget("height"))
        left, right, top, bottom = 30, 8, 8, 20
        t0, t1 = 30, 100

        def x(t: float) -> float:
            return left + (t - t0) / (t1 - t0) * (w - left - right)

        def y(p: float) -> float:
            return top + (1 - p / 100) * (h - top - bottom)

        # zone de securite
        g.create_rectangle(x(85), y(100), x(100), y(0), fill="#2a1f24", outline="")
        for t in range(30, 101, 10):
            g.create_line(x(t), y(0), x(t), y(100), fill="#2a2f3a")
            g.create_text(x(t), h - 9, text=f"{t}°", fill=MUTED, font=(FONT, 7))
        for p in (0, 50, 100):
            g.create_line(x(t0), y(p), x(t1), y(p), fill="#2a2f3a")
            g.create_text(left - 5, y(p), text=f"{p}%", fill=MUTED, font=(FONT, 7), anchor="e")
        # repos du firmware (~30 %) : sous cette ligne la courbe ne change rien
        g.create_line(x(t0), y(30), x(t1), y(30), fill=MUTED, dash=(2, 3))
        g.create_text(x(t0) + 3, y(30) - 7, text="repos firmware", fill=MUTED, font=(FONT, 7), anchor="w")
        start, progress = int(self.start.get()), int(self.progress.get())
        pts = []
        for i in range(0, 141):
            t = t0 + i * (t1 - t0) / 140
            pts += [x(t), y(fc.curve_pct(t, start, progress))]
        g.create_line(*pts, fill=ACCENT, width=2, smooth=False)
        # temperature actuelle (lissee) et plancher en cours
        st = self.st
        if st and st.get("mode") == "curve":
            t = st.get("temp_smooth") or st.get("temp_cpu")
            if t is not None:
                tx = x(max(t0, min(t1, float(t))))
                g.create_line(tx, y(0), tx, y(100), fill=WARN, dash=(3, 2))
                py = y(float(st.get("pct_floor", 0)))
                g.create_oval(tx - 4, py - 4, tx + 4, py + 4, fill=WARN, outline="")

    # -- affichage ---------------------------------------------------------
    def _alert(self, text: str) -> None:
        self.alert.config(text=text)
        if text:
            self.alert.grid()
        else:
            self.alert.grid_remove()

    def refresh(self, reschedule: bool = True) -> None:
        if self._result is not None:
            self.msg.config(text=self._result)
            self._result = None
            self.busy = False
        cfg = fc.load_cfg()
        mode = cfg["mode"]
        alive = fc.daemon_alive()
        st = None
        if alive:
            try:
                st = json.loads(fc.STATUS.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                st = None
        self.st = st
        self.modes.set(mode)
        self.mode_lbl.config(text=fc.mode_label(cfg) + ("" if st or mode == "auto" else " · pilote arrêté"))
        self.dot.config(fg=OK if st else (MUTED if mode == "auto" else WARN))
        for card, on in ((self.curve_card, mode != "fixed"), (self.fixed_card, mode == "fixed")):
            if on:
                card.grid()
            else:
                card.grid_remove()

        if st:
            c, gpu = st.get("temp_cpu"), st.get("temp_gpu")
            self.cpu_val.config(text=f"{c} °C" if c is not None else "—", fg=temp_color(c))
            sub = []
            if st.get("temp_smooth") is not None and mode == "curve":
                sub.append(f"lissée {st['temp_smooth']:.0f} °C")
            if st.get("cpu_max_60s") is not None:
                sub.append(f"max 1 min {st['cpu_max_60s']} °C")
            self.cpu_sub.config(text="  ·  ".join(sub))
            self.gpu_val.config(text=f"{gpu} °C" if gpu is not None else "veille", fg=temp_color(gpu))
            if st.get("blind"):
                self.gpu_sub.config(text="accès aux ventilateurs perdu")
            elif st.get("fw_fans_off"):
                self.gpu_sub.config(text="ventilateurs coupés par le firmware")
            else:
                self.gpu_sub.config(text=f"plancher {st.get('pct_floor', 0)} %")
            ago = st.get("throttle_ago_s")
            if st.get("blind"):
                self._alert("Accès aux ventilateurs perdu : Ventilo n'écrit plus rien et se reconnecte…")
            elif ago is not None and ago < 120:
                self._alert(f"Bridage thermique (PROCHOT) il y a {ago} s")
            else:
                self._alert("")
        else:
            for v in (self.cpu_val, self.gpu_val):
                v.config(text="—", fg=MUTED)
            self.cpu_sub.config(text="températures affichées quand le pilote tourne")
            self.gpu_sub.config(text="")
            self._alert("")
        for key, (cv, lb) in self.fan_bars.items():
            rpm = int(st.get(key, 0)) if st else 0
            cv.delete("all")
            wbar = int(cv.cget("width")) * min(1.0, rpm / MAXRPM)
            if wbar > 0:
                cv.create_rectangle(0, 0, wbar, 10, fill=ACCENT, outline="")
            lb.config(text=(f"{rpm} tr/min" if rpm else "arrêté") if st else "—")
        self.draw_graph()
        if reschedule:
            self.root.after(1000, self.refresh)


def main() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
