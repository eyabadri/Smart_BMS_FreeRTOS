/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file    stm32f4xx_hal_timebase_tim.c
  * @brief   HAL time base (delegue a SysTick_Handler pour compatibilite F407/F411)
  ******************************************************************************
  */
/* USER CODE END Header */

#include "stm32f4xx_hal.h"

/**
  * @brief  Configure la base de temps HAL.
  *         Sur STM32F411xC/E, TIM6 n'existe pas ; HAL_IncTick() est donc appele
  *         par SysTick_Handler (1000 Hz) une fois FreeRTOS demarre.
  */
HAL_StatusTypeDef HAL_InitTick(uint32_t TickPriority)
{
  if (TickPriority < (1UL << __NVIC_PRIO_BITS))
  {
    uwTickPrio = TickPriority;
  }
  return HAL_OK;
}

void HAL_SuspendTick(void)
{
}

void HAL_ResumeTick(void)
{
}
