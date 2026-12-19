#include "feature_ring.h"
#include <math.h>

static const float SC_MEAN[5] = {
     3.66440006f,
    -0.96668163f,
    26.80619045f,
     3.66643166f,
    -0.96992669f
};
static const float SC_SCALE[5] = {
     0.25852231f,
     1.98429426f,
     0.99796586f,
     0.25102399f,
     0.87499497f
};

static float    ring_v[FEAT_WINDOW];
static float    ring_i[FEAT_WINDOW];
static double   sum_v;
static double   sum_i;
static uint32_t head;
static uint32_t count;

void feature_ring_reset(void)
{
    for (uint32_t k = 0; k < FEAT_WINDOW; ++k) {
        ring_v[k] = 0.0f;
        ring_i[k] = 0.0f;
    }
    sum_v = 0.0;
    sum_i = 0.0;
    head  = 0;
    count = 0;
}

uint32_t feature_ring_count(void) { return count; }

void feature_ring_update(float v, float i, float t, float x_norm[5])
{
    sum_v -= (double)ring_v[head];
    sum_i -= (double)ring_i[head];

    ring_v[head] = v;
    ring_i[head] = i;
    sum_v += (double)v;
    sum_i += (double)i;

    head = (head + 1u) % FEAT_WINDOW;
    if (count < FEAT_WINDOW) ++count;

    const double n = (double)count;
    const float avg_v = (float)(sum_v / n);
    const float avg_i = (float)(sum_i / n);

    const float feat[5] = { v, i, t, avg_v, avg_i };
    for (int k = 0; k < 5; ++k) {
        x_norm[k] = (feat[k] - SC_MEAN[k]) / SC_SCALE[k];
    }
}
