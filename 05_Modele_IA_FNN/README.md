# fnn_port — Portage et validation du FNN SOC (stage ACTIA) vers STM32F407

Modèle : FNN 5 → 64 → 32 → 1 (ReLU, sortie sigmoïde), 2 497 paramètres, INT8
quantifié par canal, moteur **C pur** (`fnn_int8.c`, sans CMSIS-NN ni TFLM),
prétraitement embarqué `feature_ring.c` (moyennes glissantes 505 échantillons,
sommes en `double`, StandardScaler). Données de test : UDDS 25 °C, Panasonic
18650PF, 224 187 échantillons.

Ce dossier est **hors du projet CubeIDE** (`../SOC/`) : les tests PC ont leur
propre `main()` et casseraient la compilation du firmware.

## Contenu

| Dossier / fichier | Rôle |
|---|---|
| `model/` | Moteur du stage, code identique, commentaires retirés |
| `data/` | Vecteurs et références du stage (voir tableau plus bas) |
| `target/` | Code embarqué d'autotest : `fnn_selftest_core.c/.h` (sans HAL), `fnn_selftest_task.c/.h` (tâche FreeRTOS, DWT, UART), en-têtes générés |
| `host_test/` | Bancs de test PC, script de validation UART, `run_pc_tests.sh` |
| `arm_check/` | Compilation croisée Cortex-M4F du module |
| `SHA256SUMS.txt` | Empreintes de `model/` et `data/` (vérifiées par `run_pc_tests.sh`) |

Données (`data/`) :

| Fichier | Contenu | Origine |
|---|---|---|
| `X_test_norm.bin` | 224 187 × 5 float32 LE, entrées normalisées | livrables INT8 du stage |
| `X_test_raw3.bin` | 224 187 × 3 float32 LE, V [V], I [A, décharge < 0], T [°C] | idem, `using the buffer/` |
| `y_np_int8_ref.npy` | 224 187 int8, sorties du moteur numpy de référence | idem (3 copies identiques) |
| `y_test_true.npy` | SOC réel = 1 + Ah/2,9 | idem |
| `y_pred_i8.npy`, `y_pred_f32.npy` | Sorties TFLite INT8 / Keras float32 (déquantifiées) | idem |
| `scaler_mean.npy`, `scaler_scale.npy` | StandardScaler de l'entraînement | `panasonic_fnn_bundle/` |

## Rejouer tous les tests PC

```
bash host_test/run_pc_tests.sh          # tests PC (gcc, python, numpy, pandas)
bash arm_check/build_arm_check.sh       # compilation croisée du module
```

L'étape 5 a besoin du fichier CSV UDDS du jeu Panasonic, non fourni ici ; son résultat est dans `host_test/log_etape5_unites.txt`.

## Résultats mesurés sur PC (2026-10-29)

gcc 15.2.0 x86_64-w64-mingw32 ; arm-none-eabi-gcc 12.3.1 (CubeIDE 1.17.0).

