import argparse
import csv
import math
import os
import queue
import socket
import threading
from collections import deque
from datetime import datetime

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from bms_agent import BmsAgent, BmsDataStore
from volta_chat_panel import VoltaChatMixin
from simulateur_bms import SimulatedBMSState
from cell_view_3d import CellView3D

C_NOM_AH = 2.9
C_NOM_AS = C_NOM_AH * 3600.0

V_MIN_CRITIQUE = 3.0
V_MAX_CRITIQUE = 4.25
T_MAX_CRITIQUE = 45.0

MAX_POINTS = 600
PLOT_REFRESH_EVERY_N_TICKS = 2

BG_APP = "#0b1120"
BG_HEADER = "#070c17"
BG_CARD = "#111c33"
BG_TILE = "#182644"
BG_PLOT_AX = "#121d33"
BORDER_SUBTLE = "#243454"
GRID_COLOR = "#253552"

TXT_PRIMARY = "#f8fafc"
TXT_SECONDARY = "#94a3b8"
TXT_MUTED = "#64748b"

ACCENT_C1 = "#34d399"
ACCENT_C1_DARK = "#059669"
ACCENT_C2 = "#38bdf8"
ACCENT_C2_DARK = "#0284c7"

COLOR_OK = "#10b981"
COLOR_WARN = "#f59e0b"
COLOR_ERR = "#f43f5e"
COLOR_TEMP1 = "#fb7185"
COLOR_TEMP2 = "#fbbf24"

ALARM_BITS = ((1, "SOUS-TENSION"), (2, "SURTENSION"), (4, "SURCHAUFFE"), (8, "SURINTENSITÉ"),
              (16, "INA219 PERDU"), (32, "CAPTEUR TEMP. (DHT22) PERDU"), (64, "MESURE FIGÉE"), (128, "TEMP. BASSE"))

def alarm_names(mask):
    return ", ".join(n for b, n in ALARM_BITS if mask & b) or "-"

OCV_TABLE = ((3.00, 0.00), (3.30, 0.05), (3.50, 0.10), (3.60, 0.20), (3.70, 0.35), (3.80, 0.50),
             (3.90, 0.62), (4.00, 0.75), (4.10, 0.88), (4.20, 1.00))

def ocv_soc(v):
    if v <= OCV_TABLE[0][0]:
        return 0.0
    for (v0, s0), (v1, s1) in zip(OCV_TABLE, OCV_TABLE[1:]):
        if v <= v1:
            return s0 + (s1 - s0) * (v - v0) / (v1 - v0)
    return 1.0

def parse_stat(line):
    p = line.split(",")
    if len(p) != 11 or p[0] != "$STAT":
        return None
    try:
        return {"ms": int(p[1]), "mode": int(p[2]),
                "warn": (int(p[3]), int(p[6])), "fault": (int(p[4]), int(p[7])),
                "load": (int(p[5]), int(p[8])), "soct": (float(p[9]), float(p[10]))}
    except ValueError:
        return None

