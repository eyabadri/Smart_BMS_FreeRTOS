#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "fnn_selftest_core.h"

int main(int argc, char **argv)
{
    int fail = 0;
    fnn_check_t r;

    fnn_selftest_sigmoid(&r);
    printf("T1 sigmoide       : %u/%u identiques (ecart max %d)\n",
           (unsigned)r.ok, (unsigned)r.n, (int)r.max_diff);
    fail |= (r.bad != 0 || r.n != 256);

    fnn_selftest_golden(&r, NULL, NULL, NULL);
    printf("T2 vecteurs dores : %u/%u identiques (ecart max %d, 1er divergent %d)\n",
           (unsigned)r.ok, (unsigned)r.n, (int)r.max_diff, (int)r.first_bad);
    fail |= (r.bad != 0 || r.n != fnn_golden_count());

    if (argc > 1) {
        FILE *f = fopen(argv[1], "rb");
        if (!f) { printf("ERREUR ouverture %s\n", argv[1]); return 2; }
        uint32_t n = fnn_golden_count(), same = 0;
        for (uint32_t k = 0; k < n; k++) {
            float v[3];
            if (fread(v, sizeof v, 1, f) != 1) break;
            if (memcmp(v, fnn_golden_raw(k), sizeof v) == 0) same++;
        }
        fclose(f);
        printf("Litteraux float   : %u/%u identiques bit a bit a X_test_raw3.bin\n",
               (unsigned)same, (unsigned)n);
        fail |= (same != n);
    }

    printf("Verdict           : %s\n", fail ? "ECHEC" : "REUSSI");
    return fail ? 1 : 0;
}
