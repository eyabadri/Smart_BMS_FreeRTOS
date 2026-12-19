from __future__ import annotations

import queue
import re
import threading
import time
import tkinter as tk
from tkinter import messagebox

from bms_agent import alert_card_text

P_BG = "#0b1120"
P_CARD = "#111c33"
P_HDR = "#0a1428"
P_BOT = "#17243f"
P_USER = "#2563eb"
P_ALERT = "#3b0d16"
P_WARNC = "#3a2a0b"
P_OKC = "#0b3326"
P_TXT = "#f1f5f9"
P_MUTED = "#7c8aa5"
P_ACCENT = "#38bdf8"
P_GOLD = "#fbbf24"
P_OK = "#10b981"
P_WARN = "#f59e0b"
P_ERR = "#f43f5e"

CHIPS = (
    ("📊  État", "Quel est l'état des deux cellules ?"),
    ("🚨  Alertes", "Y a-t-il un défaut ou une alerte ?"),
    ("⏳  Autonomie", "Quelle autonomie reste-t-il ?"),
    ("🧠  IA vs CC", "Compare le réseau de neurones et le Coulomb counting."),
    ("📈  10 min", "Quelle est la tendance sur les 10 dernières minutes ?"),
    ("📝  Bilan", "Fais le bilan de l'essai."),
)
TOOL_LABELS = {"get_live_status": "mesures", "get_history": "historique", "get_alarm_events": "alarmes",
               "estimate_time_remaining": "autonomie", "compare_fnn_vs_coulomb": "IA vs CC",
               "get_session_summary": "bilan"}

