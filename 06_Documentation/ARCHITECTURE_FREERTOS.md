# Firmware BMS — architecture FreeRTOS multitâche (17/12/2026)

Avant : une seule tâche `vTaskBMS` faisait tout (capteurs, protection, IA, UART, commandes).
Maintenant : **6 tâches**, chacune avec un rôle, une priorité justifiée et des mécanismes FreeRTOS réels.

## 1. Les tâches

| Tâche | Prio | Réveil | Rôle | Fichier |
|---|---|---|---|---|
| T_Safety | 5 | notification de T_Acq (max 200 ms) | seuils UV/OV/OC/OT/UT, défauts verrouillés, LED d'alarme | `task_safety.c` |
| T_Acq | 4 | `vTaskDelayUntil` 100 ms | **seule** à lire l'I2C (INA219) et les DHT22 ; produit l'échantillon | `task_acq.c` |
| T_Super | 3 | 500 ms | vérifie les heartbeats → rafraîchit l'IWDG ; `#DIAG` toutes les 5 s | `task_super.c` |
| T_Estim | 2 | queue `g_qSamples` | fenêtre W=505 + FNN INT8 | `task_estim.c` |
| T_Telem | 1 | queue `g_qFrames` | trames `$DATA`, `$STAT`, `#INFO`, `#ACK`, `#ALARM`, `#DHT` | `task_telem.c` |
| T_Cmd | 1 | stream buffer (ISR UART) | RESET, CLEAR, FAULT, WDGTEST, bouton B1, SWD | `task_cmd.c` |

Règle : plus une fonction est critique pour la sécurité, plus sa priorité est haute.
La protection n'attend jamais l'IA ni l'affichage.

## 2. Les mécanismes FreeRTOS utilisés (et pourquoi)

| Mécanisme | Entre | Pourquoi |
|---|---|---|
| Notification de tâche | T_Acq → T_Safety | le plus rapide : la protection préempte dès qu'un échantillon existe |
| Queue (10) | T_Acq → T_Estim | échantillons dans l'ordre, aucun perdu si l'IA prend du retard |
| Queue (10) | T_Estim → T_Telem | une trame par échantillon, pertes comptées (`fdrop`) |
| Mutex `g_dbMutex` | base partagée `g_db` | lecture cohérente ; héritage de priorité (pas d'inversion de priorité) |
| Mutex `g_uartMutex` | UART TX | formatage + émission atomiques (snprintf non réentrant) |
| Stream buffer | ISR USART2 → T_Cmd | octets reçus par interruption, `xStreamBufferSendFromISR` |
| Event group `g_req` | T_Cmd → T_Acq / T_Safety | demandes RESET / CLEAR (chaque tâche reste propriétaire de son état) |
| Event group `g_alive` | toutes → T_Super | heartbeats : 1 bit par tâche |
| IWDG | T_Super | tâche bloquée → plus de rafraîchissement → reset ~2 s → `RST=IWDG` |
| configASSERT, malloc hook, stack overflow hook | noyau | erreurs détectées au lieu de comportements aléatoires |
| Run-time stats (TIM2 100 kHz) | T_Super | charge CPU et marges de pile **mesurées** |

Couches : `bms_hw.c` (registres : UART, LED, IWDG, TIM2) et `bms_sensors.c` (INA219, DHT22) = drivers ;
`task_*.c` = application ; `bms_protect.c`, `bms_ring.c`, `fnn_int8.c` = logique pure (inchangée).

## 3. Protocole série : inchangé
`$DATA` et `$STAT` identiques → logger et dashboard fonctionnent sans modification.
Ajouts : `#INFO,...,RST=<cause>,FW=RTOS6` au démarrage, ligne `#DIAG` toutes les 5 s,
commande `WDGTEST` (simulation seulement).

`#DIAG,up=s,cpu=%,heap_free,heap_min,stk_free=Safety/Acq/Super/Estim/Telem/Cmd (mots libres),ovr,qfull,fdrop,sto,lat_us,rxdrop`

## 4. Vérifications sur PC
- Compilation ARM (options Debug du projet) : **0 erreur, 0 avertissement**. Flash 76 Ko, RAM 41 Ko.
- Banc de test PC `03_Tests/banc_pc_freertos/` : **noyau V10.3.1 du projet + vraies tâches**, matériel simulé. **46/46 contrôles OK** :
  flux 10 Hz sans trou, injection/CLEAR/RESET/bouton, commandes invalides, verrou UV après RESET,
  alarme PULL_J1 + LED, IWDG (tâche suspendue → plus de rafraîchissement), WDGTEST.
  Les trames émises pendant ces scénarios sont dans `04_Resultats/banc_pc_freertos/` ; le bilan 46/46 s'affiche
  dans la console à chaque exécution : `bash 03_Tests/banc_pc_freertos/run_tests.sh` (Linux ou WSL).
- **Non-régression** : ancien et nouveau firmware exécutés côte à côte → **550 trames `$DATA` et `$STAT` identiques octet par octet**.
- Tests unitaires de `bms_protect.c` (`03_Tests/test_bms_protect.c`) : **27/27 contrôles OK**.

## 5. Mesures sur la carte (18/12/2026, mode réel, 2 INA219 présents)
Ligne `#DIAG` relevée après 400 s de fonctionnement (`04_Resultats/carte_freertos_18-12/diag_carte.txt`) :

| Indicateur | Mesure | Objectif |
|---|---|---|
| Charge CPU | 18,0 à 18,5 % | < 30 % |
| Tas libre / minimum | 12 424 / 12 424 octets (stable) | jamais épuisé |
| Pile libre Safety / Acq / Super (mots) | 285 / 392 / 312 (74 / 77 / 61 %) | > 25 % |
| Pile libre Estim / Telem / Cmd (mots) | 350 / 537 / 396 (68 / 70 / 77 %) | > 25 % |
| Latence acquisition → décision de T_Safety | 71 à 76 µs | ≪ 100 ms |
| ovr / qfull / fdrop / sto / rxdrop | 0 / 0 / 0 / 0 / 0 | 0 |

Observation : avec les INA219 privés d'alimentation (défaut INA = 16 sur les deux voies), la charge CPU monte à 72 %
(tentatives I2C avec délai d'attente), mais `ovr=0` : toutes les échéances de 100 ms sont tenues.

`FAULT` et `WDGTEST` ont été envoyés alors que la carte était en mode réel : le firmware les a refusés
(`#ACK,FAULT,REJECTED_REAL_MODE`, `#ACK,WDGTEST,REJECTED_REAL_MODE`), comme prévu par sécurité.
Le 19/12, elles ont été essayées sur la carte en mode SIMULATION (INA219 non alimentés) : les 8 défauts sont détectés
sur chaque voie, et `WDGTEST` provoque `#DIAG,HB_MISSING=0x10` puis un redémarrage avec `RST=IWDG`
(`04_Resultats/carte_simulation_19-12/journal.log`).

## 6. Limites connues (à dire en soutenance)
- Pas d'organe de coupure (contrainte du BE) : la sécurité finale dépend de l'opérateur (cavalier).
- Les défauts sont en RAM : un vrai redémarrage (y compris IWDG) les efface → c'est pourquoi WDGTEST est refusé en mode réel.
- Lecture DHT22 : l'ordonnanceur est suspendu ~5 ms par lecture (protocole 1 fil) → retard max de T_Safety ~5 ms.
- Le timeout IWDG réel varie de ~1,4 à ~3,8 s (oscillateur LSI 17–47 kHz).
- Noyau en V10.3.1 : la migration vers 202604 LTS demandée par le BE reste une étape séparée.
