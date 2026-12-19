# Smart BMS 2 cellules temps réel sous FreeRTOS — Dossier technique

ENIT — Bureau d'études FreeRTOS, décembre 2026
Encadrant : M. Khaled Jelassi — Binôme : Eya Badri, Sabrine Masmoudi

Mini-BMS de deux cellules Li-ion 18650 sur STM32F411E-DISCO : mesure à 10 Hz (2 × INA219, 2 × DHT22),
protection déterministe à défauts verrouillés, estimation du SOC par un réseau de neurones INT8 embarqué,
supervision par heartbeats et chien de garde IWDG, télémétrie série vers un PC.

## Contenu

| Élément | Contenu |
|---|---|
| `Rapport_Smart_BMS_FreeRTOS.pdf` | Rapport du projet |
| `Demo_Smart_BMS_FreeRTOS.mp4` | Vidéo de démonstration |
| `01_Firmware_STM32/SOC/` | Projet STM32CubeIDE complet (sources, FreeRTOS V10.3.1, HAL, `SOC.ioc`) |
| `01_Firmware_STM32/binaire/` | `SOC.elf` / `SOC.bin` du firmware testé sur la carte, `SOC.map`, empreintes SHA-256 |
| `02_Outils_PC/acquisition/` | `decharge_logger.py` (enregistrement, rapport, relais TCP), `demo_commandes.py` (envoi de commandes) |
| `02_Outils_PC/dashboard/` | Tableau de bord Python/Tkinter (courbes, vue 3D des cellules, assistant) et ses tests |
| `03_Tests/` | Banc de test PC FreeRTOS (port POSIX), tests unitaires de la protection, test SWD sur carte |
| `04_Resultats/` | Décharge réelle du 16/12, mesures FreeRTOS sur la carte du 18/12, essai de la carte en simulation du 19/12, trames du banc PC |
| `05_Modele_IA_FNN/` | Modèle FNN INT8, données de validation, scripts et journaux de validation bit-exacte |
| `06_Documentation/` | Architecture FreeRTOS, évaluation du banc réel, cahier des charges, figures, photos, banc 3D |

## Architecture logicielle

| Tâche | Priorité | Réveil | Rôle |
|---|---|---|---|
| T_Safety | 5 | notification de T_Acq (au plus 200 ms) | seuils UV/OV/OC/OT/UT, capteur perdu ou figé, défauts verrouillés, LED d'alarme |
| T_Acq | 4 | `vTaskDelayUntil` 100 ms | seule propriétaire de l'I2C1 et des DHT22, produit l'échantillon horodaté |
| T_Super | 3 | 500 ms | heartbeats (event group) → rafraîchissement IWDG, ligne `#DIAG` toutes les 5 s |
| T_Estim | 2 | queue de 10 échantillons | fenêtre glissante W = 505 et inférence FNN INT8 par cellule |
| T_Telem | 1 | queue de 10 trames | `$DATA`, `$STAT`, `#INFO`, `#ACK`, `#ALARM`, `#DHT` sous mutex UART |
| T_Cmd | 1 | stream buffer rempli par l'ISR USART2 | RESET, CLEAR, FAULT, WDGTEST, bouton B1 |

Mécanismes : notification de tâche, 2 queues, 2 mutex (base partagée, UART), stream buffer depuis ISR,
2 event groups (demandes, heartbeats), IWDG, `configASSERT`, hooks malloc et débordement de pile, statistiques d'exécution.
Détails et justification des priorités : `06_Documentation/ARCHITECTURE_FREERTOS.md`.

Fichiers du firmware (`01_Firmware_STM32/SOC/Core/`) :

| Couche | Fichiers |
|---|---|
| Tâches | `task_safety.c`, `task_acq.c`, `task_super.c`, `task_estim.c`, `task_telem.c`, `task_cmd.c` |
| Objets FreeRTOS | `bms_rtos.h`, `bms_rtos.c`, `rtos_hooks.c` |
| Logique pure (sans HAL, testable sur PC) | `bms_protect.c`, `bms_ring.c`, `feature_ring.c`, `fnn_int8.c` |
| Pilotes | `bms_hw.c`, `bms_sensors.c`, `ina219.c`, `bms_dht22.c` |
| Validation du FNN (option `FNN_SELFTEST = 1` dans `main.c`) | `fnn_selftest_task.c`, `fnn_selftest_core.c` |

## Matériel et câblage

| Élément | Liaison |
|---|---|
| INA219 n°1 (cellule 1, verte) / n°2 (cellule 2, bleue) | I2C1 : PB6 (SCL), PB7 (SDA), adresses 0x40 / 0x41, shunt côté haut |
| DHT22 n°1 / n°2 | DATA sur PA1 / PB0, alimentation 3 V, pull-up interne du STM32 |
| Adaptateur FTDI USB-série | RXD ← PA2 (USART2 TX), TXD → PA3 (USART2 RX), GND commun, 115 200 bauds 8N1 |
| Charges | 2 × 10 Ω 5 W en parallèle (5 Ω) par cellule, via un fusible et un cavalier J1 / J2 |
| LED | LD4 superviseur, LD3 alarme, LD6 flux (5 Hz simulation, 1 Hz réel) |

Le banc n'a aucun organe de coupure commandé (contrainte du BE : aucun transistor ajouté).
En défaut, le firmware verrouille le défaut, fait clignoter LD3 et envoie `#ALARM,PULL_Jn` : l'opérateur retire le cavalier.

## Protocole série (USART2, 10 Hz)

