#include "bms_rtos.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern char g_out[]; extern volatile size_t g_out_len;
extern volatile int g_iwdg_started, g_button, g_host_real, g_led_alarm;
extern volatile uint64_t g_iwdg_last_refresh_ms, g_iwdg_max_gap_ms;
extern volatile uint32_t g_led_alarm_toggles;
extern volatile float g_host_v[2];
static int g_fail = 0, g_pass = 0;
static char *g_mode;

#define CHECK(c, ...) do { if (c) { ++g_pass; printf("  OK   "); } else { ++g_fail; printf("  FAIL "); } printf(__VA_ARGS__); printf("\n"); fflush(stdout); } while (0)

static void send(const char *cmd) { xStreamBufferSend(g_rxStream, cmd, strlen(cmd), portMAX_DELAY); }
static void wait_ms(uint32_t ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }
static size_t mark(void) { return g_out_len; }
static const char *find_from(size_t from, const char *prefix)
{
    static char line[512];
    size_t end = g_out_len, i = from;
    while (i < end) {
        size_t j = i; while (j < end && g_out[j] != '\n') ++j;
        size_t n = j - i; if (n >= sizeof(line)) n = sizeof(line) - 1;
        memcpy(line, g_out + i, n); line[n] = 0;
        char *r = strchr(line, '\r'); if (r) *r = 0;
        if (strncmp(line, prefix, strlen(prefix)) == 0) return line;
        i = j + 1;
    }
    return NULL;
}
static int find_last(const char *prefix, char *out, size_t outsz)
{
    int found = 0; size_t i = 0, end = g_out_len;
    while (i < end) {
        size_t j = i; while (j < end && g_out[j] != '\n') ++j;
        if (j - i >= strlen(prefix) && strncmp(g_out + i, prefix, strlen(prefix)) == 0) {
            size_t n = j - i; if (n >= outsz) n = outsz - 1;
            memcpy(out, g_out + i, n); out[n] = 0; char *r = strchr(out, '\r'); if (r) *r = 0; found = 1;
        }
        i = j + 1;
    }
    return found;
}
static uint64_t now_ms(void); 
#include <time.h>
static uint64_t now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (uint64_t)t.tv_sec * 1000ULL + (uint64_t)t.tv_nsec / 1000000ULL; }

static int last_stat(size_t from, unsigned v[8])
{
    int ok = 0; size_t i = from, end = g_out_len; char line[256];
    while (i < end) {
        size_t j = i; while (j < end && g_out[j] != '\n') ++j;
        size_t n = j - i; if (n >= sizeof(line)) n = sizeof(line) - 1;
        memcpy(line, g_out + i, n); line[n] = 0;
        unsigned long ms; unsigned m, a, b, c, d, e, f;
        if (sscanf(line, "$STAT,%lu,%u,%u,%u,%u,%u,%u,%u", &ms, &m, &a, &b, &c, &d, &e, &f) == 8) {
            v[0] = m; v[1] = a; v[2] = b; v[3] = c; v[4] = d; v[5] = e; v[6] = f; v[7] = (unsigned)ms; ok = 1;
        }
        i = j + 1;
    }
    return ok;
}

static void check_stream(size_t from, size_t to, int min_frames)
{
    size_t i = from; char line[256]; long prev = -1; int frames = 0, gaps = 0, badfields = 0, stat_mismatch = 0;
    long last_data_ms = -1;
    while (i < to) {
        size_t j = i; while (j < to && g_out[j] != '\n') ++j;
        size_t n = j - i; if (n >= sizeof(line)) n = sizeof(line) - 1;
        memcpy(line, g_out + i, n); line[n] = 0;
        if (strncmp(line, "$DATA,", 6) == 0) {
            int commas = 0; for (char *p = line; *p; ++p) if (*p == ',') ++commas;
            if (commas != 9) ++badfields;
            long ms = strtol(line + 6, NULL, 10);
            if (prev >= 0 && ms != prev + 100 && ms != 0) ++gaps;
            prev = ms; last_data_ms = ms; ++frames;
        } else if (strncmp(line, "$STAT,", 6) == 0) {
            int commas = 0; for (char *p = line; *p; ++p) if (*p == ',') ++commas;
            if (commas != 10) ++badfields;
            if (strtol(line + 6, NULL, 10) != last_data_ms) ++stat_mismatch;
        } else if (strncmp(line, "#INFO,RESET", 11) == 0) {
            prev = -1;
        }
        i = j + 1;
    }
    CHECK(frames >= min_frames, "flux 10 Hz : %d trames $DATA (attendu >= %d)", frames, min_frames);
    CHECK(gaps == 0, "aucun trou ni doublon dans t_ms (sauts = %d)", gaps);
    CHECK(badfields == 0, "format : 10 champs $DATA, 11 champs $STAT (erreurs = %d)", badfields);
    CHECK(stat_mismatch == 0, "chaque $STAT suit la $DATA du meme echantillon (ecarts = %d)", stat_mismatch);
}

