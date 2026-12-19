#include "bms_sensors.h"
#include "FreeRTOS.h"
#include "task.h"
volatile int   g_host_real = 0;
volatile float g_host_v[2] = { 3.90f, 3.95f };
volatile float g_host_i[2] = { -0.64f, -0.62f };
volatile uint32_t g_bms_dht_ok[2], g_bms_dht_err[2];
volatile uint8_t  g_bms_dht_last_err[2];
void bms_sensors_init(void) { vTaskDelay(pdMS_TO_TICKS(2000)); }
void bms_sensors_probe(uint8_t present[2]) { present[0] = present[1] = g_host_real ? 1U : 0U; }
void bms_sensors_service(uint32_t tick) { (void)tick; }
void bms_sensors_read_cell(uint8_t c, uint8_t present, const BmsCellInput_t *prev, BmsCellInput_t *out)
{
    (void)prev;
    out->v = present ? g_host_v[c] : 0.0f; out->i = present ? g_host_i[c] : 0.0f; out->t = 21.0f;
    out->ina_ok = present; out->ntc_ok = present;
}
