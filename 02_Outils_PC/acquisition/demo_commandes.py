import argparse, os, sys, time
from datetime import datetime
import serial

SEQ = {
    "fault":   [("FAULT UV 1",   "LD3 (orange) doit s'allumer"),
                ("CLEAR",        "attendu #ACK,CLEAR,1,0 : defaut garde"),
                ("FAULT NONE 1", "on retire le defaut injecte"),
                ("CLEAR",        "attendu #ACK,CLEAR,0,0 : defaut efface")],
    "wdgtest": [("WDGTEST",      "T_Cmd se bloque : attendre le redemarrage (~2 a 4 s)")],
    "diag":    [("RESET",        "attendre #INFO puis #DIAG (5 s, 10 s, 15 s)")],
}
ECOUTE_FIN = {"fault": 4, "wdgtest": 10, "diag": 16}
NOM_FICHIER = {"fault": "fault_clear_carte.txt", "wdgtest": "wdgtest_carte.txt", "diag": "diag_carte.txt"}

def interessant(line, last_stat):
    if not line.startswith("$DATA") and not line.startswith("$STAT"):
        return True
    return line.startswith("$STAT") and time.time() - last_stat[0] >= 1.0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=SEQ.keys())
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--pause", type=float, default=6.0)
    a = ap.parse_args()

    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_logs")
    os.makedirs(outdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    f_raw = open(os.path.join(outdir, f"{a.scenario}_{stamp}_brut.txt"), "w", encoding="utf-8")
    extrait = []

    try:
        ser = serial.serial_for_url(a.port, 115200, timeout=0.05)
    except serial.SerialException as e:
        print(f"Impossible d'ouvrir {a.port} : {e}\n-> fermez PuTTY / le logger / le dashboard, verifiez le numero du port.")
        sys.exit(1)

    buf = b""; last_stat = [0.0]; nb_lignes = [0]
    def ecouter(duree):
        nonlocal buf
        t_end = time.time() + duree
        while time.time() < t_end:
            buf += ser.read(512)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode(errors="replace").strip()
                if not line:
                    continue
                nb_lignes[0] += 1
                ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
                f_raw.write(f"{ts}  {line}\n")
                if interessant(line, last_stat):
                    if line.startswith("$STAT"):
                        last_stat[0] = time.time()
                    print(f"  {ts}  {line}")
                    extrait.append(f"{ts}  {line}")

    print(f"Ecoute de {a.port} pendant 3 s ...")
    ecouter(3)
    if nb_lignes[0] == 0:
        print("!! Aucune trame recue : carte arretee, mauvais port ou cablage FTDI (RX FTDI -> PA2, GND commun).")
    for i, (cmd, info) in enumerate(SEQ[a.scenario], 1):
        print(f"\n>>> [{i}] envoi : {cmd}      ({info})")
        extrait.append(f">>> {cmd}")
        ser.write((cmd + "\r\n").encode())
        ecouter(a.pause)
    ecouter(ECOUTE_FIN[a.scenario])
    ser.close(); f_raw.close()

    out = os.path.join(outdir, NOM_FICHIER[a.scenario])
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(extrait) + "\n")
    print(f"\nTermine. Extrait pour le rapport : {out}")

if __name__ == "__main__":
    main()
