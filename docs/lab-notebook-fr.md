# Journal de rétro-ingénierie (français) — Yoga Pro 9 16IRP8 (83BY)

> Carnet de bord complet, tenu au fil de l'enquête, publié tel quel (seules quelques mentions
> internes ont été retirées). Il est **chronologique** : certaines conclusions des premières sections
> sont corrigées plus loin (notamment §15, corrigée par §24). Le résumé à jour, en anglais, est
> dans [REVERSE_ENGINEERING.md](REVERSE_ENGINEERING.md). Les fichiers `logs/…` cités sont des relevés
> de la machine d'origine ; les principaux sont publiés dans [data/](data/).


Document de travail, mis à jour au fil de l'enquête. Rien ici n'a encore été écrit vers le matériel.

## 1. Machine inspectée (2026-12-08)

| Élément | Valeur |
|---|---|
| Modèle / type machine | Yoga Pro 9 16IRP8 / **83BY** |
| SKU SMBIOS | `LENOVO_MT_83BY_BU_idea_FM_Yoga Pro 9 16IRP8` |
| BIOS | KVCN44WW (05/03/2025) |
| Carte mère | LNVNB161216 |
| Windows | 11 Home 10.0.26300 |

Logiciels déjà présents : ThrottleStop 9.7.3 (pilote `ThrottleStop.sys` chargé), HWiNFO64, FanControl (Rem0o, config vide : aucun ventilateur détecté), **PawnIO 2.2.0** (pilote signé, service en cours), YogaFan G8 (téléchargé, refuse le 83BY), Lenovo Vantage 5.1, Lenovo ITS (`LNBITSSvc.exe`, pilote `AcpiVpc` + méthode ACPI `DYTC` pour les modes Fn+Q).

### Arrêts brutaux
Journal Système, 60 derniers jours : **40 événements Kernel-Power 41** (redémarrage sans arrêt propre), aucun événement WHEA (17/18/47) ni Kernel-Thermal. Les coupures ne laissent donc pas de trace d'erreur matérielle côté Windows ; cohérent avec une coupure décidée par l'EC/firmware (protection) ou une perte d'alimentation, pas un BSOD.

## 2. Interfaces WMI Lenovo (root\WMI)

| Classe | Device ACPI | Méthodes |
|---|---|---|
| LENOVO_GAMEZONE_DATA | `\_SB.GZFD` (GMZN) | IsRestoreOCValue, IsSupportIGPUMode, GetIGPUModeStatus, SetIGPUModeStatus, NotifyDGPUStatus |
| LENOVO_UTILITY_DATA | `\_SB.WMIU` (LSK20) | GetIfSupportOrVersion, SetFeature |
| LENOVO_SR_DATA | `\_SB.WMIS` (LSR) | GetDataValue, StartECMonitor, StopECMonitor, GetCapability, Reserved1/2 |
| LENOVO_TCON_DATA | `\_SB.LTCS` (TCSW) | SetTconSwitch |
| (autres PNP0C14) | `\_SB.WFDE`, `\_SB.WFTE`, `\_SB.WMI4`, `\_SB.PC00.AWMI` | non mappées côté WMI |

