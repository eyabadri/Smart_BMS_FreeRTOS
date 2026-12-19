#include "bms_rtos.h"
#include "bms_hw.h"
#include "bms_task.h"
#include "bms_sensors.h"
#include <math.h>
#include <string.h>

enum { INJ_NONE = 0, INJ_UV, INJ_OV, INJ_OT, INJ_UT, INJ_OC, INJ_INA, INJ_NTC, INJ_FROZEN, INJ_COUNT };

static uint8_t        s_sim_mode = 1U;
static uint8_t        s_present[2];
static BmsCellInput_t s_last_in[2];
static float          s_sim_soc[2] = { 0.96f, 0.91f };
static uint32_t       s_sim_step;
static uint8_t        s_inject[2];
static float          s_frz_v[2], s_frz_i[2];

static float clampf(float x, float lo, float hi)
{
    if (x < lo) return lo;
    if (x > hi) return hi;
    return x;
}

static float sim_ocv_18650pf(float soc)
{
    float s = clampf(soc, 0.0f, 1.0f);
    return 3.05f + 0.95f * sqrtf(s) + 0.18f * s;
}

static void new_session(void)
{
    bms_sensors_probe(s_present);
    s_sim_mode = (s_present[0] == 0U && s_present[1] == 0U) ? 1U : 0U;
    if (s_sim_mode) { s_present[0] = 1U; s_present[1] = 1U; }
    s_sim_soc[0] = 0.96f;
    s_sim_soc[1] = 0.91f;
    s_sim_step   = 0U;
    s_inject[0]  = INJ_NONE;
    s_inject[1]  = INJ_NONE;
    memset(s_last_in, 0, sizeof(s_last_in));
}

static uint8_t step_simulation(BmsCellInput_t in[2], const uint8_t load[2])
{
    const float dt_sec   = (float)ACQ_PERIOD_MS / 1000.0f;
    const float t_sec    = (float)s_sim_step * dt_sec;
    const float c_as     = 2.9f * 3600.0f;
    const float r_int[2] = { 0.045f, 0.055f };
    const float v_ofs[2] = { 0.0f, -0.02f };
    const float t_base[2] = { 25.5f, 26.0f };
    const float t_gain[2] = { 6.0f, 7.5f };
    uint8_t ring_reset = 0U;

    for (int c = 0; c < 2; ++c) {
        float cur = -(sim_ocv_18650pf(s_sim_soc[c]) / BMS_SIM_LOAD_OHM)
                    + 0.01f * sinf(t_sec * (0.8f + 0.1f * (float)c));
        if (load[c] == 0U) { cur = 0.0f; }
        s_sim_soc[c] = clampf(s_sim_soc[c] + (cur * dt_sec) / c_as, 0.02f, 1.0f);
        in[c].i      = cur;
        in[c].v      = sim_ocv_18650pf(s_sim_soc[c]) + cur * r_int[c] + v_ofs[c];
        in[c].t      = t_base[c] + t_gain[c] * (1.0f - s_sim_soc[c]);
        in[c].ina_ok = 1U;
        in[c].ntc_ok = 1U;
    }
    if (s_sim_soc[0] <= 0.03f && s_sim_soc[1] <= 0.03f) {
        s_sim_soc[0] = 0.96f;
        s_sim_soc[1] = 0.91f;
        ring_reset   = 1U;
    }
    ++s_sim_step;
    return ring_reset;
}

static void apply_injection(int c, BmsCellInput_t *in)
{
    switch (s_inject[c]) {
    case INJ_UV:     in->v = 2.90f;  break;
    case INJ_OV:     in->v = 4.30f;  break;
    case INJ_OT:     in->t = 60.0f;  break;
    case INJ_UT:     in->t = -5.0f;  break;
    case INJ_OC:     in->i = -2.00f; break;
    case INJ_INA:    in->ina_ok = 0U; in->v = s_last_in[c].v; in->i = s_last_in[c].i; break;
    case INJ_NTC:    in->ntc_ok = 0U; break;
    case INJ_FROZEN: in->v = s_frz_v[c]; in->i = s_frz_i[c]; break;
    default: break;
    }
}

void T_Acq(void *arg)
{
    (void)arg;
    uint32_t seq = 0U, free_tick = 0U;
    uint16_t session = 0U;

    bms_sensors_init();
    new_session();
    bms_db_lock();
    g_db.info_pending = 1U;
    bms_db_unlock();

    const TickType_t period = pdMS_TO_TICKS(ACQ_PERIOD_MS);
    TickType_t last_wake = xTaskGetTickCount();

    for (;;) {
        if ((xEventGroupClearBits(g_req, REQ_RESET) & REQ_RESET) != 0U) {
            new_session();
            ++session;
            seq = 0U;
            bms_db_lock();
            g_db.info_pending = 2U;
            bms_db_unlock();
        }

        uint8_t load[2];
        bms_db_lock();
        for (int c = 0; c < 2; ++c) {
            uint8_t req = g_db.inject_req[c];
            if (req != 0xFFU) {
                g_db.inject_req[c] = 0xFFU;
                if (s_sim_mode && req < INJ_COUNT) {
                    s_inject[c] = req;
                    if (req == INJ_FROZEN) { s_frz_v[c] = s_last_in[c].v; s_frz_i[c] = s_last_in[c].i; }
                }
            }
            load[c] = g_db.load[c];
        }
        bms_db_unlock();

        BmsSample_t smp;
        memset(&smp, 0, sizeof(smp));
        if (s_sim_mode) {
            smp.ring_reset = step_simulation(smp.cell, load);
            apply_injection(0, &smp.cell[0]);
            apply_injection(1, &smp.cell[1]);
            smp.sim_soc[0] = s_sim_soc[0];
            smp.sim_soc[1] = s_sim_soc[1];
        } else {
            bms_sensors_service(free_tick);
            for (int c = 0; c < 2; ++c) {
                bms_sensors_read_cell((uint8_t)c, s_present[c], &s_last_in[c], &smp.cell[c]);
            }
            smp.sim_soc[0] = -1.0f;
            smp.sim_soc[1] = -1.0f;
        }
        smp.seq       = seq;
        smp.t_ms      = seq * ACQ_PERIOD_MS;
        smp.session   = session;
        smp.sim_mode  = s_sim_mode;
        smp.present[0] = s_present[0];
        smp.present[1] = s_present[1];
        smp.inject[0] = s_inject[0];
        smp.inject[1] = s_inject[1];
        s_last_in[0]  = smp.cell[0];
        s_last_in[1]  = smp.cell[1];
        smp.cyc       = hw_cycles();

        bms_db_lock();
        g_db.sample = smp;
        bms_db_unlock();
        xTaskNotifyGive(g_hSafety);
        if (xQueueSend(g_qSamples, &smp, 0U) != pdPASS) {
            bms_db_lock();
            ++g_db.queue_full;
            bms_db_unlock();
        }

        xEventGroupSetBits(g_alive, HB_ACQ);
        ++seq;
        ++free_tick;

        if ((xTaskGetTickCount() - last_wake) >= period) {
            bms_db_lock();
            ++g_db.acq_overruns;
            bms_db_unlock();
        }
        vTaskDelayUntil(&last_wake, period);
    }
}
