#ifndef BMS_RTOS_H
#define BMS_RTOS_H

#include <stdint.h>
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "semphr.h"
#include "event_groups.h"
#include "stream_buffer.h"
#include "bms_protect.h"

#define PRIO_SAFETY   5U
#define PRIO_ACQ      4U
#define PRIO_SUPER    3U
#define PRIO_ESTIM    2U
#define PRIO_TELEM    1U
#define PRIO_CMD      1U

#ifndef STACK_SAFETY
#define STACK_SAFETY  384U
#define STACK_ACQ     512U
#define STACK_SUPER   512U
#define STACK_ESTIM   512U
#define STACK_TELEM   768U
#define STACK_CMD     512U
#endif

#define ACQ_PERIOD_MS        100U
#define SAFETY_TIMEOUT_MS    200U
#define SUPER_PERIOD_MS      500U
#define DIAG_PERIOD_MS       5000U
#define IWDG_TIMEOUT_MS      2000U
#define SAMPLE_QUEUE_LEN     10U
#define FRAME_QUEUE_LEN      10U
#define RX_STREAM_SIZE       128U

#define HB_ACQ     (1U << 0)
#define HB_SAFETY  (1U << 1)
#define HB_ESTIM   (1U << 2)
#define HB_TELEM   (1U << 3)
#define HB_CMD     (1U << 4)
#define HB_ALL     (HB_ACQ | HB_SAFETY | HB_ESTIM | HB_TELEM | HB_CMD)

#define WAIT_MS            200U

#define REQ_RESET  (1U << 0)
#define REQ_CLEAR  (1U << 1)

typedef struct {
    uint32_t       seq;
    uint32_t       cyc;
    uint16_t       session;
    uint8_t        ring_reset;
    uint32_t       t_ms;
    BmsCellInput_t cell[2];
    float          sim_soc[2];
    uint8_t        present[2];
    uint8_t        sim_mode;
    uint8_t        inject[2];
} BmsSample_t;

typedef struct {
    BmsSample_t s;
    float       soc[2];
} BmsFrame_t;

typedef struct {
    BmsSample_t sample;
    uint16_t warn[2], fault[2];
    uint8_t  load[2];
    uint8_t  pull_jumper[2];
    uint8_t  clear_done;
    uint16_t clear_left[2];
    uint8_t  inject_req[2];
    uint8_t  info_pending;
    float    soc[2];
    uint32_t acq_overruns;
    uint32_t queue_full;
    uint32_t frames_dropped;
    uint32_t safety_timeouts;
    uint32_t safety_max_lat_us;
} BmsDb_t;

extern QueueHandle_t        g_qSamples;
extern QueueHandle_t        g_qFrames;
extern SemaphoreHandle_t    g_dbMutex;
extern SemaphoreHandle_t    g_uartMutex;
extern StreamBufferHandle_t g_rxStream;
extern EventGroupHandle_t   g_alive;
extern EventGroupHandle_t   g_req;
extern TaskHandle_t         g_hSafety, g_hAcq, g_hEstim, g_hTelem, g_hCmd, g_hSuper;
extern BmsDb_t              g_db;

int  bms_rtos_init(void);

void bms_db_lock(void);
void bms_db_unlock(void);
void bms_db_snapshot(BmsDb_t *out);

void bms_uart_printf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

void T_Safety(void *arg);
void T_Acq(void *arg);
void T_Estim(void *arg);
void T_Telem(void *arg);
void T_Cmd(void *arg);
void T_Super(void *arg);

#endif
