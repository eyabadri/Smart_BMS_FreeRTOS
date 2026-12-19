import argparse
import csv
import math
import os
import socket
import sys
import threading
import time
from collections import deque
from datetime import datetime

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

IS_WIN = os.name == "nt"
if IS_WIN:
    os.system("")

ALM_BITS = [(1, "UV"), (2, "OV"), (4, "OT"), (8, "OC"), (16, "INA"),
            (32, "TEMP"), (64, "FROZEN"), (128, "UT")]
UV_CUT, UV_WARN, OV_CUT = 3.00, 3.10, 4.25
OT_WARN, OT_CUT = 40.0, 45.0
JUMPER_I = 0.05
LOADED_I = 0.20
R_LOAD_MIN, R_LOAD_MAX = 4.3, 6.5
WINDOW_MS = 505 * 100

C_RED, C_YEL, C_GRN, C_CYA, C_BOLD, C_RST = ("\033[91m", "\033[93m", "\033[92m",
                                              "\033[96m", "\033[1m", "\033[0m")

def alm_names(mask):
    names = [n for b, n in ALM_BITS if mask & b]
    return "+".join(names) if names else "-"

def beep(n=1, freq=1500):
    if not IS_WIN:
        return
    try:
        import winsound
        for _ in range(n):
            winsound.Beep(freq, 250)
    except Exception:
        pass

def keep_awake(on=True):
    if not IS_WIN:
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass

class SerialSource:

    def __init__(self, port, baud, log):
        import serial
        self.serial_mod = serial
        self.port, self.baud, self.log = port, baud, log
        self.ser = None
        self.buf = b""
        self.live = True
        self._open()

    def _open(self):
        while True:
            try:
                self.ser = self.serial_mod.Serial(self.port, self.baud, timeout=0.1)
                if IS_WIN:
                    try:
                        self.ser.set_buffer_size(rx_size=1 << 20)
                    except Exception:
                        pass
                return
            except Exception as e:
                self.log(f"{C_RED}Port {self.port} indisponible ({e}). PuTTY ferme ? "
                         f"Adaptateur branche ? Nouvel essai dans 2 s...{C_RST}")
                time.sleep(2)

    def write(self, text):
        try:
            self.ser.write(text.encode())
        except Exception:
            pass

    def readlines(self):
        try:
            chunk = self.ser.read(4096)
        except Exception as e:
            self.log(f"{C_RED}{C_BOLD}!!! Liaison serie perdue ({e}) - reconnexion...{C_RST}")
            beep(3, 800)
            try:
                self.ser.close()
            except Exception:
                pass
            self._open()
            self.log(f"{C_GRN}Port {self.port} rouvert.{C_RST}")
            return []
        self.buf += chunk
        lines = []
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            lines.append(line.decode(errors="replace").strip())
        return lines

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass

class ReplaySource:

    def __init__(self, path, speed):
        self.live = False
        self.speed = speed
        with open(path, encoding="utf-8", errors="replace") as f:
            raw = [l.rstrip("\r\n") for l in f]
        self.lines = [l.split("\t", 1)[1] if "\t" in l else l for l in raw]
        self.pos = 0
        self.last_ms = None

    def write(self, text):
        pass

    def readlines(self):
        if self.pos >= len(self.lines):
            raise EOFError
        out = []
        while self.pos < len(self.lines) and len(out) < 50:
            l = self.lines[self.pos].strip()
            self.pos += 1
            out.append(l)
            if self.speed > 0 and l.startswith("$DATA"):
                try:
                    ms = int(l.split(",")[1])
                    if self.last_ms is not None and ms > self.last_ms:
                        time.sleep((ms - self.last_ms) / 1000.0 / self.speed)
                    self.last_ms = ms
                except Exception:
                    pass
                break
        return out

    def close(self):
        pass

class Relay:

    def __init__(self, port, src, log, source_tag=None):
        self.src, self.log = src, log
        self.source_tag = source_tag
        self.conn = None
        self.lock = threading.Lock()
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(1)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            with self.lock:
                if self.conn:
                    try:
                        self.conn.close()
                    except OSError:
                        pass
                self.conn = c
                if self.source_tag:
                    try:
                        c.sendall(f"#SOURCE,{self.source_tag}\r\n".encode())
                    except OSError:
                        pass
            self.log("Dashboard connecte au relais.")
            threading.Thread(target=self._rx, args=(c,), daemon=True).start()

    def _rx(self, c):
        while True:
            try:
                data = c.recv(256)
            except OSError:
                return
            if not data:
                return
            self.src.write(data.decode(errors="replace"))
            self.log(f"Commande du dashboard -> carte : {data.decode(errors='replace').strip()}")

    def send(self, line):
        with self.lock:
            if self.conn is None:
                return
            try:
                self.conn.sendall((line + "\r\n").encode())
            except OSError:
                self.conn = None

