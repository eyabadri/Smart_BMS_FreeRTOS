#include "bms_rtos.h"
#include "bms_hw.h"
#include <string.h>

#define SUPER_MAX_TASKS  10U

static uint32_t s_prev_total = 0U, s_prev_idle = 0U;

static void print_diag(uint32_t uptime_s)
{
    static TaskStatus_t st[SUPER_MAX_TASKS];
    uint32_t total = 0U;
    UBaseType_t n = uxTaskGetSystemState(st, SUPER_MAX_TASKS, &total);

    uint32_t idle = 0U;
    uint16_t free_w[6] = { 0U };
    const TaskHandle_t h[6] = { g_hSafety, g_hAcq, g_hSuper, g_hEstim, g_hTelem, g_hCmd };
    for (UBaseType_t k = 0; k < n; ++k) {
        if (st[k].uxCurrentPriority == tskIDLE_PRIORITY && strcmp(st[k].pcTaskName, "IDLE") == 0) {
            idle = st[k].ulRunTimeCounter;
        }
        for (int j = 0; j < 6; ++j) {
            if (st[k].xHandle == h[j]) { free_w[j] = st[k].usStackHighWaterMark; }
        }
    }
    uint32_t d_total = total - s_prev_total;
    uint32_t d_idle  = idle - s_prev_idle;
    s_prev_total = total;
    s_prev_idle  = idle;
    uint32_t cpu_pm = (d_total > 0U && d_idle <= d_total) ? (1000U - (uint32_t)((1000ULL * d_idle) / d_total)) : 0U;

    BmsDb_t db;
    bms_db_snapshot(&db);
    bms_uart_printf("#DIAG,up=%lu,cpu=%lu.%lu,heap_free=%u,heap_min=%u,"
                    "stk_free=%u/%u/%u/%u/%u/%u,ovr=%lu,qfull=%lu,fdrop=%lu,sto=%lu,lat_us=%lu,rxdrop=%lu\r\n",
                    (unsigned long)uptime_s, (unsigned long)(cpu_pm / 10U), (unsigned long)(cpu_pm % 10U),
                    (unsigned)xPortGetFreeHeapSize(), (unsigned)xPortGetMinimumEverFreeHeapSize(),
                    free_w[0], free_w[1], free_w[2], free_w[3], free_w[4], free_w[5],
                    (unsigned long)db.acq_overruns, (unsigned long)db.queue_full,
                    (unsigned long)db.frames_dropped, (unsigned long)db.safety_timeouts,
                    (unsigned long)db.safety_max_lat_us, (unsigned long)g_bms_rx_dropped);
}

void T_Super(void *arg)
{
    (void)arg;
    uint8_t  wdg_started = 0U;
    uint8_t  reported    = 0U;
    uint32_t ticks = 0U;
    TickType_t last_wake = xTaskGetTickCount();

    for (;;) {
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(SUPER_PERIOD_MS));
        ++ticks;

        EventBits_t alive = xEventGroupGetBits(g_alive);
        if ((alive & HB_ALL) == HB_ALL) {
            xEventGroupClearBits(g_alive, HB_ALL);
            if (!wdg_started) {
                hw_iwdg_start(IWDG_TIMEOUT_MS);
                wdg_started = 1U;
            } else {
                hw_iwdg_refresh();
            }
            reported = 0U;
            hw_led_alive_toggle();
        } else if (wdg_started && !reported) {
            if (xSemaphoreTake(g_uartMutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                (void)xSemaphoreGive(g_uartMutex);
                bms_uart_printf("#DIAG,HB_MISSING=0x%02lx\r\n",
                                (unsigned long)((~alive) & HB_ALL));
            }
            reported = 1U;
        }

        if (((ticks * SUPER_PERIOD_MS) % DIAG_PERIOD_MS) == 0U) {
            print_diag((ticks * SUPER_PERIOD_MS) / 1000U);
        }
    }
}
