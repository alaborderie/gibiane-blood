# Gibiane Blood · essai sur Mac et Linux

Interpréteur expérimental de Gibiane et moteur de calcul par éléments finis. La compatibilité avec Cast3M reste partielle. **[Protocole Mac Studio et prompt Claude](TEST-MAC-STUDIO.md)** · [Instructions agents](AGENTS.md) · [Vérification](.cursor/skills/verify-gibiane-blood/SKILL.md)

Prérequis de la vérification portable, Git et Python 3.9+. Clang 16+ et Blood 0.0.22. Sur Linux x86_64, voir scripts/install_blood.sh. Sur Mac arm64, scripts/build-mac.sh télécharge la distribution officielle, vérifie son SHA-256 et supprime le compilateur temporaire après compilation.

```sh
# Linux
mkdir -p build && blood build -o build/gibiane-blood
# OU macOS arm64, depuis un terminal natif avec Xcode
./scripts/build-mac.sh
```

```sh
build/gibiane-blood --version
python3 scripts/verify.py
```

Trois calculs publics, 14 grandeurs contrôlées. Voir le chemin du rapport JSON affiché dans le terminal. `NOT_RUN` signifie que Cast3M n’a pas été exécuté. Aucun programme, exemple officiel ou fichier d’installation du CEA n’est fourni.

