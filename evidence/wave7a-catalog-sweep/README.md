# Wave 7A: black-box sweep of the Cast3M 2026 catalogue

12 `verification_Cast3M/` decks and 1,533 `dgibi/` decks, run unmodified and
read-only from an external resource that stays outside this repository. No deck,
notice or data file is stored here: only file names, hashes, counts and redacted
error classes. The binary is built from `src/` at `46575bb`; `commit` below is
the runner that produced these numbers, whose `src/` is identical.

```bash
blood build -o build/gibiane-blood
python3 -B harness/run_catalog_sweep.py --blood-bin build/gibiane-blood \
  --catalog-dir <external-catalogue> --out-dir <directory-outside-the-catalogue>
```

How to read it:

- A blocker is the **first** error of a deck. Removing it shows the next one, so
  a count is an upper bound on the decks that one fix unblocks.
- A diagnostic printed with exit 0 (`OPTI ERRE IGNORE`) counts as `ERROR`. The
  blocker is the first diagnostic; `erre_fired` looks at all of them.
- `has_internal_test` means `ERRE` or `ERREUR` is called, not merely passed as
  an argument, before the `FIN;` that ends the script.
- `test_present_reached_end` is static and dynamic: such a test, a `FIN;`
  statement, and a run without any diagnostic. It does not prove that the
  `ERRE` branch was evaluated, nor that any number matches Cast3M.
- Error classes are rebuilt from the message literals of `src/*.blood`. A value
  taken from a deck is shown only if it is a public Gibiane word (operator,
  notice name or listed keyword; cut to 4 characters beyond 8). Other values
  are `…`, numbers `N`, unknown messages `diagnostic non reconnu`, and crash
  output is dropped.
- Decks run one at a time in their own sandbox: a file written by `test_sauv`
  is not available to `test_rest`.

