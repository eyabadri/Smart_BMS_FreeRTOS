#include "ina219.h"

static HAL_StatusTypeDef wr16(INA219_t *d, uint8_t reg, uint16_t val)
{
  uint8_t buf[3] = { reg, (uint8_t)(val >> 8), (uint8_t)(val & 0xFF) };
  return HAL_I2C_Master_Transmit(d->hi2c, d->addr << 1, buf, 3, 20);
}

static HAL_StatusTypeDef rd16(INA219_t *d, uint8_t reg, uint16_t *val)
{
  uint8_t buf[2];
  HAL_StatusTypeDef st = HAL_I2C_Master_Transmit(d->hi2c, d->addr << 1, &reg, 1, 20);
  if (st != HAL_OK) return st;
  st = HAL_I2C_Master_Receive(d->hi2c, d->addr << 1, buf, 2, 20);
  if (st != HAL_OK) return st;
  *val = ((uint16_t)buf[0] << 8) | buf[1];
  return HAL_OK;
}

HAL_StatusTypeDef INA219_Init(INA219_t *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7)
{
  dev->hi2c = hi2c;
  dev->addr = addr7;

  if (HAL_I2C_IsDeviceReady(hi2c, addr7 << 1, 3, 20) != HAL_OK)
    return HAL_ERROR;

  if (wr16(dev, INA219_REG_CONFIG, INA219_CONFIG_VALUE) != HAL_OK) return HAL_ERROR;
  return wr16(dev, INA219_REG_CALIB, INA219_CALIB_VALUE);
}

HAL_StatusTypeDef INA219_ReadBusVoltage(INA219_t *dev, float *volts)
{
  uint16_t raw;
  if (rd16(dev, INA219_REG_BUS, &raw) != HAL_OK) return HAL_ERROR;
  *volts = (float)(raw >> 3) * 0.004f;
  return HAL_OK;
}

HAL_StatusTypeDef INA219_ReadCurrent(INA219_t *dev, float *milliamps)
{
  uint16_t raw;
  wr16(dev, INA219_REG_CALIB, INA219_CALIB_VALUE);
  if (rd16(dev, INA219_REG_CURRENT, &raw) != HAL_OK) return HAL_ERROR;
  *milliamps = (float)((int16_t)raw) * INA219_CURRENT_LSB_MA;
  return HAL_OK;
}

HAL_StatusTypeDef INA219_ReadShuntVoltage(INA219_t *dev, float *volts)
{
  uint16_t raw;
  if (rd16(dev, INA219_REG_SHUNT, &raw) != HAL_OK) return HAL_ERROR;
  *volts = (float)((int16_t)raw) * 10e-6f;
  return HAL_OK;
}
