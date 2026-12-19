#ifndef FNN_SELFTEST_TASK_H
#define FNN_SELFTEST_TASK_H

#define FNN_TASK_STACK_WORDS  1024U
#define FNN_TASK_PRIORITY     3U

#define FNN_PERIOD_MS         100U
#define FNN_PERIODIC_CYCLES   300U

void vTaskFnnSelftest(void *pvParameters);

#endif
