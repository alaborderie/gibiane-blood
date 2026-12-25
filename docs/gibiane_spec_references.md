# Gibiane language and Cast3M operator public specification references

Status: verified public references gathered 2026-12-24 for Wave 1 (`W1-sources`).
Scope: public manuals, notices, course notes and open-source metadata only.
Rules respected: no CEA Cast3M implementation source was read, no competing Rust implementation repository was inspected, and HTTP 403 responses were not bypassed.

## Access and verification status

`www-cast3m.cea.fr` returns **HTTP 403** to scripted GET (anti-bot page); those URLs were read only through search-index excerpts and are marked accordingly. The public manual mirror `www.afs.enea.it/software/caste3m/` returns **HTTP 200** and supplied the notice texts. University PDFs listed below return **HTTP 200**.

| Reference | URL | HTTP | Use / note |
|---|---|---:|---|
| Cast3M public manual mirror, notice index | https://www.afs.enea.it/software/caste3m/index3bd8.html?page=notices | 200 | Index of French/English notices; 29 notices consulted via mirror |
| GIBI notice (English, historical) | https://www.afs.enea.it/software/caste3m/index12a4.html?notice=gibi&page=notices_classees | 200 | Lexical and statement rules; notice dated 2012 |
| Errors page and GIBI.ERREUR | https://www.afs.enea.it/software/caste3m/indexcf70.html?page=erreurs | 200 | Error record format, message levels |
| GIBI.ERREUR file | https://www.afs.enea.it/software/caste3m/GIBIc860.ERREUR?nom=GIBI&type=erreur | 200 | Error message catalog and banner text |
| ERRE notice | https://www.afs.enea.it/software/caste3m/index40c9.html?page=notices&notice=ERRE | 200 | Error raising / estimator syntax |
| OPTI notice | https://www.afs.enea.it/software/caste3m/index4d05.html?notice=OPTI&page=notices | 200 | Options and defaults |
| PASAPAS notice | https://www.afs.enea.it/software/caste3m/indexab65.html?notice=PASAPAS&page=notices | 200 | Table-driven procedure and keys |
| Notice index entries for MODE, MATE, CARA, RIGI, COND, BLOQ, DEPI, FORC, PRES, RESO, SIGM, EPSI, VMIS, REAC, VIBR, TRAC, DESS, DEBP, FINP, SI, SINO, FINS, REPE, QUIT, FIN, TABL, EVOL | Linked from the notice index above | 200 | Syntax and descriptions summarized below |
| CEA `Starting_with_Cast3M.pdf` (2023) | https://www-cast3m.cea.fr/html/formations/Starting_with_Cast3M.pdf | 403 | Search-index excerpts only (lexical rules, examples) |
| CEA `Gibiane.pdf` (2011) | https://www-cast3m.cea.fr/html/Documentation_Cast3M/Gibiane.pdf | 403 | Search-index excerpts only |
| CEA `Debuter_avec_Cast3M.pdf` | https://www-cast3m.cea.fr/html/formations/Debuter_avec_Cast3M.pdf | 403 | Search-index excerpts only (procedures, `FIN`) |
| CEA `ManuelCastemEnsta/node79.html` | https://www-cast3m.cea.fr/html/ManuelCastemEnsta/node79.html | 403 | Search-index excerpts only (classic errors) |
| Université de Bejaïa, `TP Numero 00 MEF initiation a CAST3M.pdf` | https://elearning.univ-bejaia.dz/pluginfile.php/1124961/mod_resource/content/1/TP%20Numero%2000%20MEF%20initiation%20%C3%A0%20%20CAST3M.pdf | 200 | Public course notes; syntax examples and exercise files |
| Université de Bejaïa, `Presentation de Cast3M.pdf` | https://elearning.univ-bejaia.dz/pluginfile.php/1124962/mod_resource/content/1/Presentation%20de%20Cast3M.pdf | 200 | Public course notes; classic error examples |
| Wikipedia, `Gibiane` | https://fr.wikipedia.org/wiki/Gibiane | 200 | Tertiary source only (CC BY-SA); confirms statement/comment shape |
| TFEL Cast3M interface documentation | https://github.com/thelfer/tfel/blob/master/docs/web/castem.md | 200 | Public open-source documentation; shows `OPTI 'ERREUR' 'FATALE'` and `.dgibi` test harness |

