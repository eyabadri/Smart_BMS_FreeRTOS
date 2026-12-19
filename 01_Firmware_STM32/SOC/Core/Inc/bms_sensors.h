#ifndef BMS_SENSORS_H
#define BMS_SENSORS_H

#include <stdint.h>
#include "bms_protect.h"

void bms_sensors_init(void);
void bms_sensors_probe(uint8_t present[2]);
void bms_sensors_service(uint32_t tick);
void bms_sensors_read_cell(uint8_t c, uint8_t present, const BmsCellInput_t *prev,
                           BmsCellInput_t *out);

#endif
