#ifndef NPY_IO_H
#define NPY_IO_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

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

#endif
