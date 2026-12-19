#ifndef BMS_PROTECT_H
#define BMS_PROTECT_H

#include <stdint.h>

#define BMS_ALM_UV        (1U << 0)
#define BMS_ALM_OV        (1U << 1)
#define BMS_ALM_OT        (1U << 2)
#define BMS_ALM_OC        (1U << 3)
#define BMS_ALM_INA       (1U << 4)
#define BMS_ALM_NTC       (1U << 5)
#define BMS_ALM_FROZEN    (1U << 6)
#define BMS_ALM_UT        (1U << 7)

#define BMS_UV_WARN_V       3.10f
#define BMS_UV_WARN_CLR_V   3.15f
#define BMS_UV_CUT_V        3.00f
#define BMS_UV_REARM_V      3.20f
#define BMS_OV_WARN_V       4.20f
#define BMS_OV_WARN_CLR_V   4.15f
#define BMS_OV_CUT_V        4.25f
#define BMS_OT_WARN_C       40.0f
#define BMS_OT_WARN_CLR_C   38.0f
#define BMS_OT_CUT_C        45.0f
#define BMS_UT_CUT_C        0.0f
#define BMS_OC_CUT_A        1.50f

#define BMS_DEB_VOLT        5U
#define BMS_DEB_TEMP        5U
#define BMS_DEB_OC          3U
#define BMS_DEB_INA         10U
#define BMS_DEB_NTC         5U
#define BMS_DEB_FROZEN      50U
#define BMS_FROZEN_MIN_I_A  0.05f

typedef struct {
    float   v;
    float   i;
    float   t;
    uint8_t ina_ok;
    uint8_t ntc_ok;
} BmsCellInput_t;

typedef struct {
    uint16_t warn;
    uint16_t fault;
    uint8_t  load_on;
    uint8_t  present;
    uint8_t  armed;
    uint8_t  c_uv, c_ov, c_ot, c_ut, c_oc, c_ina, c_ntc;
    uint16_t c_frozen;
    float    last_v, last_i;
} BmsProtect_t;

void     bms_protect_init(BmsProtect_t *p, uint8_t present);
uint8_t  bms_protect_step(BmsProtect_t *p, const BmsCellInput_t *in);
uint16_t bms_protect_clear(BmsProtect_t *p, const BmsCellInput_t *last);

#endif
