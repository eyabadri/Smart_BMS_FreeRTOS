#include "bms_ring.h"
#include <string.h>

static const float BMS_SC_MEAN[5] = {
     3.66440006f,
    -0.96668163f,
    26.80619045f,
     3.66643166f,
    -0.96992669f
};

static const float BMS_SC_SCALE[5] = {
     0.25852231f,
     1.98429426f,
     0.99796586f,
     0.25102399f,
     0.87499497f
};

void bms_ring_init(BmsRing_t *ring)
{
    if (!ring) {
        return;
    }
    memset(ring, 0, sizeof(*ring));
}

uint32_t bms_ring_count(const BmsRing_t *ring)
{
    return ring ? ring->count : 0U;
}

void bms_ring_update(BmsRing_t *ring, float v, float i, float t, float x_norm[5])
{
    if (!ring || !x_norm) {
        return;
    }

    ring->sum_v -= (double)ring->ring_v[ring->head];
    ring->sum_i -= (double)ring->ring_i[ring->head];

    ring->ring_v[ring->head] = v;
    ring->ring_i[ring->head] = i;
    ring->sum_v += (double)v;
    ring->sum_i += (double)i;

    ring->head = (ring->head + 1U) % BMS_FEAT_WINDOW;
    if (ring->count < BMS_FEAT_WINDOW) {
        ++ring->count;
    }

    const double n     = (double)ring->count;
    const float  avg_v = (float)(ring->sum_v / n);
    const float  avg_i = (float)(ring->sum_i / n);

    const float feat[5] = { v, i, t, avg_v, avg_i };
    for (int k = 0; k < 5; ++k) {
        x_norm[k] = (feat[k] - BMS_SC_MEAN[k]) / BMS_SC_SCALE[k];
    }
}
