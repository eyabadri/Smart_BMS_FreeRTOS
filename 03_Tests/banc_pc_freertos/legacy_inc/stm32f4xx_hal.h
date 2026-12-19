#ifndef FAKE_HAL_H
#define FAKE_HAL_H
#include <stdint.h>
typedef enum { HAL_OK = 0, HAL_ERROR = 1 } HAL_StatusTypeDef;
typedef enum { GPIO_PIN_RESET = 0, GPIO_PIN_SET = 1 } GPIO_PinState;
typedef struct { int dummy; } GPIO_TypeDef;
typedef struct { int dummy; } I2C_HandleTypeDef;
typedef struct { int dummy; } UART_HandleTypeDef;
typedef struct { volatile uint32_t SR, DR, CR1; } USART_TypeDef;
extern USART_TypeDef g_fake_usart2; extern GPIO_TypeDef g_fake_gpio;
#define USART2 (&g_fake_usart2)
#define USART_SR_RXNE (1U<<5)
#define USART_SR_ORE (1U<<3)
#define USART_SR_FE (1U<<1)
#define USART_SR_NE (1U<<2)
#define USART_CR1_RXNEIE (1U<<5)
#define USART2_IRQn 38
static inline void NVIC_SetPriority(int i, uint32_t p) { (void)i; (void)p; }
static inline void NVIC_EnableIRQ(int i) { (void)i; }
HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *h, uint8_t *d, uint16_t n, uint32_t t);
GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *p, uint16_t pin);
void HAL_GPIO_TogglePin(GPIO_TypeDef *p, uint16_t pin);
void HAL_GPIO_WritePin(GPIO_TypeDef *p, uint16_t pin, GPIO_PinState s);
#endif
