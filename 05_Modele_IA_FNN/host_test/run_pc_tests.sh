#!/usr/bin/env bash
set -u
cd "$(dirname "$0")"
CF="-std=c11 -O2 -Wall -Wextra -I../model -I../target"
fail=0

run() {  # run <nom> <commande...>
  local name="$1"; shift
  if "$@" > "log_$name.txt" 2>&1; then echo "  [OK]   $name"; else echo "  [ECHEC] $name (voir log_$name.txt)"; fail=1; fi
}

echo "== Integrite des fichiers model/ et data/ =="
(cd .. && sha256sum -c SHA256SUMS.txt --quiet) && echo "  [OK]   empreintes SHA-256" || { echo "  [ECHEC] empreintes"; fail=1; }

echo "== Compilation =="
gcc $CF test_fnn_ref.c       ../model/fnn_int8.c -lm -o test_fnn_ref_O2.exe || fail=1
gcc $CF test_chain_raw.c     ../model/feature_ring.c ../model/fnn_int8.c -lm -o test_chain_raw_O2.exe || fail=1
gcc $CF test_ring_unit.c     ../model/feature_ring.c -lm -o test_ring_unit.exe || fail=1
gcc $CF test_limits.c        ../model/feature_ring.c -lm -o test_limits.exe || fail=1
gcc $CF test_selftest_core.c ../target/fnn_selftest_core.c ../model/feature_ring.c ../model/fnn_int8.c -lm -o test_selftest_core.exe || fail=1

echo "== Execution =="
run etape1_moteur      ./test_fnn_ref_O2.exe ../data/X_test_norm.bin ../data/y_np_int8_ref.npy y_c_int8_O2.bin
run etape2_chaine      ./test_chain_raw_O2.exe ../data/X_test_raw3.bin ../data/y_np_int8_ref.npy ../data/X_test_norm.bin y_chain_int8_O2.bin
run etape3_tampon      ./test_ring_unit.exe
run etape4_limites     ./test_limits.exe
run etape5_unites      python check_units.py
run etape7_autotest    ./test_selftest_core.exe ../data/X_test_raw3.bin
run etape7_script_uart python validate_f407.py --simulate

echo
[ $fail -eq 0 ] && echo "TOUS LES TESTS PC REUSSIS" || echo "AU MOINS UN TEST PC EN ECHEC"
exit $fail
