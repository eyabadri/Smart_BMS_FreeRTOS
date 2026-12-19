#include "bms_rtos.h"
#include "bms_hw.h"
#include "bms_task.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

QueueHandle_t        g_qSamples  = NULL;
QueueHandle_t        g_qFrames   = NULL;
SemaphoreHandle_t    g_dbMutex   = NULL;
SemaphoreHandle_t    g_uartMutex = NULL;
StreamBufferHandle_t g_rxStream  = NULL;
EventGroupHandle_t   g_alive     = NULL;
EventGroupHandle_t   g_req       = NULL;
TaskHandle_t g_hSafety = NULL, g_hAcq = NULL, g_hEstim = NULL,
             g_hTelem  = NULL, g_hCmd = NULL, g_hSuper = NULL;
BmsDb_t g_db;

volatile BmsStatus_t g_bms_status;
volatile uint8_t     g_bms_swd_cmd = 0U;
volatile uint8_t     g_bms_swd_inject[2] = { 0xFFU, 0xFFU };

static char s_tx[256];

void bms_db_lock(void)   { (void)xSemaphoreTake(g_dbMutex, portMAX_DELAY); }
void bms_db_unlock(void) { (void)xSemaphoreGive(g_dbMutex); }

void bms_db_snapshot(BmsDb_t *out)
{
    bms_db_lock();
    *out = g_db;
    bms_db_unlock();
}

void bms_uart_printf(const char *fmt, ...)
{
    va_list ap;
    (void)xSemaphoreTake(g_uartMutex, portMAX_DELAY);
    va_start(ap, fmt);
    int n = vsnprintf(s_tx, sizeof(s_tx), fmt, ap);
    va_end(ap);
    if (n > 0) {
        if (n >= (int)sizeof(s_tx)) { n = (int)sizeof(s_tx) - 1; }
        hw_uart_write(s_tx, n);
    }
    (void)xSemaphoreGive(g_uartMutex);
}

int bms_rtos_init(void)
{
    memset(&g_db, 0, sizeof(g_db));
    g_db.inject_req[0] = 0xFFU;
    g_db.inject_req[1] = 0xFFU;
    memset((void *)&g_bms_status, 0, sizeof(g_bms_status));
    g_bms_status.magic = 0xB45B0002UL;

    g_qSamples  = xQueueCreate(SAMPLE_QUEUE_LEN, sizeof(BmsSample_t));
    g_qFrames   = xQueueCreate(FRAME_QUEUE_LEN, sizeof(BmsFrame_t));
    g_dbMutex   = xSemaphoreCreateMutex();
    g_uartMutex = xSemaphoreCreateMutex();
    g_rxStream  = xStreamBufferCreate(RX_STREAM_SIZE, 1U);
    g_alive     = xEventGroupCreate();
    g_req       = xEventGroupCreate();
    if (g_qSamples == NULL || g_qFrames == NULL || g_dbMutex == NULL || g_uartMutex == NULL ||
        g_rxStream == NULL || g_alive == NULL || g_req == NULL) {
        return -1;
    }
    vQueueAddToRegistry(g_qSamples,  "qSamples");
    vQueueAddToRegistry(g_qFrames,   "qFrames");
    vQueueAddToRegistry(g_dbMutex,   "dbMutex");
    vQueueAddToRegistry(g_uartMutex, "uartMutex");

    if (xTaskCreate(T_Safety, "Safety", STACK_SAFETY, NULL, PRIO_SAFETY, &g_hSafety) != pdPASS) return -2;
    if (xTaskCreate(T_Acq,    "Acq",    STACK_ACQ,    NULL, PRIO_ACQ,    &g_hAcq)    != pdPASS) return -3;
    if (xTaskCreate(T_Super,  "Super",  STACK_SUPER,  NULL, PRIO_SUPER,  &g_hSuper)  != pdPASS) return -4;
    if (xTaskCreate(T_Estim,  "Estim",  STACK_ESTIM,  NULL, PRIO_ESTIM,  &g_hEstim)  != pdPASS) return -5;
    if (xTaskCreate(T_Telem,  "Telem",  STACK_TELEM,  NULL, PRIO_TELEM,  &g_hTelem)  != pdPASS) return -6;
    if (xTaskCreate(T_Cmd,    "Cmd",    STACK_CMD,    NULL, PRIO_CMD,    &g_hCmd)    != pdPASS) return -7;
    return 0;
}