## Lexical and statement rules

- **Comments**: an asterisk `*` in **column 1** makes the rest of the line a comment (GIBI notice; Starting with Cast3M; Bejaïa course notes). Blank lines are accepted.
- **Statements**: one instruction ends with a semicolon `;`; several instructions may share a line. Assignment uses `=`. The basic form is `result = OPERATOR operands ;`; directives take no assignment (`OPTI ... ;`, `TRAC ... ;`, `SI ... ;`). A point needs no operator: `P1 = 0. 0. 0. ;` in 3-D.
- **Program termination**: `FIN ;` stops Cast3M. An empty line or EOF enters interactive mode (Starting with Cast3M, GIBI notice).
- **Case sensitivity**: names/keywords/operators are case-insensitive (`TOTO = 3.14 ; A = 2. * toTo ;`), except single-quoted character strings (`MOT`), where case is significant (Starting with Cast3M). Strings use single quotes; double quotes are prohibited. Tabs are discouraged (reported to produce confusing errors in course notes); accented/special characters are avoided in identifiers.
- **4-character keyword rule**: operators and directives are identified by their **first four characters**; longer spellings are accepted when unambiguous (`TRAC`, `TRACE`, `TRACER`; `DROITE`/`DROI`). Starting with Cast3M lists exceptional short forms `DROI -> D` and `CERC -> C`. The historical GIBI notice adds that **object and keyword names are significant on their first eight characters**.
- **No operator precedence**: evaluation is left-to-right unless parenthesized; `1+2*3 = 9`, `1+(2*3) = 7` (Starting with Cast3M; Bejaïa notes).
- **Line/statement limits vary by version**: 2023 CEA training states **500 characters max per statement**, a statement may span several lines; the historical GIBI notice says an instruction must not exceed **seven cards**; Bejaïa course notes mention the first **72 columns** of a line. Treat these as version-dependent source-format constraints and keep generated scripts conservative.
- **Numbers / Fortran notation**: integers (`ENTIER`) and reals (`FLOTTANT`) are distinct types; reals appear as Fortran-style decimals such as `0.`, `30.e9`, `1.E-2`, `0.003944e-6`, and D-exponent examples such as `4.d-2` occur in public Cast3M datasets. Logical values appear as `VRAI`/`FAUX` (French docs; `TRUE`/`FALSE` in English training).
- **Objects**: common basic types are `ENTIER`, `FLOTTANT`, `MOT`, `LOGIQUE`, `LISTENTI`, `LISTREEL`, `LISTMOT`, `TABLE`, `EVOLUTION` (listed as `EVOLUTIO` in training), plus modeling objects `POINT`, `MAILLAGE`, `MODELE`/`MMODEL`, `MCHAML`, `RIGIDITE`, `CHPOINT`, `CHARGEME`, `SOLUTION`, `PROCEDUR` and related types.
- **Argument order**: Starting with Cast3M states that argument order does not matter when operands have different types, but matters for same-type operands (with exceptions noted in manuals). Public examples show geometry-first forms such as `BLOQ P1 'UX' ...` as well as notice canonical forms.
- **Operator names as object names**: if an object has the same name as an operator, the operator can still be called in upper-case quotes, e.g. `A = 'OPER' B C ;` (Starting with Cast3M). Object names `c`, `C`, `d`, `D` are flagged as traps because of the `DROI -> D` / `CERC -> C` shortcuts.

## Verified operator and directive syntax

The forms below are transcribed/condensed from the public Cast3M notices (mirror). Parentheses mark optional items; `/` marks alternatives; uppercase quoted tokens are keywords.

### Model, material and mechanics operators

