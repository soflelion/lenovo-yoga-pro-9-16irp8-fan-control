# Enquête sur les extinctions brutales — Yoga Pro 9 16IRP8 (83BY), i9-13905H

> Rapport rédigé pour le propriétaire de la machine étudiée (d'où le tutoiement), publié pour les
> autres propriétaires du modèle qui subissent des **extinctions instantanées sous charge**.
> Il combine six recherches web et l'analyse des journaux Windows d'une machine (40 coupures en
> 30 jours). Ce n'est pas un diagnostic certain pour votre machine : la démarche et les tests
> décrits permettent de le vérifier.


Rapport du 2026-12-08 : six recherches web et l'analyse des journaux Windows de la machine. **Lire d'abord la section « Analyse des journaux » et la conclusion, en fin de document** : elles départagent les hypothèses avancées dans les sections de recherche.

**En une phrase : brancher le chargeur éteint la machine environ une fois sur cinq, sur secteur comme sur batterie. Le défaut est donc dans la chaîne d'alimentation de la carte mère (connecteur de charge, contrôleur, condensateurs), et non dans le CPU, le BIOS ou les ventilateurs.**

## Machine (confirmé localement)

| Élément | Valeur |
|---|---|
| Modèle | Lenovo Yoga Pro 9 16IRP8 (« Yoga Pro 9i Gen 8 ») |
| Type machine | 83BY |
| CPU | Intel Core i9-13905H (Raptor Lake-H, CPUID Family 6 Model 186/0xBA stepping 2, 14C/20T) |
| Microcode CPU | 0x28 |
| GPU | NVIDIA GeForce RTX 4070 Laptop (pilote 32.0.16.2147) |
| BIOS | Lenovo KVCN44WW (readme 2025-03-05, dernière version existante) |
| Batterie | BYD, LiP, 75 Wh conçue / 69,2 Wh pleine charge = 92 % santé, 291 cycles |
| OS | Windows 11 Home 26300 |

## Symptôme

Extinctions **brutales et instantanées** (le PC coupe sec). ~40 en 60 jours.
- Journaux : Kernel-Power 41 avec **BugcheckCode = 0** (pas de BSOD), **PowerButtonTimestamp = 0**, **aucun minidump**, aucun event WHEA/thermique. => ce ne sont pas des plantages logiciels mais des **coupures matérielles** (le courant tombe avant que Windows journalise).
- Déclencheur selon l'utilisateur : le CPU (ou un cœur) **s'envole en température** (~100 °C) quand le **turbo** est actif. Il bride à 35 W / turbo off pour éviter les coupures.
- Un **réparateur** pense que c'est **hardware**.

## Ce qui est déjà établi (diagnostic local, cette session)

- Batterie **saine** (92 %) : pas une cellule usée. Mais 18 extinctions « batterie critique » (Event 524) en 70 j => machine souvent sur batterie, se vide.
- Un chargeur **USB-C testé ne rechargeait pas** (54→45 % branché) ; le bloc adapté charge à 45-64 W. Le Yoga Pro 9 a un bloc d'origine ~170-230 W : un USB-C PD sous-dimensionné est insuffisant sous pic CPU+GPU.
- Mode thermique actuel = **Éco** (courbe ventilateur la plus passive) => les ventilos montent tard, cohérent avec l'envolée en turbo.
- ThrottleStop 9.7.3 tourne (bridage de puissance actif). Profil « Internet ».
- Firmware DPTF cassé (`TFN1._FST` référence un symbole EC inexistant) : voie thermique ACPI native inopérante.
- Ventilateurs lisibles et fonctionnels (i9 chip EC ITE 0x5507 ; repos ~2120/2250 tr/min, charge légère ~2232/2555) ; ils ont de la marge.
- Hypothèse matérielle de travail : coupure d'urgence **THERMTRIP** (thermique) ou **protection de surintensité** (VRM / connecteur / batterie sous pic turbo), plutôt qu'un défaut logiciel.

## Recherche — BIOS

**Verdict : une MAJ BIOS n'est PAS une piste crédible pour ces extinctions.**

- **KVCN44WW (readme daté 2025-03-05) est la dernière version existante.** Les versions KVCN45WW+ renvoient 404. Rien de plus récent à installer. Même BIOS pour Yoga Pro 9 / Slim Pro 9 / Yoga Pro 16s 16IRP8.
- **Aucun changelog du modèle ne mentionne un correctif thermique, ventilateur, VRM, « shutdown » ou « unexpected power off ».** Les trois dernières versions (41WW, 42WW, 44WW) sont de **pures mises à jour de sécurité (CVE)**, et le readme de 44WW indique que l'EC (KVEC39WW) n'a pas changé. Seuls éléments vaguement proches : KVCN29WW « system performance improvement » (sans détail), KVCN37WW comportement D-status du GPU NVIDIA au passage secteur/batterie.
- **Microcode / dégradation Raptor Lake** : le seul microcode cité dans un readme est 0x4114 (KVCN35WW, juin 2023). Intel a déclaré le 20/07/2024 que **les puces mobiles 13e/14e gen ne sont pas exposées au bug de Vmin shift des puces de bureau** ; les correctifs 0x125/0x129/0x12B visent le bureau 65 W+. Ton i9-13905H (45 W, mobile) est donc hors périmètre déclaré, et aucun BIOS du modèle n'embarque un correctif anti-dégradation dédié.
- **Downgrade BIOS déconseillé** : aucune version antérieure n'a de changement thermique documenté, donc aucun gain attendu ; risque de perdre des correctifs de sécurité et de heurter le blocage anti-downgrade Lenovo.
- Indices voisins : un test Notebookcheck du Slim Pro 9i 16IRP8 (même machine, i9-13905H, PL1 85 W / PL2 123 W) mentionne un BSOD et des soucis de veille ; le CPU atteint TJmax en < 1 min => dissipateur sous-dimensionné pour ces limites de puissance.

Sources : readmes officiels download.lenovo.com/consumer/mobiles/kvcn{29,31,35,37,41,42,44}ww.txt ; notebookcheck « Intel confirms 13th/14th gen laptop chips not affected » (865474) ; notebookcheck Slim Pro 9i 16IRP8 (736688).

**Implication** : le levier n'est ni le BIOS ni un microcode. Ça pointe vers le matériel (refroidissement/alimentation) et le bridage de puissance, cohérent avec l'avis du réparateur.

## Recherche — extinctions signalées sur ce modèle

Aucun fil ne décrit **exactement** ton symptôme sur un 16IRP8 (forums Lenovo archivés/JS, Reddit partiellement accessible — l'absence n'est pas une preuve de rareté). Mais plusieurs indices convergent :

- **Cas physique le plus proche (déterminant) — 14IRP8 (83BU), MÊME i9-13905H + RTX 4070**, sur secteur : au chargement d'un jeu, « something exploded in the laptop and it shut down », redémarre 30 s après. Un expert badcaps identifie des **condensateurs tantale de la zone d'alimentation de la carte mère** : « shitty by design. When they die, they short circuit. » Lenovo a refusé la garantie car la machine redémarrait. (badcaps, 21/12/2023.)
- **Déficit d'alimentation documenté** : Notebookcheck (Slim Pro 9i 16IRP8, i9-13905H) mesure CPU 120 W / 100 °C les 40 premières secondes puis ~85 W, GPU ~100 W ; la **batterie se décharge de 100 % à 79 % en 1 h de stress malgré le secteur** ; « could have benefited from a higher capacity AC adapter ». Mentionne aussi un BSOD et des soucis de veille.
- **Réponse officielle Lenovo (Gen 9, même famille)** : face à la batterie qui se vide branchée, Lenovo répond que le Yoga Pro 9 « n'est pas conçu pour Blender/Adobe » et conseille le **230 W (FRU 02DL144)**. Pas de reconnaissance de défaut, pas de rappel, pas de correctif BIOS.
- **Autres** : batterie qui chute en jeu (16IRP8 4070, Reddit) ; Gen 9 mort après surchauffe (soudures fissurées, dissipateur partiellement fondu, carte mère remplacée 2×) ; enquêtes de cabinets d'avocats US sur des « Lenovo Yoga power defect » (pannes de charge/carte mère à 12-24 mois), sans rappel.
- **Causes qui reviennent** : (1) étage d'alimentation de la carte (VRM, **condensateurs tantale**) ; (2) adaptateur + batterie en limite ; (3) remplacement carte mère sous garantie. Aucune source n'incrimine la pâte, un pilote ou le BIOS pour ce symptôme. => cohérent avec « hardware ».

Sources : badcaps 3166274 (14IRP8 tantale) ; notebookcheck 736688 ; forums.lenovo 5315665 ; reddit 14t0ppn ; redditmedia 1ibwi7i ; scotthirschlawgroup / classlawdc (enquêtes, pas de rappel).

## Recherche — dégradation Intel Raptor Lake sur i9-13905H mobile

**Verdict : peu probable, mais pas totalement exclu.**

- **Position Intel (confirmée, juil. + sept. 2024)** : les processeurs 13e/14e gen **mobiles ne sont pas exposés** au Vmin Shift des puces de bureau. La cause racine (circuit d'horloge du cœur vieillissant sous haute tension) et les correctifs microcode **0x125/0x129/0x12B/0x12F visent le Model 0xB7 (bureau)**. Intel attribue les rares rapports mobiles à « d'autres causes logicielles ou matérielles » et renvoie vers l'OEM.
- **Ton CPU = Model 0xBA** (Raptor Lake-H), lignée microcode **distincte** : 0x4119 → 0x4128 (mai 2025) → 0x4129 → 0x6133 → 0x6136 (nov. 2026). Aucune de ces notes ne mentionne Vmin ni eTVB. Les correctifs desktop ne s'appliquent donc pas à toi.
- **Correction** : ma lecture initiale « microcode 0x28 » était un mauvais décodage du registre. La vraie révision (lignée 0x41xx/0x61xx) est à confirmer via HWiNFO ; sans incidence sur le diagnostic. Un BIOS récent embarquerait un microcode plus récent, mais aucune note Lenovo ne le détaille — et tu es déjà sur le dernier BIOS.
- **eTVB** = fonction desktop ; le i9-13905H n'a probablement pas de TVB. Les témoignages de dégradation mobile (Alderon Games) portent sur des HX (même die que le bureau), non vérifiés, et XMG/TUXEDO ne constatent pas de hausse des retours mobiles.

=> Ne pas compter sur un correctif CPU/microcode. Garder la dégradation comme hypothèse de dernier rang (test : instabilité qui empire dans le temps, WHEA/0x124, crash à faible charge — non observé ici).

Sources : community.intel.com (root cause 1633442, 0x12F 1686948) ; github intel microcode releasenote ; notebookcheck 865474 ; computerbase 2024-07.

## Recherche — coupure VRM / alimentation / batterie

**Piste matérielle la plus probable selon cet angle : le pic de puissance CPU+GPU dépasse ce que l'adaptateur + batterie peuvent fournir, sur une chaîne d'alimentation ou une batterie marginale.**

- **Adaptateur d'origine du 16IRP8 = 135 W ou 170 W (slim-tip 3 broches, PSREF), jamais 230 W.** Même le 170 W est jugé insuffisant : Notebookcheck mesure une décharge batterie sous stress malgré le secteur et **recommande ≥ 200 W**. Un fil Lenovo rapporte que Lenovo conseille d'acheter un 230 W.
- **Bilan de puissance** : CPU jusqu'à 115 W en pic + GPU 100 W > 170 W. En charge soutenue, la batterie **complète** l'adaptateur (« supplement mode » du chargeur TI : le BATFET s'ouvre, la batterie fournit le surplus). **Si la batterie ne tient pas le pic** (résistance interne élevée, protection BMS sous-tension, jauge désynchronisée) **ou si l'adaptateur est sous-dimensionné**, le bus système s'effondre et la machine **coupe sans que l'OS soit prévenu** → Kernel-Power 41 vierge. C'est exactement ta signature.
- **THERMTRIP** (coupure matérielle du CPU, ~125 °C, au-dessus du Tjmax 100 °C) coupe VCC en < 500 ms, **invisible à Windows** → aussi un KP41 vierge. Microsoft confirme : KP41 avec BugcheckCode 0 = « problème d'alimentation OU surchauffe ». Le journal seul ne tranche pas.
- **Coupure pilotée par l'EC** : le contrôleur embarqué peut couper sur un capteur invisible à l'OS (VRM/PMIC). Cas instrumenté (ROG Flow Z13) : la machine **coupe à ~85 °C avec ventilateurs en auto, mais survit avec ventilateurs à 100 %** — « EC cooling-gated power cut ». **Très proche de ta situation : mode Éco = ventilateurs passifs.**
- **Cas analogues (autres marques)** : Gigabyte (batterie à résistance interne dégradée, coupe sur batterie en jeu), Alienware m16/m17 (coupe en charge GPU), Framework 16 (bug firmware « Battery Extender » tirant 177 W sur batterie), Legion Pro 7 + RTX 4080 (étage d'alim GPU marginal, contourné par undervolt GPU).
- **Batterie BYD** : aucun défaut connu spécifique. Mais **une capacité correcte en mWh (ta batterie : 92 %) ne garantit pas une résistance interne saine** ; seule une décharge contrôlée la mesure.

**Classement des causes (jugement de l'agent)** : 1) pic de puissance > alim+batterie (chaîne marginale) ; 2) batterie résistance interne / BMS qui coupe ; 3) défaut carte mère (VRM/MLCC) ; 4) coupure thermique (THERMTRIP / failsafe EC) ; 5) connecteur DC-in ; 6) bug firmware ; 7) CPU dégradé (le plus improbable).

**Action prioritaire** : **vérifier le chargeur utilisé**. On a vu qu'un chargeur USB-C ne rechargeait pas, et un autre ne charge qu'à 45-64 W. Pour cette machine il faut le **bloc slim-tip 170 W d'origine** (un USB-C PD ≤ 100 W est très sous-dimensionné). Test discriminant : charge CPU+GPU avec PL2 ~65 W + GPU ~60 W, ventilateurs au max, d'abord avec le chargeur actuel puis avec un 170 W d'origine. Coupure qui disparaît => chaîne d'alimentation ; coupure qui persiste => carte mère ou thermique.

Sources : psref.lenovo.com 16IRP8 ; notebookcheck 737777 ; learn.microsoft.com Event 41 ; ti.com SLUSDU3 (BQ25720) ; Intel SDM (THERMTRIP) ; forum.level1techs (EC cooling-gated cut) ; dell/tomsguide/frame.work (cas analogues) ; triplescomputers (Legion 4080 VRM).

## Recherche — refroidissement / hotspot / repâtage

- **Design intrinsèquement limite, confirmé sur machine neuve.** Avec i9-13905H + RTX 4070, le CPU « plafonne souvent à 100 °C » en stress, GPU ~90 °C (Clubic, 22/09/2023). Techzine : TJ-max atteint « en moins d'une minute », throttling sous charge CPU prolongée. Gagadget (16IRP8, AIDA64) : ~95 °C puis throttling ~33 %. Plusieurs testeurs décrivent la machine comme **sous-refroidie, « silence d'abord »**. => toucher 100 °C en turbo est un comportement **connu et attendu** de ce modèle.
- **Mais l'extinction brutale n'est PAS normale** : à 100 °C le CPU doit throttler (PROCHOT), pas couper. Une coupure sèche indique un dépassement du seuil critique (THERMTRIP), un défaut de mesure, un problème d'alimentation (adaptateur/VRM/batterie sous pic CPU+GPU) ou carte mère/BIOS.
- **Refroidissement** : 2 ventilateurs, chambre à vapeur, caloducs (un partagé CPU/GPU). **Pas de metal liquide** d'origine sur ce modèle (pâte/gel type « HGF-350 » ; le metal liquide est réservé à certains Legion). Démontage documenté par le Hardware Maintenance Manual Lenovo.
- **Hotspot d'un seul cœur** (ton symptôme) : causes typiques = contact dissipateur inégal (vis), pâte mal répartie ou desséchée (« pumped-out »), radiateur encrassé. => **le repâtage + nettoyage est la 1re action physique raisonnable** (gain d'ordre 5-12 °C, non garanti sur ce modèle précis faute de retour chiffré trouvé).
- **Ventilateurs trop passifs = problème connu de la famille.** Sur le modèle voisin 16IMH9, en mode Intelligent les ventilateurs plafonnent à 20-30 % quelle que soit la charge, laissant le CPU monter jusqu'à ~105 °C ; le mode Performance corrige mais devient bruyant. **Cohérent avec notre constat : ta machine est en mode Éco (courbe la plus passive).**
- **Undervolt** : probablement verrouillé (Intel Undervolt Protection depuis la 12e gen ; BIOS Lenovo récents retirent souvent l'offset). À vérifier toi-même : ThrottleStop onglet FIVR (mention « Locked »). Si débloqué, -80 à -120 mV typiques sur Raptor Lake-H. Sinon, contournements qui marchent verrouillé : PL1/PL2 bas, turbo désactivé/limité, « Mode de boost du processeur » Windows.

Sources : clubic.com/test-produit-484891 ; techzine.eu .../112724 ; gagadget.com/.../442683 ; notebookcheck (Slim Pro 9i 16IRP8 736688, Yoga Pro 9i 737777) ; forums.lenovo.com (16IMH9 overheating 5321458) ; manualslib 3145166.

## Recherche — coupure VRM / alimentation / batterie (agent, en cours)

_(à remplir)_

## Recherche — atténuations logicielles & procédure de diagnostic

**Undervolt : à oublier.** Le i9-13905H est un « H » non-K ; Intel Undervolt Protection (12e gen+) bloque l'undervolt logiciel, et les BIOS Lenovo n'exposent pas de déblocage. À vérifier d'un coup d'œil : ThrottleStop > FIVR, mention « Locked »/« Undervolt Protection ». Les limites de puissance et le plafond turbo donnent un résultat plus déterministe.

**Brider, sans juste couper le turbo** (meilleur compromis perf/température) :
| Usage | PL1 | PL2 | Turbo Time | EPP |
|---|---|---|---|---|
| Sécurité max (ton état actuel) | 35 W | 35 W | — | 128 |
| Compromis | 45 W | 45 W | — | 80-128 |
| Charge courte | 45 W | 55 W | ~8 s | 64-96 |
Plafonner le ratio P-core (ex. 47x dans ThrottleStop) plutôt que « Disable Turbo » : un cas TPU rapporte ~70 °C moyen / 89 °C pics en jeu. Garder **BD PROCHOT coché**.

**Alternatives sans ThrottleStop** (console admin) :
```
powercfg -attributes SUB_PROCESSOR PERFBOOSTMODE -ATTRIB_HIDE
powercfg /setacvalueindex SCHEME_CURRENT SUB_PROCESSOR PERFBOOSTMODE 0
powercfg /setdcvalueindex SCHEME_CURRENT SUB_PROCESSOR PERFBOOSTMODE 0
powercfg -attributes SUB_PROCESSOR PROCTHROTTLEMAX -ATTRIB_HIDE
powercfg /setacvalueindex SCHEME_CURRENT SUB_PROCESSOR PROCTHROTTLEMAX 80
powercfg /setactive SCHEME_CURRENT
```
(`PERFBOOSTMODE 0` = turbo off ; `PROCTHROTTLEMAX 80` = plafond ~80 %.) La limite la plus basse entre ThrottleStop / Windows / Vantage / EC l'emporte.

**Procédure pour PROUVER hardware vs réglage** (clé) :
1. Décocher « redémarrage auto en cas de défaillance » (pour voir un éventuel BSOD).
2. HWiNFO64 « Sensors only », **logging CSV 1 s** : température + VID + fréquence par cœur, Package Power, drapeaux PROCHOT / Thermal Throttling / Critical Temperature / Power Limit Exceeded, GPU temp + hot spot, **tension batterie**.
3. Séquence (stopper si un cœur > 98 °C) : repos ; CPU seul 35 W ; paliers PL 45/55/65 W ; GPU seul ; CPU+GPU combiné ; **batterie vs secteur** ; puis Intel Processor Diagnostic Tool + Lenovo Hardware Scan (Vantage) / UEFI (F10).
4. **Lecture de la dernière ligne du CSV au moment de la coupure** :

| Dernière ligne CSV | Diagnostic |
|---|---|
| Un/des cœurs 98-105 °C, PROCHOT/Critical juste avant | THERMTRIP / coupure thermique EC → **refroidissement** (contact, pâte, caloduc, ventilo) |
| Température normale (< 85 °C), puissance qui bondit, **tension batterie qui chute**, pire sur batterie/charge combinée | **Chute d'alimentation** (batterie / adaptateur / connecteur / VRM) |
| Coupe à 25-35 W avec temp > 90 °C | **Refroidissement défaillant** |
| Coupe seulement > 65 W, temp proportionnelle | **Limite de conception** → brider suffit |
| WHEA 18/19, BSOD 0x124/0x101 à faible charge | CPU instable/dégradé (peu probable) |

Event 41 avec BugcheckCode 0 + PowerButtonTimestamp 0 = « problème d'alimentation » OU surchauffe selon Microsoft : le journal seul ne tranche pas, **c'est le CSV HWiNFO qui départage**.

**Hotspot d'un cœur** : HWiNFO par cœur sous charge all-core (écart > 15-20 °C, toujours le même cœur = contact/pâte → repâtage) ; CoreCycler pour détecter une instabilité mono-cœur (erreurs sans surchauffe = cœur dégradé, non réparable par repâtage). Pas de moyen fiable de désactiver un cœur précis sur ce portable.

**Sécurité en attendant** : garder PL 35 W + `PERFBOOSTMODE 0` ; alerte HWiNFO à 88-90 °C ; éviter charges CPU+GPU sur batterie (adaptateur 170 W jugé juste) ; sauvegarder (risque de corruption sur coupure sale) ; conserver CSV + Lenovo Hardware Scan pour la garantie ; un repâtage hors Lenovo peut annuler la garantie — vérifier d'abord la couverture.

Sources : learn.microsoft.com (Event 41, PERFBOOSTMODE) ; ultrabookreview/notebookcheck ThrottleStop ; HWiNFO forum ; Intel Processor Diagnostic Tool ; github sp00n/corecycler.

## Analyse des journaux Windows — la donnée décisive

Analyse des 40 coupures des 30 derniers jours, croisées avec les événements d'alimentation que Windows enregistre (Kernel-Power 105 = changement de source avec état secteur et capacité restante ; 521 = nombre de batteries détectées ; transitions de veille).

| Constat | Chiffre | Ce que ça dit |
|---|---|---|
| Coupures en plein usage | 38 / 40 | Pas un problème de veille ou de réveil (2 seulement après un réveil) |
| Coupures sur secteur / sur batterie | 33 / 7 | Ça coupe des deux côtés : la cause est en aval de la source |
| **Branchement du chargeur suivi d'une coupure < 10 s** | **10 / 45 (22 %)** | **Brancher le chargeur éteint la machine environ 1 fois sur 5** |
| Débranchement suivi d'une coupure < 10 s | 3 / 52 (6 %) | Beaucoup plus rare |
| Branchement mortel selon la batterie | < 15 % : 6/30 ; 15-58 % : 2/7 ; > 58 % : 2/8 | Même taux à tous les niveaux : ce n'est pas la batterie faible, c'est le branchement |
| Rafale de changements de source | 19 en 10 min (19/11) | Contact secteur intermittent ce jour-là (connecteur, câble ou chargeur) |
| Coupures sans aucune transition de source | 25 / 40 | Les coupures « en charge » (turbo) que tu décris |

**Pistes écartées par vérification :**
- *Batterie qui décroche en usage* : la batterie « disparaît » 63 fois en 30 jours dans les journaux, mais **toutes** à moins de 60 s d'une mise en veille, d'un réveil ou d'un démarrage. Ce sont des ré-énumérations normales, pas un défaut.
- *Coupure au réveil de veille* : 2 coupures sur 40 seulement.
- *Bridage firmware tracé avant les coupures* : cette machine ne journalise jamais ces événements, l'indice est inexploitable.

## Correction : l'arrêt du 08/12 à 16:34 a été provoqué par mon outil

Au début de la session, j'avais conclu à un arrêt « batterie critique » normal. **C'était faux.**
- À 16:34:16, Windows a reçu « batterie critique » et s'est arrêté proprement.
- Vers 16:50, machine **toujours débranchée**, la batterie affichait **60 %** (41,6 Wh). Le relevé « 0 % » pris juste après le redémarrage est un artefact (la jauge n'est pas encore lue au démarrage). Entre l'arrêt et le redémarrage, 3 minutes seulement : impossible de remonter de 2 % à 60 %.
- L'alerte critique était donc **fausse**. Elle coïncide à la seconde près (16:34:17) avec un échantillon corrompu de mon outil, qui interrogeait l'EC en continu sur les ports 0x62/0x66. Le pilote ACPI de Windows lit la batterie par ces mêmes ports, sans passer par le verrou que j'utilisais.
- **Conclusion : la collision a très probablement faussé la lecture batterie de Windows.** Rien n'a été écrit dans le matériel. L'outil a été corrigé : surveillance continue 0x62/0x66 désactivée, lecture ponctuelle limitée à 13 registres, suivi des ventilateurs par I2EC uniquement.
- **Cet arrêt ne fait pas partie des 40 coupures brutales**, toutes antérieures à mon intervention. Il ne change pas le diagnostic.

## Contexte : traitements vidéo la nuit

Tu lançais des traitements vidéo la nuit, ce qui fait tourner le CPU (et souvent le GPU) à fond pendant des heures.
- **Coupures brutales nocturnes** : 14 entre minuit et 6 h, la plupart **sur secteur**, souvent **sans aucun changement de source dans les 3 heures précédentes**. La machine coupe donc après une longue charge soutenue, alimentation stable.
- Une charge soutenue de plusieurs heures **chauffe aussi l'étage d'alimentation** (VRM, condensateurs). Les condensateurs tantale vieillissent et lâchent précisément sous chaleur et courant. Ça renforce la piste de l'étage d'alimentation, avec la chaleur comme facteur aggravant.
- **Arrêts « batterie critique » nocturnes** (28/09, 05/10, 06/10, 19/11, 20/11, 26/11…) : à chaque fois, la machine est passée sur batterie vers 100 % environ 2 h avant, puis s'est vidée (≈ 33 W en moyenne) jusqu'à l'arrêt. **Question ouverte : le chargeur était-il branché pendant ces nuits ?** Si oui, le secteur a décroché tout seul en pleine nuit, ce qui serait un défaut supplémentaire de la chaîne d'entrée (connecteur, câble ou bloc).

## Conclusion & recommandations

### Le raisonnement
1. Les coupures sont **matérielles** : Kernel-Power 41 vierge, aucun minidump, aucune erreur WHEA. Le BIOS (déjà à jour, sans correctif lié), une dégradation du CPU (mobiles hors périmètre Intel) et le logiciel sont écartés.
2. Elles surviennent **sur secteur ET sur batterie**. Ni l'adaptateur seul, ni la batterie seule ne peuvent l'expliquer. Sur secteur, un turbo CPU (~115-125 W + système) reste sous les 170 W de l'adaptateur, donc la batterie n'a même pas à débiter. **Le défaut est en aval de la source, sur la carte.**
3. **Brancher le chargeur provoque une coupure environ une fois sur cinq**, quel que soit le niveau de batterie. Un branchement crée un **transitoire électrique** (bascule du chemin d'alimentation, appel de courant). Un étage d'alimentation sain l'absorbe sans broncher.
4. Le turbo crée lui aussi un **transitoire** (pic d'appel de courant du CPU). Brider à 35 W supprime ces pics, et les coupures en charge disparaissent.
5. **Une seule cause explique tout** : la chaîne d'alimentation interne ne tient plus les transitoires. Les suspects sont le connecteur de charge (DC-in) et sa nappe, le contrôleur de charge, et les **condensateurs d'entrée et du VRM**. C'est exactement le défaut physique constaté sur le 14IRP8 jumeau (même i9-13905H + RTX 4070) : des **condensateurs tantale de l'étage d'alimentation, mauvais par conception, qui finissent en court-circuit**.
6. **Le « CPU à 100 °C » n'est pas la preuve d'une coupure thermique.** Le capteur sature à 100 °C (il mesure un écart sous le Tjmax qui ne descend pas sous zéro). Ce modèle atteint 100 °C en turbo même neuf. C'est un **symptôme de la forte charge**, qui coïncide avec le pic de courant. Une cause thermique pure **n'expliquerait pas** les coupures au branchement du chargeur. Elle reste une hypothèse secondaire possible pour une partie des coupures en charge.

**Verdict : défaut de la chaîne d'alimentation de la carte mère (entrée de charge / condensateurs / VRM), très probable. L'avis « hardware » du réparateur est confirmé, et la cible est précise.**

### Recommandations
**A. Pour le réparateur (le plus utile)**
- Lui donner ce chiffre : *brancher le chargeur coupe la machine environ une fois sur cinq, sur secteur comme sur batterie, sans BSOD.* C'est **reproductible en atelier**, contrairement au turbo.
- Lui demander d'inspecter : le **connecteur DC-in et sa nappe**, le **contrôleur de charge**, les **condensateurs (tantale) d'entrée et du VRM CPU**. Lui signaler le précédent du 14IRP8 (badcaps.net).
- Lui demander un test sur banc, alimentation stabilisée, batterie débranchée.
- Si la machine est sous garantie, **ouvrir un dossier** avec les journaux Kernel-Power 41 et ce constat. Le bridage logiciel masque le défaut, il ne le répare pas.

**B. Tests que tu peux faire (avec précaution)**
- **Autre chargeur Lenovo d'origine (170 W slim-tip)** : si les coupures au branchement persistent avec un chargeur différent, c'est la machine (connecteur ou carte). Si elles disparaissent, c'est le chargeur ou son câble.
- **Test du connecteur** : machine au repos, chargeur branché, bouger très légèrement la fiche. Si l'icône bascule secteur/batterie, le contact est intermittent.
- **Test de branchement** (preuve pour la garantie) : travaux **sauvegardés et fermés**, brancher et débrancher le chargeur une dizaine de fois au repos. Une coupure sèche reproduite est une preuve objective. Chaque coupure sale risque de corrompre des données, donc pas de document ouvert.

**C. En attendant la réparation**
- **Traitements vidéo de nuit** : les lancer avec la puissance bridée (35-45 W). Ils dureront plus longtemps mais ne couperont plus. Si ton logiciel le permet, préférer l'**encodage matériel NVENC** de la RTX 4070 à l'encodage CPU : beaucoup moins de watts pour le même travail. Machine surélevée, aérations dégagées.
- **Garder le bridage de puissance** (35-45 W, turbo plafonné) : il supprime les transitoires du turbo. En double sécurité : `powercfg … PERFBOOSTMODE 0` (secteur et batterie).
- **Brancher le chargeur machine en veille ou éteinte, jamais pendant un travail important**, et sauvegarder souvent.
- Utiliser le **bloc slim-tip 170 W d'origine** plutôt qu'un chargeur USB-C (on en a vu un qui ne chargeait même pas).
- Le refroidissement (nettoyage, repâtage, sortie du mode Éco **avec** bridage) reste utile pour le confort, mais **il ne corrigera pas** ce défaut électrique.

### Ce que le projet « ventilo » a apporté
Lecture fiable des deux ventilateurs (voie I2EC, module signé, lecture seule) et contrôle propre du mode thermique (EnergyDrv/DYTC, sans droits admin). Les ventilateurs fonctionnent et ont de la marge : **ils ne sont pas la cause des coupures.**