| Étape | Test | Résultat |
|---|---|---|
| 1 | Moteur C, entrées normalisées → vs `y_np_int8_ref` (-O2, -O2 -ffp-contract=off, -O0) | **224 187 / 224 187**, 0 LSB ; contrôle négatif : 26 140 divergences détectées |
| 1 | Précision | RMSE C INT8 1,119 % ; TFLite INT8 1,122 % ; Keras f32 0,703 % ; C vs TFLite : 99,69 % identiques, max 4 LSB |
| 2 | Chaîne brute V/I/T → `feature_ring` → FNN | **224 187 / 224 187** (504/504 en remplissage) ; features C vs Python ≤ 2,0e-6 ; 0 code d'entrée différent |
| 3 | Tests unitaires du tampon (13) : reset, 1er échantillon, remplissage, bascule à 505, rampe, constante 200 000 éch., reset = démarrage à froid, 2 000 000 éch. aléatoires | **13/13**, écart 0 vs recalcul naïf |
| 4 | Cas limites (7) : table sigmoïde 256 (monotone), copie embarquée = original, extrêmes ±1e6, 1 000 000 vecteurs aléatoires, déterminisme, `soc_q = NULL` | **7/7** |
| 5 | Scaler C = `.npy` ; `X_test_raw3` = CSV UDDS (≤ 9,3e-7) ; I < 0 = décharge (Ah = ∫I dt à 4 mAh près) ; `y_test_true` = 1 + Ah/2,9 ; W de l'UDDS = 505 | **réussi** |
| 6 | Compilation croisée Cortex-M4F (options du projet F407, -O0/-O2/-Os, ±`-ffp-contract=off`) | 0 avertissement ; **0 instruction FMA** générée ; `fnn_int8.o` 4,1–4,8 Ko text, `feature_ring.o` 0,4–0,7 Ko text + 4 064 o bss ; pile `fnn_int8_inference` 160–168 o |
| 6 | Bibliothèques tirées au lien | `expf`, `rintf`, émulation double `__aeabi_dadd/dsub/ddiv/dmul/f2d/d2f/i2d` |
| 7 | Code d'autotest embarqué exécuté sur PC | T1 256/256 ; T2 1200/1200 ; littéraux float = `X_test_raw3.bin` bit à bit |
| 7 | Firmware d'autotest = projet SOC + FNN, compilé et lié hors projet | 53 sources, 1 avertissement attendu ; `text 69472, data 472, bss 23048` (statique, **pas une mesure carte**) |
| 7 | Script `validate_f407.py` contre une carte **simulée** sur PC | 224 187 / 224 187, RMSE 1,119 % (teste le script, pas la carte) |

## Statut des validations

| Test | PC | Carte |
|---|---|---|
| Moteur C et chaîne brute, 224 187 échantillons | identiques | identiques (`host_test/y_chip_f407.npy`) |
| T1 : sigmoïde | 256/256 | 256/256 |
| T2 : chaîne brute embarquée | 1200/1200 | 1200/1200 |
| T3 : durée d'une inférence | — | 1,42 ms en moyenne |
| T4 : marge de pile minimale | — | 794 mots sur 1024 |
| T5 : période de 100 ms, 300 cycles | — | 0 dépassement |

Mesures de la carte : `host_test/log_carte_T1_T5.txt`. Pour les refaire, mettre `FNN_SELFTEST` à 1 dans `main.c`.

## Limites connues

1. **Fenêtre de 505 échantillons liée à l'UDDS.** À l'entraînement, la fenêtre
   était recalculée par fichier, W = round(50 s / dt médian) : 495, 500 ou 505
   selon le fichier. 505 correspond à l'UDDS (dt médian 0,0990 s, 10,10 Hz).
   À exactement 10,000 Hz (tâche à 100 ms), la même règle donne **W = 500**.
   **Décision (2026-10-29) : W = 505 conservé** pour la validation sur carte
   (seule valeur qui reproduit la référence). Le choix 505 / 500 sera tranché
   au moment du BMS réel, avec une analyse de précision sur PC.
2. **Le « 10 Hz » est approximatif** : UDDS dt médian 0,0990 s, moyen 0,1001 s,
   16 trous > 0,5 s (max 2,3 s).
3. **NaN / Inf / valeurs énormes non gérés.** `(int32_t)rintf(NaN)` est un
   comportement non défini (résultat différent PC/ARM possible) ; un seul NaN
   empoisonne `feature_ring` **définitivement** (seul `feature_ring_reset()`
   l'efface). Le BMS devra valider V/I/T avant de les donner au tampon.
4. **SOC max = 99,61 %** (code 127 = 255/256) : la sortie INT8 ne peut pas
   afficher 100 %.
5. **Marges d'arrondi faibles** : 161 features à < 1e-5 d'un seuil de
   quantification ; sigmoïde à 6,7e-5 LSB d'un seuil (logits 104 et −112).
   Aucun basculement, ni sur PC ni sur la carte.
6. **Modèle valable pour la Panasonic 18650PF à ~25 °C.** Sur une autre cellule
   ou une autre température, les prédictions ne sont pas validées.
7. Pendant le flux UART, la tâche FNN scrute l'UART en continu à la
   priorité 3 : les tâches LED (priorité 2) ne tournent plus. Acceptable pour le
   firmware de validation, pas pour le BMS final (passer en réception par
   interruption + file FreeRTOS).