- Binary SHA-256: `455f5f110b616bfcf86e19b52d3fd0b4f6421b5a6d8da88b8734adc2af8aff0e`; commit `53a32b06a446918e022afa29979c8461e71e0aa4`
- Started 2026-12-25T09:56:53+00:00; wall 19.6 s; 3 workers; 2048 MiB address space per deck
- Mounts: bwrap --unshare-net; read-only /usr, binary (/blood), one deck (/deck/NAME) and /data (the catalogue's divers/); writable disposable /work, --out-dir /work/out
- Deck hashes matching the catalogue's SHA256SUMS: 1545/1545
- Oracle: **BLOCKED** (`NO_ORACLE_MACOS_ARM64`), no Cast3M execution. `EXECUTED_NO_ERROR` and the self-assertion register are not compatibility evidence.

## verification_Cast3M (12 decks, timeout 30 s)

### Execution

| Status | Decks |
|---|---:|
| EXECUTED_NO_ERROR | 1 |
| ERROR | 11 |
| TIMEOUT | 0 |
| CRASH | 0 |

### Self-assertions (not a Cast3M validation)

| Measure | Decks |
|---|---:|
| has_internal_test | 7 |
| no_internal_test | 5 |
| erre_fired | 0 |
| test_present_reached_end | 0 |

### Oracle

| Status | Decks |
|---|---:|
| BLOCKED | 12 |

### Top first blockers

| # | Decks | Class | Message |
|---:|---:|---|---|
| 1 | 1 | ENTREE-SORTIE | REST : fichier absent du repertoire de donnees : '…' |
| 2 | 1 | NON SUPPORTE | CHAN : option 'CHAM' (disponibles : POI1, TRI3, QUAD, LINE, NOEUD, CHPO, COMP) |
| 3 | 1 | NON SUPPORTE | MATE : propriete 'TALP' |
| 4 | 1 | NON SUPPORTE | MODE : modele ou element 'NON_…' |
| 5 | 1 | NON SUPPORTE | MODE : modele ou element 'PARFAIT' |
| 6 | 1 | NON SUPPORTE | OPTI : option 'ASSI' |
| 7 | 1 | NON SUPPORTE | OPTI : type d'element 'POLY' |
| 8 | 1 | NON SUPPORTE | CERC : decoupage a densite variable (DINI/DFIN) |
| 9 | 1 | OPERATEUR INCONNU | 'COLL' n'est ni un operateur, ni une procedure, ni un objet connu |
| 10 | 1 | OPERATEUR INCONNU | 'OBTE' n'est ni un operateur, ni une procedure, ni un objet connu |
| 11 | 1 | OPERATEUR INCONNU | 'VENV' n'est ni un operateur, ni une procedure, ni un objet connu |

### CRASH

None.

### TIMEOUT

None.

### EXECUTED_NO_ERROR

- `test_trac.dgibi`

## dgibi (1533 decks, timeout 10 s)

### Execution

| Status | Decks |
|---|---:|
| EXECUTED_NO_ERROR | 27 |
| ERROR | 1506 |
| TIMEOUT | 0 |
| CRASH | 0 |

### Self-assertions (not a Cast3M validation)

| Measure | Decks |
|---|---:|
| has_internal_test | 1317 |
| no_internal_test | 216 |
| erre_fired | 1 |
| test_present_reached_end | 8 |

### Oracle

| Status | Decks |
|---|---:|
| BLOCKED | 1533 |

### Top first blockers

| # | Decks | Class | Message |
|---:|---:|---|---|
| 1 | 85 | NON SUPPORTE | CHAN : option 'QUAF' (disponibles : POI1, TRI3, QUAD, LINE, NOEUD, CHPO, COMP) |
| 2 | 84 | NON SUPPORTE | MODE : modele ou element 'EULER' |
| 3 | 64 | NON SUPPORTE | DROI : decoupage a densite variable (DINI/DFIN) |
| 4 | 41 | OPERATEUR INCONNU | 'VENV' n'est ni un operateur, ni une procedure, ni un objet connu |
| 5 | 40 | NON SUPPORTE | MODE : modele ou element 'VISC…' |
| 6 | 34 | NON SUPPORTE | D : decoupage a densite variable (DINI/DFIN) |
| 7 | 33 | OPERATEUR INCONNU | 'MOT' n'est ni un operateur, ni une procedure, ni un objet connu |
| 8 | 31 | NON SUPPORTE | ORIE : orientation sans 'POINT' ni 'DIRECTION' |
| 9 | 24 | NON SUPPORTE | MODE : modele ou element 'FLUAGE' |
| 10 | 24 | OPERATEUR INCONNU | 'VARI' n'est ni un operateur, ni une procedure, ni un objet connu |
| 11 | 23 | OPERATEUR INCONNU | 'EXEC' n'est ni un operateur, ni une procedure, ni un objet connu |
| 12 | 22 | NON SUPPORTE | VALE : option 'MODE' |
| 13 | 22 | OPERATEUR INCONNU | 'BRUI' n'est ni un operateur, ni une procedure, ni un objet connu |
| 14 | 22 | SYNTAXE | indice de table attendu apres le point |
| 15 | 20 | NON SUPPORTE | VALE : option 'TRAC' |
| 16 | 20 | SYNTAXE | operande manquant avant '>' |
| 17 | 19 | NON SUPPORTE | MODE : modele ou element 'DIFF…' |
| 18 | 18 | OPERATEUR INCONNU | 'COMM' n'est ni un operateur, ni une procedure, ni un objet connu |
| 19 | 17 | NON SUPPORTE | OPTI : mode de calcul 'FOUR' |
| 20 | 16 | TYPE | COOR : numero de coordonnee attendu pour un MAILLAGE |
| 21 | 14 | NON SUPPORTE | MODE : modele ou element 'ENDO…' |
| 22 | 14 | NON SUPPORTE | OPTI : option 'DEBU' |
| 23 | 14 | OPERATEUR INCONNU | '*' n'est ni un operateur, ni une procedure, ni un objet connu |
| 24 | 14 | OPERATEUR INCONNU | 'DOMA' n'est ni un operateur, ni une procedure, ni un objet connu |
| 25 | 14 | SYNTAXE | operande manquant avant '*' |
| 26 | 14 | SYNTAXE | operande manquant avant '**' |
| 27 | 14 | SYNTAXE | caractere inattendu (octet 194) |
| 28 | 13 | NON SUPPORTE | MODE : modele ou element 'PARFAIT' |
| 29 | 12 | NON SUPPORTE | VOLU : volume libre dans une enveloppe (disponibles : TRAN, ROTA, ou une seconde surface) |
| 30 | 12 | OPERATEUR INCONNU | 'COUT' n'est ni un operateur, ni une procedure, ni un objet connu |

### CRASH

None.

### TIMEOUT

None.

### EXECUTED_NO_ERROR

- `ET_LISTMOTS.dgibi`
- `Pres_Mass.dgibi`
- `acqulatb.dgibi`
- `drx_grd_defo_cisail_elplas2.dgibi`
- `dvispassi3.dgibi`
- `dvispassic.dgibi`
- `dyna9.dgibi`
- `elas12.dgibi`
- `elas18.dgibi`
- `huittra3d.dgibi`
- `hy2.dgibi`
- `inj.dgibi`
- `injxx.dgibi`
- `konv_impl2ord.dgibi`
- `konv_impl2ord2.dgibi`
- `konv_impl2ord_murs.dgibi`
- `mrsl_bcn.dgibi`
- `relaunil.dgibi`
- `stationary_discontinuity.dgibi`
- `stationary_shock.dgibi`
- `tasse.dgibi`
- `ther2.dgibi`
- `ther8.dgibi`
- `trkg.dgibi`
- `tube_multi_ther.dgibi`
- `tube_scalpass_multi.dgibi`
- `ucanal_data.dgibi`
