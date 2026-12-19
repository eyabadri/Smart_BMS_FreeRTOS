#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include "feature_ring.h"

static const float SC_MEAN[5]  = { 3.66440006f, -0.96668163f, 26.80619045f,
                                   3.66643166f, -0.96992669f };
static const float SC_SCALE[5] = { 0.25852231f, 1.98429426f, 0.99796586f,
                                   0.25102399f, 0.87499497f };

static int g_fail = 0, g_pass = 0;

#define CHECK(cond, ...) do {                                   \
    if (cond) { g_pass++; }                                     \
    else { g_fail++; printf("    ECHEC : " __VA_ARGS__); printf("\n"); } \
} while (0)

#define HIST_MAX 3000000
static float hv[HIST_MAX], hi[HIST_MAX];
static size_t hn;

static void expected(float v, float i, float t, float out[5])
{
    size_t w = hn < FEAT_WINDOW ? hn : FEAT_WINDOW;
    double sv = 0.0, si = 0.0;
    for (size_t k = hn - w; k < hn; k++) { sv += hv[k]; si += hi[k]; }
    const float feat[5] = { v, i, t, (float)(sv / (double)w), (float)(si / (double)w) };
    for (int k = 0; k < 5; k++) out[k] = (feat[k] - SC_MEAN[k]) / SC_SCALE[k];
}

static float push(float v, float i, float t, float x[5])
{
    float e[5];
    hv[hn] = v; hi[hn] = i; hn++;
    feature_ring_update(v, i, t, x);
    expected(v, i, t, e);
    float m = 0.0f;
    for (int k = 0; k < 5; k++) { float d = fabsf(x[k] - e[k]); if (d > m) m = d; }
    return m;
}

static void restart(void) { feature_ring_reset(); hn = 0; }

static unsigned long long g_seed = 12345ULL;
static float frand(float lo, float hi_)
{
    g_seed = g_seed * 6364136223846793005ULL + 1442695040888963407ULL;
    return lo + (hi_ - lo) * (float)((g_seed >> 40) & 0xFFFFFF) / 16777216.0f;
}

