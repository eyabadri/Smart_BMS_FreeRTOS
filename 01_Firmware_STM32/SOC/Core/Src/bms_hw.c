#include "bms_hw.h"
#include "bms_rtos.h"
#include "bms_task.h"
#include "main.h"

extern UART_HandleTypeDef huart2;

volatile uint32_t g_bms_rx_dropped = 0U;

void hw_uart_write(const char *s, int len)
{
    if (len > 0) {
        (void)HAL_UART_Transmit(&huart2, (uint8_t *)s, (uint16_t)len, 100U);
    }
}

void USART2_IRQHandler(void)
{
    BaseType_t woken = pdFALSE;
    uint32_t sr = USART2->SR;
    if ((sr & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE | USART_SR_NE)) != 0U) {
        uint8_t byte = (uint8_t)(USART2->DR & 0xFFU);
        if ((sr & (USART_SR_FE | USART_SR_NE)) != 0U) {
            ++g_bms_rx_dropped;
        } else if (g_rxStream == NULL ||
                   xStreamBufferSendFromISR(g_rxStream, &byte, 1U, &woken) != 1U) {
            ++g_bms_rx_dropped;
        }
    }
    portYIELD_FROM_ISR(woken);
}

void hw_uart_rx_start(void)
{
    (void)USART2->SR;
    (void)USART2->DR;
    NVIC_SetPriority(USART2_IRQn, 6U);
    NVIC_EnableIRQ(USART2_IRQn);
    USART2->CR1 |= USART_CR1_RXNEIE;
}

void hw_led_alarm(uint8_t on)
{
    HAL_GPIO_WritePin(BMS_ALARM_LED_PORT, BMS_ALARM_LED_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}
void hw_led_alarm_toggle(void) { HAL_GPIO_TogglePin(BMS_ALARM_LED_PORT, BMS_ALARM_LED_PIN); }
void hw_led_flow_toggle(void)  { HAL_GPIO_TogglePin(LD6_GPIO_Port, LD6_Pin); }
void hw_led_alive_toggle(void) { HAL_GPIO_TogglePin(LD4_GPIO_Port, LD4_Pin); }

uint8_t hw_button_b1(void)
{
    return (HAL_GPIO_ReadPin(B1_GPIO_Port, B1_Pin) == GPIO_PIN_SET) ? 1U : 0U;
}

void hw_iwdg_start(uint32_t timeout_ms)
{
    uint32_t reload = (timeout_ms * 500U) / 1000U;
    if (reload < 1U)     { reload = 1U; }
    if (reload > 0xFFFU) { reload = 0xFFFU; }
    DBGMCU->APB1FZ |= DBGMCU_APB1_FZ_DBG_IWDG_STOP;
    IWDG->KR  = 0x5555U;
    IWDG->PR  = 4U;
    IWDG->RLR = reload;
    for (uint32_t n = 0U; (IWDG->SR != 0U) && (n < 100000U); ++n) { }
    IWDG->KR  = 0xAAAAU;
    IWDG->KR  = 0xCCCCU;
}

void hw_iwdg_refresh(void) { IWDG->KR = 0xAAAAU; }

static const char *s_reset_cause = "UNKNOWN";

void hw_reset_cause_capture(void)
{
    uint32_t csr = RCC->CSR;
    if      (csr & RCC_CSR_IWDGRSTF) { s_reset_cause = "IWDG"; }
    else if (csr & RCC_CSR_WWDGRSTF) { s_reset_cause = "WWDG"; }
    else if (csr & RCC_CSR_SFTRSTF)  { s_reset_cause = "SOFTWARE"; }
    else if (csr & RCC_CSR_PORRSTF)  { s_reset_cause = "POWER_ON"; }
    else if (csr & RCC_CSR_BORRSTF)  { s_reset_cause = "BROWN_OUT"; }
    else if (csr & RCC_CSR_PINRSTF)  { s_reset_cause = "RESET_PIN"; }
    RCC->CSR |= RCC_CSR_RMVF;
}

const char *hw_reset_cause(void) { return s_reset_cause; }

void hw_runtime_timer_init(void)
{
    uint32_t pclk1 = HAL_RCC_GetPCLK1Freq();
    uint32_t tclk  = ((RCC->CFGR & RCC_CFGR_PPRE1_2) != 0U) ? (2U * pclk1) : pclk1;
    __HAL_RCC_TIM2_CLK_ENABLE();
    TIM2->CR1 = 0U;
    TIM2->PSC = (tclk / 100000U) - 1U;
    TIM2->ARR = 0xFFFFFFFFU;
    TIM2->CNT = 0U;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->CR1 = TIM_CR1_CEN;

    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL        |= DWT_CTRL_CYCCNTENA_Msk;
}

uint32_t hw_runtime_counter(void) { return TIM2->CNT; }
uint32_t hw_cycles(void)          { return DWT->CYCCNT; }
uint32_t hw_cycles_per_us(void)   { return SystemCoreClock / 1000000U; }
