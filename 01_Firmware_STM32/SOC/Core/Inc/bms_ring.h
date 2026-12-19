#ifndef BMS_RING_H
#define BMS_RING_H

#include <stdint.h>

#define BMS_FEAT_WINDOW 505U

typedef struct {
    float    ring_v[BMS_FEAT_WINDOW];
    float    ring_i[BMS_FEAT_WINDOW];
    double   sum_v;
    double   sum_i;
    uint32_t head;
    uint32_t count;
} BmsRing_t;

void     bms_ring_init(BmsRing_t *ring);
void     bms_ring_update(BmsRing_t *ring, float v, float i, float t, float x_norm[5]);
uint32_t bms_ring_count(const BmsRing_t *ring);

#endif
