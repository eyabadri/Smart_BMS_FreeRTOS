#include <math.h>
#include "npy_io.h"
#include "feature_ring.h"
#include "fnn_int8.h"

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-const-variable"
#pragma GCC diagnostic ignored "-Wunused-variable"
#include "fnn_weights_int8.h"
#pragma GCC diagnostic pop

#define N_RAW         3
#define N_FEAT        5
#define MAX_REPORTED  10

static int8_t quantize_like_engine(float x_norm)
{
    int32_t q = (int32_t)rintf(x_norm / MODEL_IN_SCALE) + MODEL_IN_ZP;
    if (q < -128) q = -128;
    if (q >  127) q =  127;
    return (int8_t)q;
}

int main(int argc, char **argv)
{
    static const char *feat_name[N_FEAT] = { "RealV", "RealI", "RealT", "AvgV", "AvgI" };

    if (argc < 4) {
        fprintf(stderr, "Usage : %s <X_test_raw3.bin> <y_np_int8_ref.npy> <X_test_norm.bin> [sortie.bin]\n", argv[0]);
        return 2;
    }

    size_t rawlen, rlen, nlen, n_ref;
    uint8_t *rawbuf  = read_file(argv[1], &rawlen);
    uint8_t *rbuf    = read_file(argv[2], &rlen);
    uint8_t *normbuf = read_file(argv[3], &nlen);
    if (!rawbuf || !rbuf || !normbuf) return 2;

    if (rawlen % (N_RAW * sizeof(float)) || nlen % (N_FEAT * sizeof(float))) {
        fprintf(stderr, "ERREUR : taille de fichier non multiple de 3 ou 5 float32\n");
        return 2;
    }
    const int8_t *ref = parse_npy_int8(rbuf, rlen, &n_ref);
    if (!ref) return 2;
    size_t n_raw  = rawlen / (N_RAW * sizeof(float));
    size_t n_norm = nlen / (N_FEAT * sizeof(float));
    if (n_raw != n_ref || n_norm != n_ref) {
        fprintf(stderr, "ERREUR : %zu brut / %zu norm / %zu references\n", n_raw, n_norm, n_ref);
        return 2;
    }
    const size_t N = n_raw;
    const float *R  = (const float *)rawbuf;
    const float *XN = (const float *)normbuf;

    int8_t *out = malloc(N);
    if (!out) return 2;

    size_t n_ok = 0, n_bad = 0, reported = 0;
    int max_diff = 0;
    long hist[256] = {0};
    double feat_maxabs[N_FEAT] = {0};
    size_t feat_maxidx[N_FEAT] = {0};
    size_t qcode_diff[N_FEAT] = {0};
    size_t samples_with_qdiff = 0;

    feature_ring_reset();

    for (size_t i = 0; i < N; i++) {
        float x[N_FEAT];
        feature_ring_update(R[i * N_RAW + 0], R[i * N_RAW + 1], R[i * N_RAW + 2], x);

        int any_q = 0;
        for (int k = 0; k < N_FEAT; k++) {
            double d = fabs((double)x[k] - (double)XN[i * N_FEAT + k]);
            if (d > feat_maxabs[k]) { feat_maxabs[k] = d; feat_maxidx[k] = i; }
            if (quantize_like_engine(x[k]) != quantize_like_engine(XN[i * N_FEAT + k])) {
                qcode_diff[k]++;
                any_q = 1;
            }
        }
        samples_with_qdiff += any_q;

        int8_t q;
        (void)fnn_int8_inference(x, &q);
        out[i] = q;
        int d = (int)q - (int)ref[i];
        hist[d + 128]++;
        if (d == 0) { n_ok++; continue; }
        n_bad++;
        if (abs(d) > max_diff) max_diff = abs(d);
        if (reported < MAX_REPORTED) {
            printf("  divergence i=%7zu  attendu=%5d  obtenu=%5d  ecart=%+d LSB\n",
                   i, ref[i], q, d);
            reported++;
        }
    }

    if (argc >= 5) {
        FILE *f = fopen(argv[4], "wb");
        if (!f || fwrite(out, 1, N, f) != N) { fprintf(stderr, "ERREUR : ecriture %s\n", argv[4]); return 2; }
        fclose(f);
    }

    printf("==============================================================\n");
    printf(" Chaine brute : (V,I,T) -> feature_ring -> fnn_int8 vs numpy\n");
    printf("==============================================================\n");
    printf("Echantillons        : %zu   (tampon plein apres %u)\n", N, (unsigned)FEAT_WINDOW);
    printf("Etat final tampon   : count=%u\n", (unsigned)feature_ring_count());
    printf("--- Diagnostic features (C vs X_test_norm.bin Python) ---\n");
    for (int k = 0; k < N_FEAT; k++)
        printf("  %-6s ecart max %.3e (i=%zu)  codes int8 differents : %zu\n",
               feat_name[k], feat_maxabs[k], feat_maxidx[k], qcode_diff[k]);
    printf("  Echantillons avec >=1 code d'entree different : %zu\n", samples_with_qdiff);
    printf("--- Sortie SOC int8 vs y_np_int8_ref ---\n");
    printf("Identiques          : %zu\n", n_ok);
    printf("Divergences         : %zu\n", n_bad);
    printf("Ecart max           : %d LSB\n", max_diff);
    if (n_bad) {
        printf("Histogramme ecarts  :\n");
        for (int k = 0; k < 256; k++)
            if (hist[k] && k != 128) printf("  %+4d LSB : %ld\n", k - 128, hist[k]);
    }
    printf("Verdict             : %s\n", n_bad == 0 ? "REUSSI (bit-exact)" : "ECHEC");
    printf("==============================================================\n");

    free(out); free(rawbuf); free(rbuf); free(normbuf);
    return n_bad == 0 ? 0 : 1;
}
