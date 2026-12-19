#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "fnn_int8.h"

#define N_FEAT        5
#define MAX_REPORTED  10

static uint8_t *read_file(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "ERREUR : impossible d'ouvrir %s\n", path); return NULL; }
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc((size_t)sz);
    if (!buf || fread(buf, 1, (size_t)sz, f) != (size_t)sz) {
        fprintf(stderr, "ERREUR : lecture de %s\n", path);
        fclose(f); free(buf); return NULL;
    }
    fclose(f);
    *len = (size_t)sz;
    return buf;
}

static const int8_t *parse_npy_int8(const uint8_t *buf, size_t len, size_t *n)
{
    if (len < 10 || memcmp(buf, "\x93NUMPY", 6) != 0) {
        fprintf(stderr, "ERREUR : signature .npy absente\n"); return NULL;
    }
    uint8_t major = buf[6];
    size_t hlen, off;
    if (major == 1)      { hlen = buf[8] | (buf[9] << 8); off = 10; }
    else if (major == 2) { hlen = buf[8] | (buf[9] << 8) | ((size_t)buf[10] << 16)
                                 | ((size_t)buf[11] << 24); off = 12; }
    else { fprintf(stderr, "ERREUR : version .npy %u non geree\n", major); return NULL; }
    if (off + hlen > len) { fprintf(stderr, "ERREUR : en-tete .npy tronque\n"); return NULL; }

    char hdr[512];
    size_t cp = hlen < sizeof hdr - 1 ? hlen : sizeof hdr - 1;
    memcpy(hdr, buf + off, cp);
    hdr[cp] = '\0';
    if (!strstr(hdr, "'descr': '|i1'") || !strstr(hdr, "'fortran_order': False")) {
        fprintf(stderr, "ERREUR : dtype/ordre inattendu : %s\n", hdr); return NULL;
    }
    const char *s = strstr(hdr, "'shape': (");
    if (!s) { fprintf(stderr, "ERREUR : shape absente\n"); return NULL; }
    unsigned long long shape = strtoull(s + 10, NULL, 10);
    if (off + hlen + shape != len) {
        fprintf(stderr, "ERREUR : taille donnees %zu != shape %llu\n",
                len - off - hlen, shape);
        return NULL;
    }
    *n = (size_t)shape;
    return (const int8_t *)(buf + off + hlen);
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        fprintf(stderr, "Usage : %s <X_test_norm.bin> <y_np_int8_ref.npy> [sortie.bin]\n", argv[0]);
        return 2;
    }

    size_t xlen, rlen, n_ref;
    uint8_t *xbuf = read_file(argv[1], &xlen);
    uint8_t *rbuf = read_file(argv[2], &rlen);
    if (!xbuf || !rbuf) return 2;

    if (xlen % (N_FEAT * sizeof(float)) != 0) {
        fprintf(stderr, "ERREUR : %s n'est pas un multiple de %d float32\n", argv[1], N_FEAT);
        return 2;
    }
    size_t n_x = xlen / (N_FEAT * sizeof(float));
    const int8_t *ref = parse_npy_int8(rbuf, rlen, &n_ref);
    if (!ref) return 2;
    if (n_x != n_ref) {
        fprintf(stderr, "ERREUR : %zu vecteurs mais %zu references\n", n_x, n_ref);
        return 2;
    }
    const size_t N = n_x;
    const float *X = (const float *)xbuf;

    int8_t *out = malloc(N);
    if (!out) return 2;

    size_t n_ok = 0, n_bad = 0, reported = 0;
    int max_diff = 0;
    long hist[256] = {0};

    for (size_t i = 0; i < N; i++) {
        int8_t q;
        (void)fnn_int8_inference(&X[i * N_FEAT], &q);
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

    if (argc >= 4) {
        FILE *f = fopen(argv[3], "wb");
        if (!f || fwrite(out, 1, N, f) != N) { fprintf(stderr, "ERREUR : ecriture %s\n", argv[3]); return 2; }
        fclose(f);
    }

    printf("==============================================================\n");
    printf(" FNN INT8 — moteur C (fnn_int8.c) vs reference numpy\n");
    printf("==============================================================\n");
    printf("Echantillons        : %zu\n", N);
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

    free(out); free(xbuf); free(rbuf);
    return n_bad == 0 ? 0 : 1;
}
