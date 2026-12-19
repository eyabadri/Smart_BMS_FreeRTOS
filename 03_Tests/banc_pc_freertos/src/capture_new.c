#include "bms_rtos.h"
#include <stdio.h>
#include <stdlib.h>
extern char g_out[]; extern volatile size_t g_out_len;
static void stopper(void *a) { (void)a; vTaskDelay(pdMS_TO_TICKS(atoi(getenv("RUN_MS")))); FILE *f = fopen("uart_new.log", "w"); fwrite(g_out, 1, g_out_len, f); fclose(f); exit(0); }
int main(void) { if (bms_rtos_init()) return 2; xTaskCreate(stopper, "stop", 4096, NULL, 6, NULL); vTaskStartScheduler(); return 0; }