class BMSDashboardApp(VoltaChatMixin):
    def __init__(self, root, auto_demo: bool = False):
        self.root = root
        self.root.title("Smart BMS 2 Cellules — Supervision Temps Réel & Estimation SOC IA (ENIT)")
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{min(1380, sw - 40)}x{min(900, sh - 90)}+10+10")
        self.root.minsize(min(1100, sw - 40), min(640, sh - 90))
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.root.configure(bg=BG_APP)

        self._configure_styles()

        self.store = BmsDataStore()
        self.agent = BmsAgent(self.store)

        self.sock = None
        self.is_connected = False
        self.is_demo = False
        self.demo_sim = SimulatedBMSState()
        self.demo_speed = 15.0
        self.rx_thread = None
        self.stop_event = threading.Event()
        self.data_queue = queue.Queue()

        self.is_recording = False
        self.csv_file = None
        self.csv_writer = None
        self.recorded_samples = 0

        self.total_frames = 0
        self.tick_counter = 0
        self.sq_err_sum = [0.0, 0.0]
        self.sq_err_count = 0

        self.telemetry = {
            "tick_ms": 0, "time_s": 0.0,
            "v1": 0.0, "i1": 0.0, "t1": 25.0, "soc1_fnn": 0.0, "soc1_cc": 1.0,
            "v2": 0.0, "i2": 0.0, "t2": 25.0, "soc2_fnn": 0.0, "soc2_cc": 1.0,
            "ah1": 0.0, "ah2": 0.0,
        }
        self.view3d_counter = 0

        self.cc_initialized = False
        self.last_timestamp_s = None
        self.last_stat = None
        self.source_tag = ""
        self.cc_wait_frames = 0
        self.last_ack = ""

        self.buf_time = deque(maxlen=MAX_POINTS)
        self.buf_v1 = deque(maxlen=MAX_POINTS)
        self.buf_v2 = deque(maxlen=MAX_POINTS)
        self.buf_i1 = deque(maxlen=MAX_POINTS)
        self.buf_i2 = deque(maxlen=MAX_POINTS)
        self.buf_t1 = deque(maxlen=MAX_POINTS)
        self.buf_t2 = deque(maxlen=MAX_POINTS)
        self.buf_soc1_fnn = deque(maxlen=MAX_POINTS)
        self.buf_soc1_cc = deque(maxlen=MAX_POINTS)
        self.buf_soc2_fnn = deque(maxlen=MAX_POINTS)
        self.buf_soc2_cc = deque(maxlen=MAX_POINTS)

        self._build_gui()

        if auto_demo:
            self._start_demo()

        self.root.after(100, self._update_loop)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self):
        self.style = ttk.Style()
        self.style.theme_use("clam")

        self.style.configure("Dark.TEntry", fieldbackground=BG_TILE, foreground=TXT_PRIMARY, insertcolor=TXT_PRIMARY)
        self.style.configure("Dark.TCombobox", fieldbackground=BG_TILE, background=BG_CARD, foreground=TXT_PRIMARY)

        for style_name, color in (
            ("Cell1.Horizontal.TProgressbar", ACCENT_C1),
            ("Cell2.Horizontal.TProgressbar", ACCENT_C2),
        ):
            self.style.configure(
                style_name,
                troughcolor=BG_TILE,
                background=color,
                bordercolor=BORDER_SUBTLE,
                lightcolor=color,
                darkcolor=color,
                thickness=14,
            )

    @staticmethod
    def _make_btn(parent, text, command, bg=BG_TILE, fg=TXT_PRIMARY, active_bg="#24385f"):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=TXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )

    def _build_gui(self):
        header = tk.Frame(self.root, bg=BG_HEADER, height=58, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        header.pack(fill=tk.X, padx=12, pady=(10, 6))
        header.pack_propagate(False)

        title_box = tk.Frame(header, bg=BG_HEADER)
        title_box.pack(side=tk.LEFT, padx=14, pady=6)

        tk.Label(
            title_box,
            text="SMART BMS  |  SUPERVISION 2 CELLULES LI-ION",
            bg=BG_HEADER,
            fg=TXT_PRIMARY,
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="Estimation SOC Temps Réel par Réseau de Neurones INT8 & Coulomb Counting — ENIT",
            bg=BG_HEADER,
            fg=TXT_SECONDARY,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        status_box = tk.Frame(header, bg=BG_HEADER)
        status_box.pack(side=tk.RIGHT, padx=14)

        self.lbl_elapsed = tk.Label(
            status_box, text="⏱ 00:00:00", bg=BG_TILE, fg=TXT_PRIMARY, font=("Consolas", 10, "bold"), padx=10, pady=4
        )
        self.lbl_elapsed.pack(side=tk.LEFT, padx=5)

        self.lbl_frames = tk.Label(
            status_box, text="10 Hz  |  0 trames", bg=BG_TILE, fg=TXT_SECONDARY, font=("Consolas", 10), padx=10, pady=4
        )
        self.lbl_frames.pack(side=tk.LEFT, padx=5)

        self.lbl_status = tk.Label(
            status_box, text="● DÉCONNECTÉ", bg="#2c121b", fg=COLOR_ERR, font=("Segoe UI", 10, "bold"), padx=12, pady=4
        )
        self.lbl_status.pack(side=tk.LEFT, padx=(5, 0))

        toolbar = tk.Frame(self.root, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        toolbar.pack(fill=tk.X, padx=12, pady=(0, 6))

        net_grp = tk.Frame(toolbar, bg=BG_CARD)
        net_grp.pack(side=tk.LEFT, padx=10, pady=7)

        tk.Label(net_grp, text="IP", bg=BG_CARD, fg=TXT_SECONDARY, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.entry_ip = tk.Entry(
            net_grp, width=13, bg=BG_TILE, fg=TXT_PRIMARY, insertbackground=TXT_PRIMARY,
            relief="flat", font=("Consolas", 10), bd=4
        )
        self.entry_ip.insert(0, "127.0.0.1")
        self.entry_ip.pack(side=tk.LEFT, padx=(0, 8))

        tk.Label(net_grp, text="Port", bg=BG_CARD, fg=TXT_SECONDARY, font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        self.entry_port = tk.Entry(
            net_grp, width=6, bg=BG_TILE, fg=TXT_PRIMARY, insertbackground=TXT_PRIMARY,
            relief="flat", font=("Consolas", 10), bd=4
        )
        self.entry_port.insert(0, "5000")
        self.entry_port.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_connect = self._make_btn(net_grp, "Connecter", self._toggle_connection, bg="#1d4ed8", active_bg="#2563eb")
        self.btn_connect.pack(side=tk.LEFT, padx=3)

        self._make_btn(
            net_grp, "Simulateur", lambda: self._set_preset("127.0.0.1", "5000")
        ).pack(side=tk.LEFT, padx=3)

        self._make_btn(
            net_grp, "Banc USB", lambda: self._set_preset("127.0.0.1", "5001")
        ).pack(side=tk.LEFT, padx=3)

        self._make_btn(net_grp, "CLEAR", lambda: self._send_command("CLEAR"),
                       bg="#7c2d12", active_bg="#9a3412").pack(side=tk.LEFT, padx=(10, 3))
        self._make_btn(net_grp, "RESET BMS", lambda: self._send_command("RESET"),
                       bg="#3f3f46", active_bg="#52525b").pack(side=tk.LEFT, padx=3)

        tk.Frame(toolbar, bg=BORDER_SUBTLE, width=1).pack(side=tk.LEFT, fill=tk.Y, padx=6, pady=6)

        demo_grp = tk.Frame(toolbar, bg=BG_CARD)
        demo_grp.pack(side=tk.LEFT, padx=6, pady=7)

        self.btn_demo = self._make_btn(
            demo_grp, "▶ Démo Sans Réseau", self._toggle_demo, bg="#0369a1", active_bg="#0284c7"
        )
        self.btn_demo.pack(side=tk.LEFT, padx=3)

        tk.Label(demo_grp, text="Vitesse :", bg=BG_CARD, fg=TXT_SECONDARY, font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(6, 2))
        self.speed_var = tk.StringVar(value="x15")
        self.combo_speed = ttk.Combobox(
            demo_grp, textvariable=self.speed_var, values=("x1", "x5", "x15", "x30"), width=4, state="readonly"
        )
        self.combo_speed.pack(side=tk.LEFT, padx=2)
        self.combo_speed.bind("<<ComboboxSelected>>", self._on_speed_change)

        right_grp = tk.Frame(toolbar, bg=BG_CARD)
        right_grp.pack(side=tk.RIGHT, padx=10, pady=7)

        self.lbl_record_info = tk.Label(
            right_grp, text="CSV : Inactif", bg=BG_CARD, fg=TXT_SECONDARY, font=("Segoe UI", 9), padx=6
        )
        self.lbl_record_info.pack(side=tk.LEFT, padx=4)

        self.btn_record = self._make_btn(
            right_grp, "● Enregistrer CSV", self._toggle_recording, bg="#065f46", active_bg="#047857"
        )
        self.btn_record.pack(side=tk.LEFT, padx=3)

        self._make_btn(right_grp, "📷 Capture PNG", self._export_png).pack(side=tk.LEFT, padx=3)
        self._make_btn(right_grp, "Effacer", self._clear_plots).pack(side=tk.LEFT, padx=3)
        self.btn_chat_toggle = self._make_btn(
            right_grp, "🤖 Volta", self._toggle_chat_panel, bg="#4338ca", active_bg="#4f46e5"
        )
        self.btn_chat_toggle.pack(side=tk.LEFT, padx=(6, 0))

        self.banner_alert = tk.Label(
            self.root,
            text="✓  SÉCURITÉ : SYSTÈME NORMAL — PLAGE NOMINALE (3.00 V – 4.25 V  |  T < 45.0 °C)",
            bg="#064e3b",
            fg="#6ee7b7",
            font=("Segoe UI", 10, "bold"),
            pady=5,
        )
        self.banner_alert.pack(fill=tk.X, padx=12, pady=(0, 6))

        main_area = tk.Frame(self.root, bg=BG_APP)
        main_area.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))

        left_area = tk.Frame(main_area, bg=BG_APP)
        left_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        cards_frame = tk.Frame(left_area, bg=BG_APP)
        cards_frame.pack(fill=tk.X, pady=(0, 6))
        self.cards_frame = cards_frame

        self.c1_ui = self._create_cell_card(
            cards_frame, "CELLULE 1  •  18650 (verte)", ACCENT_C1, "Cell1.Horizontal.TProgressbar", padx=(0, 6)
        )
        self.c2_ui = self._create_cell_card(
            cards_frame, "CELLULE 2  •  18650 (bleue)", ACCENT_C2, "Cell2.Horizontal.TProgressbar", padx=(6, 0)
        )

        self.style.configure("Dark.TNotebook", background=BG_APP, borderwidth=0)
        self.style.configure("Dark.TNotebook.Tab", background=BG_TILE, foreground=TXT_SECONDARY,
                             padding=(14, 5), font=("Segoe UI", 9, "bold"))
        self.style.map("Dark.TNotebook.Tab", background=[("selected", "#0f766e")],
                       foreground=[("selected", TXT_PRIMARY)])
        self.tabs = ttk.Notebook(left_area, style="Dark.TNotebook")
        self.tabs.pack(fill=tk.BOTH, expand=True)

        plot_wrap = tk.Frame(self.tabs, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        self.tabs.add(plot_wrap, text="📈  Courbes temps réel")
        self.view3d = CellView3D(self.tabs)
        self.tabs.add(self.view3d, text="🔋  Vue 3D cellules")
        self.tabs.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.fig = Figure(figsize=(10, 5.8), dpi=100, facecolor=BG_APP)
        self.ax_v = self.fig.add_subplot(2, 2, 1)
        self.ax_i = self.fig.add_subplot(2, 2, 2)
        self.ax_t = self.fig.add_subplot(2, 2, 3)
        self.ax_soc = self.fig.add_subplot(2, 2, 4)

        self.fig.subplots_adjust(left=0.065, right=0.975, top=0.93, bottom=0.09, hspace=0.38, wspace=0.18)

        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_wrap)
        self.canvas.get_tk_widget().configure(bg=BG_APP, highlightthickness=0)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        self._init_plots()
        self._build_chat_panel(main_area)

    def _create_cell_card(self, parent, title, accent, pb_style, padx):
        card = tk.Frame(parent, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=padx)

        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill=tk.X, padx=12, pady=(8, 4))
        tk.Frame(hdr, bg=accent, width=4, height=16).pack(side=tk.LEFT, padx=(0, 8))
        tk.Label(hdr, text=title, bg=BG_CARD, fg=TXT_PRIMARY, font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)

        body = tk.Frame(card, bg=BG_CARD)
        body.pack(fill=tk.X, padx=12, pady=(2, 10))

        left = tk.Frame(body, bg=BG_CARD)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14))

        lbl_soc = tk.Label(left, text="--.- %", bg=BG_CARD, fg=accent, font=("Segoe UI", 26, "bold"))
        lbl_soc.pack(anchor="w")

        pb = ttk.Progressbar(left, orient="horizontal", length=210, mode="determinate", maximum=100, style=pb_style)
        pb.pack(anchor="w", pady=(2, 5))

        lbl_cc = tk.Label(
            left, text="Coulomb C. : --.- %  (Δ --)", bg=BG_CARD, fg=TXT_SECONDARY, font=("Consolas", 9)
        )
        lbl_cc.pack(anchor="w")

        lbl_rmse = tk.Label(
            left, text="RMSE Session : --.- %", bg=BG_CARD, fg=TXT_MUTED, font=("Consolas", 9)
        )
        lbl_rmse.pack(anchor="w")

        lbl_prot = tk.Label(
            left, text="Protection : --", bg=BG_CARD, fg=TXT_MUTED, font=("Consolas", 9, "bold")
        )
        lbl_prot.pack(anchor="w", pady=(3, 0))

        right = tk.Frame(body, bg=BG_CARD)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        right.columnconfigure(0, weight=1)
        right.columnconfigure(1, weight=1)

        tiles = {}
        specs = (
            ("v", "TENSION", "--.--- V", 0, 0),
            ("i", "COURANT", "--.--- A", 0, 1),
            ("p", "PUISSANCE", "--.-- W", 1, 0),
            ("t", "TEMPÉRATURE", "--.- °C", 1, 1),
        )
        for key, label, init_val, r, c in specs:
            tile = tk.Frame(right, bg=BG_TILE, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
            tile.grid(row=r, column=c, sticky="nsew", padx=4, pady=3)
            tk.Label(tile, text=label, bg=BG_TILE, fg=TXT_MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=8, pady=(4, 0))
            val_lbl = tk.Label(tile, text=init_val, bg=BG_TILE, fg=TXT_PRIMARY, font=("Consolas", 12, "bold"))
            val_lbl.pack(anchor="w", padx=8, pady=(0, 5))
            tiles[key] = val_lbl

        return {
            "lbl_soc": lbl_soc,
            "pb": pb,
            "pb_style": pb_style,
            "lbl_cc": lbl_cc,
            "lbl_rmse": lbl_rmse,
            "lbl_prot": lbl_prot,
            "lbl_v": tiles["v"],
            "lbl_i": tiles["i"],
            "lbl_p": tiles["p"],
            "lbl_t": tiles["t"],
        }

    def _style_axis(self, ax, title, ylabel):
        ax.set_facecolor(BG_PLOT_AX)
        ax.set_title(title, color=TXT_PRIMARY, fontsize=10, fontweight="bold", pad=8)
        ax.set_xlabel("Temps (s)", color=TXT_SECONDARY, fontsize=8.5)
        ax.set_ylabel(ylabel, color=TXT_SECONDARY, fontsize=8.5)
        ax.tick_params(colors=TXT_SECONDARY, labelsize=8)
        ax.grid(True, linestyle="--", alpha=0.45, color=GRID_COLOR)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(BORDER_SUBTLE)
        ax.spines["bottom"].set_color(BORDER_SUBTLE)

    def _init_plots(self):
        self._style_axis(self.ax_v, "Tensions Cellules (V)", "Tension (V)")
        self.line_v1, = self.ax_v.plot([], [], label="Cellule 1 (V1)", color=ACCENT_C1, lw=1.8)
        self.line_v2, = self.ax_v.plot([], [], label="Cellule 2 (V2)", color=ACCENT_C2, lw=1.8)
        self.ax_v.axhline(V_MIN_CRITIQUE, color=COLOR_ERR, linestyle=":", lw=1.3, label="Seuil min 3.0 V", alpha=0.85)
        leg_v = self.ax_v.legend(loc="upper right", fontsize=7.8, facecolor=BG_CARD, edgecolor=BORDER_SUBTLE, labelcolor=TXT_PRIMARY)
        leg_v.get_frame().set_alpha(0.9)

        self._style_axis(self.ax_i, "Courants de Décharge (A)", "Courant (A)")
        self.line_i1, = self.ax_i.plot([], [], label="Cellule 1 (I1)", color=ACCENT_C1, lw=1.7)
        self.line_i2, = self.ax_i.plot([], [], label="Cellule 2 (I2)", color=ACCENT_C2, lw=1.7)
        leg_i = self.ax_i.legend(loc="lower right", fontsize=7.8, facecolor=BG_CARD, edgecolor=BORDER_SUBTLE, labelcolor=TXT_PRIMARY)
        leg_i.get_frame().set_alpha(0.9)

        self._style_axis(self.ax_t, "Températures de Surface (°C)", "Température (°C)")
        self.line_t1, = self.ax_t.plot([], [], label="Cellule 1 (T1)", color=COLOR_TEMP1, lw=1.8)
        self.line_t2, = self.ax_t.plot([], [], label="Cellule 2 (T2)", color=COLOR_TEMP2, lw=1.8)
        self.ax_t.axhline(T_MAX_CRITIQUE, color=COLOR_ERR, linestyle=":", lw=1.3, label="Seuil max 45 °C", alpha=0.85)
        leg_t = self.ax_t.legend(loc="upper left", fontsize=7.8, facecolor=BG_CARD, edgecolor=BORDER_SUBTLE, labelcolor=TXT_PRIMARY)
        leg_t.get_frame().set_alpha(0.9)

        self._style_axis(self.ax_soc, "Comparaison SOC (%) — IA INT8 vs Coulomb Counting", "SOC (%)")
        self.ax_soc.set_ylim(-2, 105)
        self.line_soc1_fnn, = self.ax_soc.plot([], [], label="C1 IA (FNN INT8)", color=ACCENT_C1, lw=2.1)
        self.line_soc1_cc, = self.ax_soc.plot([], [], label="C1 Coulomb C.", color="#bae6fd", linestyle="--", lw=1.2)
        self.line_soc2_fnn, = self.ax_soc.plot([], [], label="C2 IA (FNN INT8)", color=ACCENT_C2, lw=2.1)
        self.line_soc2_cc, = self.ax_soc.plot([], [], label="C2 Coulomb C.", color="#bbf7d0", linestyle="--", lw=1.2)
        leg_s = self.ax_soc.legend(loc="upper right", fontsize=7.3, ncol=2, facecolor=BG_CARD, edgecolor=BORDER_SUBTLE, labelcolor=TXT_PRIMARY)
        leg_s.get_frame().set_alpha(0.9)

        self.canvas.draw()

    def _set_preset(self, ip, port):
        self.entry_ip.delete(0, tk.END)
        self.entry_ip.insert(0, ip)
        self.entry_port.delete(0, tk.END)
        self.entry_port.insert(0, port)

    def _on_speed_change(self, _event=None):
        val = self.speed_var.get().lstrip("x")
        try:
            self.demo_speed = float(val)
        except ValueError:
            self.demo_speed = 15.0

    def _clear_plots(self):
        self._reset_session_buffers()
        self._update_plots()
        self.lbl_frames.config(text="10 Hz  |  0 trames")
        self.lbl_elapsed.config(text="⏱ 00:00:00")

    def _reset_session_buffers(self):
        self.store.reset()
        self.cc_initialized = False
        self.last_timestamp_s = None
        self.cc_wait_frames = 0
        self.last_stat = None
        self.total_frames = 0
        self.sq_err_sum = [0.0, 0.0]
        self.sq_err_count = 0
        self.telemetry["ah1"] = 0.0
        self.telemetry["ah2"] = 0.0
        for buf in (
            self.buf_time, self.buf_v1, self.buf_v2,
            self.buf_i1, self.buf_i2, self.buf_t1, self.buf_t2,
            self.buf_soc1_fnn, self.buf_soc1_cc,
            self.buf_soc2_fnn, self.buf_soc2_cc,
        ):
            buf.clear()

    def _toggle_demo(self):
        if not self.is_demo:
            self._start_demo()
        else:
            self._stop_demo()

    def _start_demo(self):
        if self.is_connected:
            self._disconnect()
        self._on_speed_change()
        self._reset_session_buffers()
        self.demo_sim.reset()
        self.is_demo = True
        self.store.source = "démo locale"
        self.btn_demo.config(text="■ Arrêter Démo", bg="#9a3412", activebackground="#c2410c")
        self.lbl_status.config(text="● DÉMO LOCALE (SANS RÉSEAU)", bg="#0c2d48", fg=ACCENT_C1)

    def _stop_demo(self):
        self.is_demo = False
        self.btn_demo.config(text="▶ Démo Sans Réseau", bg="#0369a1", activebackground="#0284c7")
        if not self.is_connected:
            self.lbl_status.config(text="● DÉCONNECTÉ", bg="#2c121b", fg=COLOR_ERR)

    def _toggle_connection(self):
        if not self.is_connected:
            if self.is_demo:
                self._stop_demo()
            host = self.entry_ip.get().strip()
            try:
                port = int(self.entry_port.get().strip())
            except ValueError:
                messagebox.showerror("Port invalide", "Veuillez saisir un numéro de port TCP valide (ex: 5000).")
                return
            self._connect(host, port)
        else:
            self._disconnect()

    def _connect(self, host, port):
        self.lbl_status.config(text="● CONNEXION...", bg="#451a03", fg=COLOR_WARN)
        self.root.update_idletasks()

        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(3.0)
            self.sock.connect((host, port))
            self.sock.settimeout(None)

            self._reset_session_buffers()
            self.source_tag = ""
            while not self.data_queue.empty():
                self.data_queue.get_nowait()

            self.is_connected = True
            self.store.source = f"{host}:{port}"
            self.stop_event.clear()
            self.lbl_status.config(text=f"● CONNECTÉ ({host}:{port})", bg="#064e3b", fg=COLOR_OK)
            self.btn_connect.config(text="Déconnecter", bg="#991b1b", activebackground="#b91c1c")

            self.rx_thread = threading.Thread(target=self._rx_worker, daemon=True)
            self.rx_thread.start()

        except Exception as e:
            self.lbl_status.config(text="● ÉCHEC CONNEXION", bg="#2c121b", fg=COLOR_ERR)
            messagebox.showerror("Erreur de connexion", f"Impossible de joindre {host}:{port} :\n{e}")
            if self.sock:
                self.sock.close()
                self.sock = None

    def _disconnect(self):
        self.stop_event.set()
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            self.sock.close()
            self.sock = None

        self.is_connected = False
        if not self.is_demo:
            self.lbl_status.config(text="● DÉCONNECTÉ", bg="#2c121b", fg=COLOR_ERR)
        self.btn_connect.config(text="Connecter", bg="#1d4ed8", activebackground="#2563eb")

    def _rx_worker(self):
        rx_buffer = ""
        while not self.stop_event.is_set():
            try:
                chunk = self.sock.recv(1024).decode("ascii", errors="ignore")
                if not chunk:
                    break
                rx_buffer += chunk

                while "\n" in rx_buffer:
                    line, rx_buffer = rx_buffer.split("\n", 1)
                    line = line.strip()
                    if line.startswith("$DATA,"):
                        self.data_queue.put(line)
                    elif line.startswith("$STAT,"):
                        st = parse_stat(line)
                        if st is not None:
                            self.last_stat = st
                    elif line.startswith("#ACK,"):
                        self.last_ack = line
                    elif line.startswith("#SOURCE,"):
                        self.source_tag = line.split(",", 1)[1].strip()
            except Exception:
                break

        self.root.after(0, self._handle_disconnect)

    def _send_command(self, cmd):
        if not (self.is_connected and self.sock):
            messagebox.showinfo("Non connecté", "Connectez-vous au BMS avant d'envoyer une commande.")
            return
        try:
            self.sock.sendall((cmd + "\n").encode("ascii"))
        except OSError as e:
            messagebox.showerror("Envoi impossible", str(e))

    def _handle_disconnect(self):
        if self.is_connected:
            self._disconnect()
            messagebox.showwarning("Déconnexion", "La liaison avec le BMS / simulateur a été interrompue.")

    def _toggle_recording(self):
        if not self.is_recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self, directory=None):
        base_dir = directory or os.path.dirname(os.path.abspath(__file__))
        os.makedirs(os.path.join(base_dir, "logs"), exist_ok=True)
        filename = os.path.join(base_dir, "logs", f"log_bms_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        try:
            self.csv_file = open(filename, "w", newline="", encoding="utf-8")
            self.csv_writer = csv.writer(self.csv_file)
            self.csv_writer.writerow([
                "timestamp_ms", "time_sec",
                "V1_V", "I1_A", "T1_C", "SOC1_FNN_pct", "SOC1_Coulomb_pct",
                "V2_V", "I2_A", "T2_C", "SOC2_FNN_pct", "SOC2_Coulomb_pct",
            ])
            self.is_recording = True
            self.recorded_samples = 0
            self.btn_record.config(text="■ Arrêter CSV", bg="#991b1b", activebackground="#b91c1c")
            self.lbl_record_info.config(text=f"CSV : {os.path.basename(filename)}", fg=ACCENT_C1)
        except Exception as e:
            messagebox.showerror("Erreur CSV", f"Impossible d'ouvrir le fichier CSV :\n{e}")

    def _stop_recording(self):
        self.is_recording = False
        if self.csv_file:
            self.csv_file.close()
            self.csv_file = None
            self.csv_writer = None
        self.btn_record.config(text="● Enregistrer CSV", bg="#065f46", activebackground="#047857")
        self.lbl_record_info.config(text=f"CSV sauvegardé ({self.recorded_samples} éch.)", fg=COLOR_OK)

    def _export_png(self):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        os.makedirs(os.path.join(base_dir, "logs"), exist_ok=True)
        out_path = os.path.join(base_dir, "logs", f"capture_bms_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
        self.fig.savefig(out_path, dpi=150, facecolor=self.fig.get_facecolor())
        self.lbl_record_info.config(text=f"PNG : {os.path.basename(out_path)}", fg=ACCENT_C2)

    def _update_loop(self):
        self._poll_agent_events()
        new_data = False
        if self.is_demo:
            line = self.demo_sim.next_frame(0.1 * self.demo_speed).strip()
            if self._parse_telemetry(line):
                new_data = True

        while not self.data_queue.empty():
            line = self.data_queue.get_nowait()
            if self._parse_telemetry(line):
                new_data = True

        self.tick_counter += 1
        if new_data:
            self._refresh_widgets()
            if self.tick_counter % PLOT_REFRESH_EVERY_N_TICKS == 0:
                self._update_plots()

        self.root.after(100, self._update_loop)

    def _parse_telemetry(self, line):
        parts = line.split(",")
        if len(parts) != 10 or parts[0] != "$DATA":
            return False

        try:
            tick_ms = int(parts[1])
            v1 = float(parts[2])
            i1 = float(parts[3])
            t1 = float(parts[4])
            soc1_fnn = float(parts[5])

            v2 = float(parts[6])
            i2 = float(parts[7])
            t2 = float(parts[8])
            soc2_fnn = float(parts[9])

            t_sec = tick_ms / 1000.0

            if not self.cc_initialized:
                st = self.last_stat
                if st is not None and st["mode"] == 0 and st["soct"][0] >= 0.0:
                    self.telemetry["soc1_cc"], self.telemetry["soc2_cc"] = st["soct"]
                    self.cc_initialized = True
                elif st is not None and st["mode"] == 1:
                    self.telemetry["soc1_cc"] = ocv_soc(v1) if abs(i1) < 0.05 else soc1_fnn
                    self.telemetry["soc2_cc"] = ocv_soc(v2) if abs(i2) < 0.05 else soc2_fnn
                    self.cc_initialized = True
                else:
                    self.telemetry["soc1_cc"] = soc1_fnn
                    self.telemetry["soc2_cc"] = soc2_fnn
                    self.cc_wait_frames += 1
                    if self.cc_wait_frames >= 5 or (st is not None and st["mode"] == 1):
                        self.cc_initialized = True
                self.last_timestamp_s = t_sec
            else:
                dt = t_sec - self.last_timestamp_s
                if 0.0 < dt < 5.0:
                    self.telemetry["soc1_cc"] = max(0.0, min(1.0, self.telemetry["soc1_cc"] + (i1 * dt) / C_NOM_AS))
                    self.telemetry["soc2_cc"] = max(0.0, min(1.0, self.telemetry["soc2_cc"] + (i2 * dt) / C_NOM_AS))
                    self.telemetry["ah1"] += max(0.0, -i1) * dt / 3600.0
                    self.telemetry["ah2"] += max(0.0, -i2) * dt / 3600.0
                self.last_timestamp_s = t_sec

            self.telemetry.update({
                "tick_ms": tick_ms, "time_s": t_sec,
                "v1": v1, "i1": i1, "t1": t1, "soc1_fnn": soc1_fnn,
                "v2": v2, "i2": i2, "t2": t2, "soc2_fnn": soc2_fnn,
            })

            self.store.on_frame(self.telemetry, self.last_stat)
            self.total_frames += 1
            err1_pct = (soc1_fnn - self.telemetry["soc1_cc"]) * 100.0
            err2_pct = (soc2_fnn - self.telemetry["soc2_cc"]) * 100.0
            self.sq_err_sum[0] += err1_pct * err1_pct
            self.sq_err_sum[1] += err2_pct * err2_pct
            self.sq_err_count += 1

            self.buf_time.append(t_sec)
            self.buf_v1.append(v1)
            self.buf_v2.append(v2)
            self.buf_i1.append(i1)
            self.buf_i2.append(i2)
            self.buf_t1.append(t1)
            self.buf_t2.append(t2)
            self.buf_soc1_fnn.append(soc1_fnn * 100.0)
            self.buf_soc1_cc.append(self.telemetry["soc1_cc"] * 100.0)
            self.buf_soc2_fnn.append(soc2_fnn * 100.0)
            self.buf_soc2_cc.append(self.telemetry["soc2_cc"] * 100.0)

            if self.is_recording and self.csv_writer:
                self.csv_writer.writerow([
                    tick_ms, f"{t_sec:.3f}",
                    f"{v1:.4f}", f"{i1:.4f}", f"{t1:.2f}", f"{soc1_fnn * 100:.2f}", f"{self.telemetry['soc1_cc'] * 100:.2f}",
                    f"{v2:.4f}", f"{i2:.4f}", f"{t2:.2f}", f"{soc2_fnn * 100:.2f}", f"{self.telemetry['soc2_cc'] * 100:.2f}",
                ])
                self.recorded_samples += 1
                if self.recorded_samples % 10 == 0:
                    self.lbl_record_info.config(text=f"CSV actif : {self.recorded_samples} éch.")

            return True

        except ValueError:
            return False

    @staticmethod
    def _soc_color(soc_pct):
        if soc_pct > 50.0:
            return COLOR_OK
        if soc_pct >= 20.0:
            return COLOR_WARN
        return COLOR_ERR

    @staticmethod
    def _format_elapsed(total_s):
        sec = max(0, int(total_s))
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        return f"⏱ {h:02d}:{m:02d}:{s:02d}"

    def _refresh_cell_card(self, ui, v, i, t, soc_fnn, soc_cc, rmse):
        soc_pct = max(0.0, min(100.0, soc_fnn * 100.0))
        cc_pct = soc_cc * 100.0
        err_pct = soc_pct - cc_pct
        color = self._soc_color(soc_pct)

        ui["lbl_soc"].config(text=f"{soc_pct:5.1f} %", fg=color)
        ui["pb"]["value"] = soc_pct
        self.style.configure(ui["pb_style"], background=color, lightcolor=color, darkcolor=color)
        ui["lbl_cc"].config(text=f"Coulomb C. : {cc_pct:5.1f} %  (Δ {err_pct:+.2f}%)")
        ui["lbl_rmse"].config(text=f"RMSE Session : {rmse:.2f} %")

        v_color = COLOR_ERR if (v < V_MIN_CRITIQUE or v > V_MAX_CRITIQUE) else TXT_PRIMARY
        t_color = COLOR_ERR if t > T_MAX_CRITIQUE else (COLOR_WARN if t > 38.0 else TXT_PRIMARY)

        ui["lbl_v"].config(text=f"{v:.3f} V", fg=v_color)
        ui["lbl_i"].config(text=f"{i:+.3f} A", fg=TXT_PRIMARY)
        ui["lbl_p"].config(text=f"{abs(v * i):.2f} W", fg=TXT_PRIMARY)
        ui["lbl_t"].config(text=f"{t:.1f} °C", fg=t_color)

    def _refresh_widgets(self):
        self.lbl_frames.config(text=f"10 Hz  |  {self.total_frames} trames")
        self.lbl_elapsed.config(text=self._format_elapsed(self.telemetry["time_s"]))

        rmse1 = math.sqrt(self.sq_err_sum[0] / self.sq_err_count) if self.sq_err_count else 0.0
        rmse2 = math.sqrt(self.sq_err_sum[1] / self.sq_err_count) if self.sq_err_count else 0.0

        self._refresh_cell_card(
            self.c1_ui,
            self.telemetry["v1"], self.telemetry["i1"], self.telemetry["t1"],
            self.telemetry["soc1_fnn"], self.telemetry["soc1_cc"], rmse1,
        )
        self._refresh_cell_card(
            self.c2_ui,
            self.telemetry["v2"], self.telemetry["i2"], self.telemetry["t2"],
            self.telemetry["soc2_fnn"], self.telemetry["soc2_cc"], rmse2,
        )

        self._refresh_view3d()

        alerts = []
        for idx, (vk, tk_key) in enumerate((("v1", "t1"), ("v2", "t2")), start=1):
            vv = self.telemetry[vk]
            tt = self.telemetry[tk_key]
            if vv < V_MIN_CRITIQUE:
                alerts.append(f"C{idx} SOUS-TENSION ({vv:.2f} V < {V_MIN_CRITIQUE:.1f} V)")
            if vv > V_MAX_CRITIQUE:
                alerts.append(f"C{idx} SURTENSION ({vv:.2f} V > {V_MAX_CRITIQUE:.2f} V)")
            if tt > T_MAX_CRITIQUE:
                alerts.append(f"C{idx} SURCHAUFFE ({tt:.1f} °C > {T_MAX_CRITIQUE:.0f} °C)")

        st = self.last_stat
        if st is not None:
            fw_alerts, fw_warns = [], []
            for c, ui in ((0, self.c1_ui), (1, self.c2_ui)):
                f, w, on = st["fault"][c], st["warn"][c], st["load"][c]
                cur = abs(self.telemetry["i1" if c == 0 else "i2"])
                if f:
                    txt = (f"RETIREZ LE CAVALIER J{c + 1}" if cur > 0.05 else f"cavalier J{c + 1} retiré") \
                          + "  |  défaut : " + alarm_names(f)
                else:
                    txt = ("décharge autorisée" if on else "non armée") + (
                        "  |  alerte : " + alarm_names(w) if w else "")
                ui["lbl_prot"].config(text="Protection : " + txt,
                                      fg=COLOR_ERR if f else (COLOR_WARN if w else COLOR_OK))
                if f:
                    fw_alerts.append(f"C{c + 1} {alarm_names(f)}"
                                     + (f" → RETIREZ J{c + 1}" if cur > 0.05 else f" (J{c + 1} retiré)"))
                elif w:
                    fw_warns.append(f"C{c + 1} {alarm_names(w)}")
            if fw_alerts:
                self.banner_alert.config(text="⛔  PROTECTION FIRMWARE : " + "  |  ".join(fw_alerts)
                                         + "  — bouton CLEAR une fois la cause disparue", bg="#7f1d1d", fg="#fecdd3")
                return
            if fw_warns:
                self.banner_alert.config(text="⚠  AVERTISSEMENT FIRMWARE : " + "  |  ".join(fw_warns),
                                         bg="#78350f", fg="#fde68a")
                return

        if alerts:
            self.banner_alert.config(
                text="⚠  ALERTE SÉCURITÉ : " + "  |  ".join(alerts) + "  — COUPER LA CHARGE/DÉCHARGE",
                bg="#7f1d1d",
                fg="#fecdd3",
            )
        else:
            self.banner_alert.config(
                text="✓  SÉCURITÉ : SYSTÈME NORMAL — PLAGE NOMINALE (3.00 V – 4.25 V  |  T < 45.0 °C)",
                bg="#064e3b",
                fg="#6ee7b7",
            )

    def _on_tab_changed(self, _event=None):
        if self.tabs.select() == str(self.view3d):
            self.cards_frame.pack_forget()
            self.view3d_counter = 2
        elif not self.cards_frame.winfo_ismapped():
            self.cards_frame.pack(fill=tk.X, pady=(0, 6), before=self.tabs)

    def _refresh_view3d(self):
        self.view3d_counter += 1
        if self.view3d_counter % 3 != 0:
            return
        try:
            if self.tabs.select() != str(self.view3d):
                return
        except tk.TclError:
            return
        st = self.last_stat
        if self.is_demo:
            src, src_col = "● Données SIMULÉES (démo locale du PC)", COLOR_WARN
        elif self.source_tag:
            src, src_col = f"● {self.source_tag} d'un fichier enregistré (pas en direct)", COLOR_WARN
        elif st is not None and st["mode"] == 1:
            src, src_col = "● Données RÉELLES : INA219 + DHT22 du banc", COLOR_OK
        elif st is not None and st["mode"] == 0:
            src, src_col = "● Données SIMULÉES par la carte (INA219 non détectés)", COLOR_WARN
        else:
            src, src_col = "● Source : flux TCP sans trame $STAT", TXT_SECONDARY
        tel = self.telemetry
        cells = []
        for c, (name, accent) in enumerate((("CELLULE 1", ACCENT_C1), ("CELLULE 2", ACCENT_C2))):
            k = str(c + 1)
            i = tel["i" + k]
            if st is not None and st["fault"][c]:
                state = (f"⛔ DÉFAUT {alarm_names(st['fault'][c])} → RETIREZ J{k}" if abs(i) > 0.05
                         else f"DÉFAUT {alarm_names(st['fault'][c])} · J{k} retiré")
                scol = COLOR_ERR
            elif st is not None and st["warn"][c]:
                state, scol = f"⚠ AVERTISSEMENT {alarm_names(st['warn'][c])}", COLOR_WARN
            elif i < -0.05:
                state, scol = f"⚡ DÉCHARGE EN COURS · J{k} en place", COLOR_OK
            else:
                state, scol = f"AU REPOS · J{k} retiré", TXT_SECONDARY
            cells.append({"name": name, "accent": accent, "soc": tel["soc" + k + "_fnn"],
                          "soc_cc": tel["soc" + k + "_cc"], "v": tel["v" + k], "i": i, "t": tel["t" + k],
                          "ah": tel["ah" + k], "state": state, "state_color": scol})
        self.view3d.update_view(cells, src, src_col)

    def _update_plots(self):
        if not self.buf_time:
            for line in (
                self.line_v1, self.line_v2, self.line_i1, self.line_i2,
                self.line_t1, self.line_t2,
                self.line_soc1_fnn, self.line_soc1_cc, self.line_soc2_fnn, self.line_soc2_cc,
            ):
                line.set_data([], [])
            self.canvas.draw_idle()
            return

        t = list(self.buf_time)

        self.line_v1.set_data(t, list(self.buf_v1))
        self.line_v2.set_data(t, list(self.buf_v2))
        self.ax_v.relim()
        self.ax_v.autoscale_view()

        self.line_i1.set_data(t, list(self.buf_i1))
        self.line_i2.set_data(t, list(self.buf_i2))
        self.ax_i.relim()
        self.ax_i.autoscale_view()

        self.line_t1.set_data(t, list(self.buf_t1))
        self.line_t2.set_data(t, list(self.buf_t2))
        self.ax_t.relim()
        self.ax_t.autoscale_view()

        self.line_soc1_fnn.set_data(t, list(self.buf_soc1_fnn))
        self.line_soc1_cc.set_data(t, list(self.buf_soc1_cc))
        self.line_soc2_fnn.set_data(t, list(self.buf_soc2_fnn))
        self.line_soc2_cc.set_data(t, list(self.buf_soc2_cc))
        self.ax_soc.set_xlim(min(t), max(t) + 1.0)

        self.canvas.draw_idle()

    def _on_close(self):
        self._stop_demo()
        self._disconnect()
        if self.is_recording:
            self._stop_recording()
        self.root.destroy()

def main():
    parser = argparse.ArgumentParser(description="Dashboard IHM Smart BMS 2 Cellules")
    parser.add_argument("--demo", action="store_true", help="Demarrer directement en mode demo sans reseau")
    args = parser.parse_args()

    root = tk.Tk()
    BMSDashboardApp(root, auto_demo=args.demo)
    root.mainloop()

if __name__ == "__main__":
    main()
