#include "feature_ring.h"
#include "fnn_int8.h"

volatile float g_in[3] = { 3.7f, -1.0f, 25.0f };
volatile float g_soc;

int main(void)
{
    float x[5];
    feature_ring_reset();
    for (;;) {
        feature_ring_update(g_in[0], g_in[1], g_in[2], x);
        g_soc = fnn_int8_inference(x, 0);
    }
}