- **OPTI** (`Directive OPTION`): `'OPTION' MOT1 VAL1 (MOT2 VAL2 ...) ;` or `OPTI ... ;`.
  - Verified options include `'DIME' 1/2/3`, `'ELEM'` (POI1, SEG2, SEG3, TRI3, TRI6, QUA4, QUA8, RAC2, RAC3, CUB8, CU20, PRI6, PR15, PYR5, TET4, TE10, ...), `'MODE'` (PLAN CONT / DEFO / GENE P1, AXIS, FOUR NN, TRID, UNID PLAN), `'EPSI'` (LINEAIRE, QUADRATIQUE, TRUESDELL/TRUEDELL, JAUMANN, UTILISATEUR), `'ERRE'` (FATAL, NORMAL default, CONTROLE, IGNORE), `'ERMA'` (outputs maximum error level reached), `'DONN'`, `'ECHO'`, `'LANG'`, `'TITR'`, `'DENS'`, `'IMPI'`, `'IMPR'`.
  - Example: `OPTI 'DIME' 3 'ELEM' 'CUB8' ;`; `OPTI 'TITR' 'Maillage de la piece' ;`.
- **MODE** (`MODELISER`): `MODL1 = MODE GEO1 FOR1 MAT1 (...MATn) (options) ;`.
  - `GEO1` is a `MAILLAGE`; `FOR1` formulation words include `'MECANIQUE'`, `'THERMIQUE'`, `'CONTACT'`, `'LIQUIDE'`, `'POREUX'`, `'DIFFUSION'`, `'DARCY'`, `'MAGNETODYNAMIQUE'`, `'NAVIER_STOKES'`, `'EULER'`, `'FISSURE'`, `'THERMOHYDRIQUE'`, `'LIAISON'`; material-behavior words follow (`'ELASTIQUE' 'ISOTROPE'`, `'PLASTIQUE'`, `'NON_LINEAIRE'`, etc.).
  - Options include `('EPSI' MOT1)`, element list, `('INCO' ...)`, `('NUME_LOI' ILOI)` / `('NOM_LOI' CLOI)` / `('PARA_LOI' LMOTS)` / `('C_MATERIAU' LMOTS)` / `('C_VARINTER' LMOTS)`, `('INTEGRE' N1)`, `('CONS' MOT)`, `('DPGE' P1)`, `('PHAS' MOT)`.
  - Examples: `MO = MODE MAIL 'MECANIQUE' 'ELASTIQUE' 'ISOTROPE' ;`; `MO = MODE L1 'MECANIQUE' 'BARR' ;`.
- **MATE** (`MATERIAU`): `MAT1 = MATE MODL1 NOMCi VALi ... ;`.
  - Creates an `MCHAML`/`CARACTERISTIQUES` field; isotropic syntax uses keyword/value pairs such as `'YOUN'`, `'NU '`, `'RHO '`, `'ALPH'`, `'VISQ'`; non-isotropic materials use additional keywords/sections in the notice; values may be scalars, fields (`MCHAML`), `EVOLUTION` or `LISTMOTS`.
  - Example: `MATC1 = MATE MODC1 'YOUN' 210.E9 'NU ' 0.3 'EPAI' 1.E-2 ;`. Material and geometric (`CARA`) fields may be merged by `ET`.
- **CARA** (`CARACTERISTIQUE`): `CAR1 = CARA MODL1 NOMCi VALi ... ;`.
  - Geometric properties on the model (`MCHAML`, `CARACTERISTIQUES`), e.g. `'SECT'`, `'INRY'`, `'INRZ'`, `'TORS'`, `'EPAI'`; can be merged with a `MATE` field via `ET`.
- **RIGI** (`RIGIDITE`): `RIG1 = RIGI MODL1 CHAM1 (CHAM2 ...) ;`.
  - Builds the stiffness matrix (`RIGIDITE`) from model and material/geometric characteristics, e.g. `RIG1 = RIGI MO MA ;`.
- **COND** (`CONDUCTIVITE`): `RIG1 = COND MMODE1 CAR1 ;`.
  - Thermal conductivity/convection/radiation matrix depending on the model; `MMODE1` is `MMODEL`, `CAR1` is `CARACTERISTIQUES`.
