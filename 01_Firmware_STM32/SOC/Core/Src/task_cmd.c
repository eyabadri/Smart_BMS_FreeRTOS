#include "bms_rtos.h"
#include "bms_hw.h"
#include "bms_task.h"
#include <string.h>

static const char *const INJ_NAME[] = { "NONE", "UV", "OV", "OT", "UT", "OC", "INA", "NTC", "FROZEN" };
#define INJ_COUNT ((int)(sizeof(INJ_NAME) / sizeof(INJ_NAME[0])))

static char    s_line[32];
static uint8_t s_len = 0U;

static int name_to_inject(const char *name)
{
    for (int k = 0; k < INJ_COUNT; ++k) {
        if (strcmp(name, INJ_NAME[k]) == 0) { return k; }
    }
    return -1;
}

static void request_injection(int cell , int code)
{
    bms_db_lock();
    if (cell < 0 || cell == 0) { g_db.inject_req[0] = (uint8_t)code; }
    if (cell < 0 || cell == 1) { g_db.inject_req[1] = (uint8_t)code; }
    bms_db_unlock();
}

static void handle_command(char *cmd)
{
    char *save = NULL;
    char *tok  = strtok_r(cmd, " ", &save);
    if (tok == NULL) { return; }

    if (strcmp(tok, "RESET") == 0) {
        xEventGroupSetBits(g_req, REQ_RESET);
        return;
    }
    if (strcmp(tok, "CLEAR") == 0) {
        xEventGroupSetBits(g_req, REQ_CLEAR);
        return;
    }
    if (strcmp(tok, "FAULT") == 0) {
        char *name = strtok_r(NULL, " ", &save);
        char *cell = strtok_r(NULL, " ", &save);
        int   code = (name != NULL) ? name_to_inject(name) : -1;
        uint8_t sim;
        bms_db_lock();
        sim = g_db.sample.sim_mode;
        bms_db_unlock();
        if (!sim) {
            bms_uart_printf("#ACK,FAULT,REJECTED_REAL_MODE\r\n");
        } else if (code < 0) {
            bms_uart_printf("#ACK,FAULT,UNKNOWN\r\n");
        } else if (cell == NULL) {
            request_injection(-1, code);
            bms_uart_printf("#ACK,FAULT,%s,ALL\r\n", INJ_NAME[code]);
        } else if ((cell[0] == '1' || cell[0] == '2') && cell[1] == '\0') {
            request_injection(cell[0] - '1', code);
            bms_uart_printf("#ACK,FAULT,%s,%c\r\n", INJ_NAME[code], cell[0]);
        } else {
            bms_uart_printf("#ACK,FAULT,BAD_CELL\r\n");
        }
        return;
    }
    if (strcmp(tok, "WDGTEST") == 0) {
        uint8_t sim;
        bms_db_lock();
        sim = g_db.sample.sim_mode;
        bms_db_unlock();
        if (!sim) {
            bms_uart_printf("#ACK,WDGTEST,REJECTED_REAL_MODE\r\n");
            return;
        }
        bms_uart_printf("#ACK,WDGTEST,HANG\r\n");
        for (;;) { }
    }
    bms_uart_printf("#ACK,UNKNOWN_CMD\r\n");
}

static void poll_swd(void)
{
    uint8_t cmd = g_bms_swd_cmd;
    if (cmd != 0U) {
        g_bms_swd_cmd = 0U;
        if (cmd == 1U) { xEventGroupSetBits(g_req, REQ_RESET); }
        if (cmd == 2U) { xEventGroupSetBits(g_req, REQ_CLEAR); }
    }
    for (int c = 0; c < 2; ++c) {
        uint8_t inj = g_bms_swd_inject[c];
        if (inj != 0xFFU) {
            g_bms_swd_inject[c] = 0xFFU;
            if (inj < INJ_COUNT) { request_injection(c, inj); }
        }
    }
}

void T_Cmd(void *arg)
{
    (void)arg;
    uint8_t prev_btn = hw_button_b1();
    hw_uart_rx_start();

    for (;;) {
        uint8_t buf[16];
        size_t n = xStreamBufferReceive(g_rxStream, buf, sizeof(buf), pdMS_TO_TICKS(100));
        for (size_t k = 0; k < n; ++k) {
            char ch = (char)buf[k];
            if (ch == '\r' || ch == '\n') {
                if (s_len > 0U) {
                    s_line[s_len] = '\0';
                    s_len = 0U;
                    handle_command(s_line);
                }
            } else if (s_len < (sizeof(s_line) - 1U)) {
                s_line[s_len++] = ch;
            }
        }

        uint8_t btn = hw_button_b1();
        if (btn != 0U && prev_btn == 0U) { xEventGroupSetBits(g_req, REQ_RESET); }
        prev_btn = btn;

        poll_swd();
        xEventGroupSetBits(g_alive, HB_CMD);
    }
}
