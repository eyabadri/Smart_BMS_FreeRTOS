#include "bms_rtos.h"
#include "bms_ring.h"
#include "fnn_int8.h"

static BmsRing_t s_ring[2];

void T_Estim(void *arg)
{
    (void)arg;
    uint16_t session = 0xFFFFU;
    bms_ring_init(&s_ring[0]);
    bms_ring_init(&s_ring[1]);

    for (;;) {
        BmsSample_t smp;
        if (xQueueReceive(g_qSamples, &smp, pdMS_TO_TICKS(WAIT_MS)) == pdPASS) {
            if (smp.session != session || smp.ring_reset != 0U) {
                bms_ring_init(&s_ring[0]);
                bms_ring_init(&s_ring[1]);
                session = smp.session;
            }
            float soc[2] = { 0.0f, 0.0f };
            for (int c = 0; c < 2; ++c) {
                float x_norm[5];
                bms_ring_update(&s_ring[c], smp.cell[c].v, smp.cell[c].i, smp.cell[c].t, x_norm);
                if (smp.present[c]) {
                    soc[c] = fnn_int8_inference(x_norm, NULL);
                }
            }
            BmsFrame_t fr;
            fr.s      = smp;
            fr.soc[0] = soc[0];
            fr.soc[1] = soc[1];
            uint8_t dropped = (xQueueSend(g_qFrames, &fr, 0U) != pdPASS) ? 1U : 0U;
            bms_db_lock();
            g_db.soc[0] = soc[0];
            g_db.soc[1] = soc[1];
            if (dropped) { ++g_db.frames_dropped; }
            bms_db_unlock();
        }
        xEventGroupSetBits(g_alive, HB_ESTIM);
    }
}
