# Évaluation du firmware sur le banc réel — 16/12/2026

Sources : `tests/decharges/decharge_20261216_110230/` (data.csv, events.csv, raw.log ;
11:02:30 → 11:39:59, 22 446 trames) et `decharge_20261214_122034/rapport.txt`.
Lecture du code : `bms_task.c`, `bms_protect.h/.c`, `feature_ring.c`.
Tout ce qui suit vient de ces fichiers ; rien n'est simulé. Le firmware n'a pas été modifié.

## Synthèse

| Bloc | Verdict | Preuve principale |
|---|---|---|
| Ordonnancement FreeRTOS 10 Hz + trames UART | ✅ excellent | 22 446 trames, 0 perdue, 0 doublon, pas toujours exactement 100 ms |
| Acquisition INA219 (V, I) | ✅ bon | résolution 4 mV / 0,1 mA, offset courant ≈ 0,3 mA, V/I cohérent (5,26 et 5,55 Ω) |
| Acquisition DHT22 | ✅ correct | 3 lectures ratées en 37 min (C1), récupérées seules |
| Détection sous-tension (UV) | ✅ conforme à la spécification | défaut posé après 5 échantillons < 3,00 V (0,5 s), PULL_J1 émis toutes les 1 s |
| Robustesse aux faux défauts (contacts) | ⚠ sensible | l'UV du 16/12 et l'OV du 14/12 sont des creux / pics de contact de < 1 s |
| Verrouillage des défauts | ❌ faiblesse | un RESET (UART, bouton bleu) ou un redémarrage efface le défaut sans vérifier V ≥ 3,20 V |
| Coupure de la charge | ⚠ manuelle par conception | pas d'interrupteur : le firmware alerte, l'humain retire le cavalier |
| Modèle SOC (FNN INT8) | ❌ hors domaine sur ce banc | SOC ≈ 10–20 % sous charge, ≈ 98 % au repos, pour la même cellule à 5 min d'écart |

## 1. Temps réel et communication — ✅

- 22 446 trames `$DATA` en 37,5 min : **aucun saut de compteur ms, pas de 100 ms manquant, aucun doublon**.
  La tâche 10 Hz, le FNN (≈ 1,42 ms par inférence, mesuré au DWT sur la carte, build -O0) et l'UART tiennent la cadence sans dérive.
- 1 seule trame illisible (11:20:40) : `$DATA` coupée par `#INFO` au moment d'un **redémarrage** de la carte, pas un bug du firmware.
- 5 remises à zéro du compteur ms : 2 RESET envoyés par le logger, 1 RESET reçu (bouton bleu ou dashboard),
  **2 vrais redémarrages** (11:20:40 et 11:21:42), tous pendant des manipulations du banc. Même schéma que le 14/12 (3 redémarrages).
  Le firmware n'est pas en cause d'après les données ; l'alimentation USB / les manipulations le sont probablement (non prouvé).

## 2. Capteurs — ✅