- **BLOQ** (`BLOQUE`): `RIG1 = BLOQ (options) GEO1 ;` and examples `BL1 = BLOQ P1 'UX' 'UY' 'UZ' ;`.
  - Restrains degrees of freedom; forms include `'MAXI'`/`'MINI'` unilateral, `'RADIAL' POIN1 (POIN2)`, `'ORTHO' POIN1 (POIN2)`, `'DEPL'`/`'ROTA'`, `'DIRECTION' VEC1` or `CHPO1`. Constructs a blocking `RIGIDITE` added to the structural stiffness; imposed values come from `DEPI` (`CHPOINT`).
- **DEPI** (`DEPIMPOSE`): `CHPO1 = DEPI RIG1 (FLOT1 / CHPO2) ;` or `DEPI TAB1 ;`.
  - Defines imposed displacement/unknown values associated with a `BLOQ` object (`CHPOINT`).
- **FORC** (`FORCE`): `FORC1 = FORCE VEC1 GEO1 ;` or `FORC1 = FORCE MOTi VALi ... ;`.
  - Builds load objects (vector loading or keyword/value form); related notice `CHAR`.
- **PRES** (`PRES`): `CHPO1 = PRES 'MASS' MODL1 (FLOT1 / CHPO2) GEO1 ;`; other forms in notice: `'COQU' MODL1 ...`, `'FISS' MODL1 ...`, `'TUYA' MODL1 CAR1 ;`, `'SHB8' MODL1 ...`.
  - Applies pressure loading (mass structure, shell, crack, pipe, SHB8 variants).
- **RESO**: `CHPO1 (CHPO2 ...) = RESO RIG1 (PREC) CHPO3 (CHPO4 ...) ('NOID') ('NOUNIL') ... ;`.
  - Linear system solve with optional initial conditions (`'INIB' BLO1 LENTI1`, `(NB_MOD_RIG MAIL_CONTR)`, `'ENSE'`); table/list forms include `LICHP2 = RESO RIG1 LICHP1 ;` and `(TAB2 =) RESO RIG1 TAB1 ;`.
- **SIGM** (`SIGMA`): `SIG1 = SIGMA ('LINE') MODL1 CHAM1 (CHAM2) DEP1 ;`.
  - Computes stress field from model, material field and displacement/solution; `CALP`, `TRES`, `RTEN`, `PRIN` are related notices.
- **EPSI** (`EPSI`): `EPS1 = EPSI MODL1 DEP1 (CAR1) (HOO1) ('NOER') ('II' / 'LINE') ;`.
  - Strain field from displacement; second documented form `EPS1 = EPSI MODL1 GRAD1 ('GEOM' / 'DEPL') ;`. Related notices `ELAS`, `HOOK`, `GRAD`, `POLA`.
- **VMIS** (`VMIS`): `VMIS1 = VMIS MODL1 SIG1 (CAR1) ;`.
  - Von Mises equivalent stress field from a stress field and optional material characteristics.
- **REAC** (`REAC`): `(CHPO2 / TAB2) = REAC RIG1 (CHPO1 / TAB1) ;` and optional `(TAB4 =) ... TAB3 ;`.
  - Computes reaction forces from solved system and displacements/loading.

### Procedures, dynamics and plotting

- **PASAPAS**: `PASAPAS TAB1 ;` (procedure call; re-issuing it restarts from the saved state in the table).
  - Table `TAB1` is built with `TABLE`; documented keys include `MODELE`, `CARACTERISTIQUES`, `CHARGEMENT`, `TEMPS_CALCULES`, `TEMPS_SAUVES`, `BLOCAGES_MECANIQUES`, `BLOCAGES_THERMIQUES`, `BLOCAGES_DIFFUSIONS`, `CONVERGENCE_FORCEE`, `PROCEDURE_CHAR_MECA`, `PROCEDURE_CHAR_THER`, `PROCEDURE_PERSO1`, `PROCEDURE_PERSO2`, `K_TANGENT`, `GRANDS_DEPLACEMENTS`, `MODE`, `DYNAMIQUE`, `VARIABLES_INTERNES`, `CONTRAINTES`, `DEFORMATIONS_INELASTIQUES`, `REACTIONS`, `DEPLACEMENTS`, `TEMPERATURES`, `VITESSES`, `ACCELERATIONS`, `ARRET`, `A_CALCULER`, plus many solver controls.
  - Non-linear incremental mechanics/thermics; supports large displacements, plasticity, damage, contact and spectral dynamic (`MODE FREQ`). `PECHE TAB1 RESULT TIME` retrieves results.
