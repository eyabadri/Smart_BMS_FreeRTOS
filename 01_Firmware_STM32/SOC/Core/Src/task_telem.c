#include "bms_rtos.h"
#include "bms_hw.h"
#include "bms_task.h"
#include "bms_dht22.h"
#include <string.h>

static void take_snapshot(BmsDb_t *db)
{
    bms_db_lock();
    *db = g_db;
    g_db.info_pending = 0U;
    g_db.clear_done   = 0U;
    bms_db_unlock();
}

void T_Telem(void *arg)
{
    (void)arg;
    static BmsDb_t    db;
    static BmsFrame_t fr;

    for (;;) {
        BaseType_t got = xQueueReceive(g_qFrames, &fr, pdMS_TO_TICKS(WAIT_MS));
        take_snapshot(&db);
        const BmsSample_t *s = &fr.s;

        if (db.info_pending != 0U) {
            const BmsSample_t *a = &db.sample;
            if (db.info_pending == 1U) {
                bms_uart_printf("#INFO,MODE=%s,INA1=%u,INA2=%u,RST=%s,FW=RTOS6\r\n",
                                a->sim_mode ? "SIMULATION" : "REAL",
                                (unsigned)(a->sim_mode ? 0U : a->present[0]),
                                (unsigned)(a->sim_mode ? 0U : a->present[1]), hw_reset_cause());
            } else {
                bms_uart_printf("#INFO,RESET,MODE=%s,INA1=%u,INA2=%u\r\n",
                                a->sim_mode ? "SIMULATION" : "REAL",
                                (unsigned)(a->sim_mode ? 0U : a->present[0]),
                                (unsigned)(a->sim_mode ? 0U : a->present[1]));
            }
        }
        if (db.clear_done != 0U) {
            bms_uart_printf("#ACK,CLEAR,%u,%u\r\n", (unsigned)db.clear_left[0], (unsigned)db.clear_left[1]);
        }

        if (got == pdPASS) {
            bms_uart_printf("$DATA,%lu,%.4f,%.4f,%.2f,%.4f,%.4f,%.4f,%.2f,%.4f\r\n",
                            (unsigned long)s->t_ms,
                            s->cell[0].v, s->cell[0].i, s->cell[0].t, fr.soc[0],
                            s->cell[1].v, s->cell[1].i, s->cell[1].t, fr.soc[1]);
            bms_uart_printf("$STAT,%lu,%u,%u,%u,%u,%u,%u,%u,%.4f,%.4f\r\n",
                            (unsigned long)s->t_ms, s->sim_mode ? 0U : 1U,
                            (unsigned)db.warn[0], (unsigned)db.fault[0], (unsigned)db.load[0],
                            (unsigned)db.warn[1], (unsigned)db.fault[1], (unsigned)db.load[1],
                            s->sim_soc[0], s->sim_soc[1]);

            if ((s->seq % 10U) == 0U) {
                for (int c = 0; c < 2; ++c) {
                    if (db.pull_jumper[c] != 0U) {
                        bms_uart_printf("#ALARM,PULL_J%d,%u\r\n", c + 1, (unsigned)db.fault[c]);
                    }
                }
            }
            if (s->sim_mode == 0U && (s->seq % 20U) == 5U) {
                bms_uart_printf("#DHT,%lu,%lu,%u,%lu,%lu,%u\r\n",
                                (unsigned long)g_bms_dht_ok[0], (unsigned long)g_bms_dht_err[0],
                                (unsigned)g_bms_dht_last_err[0],
                                (unsigned long)g_bms_dht_ok[1], (unsigned long)g_bms_dht_err[1],
                                (unsigned)g_bms_dht_last_err[1]);
            }
            if (s->sim_mode != 0U || (s->seq % 5U) == 0U) { hw_led_flow_toggle(); }

            g_bms_status.frames++;
            g_bms_status.overruns = db.acq_overruns;
            g_bms_status.mode     = s->sim_mode ? 0U : 1U;
            for (int c = 0; c < 2; ++c) {
                g_bms_status.load[c]   = db.load[c];
                g_bms_status.inject[c] = s->inject[c];
                g_bms_status.warn[c]   = db.warn[c];
                g_bms_status.fault[c]  = db.fault[c];
            }
        }
        xEventGroupSetBits(g_alive, HB_TELEM);
    }
}
