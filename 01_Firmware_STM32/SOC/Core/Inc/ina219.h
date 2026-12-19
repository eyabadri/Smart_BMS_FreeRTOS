#ifndef INA219_H
#define INA219_H

#include "stm32f4xx_hal.h"

#define INA219_REG_CONFIG   0x00
#define INA219_REG_SHUNT    0x01
#define INA219_REG_BUS      0x02
#define INA219_REG_POWER    0x03
#define INA219_REG_CURRENT  0x04
#define INA219_REG_CALIB    0x05

#define INA219_CONFIG_VALUE 0x1EDF

#define INA219_CALIB_VALUE  4096
#define INA219_CURRENT_LSB_MA 0.1f

typedef struct {
  I2C_HandleTypeDef *hi2c;
  uint8_t addr;
} INA219_t;

HAL_StatusTypeDef INA219_Init(INA219_t *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7);
HAL_StatusTypeDef INA219_ReadBusVoltage(INA219_t *dev, float *volts);
HAL_StatusTypeDef INA219_ReadCurrent(INA219_t *dev, float *milliamps);
HAL_StatusTypeDef INA219_ReadShuntVoltage(INA219_t *dev, float *volts);

#endif
