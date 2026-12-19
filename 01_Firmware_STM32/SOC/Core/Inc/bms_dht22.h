#ifndef BMS_DHT22_H
#define BMS_DHT22_H

#include <stdint.h>

#define BMS_DHT_PERIOD_TICKS   20U
#define BMS_DHT_STALE_MS       6000U
#define BMS_DHT_BIT1_MIN_US    48U

enum {
    BMS_DHT_OK = 0,
    BMS_DHT_E_RELEASE,
    BMS_DHT_E_NORESP,
    BMS_DHT_E_RESP_LOW,
    BMS_DHT_E_RESP_HIGH,
    BMS_DHT_E_BIT,
    BMS_DHT_E_CRC,
    BMS_DHT_E_RANGE
};

extern volatile uint32_t g_bms_dht_ok[2];
extern volatile uint32_t g_bms_dht_err[2];
extern volatile uint8_t  g_bms_dht_last_err[2];

void BmsDht_Init(void);
void BmsDht_StartupRead(void);
void BmsDht_Service(uint32_t tick);
int  BmsDht_GetCelsius(uint8_t cell, float *temp_c);

int bms_dht22_bits_from_widths(const uint16_t width_us[40], uint8_t bytes[5]);
int bms_dht22_decode(const uint8_t b[5], float *temp_c, float *rh);

#endif