**Absents** : LENOVO_OTHER_METHOD (utilisé par l'outil Gen 9 via `\_SB.GZFD.WMAE`, feature IDs 0x04030001/2), LENOVO_FAN_METHOD, LENOVO_FAN_TABLE_DATA. Le nom `WMAE` n'apparaît nulle part dans les tables ACPI du 83BY : la voie WMI « fan » du Gen 9 n'existe pas sur cette machine.

## 3. Tables ACPI (extraites de `HKLM\HARDWARE\ACPI`, dossier `acpi/aml/`)

Analyse par recherche de noms dans l'AML brut (décompilation complète en attente, voir `tools/decompile-acpi.ps1`).

DSDT (LENOVO CB-01, 568 Ko) :
- EC `\_SB.PC00.LPCB.H_EC` (PNP0C09, ports 0x62/0x66) ; OperationRegions `ECF2`/`ECF3` (EmbeddedControl, 0xFF octets).
- **`XCIO` SystemIO 0x68, longueur 0x10** : le DSDT utilise bien les ports 0x68/0x6C (protocole « LRAM »/mailbox de yogafan-g8 sur le 83BU).
- **`EMOR` SystemMemory 0xFE0B0000 (0x700 octets), `ERAX` 0xFE0B0300 (0xFF), `ECSM` 0xFE0B0A00 (0x80)** : RAM de l'EC mappée en mémoire physique. Lecture passive possible (aucune transaction EC), à confirmer après décompilation.
- Noms présents : `FANS`, `FA2S` (tachymètres ventilateur 1/2 chez yogafan-g8 : LRAM 0x0406 et 0x04FE), `FAN1`, `FAN2`, `DYTC` (19 occurrences), `VPCR`/`VPCW`, `GZFD`, `ECRD`/`ECWT`, `PWMR`, `RPWM`, `SPDE`, `CFAN`, `FANT`.
- Noms absents (présents sur le 83BU) : `LRAM`, `FCMO`, `CPUT`, `GPUT`, `FCST`, `MBEY`.

SSDT « DPTF » (32 Ko) : participants Intel IPF `TFN1/TFN2/TFN3` avec `_FST` (état/RPM), `_FSL` (consigne), `_FIF`, `_FPS` ; `SEN1..SEN7` ; `DYTC`. Un seul participant ventilateur (`TFN1`) est énuméré par Windows.

SSDB : `FAN0..FAN4`, `FN00..FN04`, `VFN0..VFN4`, `FNCL`, `_TMP` ; zone thermique `\_TZ.TZ00` avec points actifs `_AC0.._AC4` = 60/55/50/45/40 °C (événement Kernel-Power 125).

SSDC : `_WDG` + `WMAA`/`WQ00` + `SFAN`, `GPUT` (device WMI défini en SSDT, à identifier).

## 4. Projets existants

- **yogafan-g8 (83BU, 14IRP8)** : WinRing0, ports 0x6C (cmd) / 0x68 (data). Lecture RAM EC : `0x7E hi lo` ; tachy 0x0406 / 0x04FE (×100 RPM), CPU 0x04B0, GPU 0x04B4, FCMO 0x0420. Commandes ventilateur : `EF 61 v` / `EF 62 v` (v = 18..53), `EF 63 03` = retour auto, réponse attendue 0xAC. Refus du 83BY = simple regex SMBIOS, pas une incompatibilité détectée.
- **yoga-pro-9i-gen9-fan-control (83DN, 16IMH9)** : version actuelle via WMI LENOVO_OTHER_METHOD (absent ici) ; ancienne version via ports 0x5C0/0x5C4, mêmes commandes `EF 61/62/63`.

## 5. Pistes de pilote (sans WinRing0)

PawnIO 2.2.0 est déjà installé (pilote signé, dans le DriverStore). À évaluer : modules officiels disponibles (EC ACPI, port I/O, mémoire physique) et contraintes de signature des modules.

## 6. Synthèse recherche WMI / Vantage / DPTF (agent, 2026-12-08)

- Toutes les lectures de RPM Lenovo open source passent par `LENOVO_FAN_METHOD.Fan_GetCurrentFanSpeed`, `LENOVO_OTHER_METHOD.GetFeatureValue(0x0403000x)` ou `LENOVO_GAMEZONE_DATA` IDs 8/9. Le GZFD du 83BY n'expose que les IDs 54/63/64/65/66 : **aucune voie WMI pour les RPM**.
- LENOVO_UTILITY_DATA = « hotkey utilities » (LED micro/audio, pilote Linux `wmi-hotkey-utilities.c`), rien de thermique. LENOVO_SR_DATA = « Super Resolution » (upscaling vidéo), codes `datatype` non documentés.
- Modes thermiques Fn+Q (Intelligent / Extreme Performance / Battery Saving) : `\.\EnergyDrv` + IOCTL 0x8310213C → ACPI `VPC0.DYTC`. Mots DYTC : perf 0x0012B001, éco 0x0013B001, intelligent 0x000FB001 (désactive fn 11). Lecture du mode via `FCMO`/`SPMO` dans l'EC. Non nécessaire pour les ventilateurs, utile pour l'affichage.
- Intel DPTF `_FST` : évalué uniquement par le pilote noyau Intel (`ipf_acpi.sys`), aucune API user-mode. Sur un Yoga Pro 9 16IAH10, `TFN1._FST` renvoyait des valeurs synthétiques ; les vrais tachymètres étaient dans une région SystemMemory de l'EC (`FANS`/`FA2S`).
- Noyau Linux : pilote hwmon `yogafan` (docs.kernel.org/hwmon/yogafan.html) lit `\_SB.PC00.LPCB.EC0.FANS` / `FA2S` (8 bits × 100) par évaluation ACPI. LenovoLegionLinux : commentaire « WMAE : fan RPM 0x04030001/2 = FANS/FA2S × 100, full speed 0x04020000 → EC FNST ».
- HWiNFO : fil « No fans detected for Lenovo Yoga Pro 9 14IRP8 » (7.61) ; pas de support EC Lenovo Gen 8 connu.

Conclusion intermédiaire : la seule source de RPM documentée pour la famille Gen 8 est l'EC (champs `FANS`/`FA2S`), soit via le protocole LRAM ports 0x6C/0x68, soit — à confirmer sur la DSDT décompilée — par lecture passive de la RAM EC mappée en 0xFE0B0000.

## 7. Synthèse pilotes Linux / sergiomelas (agent, 2026-12-08)

- **Correction d'identité** : 83BU = Yoga Pro 9 **14IRP8** (14,5"), 83BY = Yoga Pro 9 **16IRP8**. Même plateforme Gen 8 Raptor Lake-H, ventilateurs différents (85 mm vs 100 mm selon la base sergiomelas) : les plages RPM du 83BU (1800–5300) ne sont pas transposables sans mesure.
- Base sergiomelas (`yogafan_v3_quirks_database.ods`) : 83BU et 83BY sont « To define », aucune DSDT auditée. Aucun projet n'a validé la lecture RPM sur 83BY.
- Pilote noyau `yogafan` : lecture par évaluation ACPI des champs `FANS`/`FA2S` (8 bits × 100 sur 82UF/83DN, 16 bits sur 83HM/83L0). Fallback générique `\_SB.PCI0.LPC0.EC0.FANS` qui ne correspond pas au namespace `PC00.LPCB` des Intel 2022+.
- Convergence de trois projets indépendants sur la même page RAM EC : fan1 = offset 0x06, fan2 = 0xFE, CPU °C = 0xB0, GPU °C = 0xB4, mode Fn+Q = 0x20 (page 0x04xx en LRAM, 0xC4xx en interne EC, région SystemMemory `ERAX` 0xFE0B0400 sur Legion 2022+). Sur le 83BY, `ERAX` est à **0xFE0B0300** et `EMOR` à 0xFE0B0000 (0x700) : offsets exacts à lire dans la DSDT décompilée.
- `ideapad-laptop` (VPC2004) : `VPCR`/`VPCW`, `fan_mode` (cmd 0x2B lecture / 0x22 écriture, valeurs 0,1,2,4) = sélecteur de mode, pas de RPM. DYTC pour les profils.
- Pilote noyau `lenovo-wmi-other` : requiert le GUID DC2A8805 (LENOVO_OTHER_METHOD), absent sur 83BY.
- Aucune config NBFC, aucun dump linuxhw, aucun fil forum avec offsets pour le 16IRP8 trouvés par cet agent.

## 8. Synthèse NBFC / forums / PSREF (agent, 2026-12-08)

- Aucune config NoteBook FanControl pour un Yoga Pro (toutes générations). La seule config « Slim 7 » (2020, registre EC 0x2F, valeurs 0..7) est sans rapport.
- **Sonde Linux réelle d'un 83BY** (linux-hardware.org, BIOS KVCN31WW) : EC standard ports 0x62/0x66, device `\_SB.PC00.LPCB.H_EC`, GPE 0x6E. Et surtout : `ACPI BIOS Error: Could not resolve symbol [\_SB.PC00.LPCB.HEC.CFSP]` puis `acpi INTC10A2:00: Get fan state failed`. **Le `_FST` du participant DPTF `TFN1` est cassé dans le firmware (référence à `HEC` au lieu de `H_EC`)** : la voie ACPI « native » `_FST` n'est pas exploitable sur le 83BY, même depuis un pilote noyau.
- PSREF : 83BU = Yoga Pro 9 14IRP8, 83BV = Slim Pro 9 14IRP8, 83BY = Yoga Pro 9 16IRP8 (toutes variantes GPU 4050/4060/4070 sous le même type machine), 83C0 = Slim Pro 9 16IRP8. « Yoga Pro 9i » = nom commercial.
- Aucun fil Reddit / forum Lenovo indexé avec des adresses EC pour le 16IRP8.

## 9. Synthèse pilotes noyau signés (agent, 2026-12-08)

- **Liste de blocage Microsoft (DriverPolicy_Enforced.xml 10.0.29545.0, appliquée par défaut avec l'intégrité mémoire)** : WinRing0 (29 règles + signataire OpenLibSys), inpoutx64 (19), RwDrv (toutes versions), WinIo (84), AsIO (50), HWiNFO < 8.98 sont **bloqués**. PawnIO : 0 occurrence. yogafan-g8 (WinRing0) ne peut donc pas fonctionner sur un Windows 11 avec Core Isolation actif, indépendamment du type machine.
- **PawnIO** : installé localement en 2.2.0, `PawnIO.sys` signé « Microsoft Windows Hardware Compatibility Publisher » (vérifié localement). Le pilote officiel ne charge que des modules signés par l'auteur (clé `k_pubkey_namazso_2023`, vérification RSA/SHA-256 dans `vm.cpp`). API : `pawnio_open` / `pawnio_load(blob)` / `pawnio_execute("ioctl_xxx", in[], out[])` via `PawnIOLib.dll`, device `\?\GLOBALROOT\Device\PawnIO` (admin requis).
- Modules officiels utiles :
  - `LpcACPIEC` : `ioctl_pio_read(port)` / `ioctl_pio_write(port, val)` limités aux ports **0x62/0x66**. Protocole EC (0x80 lecture, 0x81 écriture, IBF/OBF) à faire côté user-mode sous le mutex `\BaseNamedObjects\Access_EC`. C'est ce qu'utilise LibreHardwareMonitor ≥ 0.9.5 (`WindowsEmbeddedControllerIO.cs`).
  - `XiaomiTm2424Fan` : précédent direct d'un module qui mappe la RAM EC en **0xFE0B0300** (`io_space_map`) et lit deux RPM 16 bits, verrouillé par IDs PCI. Modèle à suivre pour un module Lenovo.
  - Aucun module officiel pour les ports 0x68/0x6C ni pour une lecture mémoire physique arbitraire (refusé par les règles de contribution). Un module `LenovoYogaEC.p` dédié (fenêtre 0xFE0B0000 + liste blanche {0x68,0x6C}, verrouillé SMBIOS) devrait être soumis sur PawnIO.Modules pour être signé ; en attendant il ne charge qu'avec l'édition « Unrestricted » (test-signing, incompatible Secure Boot).
- Aucune voie user-mode sans pilote : `IOCTL_ACPI_EVAL_METHOD` réservé aux pilotes de la pile du device ; `MSAcpi_ThermalZoneTemperature` = température seule ; `Win32_Fan.SetSpeed` « Not implemented » ; pas d'API de mapping mémoire physique.

## 10. Architecture retenue (sous réserve de la DSDT décompilée)

1. **Lecture** : si `FANS`/`FA2S` sont des champs de l'OperationRegion `EmbeddedControl` (`ECF2`/`ECF3`), lecture par PawnIO + module signé `LpcACPIEC` (commande EC 0x80 sur 0x62/0x66) → RPM sans WinRing0, dès aujourd'hui. Sinon (champs dans `EMOR`/`ERAX` mémoire-mappée), lecture passive possible mais module PawnIO dédié nécessaire.
2. **Écriture** : à décider uniquement après lecture du code ACPI qui pilote les ventilateurs (mailbox 0x68/0x6C ? champ EC ? méthode `_FSL`/`DYTC` ?). Aucune écriture tant que le mécanisme et son retour à l'automatique ne sont pas compris.

## 11. Prototype lecture seule (2026-12-08)

- `src/ventilo/` : wrapper PawnIOLib (ctypes, `pawnio_open/load/execute`), lecteur EC ACPI 0x62/0x66 via module signé `LpcACPIEC` (commande 0x80 uniquement, mutex `Global\Access_EC`), température CPU via `IntelMSR` (0x1A2/0x1B1), GPU via NVML, CLI `probe` (dump / monitor CSV / analyze par corrélation température).
- Vérifié hors admin : `PawnIOLib.dll` se charge (version API 2.0.0), `pawnio_open` renvoie 0x80070005 (accès refusé) comme attendu sans élévation. Le relevé réel doit être lancé en PowerShell élevé par l'utilisateur.
- Modules copiés depuis la release officielle 0.2.12 de PawnIO.Modules (hash du zip et des .bin dans `modules/MANIFEST.txt`).
- Identifiants locaux pour un futur module PawnIO verrouillé : LPC `PCI\VEN_8086&DEV_519F&SUBSYS_382B17AA`, SMBIOS `83BY` / `LNVNB161216` / `KVCN44WW`.
- Note : l'erreur `HEC.CFSP` vue sur un 83BY sous Linux correspond, d'après un autre développeur, à un symbole `CFSP` jamais défini (pas une faute HEC/H_EC). À vérifier dans la DSDT décompilée.
- Limite connue de cette étape : le dump 0x00..0xFF ne couvre que l'espace EC standard. Les champs `FANS`/`FA2S` peuvent être dans la zone mémoire-mappée `EMOR`/`ERAX` (0xFE0B0000), inaccessible sans module PawnIO dédié. La DSDT décompilée tranchera.

## 12. Synthèse FanControl.LenovoThinkPad et plugins FanControl Lenovo (agent, 2026-12-08)

- **stebet/FanControl.LenovoThinkPad** (X1 Extreme Gen 4) : PawnIO + module signé `LpcACPIEC` ouvert directement par `CreateFileW(\?\GLOBALROOT\Device\PawnIO)` + `DeviceIoControl` (CTL_CODE type 41394, fonctions 0x821 load / 0x841 execute ; charge utile = nom de fonction ASCII 32 octets + cellules 64 bits). Protocole EC 0x80/0x81 en user-mode, mutex `Global\Access_EC`, 5 tentatives × 100 ms. Sécurité : relecture après chaque écriture, `Set()` idempotent (la calibration FanControl spammait et faisait planter l'EC), retour auto (0x2F = 0x80) à l'init, à la fermeture, au Reset et sur toute erreur (limité à 1/5 s), aucun watchdog externe. Registres ThinkPad (0x2F/0x31/0x84/0x85) **non transposables** à un EC IdeaPad.
- **GeniusJunP/FanControl.IdeaPad5Pro16ACH6** : le plus proche d'un EC consumer Lenovo. EC ITE IT8987 lu via le **port de débogage ITE I2EC (0x4E/0x4F)** avec le module signé PawnIO `LpcIO` (`ioctl_select_slot` 1, `ioctl_pio_inb`/`ioctl_pio_outb`), mutex `Global\Access_ISABUS.HTP.Method`. Donne accès à toute la RAM interne de l'EC (id puce 0x2000/0x2001 = 0x8987, tachymètres 0x181E/0x1820, consignes 0x88E/0x88F, bit « manuel » 0x4F2 bit 3). Retour auto = effacer le bit manuel + consignes à zéro, à l'init si laissé actif, et à la fermeture.
- **Oneweys/FanControl.LenovoYoga-7** (83TF, 2025) : WMI `LENOVO_OTHER_METHOD` 0x04030001 — absent sur 83BY.
- FanControl ≥ V238 (sept. 2025) embarque PawnIO à la place de WinRing0 ; c'est pourquoi PawnIO est déjà installé ici.

### Conséquence pour le 83BY
Deuxième voie de lecture en lecture seule avec modules signés : **I2EC via `LpcIO`**, si l'EC est un ITE (à vérifier : id puce à 0x2000/0x2001 ; LenovoLegionLinux fait la même chose pour ses ECs ITE). Cette voie permettrait de lire la page RAM interne où vivent `FANS`/`FA2S` (0xC4xx sur Legion) sans module personnalisé. Elle implique d'écrire des index d'adresse sur 0x4E/0x4F (interface de débogage ITE), pas des registres EC : à présenter explicitement à l'utilisateur avant usage. Priorité : (1) DSDT décompilée, (2) dump ACPI EC 0x00..0xFF corrélé, (3) identification de la puce EC, (4) éventuel dump I2EC corrélé.

## 13. Analyse de la DSDT décompilée du 83BY (2026-12-08, autorisée explicitement)

Fichiers : `acpi/aml/*.dsl` (iasl 20260408). EC = `\_SB.PC00.LPCB.H_EC` (PNP0C09, ports 0x62/0x66, `_STA` dépend de `ECON`).

### Tachymètres : RAM EC mappée en mémoire, jamais lue par l'ACPI
```
OperationRegion (EMOR, SystemMemory, 0xFE0B0000, 0x0700)
Field (EMOR, ByteAcc, Lock, Preserve) { Offset (0x5A4), FANS, 16, FA2S, 16, FAN1, 8, FAN2, 8 }
```
→ fan 1 = mot 16 bits à **0xFE0B05A4**, fan 2 = **0xFE0B05A6**, puis deux octets `FAN1`/`FAN2` (0xFE0B05A8/05A9, probablement niveau ou duty). Même disposition (offset 0x5A4, 16 bits) que le Yoga Pro 9 16IAH10 (83L0) validé par sergiomelas. **Aucune méthode ACPI ne lit ces champs** : ils sont exposés pour un consommateur externe (outil Lenovo). Lecture = lecture passive de mémoire physique, sans transaction EC → nécessite un module PawnIO dédié (modèle `XiaomiTm2424Fan`).

Autres régions mémoire : `ERAX` 0xFE0B0300 (MSBM @0xB8, MCT0/MCT1 @0xEA), `ECSM` 0xFE0B0A00 (UCSI).

### CFSP : confirmé non défini
`\_SB.PC00.LPCB.H_EC.CFSP` n'est qu'un `External` du SSDT DPTF ; aucune définition dans les 18 tables (le libellé « HEC » du message noyau est un artefact d'affichage d'ACPICA pour `H_EC`). `TFN1._FST` renvoie donc une erreur. De même `PENV`, `PINV`, `PPSL`, `PPSH` (et `PSTP` dans le scope EC) sont non définis : **`TFN1._FSL` est également inopérant**. `ECMD` est un stub (ne transmet aucune commande). La pile Intel DPTF ne peut ni lire ni commander les ventilateurs sur ce firmware. `FND1` (GNVS) active TFN1 ; TFN2/TFN3 désactivés.

### Ports 0x68/0x6C : couple index/données, sans appelant
```
OperationRegion (XCIO, SystemIO, 0x68, 0x10) ; XCDD @0x68 (données), XCIN @0x6C (index)
XCRD(idx) = { XCIN = idx ; return XCDD }   XCWT(idx,val) = { XCIN = idx ; XCDD = val }
```
`XCRD`/`XCWT` ne sont appelés nulle part. Le protocole « LRAM 0x7E » et la mailbox `0xEF` de yogafan-g8 ne figurent pas dans l'ACPI : ce sont des commandes propres au firmware EC, découvertes empiriquement sur le 83BU. Un second couple identique existe en 0x270/0x271 (`TCRD`/`TCWT`), utilisé par `\_SB.PEPD._DSM` (écran éteint/allumé : `TCWT(0xBB,0x55)` / `TCWT(0xCC,0x55)`).

### Espace EC ACPI 0x00..0xFF (`ECF2`) : pas de champ ventilateur, mais les sondes thermiques
| Offset | Champ | Usage |
|---|---|---|
| 0x00/0x01/0x02 | VCMD/VDAT/VSTA | mailbox `VPC2004` (`VPCR`/`VPCW`, ideapad-laptop) |
| 0x4A | PL1M | limite PL1 (lue par ACPI) |
| 0x4B | DGPD | état dGPU |
| **0x4D** | **ITSC** | **mode thermique ITS** écrit par `DYTC` |
| 0x59 | CTMP | « CPU internal temp » (SEN6, `MHTT`) |
| 0x5A | TSR7 | sonde 7 (non utilisée par DPTF) |
| 0x5D | TSR8 | « GPU power » (SENP) |
| 0xB7 | TSR9 | « VRAM temp » (SEN7) |
| 0xCD | TSR5 | « SSD sensor temp » (SEN5) |
| 0xF0 / 0xF3 / 0xF6 / 0xF9 | TSR1..TSR4 | « CPU sensor temp » / « Ambient » / « Charger temp » / « GPU sensor temp » (SEN1..SEN4) |
| 0xFC | TSR6 | « GPU internal temp » (participant DGPU) |
| 0xBE..0xBF | AIPM/OSMD | divers |

### Modes thermiques : `DYTC` → octet magique dans ITSC (0x4D)
`\_SB.PC00.LPCB.H_EC.VPC0.DYTC(arg)` (commande = arg & 0x1FF) : 0 = query (version 5.0), 1 = set, 2 = get, 3 = capacités (0x89F10001), 0x1FF = reset. Pour « set », la fonction (bits 12-15) et le mode (bits 16-19) positionnent des drapeaux GNVS puis l'EC reçoit `ECWT(FANT, ITSC)` :
| Fonction | FANT → ITSC | Signification |
|---|---|---|
| défaut / Intelligent Cooling | 0xBB | mode intelligent (aussi écrit au reset : 0x00 puis 0xBB) |
| 11 (MMC) mode 2 | 0xAA | Extreme Performance |
| 11 (MMC) mode 3/4 | 0xCC | Battery Saving |
| 8 (FIBS) | 0xB9 | ? |
| 15 (FDCC) | 0xBE | ? |
| 7 (FIEP) | 0xBD | ? |
| 5 (FAPM) | 0xBC | Auto Performance |
| 6 (FAQM) | 0xBA | Auto Quiet |
L'EC acquitte en renvoyant 0xFA dans ITSC. Fonction 4 (`FSTP`, bit 4 des capacités) existe mais n'écrit pas de valeur FANT distincte dans ce firmware (la capacité 0x89F10001 n'a pas le bit 4 → pas de « full speed » DYTC). Aucune commande DYTC ne fixe une vitesse de ventilateur.

### WMI
`GZFD.WMAA` ne traite que 0x36 (PLWN), 0x3F/0x40/0x41/0x42 (iGPU mode). `AWMI` (SSDC) = WMI NVIDIA/hybride (LEDB). `SFAN`/`GPUT` du SSDC appartiennent au DSM NVIDIA GPS. Zone thermique `TZ00` : ventilateurs virtuels FAN0..FAN4 (drapeaux `CVFx`, pas de matériel).

### Conclusion ferme
- **Lecture RPM** : uniquement via la mémoire physique 0xFE0B05A4/05A6 (module PawnIO dédié à écrire et faire signer) ; aucune autre voie (WMI, ACPI, EC 0x62/0x66) n'existe dans ce firmware.
- **Températures** : EC ACPI standard (CTMP 0x59 = CPU, TSR6 0xFC = GPU, TSR1..9) lisibles dès maintenant avec `LpcACPIEC`.
- **Mode thermique** : écriture d'un octet dans ITSC (0x4D) — la seule « commande ventilateur » documentée par le firmware, et c'est un changement de profil, pas une consigne. Le retour à l'automatique est 0xBB (ou le reset DYTC).
- **Consigne de vitesse** : aucun mécanisme n'est décrit dans l'ACPI. La mailbox `0xEF` (ports 0x6C/0x68) de yogafan-g8 reste une hypothèse non formalisée pour le 83BY : **pas d'écriture** tant qu'elle n'est pas comprise (retour auto `EF 63 03` non vérifiable sans écrire).

## 14. Premier accès matériel (2026-12-08, lecture seule, session élevée via UAC)

- PawnIO + `LpcACPIEC` : chargement OK en session administrateur.
- Première tentative (`dump`/`monitor`) : `EcTimeout` systématique en attente d'OBF. Diagnostic `probe ecdiag` (trace d'état sans pause, ~96 µs par lecture de port) : **la transaction fonctionne** ; OBF apparaît 0,5 à 4 ms après l'envoi de l'index et la donnée est valide. Avec un `sleep(200 µs)` entre deux interrogations (granularité Windows ≥ 1 ms), l'octet disparaît avant d'être vu : le pilote EC de Windows (ACPI.sys, interruption sur OBF) vide le tampon de sortie. Correctif : interrogation continue sans `sleep`, 3 tentatives.
- Valeurs lues au repos : ITSC (0x4D) = **0xFA** (acquittement EC décrit dans `DYTC`, cohérent) ; TSR1 CPU sensor (0xF0) = 33 °C ; TSR6 GPU internal (0xFC) = 34 °C ; CTMP (0x59) = 0xFF (non renseigné). État EC au repos = 0x08 (bit CMD).

## 15. Extinction du 2026-12-08 ~16:34 : batterie critique, pas le probe

Enquête après que l'utilisateur a suspecté le monitoring d'avoir éteint la machine. **Ce n'est pas le cas : arrêt propre déclenché par la batterie critique.**

Chronologie (journal Système) :
| Heure | Événement | Sens |
|---|---|---|
| 16:34:16 | Kernel-Power **524** « batterie critique atteinte » | seuil critique (2 %) touché, sur batterie |
| 16:34:17 | dernier échantillon CSV (`ec_...163321.csv`, ligne 24/~120) | lecture EC pendant le début de la mise hors tension → octets 0x90 parasites |
| 16:34:24 | **1074** winlogon « se mettre hors tension » (code 0x500ff) | arrêt ordonné lancé par l'OS |
| 16:34:28 / 16:34:32 | Kernel-Power 109 + Kernel-General **13** | transition d'arrêt, OS arrêté proprement |
| 16:37:37 | Kernel-General **12**, boot type 0x0 | démarrage à froid (utilisateur rebranche + rallume) |
| 16:37:46 | Kernel-Power 105 « changement de source d'alimentation » | secteur rebranché |

Preuves que ce n'est **pas** le probe :
- **Aucun Kernel-Power 41** pour cet arrêt : le compteur reste à 40 (dernier 41 à 14:18:48, avant tout accès matériel). Un arrêt brutal aurait produit un 41 ; ici l'arrêt est propre (1074 + 13).
- Le code n'écrit **rien** : `ec.py` n'envoie que la commande de lecture 0x80 + l'index, ports 0x62/0x66 uniquement (`_outb` verrouillé). Les `0x90` (144) du dernier échantillon sont du **retour de lecture corrompu** (handshake EC cassé pendant le teardown), pas des valeurs écrites.
- Températures au moment de l'arrêt : CPU 44 °C, GPU 36 °C → aucun emballement thermique. Aucun WHEA, aucun Kernel-Thermal.

Cause racine et contexte :
- Réglages d'alimentation : niveau critique = **2 %**, action critique = *mettre en veille prolongée* (repli en arrêt), action batterie faible = *ne rien faire* à 6 %. La machine tournait sur batterie et a atteint 2 % pendant la fenêtre de 240 s.
- Event **524** s'est produit **18 fois en 70 jours** (dont plusieurs la nuit) : la machine est souvent laissée débranchée et se vide. Distinct des 40 Kernel-Power 41 (pertes d'alimentation brutales, piste séparée).
- Santé batterie : pleine charge 69,2 Wh pour ~75 Wh de conception (~92 %) : cellule pas usée, c'est l'usage débranché qui vide.

Correctif appliqué (logiciel, aucun accès matériel) : `probe monitor` lit `GetSystemPowerStatus` et **refuse de démarrer sur batterie** (run avec `-d`, ou charge ≤ 30 %) sauf `--allow-battery` ; l'état alim (AC/BAT + %) est désormais écrit dans la colonne `note` de chaque ligne CSV. Vérifié : refus à 59 % sur batterie, rc=2, avant tout chargement de PawnIO.

### Reprise : prochaine étape (sur secteur, session élevée)
La lecture RPM n'est possible que par la mémoire physique 0xFE0B05A4/05A6 (cf. §13). Le module PawnIO dédié est écrit : `pawnio-module/LenovoYogaPro9EC.p` (lecture seule : `virtual_read_word`/`byte`, verrouillé PCI 8086:519F + sous-système 17AA:382B, fenêtre 0xFE0B0000). Il n'est **pas signé** → ne se charge qu'avec l'édition PawnIO « Unrestricted » (test-signing) ou après soumission pour signature. À faire : compiler (.p → .bin), charger en session élevée **branchée au secteur**, lire `ioctl_read_fans`, corréler à la montée en charge. Aucune écriture.

## 16. Voie RPM retenue : I2EC via module signé LpcIO (2026-12-08)

Décision utilisateur : lire les tachymètres par l'interface de débogage ITE I2EC (ports 0x4E/0x4F) avec le module **signé** `LpcIO`, plutôt que (a) le module perso non signé `LenovoYogaPro9EC` (exigerait Secure Boot off + test-signing + reboot) ou (b) la soumission pour signature (délai tiers). Avantage : aucun changement de posture de sécurité. Contrepartie : plus intrusif que les lectures 0x62/0x66 (écriture d'un octet d'index sur le port de débogage). Précondition respectée : sur secteur (AC Online, charge ~30 W), session élevée requise côté utilisateur.

Modules signés ajoutés dans `modules/` depuis la release 0.2.12 déjà vérifiée (zip SHA256 confirmé) :
- `LpcIO.bin` SHA256 `B3896A1CAB0D808FCA31FE2EBCAE045D59DAC690DA87B17C858BB8DA357EB45E`
- `IsaBridgeEC.bin` SHA256 `2C5EC9D09BA42C980C917F83F528E9643CEEE386C84FFA8765C521CD1BBBA304` — **évalué puis écarté** : c'est un activateur MMIO pour Super-I/O ITE façon Gigabyte (mappe une fenêtre 0x2000, pas d'API d'adresse EC 16 bits). Conservé mais inutilisé.

Interface `LpcIO` 0.2.12 confirmée (lecture de la source du module) : `ioctl_select_slot([1])` sélectionne 0x4E/0x4F ; `ioctl_pio_inb/outb` (brut) et `ioctl_superio_inb/inw/outb` (indexé index→donnée) ; le module ne prend aucun verrou (l'appelant tient `Global\Access_ISABUS.HTP.Method`) et n'envoie pas la séquence d'unlock Super-I/O (à faire soi-même si la puce l'exige). Pas de verrou matériel au chargement. Wrapper bas niveau écrit : `src/ventilo/lpcio.py` (lecture seule côté données EC ; seules des écritures d'index/config sont émises).

En attente avant d'écrire la couche d'accès EC : séquence exacte de lecture indirecte ITE sur 0x4E/0x4F (registres d'adresse, éventuel knock d'unlock) et adresse EC-interne des tachymètres correspondant au 0xFE0B05A4 mémoire-mappé. Première lecture prévue = ID puce ITE (0x2000/0x2001, attendu 0x89xx) comme sonde sûre, puis les deux tachs, en lecture seule, abandon immédiat sur anomalie.

## 17. Protocole I2EC confirme et code de lecture RPM (2026-12-08)

Protocole recoupe sur trois sources (FanControl.IdeaPad5Pro16ACH6 `It8987Ec.cs`, LenovoLegionLinux `legion-laptop.c` `ecram_portio_read`, module `LpcIO.p`). Interface indirecte "D2" de l'EC ITE via le couple SIO 0x4E/0x4F :
- registre SIO 0x2E = pointeur D2, 0x2F = donnee D2 ; D2[0x10]=adr basse, D2[0x11]=adr haute, D2[0x12]=donnee.
- Lire un octet a l'adresse EC 16b ADDR : ecrire ADDR>>8 dans D2[0x11], ADDR&0xFF dans D2[0x10], pointer D2[0x12], `inb(0x4F)`.
- **Aucune cle d'unlock** (la machine a cle exige un 0x87 de tete, jamais emis). Lecture = ecriture du seul pointeur d'adresse + inb ; aucun octet de donnee EC n'est ecrit.
- Serialisation : tenir `Global\Access_ISABUS.HTP.Method` sur toute la sequence. 0/0xFFFF = arrete/invalide. Un read concurrent corrompu = mauvais nombre, pas d'EC perturbe.

Mapping d'adresse (verifie byte-for-byte par LenovoLegionLinux) : phys 0xFE0B0000 <-> EC-interne 0xC000 (ec = phys - 0xFE0A4000). D'ou :
| Champ | Phys | EC-interne | 
|---|---|---|
| FANS (fan1, 16b LE) | 0xFE0B05A4 | 0xC5A4/0xC5A5 |
| FA2S (fan2, 16b LE) | 0xFE0B05A6 | 0xC5A6/0xC5A7 |
| FAN1/FAN2 (octets) | 0xFE0B05A8/09 | 0xC5A8/0xC5A9 |

Confiance tres haute (bande 0xC5A0 = "fan speeds" IdeaPad dans legion-laptop.c). Repli si le regime ne suit pas : 0xC406/0xC408/0xC4FE. ID puce lu a 0x2000(haut)/0x2001(bas) — NE PAS supposer 0x8987 (c'etait l'IdeaPad AMD IT8987) ; lire et constater. Scaling RPM a trancher empiriquement : brut 16b (driver yogafan, mult 1, probable) vs x100.

Code (lecture seule, aucune methode d'ecriture EC) :
- `src/ventilo/lpcio.py` : wrapper bas niveau du module signe LpcIO (select_slot, pio/superio in/out, mutex Access_ISABUS.HTP.Method).
- `src/ventilo/i2ec.py` : `IteEc` — `chip_id()`, `read_fans()`, `read_word_le()`, `read_fallbacks()`. Sequence D2 ci-dessus, mutex tenu par appel.
- `probe fans` : sonde unique (ID puce + FANS/FA2S + niveaux + candidats, deux lectures pour voir la variation). Affiche l'etat alim.
- `tools/run-fans-admin.ps1` : lance `probe fans` en session elevee, journalise dans logs/fans_*.txt.

Verifie hors admin : syntaxe OK, mapping 0xFE0B05A4->0xC5A4 OK, `probe fans` echoue proprement a `pawnio_open` (0x80070005) faute d'elevation. **Prochaine action** : lancer `run-fans-admin.ps1` en PowerShell eleve, de preference sur secteur confirme (l'alim est repassee sur batterie 51% pendant les tests). Premier contact par cette voie = sonde minimale avant tout suivi (`fanmon` a construire apres validation de l'ID et des valeurs).

## 18. Premiere lecture RPM par I2EC reussie (2026-12-08, session elevee)

`probe fans` via le module signe LpcIO (voie I2EC 0x4E/0x4F, lecture seule) — log `logs/fans_20261208_173424.txt` :
- **ID puce ITE @0x2000/0x2001 = 0x5507** : identifiant ITE valide -> la voie I2EC parle bien a l'EC. (Confirme la famille attendue ; pas le 0x8987 de l'IdeaPad.)
- **FANS (fan1) @0xC5A4 = 2132 tr/min** (2e lecture 2134). **FA2S (fan2) @0xC5A6 = 2260 tr/min** (2e lecture 2257). Les deux valeurs fluctuent -> vrais tachymetres.
- **Echelle = RPM brut 16 bits** (x100 = 213200 absurde ; "periode" = modele IdeaPad, hors sujet). Coherent avec le pilote `yogafan` (mult 1, modeles haute perf).
- Octets niveau FAN1/FAN2 (0xC5A8/09) = 0x00/0x00 (duty non expose ici, ou 0 au repos).
- Repli 0xC406/0xC408/0xC4FE = 0/1/0 : non pertinents. Adresses 0xC5A4/0xC5A6 **validees**.

=> Lecture des deux regimes ventilateur operationnelle, en lecture seule, module signe, sans changement Secure Boot. Reste a confirmer le scaling sous charge (le regime doit monter avec la temperature) via un suivi dans le temps.

**Alimentation (a regler avant tout suivi prolonge)** : la batterie a continue de descendre pendant cette etape (54 -> 51 -> 46 %) alors que le chargeur USB-C etait branche. Le chargeur USB-C ne recharge pas (puissance PD insuffisante, ou cable/port data-only). Un suivi `fanmon` sous charge CPU consommerait encore plus : NE PAS lancer tant que l'alim ne remonte pas (bloc d'origine ~170 W, ou USB-C PD assez puissant). Sinon risque de re-extinction batterie critique (cf. §15).

## 19. Validation sous charge : le regime suit la temperature (2026-12-08)

`probe fanmon -i 2 -d 130` en session elevee, sur secteur (batterie 48->51 % pendant le run, charge OK), avec charge CPU `tools/cpuload.py` (repos puis saturation tous coeurs). Log `logs/fanmon_20261208_174202.csv` (65 echantillons).

| Phase | CPU | fan1 (0xC5A4) | fan2 (0xC5A6) |
|---|---|---|---|
| Repos / charge legere | 39-56 °C | ~2120 tr/min | ~2250 tr/min |
| Apres montee en charge | 56-58 °C | ~2232 tr/min | ~2555 tr/min |

- **Saut de palier a 17:42:59**, apres que le CPU soit reste >50 °C ~50 s : fan1 +~110 tr/min (+5 %), fan2 +~300 tr/min (+13 %). Puis le regime **reste haut alors que le CPU redescend** (41-48 °C) jusqu'a la fin : hysteresis EC classique (montee sur seuil, descente differee).
- **Echelle RPM brut 16 bits definitivement confirmee** : 2120->2232 est physique ; x100 (212000) absurde. Coherent avec le pilote `yogafan` (mult 1).
- Deux ventilateurs distincts (fan2 > fan1, monte plus). Octets 0xC5A8/09 restent 0 (pas un duty exploitable).
- La charge Python plafonne le CPU a ~58 °C -> un seul palier franchi ; une charge lourde (AVX/jeu) montrerait des paliers superieurs.

**Conclusion** : lecture des deux regimes ventilateur operationnelle, fiable, reactive a la charge, en lecture seule via module signe, sans changement Secure Boot. Objectif "lecture RPM" atteint. CLI : `probe fans` (ponctuel), `probe fanmon` (suivi, garde-batterie actif).

## 20. Diagnostic des extinctions brutales (2026-12-08)

Les 40 Kernel-Power 41 des 60 derniers jours analyses en detail (champs EventData) :
- **BugcheckCode = 0 pour les 40** : aucun BSOD. **PowerButtonTimestamp = 0 pour les 40** : aucun appui bouton.
- **Aucun minidump, pas de MEMORY.DMP, aucun event BugCheck 1001.** 
=> Ce ne sont PAS des plantages logiciels. Ce sont des **pertes d'alimentation pures** (la machine perd le courant instantanement).

Batterie (rapport powercfg) : BYD, LiP, concue 75000 mWh, pleine charge 69160 mWh = **92,2 % de sante**, **291 cycles**. **Batterie saine** -> ce n'est pas une cellule usee.

Faisceau d'indices sur l'alimentation :
- 18 extinctions "batterie critique" (Event 524) en 70 j, souvent la nuit -> machine souvent sur batterie, se vide jusqu'a l'arret.
- Aujourd'hui, un chargeur USB-C ne chargeait pas (batterie 54->45 % branche) ; un autre chargeur charge a 45-64 W.
- Yoga Pro 9 16IRP8 (RTX 40xx) : bloc d'origine ~170-230 W. Un chargeur USB-C PD (<=100-140 W) est **sous-dimensionne** : sous pic CPU+GPU, l'alim ne suit pas, d'ou coupure brutale possible.

**Hypothese principale** : alimentation externe insuffisante/defaillante (chargeur sous-dimensionne ou defaillant, cable/port USB-C, ou connecteur de charge), pas la batterie (saine) ni le logiciel (aucun crash). Pic de coupures mi-novembre (usage intensif ?).

**Recommandations** : (1) utiliser le bloc secteur d'origine 170 W+, pas un chargeur USB-C faible ; (2) verifier cable/port de charge ; (3) si les coupures persistent AVEC le bon chargeur, suspecter le connecteur de charge ou la carte -> SAV. A surveiller : un 41 qui surviendrait branche au bloc d'origine signerait un defaut materiel interne.

## Autres problemes firmware deja consignes (rappel)
- DPTF casse : `TFN1._FST` reference `CFSP` non defini -> voie ACPI/DPTF native de lecture ET de commande ventilateur inoperante (§8, §13). Bug firmware Lenovo. C'est pourquoi aucun outil standard ne voit les ventilos.
- Aucune voie WMI/ACPI pour les RPM -> contournee par I2EC (§17-19).
- `CTMP` (EC 0x59) renvoie 0xFF (temp CPU interne non renseignee la ; utiliser TSR1 0xF0).

## 21. Baseline EC au repos + objectif reel du projet (2026-12-08)

**Objectif reel clarifie par l'utilisateur** : le CPU (ou un coeur) s'envole en temperature des que le turbo n'est pas bride ; a ~100 °C le PC coupe sec. Il bride a 35 W / turbo off pour l'eviter. But : faire monter les ventilateurs plus tot/plus fort pour tenir le turbo sans envolee. Les 40 Kernel-Power 41 (Bugcheck=0, pas de dump) sont coherents avec une **coupure materielle d'urgence (THERMTRIP) ou de surintensite turbo**, pas un crash logiciel -> l'intuition "refroidissement" est fondee.

**Piege des modes Lenovo** : "Performance" monte les ventilos MAIS releve aussi la limite de puissance (plus de watts -> plus chaud) ; "Eco" bride la puissance mais calme les ventilos. Aucun mode = "ventilos a fond + puissance bridee". La cible pour cet usage = **garder le bridage puissance (ThrottleStop/35 W) ET forcer les ventilos independamment** -> ecriture EC directe d'une consigne.

**Config ThrottleStop (ThrottleStop.ini, profil actif 3 "Internet")** : PROCHOT_Offset=2 (throttle vise ~98 °C) mais PROCHOT_Activate=0 ; LockPowerLimits=0. C'est la ou se gere le bridage.

**Baseline lecture seule au repos** (`logs/baseline_20261208_175921.txt`, sur secteur) :
- ITSC 0x4D = 0xFA (ack ; mode reel a lire ailleurs, FCMO/SPMO). CPU 35 °C (TSR1 0xF0), GPU 35 °C (TSR6 0xFC).
- Tachs confirmes : 0xC5A4 `84 08`=2180 (fan1), 0xC5A6 `D6 08`=2262 (fan2). Niveaux 0xC5A8/09 = 0.
- **Candidat consigne** : 0xC4B0 = `40 50 E8 12 D1 09 D1 09 D1 09 D1 09 D1 09 D1 09` -> 0x09D1 (2513) repete 6x (table RPM cible/consigne ?).
- Zone 0xC590 contient 0x23/0x23 (= 35/35 °C, temperatures). ecscan complet 0xC400-0xC5FF archive.

Prochaine etape (lecture seule) : comparer ce scan repos a un scan **sous charge** (charge CPU legere, plafonnee ~58 °C = sans danger) pour isoler les registres qui changent avec le regime = candidats consigne/duty/seuils. Ecriture seulement apres identification fiable (+ rapport agent sur le registre de mode manuel et le retour auto).

## 22. Voie de controle du mode (EnergyDrv) + decouverte : la machine est en mode ECO (2026-12-08)

Rapport agent "voie DYTC" : la voie PROPRE pour changer le mode Fn+Q est le pilote Lenovo **AcpiVpc** via `\.\EnergyDrv`, IOCTL **0x8310213C**, METHOD_BUFFERED, 1 DWORD in (mot DYTC LE) / 1 DWORD out. Le pilote execute la vraie methode `VPC0.DYTC` -> tous les effets de bord corrects (GNVS, tables NPCF du GPU, Notify DPTF, ECWT(FANT,ITSC)+ack). Reversible, coherent avec Vantage/Fn+Q. Mots : intelligent 0x000FB001, perf 0x0012B001, eco 0x0013B001, reset 0x1FF ; lecture mode = cmd 0x7 -> (ret>>16)&0xF (2=perf,3=eco,15=intelligent). Module : `src/ventilo/energydrv.py` ; commandes `probe mode` / `probe setmode <name>` / `probe modescan`.

**Decouvertes a l'execution :**
- **`\.\EnergyDrv` est accessible SANS elevation** : `probe mode`/`setmode` marchent en session utilisateur normale (pas d'UAC). Seuls les acces EC/PawnIO (lecture RPM, scan) exigent l'admin.
- **Mode thermique actuel = ECO (0x3)**. L'Eco applique la courbe ventilateur **la plus passive** -> ventilos montent le plus tard. Cause tres probable des envolees : en turbo, les ventilos ne suivent pas. NB : l'Eco bride aussi la puissance, donc sortir de l'Eco relacherait la puissance (piege) -> a combiner avec le bridage ThrottleStop.

**Confirmations WMI/ITSC (agent)** : aucune voie WMI pour SET le mode sur 83BY (methodes SmartFan 43/44/45 absentes ; GZFD expose 54/55/63-66, dont 55=GetThermalMode en LECTURE seule). VCMD 0x22 (ideapad fan_mode) non fiable comme setter Fn+Q ici. Ecriture brute ITSC(0x4D) = change la table ventilo MAIS desynchronise GNVS/NPCF/DPTF -> experimental, a eviter sauf dernier recours (n'ecrire que BB/AA/CC, ITSC==0xFA au prealable, >=500ms, retour 0xBB).

**Comparaison EC repos->charge legere (+7 C)** : candidats table de consigne = 0xC4B4..0xC4BE (6 mots 16b qui bougent ensemble : repos 0x09D1=2513), serie montante 0xC530..0xC542, et zone temps 0xC590-92. Contraste faible (charge legere). Prochaine etape : `modescan` (comparer la table EC entre eco/intelligent/perf, au repos) pour isoler precisement la table de courbe ventilateur -> base pour un forcage "ventilos agressifs + puissance bridee".

## 23. Recherche hardware (6 agents) + analyse des journaux : cause probable = chaîne d'alimentation (2026-12-08)

Rapport complet : `RECHERCHE-hardware.md` (envoyé à l'utilisateur). Résumé :
- Recherches web : BIOS KVCN44WW = dernier, aucun correctif thermique/shutdown ; dégradation Raptor Lake = desktop uniquement (Model 0xB7), le i9-13905H (0xBA) est hors périmètre ; modèle sous-refroidi (100 °C en turbo même neuf) mais une coupure sèche n'est pas normale ; adaptateur d'origine 135/170 W jugé juste ; précédent physique sur le 14IRP8 jumeau (condensateurs tantale de l'étage d'alim qui claquent en court-circuit).
- L'utilisateur confirme : coupures aussi sur batterie.
- **Analyse des journaux (30 j, 40 coupures)** : 38 en plein usage, 33 sur secteur / 7 sur batterie. **Branchement du chargeur suivi d'une coupure < 10 s : 10/45 (22 %)** contre 3/52 au débranchement, même taux à tout niveau de batterie. Rafale de 19 changements de source en 10 min le 19/11. 25 coupures sans transition (= coupures en charge).
- Pistes écartées par vérification : « batterie qui décroche » (les 63 ValidBatteryCount=0 sont tous à ±60 s d'une veille/réveil/démarrage = ré-énumération normale) ; coupure au réveil (2/40) ; events 37 (jamais journalisés sur cette machine).
- **Conclusion** : défaut de la chaîne d'alimentation de la carte (DC-in, contrôleur de charge, condensateurs d'entrée/VRM) qui ne tient plus les transitoires (branchement et pics de turbo). Le « 100 °C » est la saturation du capteur DTS et un corrélat de la charge, pas la preuve d'un THERMTRIP ; un thermique pur n'expliquerait pas les coupures au branchement.
- Correction : la lecture « microcode 0x28 » était un mauvais décodage du registre (révision réelle dans la lignée 0x41xx/0x61xx, à lire avec HWiNFO).
- Machine laissée en mode Éco, rien modifié côté matériel pendant l'absence de l'utilisateur.

## 24. Correction : l'arret du 08/12 16:34 vient tres probablement de mon outil (collision EC)

- A 16:34:16, Event 524 « batterie critique » -> arret propre. Vers 16:50, machine debranchee, batterie a **60 %** (41,6 Wh). Arret-redemarrage en 3 min : impossible de passer de 2 % a 60 %. Le « 0 % » du 1er event 105 apres boot est un artefact de demarrage. => **fausse alerte critique**.
- Coincidence a la seconde avec l'echantillon corrompu de `probe monitor` (16:34:17). `monitor` faisait un dump complet 0x62/0x66 toutes les 2 s en interrogation active ; ACPI.sys lit la batterie (_BST) par les memes ports sans notre mutex `Access_EC`. Collision tres probable -> lecture batterie faussee -> arret. Ma conclusion du §15 (« pas le probe ») etait **fausse**.
- Correctifs : `probe monitor` refuse sans `--force-ec-race` ; `probe dump` ne lit que les 13 registres nommes (`--all` pour 256) ; `tools/run-probe-admin.ps1` utilise `fanmon` (I2EC + MSR, sans 0x62/0x66).
- Ne change pas le diagnostic des 40 Kernel-Power 41 (toutes anterieures).
- Contexte utilisateur : traitements video la nuit. 14 coupures nocturnes, surtout sur secteur, sans transition de source en 3 h = coupure apres longue charge soutenue (etage d'alim chauffe). Arrets critiques nocturnes : passage sur batterie vers 100 % ~2 h avant -> question posee : chargeur branche ces nuits-la ?

## 25. Bouton « ventilateurs » sans admin (2026-12-08)

- Aucune commande « ventilateurs à fond » n'existe sur le 83BY : chez Lenovo elle passe par WMI `LENOVO_FAN_METHOD.Fan_SetFullSpeed` ou `LENOVO_OTHER_METHOD` 0x04020000 (absents), et DYTC FSTP n'est pas dans les capacités.
- Levier retenu : `src/ventilo/boost.py` -> `on` = PERFBOOSTMODE 0 (turbo coupé, secteur + batterie) PUIS DYTC `perf` (courbe ventilateur la plus agressive) ; `off` = restaure le mode et le PERFBOOSTMODE sauvegardés (`%LOCALAPPDATA%\ventilo\boost_state.json`) ; `toggle`, `status`. **Aucun droit admin** (EnergyDrv + powercfg /setacvalueindex fonctionnent en utilisateur). Testé : eco/turbo 2 -> perf/turbo 0 -> retour eco/turbo 2, fichier d'état supprimé.
- Raccourci Bureau « Ventilateurs (Ctrl+Alt+V) » : `pythonw -m ventilo.boost toggle --notify` (popup 2,5 s).
- Limite : au repos les modes ne changent pas le régime (modescan) ; l'effet attendu est une montée plus précoce/forte sous charge. Mesure comparative préparée (`tools/fancompare.py` + `probe fanmon` élevé), pas encore faite (UAC annulé).

## 26. Pilotage des ventilateurs : registres identifies et pilote fonctionnel (2026-12-08)

Cartographie (`python -m ventilo.fanmap`, lecture seule, sous charge, 2 etats x 2 releves) + test d'ecriture (`python -m ventilo.fantest`) :
| Adresse EC | Role |
|---|---|
| 0x1808 (PWM DCR6) | duty **ventilateur 1** (FANS) |
| 0x1804 (PWM DCR2) | duty **ventilateur 2** (FA2S) |
| 0x1841 (CTR1) = 0x9F (159) | periode des voies 2 et 6 (PCSSG 0x180C=0xDC, 0x180D=0x55 -> selection 01) = **100 %** |
| 0x181E/0x181F, 0x1820/0x1821 | tach materiels F1/F2, RPM = 2 156 000 / valeur (concorde avec 0xC5A4/6) |
| 0xC5A2 / 0xC5A3 | regime cible firmware (x100 tr/min), recalcule a chaque cycle (ecriture ecrasee < 0,5 s) |
| 0xC5A1 | palier courant de la courbe ; 0xC5A0 = mode (0 perf, 3 intelligent, 6 eco) |

- Ecrire une duty agit en ~1,5 s (49 -> 109 : ventilo1 2844 -> 4889 tr/min). Le firmware la redescend ensuite d'environ 5 unites/s vers son regime cible (regulation en boucle fermee). => maintien possible en reecrivant toutes les 0,3 s ; si le pilote s'arrete, retour automatique en quelques secondes.
- **Piege** : duty > CTR1 (159) => sortie a 0 % => ventilateur a son minimum (~400-600 tr/min). Constate avec 255. Plafond dur ajoute dans `IteEc.write_byte_checked` (DUTY_MAX) + lecture de CTR au demarrage du pilote.
- La table de courbe du firmware n'est pas en RAM (0x0000-0x0FFF, 0xC400-0xC5FF) : probablement en flash, non modifiable.
- Repos firmware ~28-31 % (duty 44-49, ~2800 tr/min) ; 100 % (159) = **~6450-6550 tr/min**.

Pilote `src/ventilo/fancontrol.py` :
- `daemon` (eleve) : plancher uniquement (n'ecrit que si la valeur voulue depasse celle du firmware), temperature = max(CPU package MSR, GPU NVML), periode 0,3 s, chien de garde (forte demande + ventilo < 1500 tr/min pendant 3 s -> repasse en auto), arret par fichier `fancontrol.stop`, instance unique (mutex Global).
- Modes : auto (aucune ecriture), curve (defaut [[45,0],[50,45],[60,60],[70,75],[80,90],[85,100]] en % de CTR1), max, fixed N. Config `%LOCALAPPDATA%\ventilo\fancontrol.json`, etat `fancontrol_status.json`.
- Raccourcis Bureau : « Ventilateurs (Ctrl+Alt+V) » = `cycle` auto -> curve -> max ; « Ventilateurs - arreter le pilote » = `stop`. Le 1er passage hors auto lance le pilote via une invite UAC (ShellExecute runas) ; ensuite changement de mode sans UAC tant qu'il tourne.
- Teste : max = 6475/6553 tr/min (CPU 49 -> 44 C) ; curve ; auto ; stop -> automatique.
- `tools/install-fancontrol.ps1` (tache planifiee « privileges les plus eleves » pour supprimer l'UAC) : **non installe** — refuse par le filtre de securite du mode autonome ; a lancer par l'utilisateur s'il le souhaite.

### 26 bis. Recoupement avec le code public (agent, 2026-12-08)
- FanControl.IdeaPad5Pro16ACH6 (IT8987, 82L5) : mode manuel firmware 0x4F2 bit3 + consignes 0x88E/0x88F (RPM/100, 0..73), cible firmware 0x884/0x885 ; DCR jamais ecrit. Adresses propres a ce firmware (chez nous 0x4F2/0x88E/0x88F = 0). Apres un crash, ses ventilos restent figes ; notre pilote fait l'inverse (retour auto).
- Registres PWM ITE (chromium-EC it83xx, Zephyr) : confirment DCR0-7 0x1802-0x1809, PCSSGL/H 0x180C/D, CTR 0x1801, CTR1-3 0x1841-0x1843, duty = DCR/CTR. **Ne jamais ecrire** : TSWCTLR 0x1848 (bits DVS write-1-to-clear, pas de lecture-modification-ecriture), ZTIER 0x1823 (PCCE), PCSGR 0x180F, PCFSR 0x180B, CTRx, GPCRA 0x1610-0x1617. Notre liste blanche n'ecrit que 0x1804/0x1808 (et 0xC5A2/3 au test, inutile : retire de l'usage).
- Hypotheses de l'agent contredites par nos mesures : (1) « DCR ecrase en dizaines de ms » -> mesure : redescente ~5 unites/s ; (2) LLL egcn « 0xC5A0-0xC5AF = courbe » -> chez nous 0xC5A4/6 = tach (concordance exacte avec 0x181E/0x1820, formule 2 156 000/count valable pour F1 ET F2).
- Pour l'EC 0x5507, LenovoLegionLinux passe par WMI LENOVO_FAN_METHOD (Fan_Set_Table) — absent sur le 83BY. Aucun projet public ne pilote les ventilos du 83BY : notre pilote DCR est le seul chemin.

## 27. Petite fenetre « Ventilo » (2026-12-08)
`src/ventilo/gui.py` (tkinter, aucune dependance) : boutons Auto / Courbe renforcee / Maximum, curseur vitesse fixe 30-100 % + Appliquer, bouton Arreter le pilote, affichage 1 s des temperatures CPU/GPU et des regimes (barres 0-6600 tr/min) lus dans `fancontrol_status.json`. Meme moteur que `fancontrol` (plancher, plafond 159, chien de garde). Les fils d'arriere-plan (demarrage via UAC, arret) ne touchent pas tkinter : resultat depose puis affiche par refresh(). Raccourci Bureau « Ventilo » (Ctrl+Alt+F). Test d'affichage OK (capture), pilote arrete.
