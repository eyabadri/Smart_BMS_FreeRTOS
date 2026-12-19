#ifndef FNN_SIGMOID_REF_H
#define FNN_SIGMOID_REF_H

#include <stdint.h>
#include <math.h>

static inline int8_t fnn_sigmoid_ref(int8_t logit)
{
    float x = ((int32_t)logit - LOGIT_ZP) * LOGIT_SCALE;
    float y = 1.0f / (1.0f + expf(-x));
    int32_t q = (int32_t)rintf(y / MODEL_OUT_SCALE) + MODEL_OUT_ZP;
    if (q < -128) q = -128;
    if (q >  127) q =  127;
    return (int8_t)q;
}

#endif
