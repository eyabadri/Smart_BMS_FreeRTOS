import argparse
import math
import random
import socket
import time

C_NOM_AS = 2.9 * 3600.0

def ocv_from_soc(soc: float) -> float:
    s = max(0.0, min(1.0, soc))
    return 3.00 + 1.05 * s + 0.15 * (s ** 3) - 0.12 * math.exp(-18.0 * s)

def dynamic_current(t_s: float, base_offset: float) -> float:
    pulse = -1.25 - 0.75 * math.sin(0.25 * t_s) - 0.45 * math.cos(0.7 * t_s)
    if int(t_s) % 17 in (0, 1, 2):
        pulse *= 0.35
    return min(-0.15, pulse + base_offset)

class SimulatedBMSState:

    def __init__(self):
        self.reset()

    def reset(self):
        self.soc1_true = 0.92
        self.soc2_true = 0.89
        self.tick_ms = 0

    def next_frame(self, dt_sim: float = 0.1) -> str:
        t_s = self.tick_ms / 1000.0

        i1 = dynamic_current(t_s, 0.0) + random.gauss(0.0, 0.015)
        i2 = dynamic_current(t_s, -0.08) + random.gauss(0.0, 0.015)

        self.soc1_true = max(0.0, self.soc1_true + (i1 * dt_sim) / C_NOM_AS)
        self.soc2_true = max(0.0, self.soc2_true + (i2 * dt_sim) / C_NOM_AS)

        v1 = ocv_from_soc(self.soc1_true) + 0.055 * i1 + random.gauss(0.0, 0.002)
        v2 = ocv_from_soc(self.soc2_true) + 0.062 * i2 + random.gauss(0.0, 0.002)

        t1 = min(48.0, 25.0 + (1.0 - self.soc1_true) * 22.0 + abs(i1) * 0.6)
        t2 = min(50.0, 25.5 + (1.0 - self.soc2_true) * 24.0 + abs(i2) * 0.7)

        soc1_fnn = max(0.0, min(0.9961, self.soc1_true + random.gauss(0.0, 0.004)))
        soc2_fnn = max(0.0, min(0.9961, self.soc2_true + random.gauss(0.0, 0.004)))
        soc1_fnn = round(soc1_fnn * 256.0) / 256.0
        soc2_fnn = round(soc2_fnn * 256.0) / 256.0

        frame = (
            f"$DATA,{self.tick_ms},{v1:.4f},{i1:.4f},{t1:.2f},{soc1_fnn:.4f},"
            f"{v2:.4f},{i2:.4f},{t2:.2f},{soc2_fnn:.4f}\r\n"
        )

        if self.soc1_true <= 0.01 and self.soc2_true <= 0.01:
            self.soc1_true, self.soc2_true = 0.92, 0.89

        self.tick_ms += int(dt_sim * 1000)
        return frame

def run_server(host: str, port: int, speed: float):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(1)

    print(f"[SIMULATEUR BMS] Serveur TCP pret sur {host}:{port} (facteur vitesse x{speed})")
    print("[SIMULATEUR BMS] En attente de connexion depuis ihm_bms_dashboard.py ...")

    try:
        while True:
            conn, addr = srv.accept()
            print(f"[SIMULATEUR BMS] Client connecte : {addr[0]}:{addr[1]}")
            sim = SimulatedBMSState()
            dt_real = 0.1
            dt_sim = dt_real * speed

            try:
                next_wake = time.perf_counter()
                while True:
                    conn.sendall(sim.next_frame(dt_sim).encode("ascii"))
                    next_wake += dt_real
                    sleep_s = next_wake - time.perf_counter()
                    if sleep_s > 0:
                        time.sleep(sleep_s)
            except (BrokenPipeError, ConnectionResetError, OSError):
                print("[SIMULATEUR BMS] Client deconnecte. Pret pour nouvelle connexion.")
            finally:
                conn.close()
    except KeyboardInterrupt:
        print("\n[SIMULATEUR BMS] Arret demande.")
    finally:
        srv.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Simulateur TCP BMS 2 cellules ($DATA @ 10 Hz)")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'ecoute (defaut: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port TCP (defaut: 5000)")
    parser.add_argument("--speed", type=float, default=1.0, help="Multiplicateur de decharge (ex: 15)")
    args = parser.parse_args()
    run_server(args.host, args.port, args.speed)
