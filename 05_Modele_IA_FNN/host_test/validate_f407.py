#!/usr/bin/env python3
"""
validate_f407.py — validation exhaustive du FNN sur STM32F407 par UART
(etape T6 de fnn_selftest_task.c). Derive de validate_exhaustive.py du stage.

PROTOCOLE (115200 bauds, 8N1)
  PC -> carte : 0xBB                         -> carte : 0xBB  (tampon remis a zero)
  PC -> carte : 0xAA + V,I,T float32 LE      -> carte : 1 octet int8 (code SOC)
  PC -> carte : 0xDD                         -> carte : rapport texte ... "END_REPORT"

CRITERE (fixe AVANT l'experience) : N/N codes identiques a y_np_int8_ref.npy.
Un seul timeout invalide le run (la carte est stateful) : arret immediat.

Usage :
  python validate_f407.py --port COM6              # 224 187 echantillons (~5 min)
  python validate_f407.py --port COM6 --n 20000    # essai court
  python validate_f407.py --simulate               # carte SIMULEE sur PC (teste le script)

Prerequis : pip install pyserial numpy ; terminal serie (PuTTY...) FERME ;
session de debug arretee ; la carte a affiche "READY_STREAM".
"""
import argparse
import ctypes
import os
import struct
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "data"))
OUT_SCALE, OUT_ZP = 0.00390625, -128

