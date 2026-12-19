#!/usr/bin/env python3
import sys
import time
import serial

port = sys.argv[1] if len(sys.argv) > 1 else "COM9"
baud = int(sys.argv[2]) if len(sys.argv) > 2 else 115200
log_path = "fnn_port/host_test/log_carte_T1_T5.txt"

print(f"Ouverture de {port} a {baud} bauds...")
try:
    ser = serial.Serial(port, baudrate=baud, timeout=1.0)
except Exception as e:
    print(f"Erreur d'ouverture de {port}: {e}")
    sys.exit(1)

print("En attente de donnees du STM32 (appuie sur Resume F8 dans CubeIDE)...")
lines = []
t0 = time.time()
while time.time() - t0 < 90:
    line = ser.readline().decode("latin1", errors="replace")
    if line:
        print(line, end="", flush=True)
        lines.append(line)
        t0 = time.time()
        if "READY_STREAM" in line:
            print("\n[CAPTURE TERMINEE : READY_STREAM detecte]")
            break

ser.close()
with open(log_path, "w", encoding="utf-8") as f:
    f.writelines(lines)
print(f"Log sauvegarde dans {log_path} ({len(lines)} lignes).")
