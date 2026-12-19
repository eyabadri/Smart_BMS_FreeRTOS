#include <stdio.h>
#include "main.h"
#include "FreeRTOS.h"
#include "task.h"
#include "fnn_selftest_task.h"
#include "fnn_selftest_core.h"
#include "feature_ring.h"
#include "fnn_int8.h"

extern UART_HandleTypeDef huart2;

static void dwt_init(void)
{
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0;
    DWT->CTRL  |= DWT_CTRL_CYCCNTENA_Msk;
}

static uint32_t dwt_now(void) { return DWT->CYCCNT; }

static float cyc_to_us(uint32_t c) { return (float)c * 1e6f / (float)SystemCoreClock; }

static void print_cycles(const char *name, const fnn_cycles_t *c)
{
    if (c->n == 0) { printf("  %-22s : aucune mesure\r\n", name); return; }
    uint32_t mean = (uint32_t)(c->sum / c->n);
    printf("  %-22s : n=%lu  min %lu  moy %lu  max %lu cycles"
           "  (%.2f / %.2f / %.2f us)\r\n",
           name, (unsigned long)c->n, (unsigned long)c->min, (unsigned long)mean,
           (unsigned long)c->max, cyc_to_us(c->min), cyc_to_us(mean), cyc_to_us(c->max));
}

static void print_check(const char *name, const fnn_check_t *r)
{
    printf("%s : %lu/%lu identiques, ecart max %ld LSB, 1er divergent %ld -> %s\r\n",
           name, (unsigned long)r->ok, (unsigned long)r->n, (long)r->max_diff,
           (long)r->first_bad, r->bad == 0 ? "OK" : "ECHEC");
}

static void print_memory(void)
{
#if (INCLUDE_uxTaskGetStackHighWaterMark == 1)
    UBaseType_t hw = uxTaskGetStackHighWaterMark(NULL);
    printf("  pile tache FNN : %u mots, marge minimale %lu mots (%lu octets)\r\n",
           (unsigned)FNN_TASK_STACK_WORDS, (unsigned long)hw, (unsigned long)hw * 4UL);
#else
    printf("  pile tache FNN : NON MESUREE (INCLUDE_uxTaskGetStackHighWaterMark = 0)\r\n");
#endif
    printf("  heap FreeRTOS  : total %u, libre %u, minimum jamais atteint %u octets\r\n",
           (unsigned)configTOTAL_HEAP_SIZE, (unsigned)xPortGetFreeHeapSize(),
           (unsigned)xPortGetMinimumEverFreeHeapSize());
}

static void periodic_test(void)
{
    fnn_cycles_t period, exec;
    fnn_cycles_reset(&period);
    fnn_cycles_reset(&exec);
    const uint32_t period_cyc = (uint32_t)((uint64_t)SystemCoreClock * FNN_PERIOD_MS / 1000U);
    uint32_t overruns = 0, last_wake = 0;

    feature_ring_reset();
    TickType_t xLastWake = xTaskGetTickCount();
    for (uint32_t k = 0; k < FNN_PERIODIC_CYCLES; k++) {
        vTaskDelayUntil(&xLastWake, pdMS_TO_TICKS(FNN_PERIOD_MS));
        uint32_t t0 = dwt_now();
        if (k > 0) fnn_cycles_add(&period, t0 - last_wake);
        last_wake = t0;

        const float *m = fnn_golden_raw(k);
        float x[5];
        int8_t q;
        feature_ring_update(m[0], m[1], m[2], x);
        (void)fnn_int8_inference(x, &q);

        uint32_t dt = dwt_now() - t0;
        fnn_cycles_add(&exec, dt);
        if (dt > period_cyc) overruns++;
    }
    printf("T5 periodique %u ms x %u :\r\n", (unsigned)FNN_PERIOD_MS, (unsigned)FNN_PERIODIC_CYCLES);
    print_cycles("periode mesuree", &period);
    print_cycles("execution par cycle", &exec);
    printf("  periode nominale %lu cycles ; depassements d'echeance : %lu\r\n",
           (unsigned long)period_cyc, (unsigned long)overruns);
}

static void stream_mode(void)
{
    fnn_cycles_t ring_cyc, inf_cyc;
    fnn_cycles_reset(&ring_cyc);
    fnn_cycles_reset(&inf_cyc);

    printf("READY_STREAM\r\n");
    for (;;) {
        uint8_t cmd;
        if (HAL_UART_Receive(&huart2, &cmd, 1, 1000) != HAL_OK) continue;

        if (cmd == 0xBB) {
            feature_ring_reset();
            fnn_cycles_reset(&ring_cyc);
            fnn_cycles_reset(&inf_cyc);
            HAL_UART_Transmit(&huart2, &cmd, 1, 50);
        } else if (cmd == 0xAA) {
            float m[3];
            if (HAL_UART_Receive(&huart2, (uint8_t *)m, sizeof m, 50) != HAL_OK) continue;
            float x[5];
            int8_t q;
            uint32_t t0 = dwt_now();
            feature_ring_update(m[0], m[1], m[2], x);
            uint32_t t1 = dwt_now();
            (void)fnn_int8_inference(x, &q);
            uint32_t t2 = dwt_now();
            fnn_cycles_add(&ring_cyc, t1 - t0);
            fnn_cycles_add(&inf_cyc,  t2 - t1);
            HAL_UART_Transmit(&huart2, (uint8_t *)&q, 1, 50);
        } else if (cmd == 0xDD) {
            printf("\r\nT6 durees pendant le flux :\r\n");
            print_cycles("feature_ring_update", &ring_cyc);
            print_cycles("fnn_int8_inference", &inf_cyc);
            print_memory();
            printf("END_REPORT\r\n");
        }
    }
}

void vTaskFnnSelftest(void *pvParameters)
{
    (void)pvParameters;
    fnn_check_t r;
    fnn_cycles_t ring_cyc, inf_cyc;

    dwt_init();
    vTaskDelay(pdMS_TO_TICKS(200));

    printf("\r\n=== FNN SOC INT8 - autotest STM32F407 ===\r\n");
    printf("SystemCoreClock = %lu Hz, FreeRTOS %s, tick %u Hz\r\n",
           (unsigned long)SystemCoreClock, tskKERNEL_VERSION_NUMBER, (unsigned)configTICK_RATE_HZ);

    fnn_selftest_sigmoid(&r);
    print_check("T1 sigmoide (256 logits)", &r);

    fnn_selftest_golden(&r, dwt_now, &ring_cyc, &inf_cyc);
    print_check("T2 chaine brute (vecteurs embarques)", &r);

    printf("T3 durees DWT (pendant T2) :\r\n");
    print_cycles("feature_ring_update", &ring_cyc);
    print_cycles("fnn_int8_inference", &inf_cyc);

    printf("T4 memoire :\r\n");
    print_memory();

    periodic_test();

    printf("T4bis memoire apres T5 :\r\n");
    print_memory();

    stream_mode();
}
