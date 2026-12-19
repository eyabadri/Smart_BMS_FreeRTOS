#include "FreeRTOS.h"
#include "task.h"
#include "bms_hw.h"

volatile const char *g_assert_file = 0;
volatile int         g_assert_line = 0;
volatile uint32_t    g_rtos_error  = 0U;

void vAssertCalled(const char *file, int line)
{
    taskDISABLE_INTERRUPTS();
    g_assert_file = file;
    g_assert_line = line;
    g_rtos_error  = 1U;
    hw_led_alarm(1U);
    for (;;) { }
}

void vApplicationMallocFailedHook(void)
{
    taskDISABLE_INTERRUPTS();
    g_rtos_error = 2U;
    hw_led_alarm(1U);
    for (;;) { }
}
