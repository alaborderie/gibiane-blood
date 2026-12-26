# Architecture de `gibiane-blood`

> État au 2026-12-24. Ce document décrit le code réellement présent dans ce dépôt.
> `gibiane-blood` est un interpréteur indépendant de Gibiane écrit en Blood
> (`anomalyco/blood`, version épinglée 0.0.22 dans `toolchain/blood-pin.json`).
> Il ne contient aucun code Cast3M et n'appelle jamais Cast3M.
>
> **Aucune compatibilité avec Cast3M n'est prouvée à ce jour.** L'oracle Cast3M
> est **BLOQUÉ** : aucun Cast3M installé, aucun manifeste vérifié
> (`oracle/ORACLE_STATUS.md`). Les seules preuves disponibles comparent
> `gibiane-blood` à des solutions analytiques closes.

## 1. Vue d'ensemble

Le paquet Blood est déclaré par `package.blood` :

- nom `gibiane`, version `0.1.0` ;
- point d'entrée `app.main` ;
- outil de compilation `toolchain: "0.0.22"`.

La compilation produit un binaire natif unique :

```sh
./scripts/install_blood.sh
blood build -o build/gibiane-blood
build/gibiane-blood --version    # gibiane-blood 0.1.0
```

Le flux d'exécution d'un script `.dgibi` est linéaire :

```text
octets du fichier
  -> app.decode (UTF-8, repli Windows-1252)
  -> syntax.parse : lexer.tokenize puis parser récursif
  -> run.Machine.run : évaluation instruction par instruction
  -> sortie standard (MESS, CHAI, LIST...) ou fault.Fault
```

Le contrat de sortie est dans `src/main.blood` :

- code 0 : le script se termine normalement ;
- code 1 : erreur Gibiane, avec une ligne
  `***** ERREUR [NATURE] fichier:ligne : message` sur la sortie standard ;
- code 2 : mauvais usage (pas exactement un argument) ou fichier illisible ;
- `--version` imprime `gibiane-blood 0.1.0` et sort 0.

## 2. Modules source (`src/`, 60 fichiers Blood)

### 2.1 Chaîne de lecture et syntaxe

| Fichier | Rôle vérifié |
|---|---|
| `src/lexer.blood` | Découpage en jetons. Commentaire `*` en colonne 1, chaînes entre apostrophes, exposants `E` et `D`, opérateurs infixes (`Infix`), opérateurs entre guillemets (`quoted_infix`). L'espace insécable est un blanc ; les lettres et signes de U+00A1 à U+07FF peuvent entrer dans un nom. `COMM` est sauté ici jusqu'à son `;`, quels que soient ses caractères. La liste de jetons se termine toujours par `Semi` ou `Bad`. |
| `src/ast.blood` | Arbre syntaxique : `Expr` (`Int`, `Real`, `Text`, `Name`, `Index` pour `T . clé`, `Binary`, `Negate`, `Dotted` pour un point sans indice, `Sequence`), `Target` (`Variable`, `Typed` pour `NAME*TYPE`, `Entry`), `Param` (`NAME*TYPE` obligatoire ou `NAME/TYPE` optionnel), `Stmt` (`Assign`, `Run`, `If`, `Repeat`, `Quit`, `Iterate`, `Bind` pour `ARGU`, `Yield` pour `RESPRO`, `Define` pour `DEBPROC`, `End`), `Line`, `Procedure`, `Program`. |
| `src/parser.blood` | Analyseur descendant récursif. Gibiane n'a pas de priorité d'opérateur : les opérateurs infixes lient les deux opérandes voisins, de gauche à droite, et peuvent aussi précéder leurs deux opérandes (`> A B`). Les mots-clés intégrés (opérateurs, directives, contrôle) sont reconnus sur leurs quatre premiers caractères lorsque le parseur ou la table d'opérateurs le fait ; les noms de variables et d'objets définis par l'utilisateur sont conservés en entier et distingués (`ABCDONE` et `ABCDTWO` restent deux noms différents). Gère `SI/SINON/FINSI`, `REPETER/FIN`, `QUITTER`, `ITERER`, `DEBPROC/FINPROC` et `FIN`. |
| `src/operator.blood` | Table des opérateurs intégrés (`Operator`) et reconnaissance par les quatre premiers caractères. Sépare les directives sans résultat (`OPTI`, `DENS`, `TITR`, `MESS`, `LIST`, `ERRE`, `TEMP`/`SAUT`, `TRAC`/`DESS`), les opérateurs de données, les fonctions mathématiques, la géométrie et la mécanique. `Machine.apply` aiguille chaque opérateur et refuse les arguments non lus. |