int main(void)
{
    float x[5];
    const float TOL = 2e-6f;

    printf("== T1 : etat apres reset ==\n");
    restart();
    CHECK(feature_ring_count() == 0, "count=%u apres reset", (unsigned)feature_ring_count());

    printf("== T2 : premier echantillon -> moyenne = echantillon ==\n");
    restart();
    push(3.70f, -1.25f, 25.0f, x);
    CHECK(fabsf(x[3] - (3.70f - SC_MEAN[3]) / SC_SCALE[3]) <= TOL,
          "AvgV apres 1 echantillon = %g", x[3]);
    CHECK(fabsf(x[4] - (-1.25f - SC_MEAN[4]) / SC_SCALE[4]) <= TOL, "AvgI apres 1 echantillon = %g", x[4]);
    CHECK(feature_ring_count() == 1, "count=%u", (unsigned)feature_ring_count());

    printf("== T3 : remplissage progressif (warm-up) + compteur ==\n");
    restart();
    float m3 = 0.0f; int count_ok = 1;
    for (unsigned n = 1; n <= 2 * FEAT_WINDOW + 7; n++) {
        float d = push(frand(3.0f, 4.2f), frand(-5.0f, 3.0f), frand(20.0f, 30.0f), x);
        if (d > m3) m3 = d;
        unsigned want = n < FEAT_WINDOW ? n : FEAT_WINDOW;
        if (feature_ring_count() != want) count_ok = 0;
    }
    CHECK(m3 <= TOL, "ecart max warm-up + 2 tours = %g", m3);
    CHECK(count_ok, "count ne suit pas min(n, %d)", FEAT_WINDOW);
    printf("    ecart max vs calcul naif : %.3e\n", m3);

    printf("== T4 : bascule exacte a W=505 (le 506e chasse le 1er) ==\n");
    restart();
    for (unsigned n = 0; n < FEAT_WINDOW; n++) push(4.0f, 1.0f, 25.0f, x);
    float d4 = push(3.0f, -1.0f, 25.0f, x);
    float want_avg = (float)((504.0 * 4.0 + 3.0) / 505.0);
    CHECK(fabsf(x[3] - (want_avg - SC_MEAN[3]) / SC_SCALE[3]) <= TOL && d4 <= TOL,
          "AvgV au 506e = %g (attendu norm de %g)", x[3], want_avg);

    printf("== T5 : echelon -> rampe lineaire sur 505 echantillons ==\n");
    restart();
    for (unsigned n = 0; n < FEAT_WINDOW; n++) push(3.5f, 0.0f, 25.0f, x);
    float m5 = 0.0f;
    for (unsigned k = 1; k <= FEAT_WINDOW; k++) {
        push(4.0f, 2.0f, 25.0f, x);
        float av = x[3] * SC_SCALE[3] + SC_MEAN[3];
        double want = ((FEAT_WINDOW - k) * 3.5 + k * 4.0) / FEAT_WINDOW;
        float d = fabsf(av - (float)want);
        if (d > m5) m5 = d;
    }
    CHECK(m5 <= 1e-6f, "rampe AvgV ecart max %g V", m5);
    printf("    ecart max rampe (en volts) : %.3e\n", m5);

    printf("== T6 : entree constante longue duree -> moyenne constante ==\n");
    restart();
    float m6 = 0.0f;
    for (unsigned n = 0; n < 200000; n++) {
        feature_ring_update(3.7f, -0.5f, 25.0f, x);
        if (n >= FEAT_WINDOW) {
            float d = fabsf(x[3] * SC_SCALE[3] + SC_MEAN[3] - 3.7f);
            if (d > m6) m6 = d;
        }
    }
    CHECK(m6 <= 1e-6f, "derive moyenne constante %g V", m6);
    printf("    derive max sur 200 000 echantillons : %.3e V\n", m6);

    printf("== T7 : reset en cours de route == demarrage a froid (bit-exact) ==\n");
    restart();
    for (unsigned n = 0; n < 1234; n++) feature_ring_update(frand(3, 4), frand(-3, 3), 25, x);
    feature_ring_reset();
    unsigned long long s = g_seed;
    float a[300][5];
    for (unsigned n = 0; n < 300; n++) feature_ring_update(frand(3, 4), frand(-3, 3), 25, a[n]);
    feature_ring_reset();
    g_seed = s;
    int same = 1;
    for (unsigned n = 0; n < 300; n++) {
        feature_ring_update(frand(3, 4), frand(-3, 3), 25, x);
        if (memcmp(x, a[n], sizeof x) != 0) same = 0;
    }
    CHECK(same, "sorties differentes apres reset vs demarrage a froid");
    CHECK(feature_ring_count() == 300, "count=%u apres 300", (unsigned)feature_ring_count());

    printf("== T8 : derive numerique sur 2 000 000 echantillons aleatoires ==\n");
    restart();
    g_seed = 777ULL;
    float m8 = 0.0f;
    for (unsigned n = 0; n < 2000000; n++) {
        float v = frand(2.5f, 4.2f), i = frand(-8.0f, 4.0f);
        hv[hn] = v; hi[hn] = i; hn++;
        feature_ring_update(v, i, 25.0f, x);
        if (n % 9973 == 0 || n == 1999999) {
            float e[5]; expected(v, i, 25.0f, e);
            for (int k = 3; k < 5; k++) { float d = fabsf(x[k] - e[k]); if (d > m8) m8 = d; }
        }
    }
    CHECK(m8 <= TOL, "derive apres 2e6 echantillons %g", m8);
    printf("    ecart max features moyennes : %.3e\n", m8);

    printf("== T9 : entree NaN (capteur defaillant) — comportement observe ==\n");
    restart();
    for (unsigned n = 0; n < 600; n++) feature_ring_update(3.7f, -1.0f, 25.0f, x);
    feature_ring_update(NAN, -1.0f, 25.0f, x);
    unsigned still_nan = 0;
    for (unsigned n = 0; n < 2 * FEAT_WINDOW; n++) {
        feature_ring_update(3.7f, -1.0f, 25.0f, x);
        if (isnan(x[3])) still_nan++;
    }
    printf("    AvgV NaN pendant %u / %u echantillons sains suivants (NaN sorti de la fenetre apres 505)\n",
           still_nan, 2 * FEAT_WINDOW);
    printf("    -> %s\n", still_nan == 2 * FEAT_WINDOW
           ? "EMPOISONNEMENT PERMANENT : seule une remise a zero efface le NaN (sum -= NaN reste NaN)"
           : "le NaN disparait");
    feature_ring_reset();
    feature_ring_update(3.7f, -1.0f, 25.0f, x);
    CHECK(!isnan(x[3]), "reset n'efface pas le NaN");

    printf("\n==============================================================\n");
    printf(" Tests unitaires feature_ring : %d reussis, %d echoues\n", g_pass, g_fail);
    printf(" Verdict : %s\n", g_fail == 0 ? "REUSSI" : "ECHEC");
    printf("==============================================================\n");
    return g_fail == 0 ? 0 : 1;
}
