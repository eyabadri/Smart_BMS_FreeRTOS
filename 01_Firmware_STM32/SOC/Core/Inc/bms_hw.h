#ifndef BMS_HW_H
#define BMS_HW_H

#include <stdint.h>

void        hw_uart_write(const char *s, int len);
void        hw_uart_rx_start(void);
extern volatile uint32_t g_bms_rx_dropped;

void        hw_led_alarm(uint8_t on);
void        hw_led_alarm_toggle(void);
void        hw_led_flow_toggle(void);
void        hw_led_alive_toggle(void);

uint8_t     hw_button_b1(void);

void        hw_iwdg_start(uint32_t timeout_ms);
void        hw_iwdg_refresh(void);

void        hw_reset_cause_capture(void);
const char *hw_reset_cause(void);

void        hw_runtime_timer_init(void);
uint32_t    hw_runtime_counter(void);
uint32_t    hw_cycles(void);
uint32_t    hw_cycles_per_us(void);

#endif
