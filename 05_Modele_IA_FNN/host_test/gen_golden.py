import os
import sys
import hashlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
N_GOLD = int(sys.argv[1]) if len(sys.argv) > 1 else 1200

raw_path = os.path.join(ROOT, "data", "X_test_raw3.bin")
ref_path = os.path.join(ROOT, "data", "y_np_int8_ref.npy")
raw = np.fromfile(raw_path, dtype="<f4").reshape(-1, 3)[:N_GOLD]
ref = np.load(ref_path).astype(np.int8)[:N_GOLD]
assert len(raw) == N_GOLD and len(ref) == N_GOLD

sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
out = os.path.join(ROOT, "target", "fnn_golden_vectors.h")
with open(out, "w", encoding="ascii") as f:
    f.write("/* fnn_golden_vectors.h - GENERE par host_test/gen_golden.py, ne pas editer.\n")
    f.write(f" * Source : X_test_raw3.bin (sha256 {sha(raw_path)}...) et\n")
    f.write(f" *          y_np_int8_ref.npy (sha256 {sha(ref_path)}...), indices 0..{N_GOLD - 1}.\n")
    f.write(" * UDDS 25 degC, Panasonic 18650PF. A rejouer APRES feature_ring_reset(). */\n")
    f.write("#ifndef FNN_GOLDEN_VECTORS_H\n#define FNN_GOLDEN_VECTORS_H\n#include <stdint.h>\n\n")
    f.write(f"#define FNN_GOLD_N {N_GOLD}u\n\n")
    f.write("/* { V [V], I [A] (decharge < 0), T [degC] } */\n")
    f.write("static const float FNN_GOLD_RAW[FNN_GOLD_N][3] = {\n")
    for v, i, t in raw:
        f.write(f"  {{ {np.format_float_positional(v, unique=True)}f, "
                f"{np.format_float_scientific(i, unique=True)}f, "
                f"{np.format_float_positional(t, unique=True)}f }},\n")
    f.write("};\n\nstatic const int8_t FNN_GOLD_REF[FNN_GOLD_N] = {")
    for k, q in enumerate(ref):
        f.write(("\n  " if k % 20 == 0 else " ") + f"{int(q)},")
    f.write("\n};\n\n#endif /* FNN_GOLDEN_VECTORS_H */\n")
print(f"{out} : {N_GOLD} vecteurs ecrits")