[Couverture de la version courante](COUVERTURE.md) · [Révision source](SOURCE_REVISION) · [Contrôles Linux et Mac](https://github.com/alaborderie/gibiane-blood/actions/workflows/mac.yml)

Après revue Codex, la version filtrée passe par une branche temporaire `verification/`. La publication sur `main` exige les deux contrôles réussis sur le même commit. Pour actualiser un clone propre, lancer `git pull --ff-only`, puis recompiler le moteur.

Les [résultats historiques](paper/paper.html) et le [relevé du catalogue](evidence/wave7a-catalog-sweep/README.md) décrivent des versions antérieures. Les chemins locaux sont anonymisés. L’historique privé, les journaux bruts et les revues internes sont exclus. Les scripts de reconstruction du rapport historique nécessitent ces archives et les anciens commits. Les commandes de vérification ci-dessus sont autonomes. Les scripts d’installation Linux ne conviennent pas à macOS.

<!-- end public guide -->
<img src="assets/icon.svg" width="64" height="64" alt="">

## Gibiane Blood

An independent interpreter for Gibiane, the language of Cast3M, with its own finite element kernel, written entirely in [Blood](https://github.com/anomalyco/blood). It contains no Cast3M code and never calls Cast3M.

```sh
./scripts/install_blood.sh                       # pinned compiler, see toolchain/blood-pin.json
blood build -o build/gibiane-blood               # needs clang 16 or later
build/gibiane-blood cases/analytical/poutre.dgibi
build/gibiane-blood --parse-only essai.dgibi     # checks the syntax, runs nothing
build/gibiane-blood --data-dir donnees essai.dgibi   # lets LIRE read files under donnees/
build/gibiane-blood --env DIVERS=. essai.dgibi         # the only variables VENV can see
build/gibiane-blood --out-dir sorties essai.dgibi    # lets SORT and TRAC write files under sorties/
```

Exit status is 0 when the script ends normally, 1 on an error in the script, 2 on wrong usage or an unreadable file. A script error prints one line on standard output:

```
***** ERREUR [DIVISION PAR ZERO] essai.dgibi:3 : division de 1.0 par zero
```

## What runs today

| Area | Covered |
|---|---|
| Language | comments, strings, `E` and `D` exponents, quoted operators, four-letter names, left-to-right infix operators, also in front of their operands (`> A B`, `'*' A B`), `COMM`, `MOT`, `VALE`, `VENV`, targets with a type (`N*ENTIER = 3`), `SI`, `REPETER`, `QUITTER`, `ITERER`, `DEBPROC`, `ARGU`, `RESPRO`, recursion, nested tables, `EXIS`, `OUBL`, `ERRE`, `OPTI 'ERRE'`; `+ - * / **` between numbers, `LISTREEL`, `LISTENTI` and `CHPOINT`; UTF-8 and Latin-1 files |
| Lists and curves | `PROG`, `LECT`, `MOTS` up to 10,000,000 values, `ET` with one item at either end, `INSE`, `ENLE`, `EVOL 'MANU'`, `'CHPO'` and `'COMP'`, `POSI`, `EXTR` (ranks of lists, characters of a `MOT`, curves of an `EVOLUTIO`), `IPOL`, `INTG`, `BRUI 'BLAN'` |
| Data files | `LIRE 'CSV'` with `'DEBU'`, `'FIN'`, `'SEPA'` and `'LIGN'`, giving a TABLE of LISTREELs; other formats are refused. Only under `--data-dir`: relative names, no `..`, no links, no pipes or devices |
| Meshes | `DROI` (also `A D 10 B`), `CERC` (also `C`; from the centre, `'PASS'`, `'ROTA'`), `CER3`, `COUT` (two lines, or a mesh and a point), `BARY`, `PAVE`, `DALL`, `TRAN`, `PLUS`, `MOIN`, `ELIM` (one or two meshes, or two points), `POIN`, `ELEM`, `COOR`, `CHAN`, `MANU`, `COUL`, `TASS`, `ROTA`, `REGL`, `SURF 'PLANE'` with holes, `VOLU` (these sweeps also graded by `'DINI'` and `'DFIN'`), `FACE`, `CONT`, `ENVE`, `COTE`, `SYME`, `HOMO`, `TOUR`, `DEPL`, `DIFF`, `INTE`, `INVE` (lines and surfaces), `UNIQ` (POI1 meshes, `LISTENTI`, `LISTMOTS`), `ORIE` (surfaces in 3D, with `'POINT'` or `'DIRECTION'`), `ARET`, `REGE`, `VIDE` on SEG2, TRI3, QUA4, TET4, PRI6, CUB8 and the quadratic SEG3, TRI6, QUA8, TE10, PR15, CU20; `CHAN 'QUAF'` also gives the complete TRI7, QUA9, TE15, PR21, CU27, for meshes only |
| Output files | `SORT 'VTK'` (legacy ASCII unstructured grid, `CHPOINT` as point data, `MCHAML` as cell data), `SORT 'CSV'` or `'EXCE'` (`EVOLUTIO`, `LISTREEL`, TABLE of LISTREELs), `SORT 'NAS'` (Nastran bulk data: points and elements). Only under `--out-dir`: relative names, no `..`, no links, no pipes or devices |
| Saved sessions | `SAUV` and `REST`, after `OPTI 'SAUV'` and `OPTI 'REST'`, in this interpreter's own text format, not the Cast3M one (see [Saved sessions](#saved-sessions)) |
| Drawings | `DEFO`; after `OPTI 'TRAC' 'SVG'`, `TRAC` (meshes, deformed shapes, one colour map per `CHPOINT` component or per one-component `MCHAML`) and `DESS` write SVG files under `--out-dir` |
| Mechanics | bars in 1D to 3D, Euler-Bernoulli beams in 2D and 3D, Timoshenko beams (`TIMO`), plane stress, plane strain, revolution (`MODE AXIS`), 3D solids, linear or quadratic; flat four-node shells (`COQ4`); thin shells: triangles in 3D (`DKT`, `COQ3`) and lines in plane or revolution problems (`COQ2`), with `PRES 'COQU'`; elastic `ORTHOTROPE` solids and shells; `PRES 'MASS'` |
| Supports | `BLOQ`, `DEPI`; `RELA` between any unknowns; one-sided `BLOQ` or `RELA` with `'MAXI'` or `'MINI'`, in `RESO` and `REAC` only |
| Fields | `MANU 'CHML'`, `MESU`, `VMIS`, `PRIN`, `INVA`, `CHAN 'NOEUD'`, `'CHPO'` and `'CHAM'`, `NOMC`, `COLI`, `PSCA`, `PVEC`, `NORM`, `XTY`, `RESU`, `EXTR` `'VALE'`, `INT_COMP` |
| Heat | steady isotropic conduction in 1D to 3D (`MODE 'THERMIQUE'`, with or without `'CONDUCTION'`), imposed temperatures, `GRAD`; `SOUR`, `FLUX`, exchange with `MODE 'CONVECTION'`, `COND` and `CONV`; `CAPA` |
| Diffusion | `MODE 'DIFFUSION'` (`'FICK'`, `'ISOTROPE'`) in 1D to 3D, linear or quadratic, for one or more species named by `'INCO' primal (dual)`, joined with `ET`; `MATE` with `KD`, `CDIF` and, on lines in 1D, `SECT`; `BLOQ`, `RELA`, `DEPI`, `COND`, `CAPA`, `SOUR`, `FLUX`, `GRAD`, `RESO`, `REAC` |
| Vibration | `MASS`, `VIBR` with `PROCHE`, `SIMULTANE` or `INTERVALLE` |
| Matrices by hand | `MANU 'RIGI'`: symmetric matrices of springs, bars, heat or species, on a point or the elements of a mesh |
| Thermal expansion | `ALPH`, `TREF` and `TALP` in `MATE`, `THET`, `BSIG` |
| Histories | `CHAR` joined with `ET`; `PASAPAS` for von Mises plasticity on bars and 2D or 3D solids (`PLASTIQUE ISOTROPE` with a `TRAC` curve, `PARFAIT` with `SIGY`, linear kinematic `CINEMATIQUE` with `SIGY` and `H`) and for transient heat and diffusion, together or not |
| Results | `RESO`, `REAC`, `SIGM`, `EPSI`, `EXTR`, `EXCO` (one name or two `LISTMOTS`, `'NOID'`, `'NATU'`), `REDU`, `MAXI`, `MINI`, `LIST`, `CHAI 'FORMAT'` |

Anything else stops with `NON SUPPORTE` or `OPERATEUR INCONNU`. Without `OPTI 'TRAC' 'SVG'`, `TRAC` and `DESS` are skipped with a note on standard error.

## Saved sessions

```
OPTI 'SAUV' 'etude.sauv' ;     OPTI 'REST' 'etude.sauv' ;
SAUV M U SIG1 ;                REST ;
```

The format, `GIBIANE-BLOOD-SAUV-V1`, was designed for this interpreter alone. **It is not the `.sauv` format of Cast3M**, binary or formatted: neither program reads the other's files.

- `SAUV` writes under `--out-dir` and `REST` reads under `--data-dir`, with the rules of `SORT` and `LIRE`: relative names, no `..`, no final `/` or `/.`, no links, ordinary files only, 64 MiB at most. The name is used as given: no extension is added.
- `SAUV` with no names saves every object visible where it stands, except `PI`, `VRAI`, `FAUX` and loop counters. With names, it saves those objects under those names. It takes names, not expressions.
- Saved types: `ENTIER`, `FLOTTANT`, `MOT`, `LOGIQUE`, `POINT`, `MAILLAGE`, `LISTREEL`, `LISTENTI`, `LISTMOTS`, `TABLE`, `EVOLUTIO`, `CHPOINT`, `MCHAML`, `MMODEL`, `RIGIDITE`, `CHARGEME`, `DEFORME`, `VECTEUR`, alone or inside tables. Procedures are not saved.
- `SAUV 'LABEL' word ...` adds a named section to the file that this run has been writing with labels, and otherwise starts the file over. `REST 'LABEL' word` reads the sections up to that one; a blank label, or none, reads them all. Labels ignore case, and one cannot be used twice in a file. `'MUET'` is accepted and changes nothing, since `SAUV` prints nothing anyway.
- The names given by `'INCO'` are saved with the models, materials, stiffnesses, fields and loadings that use them, so a flux saved without its model still belongs to its species. `REST` refuses names that `MODE` would refuse, or that contradict those of the session, a loading whose kind is neither one `CHAR` always knows nor the flux of a species of the file, and `KD <= 0` or `CDIF <= 0` in what `MATE` made. A file without a species has no species line, and earlier files read as before.
- `REST` refuses `SIGY <= 0` or `H < 0` in what `MATE` made for `PARFAIT` or `CINEMATIQUE`. A field computed, renamed or extracted from a material is a plain one, without bounds, and `PASAPAS` still checks what it uses. Files that do not mark their materials read as before.
- What the interpreter knows of a number is kept bit for bit: the bounds of errors of reals, the extra digits of `CHPOINT` values, the blur of coordinates. A result refused for want of digits before `SAUV` is refused after `REST`. Points merged by `ELIM` stay merged, and tables stay shared, cycles included. A point that carries a multiplier stays one, also in a field saved without its matrix.
- `REST` checks the whole file before changing anything. It adds new points and tables, so none collides with those already there, and objects of the same name are replaced. Restored points are not the points that were there before, even at the same place: `ELIM` merges them. Two `REST` give two independent copies.
- A session with no `OPTI 'DIME'` takes the dimension and mode of the file; saved points of another dimension are refused. Other options (`ELEM`, `DENS`, `TRAC`…) are not saved.
- `'FORM'` or `'FORMAT'` is accepted on `OPTI`, `SAUV` and `REST`, and changes nothing. Binary formats are not supported: `'XDR'` and `'BINA'` are refused. These words are compared whole: `formation` is a file name.

The file is UTF-8 words separated by blanks or newlines: the header; then, for a file written without `'LABEL'`, `space DIM MODE`; `species N`, only when a field or a loading names a species, with the names of the unknown and of the flux of each; `points N`, each `p` (coordinates, blurs, density) or `a` (the rank of the point it was merged into); `multipliers N`, only when some of those points carry a multiplier, with their ranks, each once in the file (`REST` refuses an empty list, a rank of no point, a repeated one or that of a merged point); `tables N`, each a size followed by keys and values; `objects N`, each a quoted name, a type and its content; `end`. A labeled file has `sections n` after the header, then for each label `section "L"` and the same parts, with `updates` (earlier points that changed) after the points and table ranks counted over the whole file. A real is written as the decimal value of its 64 bits, and `=` stands for a decimal the script wrote. Words are quoted, with `\\`, `\"`, `\n` and `\r`. Earlier builds refuse a file with `multipliers`, and a file without it takes the marks from the matrices it holds. A mesh that is a closed line starting elsewhere than its first stored element has `start` and that point after its element groups; earlier builds refuse such a file.

These choices are assumptions, to confirm against Cast3M: what `SAUV` saves without names, the replacement of objects of the same name by `REST`, and `REST` restoring the dimension.

## Choices to confirm against Cast3M

`REDU`, `MANU 'CHPO'` lists, `TRAC` of an `MCHAML` and real table keys:

- `REDU chpo support` keeps the values on the nodes of a mesh, point or model, each node once; a component with none there is left out, so no common node gives an empty `CHPOINT`. Where `ELIM` merged two nodes that both have a value, loads (`FX`, `MZ`, `Q`…) add up, as `RESO` adds them; any other component must give the same value on both, or `REDU` refuses;
- `REDU mchaml support` takes a mesh or model and keeps the elements of the same shape on the same nodes, in the order and node numbering of the support, so that the reduced model can use them; values at nodes and Gauss points follow their place. Elements that `ELIM` made one must hold the same values, or `REDU` refuses. Beam and shell results stand in axes that turn with the numbering: `REDU` refuses to renumber them. None in common gives an empty `MCHAML`;
- `MANU 'CHPO' mail ('n') 'C1' list1 ...` gives value `i` of a `LISTREEL` to node `i` of the mesh, nodes counted once in the order the elements first use them; the length must equal the node count;
- `TRAC mchaml model` takes one component (use `EXCO` first) and colours each element by the mean of its points; without a `DEFO` shape it draws the model's mesh. Several components are refused, not drawn one per file;
- `T . 2.5` is a real key, `T.1.2` (glued) stays two integer indices; `T . 1.2` with a blank is the real 1.2.


`VENV`, chained `TRAN`, targets with a type and `QUITTER`:

- `VENV` never reads the environment of the host. It sees the variables given by `--env NAME=VALUE`, and gives `' '` for any other, as the notice does for an undefined one. Spaces anywhere in the name are ignored; a name longer than 256 characters, or not made of letters, digits and `_` with no digit first, is a `VALEUR` error. An empty value stays empty;
- `DROI`, `CERC` and `TRAN` may be followed by `TRAN` in one instruction. After a surface, the new `TRAN` sweeps its third side and adds to it, as the notice says. This holds in a chain only: `S TRAN n V`, with a surface in `S`, still makes a volume, as before. A band without area, or that folds back flat onto the elements it continues, is a `VALEUR` error and leaves no point; in space, any other bend is kept. Points that are the same but for their rounding count as the same. A band is compared with those elements only: in space, a chain that comes round to cover an earlier band is not refused;
- `NAME*TYPE = value` wants a value of that type, else a `TYPE` error and nothing is assigned. The notice of `DEBPROC` shows the form and lists the types, but says nothing of conversions: here a `FLOTTANT` takes an `ENTIER` and holds the real, as for a procedure argument, and any other type is exact. A type may be cut to three characters or more if one type only starts so (`LIST` is refused). Table entries take no type;
- `QUITTER` looks for its loop or procedure when it runs, so code that never runs may name any. A procedure does not leave a loop of its caller. `ITERER` is still checked when the script is read.

`VALE`, `MOT`, `COMM`, `COOR` and syntax:

- `VALE` answers `'DIME'`, `'MODE'`, `'ELEM'`, `'DENS'`, `'ECHO'`, `'TRAC'`, `'SORT'`, `'SAUV'`, `'REST'`, `'PREC'`, `'PETI'` and `'GRAN'`. As the notice says, `'SORT'`, `'SAUV'` and `'REST'` give a logical unit, not a file name: here always the default one (7, 8, 2), even after `OPTI` named a file. `'MODE'` follows the current dimension: `TRID` in 3D, `UNIDPLANDYDZ` in 1D. The three limits are those of a 64-bit real;
- `MOT` takes one word and joins or formats nothing (`CHAI` does). An object holding the name of an operator or procedure calls it when it stands first and no other operator follows, or alone as an instruction (`T;`);
- `COMM` is skipped up to its `;` whatever characters it holds; parentheses and an unclosed quote in it are refused, a `;` between quotes does not end it, and an instruction with `=` is an assignment;
- `COOR` of a mesh or `CHPOINT` without a number gives as many `CHPOINT` as `OPTI 'DIME'`; `'CURV'` and the density (number `DIME + 1`) are refused;
- a sign in front reads two operands, then what follows chains on the result: `* 2 3 + 4` is 10. A bare `-` in front stays a sign, so `(- A B)` is a point; `'-' A B` subtracts. More than two operands are refused when they run, except two `CHPOINT` and three `LISTMOTS`;
- a dot with no index (`2. * L.`) changes nothing, except after a table, where it is an error. `T.<NAME`, with no blank after `<`, reads the index `'<NAME'`, so write `L. < M` to compare;
- a no-break space is a blank; letters and signs from U+00A1 to U+07FF (`é`, `£`, `°`) may stand in names, whose case only folds in ASCII. Digits glued to a letter begin a name (`1ER`), unless they read as a real (`1E5`) or the letters are a word operator (`1EGA 1`). The same holds for a table index (`T.1ER`).

Graded lines and sweeps, `FACE`, `SORT 'NAS'` and `DIFF`:

- on `TRAN`, `REGL`, `VOLU` and `ROTA` sweeps, a positive count gives equal layers, `'DINI'` and `'DFIN'` included; a negative count `-n` gives `n` layers in geometric progression, the last one `DFIN/DINI` times as thick as the first. Only that ratio counts then: the layers fill the distance, so they are not `'DINI'` and `'DFIN'` thick. Without a count, `n` is the distance over `(DFIN - DINI) / ln(DFIN / DINI)`, rounded. A density not written is that of the points (`REGL`, `VOLU` between surfaces) or `DENS`, else the other one. Each pair of points of two lines or surfaces takes the same shares of its own distance;
- `DROI` and `CERC` follow the same rules with the densities of their two end points (`DENS` for a point made without one). Without a count, points whose densities differ now give graded elements. A negative count with no density anywhere is refused, and so are nodes that the coordinates cannot hold apart. `LIG DROI n P` extends a line, and `LIG DROI n` closes it onto its first point;
- a sweep that leaves two layers of a point at the same place, closes a side that is open in the source, or moves no point, is refused and adds no point. Only a point that two lines or surfaces share may stay put: two points at the same place are refused;
- `FACE` knows the volumes of `VOLU`, `TRAN` and `ROTA`, their copies and their `ET`: 1 is the surface swept, 2 where it ended, 3 the rest of the boundary, and no number gives the three. A face of 1 or 2 that `ELIM` leaves inside a union is dropped. `CHAN` `'QUAF'`, `'QUAD'` and `'LINE'` keep these ends, and the sides `COTE` numbers. For any other volume (`MANU`, `ELEM`, `DIFF`, `REGE`), face `n` gathers the outer faces that are side `n` of their element: for a cube or a prism 1 is its bottom, 2 its top, then the sides around it; a tetrahedron has 4. The notice only speaks of solids made of cubes: this numbering is ours, to confirm;
- `SORT 'NAS' mesh (name)` writes `BEGIN BULK`, `GRID*` points with 10 or more digits, `CROD`, `CTRIA3`/`6`, `CQUAD4`/`8`, `CTETRA`, `CPENTA`, `CHEXA` with property 1 (not defined in the file), and `ENDDATA`. A name keeps its extension, else gets `.nas`. Solids numbered inside out are turned over. `POI1` and `SEG3` are refused, as are distinct points that would be written alike. So is a mesh with an element that has two nodes at one place (after `ELIM`, or where a surface is pinched), a surface without area or a solid without volume: no file is written. A card that goes on ends with `+` and its next line starts with `+`;
- `DIFF` of two meshes with the same elements is an empty mesh.

Topology and measures (`REGE`, `MESU`, `ENVE`, `ARET`):

- `REGE` replaces the elements whose nodes `ELIM` merged by the shape that is left, with its middle nodes: SEG2 to POI1, SEG3 to SEG2, TRI3 to SEG2, QUA4 to TRI3, TRI6 and TRI7 to SEG3, QUA8 and QUA9 to TRI6, CUB8 to PRI6, CU20 to PR15, and a line or a surface further down to SEG2, SEG3 or POI1 when more is merged. An element listed twice is kept once. What has no such shape stays as it is: a cube that is not closed along one face, a quadrangle folded onto its diagonal, a CU27, other solids. `'VERI'` warns on the error output when an element still has two nodes at one place;
- `MESU mesh` measures elements of one dimension; `'LONG'`, `'SURF'` and `'VOLU'` say which and refuse others. `'SURF'` also takes one closed line, straight or curved, whatever the direction of its elements; in space it gives the area projected on the mean plane, whose normal is the vector area. `'VOLU'` also takes one closed surface. An open line or surface, one that branches, or several at once are refused: measure them one by one, holes and cavities included. A closed line that crosses itself without a common point is not detected: the parts it turns around either way are subtracted;
- `MESU mesh 'DENS'` gives a `CHPOINT` of component `SCAL` (the notice names none): at each point, the mean length of the edges that end there, from corner to corner, each counting once however many elements share it. A mid-side node has the length of its edge, a node inside a face or a volume the mean of the edges around it. It takes complete elements;
- `ENVE` gives faces that look outwards, however the solids are numbered. `'ORIE'` turns them to the inside, as the notice says. `'NOID'` gives an empty mesh instead of an error when there is no skin;
- `ARET` gives SEG2 between corners, for quadratic faces too, where two faces make an angle greater than the bound (20 degrees by default): a right angle is not kept at 90. Angles within 1e-6 degree of the bound count as equal to it.

Complete quadratic elements (`CHAN 'QUAF'`):

- `CHAN 'QUAF' mesh`, in either order, turns lines into SEG3 and other elements into TRI7, QUA9, TE15, PR21 and CU27, from linear, quadratic or complete ones. `'LINE'` takes them back to their corners; `'QUAD'` leaves them alone. Pyramids are not supported;
- the nodes are those of the incomplete element, in its order, then one inside each face, in the order of the faces of the linear element, then one inside the volume. Cast3M's own order of the added nodes is not in the notices: to confirm;
- a new node inside a face or a volume stands where the shape functions of the quadratic element put its centre, so a curved element stays curved; with straight sides that is the mean of the corners. A linear element that shares a curved side takes its mid-side node, and its own centres follow;
- elements share mid-side nodes by corners, and the nodes inside faces by corners and places of the mid-side nodes: linear, quadratic and complete neighbours join. Two faces on the same corners that bend apart keep a centre each;
- two sides or faces are one, for `CONT` and `TRAC`, when they hold the same nodes (`ELIM` merges those left double); a linear one is any other on its corners, and an incomplete face needs no centre to be a complete one. `ENVE` also joins faces whose other nodes were left double at one place. Faces that bend apart stay two;
- `OPTI 'ELEM'` refuses these names. So do, for these elements, `MODE`, `MESU` but for `'DENS'`, `REDU` of an `MCHAML`, `INT_COMP` from them, `CHAN 'TRI3'`, sweeps of surfaces, `SORT 'NAS'`, and `SORT 'VTK'` for TE15 and PR21, which VTK has no cell for. TRI7, QUA9 and CU27 are VTK cells 34, 28 and 29. Drawings go through corners and mid-side nodes only.

Arithmetic on fields and lists:

- `CHPOINT ± number` changes every component; so do `number / CHPOINT`, `CHPOINT ** number` and `number ** CHPOINT`. Points that `ELIM` merged keep their own values. A negative value to a power that is not an integer, or an overflow, is a `VALEUR` error, and nothing is assigned. An `ENTIER` as a power keeps all its digits, for numbers, lists and fields: `(-1.) ** 9007199254740993` is -1;
- `CHPOINT * CHPOINT` follows the notice: where one has the component `SCAL` alone, it multiplies every component of the other, and the result stands on such points only. No such point is an error. `/` wants the `SCAL` in the divisor. `F * G names1 names2 names3` gives component `names3(i)` from `names1(i)` of `F` and `names2(i)` of `G`, where both are known;
- `CHPOINT ** CHPOINT` is not in the notice: here both must have the same components on the same points;
- a `LISTENTI` with an `ENTIER` or a `LISTENTI` gives a `LISTENTI`, rounded as integers are; with a real or a `LISTREEL` it gives a `LISTREEL`. The notice prints `LISTENTI` for `FLOTTANT * LISTENTI`, against every other row: a `LISTREEL` is given. A number over a `LISTENTI` is not in the notice and is refused. Lengths must agree;
- a number is added to a `MCHAML` of one component only.

Colours, `ELEM`, `MANU`, `TASS`, `BRUI` and `OPTI`:

- `COUL` and `OPTI 'COUL'` take the 31 names of the palette, or `COUL` a number of it. `OPTI 'COUL'` colours the meshes built after it; elements swept from a coloured mesh keep its colours. `COUL` may follow the arguments of an operator that makes a mesh: `A DROI 3 B COUL VERT`;
- a mesh of several colours keeps that of each element through `ET`, `DIFF`, `INTE`, `UNIQ`, `INVE`, `ORIE`, `REGE`, `CHAN` (`TRI3`, `QUAD`, `QUAF`, `LINE`), sweeps, copies and `ELEM`, and names only those its elements have: a point given twice to `ET` keeps its first colour. `SAUV` then `REST`, and `FACE`, keep only the names of the colours there may be: `ELEM` by colour and the list `ELEM 'COUL'` are then refused, on that mesh and on any part of it, until `COUL` paints it. `TRAC` draws a mesh of several colours in the first name it holds;
- `ELEM` takes a type and a colour in any order, then a number or a `LISTENTI`, counted among the elements chosen. `'CONT'`, `'APPU'`, `'COMP'`, `'TYPE'` and the list `'COUL'` stand alone, as in the notice: a type or colour with them is an error. `'CONT' P` gives the first element that has `P` as a node, or else on which it lies, `'TOUS'` all of them. `'COMP' P1 P2` gives the piece of a line from `P1` to `P2`; a closed line is run its own way. Other branches may leave from `P1` or `P2`, but a branch between them, or another way round, is refused, whichever point comes first. The search in a `MCHAML` is refused;
- `MANU 'CHPO'` reads `'NATURE'` and `'TITRE'` anywhere and keeps neither. A POI1 support may name a point several times: `DISCRET` adds its values, otherwise they must agree. The number of components, when given, must be right;
- `TASS` changes no number and no object, which stderr says: it returns the points `ELIM` left, as POI1, those no object uses included;
- `BRUI 'BLAN'` draws the same series at each run, not those of Cast3M. `'UNIF' m a` goes from `m - a` to `m + a`: the notice only says "amplitude". `'EXPO'` has its standard deviation for mean. One value takes one term of the generator, so the last argument `n` gives what `n` more values before would have. A negative spread or skip is refused;
- `OPTI` keeps `'DEBU'` (0 or 1) and `'IMPI'` (0 to 2) for `VALE`, and checks `'NORM'` (two pairs of names and factors at most); none has any effect, `RESO` already scales its matrix. `'FOUR'` and `'PLAN' 'GENE'` stay refused;
- `REPETER` with a negative count runs until `QUITTER`; the counter of a loop is also known by the first seven letters of its label.

`INT_COMP` and the point of an element:

- `INT_COMP geo1 chpoint geo2` gives each component of the `CHPOINT` on every node of `geo2`, once each, under the same name, read through the shape functions of the `SEG`, `TRI`, `QUA`, `TET`, `PRI` or `CUB` elements of `geo1`, linear or quadratic. Each component with a value on `geo1` must have one on all its nodes;
- places are compared in the space of `OPTI DIME`: in dimension 2 only x and y count, so a surface built in 3D is read along z. A node must lie on an element of `geo1` within 1e-8 of its size (a little more when the coordinates are in doubt): nothing is extrapolated or projected;
- nodes of `geo1` that `ELIM` merged follow `REDU`. Where several elements hold a node they must give the same value, or the call is refused; so are a degenerate, folded or empty `geo1`, an empty `geo2` and non-finite numbers. The doubt of values and of coordinates goes to the result;
- `POIN mesh i n` is the `i`-th point of the `n`-th element.

No case has been compared with Cast3M itself yet. These conventions come from public knowledge of the language and may differ:

- an infix operator binds only the two operands around it: `ABS A - B` is `ABS (A - B)`;
- `A -1` is two objects, `A - 1` is a subtraction;
- `FORC` on a mesh shares the total equally between its points;
- beam `MOMZ` is `EI d2v/dx2`, and local y is horizontal unless `VECT` is given;
- bars report `EFFX` at two points per element;
- `OPTI MODE PLAN` alone means plane strain;
- `INVE` runs a line mesh from its other end and turns each surface element over around its first point; volumes are refused;
- `CERC` from the centre takes the shorter arc and refuses 180 degrees. When its ends are not as far from the centre, the radius goes evenly from the one to the other, both ends staying where they are; more than 0.1% apart is told on stderr and more than 1/16 (of the larger radius) is refused, though the notice sets no limit. Both bounds compare squares without rounding, give or take the last digit of each end seen from the centre, and are the same at every scale and, for coordinates held exactly, wherever the centre is. A `'ROTA'` of 360 degrees closes on its first point with `'ELIM'` and ends on a new point at the same place without it;
- `CER3` may take a line in the place of its first point, of its last one, or of both; with a line and one point it closes the line. It chains with `DROI` and `CERC`, and `TRAN` may follow it;
- `COUT` between two lines goes forward on the one whose next element has its middle first, by the length run so far, and takes the shorter diagonal when both come together. SEG3 lines give TRI6. The lines may share their starts, their ends or both, however they are cut; two single elements with the same ends hold no triangle and are refused. A triangle without area, folded back flat onto the one before, or a TRI6 whose curved side bends through it, is refused; in space, two lines given in opposite ways are not detected beyond that;
- `COUT mesh point` takes POI1, SEG2 and TRI3, as the notice says, and refuses QUA4 (there is no PYR5 here) and quadratic elements. Tetrahedra are listed with a positive volume. A flat element, or one that covers its neighbour, is refused, and so is a mesh whose elements all hold the point already;
- `BARY` counts points merged by `ELIM` once, in the whole mesh as in each element; the new point has the mean density;
- `PAVE` wants faces that share the points of their common sides: `ELIM` first if they were built apart. QUA8 faces give CU20. A CUB8 or CU20 whose Jacobian vanishes or changes sign anywhere is refused, as is any that `RIGI` would refuse at an integration point; the message names the first one;
- `POIN` on a `CHPOINT` takes one component; `'EGAL'` and `'DIFF'` without a tolerance compare exactly, `'COMPRIS'` includes both bounds in either order, `'ABS'` applies to the values only, and no match gives an empty mesh;
- `UNIQ` keeps the first occurrence; merged points count as one;
- `ORIE` with `'POINT'` turns each surface element so its normal faces the point (`'DIRECTION'`: the vector) and keeps its first point; a degenerate element, or one seen edge-on, is refused;
- `ORIE surface V` is `'DIRECTION' V`. `ORIE mesh` alone runs the lines of `OPTI DIME 1` towards increasing x, numbers the surfaces of `OPTI DIME 2` counterclockwise and the solids of `OPTI DIME 3` with a positive volume, and keeps the other elements. A degenerate element, one whose sign is within the doubt of its points, or a mesh with nothing to turn is refused. A concave quadrilateral or a tangled solid is not detected beyond the sign of its area or volume;
- `ELEM mesh 'TYPE'` lists the element types present, once each;
- `EXTR chpoint 'VALE' comp (GEO)` follows the points of `GEO`, giving 0 where the component is missing; without `GEO` it keeps the order the CHPOINT holds; an absent component is an error;
- `POSI item 'DANS' list` gives the 1-based position of the first match, 0 when there is none; a list of items (integers, reals, words, points) gives a list, and `'TOUS'` every position of one item. Reals match to 4 units of the last bit of the larger one, or within a positive absolute tolerance. Words of a `LISTMOTS` are compared without their trailing blanks, with their case unless `'NOCA'`; in a `MOT`, positions count characters. Meshes are of POI1, and points merged by `ELIM` match;
- `EXTR` of an `EVOLUTIO` takes `'ABSC'`, `'ORDO'`, `'COUR'` (a number, a `LISTENTI` or the name of a list), `'COUL'`, `'LEGX'` and `'LEGY'`; styles, marks and sizes are not kept. Of a `CHPOINT`, `'NATU'`, `'TITR'` and `'TYPE'` are refused: they are not kept. Of an `MCHAML` it also takes `'VALE' comp`, `'COMP'` and `'MAIL'`; of a `RIGIDITE`, `'MAIL'` (POI1; `'NOMU'`, `'MULT'`) and `'COMP'` (`'DUAL'`); of a `MMODEL`, `'MAIL'`;
- `EVOL 'CHPO' field (comp) line` takes SEG2 and SEG3 forming one line, open or closed, from its first end. The abscissa is the length along the nodes, so a curved SEG3 counts its two chords. A node without the component gives 0; a component that no node of the line holds is an error. `EVOL 'MANU'` reads a `LISTENTI` as reals, keeps no legend or drawing style, and refuses `LISTMOTS`;
- `VIDE` makes an empty `MAILLAGE`, `CHPOINT`, `MCHAML`, `RIGIDITE`, `LISTREEL`, `LISTENTI` or `LISTMOTS` (`'TYPE'*n` for several), and `VIDE object` says whether an object is empty; other types and subtypes are refused;
- `LIRE 'CSV'`: the file name is the word right after `'CSV'`, and options follow it; the separator is `;` unless `'SEPA'` gives one character; one LISTREEL per column, per line with `'LIGN'`; `'DEBU'` and `'FIN'` count physical lines from 1, blank ones included; blank lines are skipped and one trailing separator is allowed; numbers use a decimal point;
- `PRIN`: in the plane `SI11 >= SI22` and `SI33` is `SMZZ`, the stress across the thickness, unless `'TRID'` sorts all three; in space, and with `'TRID'`, `SI11 >= SI22 >= SI33`;
- `MANU 'CHML'` and `CHAN 'CHAM'` put values at the nodes of a mesh; with a model, also at one of its supports: `'NOEUD'` (the default), `'GRAVITE'` (the center), `'RIGIDITE'`, `'MASSE'` or `'STRESSES'`, at the points our own elements integrate with. These counts are ours: a bar has one point for its stiffness and shows its force twice under `'STRESSES'`, a beam has two and its two ends. Two models that share a part take one zone, and must have the same points there, at the same places: `BARR` and `POUT` on the same elements are refused under `'STRESSES'`, in either order;
- `MANU 'CHML'` takes a number, a `LOGIQUE` (`VRAI` is 1, `FAUX` 2) or a `LISTREEL`: one value for each point in turn or, after `'REPA'`, one for each element, starting again when the list is too short and refused when it is too long. `'TYPE'` and `'CONS'` are read and not kept, as is the subtype of `CHAN 'CHAM'`;
- a material may be made by either, but a property that varies inside an element is refused: our elements read one value each;
- `CHAN 'CHAM'` uses the shape functions of each element and refuses a node without one of the components, even if another field would count it as 0, and a shell temperature given with `TINF` or `TSUP`. `CHAN 'CHAM'` of an `MCHAML`, to change its support, is refused;
- `MANU 'RIGI' support names ('DUAL' names) terms` takes a `POINT` or a `MAILLAGE` whose elements all have the same shape, one `LISTMOTS` for all nodes (or equal ones for each, with as many after `'DUAL'` as before it), and the terms node after node: the whole matrix, its lower triangle, or one `LISTREEL` for each line, whole or up to the diagonal. Two terms that face each other must agree within 1e-10 of the larger of their two diagonal terms; `'QUEL'`, `'ANTI'`, `'DIAG'`, `'COLO'`, `'LIGN'` and a `CHPOINT` are not supported. Each dual must be the one of its unknown;
- `THET` counts from `TALP`, or `TREF` without it, or 0. `PASAPAS` counts from `TREF` only;
- `CHAN 'CHPO'` extrapolates point values to each element's nodes, then averages at each node;
- `MESS` prints reals with 15 significant digits;
- `IPOL` keeps the end values outside the list, and `PVEC` of one plane vector turns it by +90 degrees;
- `SORT 'VTK' mesh (chpoint ...) (mchaml ...) (name) ('FORM')`: a node or element a field does not cover is written as 0, and a cell takes the mean of its `MCHAML` points;
- `SORT 'CSV'` takes one curve (two columns, with a title line when the lists are named, to skip with `LIRE ... 'DEBU' 2`);
- the file name of a `SORT` is the word given, or the `OPTI 'SORT'` name; `.vtk` or `.csv` is added when missing (`'NAS'`: see above); an option of `SORT` is read only in full (`'FORM'`/`'FORMATE'`, `'BINA'`/`'BINAIRE'`, `'SEPA'`/`'SEPARATEUR'`, any case), and a name ending in `/` or `.` is refused. Drawings are `<name>_001.svg`, `_002`, ... (`trace` without a name) and replace files of that name;
- in `MODE AXIS`, `DEFO` and `VECT` read `UR UZ` and `FR FZ`;
- `DEFO` without a scale draws the largest displacement as a tenth of the mesh; 3D is seen from the (1, 1, 1) corner, without a choice of viewpoint;
- `CHAN 'NOEUD'` fits the functions of the linear element to the Gauss values by least squares;
- a positive `PRES` pushes into the solid;
- `OPTI 'ERRE' 'IGNORE'` prints the error and goes on with the next instruction; `CONTROLE` acts like `NORMAL`;
- `SURF` has its own mesher: areas and lines match, inner points do not, and a QUA4 surface may keep some TRI3;
- an element whose mapping vanishes or turns over at a node or a Gauss point is refused: this excludes concave or collapsed QUA4, and mid-side nodes at a quarter of their side;
- no operator returns a CHPOINT with two components of the same name: it stops instead;
- `COTE` knows the sides of `DALL`, `TRAN`, `ROTA` and `REGL` surfaces only;
- `SI`, `REPETER` and `DEBPROC` blocks must nest: a `FINSI` inside a loop cannot close a `SI` opened before it. The error names both opening lines. A `FINSI` with no `SI` open at all does nothing and is told once on stderr;
- `PASAPAS` in heat uses `RELAXATION_THETA` 0.5 unless given (0.5 to 1); Cast3M may default to the implicit scheme, 1;
- `MODE 'DIFFUSION'`: `primal` has one or two capital letters or digits, `CO` by default; `dual` has up to four, `Q` then `primal` by default. Blanks around a name are dropped (`'CO  '`), lower case is refused. Names of other unknowns, efforts and kinds of `CHAR` are refused. A name keeps the same flux for the whole run, and `BLOQ` or `RELA` knows a species only after its `MODE`. `'ADVECTION'`, `'ORTHOTROPE'` and `'ANISOTROPE'` stop with `NON SUPPORTE`;
- the flux is `-KD GRAD(primal)` and the storage `CDIF d(primal)/dt`: with `KD = K` and `CDIF = RHO C` the results are those of heat. Species do not act on each other, nor on temperature: each is solved alone;
- `FLUX` takes a side that belongs to every species of the model it is given; give it the model of one species to feed that one;
- `PASAPAS` for species uses `BLOCAGES_DIFFUSIONS`, `CONCENTRATIONS` and `RELAXATION_THETA` 1 unless given. With heat in the same table and no `RELAXATION_THETA`, each keeps its own default. `CHAR` drives them by `'CIMP'` (imposed values) and by the name of the flux. `CTOL` is checked and changes nothing: each step is linear. `CONDUCTIVITE_CONSTANTE` and `CAPACITE_CONSTANTE` are matrices of elements added to those of the model, for heat as well;
- `REACTIONS_DIFFUSIONS . i` is what the supports bring per unit of time over step `i`, positive when it comes in, so that times the step it closes the balance of the species; entry 0 is zero;
- the values imposed at the first time hold from that time on. `CONCENTRATIONS . 0` is given back with them, whatever it said at those points: the first step starts from that field, and its balance is only true from it. `TEMPERATURES . 0` stays as given;
- `PASAPAS` refuses a table where an entry of results is the table itself, or the same table as another entry of results;
- `PASAPAS` treats step 0 as a zero state, refuses a table entry it does not know, and does not couple heat and mechanics;
- in a mechanical `PASAPAS`, a temperature loading only causes thermal expansion;
- `PARFAIT` yields at `SIGY` > 0. `CINEMATIQUE` adds Prager hardening: the backstress is 2/3 `H` times the plastic strain, so uniaxial stress is `SIGY + H ep`, `H` >= 0, and reverse yield comes at the largest stress less `2 SIGY`. Both refuse a `TRAC` curve;
- a `TRAC` curve starts at the origin, keeps its last stress beyond its last point, and its first slope must match `YOUN` within 0.1 %; two curves on one element are refused;
- `MASS` is the consistent matrix; beams include the rotary inertia of their sections, and `INRY + INRZ` for spin;
- `VIBR` always returns a `BASE_MODALE` table, with or without `TBAS`; its `MODES` table also holds `SOUSTYPE` and `MAILLAGE`; mode shapes have a largest displacement of 1;
- `SOUR` on lines is per unit of length, without the section;
- in `MODE AXIS`, x is the radius and y the axis; forces, reactions, masses and heat flows are totals over the full turn; unknowns are `UR` and `UZ`, stresses `SMRR SMZZ SMTT SMRZ`; elements beyond the axis or across it are refused, also by `PRES`, even when only a curved side crosses between its nodes; touching it is allowed; `BARR`, `POUT`, `TIMO` and `COQ4` are refused there. `COQ2` adds the rotation `RT` and its moment `MT`, about the hoop direction, from z towards r: `ROTA`, `BLOQ 'RT'` and `MOME 'MT'` are for it. `RT` and `MT` can no longer name a species. A file from before may hold one of these names: that species still works, also beside a `COQ2` in revolution. `BLOQ 'RT'`, `RELA` and `MOME` then mean the rotation where the matrix or the model has `COQ2`, and the species elsewhere. One problem of both is refused. `REAC` of a `BLOQ` alone, for a displacement read from a file, may ask for the whole matrix;
- `TIMO` needs `SECY` (and `SECZ` in 3D), the shear areas along local y and z. Its element is exact between nodal loads. `POUT` refuses these properties rather than ignore them;
- `ORTHOTROPE` needs `DIRECTION v` then `PARALLELE`, `PERPENDICULAIRE` or `INCLINE angle` (degrees, counterclockwise from `v`), or two vectors and `PARALLELE` in 3D. `NU12` is the contraction along 2 under a traction along 1. Plane stress needs only `YG1 YG2 NU12 G12`. No plasticity nor thermal expansion;
- `ORTHOTROPE` on shells (`DKT`, `COQ3`, `COQ4`, `COQ2`) needs `DIRECTION v` and optionally `PARALLELE` (the default), `PERPENDICULAIRE` or `INCLINE angle (p)`. Each element projects `v` on its plane; a second vector is ignored. The angle turns about the normal of the element, or about the side `p` points to. `v` within 1 degree of the normal is refused, and so is a missing `DIRECTION`: the notice gives no axes by default. `V1X` to `V2Z` of the `MCHAML` are the axes found, element by element. Give one `MATE` to each model when shells are mixed with solids;
- these shells read `YG1 YG2 NU12 G12`, and `COQ4` also `G13` and `G23`, both required, as the notice gives them no default. `1 - NU12 NU21` must be over 1e-12, with `NU21 = NU12 YG2 / YG1`: it is compared without rounding, whatever the size of the moduli. `RIGI` and `SIGM` refuse a material with a name that is no property (`'ZZZZ'`), or with `G13` or `G23` on a thin shell. A shell has no stress across its thickness, so `YG3`, `NU13` and `NU23` are refused, and so is thermal expansion (`ALP1`, `ALP2`, `THET`). The rotation about the normal has a stiffness of 1e-6 of `G12`;
- in an orthotropic `COQ2`, axis 1 is along the line (`PARALLELE`) or across it (`PERPENDICULAIRE`): along z in the plane, along the hoop in revolution. An oblique one is refused, as the shell could not twist. With `Ea` and `Eb` along and across, `PLAN CONT` has no stress across (`N11 = h Ea e`), `PLAN DEFO` no strain across (`N11 = h Ea e / (1 - NU12 NU21)`), and `AXIS` couples the line and the hoop. `G12` is not needed there;
- `COQ4` is flat (a warped element is refused) and elastic. Local axis 1 joins the middles of sides 4-1 and 2-3, so `N11` to `V2` follow each element. The rotation about the normal has a stiffness of 1e-6 of the shear one. `PRES` does not act on it yet;
- `DKT` and `COQ3` are flat `TRI3` in 3D, `COQ2` is a straight `SEG2` in 2D: elastic, without transverse shear, of thickness `EPAI`. Axis 1 goes from the first node to the second and the normal follows from the order of the nodes: by the right-hand rule on a triangle, 90 degrees counterclockwise from axis 1 on a line. `PLASTIQUE` is refused;
- `DKT` and `COQ3` have the same stiffness: constant membrane strain, discrete Kirchhoff bending, and the rotation about the normal tied as in `COQ4`. `SIGM` gives `N11 N22 N12 M11 M22 M12` at the three points that integrate the stiffness, so that `BSIG` of these stresses gives back `K u`, but for the small stiffness of the rotation about the normal, which has no stress. `COQ3` only differs in refusing `EXCE` and `INTEGRE`;
- `COQ2` gives `N11 NZZ M11 MZZ` in plane problems and `N11 N22 M11 M22` in revolution, 2 being the hoop, at three points. `DIM3` is its width in plane stress, 1 by default; results stay per unit of width;
- a moment is positive when it stretches the side the normal points to in `DKT`, `COQ3` and `COQ4`. In `COQ2` it is positive when it stretches the other side, `M11 = D w''` for `w` along the normal, as `MOMZ` of a beam;
- `EXCE`, for `DKT` and `COQ2`, is how far the mean surface lies from the nodes along the normal; results are about the mean surface. `COQ3` refuses it. `INTEGRE n` is accepted with `DKT` and changes nothing while the shell is elastic;
- `PRES 'COQU' model p 'NORM'` pushes along the normal for `p` > 0. In 3D, a vector or `'POIN' p` in place of `'NORM'` only chooses the side: the pressure stays normal to each element, and a direction within 1 degree of its plane is refused. `p` is a number or a `CHPOINT` of one component; give `MATE` too where `DIM3` counts. `COQ4` is refused. A nodal force or moment that no real holds is refused; so is the stiffness of a shell whose size has a square, or the inverse of one, that no real holds;
- a `RELA` between two meshes ties their points in order, and both need as many points. The reaction of a relation is its multiplier times each factor;
- `MAXI` keeps the unknown below the `DEPI` value, `MINI` above it, 0 when none is given.

## Precision

`RESO` uses a banded LU factorisation with partial pivoting. It also solves a problem with the same matrix and a known answer: above a measured error of 1e-6 it warns, above 1e-2 it refuses to answer. Beams lose digits as the mesh is refined, so a 2 m cantilever warns from about 500 elements and is refused at 10,000.

Once that band would take more than about a second or 200 MB, a system without relations nor one-sided supports, that is symmetric and positive definite, goes to a sparse `L D L^T` factorisation instead, in an order found by cutting the structure in two again and again. Three things differ there:

- the matrix is refused unless every pivot is positive, and the measured error is the rounding unit times the sum of the diagonal of the inverse, computed for every unknown and raised by what rounding may have done to it. No motion can hide from it; it may warn or refuse where the band, which tries one known answer, would not;
- the scales and sums that the matrix goes through keep twice the digits of a real, and so does the residual, which is under 1e-10 of the loads or `RESO` refuses. The answer is not corrected to 1e-26: what is left counts in the uncertainty of each value;
- a matrix whose solution would hold more than 5 GB at once is refused with `VALEUR` before that memory is reserved: factors, fronts and inverses of all branches done at the same time. 163,000 unknowns of a solid need 3.4 GB there, 4.6 GB in all.

A matrix that is not positive definite goes back to the band, or is refused when that band would pass 8 GB. So does one that would only be solved with a warning, or whose inverse rounding leaves without a useful bound, while its band stays under 1 GB and some twenty seconds of work; beyond, the latter is refused.

`PASAPAS` keeps displacements with twice the digits of a real, so a very stiff part next to a soft one still balances. It stops when each free unknown is balanced to 1e-9 of its own load and element forces. Free nodes linked without crossing a support form a group, counted from its stiffest support: a rigid translation of any size changes nothing, and forces between supports never excuse a node. When rounding hides whether a node is balanced, it refuses with `precision insuffisante`. In plane strain, plastic QUA4 lock and may carry more than the limit load: prefer QUA8.

`VIBR` counts the eigenvalues on both sides of its answer, so it does not skip a mode silently. It warns when two ways of computing a frequency disagree, and refuses when rounding could hide one: a 4 m beam warns at 2,000 elements and is refused at 5,000. Modes of a repeated frequency found by two separate searches may not be orthogonal to each other.

Relations add one equation each and are met to rounding. Relations that repeat each other are refused, except multiples of one another, which count as one with the tightest bound. Two relations whose factors differ by more than rounding stay distinct, and what sets them apart is solved with twice the digits of a real: nearly proportional ones may fix a point far from what each alone would give. Their reactions are then huge and opposite. `U` and the fields made from it (`REAC`, `ET`, `+`, `-`, `*`, `/`, `COLI`, `EXCO`, `RESU`, `PSCA`, `ABS`…) are not rounded, so these reactions add up right, together or one by one, and can be used as loads. A decimal of the script of 15 digits at most is the number it writes, in a factor, a list or a curve: `0.1` is a tenth, so `(R * 0.1) - (R / 10.)` is zero. A number that the script computes keeps a bound of its error instead, even when it prints like a decimal. Every solution of `RESO` by the band is corrected until its error is about 1e-26 of the answer, with or without relations, so 1 N added to a reaction of 1e17 N is still there after the reaction is cancelled. Each value also carries how far it is from being known, through every operation: a number that the script computed, such as `(1. / 3.)`, a function (`IPOL`, `SIN`), an assembled load (`PRES`, `BSIG`) or a result of `PASAPAS` has the rounding of a real. Each value remembers the smallest number written by the script that acts on it too, even on another node. A sum, `REAC`, `RESO` or `PASAPAS` refuses with `precision insuffisante` when the unknown part would hide it. Errors are added in size, never by sign: `RESO` bounds what each uncertain load may do on its own, and what it may do to a stop. It may so refuse an answer that would come out right. `PASAPAS` judges its displacements in the same way, with what is left of the balance. Numbers taken out by `EXTR`, `'VALE'` included, have the rounding of a real. A decimal read by `LIRE` counts as one the script writes, and `MESU` gives a computed number. A force that `REAC` gives back is judged beside the whole force on its point, so a component that symmetry makes zero is given with its rounding. Imposed values (`DEPI`, `DIMP`, `TIMP`), knots of curves, factors of relations, temperatures and pressures carry their error in the same way, into motions, reactions, stresses and the state of the stops. A relation is made of the reals its numbers round to, so `RELA 0.1 UX A` held at `0.1` gives 1: one rounding of its factors or of its value is not followed. Nor is the error of a stiffness or of a time step, so a material constant known to less than a millionth is refused. Coordinates of meshes are taken as they are. After solving, each relation is checked as it was written, and `RESO` refuses with `precision insuffisante` when one is not met or when a displacement stays undecided. One-sided supports are found by trial: many at once, then one at a time by a method whose energy always rises. Every answer is checked: no stop crossed, none pulling, each judged by the rounding of its own force and gap, so a large load elsewhere hides nothing. Imposed values and gaps are compared to one unit in the last place of each, however far from zero they are. A structure held by its stops alone is solved when they hold it, and refused when it can still move.

## Checks

```sh
blood test                    # lexer, parser, runtime, solver, elements
./scripts/run_cases.py        # every script under cases/ on the native binary
./scripts/fuzz.py             # mutated scripts must never crash the binary
./tests/check_paths.py        # 2,000 reactions of up to 1e17 cancelled in every way, then solved again, against exact fractions
./tests/check_decimals.py     # 3,000 cases of one factor written in many ways, and of errors that must not cancel
./tests/check_imposed.py     # 3,000 bars whose imposed values, factors, loads or knots lost digits, against exact fractions
./tests/check_relations.py    # 2,500 random sets of relations, on straight and leaning bars, against exact fractions
./tests/test_persist_fifo.py  # SAUV and REST never open a FIFO
./tests/check_stops.py        # contact conditions on 2,000 random beams, most next to forces of 1e11
```
