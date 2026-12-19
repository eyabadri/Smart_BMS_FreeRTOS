#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
S=../../01_Firmware_STM32/SOC; C=$S/Core; K=$S/FreeRTOS
APP="$C/Src/bms_rtos.c $C/Src/task_acq.c $C/Src/task_safety.c $C/Src/task_estim.c $C/Src/task_telem.c $C/Src/task_cmd.c $C/Src/task_super.c $C/Src/bms_protect.c $C/Src/bms_ring.c $C/Src/fnn_int8.c"
KER="$K/Source/tasks.c $K/Source/queue.c $K/Source/list.c $K/Source/stream_buffer.c $K/Source/event_groups.c $K/portable/heap_4.c posix/port.c posix/utils/wait_for_event.c"
STK="-DSTACK_SAFETY=8192 -DSTACK_ACQ=8192 -DSTACK_SUPER=8192 -DSTACK_ESTIM=8192 -DSTACK_TELEM=8192 -DSTACK_CMD=8192"
gcc -std=gnu11 -O1 -g -pthread -Wall -Wno-unused-parameter -Wno-unused-variable $STK -Iinc -I$C/Inc -I$K/include -Iposix -Iposix/utils \
    $APP $KER src/hw_host.c src/sensors_host.c src/main_host.c -lm -o bms_host
./bms_host sim
./bms_host real
