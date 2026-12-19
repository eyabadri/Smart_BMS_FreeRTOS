#include "bms_protect.h"
#include <string.h>

static float absf(float x) { return (x < 0.0f) ? -x : x; }

static void debounce(uint8_t cond, uint8_t *cnt, uint8_t limit, uint16_t bit, uint16_t *fault)
{
    if (cond) {
        if (*cnt < 255U) { ++(*cnt); }
        if (*cnt >= limit) { *fault |= bit; }
    } else {
        *cnt = 0U;
    }
}

static void hyst(uint8_t set, uint8_t clr, uint16_t bit, uint16_t *warn)
{
    if (set)      { *warn |= bit; }
    else if (clr) { *warn &= (uint16_t)~bit; }
}

void bms_protect_init(BmsProtect_t *p, uint8_t present)
{
    memset(p, 0, sizeof(*p));
    p->present = present ? 1U : 0U;
}

uint8_t bms_protect_step(BmsProtect_t *p, const BmsCellInput_t *in)
{
    if (!p->present) {
        p->warn = 0U;
        p->fault = 0U;
        p->load_on = 0U;
        return 0U;
    }

    debounce(in->ina_ok == 0U, &p->c_ina, BMS_DEB_INA, BMS_ALM_INA, &p->fault);
    debounce(in->ntc_ok == 0U, &p->c_ntc, BMS_DEB_NTC, BMS_ALM_NTC, &p->fault);
    hyst(in->ina_ok == 0U, in->ina_ok != 0U, BMS_ALM_INA, &p->warn);
    hyst(in->ntc_ok == 0U, in->ntc_ok != 0U, BMS_ALM_NTC, &p->warn);

    if (in->ina_ok) {
        debounce(in->v < BMS_UV_CUT_V, &p->c_uv, BMS_DEB_VOLT, BMS_ALM_UV, &p->fault);
        debounce(in->v > BMS_OV_CUT_V, &p->c_ov, BMS_DEB_VOLT, BMS_ALM_OV, &p->fault);
        debounce(absf(in->i) > BMS_OC_CUT_A, &p->c_oc, BMS_DEB_OC, BMS_ALM_OC, &p->fault);
        hyst(in->v < BMS_UV_WARN_V, in->v > BMS_UV_WARN_CLR_V, BMS_ALM_UV, &p->warn);
        hyst(in->v > BMS_OV_WARN_V, in->v < BMS_OV_WARN_CLR_V, BMS_ALM_OV, &p->warn);
        hyst(absf(in->i) > BMS_OC_CUT_A, absf(in->i) <= BMS_OC_CUT_A, BMS_ALM_OC, &p->warn);

        uint8_t frozen = (p->load_on != 0U) && (absf(in->i) > BMS_FROZEN_MIN_I_A) &&
                         (in->v == p->last_v) && (in->i == p->last_i);
        if (frozen) {
            if (p->c_frozen < 65535U) { ++p->c_frozen; }
            if (p->c_frozen >= BMS_DEB_FROZEN) { p->fault |= BMS_ALM_FROZEN; }
        } else {
            p->c_frozen = 0U;
        }
        p->last_v = in->v;
        p->last_i = in->i;
    }

    if (in->ntc_ok) {
        debounce(in->t > BMS_OT_CUT_C, &p->c_ot, BMS_DEB_TEMP, BMS_ALM_OT, &p->fault);
        debounce(in->t < BMS_UT_CUT_C, &p->c_ut, BMS_DEB_TEMP, BMS_ALM_UT, &p->fault);
        hyst(in->t > BMS_OT_WARN_C, in->t < BMS_OT_WARN_CLR_C, BMS_ALM_OT, &p->warn);
        hyst(in->t < BMS_UT_CUT_C, in->t > (BMS_UT_CUT_C + 2.0f), BMS_ALM_UT, &p->warn);
    }

    if (!p->armed && p->fault == 0U && in->ina_ok && in->ntc_ok) {
        p->armed = 1U;
    }
    p->load_on = (p->armed && p->fault == 0U) ? 1U : 0U;
    return p->load_on;
}

uint16_t bms_protect_clear(BmsProtect_t *p, const BmsCellInput_t *last)
{
    uint16_t keep = 0U;
    const uint16_t f = p->fault;

    if ((f & BMS_ALM_UV) && !(last->ina_ok && last->v >= BMS_UV_REARM_V))        keep |= BMS_ALM_UV;
    if ((f & BMS_ALM_OV) && !(last->ina_ok && last->v <= BMS_OV_WARN_CLR_V))     keep |= BMS_ALM_OV;
    if ((f & BMS_ALM_OC) && !(last->ina_ok && absf(last->i) <= BMS_OC_CUT_A))    keep |= BMS_ALM_OC;
    if ((f & BMS_ALM_INA) && !last->ina_ok)                                      keep |= BMS_ALM_INA;
    if ((f & BMS_ALM_NTC) && !last->ntc_ok)                                      keep |= BMS_ALM_NTC;
    if ((f & BMS_ALM_OT) && !(last->ntc_ok && last->t <= BMS_OT_WARN_CLR_C))     keep |= BMS_ALM_OT;
    if ((f & BMS_ALM_UT) && !(last->ntc_ok && last->t > (BMS_UT_CUT_C + 2.0f)))  keep |= BMS_ALM_UT;

    p->fault = keep;
    p->c_uv = p->c_ov = p->c_ot = p->c_ut = p->c_oc = p->c_ina = p->c_ntc = 0U;
    p->c_frozen = 0U;
    p->load_on = (p->armed && p->fault == 0U) ? 1U : 0U;
    return keep;
}
