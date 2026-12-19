<div align="center">

# 🔋 Smart BMS 2 cellules temps réel sous FreeRTOS

**ENIT — Bureau d'études FreeRTOS, décembre 2026**  
**Encadrant :** M. Khaled Jelassi — **Binôme :** Eya Badri, Sabrine Masmoudi  
Dépôt GitHub : https://github.com/eyabadri/Smart_BMS_FreeRTOS

<br/>

![MCU](https://img.shields.io/badge/MCU-STM32F411E--DISCO%20(84%20MHz)-03234B?style=for-the-badge&logo=stmicroelectronics&logoColor=white)
![RTOS](https://img.shields.io/badge/RTOS-FreeRTOS%20V10.3.1-009688?style=for-the-badge)
![AI](https://img.shields.io/badge/IA%20Embarquée-FNN%20INT8-FF6F00?style=for-the-badge&logo=tensorflow&logoColor=white)
![CPU](https://img.shields.io/badge/Charge%20CPU-18%25-2ea44f?style=for-the-badge)
![Latency](https://img.shields.io/badge/Latence%20Protection-71--76%20%C2%B5s-1f6feb?style=for-the-badge)
![Tests](https://img.shields.io/badge/Tests-27%2F27%20%26%2046%2F46%20PASS-success?style=for-the-badge)

<br/>

Mini-BMS de deux cellules Li-ion 18650 sur **STM32F411E-DISCO** : mesure à **10 Hz** (2 × INA219, 2 × DHT22),  
protection déterministe à défauts verrouillés, estimation du **SOC** par un réseau de neurones **INT8** embarqué,  
supervision par heartbeats et chien de garde **IWDG**, télémétrie série vers un PC.

<p>
  <a href="./Rapport%20Smart%20BMS%20FreeRTOS.pdf"><strong>📄 Rapport PDF</strong></a> •
  <a href="./Demo%20Smart%20BMS%20FreeRTOS%20v5%20(dossier%20technique).mp4"><strong>🎬 Vidéo de démonstration</strong></a> •
  <a href="./06_Documentation/ARCHITECTURE_FREERTOS.md"><strong>🏗️ Architecture FreeRTOS</strong></a> •
  <a href="./06_Documentation/EVALUATION_BANC_REEL_16-12.md"><strong>🧪 Évaluation banc réel</strong></a> •
  <a href="./05_Modele_IA_FNN/README.md"><strong>🧠 Modèle IA FNN INT8</strong></a>
</p>

</div>

---

## 🖼️ Démonstration en conditions réelles

### Tableau de bord temps réel (vue 3D des cellules + assistant Volta)

<div align="center">
  <img src="./06_Documentation/apercu_readme/demo_dashboard_vue3d.jpg" alt="Tableau de bord Smart BMS — vue 3D des deux cellules en mode capteurs réels et assistant Volta" width="92%"/>
  <br/>
  <sub><em>Capture du tableau de bord pendant la décharge réelle (données INA219 + DHT22 à 10 Hz, estimation SOC FNN INT8 vs Coulomb Counting et assistant Volta).</em></sub>
</div>

<br/>

### Enregistrement réel de la décharge (41,8 min — 25 102 trames)

<div align="center">
  <img src="./04_Resultats/banc_reel_decharge_16-12/courbes.png" alt="Courbes réelles de décharge : tension, courant, température et SOC FNN" width="92%"/>
  <br/>
  <sub><em>Essai réel du 16/12/2026 : 0 trou &gt; 150 ms, décharge cellule 1 (25,2 min à 0,638 A, 268 mAh), défaut de sous-tension réel détecté et verrouillé.</em></sub>
</div>

<br/>

### Banc réel & carte STM32 en exécution

| Banc complet au laboratoire | Vue rapprochée & multimètre | Plaque de charges (5 Ω + fusibles) | Carte STM32F411E-DISCO |
| :---: | :---: | :---: | :---: |
| <img src="./06_Documentation/photos_banc_reel/photo_banc_03.jpg" alt="Banc réel avec PC et câblage" width="230"/> | <img src="./06_Documentation/photos_banc_reel/photo_banc_01.jpg" alt="Banc réel avec multimètre" width="230"/> | <img src="./06_Documentation/photos_banc_reel/photo_plaque_dessus.jpg" alt="Plaque de charges 5 ohm et porte-fusibles" width="230"/> | <img src="./06_Documentation/apercu_readme/demo_stm32_execution.jpg" alt="STM32F411E-DISCO sous FreeRTOS" width="135"/> |

### Journaux réels : démarrage `FW=RTOS6`, télémétrie & alarme

| Démarrage du firmware (`#INFO`, `mode REAL`) | Logger de décharge (`mode REAL`, `R 5.24 Ω`) |
| :---: | :---: |
| <img src="./06_Documentation/apercu_readme/demo_boot_rtos6.jpg" alt="Démarrage FW=RTOS6" width="430"/> | <img src="./06_Documentation/apercu_readme/demo_logger_decharge_reelle.jpg" alt="Logger de décharge réelle" width="430"/> |

| Trames série réelles (`COM9`, 115 200 bauds) | Déclenchement d'alarme (`#ALARM,PULL_J1,33`) |
| :---: | :---: |
| <img src="./04_Resultats/terminal_COM9_apres_surchauffe.png" alt="Lecture réelle COM9" width="430"/> | <img src="./06_Documentation/apercu_readme/demo_alarme_defaut_reel.jpg" alt="Alarme défaut réel PULL_J1" width="430"/> |

> **Chiffres clés mesurés sur carte (`#DIAG`, 18/12) :** `18 %` de charge CPU • `71 à 76 µs` de latence acquisition → décision • `61 %` de marge de pile minimale (`T_Super`) • `0` dépassement, `0` queue pleine, `0` trame perdue • `25 102` trames enregistrées en continu sur `41,8 min` (`0` trou > 150 ms).

---

## 🧊 Jumeau 3D du banc d'essai

| Vue 3/4 du banc | Vue de dessus | Cellules 18650 | INA219 (0x40 / 0x41) |
| :---: | :---: | :---: | :---: |
| <img src="./06_Documentation/images_banc_3d/01b_vue_3-4_banc.png" alt="Vue 3/4 du banc 3D" width="220"/> | <img src="./06_Documentation/images_banc_3d/02b_vue_dessus_banc.png" alt="Vue de dessus du banc 3D" width="220"/> | <img src="./06_Documentation/images_banc_3d/10_cellules_isole.png" alt="Cellules 18650" width="200"/> | <img src="./06_Documentation/images_banc_3d/11_ina219_isole.png" alt="Modules INA219" width="200"/> |

| Charges 5 Ω | Cavaliers `J1` / `J2` | Fusibles | STM32 & FTDI |
| :---: | :---: | :---: | :---: |
| <img src="./06_Documentation/images_banc_3d/12_charges_5ohm_isole.png" alt="Charges 5 ohm" width="200"/> | <img src="./06_Documentation/images_banc_3d/13_cavaliers_J1J2_isole.png" alt="Cavaliers J1 J2" width="200"/> | <img src="./06_Documentation/images_banc_3d/14_fusibles_isole.png" alt="Fusibles" width="200"/> | <img src="./06_Documentation/images_banc_3d/15_stm32_isole.png" alt="Carte STM32" width="200"/> |

<sub>Une maquette 3D interactive est également disponible dans [`06_Documentation/banc_3d_interactif/index.html`](./06_Documentation/banc_3d_interactif/index.html).</sub>

---

## Contenu

| Élément | Contenu |
| :--- | :--- |
| [`Rapport Smart BMS FreeRTOS.pdf`](./Rapport%20Smart%20BMS%20FreeRTOS.pdf) | Rapport du projet |
| [`Demo Smart BMS FreeRTOS v5 (dossier technique).mp4`](./Demo%20Smart%20BMS%20FreeRTOS%20v5%20(dossier%20technique).mp4) | Vidéo de démonstration |
| [`01_Firmware_STM32/SOC/`](./01_Firmware_STM32/SOC/) | Projet STM32CubeIDE complet (sources, FreeRTOS V10.3.1, HAL, `SOC.ioc`) |
| [`01_Firmware_STM32/binaire/`](./01_Firmware_STM32/binaire/) | `SOC.elf` / `SOC.bin` du firmware testé sur la carte, `SOC.map`, empreintes SHA-256 |
| [`02_Outils_PC/acquisition/`](./02_Outils_PC/acquisition/) | `decharge_logger.py` (enregistrement, rapport, relais TCP), `demo_commandes.py` (envoi de commandes) |
| [`02_Outils_PC/dashboard/`](./02_Outils_PC/dashboard/) | Tableau de bord Python/Tkinter (courbes, vue 3D des cellules, assistant) et ses tests |
| [`03_Tests/`](./03_Tests/) | Banc de test PC FreeRTOS (port POSIX), tests unitaires de la protection, test SWD sur carte |
| [`04_Resultats/`](./04_Resultats/) | Décharge réelle du 16/12, mesures FreeRTOS sur la carte du 18/12, essai de la carte en simulation du 19/12, trames du banc PC |
| [`05_Modele_IA_FNN/`](./05_Modele_IA_FNN/) | Modèle FNN INT8, données de validation, scripts et journaux de validation bit-exacte |
| [`06_Documentation/`](./06_Documentation/) | Architecture FreeRTOS, évaluation du banc réel, cahier des charges, figures, photos, banc 3D, captures de démo |

---

## Architecture logicielle

```mermaid
flowchart LR
    subgraph SENS["Capteurs & Entrées"]
        INA["2 × INA219 (I2C1)<br/>0x40 / 0x41"]
        DHT["2 × DHT22<br/>PA1 / PB0"]
        ISR["ISR USART2 / B1<br/>Stream buffer"]
    end

    subgraph RTOS["STM32F411E-DISCO — FreeRTOS V10.3.1 (10 Hz)"]
        ACQ["T_Acq (Prio 4)<br/>vTaskDelayUntil 100 ms"]
        SAF["T_Safety (Prio 5)<br/>UV/OV/OC/OT/UT/FROZEN"]
        SUP["T_Super (Prio 3)<br/>500 ms • Heartbeats"]
        EST["T_Estim (Prio 2)<br/>Ring W=505 + FNN INT8"]
        TEL["T_Telem (Prio 1)<br/>Mutex UART"]
        CMD["T_Cmd (Prio 1)<br/>RESET / CLEAR / FAULT / WDGTEST"]
        WDG["IWDG<br/>Chien de garde"]
    end

    subgraph PC["Outils PC"]
        LOG["decharge_logger.py<br/>115 200 bauds"]
        IHM["ihm_bms_dashboard.py<br/>Courbes • 3D • Assistant"]
    end

    INA & DHT --> ACQ
    ACQ -- "Notification" --> SAF
    ACQ -- "Queue (10)" --> EST
    EST -- "Queue (10)" --> TEL
    SAF -- "LD3 / #ALARM" --> TEL
    ACQ & SAF & EST & TEL & CMD -. "Event group (heartbeats)" .-> SUP
    SUP --> WDG
    SUP -- "#DIAG / 5 s" --> TEL
    ISR --> CMD
    CMD -. "Event group (demandes)" .-> ACQ
    TEL -- "USART2 TX (PA2)" --> LOG --> IHM
```

| Tâche | Priorité | Réveil | Rôle |
| :--- | :---: | :--- | :--- |
| **T_Safety** | `5` | notification de `T_Acq` (au plus 200 ms) | seuils UV/OV/OC/OT/UT, capteur perdu ou figé, défauts verrouillés, LED d'alarme |
| **T_Acq** | `4` | `vTaskDelayUntil` 100 ms | seule propriétaire de l'I2C1 et des DHT22, produit l'échantillon horodaté |
| **T_Super** | `3` | 500 ms | heartbeats (event group) → rafraîchissement IWDG, ligne `#DIAG` toutes les 5 s |
| **T_Estim** | `2` | queue de 10 échantillons | fenêtre glissante W = 505 et inférence FNN INT8 par cellule |
| **T_Telem** | `1` | queue de 10 trames | `$DATA`, `$STAT`, `#INFO`, `#ACK`, `#ALARM`, `#DHT` sous mutex UART |
| **T_Cmd** | `1` | stream buffer rempli par l'ISR USART2 | `RESET`, `CLEAR`, `FAULT`, `WDGTEST`, bouton B1 |

Mécanismes : notification de tâche, 2 queues, 2 mutex (base partagée, UART), stream buffer depuis ISR, 2 event groups (demandes, heartbeats), IWDG, `configASSERT`, hooks malloc et débordement de pile, statistiques d'exécution.  
Détails et justification des priorités : [`06_Documentation/ARCHITECTURE_FREERTOS.md`](./06_Documentation/ARCHITECTURE_FREERTOS.md).

### Fichiers du firmware (`01_Firmware_STM32/SOC/Core/`)

| Couche | Fichiers |
| :--- | :--- |
| **Tâches** | `task_safety.c`, `task_acq.c`, `task_super.c`, `task_estim.c`, `task_telem.c`, `task_cmd.c` |
| **Objets FreeRTOS** | `bms_rtos.h`, `bms_rtos.c`, `rtos_hooks.c` |
| **Logique pure** *(sans HAL, testable sur PC)* | `bms_protect.c`, `bms_ring.c`, `feature_ring.c`, `fnn_int8.c` |
| **Pilotes** | `bms_hw.c`, `bms_sensors.c`, `ina219.c`, `bms_dht22.c` |
| **Validation du FNN** *(`FNN_SELFTEST = 1` dans `main.c`)* | `fnn_selftest_task.c`, `fnn_selftest_core.c` |

---

## Matériel et câblage

| Élément | Liaison |
| :--- | :--- |
| **INA219 n°1** (cellule 1, verte) / **n°2** (cellule 2, bleue) | I2C1 : `PB6` (SCL), `PB7` (SDA), adresses `0x40` / `0x41`, shunt côté haut |
| **DHT22 n°1 / n°2** | `DATA` sur `PA1` / `PB0`, alimentation 3 V, pull-up interne du STM32 |
| **Adaptateur FTDI USB-série** | `RXD` ← `PA2` (USART2 TX), `TXD` → `PA3` (USART2 RX), GND commun, `115 200` bauds 8N1 |
| **Charges** | 2 × 10 Ω 5 W en parallèle (5 Ω) par cellule, via un fusible et un cavalier `J1` / `J2` |
| **LED** | `LD4` superviseur, `LD3` alarme, `LD6` flux (5 Hz simulation, 1 Hz réel) |

> **Sécurité :** Le banc n'a aucun organe de coupure commandé (contrainte du BE : aucun transistor ajouté). En défaut, le firmware verrouille le défaut, fait clignoter `LD3` et envoie `#ALARM,PULL_Jn` : l'opérateur retire le cavalier.

<div align="center">
  <img src="./06_Documentation/figures_montage/fig2_chemin_puissance.svg" alt="Chemin de puissance voie 1" width="48%"/>
  <img src="./06_Documentation/figures_montage/fig7_cablage_capteurs.svg" alt="Câblage des capteurs" width="48%"/>
  <br/>
  <img src="./06_Documentation/figures_montage/fig5_mesures.svg" alt="Mesures" width="48%"/>
  <img src="./06_Documentation/figures_montage/fig6_sequence.svg" alt="Séquence de test" width="48%"/>
</div>

---

## Protocole série (`USART2`, 10 Hz)

```text
$DATA,<ms>,<V1>,<I1>,<T1>,<SOC1>,<V2>,<I2>,<T2>,<SOC2>
$STAT,<ms>,<mode>,<warn1>,<fault1>,<load1>,<warn2>,<fault2>,<load2>,<soct1>,<soct2>
#INFO,...,RST=<cause>,FW=RTOS6        au démarrage et après RESET
#DIAG,up,cpu,heap_free,heap_min,stk_free=Safety/Acq/Super/Estim/Telem/Cmd,ovr,qfull,fdrop,sto,lat_us,rxdrop
#ALARM,PULL_Jn,<masque>               défaut alors qu'un courant circule encore
```

- **`mode`** : `0` simulation, `1` réel.
- **Masques de défaut** : `UV 1`, `OV 2`, `OT 4`, `OC 8`, `INA 16`, `TEMP 32`, `FROZEN 64`, `UT 128`.
- **Commandes** *(terminées par Entrée)* : `RESET`, `CLEAR`, `FAULT <UV|OV|OT|UT|OC|INA|NTC|FROZEN|NONE> <1|2>`, `WDGTEST`.  
  `FAULT` et `WDGTEST` sont refusés en mode réel.
- **Seuils** : sous-tension `3,00 V` (avertissement `3,10 V`), surtension `4,25 V` (avertissement `4,20 V`), surtempérature `45 °C` (avertissement `40 °C`), sous-température `0 °C`, surintensité `1,5 A`.

---

## Compiler et flasher

1. **STM32CubeIDE 1.17** : `File → Import → Existing Projects into Workspace → 01_Firmware_STM32/SOC`.
2. **Project → Build** (configuration `Debug`). Résultat attendu : `0` erreur, `0` avertissement, `~76 Ko` de flash.
3. **Run → Debug** ou **Run**, puis appui sur **RESET** (bouton noir). Sans IDE : flasher [`01_Firmware_STM32/binaire/SOC.bin`](./01_Firmware_STM32/binaire/SOC.bin) à `0x08000000` avec STM32CubeProgrammer.

> ⚠️ **Important :** Ne pas cliquer sur *Generate Code* dans CubeMX : les repères `USER CODE` ont été retirés de `main.c` avec les commentaires.

Le binaire de [`01_Firmware_STM32/binaire/`](./01_Firmware_STM32/binaire/) est identique octet par octet à celui flashé et mesuré sur la carte le 18/12.

---

## Outils PC

```bash
pip install pyserial matplotlib
python 02_Outils_PC/acquisition/decharge_logger.py --port COM9 --serve 5001
python 02_Outils_PC/dashboard/ihm_bms_dashboard.py          # bouton « Banc USB » : 127.0.0.1:5001
python 02_Outils_PC/acquisition/demo_commandes.py diag      # ou fault, wdgtest
```

L'assistant du tableau de bord fonctionne en local ; l'accès à Gemini est facultatif (variable `GEMINI_API_KEY`).

---

## Tests

| Test | Commande | Résultat |
| :--- | :--- | :--- |
| **Protection** *(logique pure)* | `gcc -std=c99 -Wall -Wextra -I../01_Firmware_STM32/SOC/Core/Inc test_bms_protect.c ../01_Firmware_STM32/SOC/Core/Src/bms_protect.c` dans `03_Tests/` | **27/27 contrôles** |
| **Firmware complet sur PC** *(noyau du projet + port POSIX)* | `bash 03_Tests/banc_pc_freertos/run_tests.sh` (Linux ou WSL) | **46/46 contrôles**, 550 trames identiques à l'ancien firmware |
| **Défauts, commandes et chien de garde sur carte** *(simulation, 19/12)* | commandes `FAULT`, `CLEAR`, `RESET`, `WDGTEST` envoyées par la liaison série | 8 défauts sur chaque voie, redémarrage par IWDG : [`journal.log`](./04_Resultats/carte_simulation_19-12/journal.log) |
| **Protection sur carte par SWD** *(mode simulation)* | `python 03_Tests/swd_protection_test.py` | injection et `CLEAR` sans liaison série |
| **FNN** *(bit-exact, autotests T1–T5 sur carte)* | voir [`05_Modele_IA_FNN/README.md`](./05_Modele_IA_FNN/README.md) | journaux dans `05_Modele_IA_FNN/host_test/` |

---

## Résultats principaux

| Mesure | Valeur | Source |
| :--- | :---: | :--- |
| **Charge CPU** | `18 %` | `#DIAG` sur carte, 18/12 |
| **Latence acquisition → décision de protection** | `71 à 76 µs` | `#DIAG` sur carte, 18/12 |
| **Marge de pile minimale** | `61 %` (`T_Super`) | `#DIAG` sur carte, 18/12 |
| **Dépassements, queues pleines, trames perdues** | `0` | `#DIAG` sur carte, 18/12 |
| **Enregistrement réel 2 voies** | `41,8 min`, `25 102` trames à 10 Hz, `0` trou > 150 ms | [`rapport.txt`](./04_Resultats/banc_reel_decharge_16-12/rapport.txt) |
| **Décharge cellule 1** *(plus longue plage)* | `25,2 min` à `0,638 A`, `268 mAh`, charge vue `5,19 Ω` | idem |
| **Défaut de sous-tension réel** | déclenché par un creux de tension sous charge, verrouillé, alarme `PULL_J1` émise | idem et [`EVALUATION_BANC_REEL_16-12.md`](./06_Documentation/EVALUATION_BANC_REEL_16-12.md) |

---

## Limites connues

- Coupure manuelle par cavalier : aucun organe de coupure commandé sur le banc.
- Les défauts sont gardés en RAM : un redémarrage complet de la carte les efface.
- Le FNN a été entraîné sur des cellules Panasonic NCR18650PF ; sur ce banc (résistance de contact ~1 Ω), ses entrées sortent du domaine d'entraînement et le SOC estimé sous charge n'est pas fiable.
- Projet généré pour STM32F407 (`-DSTM32F407xx`) et exécuté sur une STM32F411E-DISCO : la configuration utilisée (84 MHz, USART2, I2C1, GPIO) fonctionne sur les deux, mais le fichier `.ioc` devrait être régénéré pour le F411.
- Noyau FreeRTOS V10.3.1 : la migration vers la version LTS demandée par le cahier des charges reste à faire.