class SimulatedBoard:

    def __init__(self):
        dll = os.path.join(HERE, "fnn_chain_sim.dll")
        src = [os.path.join(HERE, "..", "model", f) for f in ("fnn_int8.c", "feature_ring.c")]
        subprocess.run(["gcc", "-std=c11", "-O2", "-shared", "-I" + os.path.join(HERE, "..", "model"),
                        *src, "-lm", "-o", dll], check=True)
        self.lib = ctypes.CDLL(dll)
        self.lib.fnn_int8_inference.restype = ctypes.c_float
        self.rx = bytearray()
        self.tx = bytearray()

    def write(self, data):
        self.rx += data
        while self.rx:
            c = self.rx[0]
            if c == 0xBB:
                self.lib.feature_ring_reset()
                self.tx += b"\xBB"
                del self.rx[:1]
            elif c == 0xAA:
                if len(self.rx) < 13:
                    return
                v, i, t = struct.unpack("<3f", bytes(self.rx[1:13]))
                x = (ctypes.c_float * 5)()
                q = ctypes.c_int8()
                self.lib.feature_ring_update(ctypes.c_float(v), ctypes.c_float(i), ctypes.c_float(t), x)
                self.lib.fnn_int8_inference(x, ctypes.byref(q))
                self.tx += struct.pack("b", q.value)
                del self.rx[:13]
            elif c == 0xDD:
                self.tx += b"\r\nT6 (simulation PC : pas de mesure DWT)\r\nEND_REPORT\r\n"
                del self.rx[:1]
            else:
                del self.rx[:1]

    def read(self, n=1):
        out, self.tx = bytes(self.tx[:n]), self.tx[n:]
        return out

    def readline(self):
        k = self.tx.find(b"\n")
        return self.read(len(self.tx) if k < 0 else k + 1)

    def reset_input_buffer(self):
        self.tx.clear()

    def close(self):
        pass

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="port serie, ex. COM6")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--n", type=int, default=0, help="nombre d'echantillons (0 = tous)")
    ap.add_argument("--simulate", action="store_true", help="carte simulee sur PC (test du script)")
    ap.add_argument("--timeout", type=float, default=5.0)
    args = ap.parse_args()
    if not args.simulate and not args.port:
        ap.error("--port obligatoire (ou --simulate)")

    X = np.fromfile(os.path.join(DATA, "X_test_raw3.bin"), dtype="<f4").reshape(-1, 3)
    ref = np.load(os.path.join(DATA, "y_np_int8_ref.npy")).astype(np.int8)
    y_true = np.load(os.path.join(DATA, "y_test_true.npy")).astype(np.float64)
    if len(X) != len(ref):
        sys.exit(f"ERREUR : {len(X)} vecteurs mais {len(ref)} references")
    N = len(X) if args.n <= 0 else min(args.n, len(X))
    mode = "SIMULATION PC (pas une validation materielle)" if args.simulate else f"CARTE sur {args.port}"

    print("=" * 66)
    print(" VALIDATION FNN INT8 — STM32F407 —", mode)
    print("=" * 66)
    print(f"Echantillons : {N} / {len(X)} ; transfert seul ~{N * 14 * 10 / args.baud / 60:.1f} min "
          f"(+ latence USB-serie par echantillon, a mesurer)")

    if args.simulate:
        ser = SimulatedBoard()
    else:
        try:
            import serial
        except ImportError:
            sys.exit("pyserial manquant : pip install pyserial")
        try:
            ser = serial.Serial(args.port, args.baud, timeout=args.timeout)
        except serial.SerialException as e:
            sys.exit(f"ERREUR port {args.port} : {e}\n-> terminal serie ferme ? debug arrete ?")
        time.sleep(0.3)

    ack = b""
    for essai in range(4):
        if not args.simulate:
            time.sleep(1.2)
        ser.reset_input_buffer()
        ser.write(b"\xBB")
        ack = ser.read(1)
        if ack == b"\xBB":
            break
        print(f"  reset : tentative {essai + 1}/4 sans acquittement")
    if ack != b"\xBB":
        sys.exit("ERREUR : pas d'acquittement 0xBB. La carte affiche-t-elle READY_STREAM ? -> RESET puis relancer.")

    chip = np.zeros(N, dtype=np.int8)
    t0 = time.time()
    timeout_at = None
    for i in range(N):
        ser.write(b"\xAA" + X[i].tobytes())
        rx = ser.read(1)
        if len(rx) != 1:
            timeout_at = i
            print(f"\n*** TIMEOUT a i={i} — RUN INVALIDE (historique du tampon perdu) ***")
            break
        chip[i] = struct.unpack("b", rx)[0]
        if (i + 1) % 20000 == 0:
            bad = int((chip[:i + 1] != ref[:i + 1]).sum())
            print(f"  {i + 1:>7}/{N}  divergences={bad}")
    elapsed = time.time() - t0

    report = []
    if timeout_at is None:
        ser.write(b"\xDD")
        deadline = time.time() + 5
        while time.time() < deadline:
            line = ser.readline().decode(errors="replace").rstrip()
            if line:
                report.append(line)
            if line == "END_REPORT":
                break
    ser.close()

    n_done = N if timeout_at is None else timeout_at
    diff = chip[:n_done] != ref[:n_done]
    nbad = int(diff.sum())
    tag = "sim" if args.simulate else "f407"
    np.save(os.path.join(HERE, f"y_chip_{tag}.npy"), chip[:n_done])

    print("\n" + "=" * 66)
    print(" VERDICT")
    print("=" * 66)
    print(f"Echantillons traites : {n_done}/{N}   ({elapsed:.1f} s)")
    print(f"Identiques           : {n_done - nbad}")
    print(f"Divergences          : {nbad}")
    if nbad:
        idx = np.where(diff)[0]
        d = np.abs(chip[idx].astype(int) - ref[idx].astype(int))
        print(f"Ecart max            : {d.max()} LSB ; indices {idx.min()}..{idx.max()}")
        for j in idx[:10]:
            print(f"   i={j:>7}  carte={chip[j]:>5}  ref={ref[j]:>5}")
    ok = nbad == 0 and timeout_at is None and n_done == N
    print(f"Resultat             : {'REUSSI (bit-exact)' if ok else 'ECHEC'}  [{mode}]")
    if timeout_at is None:
        soc = (chip[:n_done].astype(np.float64) - OUT_ZP) * OUT_SCALE
        rmse = np.sqrt(np.mean((soc - y_true[:n_done]) ** 2)) * 100
        print(f"RMSE SOC (sur {n_done} ech.) : {rmse:.3f} %  (PC, meme jeu complet : 1,119 %)")
    if report:
        print("\nRapport de la carte :")
        for line in report:
            print("  " + line)
    print(f"\nSorties sauvegardees : y_chip_{tag}.npy")
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
