#include <stdio.h>
#include "bms_protect.h"

static int fails = 0;
#define CHECK(c, msg) do { if (!(c)) { printf("FAIL: %s (line %d)\n", msg, __LINE__); ++fails; } } while (0)

static BmsCellInput_t ok_in(float v, float i, float t) { BmsCellInput_t x = { v, i, t, 1U, 1U }; return x; }
static void run(BmsProtect_t *p, BmsCellInput_t in, int n) { for (int k = 0; k < n; ++k) bms_protect_step(p, &in); }

int main(void)
{
    BmsProtect_t p;

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, 25.f), 1);
    CHECK(p.load_on == 1 && p.fault == 0 && p.warn == 0, "nominal load on");

    bms_protect_init(&p, 0);
    run(&p, ok_in(3.8f, -0.8f, 25.f), 20);
    CHECK(p.load_on == 0, "absent cell stays off");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.05f, -0.8f, 25.f), 10);
    CHECK((p.warn & BMS_ALM_UV) && !(p.fault & BMS_ALM_UV) && p.load_on, "UV warning only");
    run(&p, ok_in(2.95f, -0.8f, 25.f), 4);
    CHECK(!(p.fault & BMS_ALM_UV) && p.load_on, "UV not cut after 4 samples (debounce)");
    run(&p, ok_in(2.95f, -0.8f, 25.f), 1);
    CHECK((p.fault & BMS_ALM_UV) && p.load_on == 0, "UV cut after 5 samples");
    bms_protect_init(&p, 1);
    for (int k = 0; k < 20; ++k) { run(&p, ok_in(2.95f, -0.8f, 25.f), 4); run(&p, ok_in(3.6f, -0.8f, 25.f), 1); }
    CHECK(!(p.fault & BMS_ALM_UV), "UV glitches shorter than debounce never cut");

    bms_protect_init(&p, 1);
    run(&p, ok_in(2.9f, -0.8f, 25.f), 6);
    run(&p, ok_in(3.15f, 0.f, 25.f), 50);
    CHECK((p.fault & BMS_ALM_UV) && p.load_on == 0, "UV stays latched after rebound");
    BmsCellInput_t last = ok_in(3.15f, 0.f, 25.f);
    CHECK(bms_protect_clear(&p, &last) & BMS_ALM_UV, "clear refused at 3.15 V");
    last = ok_in(3.25f, 0.f, 25.f);
    CHECK(bms_protect_clear(&p, &last) == 0 && p.load_on == 1, "clear accepted at 3.25 V");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.09f, -0.5f, 25.f), 1);
    run(&p, ok_in(3.12f, -0.5f, 25.f), 1);
    CHECK(p.warn & BMS_ALM_UV, "UV warn kept inside hysteresis band");
    run(&p, ok_in(3.16f, -0.5f, 25.f), 1);
    CHECK(!(p.warn & BMS_ALM_UV), "UV warn cleared above 3.15 V");

    bms_protect_init(&p, 1);
    run(&p, ok_in(4.30f, 0.5f, 25.f), 5);
    CHECK((p.fault & BMS_ALM_OV) && !p.load_on, "OV cut");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, 42.f), 3);
    CHECK((p.warn & BMS_ALM_OT) && !(p.fault & BMS_ALM_OT), "OT warning only");
    run(&p, ok_in(3.8f, -0.8f, 46.f), 5);
    CHECK((p.fault & BMS_ALM_OT) && !p.load_on, "OT cut");
    last = ok_in(3.8f, 0.f, 40.f);
    CHECK(bms_protect_clear(&p, &last) & BMS_ALM_OT, "OT clear refused at 40 C");
    last = ok_in(3.8f, 0.f, 37.f);
    CHECK(bms_protect_clear(&p, &last) == 0, "OT clear accepted at 37 C");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, -2.f), 5);
    CHECK((p.fault & BMS_ALM_UT) && !p.load_on, "UT cut");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.7f, -3.5f, 25.f), 2);
    CHECK(!(p.fault & BMS_ALM_OC), "OC not cut after 2 samples");
    run(&p, ok_in(3.7f, -3.5f, 25.f), 1);
    CHECK((p.fault & BMS_ALM_OC) && !p.load_on, "OC cut after 3 samples");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, 25.f), 1);
    BmsCellInput_t lost = { 2.0f, -9.f, 25.f, 0U, 1U };
    run(&p, lost, 9);
    CHECK(!(p.fault & (BMS_ALM_INA | BMS_ALM_UV | BMS_ALM_OC)) && p.load_on, "INA: 0.9 s tolerated, stale values ignored");
    run(&p, lost, 1);
    CHECK((p.fault & BMS_ALM_INA) && !p.load_on, "INA fault after 1 s");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, 25.f), 1);
    BmsCellInput_t ntc = { 3.8f, -0.8f, 99.f, 1U, 0U };
    run(&p, ntc, 5);
    CHECK((p.fault & BMS_ALM_NTC) && !(p.fault & BMS_ALM_OT) && !p.load_on, "NTC fault, no false OT");

    bms_protect_init(&p, 1);
    run(&p, ntc, 3);
    CHECK(!p.armed && !p.load_on, "not armed without temperature sensor");

    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, -0.8f, 25.f), 50);
    CHECK(!(p.fault & BMS_ALM_FROZEN), "frozen not yet at 49 identical steps");
    run(&p, ok_in(3.8f, -0.8f, 25.f), 1);
    CHECK((p.fault & BMS_ALM_FROZEN) && !p.load_on, "frozen detected");
    bms_protect_init(&p, 1);
    for (int k = 0; k < 200; ++k) run(&p, ok_in(3.8f + 0.001f * (k & 1), -0.8f, 25.f), 1);
    CHECK(!(p.fault & BMS_ALM_FROZEN), "changing values are not frozen");
    bms_protect_init(&p, 1);
    run(&p, ok_in(3.8f, 0.0f, 25.f), 200);
    CHECK(!(p.fault & BMS_ALM_FROZEN), "rest (I = 0) is not frozen");

    if (fails == 0) { printf("test_bms_protect: ALL PASS\n"); return 0; }
    printf("test_bms_protect: %d FAILURES\n", fails);
    return 1;
}
