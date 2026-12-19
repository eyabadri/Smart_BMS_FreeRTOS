#ifndef FEATURE_RING_H
#define FEATURE_RING_H

#include <stdint.h>

#define FEAT_WINDOW 505

void  feature_ring_reset(void);
void  feature_ring_update(float v, float i, float t, float x_norm[5]);
uint32_t feature_ring_count(void);

#endif