- **VIBR** (`VIBRATION`): `SOL1 = VIBRATION ('PROCHE' LREEL1 (LENTI1) / 'INTERVALLE' FLOT1 FLOT2 ('BASSE' / 'HAUTE') (N1) / 'SIMULTANE') RIG1 MASS1 (options) ('IMPR') ('TBAS') (LOG1) ;`.
  - Solves generalized eigenproblem `[K - (2*pi*w)**2 M] X = 0`; returns eigenvalues/eigenmodes (`SOLUTION` or `TABLE` with `'TBAS'`); supports `'MULT'`.
- **TRAC** (`TRACER`): `TRAC ((OEIL1) si 3D) (options) OBJET1 ;`; directive, no result.
  - Plot options include `'QUAL'`, `'NOEUD'`, `'COUL'`, `'ELEM'`, `'CACH'`, `'FACE'`, `'ECLA'`, `'COUPE'`, `'SECT'`, `'TITR'`, `'NCLK'`, `'DATE'`, `'CHAM'`; plot objects (mesh, fields, deformed mesh, ...).
- **DESS** (`DESSIN`): `DESS (EVOL1 ET EVOL2 ...) (options) ;`; directive for curves.
  - Options include `'LOGX'`, `'LOGY'`, `'GRIL'`, `'CARR'`, `'XBOR'`, `'YBOR'`, `'XGRA'`, `'YGRA'`, `'MIMA'`, `'DATE'`, `'LOGO'`, `'SEPA'`, `'CHOI'`, `'TITR'`, `'TITX'`, `'TITY'`, `'POSX'`, `'POSY'`, `'AXES'`.

### Language constructs

- **DEBPROC / FINPROC**: `DEBPROC PROC1 (OBJ*TYP1 OBJ/TYM2 ...) ; ... FINPROC (OBJ1 OBJ2 ...) ;`.
  - Notice uses `?` to be replaced by `*` (mandatory argument) or `/` (optional argument); `PROC1` becomes a `PROCEDUR` object; arguments after `FINPROC` are returned local objects. Procedure knows all existing objects but cannot modify outside objects; local objects vanish unless returned. Traps: missing `FINPROC`, missing `;` after `FINPROC`, or calling before declaration stop Cast3M.
- **SI / SINON / FINSI**: `SI LOG1 ; ... (SINON ; ...) FINSI ;`.
  - Conditional execution on a `LOGIQUE`; `SINON` is optional; notice has no `ALORS` keyword.
- **REPETER / QUITTER / FIN**: `REPETER BLOC1 (N1) ; ... FIN BLOC1 ;`; `QUITTER OBJ1 ;`; `FIN ;`.
  - `BLOC1` is the block identifier; `&BLOC1` is its automatically generated `ENTIER` iteration counter. A positive `N1` repeats the block `N1` times; when `N1` is omitted, repetition continues indefinitely until `QUITTER`; when `N1` is zero (`N1 == 0`), the loop body is skipped (zero iterations). `QUITTER BLOC1` exits the named loop/procedure block; `FIN ;` alone terminates Cast3M; `FIN BLOC1 ;` closes the loop.
- **TABLE** (`TABLE`): `TAB1 = TABLE ('SOUSTYPE') ;` or `TAB1 = TABLE TAB2 ;`.
  - Table element access/assignment uses dot: `TAB1 . INDEX = VAL ;`, `X = TAB1 . INDEX`. Indices may be integers, reals or words (`MOT`); manuals recommend blanks around `.` and require a blank between table name and a floating index containing `.` (`MATAB1 . 3.68`). Example: `MATAB = TABLE 'VECTEUR' ; MATAB . 1 = 5 ; MATAB . 1 ;`.