static void test_sim(void)
{
    unsigned st[8];
    printf("[1] Demarrage\n");
    wait_ms(6000);
    CHECK(find_from(0, "#INFO,MODE=SIMULATION,INA1=0,INA2=0,RST=HOST,FW=RTOS6") != NULL, "#INFO de demarrage");
    check_stream(0, g_out_len, 38);
    CHECK(g_iwdg_started, "IWDG demarre apres le premier tour de heartbeats");
    const char *d = find_from(0, "#DIAG,up=5,");
    CHECK(d != NULL, "#DIAG a 5 s : %s", d ? d : "(absent)");

    printf("[2] Injection UV cellule 1 (simulation)\n");
    size_t m = mark(); send("FAULT UV 1\n"); wait_ms(1000);
    CHECK(find_from(m, "#ACK,FAULT,UV,1") != NULL, "#ACK,FAULT,UV,1");
    CHECK(last_stat(m, st) && (st[2] & 1U) && st[3] == 0 && st[5] == 0 && st[6] == 1,
          "defaut UV verrouille cellule 1 (fault1=%u load1=%u), cellule 2 intacte (fault2=%u load2=%u)", st[2], st[3], st[5], st[6]);

    printf("[3] CLEAR refuse tant que la cause est presente, accepte ensuite\n");
    m = mark(); send("CLEAR\n"); wait_ms(500);
    CHECK(find_from(m, "#ACK,CLEAR,1,0") != NULL, "CLEAR avec UV encore injecte -> #ACK,CLEAR,1,0 (garde)");
    send("FAULT NONE 1\n"); wait_ms(500);
    m = mark(); send("CLEAR\n"); wait_ms(800);
    CHECK(find_from(m, "#ACK,CLEAR,0,0") != NULL, "cause retiree -> #ACK,CLEAR,0,0");
    CHECK(last_stat(mark() - 1 > m ? m : m, st) && st[2] == 0 && st[3] == 1, "decharge de nouveau autorisee (fault1=%u load1=%u)", st[2], st[3]);

    printf("[4] Commandes invalides\n");
    m = mark(); send("FAULT XYZ\n"); send("FAULT UV 3\n"); send("HELLO\n"); wait_ms(500);
    CHECK(find_from(m, "#ACK,FAULT,UNKNOWN") != NULL, "FAULT XYZ -> UNKNOWN");
    CHECK(find_from(m, "#ACK,FAULT,BAD_CELL") != NULL, "FAULT UV 3 -> BAD_CELL");
    CHECK(find_from(m, "#ACK,UNKNOWN_CMD") != NULL, "HELLO -> UNKNOWN_CMD");

    printf("[5] RESET par commande puis par bouton B1\n");
    m = mark(); send("RESET\n"); wait_ms(600);
    CHECK(find_from(m, "#INFO,RESET,MODE=SIMULATION") != NULL, "RESET -> #INFO,RESET");
    CHECK(find_from(m, "$DATA,0,") != NULL, "nouvelle session : t_ms repart de 0");
    m = mark(); g_button = 1; wait_ms(300); g_button = 0; wait_ms(600);
    CHECK(find_from(m, "#INFO,RESET,MODE=SIMULATION") != NULL, "bouton B1 -> RESET");
    size_t s5 = mark(); wait_ms(3000);
    check_stream(s5, g_out_len, 28);

    printf("[6] Chien de garde : une tache bloquee\n");
    CHECK(g_iwdg_max_gap_ms <= 600, "IWDG rafraichi regulierement (ecart max %lu ms <= 600)", (unsigned long)g_iwdg_max_gap_ms);
    static char dl[512]; int hd = find_last("#DIAG,up=", dl, sizeof(dl));
    printf("       dernier diagnostic : %s\n", hd ? dl : "-");
    CHECK(hd && strstr(dl, "qfull=0") && strstr(dl, "fdrop=0") && strstr(dl, "ovr=0") && strstr(dl, "sto=0"),
          "aucun echantillon/trame perdu, aucun depassement, aucun timeout de T_Safety");
    m = mark(); vTaskSuspend(g_hEstim); uint64_t t0 = now_ms(); wait_ms(1500);
    CHECK(find_from(m, "#DIAG,HB_MISSING=0x04") != NULL, "T_Estim bloquee -> #DIAG,HB_MISSING=0x04");
    CHECK(now_ms() - g_iwdg_last_refresh_ms >= 1000 && g_iwdg_last_refresh_ms <= t0 + 600,
          "IWDG n'est plus rafraichi -> la carte redemarrerait (dernier rafraichissement il y a %lu ms)", (unsigned long)(now_ms() - g_iwdg_last_refresh_ms));
    vTaskResume(g_hEstim); wait_ms(1200);
    CHECK(now_ms() - g_iwdg_last_refresh_ms < 600, "tache relancee -> rafraichissement repris");

    printf("[7] Commande WDGTEST (demonstration IWDG)\n");
    m = mark(); send("WDGTEST\n"); wait_ms(1500);
    CHECK(find_from(m, "#ACK,WDGTEST,HANG") != NULL, "#ACK,WDGTEST,HANG");
    CHECK(find_from(m, "#DIAG,HB_MISSING=0x10") != NULL, "T_Cmd bloquee -> HB_MISSING=0x10");
    CHECK(now_ms() - g_iwdg_last_refresh_ms >= 1000, "plus de rafraichissement IWDG -> reset attendu sur la carte");
}

