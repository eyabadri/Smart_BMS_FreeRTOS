#ifndef FNN_INT8_H
#define FNN_INT8_H

#include <stdint.h>

float fnn_int8_inference(const float x_norm[5], int8_t *soc_q);

#endif
