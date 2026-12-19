#include "bms_rtos.h"
#include "bms_hw.h"
#include "bms_task.h"
#include <math.h>

static BmsProtect_t   s_prot[2];
static BmsCellInput_t s_last[2];
static uint8_t        s_last_sim = 1U;
static uint16_t       s_session  = 0xFFFFU;

static void update_alarm_led(uint32_t tick, uint8_t pull_any, uint16_t fault_any, uint16_t warn_any)
{
    if (pull_any)             { hw_led_alarm_toggle(); }
    else if (fault_any != 0U) { hw_led_alarm(1U); }
    else if (warn_any != 0U)  { if ((tick % 5U) == 0U) { hw_led_alarm_toggle(); } }
    else                      { hw_led_alarm(0U); }
}

void T_Safety(void *arg)
{
    (void)arg;
    uint32_t tick = 0U;
    uint8_t  pull[2] = { 0U, 0U };

    for (;;) {
        uint32_t got = ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(SAFETY_TIMEOUT_MS));
        if (got == 0U) {
            if (s_session != 0xFFFFU) {
                bms_db_lock();
                ++g_db.safety_timeouts;
                bms_db_unlock();
            }
            xEventGroupSetBits(g_alive, HB_SAFETY);
            continue;
        }

        BmsSample_t smp;
        bms_db_lock();
        smp = g_db.sample;
        bms_db_unlock();

        if (smp.session != s_session) {
            uint16_t kept[2] = { 0U, 0U };
            if (s_session != 0xFFFFU && s_last_sim == 0U) {
                for (int c = 0; c < 2; ++c) { kept[c] = bms_protect_clear(&s_prot[c], &s_last[c]); }
            }
            for (int c = 0; c < 2; ++c) {
                bms_protect_init(&s_prot[c], smp.present[c]);
                s_prot[c].fault |= kept[c];
                if (kept[c] != 0U) { s_prot[c].load_on = 0U; }
                s_last[c] = smp.cell[c];
            }
            s_session = smp.session;
        }

        uint8_t  cleared = 0U;
        uint16_t left[2] = { 0U, 0U };
        if ((xEventGroupClearBits(g_req, REQ_CLEAR) & REQ_CLEAR) != 0U) {
            for (int c = 0; c < 2; ++c) { left[c] = bms_protect_clear(&s_prot[c], &s_last[c]); }
            cleared = 1U;
        }

        uint8_t load[2];
        for (int c = 0; c < 2; ++c) {
            load[c] = bms_protect_step(&s_prot[c], &smp.cell[c]);
            s_last[c] = smp.cell[c];
            pull[c] = (s_prot[c].fault != 0U) && smp.cell[c].ina_ok &&
                      (fabsf(smp.cell[c].i) > BMS_JUMPER_I_A) ? 1U : 0U;
        }
        s_last_sim = smp.sim_mode;

        update_alarm_led(tick, (uint8_t)(pull[0] | pull[1]),
                         (uint16_t)(s_prot[0].fault | s_prot[1].fault),
                         (uint16_t)(s_prot[0].warn | s_prot[1].warn));

        uint32_t lat_us = (hw_cycles() - smp.cyc) / hw_cycles_per_us();

        bms_db_lock();
        for (int c = 0; c < 2; ++c) {
            g_db.warn[c]        = s_prot[c].warn;
            g_db.fault[c]       = s_prot[c].fault;
            g_db.load[c]        = load[c];
            g_db.pull_jumper[c] = pull[c];
        }
        if (cleared) {
            g_db.clear_done    = 1U;
            g_db.clear_left[0] = left[0];
            g_db.clear_left[1] = left[1];
        }
        if (lat_us > g_db.safety_max_lat_us) { g_db.safety_max_lat_us = lat_us; }
        bms_db_unlock();

        ++tick;
        xEventGroupSetBits(g_alive, HB_SAFETY);
    }
}