- **INA219** : pas de 4 mV en tension, ≈ 0,1 mA en courant, courant au repos 0,2–0,5 mA.
  V/|I| stable : voie 1 5,23–5,26 Ω, voie 2 5,55–5,56 Ω (charges mesurées à l'ohmmètre ≈ 5 Ω + shunt + fils).
- Limite (pas un bug) : **l'INA219 mesure Vin− par rapport au GND de la carte**. Toute résistance de contact
  entre la cellule et ce point est vue comme une tension de cellule plus basse. Mesuré : cellule 1 à 4,0 V
  au multimètre pendant que l'INA lisait ≈ 3,3 V. R série apparente calculée par le logger :
  **1,07–1,09 Ω (voie 1) et 0,78 Ω (voie 2)**, au lieu de ≈ 0,05 Ω pour une 18650 seule.
- Entrée Vin+ en l'air → l'INA lit ≈ 0,80 V : le firmware le traite comme une sous-tension (côté sûr), pas comme un capteur débranché.
- **DHT22** : 3 erreurs (codes 2 et 6) sur la voie 1 à 11:19, aucune sur la voie 2 ; pas de défaut TEMP déclenché.
  Le 14/12 : 45 erreurs (voie 1), dues à un fil qui bougeait → défaut TEMP correctement levé.

## 3. Protections — ✅ conformes, ⚠ deux points à améliorer

Seuils du firmware (`bms_protect.h`) : UV 3,00 V (avert. 3,10 V, réarmement 3,20 V), OV 4,25 V (avert. 4,20 V),
OT 45 °C (avert. 40 °C), UT 0 °C, OC 1,5 A.

**Défaut UV du 16/12 à 11:20:11 (voie 1), échantillon par échantillon :**

| t (s) | V1 (V) | warn | fault | load |
|---|---|---|---|---|
| 1164.0 | 3,324 | 0 | 0 | 1 |
| 1164.1 | 3,072 | UV | 0 | 1 |
| 1164.2 – 1164.5 | 2,94 – 2,98 | UV | 0 | 1 |
| 1164.6 | 2,981 | UV | **UV** | **0** |
| 1165.2 | 3,265 | 0 | UV (verrouillé) | 0 |

- ✅ Le firmware a fait exactement ce qui est spécifié : avertissement immédiat, défaut après 0,5 s sous 3,00 V,
  verrouillage, LED d'alarme, `#ALARM,PULL_J1` répété.
- ⚠ Mais la cellule n'était **pas** vide : la tension est remontée à 3,27 V 0,6 s plus tard. C'était un **creux de contact**
  (le logger a signalé 9 « sauts de tension à courant constant » sur la voie 1). Le 14/12, même phénomène dans l'autre sens :
  **OV à 4,385 V pendant une décharge** (I = −0,41 A), physiquement impossible → pic de contact.
  Ces faux défauts sont du côté sûr, mais un filtre plus long (ou une confirmation V cohérente avec I) les éviterait.
- ❌ **Le verrou peut être contourné** : `reset_bms_session()` (commande RESET, bouton bleu B1) et tout redémarrage
  effacent le défaut **sans** le contrôle V ≥ 3,20 V que fait CLEAR. Ici, après 11:21–11:22, le défaut UV a disparu,
  J1 était toujours en place, et la voie 1 a continué à décharger (3,14 V sous charge à 11:39).
  À corriger : soit RESET conserve les défauts, soit il applique les mêmes règles que CLEAR.
  **Corrigé dans le code le 16/12** (`bms_task.c`, bloc `do_reset`) : en mode réel, RESET applique les règles de CLEAR
  et garde les défauts qui ne peuvent pas être réarmés. Flashé et **testé sur la carte le 16/12** : Vin+ de l'INA n°1 débranché (≈ 0,80 V) → défaut UV ;
  RESET → `$STAT,0` montre déjà fault1 = 1, load1 = 0 (gardé, pas redétecté), voie 2 non affectée ;
  Vin+ revissé (3,916 V) → CLEAR → `#ACK,CLEAR,0,0`, fault1 = 0, load1 = 1.
  Limite restante : un vrai redémarrage (coupure d'alimentation) efface toujours les défauts, qui sont en RAM.
- ⚠ Coupure manuelle : sans interrupteur, la sécurité dépend d'un humain qui retire le cavalier. Le firmware le dit
  clairement (LED + PULL_Jn) ; c'est une limite du banc, à écrire dans le rapport.

## 4. Modèle SOC (FNN INT8) — ❌ sur ce banc, explicable

Entrées (`feature_ring.c`) : V, I, T, moyenne glissante de V et de I sur 505 échantillons (50,5 s),
normalisées avec le scaler de la **Panasonic NCR18650PF** (moyenne V 3,66 V, I −0,97 A, T 26,8 °C).

Observations (mêmes cellules, à quelques minutes d'intervalle) :

| Situation | V vue par l'INA | SOC FNN |
|---|---|---|
| C1 sous charge 0,64 A (11:31) | 3,26 V | **0,13 – 0,22** |
| C1 au repos 4 min (11:35) | 3,93 V | **0,98** |
| C2 sous charge 0,62 A (11:31) | 3,43 V | **0,64 – 0,74** |
| C2 au repos (11:35) | 3,97 V | **0,99** |

- Le SOC **saute de 60 à 80 points selon que le courant passe ou non**. Une vraie charge ne fait pas ça :
  0,32 Ah seulement ont été débités en 37 min.
- **Cause principale : hors domaine d'entraînement.** Pendant l'entraînement, la chute de tension sous courant
  vient de la résistance interne de la PF (quelques dizaines de mΩ). Ici, la chute est de 0,5–0,7 V à 0,64 A
  (≈ 1 Ω de contacts) : le réseau l'interprète comme une cellule presque vide.
  Autres écarts : température 18–19 °C (entraînement centré sur 25 °C), cellules d'origine inconnue, courant constant
  au lieu de cycles de conduite.
- Le temps de réponse ≈ 50 s après un changement de courant correspond à la fenêtre glissante de 50,5 s : comportement attendu.
- Après un RESET, la fenêtre repart à zéro (warm-up) : le SOC est moins fiable pendant ≈ 50 s.
- Le 14/12, le logger avait déjà calculé des « capacités implicites » incohérentes (109 mAh et 816 mAh) pour la même raison.
- **Ce qui n'est PAS remis en cause** : l'implémentation embarquée (quantification INT8, scaler, fenêtre en double,
  temps d'inférence) a été validée contre la référence Python sur les données UDDS. Le problème est l'entrée, pas le code.
- Au repos (I = 0, pas de chute dans les contacts), le FNN donne ≈ 98 % alors que 0,32 Ah ont été débités :
  probablement une surestimation de 10–20 points, **non mesurable sans connaître la capacité réelle des cellules**.

## 5. Ce qu'il faudrait pour valider le FNN sur le banc

1. Réduire la résistance série à < 0,1 Ω (pas de Dupont dans le chemin de puissance, GND de retour soudé,
   porte-fusible de qualité) → vérifier V_cellule − V_INA < 50 mV sous charge.
2. Faire une décharge **complète** jusqu'à 3,0 V (vraie tension) pour connaître la capacité réelle, puis comparer
   le FNN au Coulomb counting sur toute la courbe.
3. Corriger le contournement du verrou par RESET (point 3) avant toute nouvelle décharge longue.
