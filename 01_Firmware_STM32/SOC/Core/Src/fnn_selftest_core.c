#include "fnn_selftest_core.h"
#include "feature_ring.h"
#include "fnn_int8.h"

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-const-variable"
#pragma GCC diagnostic ignored "-Wunused-variable"
#include "fnn_weights_int8.h"
#pragma GCC diagnostic pop

#include "fnn_sigmoid_ref.h"
#include "sigmoid_table_pc.h"
#include "fnn_golden_vectors.h"

static void check_reset(fnn_check_t *r)
{
    r->n = r->ok = r->bad = 0;
    r->max_diff = 0;
    r->first_bad = -1;
}

static void check_add(fnn_check_t *r, int32_t idx, int8_t got, int8_t want)
{
    int32_t d = (int32_t)got - (int32_t)want;
    if (d < 0) d = -d;
    r->n++;
    if (d == 0) { r->ok++; return; }
    r->bad++;
    if (d > r->max_diff) r->max_diff = d;
    if (r->first_bad < 0) r->first_bad = idx;
}

void fnn_cycles_reset(fnn_cycles_t *c)
{
    c->n = 0;
    c->min = UINT32_MAX;
    c->max = 0;
    c->sum = 0;
}

void fnn_cycles_add(fnn_cycles_t *c, uint32_t cycles)
{
    c->n++;
    c->sum += cycles;
    if (cycles < c->min) c->min = cycles;
    if (cycles > c->max) c->max = cycles;
}

void fnn_selftest_sigmoid(fnn_check_t *r)
{
    check_reset(r);
    for (int32_t l = -128; l <= 127; l++)
        check_add(r, l, fnn_sigmoid_ref((int8_t)l), SIGMOID_TABLE_PC[l + 128]);
}

void fnn_selftest_golden(fnn_check_t *r, fnn_cycle_fn now,
                         fnn_cycles_t *ring_cyc, fnn_cycles_t *inf_cyc)
{
    check_reset(r);
    if (ring_cyc) fnn_cycles_reset(ring_cyc);
    if (inf_cyc)  fnn_cycles_reset(inf_cyc);

    feature_ring_reset();
    for (uint32_t k = 0; k < FNN_GOLD_N; k++) {
        float x[5];
        int8_t q;
        uint32_t t0 = now ? now() : 0;
        feature_ring_update(FNN_GOLD_RAW[k][0], FNN_GOLD_RAW[k][1], FNN_GOLD_RAW[k][2], x);
        uint32_t t1 = now ? now() : 0;
        (void)fnn_int8_inference(x, &q);
        uint32_t t2 = now ? now() : 0;
        if (now) {
            fnn_cycles_add(ring_cyc, t1 - t0);
            fnn_cycles_add(inf_cyc,  t2 - t1);
        }
        check_add(r, (int32_t)k, q, FNN_GOLD_REF[k]);
    }
}

uint32_t fnn_golden_count(void) { return FNN_GOLD_N; }

const float *fnn_golden_raw(uint32_t k) { return FNN_GOLD_RAW[k % FNN_GOLD_N]; }
