import glob
import os
import re
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
DT_ROOT = os.path.normpath(os.path.join(ROOT, "..", "dossier technique", "Data ML Pipeline"))
UDDS_CSV = os.path.join(DT_ROOT, "panasonic_pipeline_25degC", "panasonic_pipeline_25degC",
                        "output_25degC", "features",
                        "03-21-17_00.29_25degC_UDDS_Pan18650PF_features.csv")
TRAIN_CSV_DIR = os.path.join(DT_ROOT, "panosonic data training", "fnn", "fnn training csv files")
QN = 2.9
WINDOW_S = 50.0
FEAT_WINDOW = 505

fails = 0

def check(name, ok, detail):
    global fails
    print(f"  [{'OK ' if ok else 'KO '}] {name} : {detail}")
    if not ok:
        fails += 1

def c_array(path, name):
    txt = open(path, encoding="utf-8").read()
    m = re.search(rf"{name}\[5\]\s*=\s*\{{(.*?)\}};", txt, re.S)
    body = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)
    return np.array([float(t.rstrip("f")) for t in re.findall(r"-?\d+\.\d+f", body)],
                    dtype=np.float32)

print("== U1/U2 : scaler ==")
mean_npy = np.load(os.path.join(ROOT, "data", "scaler_mean.npy"))
scale_npy = np.load(os.path.join(ROOT, "data", "scaler_scale.npy"))
fr = os.path.join(ROOT, "model", "feature_ring.c")
tu = os.path.join(HERE, "test_ring_unit.c")
for nm, npy in (("SC_MEAN", mean_npy), ("SC_SCALE", scale_npy)):
    c = c_array(fr, nm)
    check(f"U1 {nm} feature_ring.c vs .npy", np.array_equal(c, npy.astype(np.float32)),
          f"npy {npy.dtype} {npy.shape}, ecart max {np.abs(c.astype(np.float64) - npy).max():.2e}")
    check(f"U2 {nm} test_ring_unit.c vs feature_ring.c", np.array_equal(c, c_array(tu, nm)), "copie")

print("== U3 : alignement X_test_raw3.bin <-> CSV UDDS ==")
df = pd.read_csv(UDDS_CSV, usecols=["Time_s", "Voltage", "Current", "Ah", "Batt_Temp_degC"])
raw = np.fromfile(os.path.join(ROOT, "data", "X_test_raw3.bin"), dtype="<f4").reshape(-1, 3)
csv3 = df[["Voltage", "Current", "Batt_Temp_degC"]].to_numpy(np.float32)
n = min(len(df), len(raw))
print(f"  CSV pipeline local : {len(df)} lignes ; X_test_raw3.bin : {len(raw)} echantillons")
d3 = np.abs(df[["Voltage", "Current", "Batt_Temp_degC"]].to_numpy()[:n] - raw[:n].astype(np.float64))
check("U3 memes mesures sur la longueur commune (offset 0)", d3.max() < 1e-6,
      f"{n} lignes, ecart max V/I/T {d3.max(0)[0]:.1e} / {d3.max(0)[1]:.1e} / {d3.max(0)[2]:.1e}")

print("== U4 : signe du courant (Ah integre vs integrale de I.dt) ==")
t = df["Time_s"].to_numpy()
I = df["Current"].to_numpy()
ah_int = np.concatenate([[0.0], np.cumsum(0.5 * (I[1:] + I[:-1]) * np.diff(t)) / 3600.0])
ah = df["Ah"].to_numpy() - df["Ah"].iloc[0]
err_ah = np.abs(ah_int - ah).max()
check("U4 Ah == integrale(I dt) avec I<0 en decharge", err_ah < 0.01,
      f"ecart max {err_ah * 1000:.2f} mAh sur {ah.min():.3f} Ah -> courant negatif = decharge")

print("== U5 : etiquette SOC ==")
y_true = np.load(os.path.join(ROOT, "data", "y_test_true.npy")).astype(np.float64)
soc_csv = 1.0 + df["Ah"].to_numpy()[:n] / QN
check("U5 y_test_true == 1 + Ah/2.9", np.abs(soc_csv - y_true[:n]).max() < 1e-6,
      f"ecart max {np.abs(soc_csv - y_true[:n]).max():.2e}, SOC de {y_true.max():.3f} a {y_true.min():.3f}")

print("== U6 : periode d'echantillonnage et fenetre ==")
dt = np.diff(df["Time_s"].to_numpy())
print(f"  UDDS : dt median {np.median(dt):.6f} s, moyen {dt.mean():.6f} s, "
      f"p1 {np.percentile(dt, 1):.4f} / p99 {np.percentile(dt, 99):.4f} s, max {dt.max():.3f} s")
print(f"         frequence mediane {1 / np.median(dt):.3f} Hz ; "
      f"W = round({WINDOW_S}/dt_median) = {int(round(WINDOW_S / np.median(dt)))}")
gaps = int((dt > 0.5).sum())
print(f"         pas > 0,5 s : {gaps}")
Ws = []
for f in sorted(glob.glob(os.path.join(TRAIN_CSV_DIR, "*.csv"))):
    t = pd.read_csv(f, usecols=["Time"])["Time"].to_numpy()
    d = np.median(np.diff(t))
    W = int(round(WINDOW_S / d))
    Ws.append(W)
    print(f"  {os.path.basename(f)[-38:]:>38} : dt median {d:.6f} s -> W = {W}")
check("U6 W de l'UDDS == FEAT_WINDOW (505)",
      int(round(WINDOW_S / np.median(dt))) == FEAT_WINDOW, "fenetre du firmware")
print(f"  W des fichiers d'entrainement disponibles : {sorted(set(Ws))}")
print(f"  A exactement 10,000 Hz (dt=0,1 s), la meme regle donnerait W = {int(round(WINDOW_S / 0.1))}")

print("\n" + "=" * 62)
print(f" Coherence unites/scaler/periode : {'REUSSI' if fails == 0 else f'{fails} ECHEC(S)'}")
print("=" * 62)
sys.exit(1 if fails else 0)
