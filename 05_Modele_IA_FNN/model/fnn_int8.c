#include "fnn_int8.h"
#include "fnn_weights_int8.h"
#include <math.h>

static inline int32_t rdhm(int32_t a, int32_t b)
{
    int64_t ab    = (int64_t)a * (int64_t)b;
    int64_t nudge = (ab >= 0) ? (int64_t)(1u << 30)
                              : (int64_t)(1 - ((int64_t)1 << 30));
    int64_t q = ab + nudge;
    int64_t r = (q >= 0) ? (q >> 31) : -((-q) >> 31);
    return (int32_t)r;
}

static inline int32_t rounding_rshift(int32_t x, int32_t s)
{
    if (s == 0) return x;
    int32_t mask = (int32_t)((1u << s) - 1u);
    int32_t rem  = x & mask;
    int32_t thr  = (mask >> 1) + ((x < 0) ? 1 : 0);
    return (x >> s) + ((rem > thr) ? 1 : 0);
}

static inline int32_t requantize(int32_t acc, int32_t mult, int32_t shift)
{
    if (shift > 0)
        return rdhm((int32_t)((int64_t)acc << shift), mult);
    return rounding_rshift(rdhm(acc, mult), -shift);
}

static void fc_s8(const int8_t *x, int8_t *y,
                  const int8_t *W, const int32_t *b,
                  const int32_t *mult, const int32_t *shift,
                  int in_len, int out_len,
                  int32_t zin, int32_t zout,
                  int32_t amin, int32_t amax)
{
    for (int i = 0; i < out_len; i++) {
        int32_t acc = b[i];
        const int8_t *w = &W[i * in_len];
        for (int j = 0; j < in_len; j++)
            acc += (int32_t)w[j] * ((int32_t)x[j] - zin);
        int32_t v = requantize(acc, mult[i], shift[i]) + zout;
        if (v < amin) v = amin;
        if (v > amax) v = amax;
        y[i] = (int8_t)v;
    }
}

static inline int8_t sigmoid_q(int8_t logit)
{
    float x = ((int32_t)logit - LOGIT_ZP) * LOGIT_SCALE;
    float y = 1.0f / (1.0f + expf(-x));
    int32_t q = (int32_t)rintf(y / MODEL_OUT_SCALE) + MODEL_OUT_ZP;
    if (q < -128) q = -128;
    if (q >  127) q =  127;
    return (int8_t)q;
}

static inline int8_t quantize_input(float x_norm)
{
    int32_t q = (int32_t)rintf(x_norm / MODEL_IN_SCALE) + MODEL_IN_ZP;
    if (q < -128) q = -128;
    if (q >  127) q =  127;
    return (int8_t)q;
}

float fnn_int8_inference(const float x_norm[5], int8_t *soc_q)
{
    int8_t xq[FC1_IN];
    int8_t a1[FC1_OUT];
    int8_t a2[FC2_OUT];
    int8_t lg[FC3_OUT];

    for (int j = 0; j < FC1_IN; j++)
        xq[j] = quantize_input(x_norm[j]);

    fc_s8(xq, a1, fc1_weights, fc1_bias, fc1_mult, fc1_shift,
          FC1_IN, FC1_OUT, FC1_IN_ZP, FC1_OUT_ZP, FC1_ACT_MIN, FC1_ACT_MAX);
    fc_s8(a1, a2, fc2_weights, fc2_bias, fc2_mult, fc2_shift,
          FC2_IN, FC2_OUT, FC2_IN_ZP, FC2_OUT_ZP, FC2_ACT_MIN, FC2_ACT_MAX);
    fc_s8(a2, lg, fc3_weights, fc3_bias, fc3_mult, fc3_shift,
          FC3_IN, FC3_OUT, FC3_IN_ZP, FC3_OUT_ZP, FC3_ACT_MIN, FC3_ACT_MAX);

    int8_t yq = sigmoid_q(lg[0]);
    if (soc_q) *soc_q = yq;
    return ((int32_t)yq - MODEL_OUT_ZP) * MODEL_OUT_SCALE;
}