### 2.2 Valeurs, erreurs et état d'exécution

| Fichier | Rôle vérifié |
|---|---|
| `src/value.blood` | Objets Gibiane (`Value`) : `ENTIER`, `FLOTTANT`, `MOT`, `LOGIQUE`, `POINT`, `MAILLAGE`, listes (`LISTREEL`, `LISTENTI`, `LISTMOTS`), `TABLE`, `MMODEL`, `MCHAML`, `CHPOINT`, `RIGIDITE`. `Key` indexe les tables. `Args` lit les arguments par type attendu, dans l'ordre où ils se présentent, et `Args.done` refuse les arguments restants. |
| `src/fault.blood` | Erreurs métier (`Syntax`, `UnknownOperator`, `Type`, `Value`, `DivByZero`, `Singular`, `Unsupported`, `Limit`, `Io`, `User`) avec numéro de ligne, libellé français et rendu `***** ERREUR [LIBELLE] fichier:ligne : message`. |
| `src/machine.blood` | État de l'interpréteur : géométrie, `Settings` (`dim`, `plane`, `shape` issu d'`OPTI ELEM`, `density`), pile de cadres de variables, tables partagées, procédures, titre. Variables initiales `PI`, `VRAI`, `FAUX`. Exécute les blocs, les procédures (portée locale, accès aux variables appelantes, `ARGU`, `RESPRO`, récursion bornée par `MAX_CALLS = 200`), `REPETER` avec compteur `&B`, `QUITTER` (bloc cherché à l'exécution dans `Frame.loops` et `Frame.name`), `ITERER`. `Machine.chain` enchaîne `DROI`, `CERC`, `CER3` et `TRAN` ; `Machine.prolong` translate le troisième côté d'une surface. `environment`, vide par défaut, est tout ce que lit `VENV`. |
| `src/infix.blood` | Opérateurs infixes par types : arithmétique entière et réelle, comparaisons, logique, refus des résultats non finis. |
| `src/ops_data.blood` | Directives et opérateurs de données : `OPTI`, `MESS`, erreurs, listes (`PROG`, `LECT`, `MOTS`), tables (`TABLE`, `EXTR`, `EXCO`, `DIME`, `TYPE`, `EXIS`, `INDE`), chaînes (`CHAI` avec `FORMAT`), `VALE`, `MOT`, `VENV`, fonctions mathématiques en degrés, `MAXI`/`MINI`/`SOMM`, extraction de champs. |
| `src/format.blood` | Formatage numérique style Fortran. Sans format explicite, un réel est imprimé avec 15 chiffres significatifs (`format.real`). Gère `CHAI 'FORMAT' '(E23.15)'`, `(1PE12.5)`, `(F8.3)`, `(I6)`, justification et débordement en étoiles. |

### 2.3 Géométrie et noyau éléments finis

| Fichier | Rôle vérifié |
|---|---|
| `src/mesh.blood` | Points, vecteurs, maillages et opérations géométriques. Formes : `POI1`, `SEG2`, `TRI3`, `QUA4`, `TET4`, `PRI6`, `CUB8`, leurs versions quadratiques, et les complètes de `CHAN 'QUAF'` (`TRI7`, `QUA9`, `TE15`, `PR21`, `CU27`). `Shape.roles` dit entre quels sommets se tient chaque nœud ; `Shape.layout` ne liste que sommets et milieux. `Mesh` contient des `Part` (forme et connectivité) ; `Geometry` conserve coordonnées, densités et alias de fusion (`ELIM`) sans réécrire les objets existants. |
| `src/exact.blood` | Sommes, produits et quotients de réels sans arrondi (`Exact`), pour les réactions énormes qui se compensent. Un décimal court du script y est le nombre écrit (`Exact.meant`), pas le réel voisin. Un réel du script (`Number`) garde la borne de son erreur, nulle pour un décimal écrit. Une liste (`Reals`) ne réserve la place des erreurs que si une valeur en a une. |
| `src/fields.blood` | Domaine éléments finis : 9 inconnues (`UR`, `UX`, `UY`, `UZ`, `RX`, `RY`, `RZ`, `T`, `RT`) et efforts associés (`FR`, `FX`, `FY`, `FZ`, `MX`, `MY`, `MZ`, `Q`, `MT`), numérotés dans cet ordre par `SAUV`, plans `Stress`/`Strain`/`Axis`, lois `Bar`/`Beam`/`Timoshenko`/`Shell`/`Dkt`/`Coq3`/`Coq2`/`Solid`/`Thermal`/`Convection`, `Model`, `ElementField` (`MCHAML`), `NodalField` (`CHPOINT`), `Stiffness` avec blocs et contraintes imposées (`DEPI`). Multiplicateurs `LX` et valeurs imposées `FLX`. |
| `src/element.blood` | Noyau élémentaire : chaque loi fournit en des points de calcul les matrices déformation `b` et contrainte `s = D b` ; rigidité, déformations et contraintes en découlent. Propriétés reconnues par `MATE`/`CARA` : `YOUN`, `NU`, `RHO`, `ALPH`, `K`, `C`, `SECT`, `INRY`, `INRZ`, `TORS`, `VECT`, `TREF`, `TALP`, `H`, `TRAC`, `SECY`, `SECZ`, `EPAI`, et les constantes orthotropes `YG1` à `G13`. `SECY`, `SECZ`, `EPAI` ou une constante orthotrope donnée au mauvais modèle est refusée. En `MODE AXIS`, chaque intégrale porte sur le tour complet. |
| `src/species.blood` | Inconnues nommées par `MODE 'DIFFUSION' 'INCO'` : le nom et celui du flux tiennent dans un entier (base 37), donc aucune inconnue n'en recouvre une autre. Contrôle des noms, registre de la session (un flux par nom), natures de `CHAR`, rotation `RT` et espèce homonyme d'un ancien fichier départagées par les éléments du problème (`Stiffness.meant`) et par l'inconnue que porte chaque composante (`NodalPart.unknown`, non sauvée), et marche en temps de chaque inconnue scalaire, seule, par `history.conduct`. |
| `src/lineage.blood` | Origine du doute d'une coordonnée (`Origin`) : part signée de chaque inconnue, combinée par les rotations, déplacements et moyennes, pour que deux lectures distinguent ce qu'elles partagent. |
| `src/fold.blood`, `src/reference.blood` | Preuve qu'un élément ne se replie pas (coefficients de Bernstein du jacobien, découpage récursif borné) et places de référence gardées par leurs distances aux côtés. |
| `src/pointwise.blood` | Opérateurs infixes sur les champs et les listes, valeur par valeur : nombre et CHPOINT, produit de deux CHPOINT par la composante `SCAL` ou par trois listes de noms, puissances, LISTREEL et LISTENTI. |
| `src/ops_elem.blood` | `ELEM`, `MANU` (dont `'CHML'` et `'RIGI'`), `COUL` et `TASS`. |
| `src/ops_geom.blood` | `CER3`, `COUT`, `BARY` et `PAVE` : lecture des arguments et messages. |
| `src/weave.blood` | Couture de deux lignes, étoilement d'un maillage vers un point, pavage d'une boîte par ses six faces, barycentres. Un point nouveau est une somme exacte à poids entiers, arrondie une fois. |
| `src/noise.blood` | `BRUI` : générateur reproductible dont chaque terme se calcule seul, lois `GAUS`, `UNIF`, `EXPO` et `POIS`. |
| `src/palette.blood` | Palette de `COUL`, couleur de chaque élément d'un maillage de plusieurs couleurs. |
| `src/walk.blood` | Éléments appuyés sur ceux d'un autre maillage, segment d'une ligne entre deux points. |
| `src/int_comp.blood` | `INT_COMP` : CHPOINT lu aux nœuds d'un autre maillage par les fonctions de forme des éléments qui les contiennent, sans extrapolation. |
| `src/ops_fem.blood` | Opérateurs de géométrie, modèle, rigidité, chargement et restitution : maillage (`DROI`, `DALL`, `TRAN`, `PLUS`, `MOIN`, `ELIM`, `POIN`, `COOR`, `CHAN`), mécanique (`MODE`, `MATE`, `CARA`, `RIGI`, `COND`, `BLOQ`, `DEPI`, `FORC`, `MOME`, `RESO`, `REAC`, `SIGM`, `EPSI`, `GRAD`). Limite de `5_000_000` éléments par ligne. |
| `src/orthotropy.blood` | Élasticité à trois plans de symétrie : souplesse dans les axes matériels, inversée puis tournée vers les axes du maillage. Refuse les constantes dont l'énergie ne serait pas positive. Pour les coques : contraintes planes `Sheet` (et cisaillement transverse de `COQ4`) tournées dans le repère de chaque élément, loi `Strip` de `COQ2`, projection de `DIRECTION` élément par élément, et contrôles communs à `MATE` et `REST`. |
| `src/shell.blood` | Coque plane `COQ4` : membrane bilinéaire, flexion épaisse, cisaillement transverse interpolé depuis le milieu des côtés (MITC4), rotation normale liée à celle de la membrane par une raideur de `1.0e-6`. Coques minces `DKT` et `COQ3` (triangle, membrane constante, flexion de Kirchhoff discrète) et `COQ2` (segment, déflexion cubique, plan ou révolution), avec `EXCE`, `DIM3`, masse et `PRES 'COQU'`. Longueurs divisées par une puissance de deux (`Frame.scale`) avant tout produit. |
| `src/contact.blood` | Relations (`RELA`) et blocages unilatéraux (`MAXI`, `MINI`), un multiplicateur par relation distincte. Les inconnues imposées passent d'abord dans les bornes ; deux relations ne fusionnent que si l'une est multiple de l'autre sur les inconnues libres, et chaque relation d'origine est vérifiée après résolution. La partie commune des relations tenues est éliminée avant la résolution ; déplacements et multiplicateurs gardent deux fois les chiffres d'un réel, et les écarts sont calculés sur les relations d'origine. L'état des butées se cherche par changements groupés, puis par la méthode duale de Goldfarb et Idnani. Une structure tenue par ses seules butées passe d'abord par un appui élastique de plus en plus souple, absent du calcul final. L'effet de chaque nombre incertain (charge, valeur imposée, borne ou coefficient de relation : `Doubts`) est majoré un par un, en valeur absolue, ou par l'énergie quand elles sont trop nombreuses (`Contact.unsure`) ; `tell` applique la même règle à `PASAPAS`, et `src/origins.blood` rejoue seul chaque nombre flou (valeur nodale, ordonnée ou abscisse d'`EVOL`) quand un pas thermique serait refusé pour ce que les précédents laissent : un nombre flou seul est suivi tel qu'il s'affiche, des nombres qui s'annulent sont refusés. |
| `src/solve.blood` | Équilibre linéaire `K u = f` sous valeurs imposées (`equilibrium`), tolérance d'accord `1.0e-10` entre deux impositions d'une même inconnue, réactions de support (`reactions`, `K u + LX = f`). Toute solution passe par `contact.lean`, avec ou sans relations. Déplacements et multiplicateurs ne sont pas arrondis (`NodalPart.fine`) et portent dans toutes les opérations sur les CHPOINT leur incertitude et le plus petit nombre du script qui agit sur eux (`Fine.least`) ; une composante que l'incertitude masque est refusée. Une réaction de blocage est jugée à côté de la force entière de son point (`Contact.whole`), car ses composantes dépendent des axes. |
| `src/algebra.blood` | Solveur direct creux à l'intérieur d'une bande : mise à l'échelle symétrique, ordre inverse de Cuthill-McKee, factorisation LU avec pivot partiel, gardée (`Factors`) pour les corrections successives. Mesure l'erreur sur un problème de même matrice à réponse connue : avertissement au-delà de `DOUBTFUL = 1.0e-6`, refus au-delà de `UNUSABLE = 1.0e-2`. |
| `src/assembly.blood` | Choix du solveur (`Solver`) : la bande, sauf au-delà d'environ une seconde ou de 200 Mo, sans relation ni butée ; lignes compressées d'une matrice symétrique, avec la place de chaque ligne. Une matrice non définie positive revient à la bande, ou est refusée au-delà de 8 Go ; une matrice que les fronts ne résoudraient qu'avec un avertissement aussi, tant que la bande reste abordable. |
| `src/sparse.blood` | Factorisation `L D L^T` multifrontale des grands systèmes symétriques définis positifs. Le signe des pivots est celui de toutes les valeurs propres (Sylvester) ; la diagonale de l'inverse (Takahashi), relevée d'une borne sur les arrondis de l'inverse et sur ceux de la factorisation, majore l'erreur sans aucun vecteur d'essai. Chaque solution est corrigée sur la vraie matrice, puis son résidu est recalculé sur les réels rendus ; seul le brouillon que l'appelant corrige lui-même y échappe. Ce qu'aucun réel ne représente est refusé. `Contact.balanced` refuse un résidu relatif au-delà de `RESIDUAL = 1.0e-10`, calculé avec deux fois les chiffres d'un réel. |
| `src/dissection.blood` | Ordre d'élimination de `Fronts` : la structure est coupée en deux par une couche de points, puis chaque moitié de même (dissection emboîtée géométrique). Donne l'arbre des fronts. |
| `src/dense.blood` | Noyaux denses d'un front : élimination par blocs et inverse partielle, partagés entre les tâches par colonnes fixes, donc même résultat quel que soit leur nombre. |

### 2.4 Fichiers, sélection, topologie et dessin

Ces modules lisent et rendent les mêmes `Number`, `Reals` et `NodalPart` que le
calcul : `ET`, `EXTR 'VALE'`, `EXCO` et `LIRE` gardent l'erreur des nombres.

| Fichier | Rôle vérifié |
|---|---|
| `src/datafile.blood`, `src/ops_read.blood` | `LIRE 'CSV'`, uniquement sous `--data-dir`. Un décimal lu compte comme un décimal écrit dans le script. |
| `src/outfile.blood`, `src/ops_write.blood` | `SORT 'VTK'`, `SORT 'CSV'` et `SORT 'NAS'`, uniquement sous `--out-dir`. |
| `src/persist.blood` | `SAUV` et `REST`, au format texte `GIBIANE-BLOOD-SAUV-V1`, sous `--out-dir` et `--data-dir`. Une rigidité n'est pas gardée : on la recalcule après `REST`. |
| `src/measure.blood` | Signe exact d'une aire ou d'un volume, pour refuser les éléments plats (balayages, `SORT 'NAS'`). `Facing` compare aussi, à l'arrondi des points près, les plans de deux éléments voisins. |
| `src/mean.blood` | Moyenne pondérée de coordonnées, exacte puis arrondie une seule fois : le même réel au dernier bit quel que soit l'ordre des nœuds, sans dépassement ni disparition en chemin. Sert aux milieux et aux centres de `CHAN 'QUAD'` et `'QUAF'`, à leur doute et à l'origine de ce doute. |
| `src/enclosed.blood` | `MESU` d'une ligne fermée (`'SURF'`), d'une surface fermée (`'VOLU'`) et `'DENS'` : intégrales sur le bord, en entiers exacts et arrondies une seule fois, avec leur erreur. Refuse ce qui est ouvert, ramifié ou en plusieurs morceaux. |
| `src/ops_draw.blood` | `DEFO`, `VECT`, `TRAC` et `DESS` en SVG, après `OPTI 'TRAC' 'SVG'`. En `MODE AXIS`, les composantes sont `UR UZ` et `FR FZ`. |
| `src/ops_select.blood`, `src/ops_orient.blood` | `UNIQ`, `ORIE`, `EXTR 'VALE'`, `POIN` sur un CHPOINT, `VIDE`, `INVE`. |
| `src/topology.blood` | `ENVE`, `ARET` et `REGE`, points fusionnés par `ELIM` comptés une fois. `outer_faces` donne aussi à `FACE` le numéro de chaque face dans son élément ; `shrunk` choisit la forme qui reste d'un élément aux nœuds fusionnés. `check_band` refuse la bande plate ou repliée d'un `TRAN` enchaîné. |

### 2.5 Limites actuelles

Le détail fonctionnel est dans `README.md` et `inventory/COVERAGE.md`. Sont
notamment pris en charge : commentaires, chaînes, exposants `E`/`D`, opérateurs
entre guillemets, reconnaissance des opérateurs et mots-clés intégrés sur
quatre caractères (les noms d'objets sont conservés en entier), opérateurs
infixes de gauche à droite, `SI`, `REPETER`, `QUITTER`, `ITERER`, `DEBPROC`,
`ARGU`, `RESPRO`, récursion, tables imbriquées, maillages
`SEG2`/`TRI3`/`QUA4`/`TET4`/`PRI6`/`CUB8`, barres 1D à 3D, poutres
d'Euler-Bernoulli et de Timoshenko 2D/3D, contraintes
planes, déformations planes et axisymétrie, solides 3D, matériaux orthotropes
élastiques, coques `COQ4`, `DKT`, `COQ3` et `COQ2`, relations `RELA`, blocages `MAXI`/`MINI`, conduction thermique stationnaire
isotrope, `RESO`, `REAC`, `SIGM`, `EPSI`, `EXTR`, `EXCO`, `MAXI`, `MINI`,
`LIST`, `CHAI 'FORMAT'`. Sans `OPTI 'TRAC' 'SVG'`, `TRAC` et `DESS` sont ignorés avec
une note sur la sortie d'erreur. Le reste s'arrête sur `NON SUPPORTE` ou
`OPERATEUR INCONNU`.

Conventions encore à confirmer contre Cast3M (voir `README.md`) : liaison des
opérateurs infixes, `A -1` face à `A - 1`, répartition de `FORC` sur un
maillage, conventions de poutre et de barres, `OPTI MODE PLAN` seul, format
`MESS`, axes locaux et rotation normale des coques, signe des moments et de `RT` pour `COQ2`,
côté choisi par `PRES 'COQU'`, sens de `INCLINE`.

`PASAPAS` et `VIBR` refusent `RELA`, `MAXI` et `MINI`.

## 3. Corpus, harnais et preuves

### 3.1 Corpus

- `corpus/manifest.json` (`gibiane-corpus/v1`) : 17 cas, chemins relatifs à la
  racine du dépôt ; 12 cas analytiques dans `corpus/analytical/` et 5 cas
  négatifs dans `corpus/negative/`.
- `corpus/extended/manifest.json` : 20 cas supplémentaires générés par
  `scripts/gen_extended_corpus.py` (langage, mécanique 2D/3D, thermique,
  non-linéaire, dynamique, couplages, négatif).
- `corpus/shared_corpus_manifest.json` : enregistrement en lecture seule du
  corpus partagé `corpus-v1` (3 cas : barre axiale, poutre console, thermique
  1D) ; les fichiers sources restent hors dépôt dans
  `~/.local/share/gibiane-benchmark/corpus-v1/` et ne sont pas copiés.
- `corpus/third_party/manifest.json` : 5 sources et 13 fichiers `.dgibi` sous
  licences permissives (CC0-1.0, MIT, BSD-3-Clause, CC-BY-4.0), inventaire
  seulement ; les étapes ultérieures restent non exécutées ou bloquées.
- `corpus/cea/provenance.json` : pages d'exemples CEA enregistrées bloquées
  (HTTP 403), aucun exemple CEA redistribué.

Tolérance `gibiane-corpus/v1` : `|x - réf| <= max(atol, rtol*|réf|)`. Tolérance
`corpus-v1` : `|a - b| <= atol + rtol*max(|a|, |b|)`.

### 3.2 Harnais (`harness/run_suite.py`)

Le harnais copie chaque `.dgibi` à l'octet près dans un répertoire temporaire
neuf et exécute les deux moteurs. Les statuts sont lus dans les sorties, jamais
dans le seul code de retour :

- `RESULT_NAME <nombre>` pour `gibiane-corpus/v1` ;
- `GBM <nom> = <nombre>` puis `GBM_END` dans le même flux pour `corpus-v1` ;
- `***** ERREUR` pour un diagnostic d'erreur.

Options vérifiées : `--blood` (défaut `target/release/gibiane-blood`, donc
passer `--blood build/gibiane-blood` après la compilation de ce dépôt),
`--cast3m` (défaut `scripts/run_cast3m_isolated.sh`), `--blood-version-cmd`,
`--cast3m-version-cmd`, `--manifest` répétable, `--all-manifests` (ajoute
`corpus/extended/manifest.json` et le corpus partagé `corpus-v1` s'il est
présent), `--oracle-manifest`, `--evidence` (défaut `evidence/`), `--case`
répétable, `--repeats` (défaut 1), `--timeout` (défaut 600 s). Les variables
`GIBIANE_BLOOD_CMD`, `CAST3M_CMD` et `CAST3M_VERSION_CMD` remplacent les
commandes. Un cas `corpus-v1` dont l'identifiant existe déjà dans un corpus du
dépôt est renommé `corpus-v1.<id>`.

Sortie : `evidence/<horodatage UTC>-*/summary.json` (schéma
`gibiane-evidence/v1`) et `summary.md`, avec les sorties brutes par cas.
Code de sortie : 0 si tous les statuts sont `PASS`, 1 si au moins un `FAIL`,
2 si aucun `FAIL` mais au moins un `BLOCKED`.

`engines.cast3m.launcher_sha256` n'est renseigné que si `--cast3m` est le
lanceur isolé `scripts/run_cast3m_isolated.sh`, que Cast3M a réellement exécuté
et que le SHA256 du lanceur correspond à `oracle-manifest.json` avant et après
chaque exécution. Avec une autre commande Cast3M (par exemple un lanceur brut
passé par `--launcher` ou `CAST3M_CMD`), le harnais peut calculer une
comparaison brute `blood_vs_cast3m`, mais elle n'est pas une preuve vérifiée :
`proof_tiers.cast3m_numerical_comparison.oracle_verified` vaut faux et
`verified_pass` vaut 0. `paper/build_paper.py` refuse toute exécution dont
`launcher_sha256` ne correspond pas au manifeste vérifié et remplace les
colonnes Cast3M par `BLOQUÉ`. Avec le lanceur isolé par défaut et sans Cast3M
vérifié, `cast3m_vs_analytical` et `blood_vs_cast3m` sont `BLOCKED`.
`proof_tiers` sépare cinq niveaux : inventaire, analyse syntaxique (non
mesurée), exécution, assertions internes (non mesurées), et comparaison
numérique Cast3M (`verified_pass` seul compte comme preuve Cast3M).

### 3.3 Oracle Cast3M (`scripts/install_cast3m.sh`, `scripts/run_cast3m_isolated.sh`)

- `install_cast3m.sh --inspect <archive>` classe une archive tar sans rien
  extraire : sortie 0 `binary_dist`, 66 `sources`, 67 `unknown`, 65 archive
  illisible ou dangereuse. Toute source CEA (`.eso`, Fortran, `sources/`,
  y compris dans des archives imbriquées) est refusée.
- `install_cast3m.sh --archive <archive>` installe sous
  `GIBIANE_BENCHMARK_ROOT` (défaut
  `~/.local/share/gibiane-benchmark`) après vérification SHA256
  optionnelle (`--expected-sha256`), verrou `install.lock`, refus des liens et
  chemins dangereux, et enregistrement des empreintes dans `release-index.json`
  et `oracle-manifest.json`. Options : `--installer`, `--launcher`, `--version`.
  Un installeur ne s'exécute que dans un terminal (`--installer` requis, stdin
  TTY), jamais en mode non interactif.
- `run_cast3m_isolated.sh` exécute un `.dgibi` dans un répertoire temporaire
  isolé (`HOME` et `TMPDIR` neufs), relaie les flux, archive les artefacts si
  un répertoire de sortie est fourni, et sort 77 si Cast3M est absent ou si
  l'empreinte du lanceur diffère du manifeste. Modes `--launcher`, `--timeout`,
  `--dry-run`.

L'oracle étant absent, `oracle/ORACLE_STATUS.md` reste **BLOCKED** et le
harnais retourne 2 avec `cast3m_vs_analytical` et `blood_vs_cast3m` à
`BLOCKED`.

## 4. Papier et reproductibilité

Le papier est construit par `python3 paper/build_paper.py` (options `--root
REPO`, `--out CHEMIN` et `--holdout-run RÉSUMÉ` ; défaut `paper/paper.html`).
Le holdout de l'incrément 4 a une section et des comptes séparés (voir
`docs/INSTALL_AND_USAGE.md`). Il lit uniquement les artefacts du
dépôt : manifestes, preuves `evidence/**/summary.json`, inventaire
`inventory/gibiane_coverage.json`, `inventory/dgibi_catalog_meta.json`,
`toolchain/blood-pin.json`, `oracle/oracle-manifest.json`,
`reviews/**/*.md`, ainsi que le présent document `docs/ARCHITECTURE.md` et
`toolchain/BLOOD_STATUS.md`. Toute donnée absente s'affiche `BLOQUÉ` ou
`NON MESURÉ`. Sans oracle vérifié, toutes les colonnes et figures Cast3M sont
masquées. Le titre indique `BILAN INTERMÉDIAIRE` tant que des points ouverts
subsistent, notamment l'absence d'oracle Cast3M vérifié et de revue finale
`reviews/FINAL_REVIEW.md`.

`scripts/reproduce_all.sh` enchaîne les contrôles et écritures :

1. vérification des outils (`bash`, `python3`, `clang`, `blood`, `sha256sum`,
   `tar`, `flock`, `realpath`, `bwrap`, `prlimit`) ;
2. tests Blood (`blood test --timeout 300`), tests du harnais
   (`python3 harness/test_harness.py`), tests Python
   (`python3 -m unittest discover -s tests`), tests des scripts d'oracle
   (`bash tests/test_oracle_scripts.sh`) et test du script de reproduction
   (`bash tests/test_reproduce_script.sh`) ;
3. compilation `blood build -o build/gibiane-blood`, puis, avec ce binaire, tests
   du balayage et de sa comparaison sur de faux catalogues
   (`harness/test_catalog_sweep.py`, `harness/test_compare_sweeps.py`) ;
4. cas natifs `./scripts/run_cases.py build/gibiane-blood` ;
5. harnais différentiel `python3 harness/run_suite.py --blood
   build/gibiane-blood --cast3m scripts/run_cast3m_isolated.sh --repeats N`
   (N par défaut 5, borné à 1..100) sur `corpus/manifest.json` par défaut ou
   avec `--all-manifests` ; les preuves vont dans un dossier neuf
   `<evidence-dir>/reproduce-<horodatage>-XXXXXX/`, où `--evidence-dir` doit
   être un sous-dossier strict de `evidence/` (le papier n'indexe que ce
   dossier) ;
6. construction du papier `python3 paper/build_paper.py --out paper/paper.html`
   (ou `--out CHEMIN`).

Le code de sortie 2 du harnais n'est accepté comme oracle `BLOQUÉ` que si un
`summary.json` frais, valide et unique vient d'être écrit dans ce dossier et
contient au moins un statut `BLOCKED` sans aucun `FAIL`. Un code 2 sans cette
preuve, par exemple une erreur d'argument ou de manifeste, est traité comme un
échec. Le script est rejouable et régénère binaire et HTML cible, mais il
n'est pas à sortie identique : chaque passage ajoute un nouveau dossier de
preuves horodaté et le HTML reflète l'état git et la dernière preuve.

Les modes `--check-only`, `--all-manifests`, `--out`, `--evidence-dir`,
`--repeats` et `--help` sont décrits dans `docs/INSTALL_AND_USAGE.md`. Le script
n'installe ni ne télécharge jamais Cast3M ; si l'oracle manque, il affiche le
statut `BLOQUÉ` et la compatibilité Cast3M reste `NON PROUVÉE`.