class VoltaChatMixin:
    def _build_chat_panel(self, parent):
        self.chat_visible = True
        self.chat_busy = False
        self.chat_unread = 0
        self._typing_job = None
        self._last_ai_alert = 0.0
        self._pulse_on = False
        self._replies = queue.Queue()

        self.chat_panel = tk.Frame(parent, bg=P_CARD, width=390, highlightbackground="#243454", highlightthickness=1)
        self.chat_panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        self.chat_panel.pack_propagate(False)

        hdr = tk.Frame(self.chat_panel, bg=P_HDR, height=64)
        hdr.pack(fill=tk.X)
        hdr.pack_propagate(False)
        self.avatar = tk.Canvas(hdr, width=44, height=44, bg=P_HDR, highlightthickness=0)
        self.avatar.pack(side=tk.LEFT, padx=(12, 8), pady=10)
        self._draw_avatar(self.avatar, 44, glow=True)
        names = tk.Frame(hdr, bg=P_HDR)
        names.pack(side=tk.LEFT, fill=tk.Y, pady=10)
        tk.Label(names, text="Volta", bg=P_HDR, fg=P_TXT, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        st = tk.Frame(names, bg=P_HDR)
        st.pack(anchor="w")
        self.status_dot = tk.Canvas(st, width=10, height=10, bg=P_HDR, highlightthickness=0)
        self.status_dot.pack(side=tk.LEFT, pady=(2, 0))
        self.lbl_chat_mode = tk.Label(st, bg=P_HDR, fg=P_MUTED, font=("Segoe UI", 8))
        self.lbl_chat_mode.pack(side=tk.LEFT, padx=(5, 0))
        for txt, cmd, tip in (("🧹", self._clear_chat, "Nouvelle conversation"), ("🔑", self._show_key_help, "Clé Gemini")):
            b = tk.Label(hdr, text=txt, bg=P_HDR, fg=P_MUTED, font=("Segoe UI Emoji", 12), cursor="hand2", padx=6)
            b.pack(side=tk.RIGHT, padx=(0, 4))
            b.bind("<Button-1>", lambda _e, c=cmd: c())
            b.bind("<Enter>", lambda _e, w=b: w.config(fg=P_TXT))
            b.bind("<Leave>", lambda _e, w=b: w.config(fg=P_MUTED))
        tk.Frame(self.chat_panel, bg=P_ACCENT, height=2).pack(fill=tk.X)

        body = tk.Frame(self.chat_panel, bg=P_BG)
        body.pack(fill=tk.BOTH, expand=True)
        sb = tk.Scrollbar(body, width=10)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.chat_log = tk.Text(body, bg=P_BG, bd=0, highlightthickness=0, wrap=tk.WORD, padx=6, pady=8,
                                state=tk.DISABLED, cursor="arrow", yscrollcommand=sb.set)
        self.chat_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.config(command=self.chat_log.yview)
        self.chat_log.bind("<Configure>", lambda _e: self._rewrap_all())
        self._bubbles = []

        chips = tk.Frame(self.chat_panel, bg=P_CARD)
        chips.pack(fill=tk.X, padx=8, pady=(8, 4))
        for k, (lbl, prompt) in enumerate(CHIPS):
            c = tk.Label(chips, text=lbl, bg="#1b2a4a", fg="#cbd5e1", font=("Segoe UI", 9, "bold"),
                         padx=8, pady=5, cursor="hand2")
            c.grid(row=k // 3, column=k % 3, sticky="ew", padx=3, pady=3)
            c.bind("<Button-1>", lambda _e, p=prompt: self._send_chat_message(p))
            c.bind("<Enter>", lambda _e, w=c: w.config(bg="#26406e", fg="white"))
            c.bind("<Leave>", lambda _e, w=c: w.config(bg="#1b2a4a", fg="#cbd5e1"))
        for col in range(3):
            chips.columnconfigure(col, weight=1)

        box = tk.Frame(self.chat_panel, bg="#1b2a4a", highlightbackground="#2b3f66", highlightthickness=1)
        box.pack(fill=tk.X, padx=10, pady=(4, 10))
        self.entry_chat = tk.Entry(box, bg="#1b2a4a", fg=P_MUTED, insertbackground=P_TXT, relief="flat",
                                   font=("Segoe UI", 10), bd=8)
        self.entry_chat.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._placeholder = "Demande à Volta…"
        self.entry_chat.insert(0, self._placeholder)
        self.entry_chat.bind("<FocusIn>", self._entry_focus_in)
        self.entry_chat.bind("<FocusOut>", self._entry_focus_out)
        self.entry_chat.bind("<Return>", lambda _e: self._send_chat_message())
        self.btn_chat_send = tk.Label(box, text="➤", bg=P_OK, fg="white", font=("Segoe UI", 12, "bold"),
                                      width=3, cursor="hand2")
        self.btn_chat_send.pack(side=tk.RIGHT, fill=tk.Y)
        self.btn_chat_send.bind("<Button-1>", lambda _e: self._send_chat_message())

        self._refresh_chat_badge()
        self._pulse()
        self._welcome()

    @staticmethod
    def _draw_avatar(cv, size, glow=False):
        cv.delete("all")
        if glow:
            cv.create_oval(1, 1, size - 1, size - 1, fill="#0e2a4a", outline=P_ACCENT, width=2)
        cv.create_oval(5, 5, size - 5, size - 5, fill="#1d4ed8", outline="")
        cv.create_oval(9, 9, size - 9, size - 9, fill="#2563eb", outline="")
        cv.create_text(size / 2, size / 2 + 1, text="⚡", fill=P_GOLD, font=("Segoe UI Emoji", int(size / 3)))

    def _welcome(self):
        mode = ("je réponds avec **Gemini** et j'interroge les vraies mesures du banc"
                if self.agent.online else "je fonctionne en **mode local** à partir des vraies mesures du banc")
        self._bot_bubble(f"Salut ! Je suis **Volta** ⚡, l'assistant de votre BMS.\nPour l'instant {mode}. "
                         "Je ne commande rien : la sécurité reste dans le firmware.\nEssayez un bouton ci-dessous 👇",
                         meta="Volta")

    def _refresh_chat_badge(self):
        if self.agent.online:
            self.lbl_chat_mode.config(text=f"{self.agent.model} · en ligne", fg="#86efac")
        elif self.agent.api_key and self.agent.force_local:
            self.lbl_chat_mode.config(text="mode local · Gemini indisponible", fg="#fcd34d")
        else:
            self.lbl_chat_mode.config(text="mode local · sans clé Gemini", fg="#fcd34d")

    def _pulse(self):
        self._pulse_on = not self._pulse_on
        col = P_OK if self.agent.online else P_WARN
        dim = "#065f46" if self.agent.online else "#78350f"
        self.status_dot.delete("all")
        self.status_dot.create_oval(1, 1, 9, 9, fill=col if self._pulse_on else dim, outline="")
        self.root.after(700, self._pulse)

    def _rich_text(self, parent, text, bg, fg, width_px):
        t = tk.Text(parent, bg=bg, fg=fg, bd=0, highlightthickness=0, wrap=tk.WORD, padx=11, pady=8,
                    font=("Segoe UI", 10), cursor="arrow", height=1, spacing1=1, spacing3=1)
        t.tag_configure("b", font=("Segoe UI", 10, "bold"))
        for k, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
            t.insert(tk.END, part, ("b",) if k % 2 else ())
        t.config(state=tk.DISABLED)
        t._width_px = width_px
        return t

    def _fit(self, t):
        try:
            frac = t._width_frac
            avail = max(self.chat_log.winfo_width() - 70, 160)
            width = max(int(avail * frac / 7.3), 12)
            if int(t.cget("width")) != width:
                t.config(width=width)
            t.update_idletasks()
            n = t.count("1.0", "end", "displaylines")
            height = max(n[0] if n else 1, 1)
            if int(t.cget("height")) != height:
                t.config(height=height)
        except tk.TclError:
            pass

    def _rewrap_all(self):
        w = self.chat_log.winfo_width()
        if w == getattr(self, "_last_wrap_w", None):
            return
        self._last_wrap_w = w
        for t in self._bubbles:
            self._fit(t)

    def _insert_row(self, row):
        self.chat_log.config(state=tk.NORMAL)
        self.chat_log.window_create(tk.END, window=row)
        self.chat_log.insert(tk.END, "\n")
        self.chat_log.config(state=tk.DISABLED)
        self.chat_log.see(tk.END)

    def _bot_bubble(self, text, meta="", bg=P_BOT, border=None, tools=None, local=False):
        row = tk.Frame(self.chat_log, bg=P_BG)
        av = tk.Canvas(row, width=26, height=26, bg=P_BG, highlightthickness=0)
        av.pack(side=tk.LEFT, anchor="n", padx=(0, 6), pady=2)
        self._draw_avatar(av, 26)
        col = tk.Frame(row, bg=P_BG)
        col.pack(side=tk.LEFT)
        holder = tk.Frame(col, bg=border or bg, padx=1 if border else 0, pady=1 if border else 0)
        holder.pack(anchor="w")
        t = self._rich_text(holder, text, bg, P_TXT, 0)
        t._width_frac = 0.86
        t.pack()
        bits = [meta or "Volta", time.strftime("%H:%M")]
        if local:
            bits.append("hors ligne")
        if tools:
            bits.append("🔧 " + ", ".join(TOOL_LABELS.get(x, x) for x in dict.fromkeys(tools)))
        tk.Label(col, text="  ·  ".join(bits), bg=P_BG, fg=P_MUTED, font=("Segoe UI", 7)).pack(anchor="w", pady=(2, 6))
        self._bubbles.append(t)
        self._insert_row(row)
        self.root.after(10, lambda: (self._fit(t), self.chat_log.see(tk.END)))
        self._mark_unread()

    def _user_bubble(self, text):
        col = tk.Frame(self.chat_log, bg=P_BG)
        t = self._rich_text(col, text, P_USER, "white", 0)
        t._width_frac = 0.78
        t.pack(anchor="e")
        tk.Label(col, text="Vous  ·  " + time.strftime("%H:%M"), bg=P_BG, fg=P_MUTED,
                 font=("Segoe UI", 7)).pack(anchor="e", pady=(2, 6))
        self._bubbles.append(t)
        self.chat_log.tag_configure("right", justify="right")
        self.chat_log.config(state=tk.NORMAL)
        start = self.chat_log.index("end-1c")
        self.chat_log.window_create(tk.END, window=col)
        self.chat_log.insert(tk.END, "\n")
        self.chat_log.tag_add("right", start, "end-1c")
        self.chat_log.config(state=tk.DISABLED)
        self.root.after(10, lambda: (self._fit(t), self.chat_log.see(tk.END)))

    def _alert_card(self, ev):
        kind = ev["kind"]
        bg, border = {"fault": (P_ALERT, P_ERR), "warn": (P_WARNC, P_WARN)}.get(kind, (P_OKC, P_OK))
        title = alert_card_text(ev)
        self._bot_bubble(title.replace("\n", "\n", 1), meta="Alerte firmware", bg=bg, border=border)

    def _mark_unread(self):
        if not self.chat_visible:
            self.chat_unread += 1
            try:
                self.btn_chat_toggle.config(text=f"🤖 Volta ({self.chat_unread})")
            except (AttributeError, tk.TclError):
                pass

    def _start_typing(self):
        self.chat_log.config(state=tk.NORMAL)
        row = tk.Frame(self.chat_log, bg=P_BG)
        self._typing_row = row
        av = tk.Canvas(row, width=26, height=26, bg=P_BG, highlightthickness=0)
        av.pack(side=tk.LEFT, padx=(0, 6))
        self._draw_avatar(av, 26)
        self._typing_lbl = tk.Label(row, text="Volta réfléchit  ●○○", bg=P_BOT, fg="#93c5fd",
                                    font=("Segoe UI", 9, "italic"), padx=10, pady=6)
        self._typing_lbl.pack(side=tk.LEFT)
        self.chat_log.window_create(tk.END, window=row)
        self.chat_log.insert(tk.END, "\n")
        self.chat_log.config(state=tk.DISABLED)
        self.chat_log.see(tk.END)
        self._typing_step = 0
        self._animate_typing()

    def _animate_typing(self):
        dots = ("●○○", "○●○", "○○●", "○●○")
        self._typing_step += 1
        try:
            self._typing_lbl.config(text="Volta réfléchit  " + dots[self._typing_step % 4])
        except tk.TclError:
            return
        self._typing_job = self.root.after(300, self._animate_typing)

    def _stop_typing(self):
        if self._typing_job:
            self.root.after_cancel(self._typing_job)
            self._typing_job = None
        row = getattr(self, "_typing_row", None)
        self._typing_row = None
        if row is None:
            return
        self.chat_log.config(state=tk.NORMAL)
        try:
            idx = self.chat_log.index(row)
            self.chat_log.delete(idx, f"{idx} + 2 chars")
        except tk.TclError:
            pass
        row.destroy()
        self.chat_log.config(state=tk.DISABLED)

    def _entry_focus_in(self, _e=None):
        if self.entry_chat.get() == self._placeholder:
            self.entry_chat.delete(0, tk.END)
            self.entry_chat.config(fg=P_TXT)

    def _entry_focus_out(self, _e=None):
        if not self.entry_chat.get():
            self.entry_chat.insert(0, self._placeholder)
            self.entry_chat.config(fg=P_MUTED)

    def _send_chat_message(self, preset_text=None):
        if self.chat_busy:
            return
        msg = preset_text if preset_text is not None else self.entry_chat.get()
        msg = (msg or "").strip()
        if not msg or msg == self._placeholder:
            return
        if preset_text is None:
            self.entry_chat.delete(0, tk.END)
        self._user_bubble(msg)
        self._ask_async(msg)

    def _ask_async(self, msg, meta="Volta"):
        self.chat_busy = True
        self.btn_chat_send.config(bg="#334155")
        self._start_typing()

        def worker():
            self._replies.put((self.agent.ask(msg), meta))

        threading.Thread(target=worker, daemon=True).start()

    def _on_chat_reply(self, res, meta="Volta"):
        self._stop_typing()
        self.chat_busy = False
        self.btn_chat_send.config(bg=P_OK)
        text = res["text"] + (f"\n\nℹ️ {res['note']}" if res.get("note") else "")
        self._bot_bubble(text, meta=meta, tools=res.get("tools"), local=res["source"] == "local")
        self._refresh_chat_badge()

    def _clear_chat(self):
        self.agent.reset()
        self.chat_log.config(state=tk.NORMAL)
        self.chat_log.delete("1.0", tk.END)
        self.chat_log.config(state=tk.DISABLED)
        self._bubbles = []
        self._welcome()

    def _show_key_help(self):
        if self.agent.online:
            msg = "Gemini est actif (clé lue dans la variable d'environnement GEMINI_API_KEY)."
        elif self.agent.api_key:
            msg = (f"Une clé GEMINI_API_KEY est présente mais Gemini refuse les requêtes :\n{self.agent.last_error}\n\n"
                   "Si c'est un compte école, créez la clé avec un compte Google personnel sur "
                   "aistudio.google.com/apikey, puis dans PowerShell :\n  setx GEMINI_API_KEY \"votre_clé\"\n"
                   "et relancez le dashboard.")
        else:
            msg = ("Pas de clé Gemini. Créez-en une sur aistudio.google.com/apikey, puis dans PowerShell :\n"
                   "  setx GEMINI_API_KEY \"votre_clé\"\net relancez le dashboard.\n\n"
                   "La clé n'est jamais écrite dans un fichier par le dashboard.")
        messagebox.showinfo("Volta · Gemini", msg)

    def _toggle_chat_panel(self):
        if self.chat_visible:
            self.chat_panel.pack_forget()
            self.chat_visible = False
        else:
            self.chat_panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
            self.chat_visible = True
            self.chat_unread = 0
            try:
                self.btn_chat_toggle.config(text="🤖 Volta")
            except (AttributeError, tk.TclError):
                pass

    def _poll_agent_events(self):
        while not self._replies.empty():
            res, meta = self._replies.get_nowait()
            self._on_chat_reply(res, meta)
        for ev in self.store.pop_events():
            self._alert_card(ev)
            if ev["kind"] == "fault" and self.agent.online and not self.chat_busy \
                    and time.time() - self._last_ai_alert > 60:
                self._last_ai_alert = time.time()
                self._ask_async(f"Le firmware vient de couper la cellule {ev['cell']} pour {ev['alarm']}. "
                                "Explique en 3 lignes la cause probable et quoi vérifier.", meta="Volta · analyse")
