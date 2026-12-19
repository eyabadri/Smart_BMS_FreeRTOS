#include <stdio.h>
#include <stdlib.h>
#include "../model/fnn_int8.c"
#include "feature_ring.h"
#include "../target/fnn_sigmoid_ref.h"

static int g_fail = 0, g_pass = 0;
#define CHECK(cond, ...) do {                                   \
    if (cond) { g_pass++; }                                     \
    else { g_fail++; printf("    ECHEC : " __VA_ARGS__); printf("\n"); } \
} while (0)

static unsigned long long g_seed = 4242ULL;
static float frand(float lo, float hi)
{
    g_seed = g_seed * 6364136223846793005ULL + 1442695040888963407ULL;
    return lo + (hi - lo) * (float)((g_seed >> 40) & 0xFFFFFF) / 16777216.0f;
}

static int soc_ok(float soc) { return soc >= 0.0f && soc <= 1.0f; }

int main(void)
{
    printf("== L1 : table sigmoid_q sur les 256 logits ==\n");
    int8_t table[256];
    int mono = 1, copy_same = 1;
    for (int l = -128; l <= 127; l++) {
        table[l + 128] = sigmoid_q((int8_t)l);
        if (l > -128 && table[l + 128] < table[l + 127]) mono = 0;
        if (fnn_sigmoid_ref((int8_t)l) != table[l + 128]) copy_same = 0;
    }
    CHECK(mono, "sigmoid_q non monotone");
    CHECK(copy_same, "fnn_sigmoid_ref (copie embarquee) != sigmoid_q d'origine");
    printf("    min %d (logit -128), max %d (logit 127), monotone=%d, copie embarquee identique=%d\n",
           table[0], table[255], mono, copy_same);

    FILE *f = fopen("../target/sigmoid_table_pc.h", "w");
    if (!f) { printf("ERREUR : ecriture ../target/sigmoid_table_pc.h\n"); return 2; }
    fprintf(f, "/* sigmoid_table_pc.h — GENERE par host_test/test_limits.c, ne pas editer.\n"
               " * Sorties de sigmoid_q(logit) calculees sur PC (gcc x86-64, libm mingw),\n"
               " * index = logit + 128. Reference pour l'autotest embarque (newlib). */\n"
               "#ifndef SIGMOID_TABLE_PC_H\n#define SIGMOID_TABLE_PC_H\n#include <stdint.h>\n"
               "static const int8_t SIGMOID_TABLE_PC[256] = {");
    for (int k = 0; k < 256; k++) fprintf(f, "%s%4d,", (k % 16) ? "" : "\n   ", table[k]);
    fprintf(f, "\n};\n#endif\n");
    fclose(f);
    printf("    table ecrite dans ../target/sigmoid_table_pc.h\n");

    printf("== L2 : entrees normalisees extremes finies ==\n");
    const float ext[] = { -1e6f, -1e3f, -50.0f, -4.5f, 0.0f, 4.5f, 50.0f, 1e3f, 1e6f };
    int ext_ok = 1;
    for (unsigned a = 0; a < sizeof ext / sizeof ext[0]; a++) {
        float xin[5] = { ext[a], ext[a], ext[a], ext[a], ext[a] };
        int8_t q; float soc = fnn_int8_inference(xin, &q);
        if (!soc_ok(soc)) ext_ok = 0;
        printf("    x=%9.1e (x5) -> code %4d  SOC %.4f\n", ext[a], q, soc);
    }
    CHECK(ext_ok, "SOC hors [0,1] sur entree extreme");
    CHECK(quantize_input(1e3f) == 127 && quantize_input(-1e3f) == -128,
          "saturation quantize_input incorrecte");

    printf("== L3 : 1 000 000 vecteurs aleatoires dans [-10, 10] ==\n");
    int rnd_ok = 1;
    for (unsigned n = 0; n < 1000000; n++) {
        float xin[5];
        for (int k = 0; k < 5; k++) xin[k] = frand(-10.0f, 10.0f);
        int8_t q; float soc = fnn_int8_inference(xin, &q);
        if (!soc_ok(soc) || soc != ((int32_t)q - MODEL_OUT_ZP) * MODEL_OUT_SCALE) { rnd_ok = 0; break; }
    }
    CHECK(rnd_ok, "sortie invalide ou incoherente code/SOC");

    printf("== L4 : determinisme (meme entree -> meme sortie, 1000 appels) ==\n");
    float xd[5] = { 0.3f, -1.1f, -0.8f, 0.25f, 0.6f };
    int8_t q0; fnn_int8_inference(xd, &q0);
    int det = 1;
    for (int n = 0; n < 1000; n++) { int8_t q; fnn_int8_inference(xd, &q); if (q != q0) det = 0; }
    CHECK(det, "sorties differentes pour une meme entree");

    printf("== L5 : soc_q == NULL accepte ==\n");
    float s_null = fnn_int8_inference(xd, NULL);
    CHECK(s_null == ((int32_t)q0 - MODEL_OUT_ZP) * MODEL_OUT_SCALE, "resultat different avec soc_q=NULL");

    printf("== L6 : NaN / Inf (INFORMATIF : comportement NON DEFINI en C) ==\n");
    const float bad[] = { NAN, INFINITY, -INFINITY, 3e9f };
    const char *bad_name[] = { "NaN", "+Inf", "-Inf", "3e9 (hors int32 apres /scale)" };
    for (int b = 0; b < 4; b++) {
        float xin[5] = { 0, 0, 0, 0, 0 };
        xin[0] = bad[b];
        int8_t q; float soc = fnn_int8_inference(xin, &q);
        printf("    x0=%-30s -> code %4d  SOC %.4f   [PC seulement, peut differer sur ARM]\n",
               bad_name[b], q, soc);
    }
    printf("    -> (int32_t)rintf(NaN/Inf/hors plage) est un comportement non defini :\n"
           "       les entrees doivent etre validees AVANT feature_ring/fnn (probleme connu).\n");

    printf("== L7 : balayage physique au repos (I=0, T=25 C, 600 ech. constants) ==\n");
    printf("    INFORMATIF : SOC predit en fonction de la tension a vide\n");
    float prev = -1.0f; int nondecr = 1;
    for (float v = 3.0f; v <= 4.2001f; v += 0.1f) {
        float xin[5];
        feature_ring_reset();
        for (int n = 0; n < 600; n++) feature_ring_update(v, 0.0f, 25.0f, xin);
        int8_t q; float soc = fnn_int8_inference(xin, &q);
        printf("    V=%.1f V -> SOC %.3f\n", v, soc);
        if (soc < prev) nondecr = 0;
        prev = soc;
    }
    printf("    SOC croissant avec V au repos : %s (attendu physiquement, non impose au modele)\n",
           nondecr ? "oui" : "NON");

    printf("\n==============================================================\n");
    printf(" Cas limites FNN : %d reussis, %d echoues\n", g_pass, g_fail);
    printf(" Verdict : %s\n", g_fail == 0 ? "REUSSI" : "ECHEC");
    printf("==============================================================\n");
    return g_fail == 0 ? 0 : 1;
}
