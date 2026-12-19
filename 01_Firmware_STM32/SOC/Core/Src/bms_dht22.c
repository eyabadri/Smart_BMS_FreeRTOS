#include "bms_dht22.h"

int bms_dht22_bits_from_widths(const uint16_t width_us[40], uint8_t bytes[5])
{
    for (int k = 0; k < 5; ++k) {
        bytes[k] = 0U;
    }
    for (int k = 0; k < 40; ++k) {
        uint16_t w = width_us[k];
        if (w < 8U || w > 110U) {
            return -1;
        }
        if (w > BMS_DHT_BIT1_MIN_US) {
            bytes[k / 8] |= (uint8_t)(0x80U >> (k % 8));
        }
    }
    return 0;
}

int bms_dht22_decode(const uint8_t b[5], float *temp_c, float *rh)
{
    uint8_t sum = (uint8_t)(b[0] + b[1] + b[2] + b[3]);
    if (sum != b[4]) {
        return BMS_DHT_E_CRC;
    }
    if ((b[0] | b[1] | b[2] | b[3] | b[4]) == 0U) {
        return BMS_DHT_E_RANGE;
    }
    uint16_t raw_rh = (uint16_t)(((uint16_t)b[0] << 8) | b[1]);
    uint16_t raw_t  = (uint16_t)(((uint16_t)b[2] << 8) | b[3]);
    float h = (float)raw_rh / 10.0f;
    float t = (float)(raw_t & 0x7FFFU) / 10.0f;
    if ((raw_t & 0x8000U) != 0U) {
        t = -t;
    }
    if (h < 0.0f || h > 100.0f || t < -40.0f || t > 80.0f) {
        return BMS_DHT_E_RANGE;
    }
    if (temp_c) { *temp_c = t; }
    if (rh)     { *rh = h; }
    return BMS_DHT_OK;
}

#ifndef BMS_DHT22_HOST_TEST
#include "main.h"
#include "FreeRTOS.h"
#include "task.h"

typedef struct {
    GPIO_TypeDef *port;
    uint16_t      pin;
} DhtPin_t;

static const DhtPin_t s_pin[2] = {
    { GPIOA, GPIO_PIN_1 },
    { GPIOB, GPIO_PIN_0 },
};

volatile uint32_t g_bms_dht_ok[2]       = { 0U, 0U };
volatile uint32_t g_bms_dht_err[2]      = { 0U, 0U };
volatile uint8_t  g_bms_dht_last_err[2] = { BMS_DHT_E_NORESP, BMS_DHT_E_NORESP };

static float      s_temp[2]    = { 25.0f, 25.0f };
static TickType_t s_last_ok[2] = { 0U, 0U };
static uint8_t    s_has[2]     = { 0U, 0U };
static uint32_t   s_cyc_per_us = 84U;

static inline uint32_t now_cyc(void)
{
    return DWT->CYCCNT;
}

static void delay_us(uint32_t us)
{
    const uint32_t t0 = now_cyc();
    const uint32_t n  = us * s_cyc_per_us;
    while ((now_cyc() - t0) < n) {
    }
}

static inline uint32_t line(const DhtPin_t *p)
{
    return ((p->port->IDR & p->pin) != 0U) ? 1U : 0U;
}

static int32_t wait_level(const DhtPin_t *p, uint32_t level, uint32_t timeout_us)
{
    const uint32_t t0  = now_cyc();
    const uint32_t lim = timeout_us * s_cyc_per_us;
    while (line(p) != level) {
        if ((now_cyc() - t0) > lim) {
            return -1;
        }
    }
    return (int32_t)((now_cyc() - t0) / s_cyc_per_us);
}

static int dht_read_frame(const DhtPin_t *p, uint8_t bytes[5])
{
    uint16_t w[40];
    int err = BMS_DHT_OK;

    vTaskSuspendAll();

    p->port->BSRR = (uint32_t)p->pin << 16U;
    delay_us(1100U);
    p->port->BSRR = (uint32_t)p->pin;

    if (wait_level(p, 1U, 60U) < 0) {
        err = BMS_DHT_E_RELEASE;
    } else if (wait_level(p, 0U, 200U) < 0) {
        err = BMS_DHT_E_NORESP;
    } else if (wait_level(p, 1U, 120U) < 0) {
        err = BMS_DHT_E_RESP_LOW;
    } else if (wait_level(p, 0U, 120U) < 0) {
        err = BMS_DHT_E_RESP_HIGH;
    } else {
        for (int k = 0; k < 40; ++k) {
            if (wait_level(p, 1U, 100U) < 0) {
                err = BMS_DHT_E_BIT;
                break;
            }
            int32_t hi = wait_level(p, 0U, 120U);
            if (hi < 0) {
                err = BMS_DHT_E_BIT;
                break;
            }
            w[k] = (uint16_t)hi;
        }
    }

    (void)xTaskResumeAll();

    if (err != BMS_DHT_OK) {
        return err;
    }
    return (bms_dht22_bits_from_widths(w, bytes) == 0) ? BMS_DHT_OK : BMS_DHT_E_BIT;
}

static void dht_read(uint8_t cell)
{
    uint8_t b[5];
    float   t = 0.0f;
    int     err = dht_read_frame(&s_pin[cell], b);
    if (err == BMS_DHT_OK) {
        err = bms_dht22_decode(b, &t, NULL);
    }
    if (err == BMS_DHT_OK) {
        s_temp[cell]    = t;
        s_last_ok[cell] = xTaskGetTickCount();
        s_has[cell]     = 1U;
        g_bms_dht_ok[cell]++;
    } else {
        g_bms_dht_err[cell]++;
    }
    g_bms_dht_last_err[cell] = (uint8_t)err;
}

void BmsDht_Init(void)
{
    GPIO_InitTypeDef g = { 0 };

    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();

    for (int c = 0; c < 2; ++c) {
        s_pin[c].port->BSRR = (uint32_t)s_pin[c].pin;
    }
    g.Mode  = GPIO_MODE_OUTPUT_OD;
    g.Pull  = GPIO_PULLUP;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    g.Pin   = s_pin[0].pin;
    HAL_GPIO_Init(s_pin[0].port, &g);
    g.Pin   = s_pin[1].pin;
    HAL_GPIO_Init(s_pin[1].port, &g);

    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL        |= DWT_CTRL_CYCCNTENA_Msk;
    s_cyc_per_us = SystemCoreClock / 1000000U;
    if (s_cyc_per_us == 0U) {
        s_cyc_per_us = 1U;
    }
}

void BmsDht_StartupRead(void)
{
    vTaskDelay(pdMS_TO_TICKS(2000));
    dht_read(0U);
    vTaskDelay(pdMS_TO_TICKS(50));
    dht_read(1U);
}

void BmsDht_Service(uint32_t tick)
{
    uint32_t phase = tick % BMS_DHT_PERIOD_TICKS;
    if (phase == 0U) {
        dht_read(0U);
    } else if (phase == (BMS_DHT_PERIOD_TICKS / 2U)) {
        dht_read(1U);
    }
}

int BmsDht_GetCelsius(uint8_t cell, float *temp_c)
{
    if (cell > 1U || temp_c == NULL || s_has[cell] == 0U) {
        return -1;
    }
    if ((xTaskGetTickCount() - s_last_ok[cell]) > pdMS_TO_TICKS(BMS_DHT_STALE_MS)) {
        return -1;
    }
    *temp_c = s_temp[cell];
    return 0;
}
#endif