- **EVOL** (`EVOL`): `EV1 = EVOL ... ;` builds an `EVOLUTION` object.
  - Documented options include `'CHPO'` (`EVOL2 = EVOL (COUL) 'CHPO' CHP1 COMP GEO1 ;`), `'TEMP'` (`EVOL2 = EVOL 'TEMP' TAB1 MOT1 MOT2 (P1 / N1 N2 N3)`), `'COMP'` (complex curve from abscissa/real/imaginary lists with `'REIM'` or `'MOPH'`), and `'MANU'` (manual time/value curve). Example: `EVOL 'MANU' TIME TPR3 TEMPERATURE TPR1 ;`; plotted with `DESS (EV1 ET EV2)`.

## Error message format and termination behaviour

### Exact error line format

`GIBI.ERREUR` defines the French error banner template (verified in the public errors page):

```text
*****  ERREUR %i0 ***** dans l'opérateur %m0:0
```

Observed real messages replace `%i0` by a number and `%m0` by the operator name, for example:

```text
***** ERREUR 37 ***** dans l'operateur = Troisieme coordonnee ?
***** ERREUR 251 ***** dans l'operateur MODE
***** ERREUR 11 ***** dans l'operateur = Il y a un resultat de type ANNULE et de nom P1 en trop par rapport aux noms a affecter
```

Spacing/accent details vary by Cast3M version (`ERREUR 37` with one space after `*****`, or two spaces per the catalog template; `operateur` often unaccented in console output). The five-asterisk framing and `dans l'operateur`/`dans l'opérateur` reference are the stable shape to parse across versions. Classic error messages follow three parts: operator line, offending/missing objects with type and name (intermediate lines), then data and their types on the last two lines (`Première ligne = données :` / `deuxième ligne = type des données`).

### Error levels, modes and exit status

- GIBI.ERREUR records use two or four lines: first/third line is `message_number` (I4) plus error `level` (I1); second/fourth line is the A80 message text. Negative numbers are normal informational messages (e.g. object listings); positive numbers are errors. The level initializes `IERR`; from level **2** the reader moves to the next instruction, leaving a `REPETER` block or the procedure (public developer documentation). Newer catalogs state that only the first two lines of a message are currently displayed.
- `OPTI 'ERRE'` selects error processing: `FATAL`, `NORMAL` (default), `CONTROLE`, `IGNORE`. `OPTI 'ERMA'` returns/outputs the maximum error level reached. `ERRE` has two documented functions: raising a prewritten error number (`ERRE N1`) or custom message (`ERRE 'MOT1'`), and as an error-estimator operator (`FLOT1 CHAM2 = ERREUR MODL1 SIG1 MAT1 ;`). Official validation datasets conventionally end with `ERRE 0` on success and `ERRE 5` on failure inside `SI ... FINSI`.
- **Termination banner**: modern error catalog message `-375` reads `**********     Arret du programme Cast3M. Niveau d'erreur: %i1     **********`. Older builds emitted `ARRET DU PROGRAMME GIBI NIVEAU D'ERREUR: 0`; 2019/2021 CEA build scripts grep for `ARRET DU PROGRAMME CAST3M NIVEAU D'ERREUR: 0` after piping `echo "FIN;"` into `castem $VERSION $file`.
- **Script/exit contract**: official CEA test runners decide pass/fail by the printed `NIVEAU D'ERREUR: 0` banner, not by the process `$?` (the published scripts redirect output and `fgrep` the banner). No reviewed public document specifies a POSIX exit-code mapping; therefore treat the banner error level plus `OPTI 'ERRE'` mode as the authoritative behaviour and do not assume shell status semantics. A missing `;` or `FINPROC` can stop Cast3M with an error banner or enter interactive reading; `FIN ;` stops normally and empty line/EOF enters interactive mode.

## Gap notes

- Public third-party thermal `.dgibi` examples with an explicit open license were not found in the Wave 1 corpus scan; official CEA examples exist but are not open-licensed (and CEA pages returned 403 here). See `corpus/THIRD_PARTY_SOURCES.md`.
- Notices on the AFS mirror are dated 2012–2014 (Cast3M 2003-era copyright). Modern 2023–2026 CEA manuals add keywords/behaviour, so Wave 2 oracle probes must confirm version-specific syntax and error numbers against the installed Cast3M oracle.
