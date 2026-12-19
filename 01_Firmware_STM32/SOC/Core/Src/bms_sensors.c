#include "bms_sensors.h"
#include "bms_task.h"
#include "bms_dht22.h"
#include "ina219.h"
#include "main.h"

extern I2C_HandleTypeDef hi2c1;

static INA219_t s_ina[2];
static uint8_t  s_err_cnt[2];
static float    s_last_t[2] = { 25.0f, 25.0f };

void bms_sensors_init(void)
{
    BmsDht_Init();
    BmsDht_StartupRead();
}

void bms_sensors_probe(uint8_t present[2])
{
#if BMS_FORCE_SIMULATION
    present[0] = 0U;
    present[1] = 0U;
#else
    present[0] = (INA219_Init(&s_ina[0], &hi2c1, BMS_INA219_ADDR_C1) == HAL_OK) ? 1U : 0U;
    present[1] = (INA219_Init(&s_ina[1], &hi2c1, BMS_INA219_ADDR_C2) == HAL_OK) ? 1U : 0U;
#endif
    s_err_cnt[0] = 0U;
    s_err_cnt[1] = 0U;
    s_last_t[0]  = 25.0f;
    s_last_t[1]  = 25.0f;
}

void bms_sensors_service(uint32_t tick)
{
    BmsDht_Service(tick);
}

void bms_sensors_read_cell(uint8_t c, uint8_t present, const BmsCellInput_t *prev,
                           BmsCellInput_t *out)
{
    out->ina_ok = 0U;
    out->ntc_ok = 0U;
    out->v = prev->v;
    out->i = prev->i;
    out->t = s_last_t[c];

    if (present == 0U) {
        out->v = 0.0f;
        out->i = 0.0f;
        out->t = 25.0f;
        return;
    }

    float v_bus = 0.0f, v_sh = 0.0f, i_ma = 0.0f;
    if (INA219_ReadBusVoltage(&s_ina[c], &v_bus) == HAL_OK &&
        INA219_ReadShuntVoltage(&s_ina[c], &v_sh) == HAL_OK &&
        INA219_ReadCurrent(&s_ina[c], &i_ma) == HAL_OK) {
        out->v      = v_bus + v_sh;
        out->i      = (i_ma / 1000.0f) * BMS_DISCHARGE_SIGN;
        out->ina_ok = 1U;
        s_err_cnt[c] = 0U;
    } else {
        if (s_err_cnt[c] < 255U) { ++s_err_cnt[c]; }
        if (s_err_cnt[c] >= 10U) {
            (void)INA219_Init(&s_ina[c], s_ina[c].hi2c, s_ina[c].addr);
            s_err_cnt[c] = 0U;
        }
    }

    float tc = 25.0f;
    if (BmsDht_GetCelsius(c, &tc) == 0) {
        out->t      = tc;
        out->ntc_ok = 1U;
        s_last_t[c] = tc;
    }
}
