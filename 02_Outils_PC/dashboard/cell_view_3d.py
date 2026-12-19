import math
import tkinter as tk

BG = "#0b1120"
CARD = "#111c33"
BORDER = "#243454"
TXT = "#f8fafc"
TXT2 = "#94a3b8"
TXT3 = "#64748b"
OK = "#10b981"
WARN = "#f59e0b"
ERR = "#f43f5e"

def _rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4))

def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)

def _shade(hex_color, f):
    r, g, b = _rgb(hex_color)
    if f <= 1.0:
        return _hex((r * f, g * f, b * f))
    k = min(1.0, f - 1.0)
    return _hex((r + (255 - r) * k, g + (255 - g) * k, b + (255 - b) * k))

def soc_color(soc_pct):
    if soc_pct > 50.0:
        return "#22c55e"
    if soc_pct >= 20.0:
        return "#f59e0b"
    return "#ef4444"

class CellView3D(tk.Frame):
    W_CYL = 120
    H_CYL = 260
    E_H = 30

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        top = tk.Frame(self, bg=BG)
        top.pack(fill=tk.X, padx=10, pady=(8, 0))
        tk.Label(top, text="VUE 3D DES CELLULES 18650", bg=BG, fg=TXT2,
                 font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.lbl_source = tk.Label(top, text="● En attente de données", bg="#1e293b", fg=TXT2,
                                   font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.lbl_source.pack(side=tk.RIGHT)
        tk.Label(self, text="Niveau = SOC estimé par le réseau de neurones INT8 (STM32)  ·  "
                            "pointillés = référence Coulomb Counting  ·  reflets animés = décharge en cours",
                 bg=BG, fg=TXT3, font=("Segoe UI", 8)).pack(anchor="w", padx=10)
        self.cv = tk.Canvas(self, bg=BG, highlightthickness=0, height=260)
        self.cv.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.phase = 0.0
        self.last = None
        self.cv.bind("<Configure>", lambda e: self._redraw())

    def update_view(self, cells, source_text, source_color):
        self.last = cells
        self.lbl_source.config(text=source_text, fg=source_color)
        self.phase = (self.phase + 0.12) % 1.0
        self._redraw()

    def _redraw(self):
        cv = self.cv
        cv.delete("all")
        w = max(cv.winfo_width(), 900)
        if not self.last:
            cv.create_text(w / 2, 200, text="Connectez le banc (ou lancez la démo) pour voir les cellules.",
                           fill=TXT3, font=("Segoe UI", 11))
            return
        h = max(cv.winfo_height(), 240)
        half = w / 2
        for k, cell in enumerate(self.last):
            self._draw_cell(k * half, half, h, cell)

    def _draw_cell(self, x0, width, h, c):
        cv = self.cv
        soc = max(0.0, min(100.0, c["soc"] * 100.0))
        soc_cc = max(0.0, min(100.0, c["soc_cc"] * 100.0))
        col = c.get("accent") or soc_color(soc)
        discharging = c["i"] < -0.05

        H = max(110, h - 120)
        Wc = max(80, min(self.W_CYL, H * 0.5))
        eh = Wc * 0.25
        cx = x0 + 40 + Wc / 2
        top = 78
        bot = top + H
        left, right = cx - Wc / 2, cx + Wc / 2

        cv.create_rectangle(x0 + 24, 6, x0 + 28, 24, fill=c["accent"], outline="")
        cv.create_text(x0 + 36, 15, text=c["name"], anchor="w", fill=TXT, font=("Segoe UI", 12, "bold"))

        cv.create_oval(left - 14, bot + eh / 2 - 6, right + 14, bot + eh / 2 + 16, fill="#050913", outline="")

        level_y = bot - H * soc / 100.0
        n = 60
        for s in range(n):
            xa = left + Wc * s / n
            xb = left + Wc * (s + 1) / n
            u = (s + 0.5) / n
            light = 0.35 + 0.75 * math.sin(math.pi * u) ** 1.4
            if u < 0.30:
                light += 0.35 * math.exp(-((u - 0.18) / 0.05) ** 2)
            dy = eh / 2 * math.sqrt(max(0.0, 1 - (2 * u - 1) ** 2))
            cv.create_rectangle(xa, top, xb + 1, level_y, fill=_shade("#1f2a3d", light), outline="")
            if soc > 0.5:
                cv.create_rectangle(xa, level_y, xb + 1, bot + dy, fill=_shade(col, light * 0.95), outline="")
            else:
                cv.create_rectangle(xa, bot - 1, xb + 1, bot + dy, fill=_shade("#1f2a3d", light), outline="")

        if 0.5 < soc < 99.5:
            cv.create_oval(left, level_y - eh / 2, right, level_y + eh / 2,
                           fill=_shade(col, 1.25), outline=_shade(col, 1.5))
        if discharging and soc > 2:
            for j in range(3):
                frac = (self.phase + j / 3.0) % 1.0
                y = level_y + (bot - level_y) * frac
                cv.create_line(left + 10, y, right - 10, y, fill=_shade(col, 1.45), width=2, dash=(6, 6))

        y_cc = bot - H * soc_cc / 100.0
        cv.create_line(left - 12, y_cc, right + 12, y_cc, fill="#e2e8f0", width=2, dash=(4, 3))
        cv.create_text(right + 16, y_cc, text=f"Coulomb {soc_cc:.0f} %", anchor="w",
                       fill="#cbd5e1", font=("Segoe UI", 8))

        cv.create_line(left, top, left, bot, fill="#475569", width=2)
        cv.create_line(right, top, right, bot, fill="#475569", width=2)
        cv.create_arc(left, bot - eh / 2, right, bot + eh / 2, start=180, extent=180,
                      style=tk.ARC, outline="#475569", width=2)
        cv.create_oval(left - 2, top - eh / 2 - 6, right + 2, top + eh / 2 - 6, fill="#262626", outline="#525252")
        cv.create_rectangle(left - 2, top - 6, right + 2, top + 2, fill="#262626", outline="")
        cv.create_oval(left - 2, top - eh / 2 + 2, right + 2, top + eh / 2 + 2, fill="#171717", outline="#404040")
        cv.create_oval(cx - 22, top - eh / 2 - 18, cx + 22, top - 2, fill="#3f3f46", outline="#71717a")
        cv.create_text(cx, top - eh / 2 - 26, text="+", fill=TXT2, font=("Segoe UI", 12, "bold"))

        cv.create_text(cx, (top + bot) / 2, text=f"{soc:.1f} %", fill="#ffffff",
                       font=("Segoe UI", 20, "bold"))
        cv.create_text(cx, (top + bot) / 2 + 24, text="SOC IA", fill="#e2e8f0", font=("Segoe UI", 9, "bold"))

        fx = right + 90
        fw = max(250, width - (fx - x0) - 20)
        y_top, y_bot = 32, h - 10
        cv.create_rectangle(fx, y_top, fx + fw, y_bot, fill=CARD, outline=BORDER)
        rows = [
            ("MESURES CAPTEURS", None, None),
            ("Tension (INA219)", f"{c['v']:.3f} V", TXT),
            ("Courant (INA219)", f"{c['i']:+.3f} A", TXT),
            ("Puissance", f"{abs(c['v'] * c['i']):.2f} W", TXT),
            ("Température (DHT22)", f"{c['t']:.1f} °C",
             ERR if c["t"] > 45 else (WARN if c["t"] > 40 else TXT)),
            ("ESTIMATIONS", None, None),
            ("SOC IA (FNN INT8)", f"{soc:.1f} %", col),
            ("SOC référence (Coulomb)", f"{soc_cc:.1f} %", TXT),
            ("Écart IA − référence", f"{soc - soc_cc:+.1f} pt", WARN if abs(soc - soc_cc) > 5 else OK),
            ("Charge débitée", f"{c['ah'] * 1000:.0f} mAh", TXT),
        ]
        state_h = 30
        step = max(15.0, (y_bot - y_top - state_h - 24) / len(rows))
        fs = 10 if step >= 22 else 9
        y = y_top + 16
        for label, val, vcol in rows:
            if val is None:
                cv.create_text(fx + 14, y, text=label, anchor="w", fill=TXT2, font=("Segoe UI", 8, "bold"))
            else:
                cv.create_text(fx + 14, y, text=label, anchor="w", fill=TXT2, font=("Segoe UI", fs))
                cv.create_text(fx + fw - 14, y, text=val, anchor="e", fill=vcol, font=("Consolas", fs + 1, "bold"))
            y += step
        sy = y_bot - state_h - 8
        cv.create_rectangle(fx + 10, sy, fx + fw - 10, sy + state_h, fill=_shade(c["state_color"], 0.30),
                            outline=c["state_color"])
        cv.create_text(fx + fw / 2, sy + state_h / 2, text=c["state"], fill=_shade(c["state_color"], 1.35),
                       font=("Segoe UI", 9, "bold"))
