#ifndef FNN_SELFTEST_CORE_H
#define FNN_SELFTEST_CORE_H

#include <stdint.h>

typedef struct {
    uint32_t n;
    uint32_t ok;
    uint32_t bad;
    int32_t  max_diff;
    int32_t  first_bad;
} fnn_check_t;

typedef struct {
    uint32_t n;
    uint32_t min;
    uint32_t max;
    uint64_t sum;
} fnn_cycles_t;

typedef uint32_t (*fnn_cycle_fn)(void);

void fnn_cycles_reset(fnn_cycles_t *c);
void fnn_cycles_add(fnn_cycles_t *c, uint32_t cycles);

void fnn_selftest_sigmoid(fnn_check_t *r);

void fnn_selftest_golden(fnn_check_t *r, fnn_cycle_fn now,
                         fnn_cycles_t *ring_cyc, fnn_cycles_t *inf_cyc);

uint32_t fnn_golden_count(void);
const float *fnn_golden_raw(uint32_t k);

#endif
