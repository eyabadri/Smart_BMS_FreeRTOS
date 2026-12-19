#ifndef BMS_TASK_H
#define BMS_TASK_H

#include <stdint.h>

#define BMS_PERIOD_MS          100U

#define BMS_INA219_ADDR_C1     0x40U
#define BMS_INA219_ADDR_C2     0x41U

#define BMS_DISCHARGE_SIGN     (-1.0f)

#define BMS_FORCE_SIMULATION   0

#define BMS_SIM_LOAD_OHM       5.0f

#define BMS_ALARM_LED_PORT     LD3_GPIO_Port
#define BMS_ALARM_LED_PIN      LD3_Pin

#define BMS_JUMPER_I_A         0.05f

typedef struct {
    uint32_t magic;
    uint32_t frames;
    uint32_t overruns;
    uint16_t warn[2];
    uint16_t fault[2];
    uint8_t  mode;
    uint8_t  load[2];
    uint8_t  inject[2];
    uint8_t  pad[3];
} BmsStatus_t;

extern volatile BmsStatus_t g_bms_status;
extern volatile uint8_t g_bms_swd_cmd;
extern volatile uint8_t g_bms_swd_inject[2];

#endif