class CellMon:
    def __init__(self, idx, alert, event):
        self.n = idx + 1
        self.alert, self.event = alert, event
        self.ah = 0.0
        self.wh = 0.0
        self.v = self.i = self.t = self.soc = float("nan")
        self.warn = self.fault = 0
        self.load = 0
        self.loaded = False
        self.rest_v = deque(maxlen=20)
        self.pending_rint = None
        self.rload = deque(maxlen=50)
        self.pos_cnt = 0
        self.same_run = 0
        self.max_same_run = 0
        self.prev = None
        self.glitches = 0
        self.last_glitch_t = -1e9
        self.last_rload_alert = -1e9
        self.last_pull_alert = -1e9
        self.uv_near_done = False
        self.t_max = -1e9
        self.t_min = 1e9
        self.rint = []
        self.warn_shown = {}

    def on_data(self, t_s, dt, v, i, temp, soc):
        n = self.n
        self.v, self.i, self.t, self.soc = v, i, temp, soc
        self.t_max = max(self.t_max, temp)
        self.t_min = min(self.t_min, temp)

        if 0 < dt <= 2.0 and i < 0:
            self.ah += -i * dt / 3600.0
            self.wh += -i * v * dt / 3600.0

        if i > JUMPER_I:
            self.pos_cnt += 1
            if self.pos_cnt == 10:
                self.alert(f"Cellule {n} : courant POSITIF ({i:+.3f} A) en decharge -> "
                           f"Vin+ / Vin- de l'INA219 n{n} inverses ? (le SOC sera faux)")
        else:
            self.pos_cnt = 0

        now_loaded = abs(i) > LOADED_I
        if now_loaded and not self.loaded:
            v_rest = sorted(self.rest_v)[len(self.rest_v) // 2] if self.rest_v else float("nan")
            self.event(f"C{n}_CHARGE_ON", f"cellule {n} : decharge demarre (cavalier J{n} en place), "
                                          f"V repos = {v_rest:.3f} V")
            self.pending_rint = (t_s + 2.0, v_rest)
        elif self.loaded and abs(i) < JUMPER_I:
            if self.fault:
                self.event(f"C{n}_CHARGE_OFF", f"cellule {n} : courant coupe (cavalier J{n} retire apres defaut)")
            else:
                self.alert(f"Cellule {n} : le courant est tombe a 0 SANS defaut -> cavalier J{n} retire, "
                           f"fusible grille ou fil debranche ?", level="warn")
            self.pending_rint = None
        self.loaded = now_loaded if (now_loaded or abs(i) < JUMPER_I) else self.loaded

        if abs(i) < JUMPER_I and not math.isnan(v):
            self.rest_v.append(v)

        if self.pending_rint and t_s >= self.pending_rint[0] and now_loaded:
            v_rest = self.pending_rint[1]
            if not math.isnan(v_rest):
                r = (v_rest - v) / abs(i)
                self.rint.append((t_s, r))
                self.event(f"C{n}_RINT", f"cellule {n} : R interne apparente = {r*1000:.0f} mOhm "
                                         f"(cellule + fusible + fils jusqu'a Vin+)")
                if r > 0.30:
                    self.alert(f"Cellule {n} : R interne apparente {r*1000:.0f} mOhm (> 300) -> "
                               f"contact du porte-fusible / fil Dupont ?", level="warn")
            self.pending_rint = None

        if now_loaded:
            self.rload.append(v / abs(i))
            if len(self.rload) == self.rload.maxlen:
                r = sum(self.rload) / len(self.rload)
                if (r < R_LOAD_MIN or r > R_LOAD_MAX) and t_s - self.last_rload_alert > 60:
                    self.last_rload_alert = t_s
                    self.alert(f"Cellule {n} : V/|I| = {r:.2f} ohm (attendu ~5,1-5,5) -> "
                               f"mauvais contact sur la charge / J{n} / GND ?", level="warn")

        if self.prev is not None:
            pv, pi = self.prev
            if now_loaded and abs(pi) > LOADED_I and abs(v - pv) > 0.08 and abs(i - pi) < 0.05:
                self.glitches += 1
                if t_s - self.last_glitch_t > 30:
                    self.last_glitch_t = t_s
                    self.alert(f"Cellule {n} : saut de tension {pv:.3f} -> {v:.3f} V a courant constant "
                               f"-> contact qui bouge (fil Vin+/GND STM32) ?", level="warn")
            if abs(i) > JUMPER_I and v == pv and i == pi:
                self.same_run += 1
                self.max_same_run = max(self.max_same_run, self.same_run)
                if self.same_run == 30:
                    self.alert(f"Cellule {n} : V et I identiques depuis 3 s -> risque de defaut FROZEN "
                               f"(a 5 s). Si V baisse quand meme lentement : faux positif, tapez 'c'.",
                               level="warn")
            else:
                self.same_run = 0
        self.prev = (v, i)

        if now_loaded and v < UV_WARN + 0.05 and not self.uv_near_done:
            self.uv_near_done = True
            self.alert(f"Cellule {n} : V = {v:.3f} V, fin de decharge proche (coupure a {UV_CUT:.2f} V). "
                       f"Restez pres du banc.", level="info")

    def on_stat(self, t_s, warn, fault, load):
        n = self.n
        if warn != self.warn:
            new = warn & ~self.warn
            shown = 0
            for bit, _ in ALM_BITS:
                if new & bit and t_s - self.warn_shown.get(bit, -1e9) >= 60:
                    self.warn_shown[bit] = t_s
                    shown |= bit
            if shown:
                self.alert(f"Cellule {n} : AVERTISSEMENT {alm_names(shown)} (V={self.v:.3f} V, "
                           f"I={self.i:+.3f} A, T={self.t:.1f} C)", level="info")
            else:
                self.event(f"C{n}_WARN", f"cellule {n} : avertissements = {alm_names(warn)}", show=False)
        if fault != self.fault:
            new = fault & ~self.fault
            if new:
                msg = (f"Cellule {n} : DEFAUT {alm_names(new)} (V={self.v:.3f} V, I={self.i:+.3f} A, "
                       f"T={self.t:.1f} C)")
                if new & 16:
                    msg += f" -> capteur INA219 n{n} perdu, courant inconnu : RETIREZ J{n} PAR SECURITE"
                elif new & 64:
                    msg += " -> peut etre un faux positif (valeurs figees) : verifiez puis 'c' (CLEAR)"
                elif abs(self.i) <= JUMPER_I:
                    msg += f" -> courant nul : laissez le cavalier J{n} RETIRE"
                else:
                    msg += f" -> RETIREZ LE CAVALIER J{n}"
                self.alert(msg, level="fault")
            else:
                self.event(f"C{n}_FAULT", f"cellule {n} : defauts = {alm_names(fault)}")
        self.warn, self.fault, self.load = warn, fault, load
        if fault and (abs(self.i) > JUMPER_I or fault & 16) and t_s - self.last_pull_alert > 5:
            self.last_pull_alert = t_s
            if abs(self.i) > JUMPER_I:
                self.alert(f">>> RETIREZ LE CAVALIER J{self.n} <<< (defaut {alm_names(fault)}, "
                           f"I = {self.i:+.3f} A)", level="pull")

    def status(self):
        st = "DEFAUT " + alm_names(self.fault) if self.fault else (
            "avert. " + alm_names(self.warn) if self.warn else "OK")
        col = C_RED if self.fault else (C_YEL if self.warn else C_GRN)
        jum = "J en place" if abs(self.i) > JUMPER_I else "J retire "
        rl = (sum(self.rload) / len(self.rload)) if (self.loaded and self.rload) else float("nan")
        return (f"C{self.n}: {self.v:6.3f} V {self.i:+7.3f} A {self.t:5.1f} C SOC {self.soc*100:5.1f}% "
                f"| {self.ah*1000:6.0f} mAh {self.wh:5.2f} Wh | R {rl:4.2f} ohm | {jum} | {col}{st}{C_RST}")

class Logger:
    def __init__(self, src, outdir, display_every, quiet=False):
        self.src = src
        self.outdir = outdir
        self.display_every = display_every
        self.quiet = quiet
        os.makedirs(outdir, exist_ok=True)
        self.f_raw = open(os.path.join(outdir, "raw.log"), "w", encoding="utf-8", newline="")
        self.f_csv = open(os.path.join(outdir, "data.csv"), "w", encoding="utf-8", newline="")
        self.f_evt = open(os.path.join(outdir, "events.csv"), "w", encoding="utf-8", newline="")
        self.w_csv = csv.writer(self.f_csv)
        self.w_evt = csv.writer(self.f_evt)
        self.w_csv.writerow(["pc_time", "t_s", "session", "ms", "mode",
                             "V1", "I1", "T1", "SOC1", "V2", "I2", "T2", "SOC2",
                             "warn1", "fault1", "load1", "warn2", "fault2", "load2",
                             "Ah1", "Ah2"])
        self.w_evt.writerow(["pc_time", "t_s", "type", "message"])
        self.cells = [CellMon(0, self.alert, self.event), CellMon(1, self.alert, self.event)]
        self.mode = None
        self.ina = (None, None)
        self.session = 0
        self.offset_s = 0.0
        self.last_ms = None
        self.t_s = 0.0
        self.pending = None
        self.n_data = 0
        self.lost_frames = 0
        self.last_rx = time.monotonic()
        self.silence_alerted = False
        self.dht_prev = None
        self.dht_err_total = [0, 0]
        self.dht_err_times = [deque(), deque()]
        self.dht_shown = [-1e9, -1e9]
        self.info_seen = False
        self.last_flush = time.monotonic()
        self.alarm_shown = {}
        self.relay = None

    def pc(self):
        return datetime.now().strftime("%H:%M:%S")

    def print(self, s):
        if not self.quiet:
            print(s, flush=True)

    def event(self, kind, msg, show=True):
        self.w_evt.writerow([self.pc(), f"{self.t_s:.1f}", kind, msg])
        if show:
            self.print(f"{C_CYA}[{self.pc()} t={self.t_s/60:6.1f} min] {msg}{C_RST}")

    def alert(self, msg, level="warn"):
        kind = {"fault": "DEFAUT", "pull": "RETIRER_J", "info": "INFO"}.get(level, "ALERTE")
        self.w_evt.writerow([self.pc(), f"{self.t_s:.1f}", kind, msg])
        col = C_RED + C_BOLD if level in ("fault", "pull") else (C_YEL if level == "warn" else C_CYA)
        self.print(f"{col}[{self.pc()} t={self.t_s/60:6.1f} min] {msg}{C_RST}")
        if self.src.live:
            beep(3 if level in ("fault", "pull") else 1)

    def handle(self, line):
        if not line:
            return
        self.f_raw.write(f"{datetime.now().isoformat(timespec='milliseconds')}\t{line}\n")
        if self.relay is not None:
            self.relay.send(line)
        try:
            if line.startswith("$DATA,"):
                self.on_data(line)
            elif line.startswith("$STAT,"):
                self.on_stat(line)
            elif line.startswith("#INFO"):
                self.on_info(line)
            elif line.startswith("#ALARM"):
                p = line.split(",")
                if self.t_s - self.alarm_shown.get(p[1], -1e9) >= 10:
                    self.alarm_shown[p[1]] = self.t_s
                    self.alert(f">>> {p[1]} : RETIREZ LE CAVALIER {p[1].replace('PULL_', '')} <<< "
                               f"(defaut {alm_names(int(p[2]))})", level="pull")
            elif line.startswith("#DHT"):
                self.on_dht(line)
            elif line.startswith("#ACK"):
                self.event("ACK", line)
        except (ValueError, IndexError):
            self.event("TRAME_ILLISIBLE", line[:80])

    def on_info(self, line):
        fields = dict(kv.split("=", 1) for kv in line.split(",")[1:] if "=" in kv)
        mode, i1, i2 = fields.get("MODE"), fields.get("INA1"), fields.get("INA2")
        is_reset = ",RESET" in line
        if self.info_seen and not is_reset:
            self.alert("La carte a REDEMARRE (pas de RESET envoye) : alimentation / USB ? "
                       "Les protections et le SOC repartent de zero.", level="fault")
        self.info_seen = True
        self.mode, self.ina = mode, (i1, i2)
        self.event("INFO", line)
        if mode != "REAL":
            self.alert("MODE = SIMULATION : les valeurs affichees sont SIMULEES par la carte, "
                       "ce ne sont PAS des mesures (INA219 non detectes).", level="fault")
        elif i1 != "1" or i2 != "1":
            miss = " et ".join(f"INA219 n{k+1}" for k, x in enumerate((i1, i2)) if x != "1")
            self.alert(f"{miss} NON detecte : cette cellule n'est PAS protegee. "
                       f"RETIREZ / ne mettez pas son cavalier. Verifiez SDA/SCL/VCC/GND puis 'r' (RESET).",
                       level="fault")

    def on_dht(self, line):
        p = [int(x) for x in line.split(",")[1:7]]
        ok = (p[0], p[3]); err = (p[1], p[4]); last = (p[2], p[5])
        if self.dht_prev is not None:
            for c in range(2):
                d = err[c] - self.dht_prev[c]
                if d > 0:
                    self.dht_err_total[c] += d
                    q = self.dht_err_times[c]
                    q.extend([self.t_s] * d)
                    while q and self.t_s - q[0] > 60:
                        q.popleft()
                    show = len(q) >= 3 and self.t_s - self.dht_shown[c] >= 60
                    if show:
                        self.dht_shown[c] = self.t_s
                    self.event(f"DHT{c+1}_ERR", f"DHT22 cellule {c+1} : {len(q)} lecture(s) ratee(s) en 60 s "
                                                f"(code {last[c]}, total {err[c]}) -> fils du capteur ?",
                               show=show)
        self.dht_prev = err

    def on_data(self, line):
        p = line.split(",")
        ms = int(p[1])
        vals = [float(x) for x in p[2:10]]
        if self.last_ms is not None:
            if ms < self.last_ms:
                self.offset_s += self.last_ms / 1000.0 + 0.1
                self.session += 1
            elif ms - self.last_ms > 150:
                self.lost_frames += (ms - self.last_ms) // 100 - 1
        dt = 0.0 if (self.last_ms is None or ms < self.last_ms) else (ms - self.last_ms) / 1000.0
        self.last_ms = ms
        self.t_s = self.offset_s + ms / 1000.0
        self.pending = (ms, vals)
        for c in range(2):
            v, i, t, soc = vals[4*c:4*c+4]
            if self.mode == "REAL" and self.ina[c] == "1":
                self.cells[c].on_data(self.t_s, dt, v, i, t, soc)
            else:
                cm = self.cells[c]
                cm.v, cm.i, cm.t, cm.soc = v, i, t, soc
        self.n_data += 1
        if self.n_data % self.display_every == 0:
            self.show()

    def on_stat(self, line):
        p = line.split(",")
        ms, mode = int(p[1]), int(p[2])
        w1, f1, l1, w2, f2, l2 = (int(x) for x in p[3:9])
        for c, (w, f, l) in enumerate(((w1, f1, l1), (w2, f2, l2))):
            if mode == 1:
                self.cells[c].on_stat(self.t_s, w, f, l)
        if self.pending and self.pending[0] == ms:
            v = self.pending[1]
            self.w_csv.writerow([self.pc(), f"{self.t_s:.1f}", self.session, ms, mode,
                                 *(f"{x:.4f}" for x in v[0:4]), *(f"{x:.4f}" for x in v[4:8]),
                                 w1, f1, l1, w2, f2, l2,
                                 f"{self.cells[0].ah:.5f}", f"{self.cells[1].ah:.5f}"])
            self.pending = None

    def show(self):
        el = self.t_s
        hdr = f"{C_BOLD}[{self.pc()}] t = {int(el//3600)}h{int(el%3600//60):02d}m{int(el%60):02d}s  mode {self.mode}"
        if self.lost_frames:
            hdr += f"  trames perdues {self.lost_frames}"
        self.print(hdr + C_RST)
        for c in self.cells:
            self.print("   " + c.status())

    def run(self, send_reset):
        if send_reset:
            self.src.write("RESET\r\n")
            self.event("CMD", "RESET envoye (nouvelle session : protections et SOC a zero)")
        if self.src.live:
            self.print("Touches : c = CLEAR   r = RESET   m = note   q = quitter (rapport + courbes)")
        try:
            while True:
                try:
                    lines = self.src.readlines()
                except EOFError:
                    break
                if lines:
                    self.last_rx = time.monotonic()
                    self.silence_alerted = False
                for l in lines:
                    self.handle(l)
                if self.src.live:
                    if not self.silence_alerted and time.monotonic() - self.last_rx > 3:
                        self.silence_alerted = True
                        self.alert("Plus aucune trame depuis 3 s : carte alimentee ? fil TX ? "
                                   "Le BMS ne vous surveille peut-etre plus.", level="fault")
                    if self.keyboard():
                        break
                if time.monotonic() - self.last_flush > 2:
                    for f in (self.f_raw, self.f_csv, self.f_evt):
                        f.flush()
                    self.last_flush = time.monotonic()
        except KeyboardInterrupt:
            pass
        finally:
            for f in (self.f_raw, self.f_csv, self.f_evt):
                f.close()
            self.src.close()

    def keyboard(self):
        if not IS_WIN:
            return False
        import msvcrt
        while msvcrt.kbhit():
            k = msvcrt.getwch().lower()
            if k == "q":
                return True
            if k == "c":
                self.src.write("CLEAR\r\n")
                self.event("CMD", "CLEAR envoye")
            elif k == "r":
                self.src.write("RESET\r\n")
                self.event("CMD", "RESET envoye")
            elif k == "m":
                note = input("Note : ")
                self.event("NOTE", note)
        return False

def load_csv(folder):
    with open(os.path.join(folder, "data.csv"), encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows

def load_events(folder):
    p = os.path.join(folder, "events.csv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))

def analyse(folder):
    rows = [r for r in load_csv(folder) if r["mode"] == "1"]
    events = load_events(folder)
    out = []
    w = out.append
    w(f"RAPPORT DE DECHARGE - {os.path.basename(os.path.abspath(folder))}")
    w("=" * 72)
    all_rows = load_csv(folder)
    w(f"Echantillons : {len(all_rows)} au total, {len(rows)} en mode REEL "
      f"({len(all_rows) - len(rows)} en simulation, exclus de l'analyse).")
    if not rows:
        w("Aucune donnee reelle : rien a analyser.")
        _write_report(folder, out)
        return
    t = [float(r["t_s"]) for r in rows]
    w(f"Duree enregistree : {(t[-1]-t[0])/60:.1f} min")
    gaps = sum(1 for a, b in zip(t, t[1:]) if b - a > 0.15)
    w(f"Trous dans les donnees (> 150 ms) : {gaps}")
    plot_data = {"t": t, "cells": []}

    for c in (1, 2):
        V = [float(r[f"V{c}"]) for r in rows]
        I = [float(r[f"I{c}"]) for r in rows]
        T = [float(r[f"T{c}"]) for r in rows]
        S = [float(r[f"SOC{c}"]) for r in rows]
        F = [int(r[f"fault{c}"]) for r in rows]
        MS = [int(r["ms"]) for r in rows]
        w("")
        w(f"--- Cellule {c} " + "-" * 56)
        loaded = [abs(x) > LOADED_I for x in I]
        cur, last_on, last_k = None, -1e9, 0
        runs = []
        for k, on in enumerate(loaded):
            if on:
                if cur is None or t[k] - last_on > 5:
                    if cur is not None:
                        runs.append((cur, last_k))
                    cur = k
                last_on, last_k = t[k], k
        if cur is not None:
            runs.append((cur, last_k))
        if not runs:
            w("Pas de decharge (courant jamais > 0,2 A).")
            plot_data["cells"].append((V, I, T, S, None))
            continue
        a, b = max(runs, key=lambda r: t[r[1]] - t[r[0]])
        if len(runs) > 1:
            w(f"{len(runs)} plages de decharge ; analyse de la plus longue.")
        ah = wh = 0.0
        cum = [0.0] * len(rows)
        for k in range(a + 1, b + 1):
            dt = t[k] - t[k-1]
            if 0 < dt <= 2.0 and I[k] < 0:
                ah += -I[k] * dt / 3600
                wh += -I[k] * V[k] * dt / 3600
            cum[k] = ah
        for k in range(b + 1, len(rows)):
            cum[k] = ah
        dur = t[b] - t[a]
        i_mean = sum(-I[k] for k in range(a, b+1)) / (b - a + 1)
        rl = [V[k] / abs(I[k]) for k in range(a, b+1)]
        rest_before = [V[k] for k in range(max(0, a-50), a) if abs(I[k]) < JUMPER_I]
        rest_after = [V[k] for k in range(b+1, min(len(rows), b+600)) if abs(I[k]) < JUMPER_I]
        uv_end = any(F[k] & 1 for k in range(max(a, b-50), min(len(rows), b+50)))
        faults_run = 0
        for k in range(a, min(len(rows), b+50)):
            faults_run |= F[k]
        w(f"Duree de decharge       : {dur/60:.1f} min ({dur/3600:.2f} h)")
        w(f"Courant moyen           : {i_mean:.3f} A")
        if i_mean < 0:
            w("   ATTENTION : courant POSITIF pendant la decharge -> Vin+ / Vin- inverses sur l'INA219 ;"
              " capacite et SOC FNN NON valables pour cette cellule.")
        w(f"Capacite debitee        : {ah*1000:.0f} mAh   Energie : {wh:.2f} Wh")
        if rest_before:
            w(f"V a vide avant          : {rest_before[-1]:.3f} V")
        w(f"V sous charge debut/fin : {V[a]:.3f} V -> {V[b]:.3f} V")
        if rest_after:
            w(f"V a vide apres (remontee): {rest_after[-1]:.3f} V ({len(rest_after)/10:.0f} s apres l'arret)")
        if rest_before:
            r_int = (rest_before[-1] - V[min(b, a+20)]) / abs(I[min(b, a+20)])
            w(f"R interne apparente     : {r_int*1000:.0f} mOhm au debut (cellule + fusible + fils)")
        w(f"V/|I| (charge vue)      : moy {sum(rl)/len(rl):.2f} ohm, min {min(rl):.2f}, max {max(rl):.2f}"
          f"   (attendu ~5,1-5,5)")
        w(f"Temperature             : {min(T[a:b+1]):.1f} -> max {max(T[a:b+1]):.1f} C"
          f"   (avert. {OT_WARN:.0f} C, coupure {OT_CUT:.0f} C)")
        w(f"Defauts pendant/fin     : {alm_names(faults_run)}")
        w(f"Fin de decharge         : {'par sous-tension UV (decharge COMPLETE)' if uv_end else 'AVANT la coupure UV (decharge PARTIELLE)'}")
        jumps = sum(1 for k in range(a+1, b+1) if abs(V[k]-V[k-1]) > 0.08 and abs(I[k]-I[k-1]) < 0.05)
        w(f"Sauts de tension > 80 mV a courant constant : {jumps}")

        valid = [k for k in range(a, b+1) if MS[k] >= WINDOW_MS]
        w(f"SOC FNN debut / fin     : {S[a]*100:.1f} % -> {S[b]*100:.1f} %"
          + ("" if MS[a] >= WINDOW_MS else "   (debut dans les 50 s apres RESET : fenetre W=505 pas encore pleine)"))
        ups = sum(1 for k in range(a+100, b+1, 100) if S[k] - S[k-100] > 0.02)
        w(f"Remontees du SOC > 2 % en 10 s pendant la decharge : {ups}")
        ref = None
        if uv_end and ah > 0:
            ref = [1.0 - cum[k] / ah if a <= k <= b else float("nan") for k in range(len(rows))]
            err = [S[k] - ref[k] for k in valid]
            if err:
                mae = sum(abs(e) for e in err) / len(err)
                rmse = math.sqrt(sum(e*e for e in err) / len(err))
                mx = max(err, key=abs)
                w("Comparaison SOC FNN / reference coulometrique (1 - Ah(t)/Ah_total) :")
                w(f"   MAE {mae*100:.2f} %   RMSE {rmse*100:.2f} %   erreur max {mx*100:+.2f} %"
                  f"   ({len(err)} points)")
                w("   Hypothese : cellule pleine au debut, vide a la coupure UV sous 0,8 A.")
                w("   C'est une reference approchee, pas un SOC vrai mesure.")
        else:
            d_soc = S[valid[0]] - S[valid[-1]] if len(valid) > 1 else float("nan")
            w("Pas de reference SOC complete (decharge partielle).")
            if len(valid) > 1 and d_soc > 0.02:
                ah_v = cum[valid[-1]] - cum[valid[0]]
                w(f"   Coherence : le FNN a perdu {d_soc*100:.1f} % pour {ah_v*1000:.0f} mAh debites "
                  f"-> capacite implicite {ah_v/d_soc*1000:.0f} mAh")
        plot_data["cells"].append((V, I, T, S, ref))

    w("")
    w("--- Evenements " + "-" * 56)
    dht = {c: sum(1 for e in events if e["type"] == f"DHT{c}_ERR") for c in (1, 2)}
    w(f"DHT22 : evenements de lectures ratees : cellule 1 = {dht[1]}, cellule 2 = {dht[2]}")
    keep = [e for e in events if e["type"] not in ("ACK",) and not e["type"].endswith("_WARN")
            and not e["type"].startswith("DHT")]
    for e in keep[:200]:
        w(f"  {e['pc_time']}  t={float(e['t_s'])/60:6.1f} min  [{e['type']}] {e['message']}")
    if len(keep) > 200:
        w(f"  ... {len(keep)-200} autres dans events.csv")
    _write_report(folder, out)
    _plot(folder, plot_data)

def _write_report(folder, lines):
    p = os.path.join(folder, "rapport.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nRapport : {os.path.abspath(p)}")

def _plot(folder, d):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        print("matplotlib absent : pas de courbes.")
        return
    tm = [x / 60 for x in d["t"]]
    fig, ax = plt.subplots(4, 1, figsize=(11, 11), sharex=True)
    cols = ["#1f77b4", "#d62728"]
    for c, (V, I, T, S, ref) in enumerate(d["cells"]):
        lab = f"Cellule {c+1}"
        ax[0].plot(tm, V, color=cols[c], lw=1, label=lab)
        ax[1].plot(tm, I, color=cols[c], lw=1, label=lab)
        ax[2].plot(tm, T, color=cols[c], lw=1, label=lab)
        ax[3].plot(tm, [s*100 for s in S], color=cols[c], lw=1, label=f"{lab} - FNN")
        if ref:
            ax[3].plot(tm, [r*100 for r in ref], color=cols[c], lw=1, ls="--",
                       label=f"{lab} - reference coulometrique")
    ax[0].axhline(UV_CUT, color="gray", ls=":", lw=1)
    ax[0].axhline(OV_CUT, color="gray", ls=":", lw=1)
    ax[2].axhline(OT_WARN, color="orange", ls=":", lw=1)
    ax[2].axhline(OT_CUT, color="red", ls=":", lw=1)
    ax[0].set_ylabel("Tension (V)")
    ax[1].set_ylabel("Courant (A)\ndecharge < 0")
    ax[2].set_ylabel("Temperature (C)")
    ax[3].set_ylabel("SOC (%)")
    ax[3].set_xlabel("Temps (min)")
    for a in ax:
        a.grid(alpha=0.3)
        a.legend(fontsize=8, loc="best")
    fig.suptitle(f"Decharge reelle - {os.path.basename(os.path.abspath(folder))}")
    fig.tight_layout()
    p = os.path.join(folder, "courbes.png")
    fig.savefig(p, dpi=120)
    print(f"Courbes : {os.path.abspath(p)}")

def main():
    ap = argparse.ArgumentParser(description="Enregistrement + diagnostic de decharge BMS")
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--no-reset", action="store_true", help="ne pas envoyer RESET au demarrage")
    ap.add_argument("--out", default=None, help="dossier de sortie (defaut : decharges/decharge_<date>)")
    ap.add_argument("--analyse", metavar="DOSSIER", help="analyser une session deja enregistree")
    ap.add_argument("--replay", metavar="FICHIER", help="rejouer un fichier au lieu du port serie (test)")
    ap.add_argument("--speed", type=float, default=0, help="vitesse de rejeu (0 = sans attente)")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--serve", type=int, metavar="PORT_TCP",
                    help="re-servir le flux pour le dashboard sur 127.0.0.1:PORT_TCP (ex. 5001)")
    args = ap.parse_args()

    if args.analyse:
        analyse(args.analyse)
        return

    here = os.path.dirname(os.path.abspath(__file__))
    out = args.out or os.path.join(here, "decharges", "decharge_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    if args.replay:
        src = ReplaySource(args.replay, args.speed)
        lg = Logger(src, out, display_every=600, quiet=args.quiet)
        if args.serve:
            lg.relay = Relay(args.serve, src, lambda m: lg.event("RELAIS", m), source_tag="REJEU")
        lg.event("REJEU", f"REJEU du fichier {args.replay} : donnees NON mesurees en direct")
        lg.run(send_reset=False)
    else:
        print(f"Ouverture de {args.port} ... (PuTTY doit etre ferme)", flush=True)
        keep_awake(True)
        lg = None
        src = SerialSource(args.port, args.baud, lambda m: print(m, flush=True))
        lg = Logger(src, out, display_every=10, quiet=args.quiet)
        if args.serve:
            lg.relay = Relay(args.serve, src, lambda m: lg.event("RELAIS", m))
            print(f"Dashboard : connectez-le a 127.0.0.1 port {args.serve}", flush=True)
        print(f"Enregistrement dans : {out}")
        try:
            lg.run(send_reset=not args.no_reset)
        finally:
            keep_awake(False)
    print("\nAnalyse de la session...")
    analyse(out)

if __name__ == "__main__":
    main()