static void test_real(void)
{
    unsigned st[8];
    printf("[R1] Demarrage en mode REEL (2 INA219 simules, V = 3,90 / 3,95 V)\n");
    wait_ms(3500);
    CHECK(find_from(0, "#INFO,MODE=REAL,INA1=1,INA2=1,RST=HOST") != NULL, "#INFO,MODE=REAL");
    CHECK(last_stat(0, st) && st[0] == 1 && st[3] == 1 && st[6] == 1, "$STAT mode=1, decharge autorisee sur les 2 voies");
    size_t m = mark(); send("FAULT UV 1\n"); wait_ms(400);
    CHECK(find_from(m, "#ACK,FAULT,REJECTED_REAL_MODE") != NULL, "injection refusee en mode reel");
    m = mark(); send("WDGTEST\n"); wait_ms(400);
    CHECK(find_from(m, "#ACK,WDGTEST,REJECTED_REAL_MODE") != NULL, "WDGTEST refuse en mode reel");

    printf("[R2] Sous-tension reelle sur la voie 1 (2,95 V, courant present)\n");
    m = mark(); uint32_t tog0 = g_led_alarm_toggles; g_host_v[0] = 2.95f; wait_ms(1500);
    CHECK(last_stat(m, st) && (st[2] & 1U) && st[3] == 0, "UV verrouille, decharge interdite (fault1=%u load1=%u)", st[2], st[3]);
    CHECK(find_from(m, "#ALARM,PULL_J1,1") != NULL, "#ALARM,PULL_J1 emis (courant encore present)");
    CHECK(g_led_alarm_toggles - tog0 >= 5, "LED d'alarme clignote rapidement (%u basculements)", (unsigned)(g_led_alarm_toggles - tog0));

    printf("[R3] Verrou : CLEAR et RESET ne liberent pas une cellule sous 3,20 V\n");
    g_host_v[0] = 3.10f; wait_ms(300);
    m = mark(); send("CLEAR\n"); wait_ms(500);
    CHECK(find_from(m, "#ACK,CLEAR,1,0") != NULL, "CLEAR a 3,10 V -> UV garde");
    m = mark(); send("RESET\n"); wait_ms(800);
    CHECK(find_from(m, "#INFO,RESET,MODE=REAL") != NULL, "RESET execute");
    CHECK(last_stat(m, st) && (st[2] & 1U) && st[3] == 0, "apres RESET le defaut UV est TOUJOURS verrouille (correctif du 16/12)");
    g_host_v[0] = 3.30f; wait_ms(300);
    m = mark(); send("CLEAR\n"); wait_ms(800);
    CHECK(find_from(m, "#ACK,CLEAR,0,0") != NULL, "a 3,30 V -> CLEAR accepte");
    CHECK(last_stat(m, st) && st[2] == 0 && st[3] == 1, "decharge de nouveau autorisee");
    check_stream(0, g_out_len, 50);
}

static void driver(void *arg)
{
    (void)arg;
    if (strcmp(g_mode, "real") == 0) test_real(); else test_sim();
    FILE *f = fopen(strcmp(g_mode, "real") == 0 ? "uart_real.log" : "uart_sim.log", "w");
    if (f) { fwrite(g_out, 1, g_out_len, f); fclose(f); }
    printf("RESULTAT %s : %d OK, %d ECHEC\n", g_mode, g_pass, g_fail);
    fflush(stdout);
    exit(g_fail ? 1 : 0);
}

int main(int argc, char **argv)
{
    g_mode = (argc > 1) ? argv[1] : "sim";
    if (strcmp(g_mode, "real") == 0) g_host_real = 1;
    setvbuf(stdout, NULL, _IONBF, 0);
    if (bms_rtos_init() != 0) { printf("bms_rtos_init a echoue\n"); return 2; }
    xTaskCreate(driver, "Test", 8192, NULL, 6, NULL);
    vTaskStartScheduler();
    return 0;
}
