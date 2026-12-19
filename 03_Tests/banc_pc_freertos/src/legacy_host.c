#include "FreeRTOS.h"
#include "task.h"
#include "stm32f4xx_hal.h"
#include "ina219.h"
#include "bms_dht22.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
USART_TypeDef g_fake_usart2; GPIO_TypeDef g_fake_gpio;
I2C_HandleTypeDef hi2c1; UART_HandleTypeDef huart2;
volatile uint32_t g_bms_dht_ok[2], g_bms_dht_err[2]; volatile uint8_t g_bms_dht_last_err[2];
static FILE *g_f;
HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *h, uint8_t *d, uint16_t n, uint32_t t) { (void)h; (void)t; fwrite(d, 1, n, g_f); return HAL_OK; }
GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *p, uint16_t pin) { (void)p; (void)pin; return GPIO_PIN_RESET; }
void HAL_GPIO_TogglePin(GPIO_TypeDef *p, uint16_t pin) { (void)p; (void)pin; }
void HAL_GPIO_WritePin(GPIO_TypeDef *p, uint16_t pin, GPIO_PinState s) { (void)p; (void)pin; (void)s; }
HAL_StatusTypeDef INA219_Init(INA219_t *d, I2C_HandleTypeDef *h, uint8_t a) { (void)d; (void)h; (void)a; return HAL_ERROR; }
HAL_StatusTypeDef INA219_ReadBusVoltage(INA219_t *d, float *v) { (void)d; (void)v; return HAL_ERROR; }
HAL_StatusTypeDef INA219_ReadCurrent(INA219_t *d, float *v) { (void)d; (void)v; return HAL_ERROR; }
HAL_StatusTypeDef INA219_ReadShuntVoltage(INA219_t *d, float *v) { (void)d; (void)v; return HAL_ERROR; }
void BmsDht_Init(void) {}
void BmsDht_StartupRead(void) { vTaskDelay(pdMS_TO_TICKS(2000)); }
void BmsDht_Service(uint32_t t) { (void)t; }
int  BmsDht_GetCelsius(uint8_t c, float *t) { (void)c; (void)t; return -1; }
void BmsNtc_Init(void) {}
int  BmsNtc_ReadCelsius(uint8_t c, float *t) { (void)c; (void)t; return -1; }
void vAssertCalled(const char *f, int l) { fprintf(stderr, "ASSERT %s:%d\n", f, l); exit(3); }
void vApplicationMallocFailedHook(void) { exit(4); }
void hw_runtime_timer_init(void) {}
uint32_t hw_runtime_counter(void) { return 0; }
void vTaskBMS(void *p);
static void stopper(void *a) { (void)a; vTaskDelay(pdMS_TO_TICKS(atoi(getenv("RUN_MS")))); fflush(g_f); exit(0); }
int main(void) { g_f = fopen("uart_legacy.log", "w"); xTaskCreate(vTaskBMS, "bms", 8192, NULL, 3, NULL); xTaskCreate(stopper, "stop", 4096, NULL, 6, NULL); vTaskStartScheduler(); return 0; }