```
$DATA,<ms>,<V1>,<I1>,<T1>,<SOC1>,<V2>,<I2>,<T2>,<SOC2>
$STAT,<ms>,<mode>,<warn1>,<fault1>,<load1>,<warn2>,<fault2>,<load2>,<soct1>,<soct2>
#INFO,...,RST=<cause>,FW=RTOS6        au démarrage et après RESET
#DIAG,up,cpu,heap_free,heap_min,stk_free=Safety/Acq/Super/Estim/Telem/Cmd,ovr,qfull,fdrop,sto,lat_us,rxdrop
#ALARM,PULL_Jn,<masque>               défaut alors qu'un courant circule encore
```

`mode` : 0 simulation, 1 réel. Masques de défaut : UV 1, OV 2, OT 4, OC 8, INA 16, TEMP 32, FROZEN 64, UT 128.
Commandes (terminées par Entrée) : `RESET`, `CLEAR`, `FAULT <UV|OV|OT|UT|OC|INA|NTC|FROZEN|NONE> <1|2>`, `WDGTEST`.
`FAULT` et `WDGTEST` sont refusés en mode réel.

Seuils : sous-tension 3,00 V (avertissement 3,10 V), surtension 4,25 V (avertissement 4,20 V),
surtempérature 45 °C (avertissement 40 °C), sous-température 0 °C, surintensité 1,5 A.

## Compiler et flasher

1. STM32CubeIDE 1.17 : File → Import → Existing Projects into Workspace → `01_Firmware_STM32/SOC`.
2. Project → Build (configuration Debug). Résultat attendu : 0 erreur, 0 avertissement, ~76 Ko de flash.
3. Run → Debug ou Run, puis appui sur RESET (bouton noir). Sans IDE : flasher `01_Firmware_STM32/binaire/SOC.bin` à 0x08000000 avec STM32CubeProgrammer.

Ne pas cliquer sur *Generate Code* dans CubeMX : les repères `USER CODE` ont été retirés de `main.c` avec les commentaires.

Le binaire de `01_Firmware_STM32/binaire/` est identique octet par octet à celui flashé et mesuré sur la carte le 18/12.

## Outils PC

```
pip install pyserial matplotlib
python 02_Outils_PC/acquisition/decharge_logger.py --port COM9 --serve 5001
python 02_Outils_PC/dashboard/ihm_bms_dashboard.py          (bouton « Banc USB » : 127.0.0.1:5001)
python 02_Outils_PC/acquisition/demo_commandes.py diag      (ou fault, wdgtest)
```

L'assistant du tableau de bord fonctionne en local ; l'accès à Gemini est facultatif (variable `GEMINI_API_KEY`).

## Tests

| Test | Commande | Résultat |
|---|---|---|
| Protection (logique pure) | `gcc -std=c99 -Wall -Wextra -I../01_Firmware_STM32/SOC/Core/Inc test_bms_protect.c ../01_Firmware_STM32/SOC/Core/Src/bms_protect.c` dans `03_Tests/` | 27/27 contrôles |
| Firmware complet sur PC (noyau du projet + port POSIX) | `bash 03_Tests/banc_pc_freertos/run_tests.sh` (Linux ou WSL) | 46/46 contrôles, 550 trames identiques à l'ancien firmware |
| Défauts, commandes et chien de garde sur carte (mode simulation, 19/12) | commandes `FAULT`, `CLEAR`, `RESET`, `WDGTEST` envoyées par la liaison série | 8 défauts sur chaque voie, redémarrage par IWDG : `04_Resultats/carte_simulation_19-12/journal.log` |
| Protection sur carte par SWD (mode simulation) | `python 03_Tests/swd_protection_test.py` | injection et CLEAR sans liaison série |
| FNN (bit-exact, autotests T1–T5 sur carte) | voir `05_Modele_IA_FNN/README.md` | journaux dans `05_Modele_IA_FNN/host_test/` |

## Résultats principaux

| Mesure | Valeur | Source |
|---|---|---|
| Charge CPU | 18 % | `#DIAG` sur carte, 18/12 |
| Latence acquisition → décision de protection | 71 à 76 µs | `#DIAG` sur carte, 18/12 |
| Marge de pile minimale | 61 % (T_Super) | `#DIAG` sur carte, 18/12 |
| Dépassements, queues pleines, trames perdues | 0 | `#DIAG` sur carte, 18/12 |
| Enregistrement réel 2 voies | 41,8 min, 25 102 trames à 10 Hz, 0 trou > 150 ms | `04_Resultats/banc_reel_decharge_16-12/rapport.txt` |
| Décharge cellule 1 (plus longue plage) | 25,2 min à 0,638 A, 268 mAh, charge vue 5,19 Ω | idem |
| Défaut de sous-tension réel | déclenché par un creux de tension sous charge, verrouillé, alarme `PULL_J1` émise | idem et `06_Documentation/EVALUATION_BANC_REEL_16-12.md` |

## Limites connues

- Coupure manuelle par cavalier : aucun organe de coupure commandé sur le banc.
- Les défauts sont gardés en RAM : un redémarrage complet de la carte les efface.
- Le FNN a été entraîné sur des cellules Panasonic NCR18650PF ; sur ce banc (résistance de contact ~1 Ω),
  ses entrées sortent du domaine d'entraînement et le SOC estimé sous charge n'est pas fiable.
- Projet généré pour STM32F407 (`-DSTM32F407xx`) et exécuté sur une STM32F411E-DISCO : la configuration utilisée
  (84 MHz, USART2, I2C1, GPIO) fonctionne sur les deux, mais le fichier `.ioc` devrait être régénéré pour le F411.
- Noyau FreeRTOS V10.3.1 : la migration vers la version LTS demandée par le cahier des charges reste à faire.
