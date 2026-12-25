# Installation, utilisation et reproduction de `gibiane-blood`

Ce guide décrit exactement les scripts et chemins présents dans le dépôt au
2026-12-24. `gibiane-blood` est un interpréteur indépendant de Gibiane écrit en
[Blood](https://github.com/anomalyco/blood), sans code Cast3M et sans appel à
Cast3M.

> **État de l'oracle Cast3M : BLOCKED.** Aucun Cast3M n'est installé sur Linux.
> Aucune compatibilité avec Cast3M n'est prouvée. Voir
> [`oracle/ORACLE_STATUS.md`](../oracle/ORACLE_STATUS.md). Les preuves actuelles
> sont des comparaisons à des solutions analytiques closes.

## 1. Prérequis

- Linux `x86_64` : `scripts/install_blood.sh` refuse toute autre plateforme.
- `bash`, `curl`, `tar`, `sha256sum`, `flock`.
- `python3` (3.11 ou plus récent ; vérifié ici avec 3.15.3). Le harnais et les
  tests n'utilisent que la bibliothèque standard ; `hashlib.file_digest` est
  utilisé par `scripts/install_cast3m.sh`.
- `clang` 16 ou plus récent pour compiler Blood (vérifié ici avec clang 23.1.7).
- Pour l'oracle Cast3M uniquement : `/usr/bin/time` et un terminal si
  l'archive officielle contient un installeur.

## 2. Installer Blood (compilateur épinglé)

Le compilateur est épinglé par `toolchain/blood-pin.json` :

| Champ | Valeur |
|---|---|
| Dépôt | `https://github.com/anomalyco/blood` |
| Version | `0.0.22` |
| Tag | `v0.0.22` |
| Commit | `0d07ddcf89721ce27cff19f8a346029fc0f28937` |
| Archive | `blood-0.0.22-linux-x86_64.tar.gz` |
| SHA256 | `f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b` |

```sh
./scripts/install_blood.sh
```

Le script est idempotent et sûr à relancer :

- il télécharge l'archive officielle depuis GitHub, vérifie son SHA256, puis
  l'extrait sous `~/.local/share/blood-toolchain/0.0.22` ;
- il crée le lien `~/.local/bin/blood` (refuse d'écraser un fichier non lien) ;
- il affiche `blood --version`. Vérifié ici :
  `blood 0.0.22 (#22a8a91f, store vintage #97d9c993)`.

Variables utiles :

- `BLOOD_TOOLCHAIN_DIR` : remplace `~/.local/share/blood-toolchain` ;
- `BLOOD_BIN_DIR` : remplace `~/.local/bin` ;
- `BLOOD_TARBALL=/chemin/archive.tar.gz` : utilise une archive déjà
  téléchargée, toujours vérifiée par SHA256.

Détails et limites rencontrées : `toolchain/BLOOD_STATUS.md`.

## 3. Compiler et lancer `gibiane-blood`

Depuis la racine du dépôt :

```sh
blood build -o build/gibiane-blood
build/gibiane-blood --version            # gibiane-blood 0.1.0
build/gibiane-blood cases/analytical/poutre.dgibi
```

`package.blood` déclare le paquet `gibiane` 0.1.0, point d'entrée `app.main`,
outil `0.0.22`. La compilation dure environ 8 à 15 s selon le cache
(`toolchain/BLOOD_STATUS.md`).

### Interface en ligne de commande

```text
gibiane-blood SCRIPT.dgibi
gibiane-blood --version
```

Codes de sortie :

- `0` : le script se termine normalement ;
- `1` : erreur dans le script ;
- `2` : mauvais usage (argument manquant ou en trop) ou fichier illisible.

Une erreur de script imprime une ligne sur la sortie standard, par exemple :

```text
***** ERREUR [DIVISION PAR ZERO] essai.dgibi:3 : division de 1.0 par zero
```

Les entrées sont lues en UTF-8, avec repli Windows-1252 pour les vieux fichiers.
Les opérateurs de tracé `TRAC` et `DESS` sont ignorés avec une note sur la
sortie d'erreur. Le reste s'arrête sur `NON SUPPORTE` ou `OPERATEUR INCONNU`.

### Ce qui fonctionne aujourd'hui

Voir le tableau de `README.md`, `docs/ARCHITECTURE.md` et
`inventory/COVERAGE.md`. En résumé : langage Gibiane (commentaires, chaînes,
exposants `E`/`D`, opérateurs entre guillemets, mots-clés et opérateurs
intégrés reconnus sur quatre caractères (les noms de variables et d'objets
sont conservés en entier),
infixes de gauche à droite, `SI`, `REPETER`, `QUITTER`, `ITERER`, `DEBPROC`,
`ARGU`, `RESPRO`, récursion, tables imbriquées), maillages `SEG2`, `TRI3`,
`QUA4`, `TET4`, `PRI6`, `CUB8`, barres 1D à 3D, poutres d'Euler-Bernoulli 2D/3D,
contraintes/déformations planes, solides 3D, conduction thermique stationnaire
isotrope, et restitution `RESO`, `REAC`, `SIGM`, `EPSI`, `EXTR`, `EXCO`,
`MAXI`, `MINI`, `LIST`, `CHAI 'FORMAT'`.

### Conventions à confirmer avec le vrai Cast3M

Tant que l'oracle est absent, ces choix restent non validés :

- un opérateur infixe ne lie que ses deux opérandes voisins ;
- `A -1` est deux objets, `A - 1` est une soustraction ;
- `FORC` sur un maillage répartit l'effort total également entre ses points ;
- `MOMZ` de poutre vaut `EI d2v/dx2`, et l'axe y local est horizontal sauf
  `VECT` ;
- les barres rapportent `EFFX` en deux points par élément ;
- `OPTI MODE PLAN` seul signifie déformation plane ;
- `MESS` imprime les réels avec 15 chiffres significatifs.

### Précision du solveur

`RESO` utilise une factorisation LU en bande avec pivot partiel, ou `L D L^T`
creuse pour un grand système sans relation ni butée (voir README). La bande
vérifie aussi un problème de même matrice à réponse connue : au-delà de `1e-6`
d'erreur mesurée il avertit, au-delà de `1e-2` il refuse de répondre
(`src/algebra.blood`). Les poutres perdent des chiffres quand le maillage est
raffiné : une console de 2 m avertit vers 500 éléments et est refusée à 10 000
(`README.md`).

## 4. Tests et vérifications du corpus

Toutes ces commandes se lancent depuis la racine du dépôt.

```sh
blood test                              # tests Blood : lexer, parser, runtime, solveur, éléments
python3 harness/test_harness.py         # harnais avec moteurs factices
python3 -m unittest discover -s tests   # corpus étendu, tiers, constructeur de papier
bash tests/test_oracle_scripts.sh       # scripts d'installation/lanceur Cast3M avec lanceur factice
bash tests/test_reproduce_script.sh     # shellcheck, bash -n, --help et --check-only
```

- `blood test` exécute les fichiers `tests/*.blood`.
- `python3 -m unittest discover -s tests` vérifie la cohérence des manifestes,
  les empreintes, les licences, l'honnêteté des étapes et `paper/build_paper.py`.
  Aucun moteur Gibiane n'y tourne.
- `tests/test_oracle_scripts.sh` utilise un lanceur factice : il prouve les
  scripts (verrou, idempotence, isolation, refus d'altération, codes du harnais)
  et **rien** sur Cast3M.
- `tests/test_reproduce_script.sh` exige `shellcheck` s'il est présent et teste
  `scripts/reproduce_all.sh` sans lancer la reproduction complète.

Vérifier le binaire sur tous les cas natifs et le robustesse du parseur :

```sh
./scripts/run_cases.py build/gibiane-blood
./scripts/fuzz.py build/gibiane-blood 2000 1
```

`run_cases.py` lit les en-têtes des `.dgibi` : `* ATTENDU nom = valeur rtol`
exige une ligne `nom = valeur` dans la tolérance relative, `* ERREUR KIND line`
exige le diagnostic `***** ERREUR [KIND] fichier:line :` et un code 1.
`fuzz.py` génère des scripts mutés à partir de `cases/` et doit toujours finir
sur 0, ou 1 avec `***** ERREUR`, jamais sur un crash.

Outils de corpus :

```sh
python3 scripts/import_shared_corpus.py               # enregistre corpus-v1 en lecture seule
python3 scripts/fetch_third_party_corpus.py --verify  # vérifie le corpus tiers hors ligne
python3 scripts/gen_extended_corpus.py                # régénère corpus/extended (déterministe)
python3 scripts/fetch_cea_examples.py                 # enregistre l'état HTTP des exemples CEA
python3 inventory/summarize_coverage.py --json
python3 inventory/summarize_coverage.py --write
```

`import_shared_corpus.py` ne copie aucun fichier : il écrit
`corpus/shared_corpus_manifest.json` (sortie 0 si enregistré, 77 si le corpus
partagé est absent, 2 si `--output` est refusé). `fetch_cea_examples.py`
n'extrait rien et n'essaie pas de contourner un HTTP 403.

### Lancer le harnais différentiel

```sh
python3 harness/run_suite.py \
  --blood build/gibiane-blood \
  --cast3m scripts/run_cast3m_isolated.sh \
  --repeats 5
```

Attention : sans `--blood`, le harnais cherche `target/release/gibiane-blood`,
qui n'est pas le chemin produit par `blood build -o build/gibiane-blood` dans
ce dépôt.

- Sans `--manifest`, le harnais charge `corpus/manifest.json` (17 cas). C'est
  le corpus utilisé par `scripts/reproduce_all.sh`.
- `--manifest` est répétable ; `--all-manifests` ajoute
  `corpus/extended/manifest.json` et le corpus partagé `corpus-v1` s'il est
  présent ; un identifiant `corpus-v1` qui collide avec un corpus du dépôt est
  préfixé `corpus-v1.`. Le corpus étendu contient des fonctionnalités non
  encore prises en charge (voir `README.md` et `inventory/COVERAGE.md`) : des
  `FAIL` y sont donc attendus et ce mode n'est pas utilisé par la reproduction
  par défaut.
- `--case ID` sélectionne des cas ; `--repeats N` répète chaque cas ;
  `--timeout` est en secondes (défaut 600) ; `--evidence` change le dossier de
  sortie (défaut `evidence/`).
- Sortie d'un passage : `evidence/<horodatage UTC>-*/summary.json` et
  `summary.md`, plus les sorties standard brutes par cas.
- Code de sortie : 0 tous `PASS`, 1 au moins un `FAIL`, 2 aucun `FAIL` mais au
  moins un `BLOCKED`.
- Avec le lanceur isolé par défaut, sans Cast3M vérifié,
  `cast3m_vs_analytical` et `blood_vs_cast3m` sont `BLOCKED` et le code de
  sortie est 2. Un autre lanceur passé par `--launcher` ou `CAST3M_CMD` peut
  produire une comparaison brute, mais jamais une preuve vérifiée : sans
  `launcher_sha256` correspondant à un `oracle-manifest.json` vérifié,
  `paper/build_paper.py` rejette ces valeurs Cast3M et les remplace par
  `BLOQUÉ`.

## 5. Installer l'oracle Cast3M (action utilisateur requise)

Au 2026-12-24, Cast3M n'est pas installé sur Linux et le site CEA répond
HTTP 403 à cet hôte. Aucun téléchargement, aucun contournement et aucune
acceptation de licence n'est automatisé. La licence Cast3M est propriétaire et
les archives/exemples CEA ne doivent jamais être commitées (voir `.gitignore`).

1. Depuis un navigateur accepté par le CEA, ouvrir
   <https://www-cast3m.cea.fr/index.php?page=dlcastem>.
2. Vérifier que votre usage relève de la licence, remplir le formulaire et
   accepter la licence vous-même.
3. Télécharger le paquet Linux 64 bits (paquet binaire, pas paquet de sources)
   et le placer dans `~/Downloads/` ou
   `~/.local/share/gibiane-benchmark/downloads/` avec son nom
   d'origine.
4. Classer l'archive sans rien extraire :

   ```sh
   ./scripts/install_cast3m.sh --inspect /chemin/archive_officielle.tar.gz
   ```

   Sorties : 0 `binary_dist`, 66 `sources`, 67 `unknown`, 65 archive illisible
   ou dangereuse. L'inspection regarde aussi les archives imbriquées.
5. Installer l'archive :

   ```sh
   ./scripts/install_cast3m.sh --archive /chemin/archive_officielle.tar.gz
   ```

   Si le CEA publie un SHA256 officiel, ajouter l'option
   `--expected-sha256` suivie de la valeur hexadécimale de 64 caractères.

   Codes de sortie : 0 installé ou déjà installé, 2 action utilisateur
   requise, 3 archive livrée avec un installeur à inspecter, 64 usage, 65
   entrée invalide ou version altérée, 66 archive de sources refusée, 73 disque,
   75 verrou occupé. Toute archive de sources CEA (`.eso`, Fortran, `sources/`)
   est refusée sans extraction.
6. Si le code de sortie est 3, lire l'installeur fourni puis relancer dans un
   terminal avec `--installer RELPATH` (stdin doit être un TTY). Autres options :
   `--launcher RELPATH`, `--version LABEL`. Variables :
   `GIBIANE_BENCHMARK_ROOT` (défaut
   `~/.local/share/gibiane-benchmark`) et `GIBIANE_LOCK_WAIT`
   (défaut 600 s).
7. Vérifier le fumigène :

   ```sh
   dossier=$(mktemp -d)
   ./scripts/run_cast3m_isolated.sh oracle/smoke/smoke.dgibi "$dossier"
   grep GIBIANE_SMOKE "$dossier/stdout.txt"   # doit afficher la valeur 5
   ```

Une installation réussie écrit
`$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json`, copie sa provenance (empreintes
et chemins seulement) dans `oracle/oracle-manifest.json` quand la racine est
celle partagée, et liste les exemples `.dgibi` livrés dans `examples.list`.
`scripts/run_cast3m_isolated.sh` sort 77 si Cast3M est absent, si le lanceur
n'est pas exécutable ou si son SHA256 diffère du manifeste.

## 6. Reproduire toutes les preuves et le papier

Commande unique :

```sh
./scripts/reproduce_all.sh
```

Options (fournies en prose ; les blocs ci-dessous sont exécutables tels quels) :

```sh
./scripts/reproduce_all.sh --check-only
./scripts/reproduce_all.sh --repeats 3
./scripts/reproduce_all.sh --all-manifests --repeats 3
./scripts/reproduce_all.sh --out /tmp/paper.html --evidence-dir evidence/custom-repro
./scripts/reproduce_all.sh --help
```

- `--check-only` vérifie les outils et affiche le plan sans compiler ni écrire ;
- `--repeats N` borne le nombre de répétitions du harnais à 1..100 (défaut 5) ;
- `--all-manifests` ajoute `corpus/extended` et `corpus-v1` (des `FAIL` sont
  attendus sur le corpus étendu non encore pris en charge, donc le script sort
  alors 1) ;
- `--out CHEMIN` choisit le HTML généré (défaut `paper/paper.html`) ;
- `--evidence-dir DOSSIER` (défaut : `evidence`) : si l'option est fournie,
  `DOSSIER` doit être un sous-dossier strict de `<dépôt>/evidence/`. Un chemin
  extérieur, égal à `evidence/` ou passant par un `evidence/` symlinké est
  refusé avec le code 2, car `paper/build_paper.py` n'indexe que le dossier
  `evidence/` du dépôt.

Le script est rejouable sans nettoyage préalable et enchaîne :

1. vérification des outils requis ;
2. tests unitaires : `blood test`, `python3 harness/test_harness.py`,
   `python3 -m unittest discover -s tests`,
   `bash tests/test_oracle_scripts.sh`,
   `bash tests/test_reproduce_script.sh` ;
3. compilation `blood build -o build/gibiane-blood` ;
4. cas natifs `./scripts/run_cases.py build/gibiane-blood` ;
5. harnais `python3 harness/run_suite.py --blood build/gibiane-blood
   --cast3m scripts/run_cast3m_isolated.sh --repeats N` sur le corpus
   principal ;
6. papier `python3 paper/build_paper.py --out paper/paper.html` (ou le chemin
   passé par `--out`).

Chaque passage reconstruit le binaire et régénère le HTML cible, mais il n'est
pas idempotent au sens d'une sortie identique : le harnais écrit un nouveau
dossier de preuves horodaté sous `evidence/` (ou sous le sous-dossier indiqué
par `--evidence-dir`, qui doit rester dans `evidence/`), les preuves
s'accumulent, et le HTML reflète l'état git et la dernière preuve.

Le résumé final affiche séparément l'état des tests, de la compilation, des cas
natifs, du harnais et du papier. Si Cast3M est absent ou non vérifié, le harnais
termine en code 2 ; le script n'accepte ce code comme oracle `BLOQUÉ` que si un
`summary.json` frais, valide et unique vient d'être créé dans le dossier de
preuves de ce passage et contient au moins un statut `BLOCKED` sans aucun
`FAIL`. Il affiche alors `BLOQUÉ` et `Compatibilité Cast3M : NON PROUVÉE`, puis
termine avec le code 0 car la reproduction elle-même a abouti. Un code 2 sans
cette preuve (erreur d'argument ou de manifeste) est un échec. Toute étape en
échec donne le code 1. Un usage incorrect donne le code 2.

Construction manuelle du papier seul :

```sh
python3 paper/build_paper.py
python3 paper/build_paper.py --root /chemin/vers/depot --out /tmp/paper.html
```

Le holdout de l'incrément 4 (`corpus/holdout_inc4/manifest.json`, 16 cas) a sa
propre section et n'entre dans aucun dénominateur des autres. La référence
avant implémentation est
`evidence/holdout-inc4/20261224T201304Z-tl8imbco/summary.json`. Ses empreintes
de manifeste et d'entrées sont revérifiées ; l'exécution faite avec l'ancien
maillage (`20261224T200847Z-2x2s7cb8`) est listée comme exclue. Le harnais de
reproduction ne rejoue pas ce holdout. Pour une nouvelle exécution :

```sh
blood build -o build/gibiane-blood
python3 harness/run_suite.py --manifest corpus/holdout_inc4/manifest.json \
    --blood build/gibiane-blood --cast3m scripts/run_cast3m_isolated.sh \
    --repeats 3 --evidence evidence/holdout-inc4
python3 paper/build_paper.py --out /tmp/paper.html \
    --holdout-run evidence/holdout-inc4/<dossier>/summary.json
```

Le harnais retourne 2 tant que des comparaisons sont `BLOQUÉ`, 1 en cas
d'échec. La nouvelle exécution s'affiche à côté de la référence, jamais à sa
place. Elle est rejetée en entier si une empreinte diffère ou si un cas manque
ou est en double. Chaque répétition est aussi relue dans ses fichiers
`<cas>/<moteur>-<n>.stdout` et `.stderr`, à côté de `summary.json`, puis
rejugée par les règles de `harness/run_suite.py`. Un fichier absent ou en trop,
un champ mal typé ou un résumé qui contredit ces sorties donne `NON MESURÉ`.
Un cas négatif est `NON PROBANT` tant que les positifs de sa
famille échouent ou que le moteur répond par un refus générique.

Le papier est un fichier HTML autonome en français, sans ressource externe. Il
lit les manifestes, les preuves `evidence/**/summary.json`, l'inventaire, la
revue et `docs/ARCHITECTURE.md`. Sans oracle vérifié, il affiche
`BILAN INTERMÉDIAIRE` et masque toute valeur ou figure Cast3M. Il s'ouvre
directement dans un navigateur ou peut être servi par un serveur statique ; le
script ne publie rien automatiquement.
