#!/usr/bin/env bash
set -u
cd "$(dirname "$0")"

TC="${TC:-C:/ST/STM32CubeIDE_1.17.0/STM32CubeIDE/plugins/com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.12.3.rel1.win32_1.1.0.202410251130/tools/bin}"
CC="$TC/arm-none-eabi-gcc"
MODEL=../model
CPU="-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -mthumb"
BASE="$CPU -std=gnu11 -DSTM32F407xx -ffunction-sections -fdata-sections -Wall -Wextra -Wdouble-promotion -fstack-usage --specs=nano.specs"

"$CC" --version | head -1
rm -rf out && mkdir -p out
status=0

for opt in O0 O2 Os; do
  for fc in default off; do
    tag="${opt}_fc${fc}"
    extra=""; [ "$fc" = off ] && extra="-ffp-contract=off"
    mkdir -p "out/$tag"
    for src in fnn_int8 feature_ring; do
      if ! "$CC" $BASE -$opt $extra -I"$MODEL" -c "$MODEL/$src.c" -o "out/$tag/$src.o" 2> "out/$tag/$src.warn"; then
        echo "ECHEC compilation $src ($tag)"; cat "out/$tag/$src.warn"; status=1
      fi
    done
  done
done

echo; echo "== Avertissements (toutes variantes) =="
cat out/*/*.warn | sort | uniq -c | sed 's/^/  /' || true
[ -s /dev/null ] ; ls out/*/*.warn >/dev/null && [ -z "$(cat out/*/*.warn)" ] && echo "  aucun"

echo; echo "== Tailles des objets (octets) =="
"$TC/arm-none-eabi-size" out/*/*.o | sed 's#out/##'

echo; echo "== Pile par fonction (.su, -O0 = configuration Debug du projet) =="
cat out/O0_fcdefault/*.su | sed 's#.*/model/##'
echo "-- -O2 --"; cat out/O2_fcdefault/*.su | sed 's#.*/model/##'

echo; echo "== Instructions FMA (vfma/vfms/vfnma/vfnms) dans le code genere =="
for d in out/*; do
  n=$("$TC/arm-none-eabi-objdump" -d "$d"/*.o | grep -c -E "\svf(n)?m[as]\.f" || true)
  echo "  $(basename "$d") : $n"
done

echo; echo "== Image minimale liee (link_probe.c, -O2) : fonctions de bibliotheque tirees =="
if "$CC" $CPU -O2 -std=gnu11 -ffunction-sections -fdata-sections -I"$MODEL" \
     link_probe.c "$MODEL/fnn_int8.c" "$MODEL/feature_ring.c" \
     --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections -Wl,-Map=out/link_probe.map \
     -lm -o out/link_probe.elf 2> out/link_probe.warn; then
  "$TC/arm-none-eabi-size" out/link_probe.elf
  echo "  symboles cles :"
  "$TC/arm-none-eabi-nm" -S --size-sort out/link_probe.elf \
    | grep -E " (expf|rintf|__ieee754_expf|__aeabi_d[a-z0-9]+|__aeabi_[fi]2d|__aeabi_d2[fi]|fnn_int8_inference|feature_ring_update|ring_v|ring_i)$" \
    | sed 's/^/    /'
else
  echo "ECHEC du lien"; cat out/link_probe.warn; status=1
fi

exit $status
