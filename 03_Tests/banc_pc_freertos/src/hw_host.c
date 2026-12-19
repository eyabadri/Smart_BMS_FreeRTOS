#include "bms_hw.h"
#include "bms_rtos.h"
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <errno.h>

volatile uint32_t g_bms_rx_dropped = 0U;
char     g_out[4 * 1024 * 1024];
volatile size_t g_out_len = 0;
volatile int  g_iwdg_started = 0;
volatile uint64_t g_iwdg_last_refresh_ms = 0, g_iwdg_max_gap_ms = 0;
volatile int  g_button = 0;
volatile int  g_led_alarm = 0;
volatile uint32_t g_led_alarm_toggles = 0;

static uint64_t now_us(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000000ULL + (uint64_t)t.tv_nsec / 1000ULL; }

void hw_uart_write(const char *s, int len)
{
    if (len <= 0) return;
    if (g_out_len + (size_t)len < sizeof(g_out)) { memcpy(g_out + g_out_len, s, (size_t)len); g_out_len += (size_t)len; }
}
void hw_uart_rx_start(void) {}
void hw_led_alarm(uint8_t on) { g_led_alarm = on; }
void hw_led_alarm_toggle(void) { g_led_alarm = !g_led_alarm; g_led_alarm_toggles++; }
void hw_led_flow_toggle(void) {}
void hw_led_alive_toggle(void) {}
uint8_t hw_button_b1(void) { return (uint8_t)g_button; }
void hw_iwdg_start(uint32_t ms) { (void)ms; g_iwdg_started = 1; g_iwdg_last_refresh_ms = now_us() / 1000ULL; }
void hw_iwdg_refresh(void)
{
    uint64_t t = now_us() / 1000ULL;
    if (g_iwdg_started && t - g_iwdg_last_refresh_ms > g_iwdg_max_gap_ms) g_iwdg_max_gap_ms = t - g_iwdg_last_refresh_ms;
    g_iwdg_last_refresh_ms = t;
}
void hw_reset_cause_capture(void) {}
const char *hw_reset_cause(void) { return "HOST"; }
void hw_runtime_timer_init(void) {}
uint32_t hw_runtime_counter(void) { return (uint32_t)(now_us() / 10ULL); }
uint32_t hw_cycles(void) { return (uint32_t)now_us(); }
uint32_t hw_cycles_per_us(void) { return 1U; }

volatile int g_assert_hit = 0;
void vAssertCalled(const char *file, int line) { fprintf(stderr, "ASSERT %s:%d\n", file, line); g_assert_hit = 1; _exit(3); }
void vApplicationMallocFailedHook(void) { fprintf(stderr, "MALLOC FAILED\n"); _exit(4); }
