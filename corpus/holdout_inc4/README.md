# Increment 4 holdout corpus

16 decks written before increment 4 was developed: 13 positive, 3 negative.
They cover `MODE AXIS`, `TIMO`, `ORTHOTROPE`, `COQ4`, `RELA` and `BLOQ 'MAXI'`.
Do not edit a deck or a tolerance to make an engine pass. If Cast3M later
contradicts a syntax or a convention, fix the generator and say why.

```sh
python3 -B scripts/gen_inc4_corpus.py                      # regenerate
python3 -B -m unittest tests/test_inc4_corpus.py           # references
blood build -o build/gibiane-blood
python3 -B harness/run_suite.py --manifest corpus/holdout_inc4/manifest.json \
    --blood build/gibiane-blood --cast3m scripts/run_cast3m_isolated.sh
```

The manifest is separate on purpose. `--all-manifests` does not load it.
Exit status 2 means no failure but some `BLOCKED` comparison, 1 means a failure.

## Tolerances

Set before any engine could solve the decks. The rule is
`|x - ref| <= max(atol, rtol*|ref|)`.

- Exact discrete solutions (uniform stress, pure moment, two-node constraint
  problems): `rtol = 1e-4`, the `MESS` print rounding.
- Zero references: `atol = 1e-6` times the case's own scale.
- External pressure cylinder: `rtol = 2.5e-3` on a 160x8 mesh, where the
  discrete error stays below half of it (see below).
- Three-point `TIMO` beam: `rtol = 2e-3`. A two-node element with reduced shear
  integration errs by `1/(4n^2) = 6.3e-4` for n = 20 per half span.
- `COQ4` twist: `rtol = 2h/a = 2e-2` for the shear boundary layer at free edges,
  which Kirchhoff theory ignores.

## Derivations

All units are SI.

### MODE AXIS

- `inc4_axis_solid_tension`: solid cylinder, radius R, height H, traction s.
  `srr = stt = 0`, so `ur = -nu*s*r/E`, `uz = s*z/E`, `ur(0) = 0`. The base
  reaction is `-s*pi*R^2`, with forces taken over the full circle.
- `inc4_axis_cylinder_external`: `sr = A - B/r^2`, `st = A + B/r^2`.
  `sr(ri) = 0` and `sr(ro) = -p` give `A = -p*ro^2/(ro^2-ri^2)`, `B = A*ri^2`.
  With `sz = 0`: `ur = ((1-nu)*A*r + (1+nu)*B/r)/E`, `uz = -2*nu*A*z/E`.

  Why the mesh is this fine. A bilinear element has `ur` linear in `r`, so it
  cannot hold the `B/r` term: `err + ett` is not constant inside an element as
  it is in the exact field. The leftover axial stress shows up in `uz`, most
  where `B/r^2` is largest, at `r = ri`. The probe `UZ` stays there, at the
  hardest point. Error on that value, from the test's own QUA4 solve:

  | mesh | error on `UZ(ri, H)` |
  |---|---|
  | 40x2 | 0.610 % (over the 0.250 % allowed) |
  | 80x4 | 0.203 % |
  | 160x8 | 0.064 % |

  The first version of this deck used 40x2 and was wrong to claim
  `(dr/ri)^2` as a bound for `uz`. The review caught it. The tolerance is
  unchanged and only the mesh moved.

### TIMO

- `inc4_timo_three_point_xz`: `w = F*L^3/(48*E*Iy) + F*L/(4*G*SECZ)`, end
  rotations `-+F*L^2/(16*E*Iy)` with `RY = -dw/dx`, reactions `-F/2`.
  `SECY` differs from `SECZ`, so swapping them or dropping shear fails.
- `inc4_timo_moment_torsion`: beam along Y. A tip moment gives no shear force:
  `w = M*L^2/(2*E*Iy)`, `rx = M*L/(E*Iy)`. Torque: `ry = T*L/(G*J)`.

### ORTHOTROPE

Compliance in material axes: `S11 = 1/E1`, `S22 = 1/E2`, `S33 = 1/E3`,
`S12 = -nu12/E1`, `S13 = -nu13/E1`, `S23 = -nu23/E2`, `S66 = 1/G12`.

- `inc4_ortho_off_axis`: stress `sx` rotated into material axes, strained, and
  rotated back. The supports are isostatic, so `u = ex*x + gxy*y`, `v = ey*y`.
- `inc4_ortho_isotropic_limit`: control. Isotropic constants entered as
  `ORTHOTROPE` at 37 degrees must give the isotropic answer and no shear.
- `inc4_ortho_plane_strain`: axis 1 along Y, load along axis 2. `ez = 0` gives
  `s3 = nu23*s*E3/E2`, then `ex = s/E2 - nu23*s3/E2` and
  `ey = -nu12*s/E1 - nu13*s3/E1`.

### COQ4

- `inc4_coq4_tilted_membrane`: a strip at 35 degrees about Y. The stretch
  `s*L/E` projects on X and Z, the width contracts by `nu*s*b/E`.
- `inc4_coq4_corner_twist`: three corners held, force P on the fourth gives a
  uniform twisting moment `P/2`. `w = k*x*y`, `k = 3P/(G*h^3)`.

### RELA

- `inc4_rela_offset_ratio`: `u2 - 2*u4 = d` between two bar tips, load F on
  the first. Equilibrium with a multiplier gives
  `u4 = (F - k1*d)/(2*k1 + k2/2)`, `u2 = 2*u4 + d`.
- `inc4_rela_slider_45`: `ux = uy` at one node: `u = F/(kx+ky)`.

### BLOQ 'MAXI'

- `inc4_maxi_open_stop`: control. The same stop stays open under `+F`
  (`u = F*L/(EA)`, half the gap) and under `-F`. Its reaction is zero.
- `inc4_maxi_two_stops`: two equal spans, both stops closed. `u2 = g2`,
  `u3 = g3`, reactions `-k*g2`, `-k*(g3-2*g2)`, `-(F - k*(g3-g2))`.

### Negative decks

`MODE COQ4` on lines, `MODE TIMO` on a surface, `MODE AXIS` in 3D. The harness
accepts any Gibiane error, so an engine that lacks the feature passes them too.
Read them only together with the positive cases of the same feature.

## Unverified until Cast3M runs them

The oracle is `BLOCKED` (see `oracle/ORACLE_STATUS.md`), so none of this is
compatibility evidence. Open points:

- component names `UR`, `UZ`, `FZ`, `RX`, `RY`, `MX`, `MY`;
- `PRES 'MASS'` sign, and axisymmetric forces over `2*pi` radians;
- `TIMO`: `VECT` gives local Oy, `SECY` and `SECZ` are shear areas;
- `ORTHOTROPE`: `DIRECTION ... 'PARALLELE'` and the `NU13` and `NU23`
  conventions above;
- the sign of reactions, `DEPI` on a `RELA` or a unilateral blocking;
- `MAXI (RESU ...) 'AVEC' (MOTS 'FZ')`;
- whether Cast3M raises an error for each negative deck.

## Baseline on Blood before increment 4

Engine sources of main `7e1bcad`, Blood 0.0.22, one repeat, run on the corpus
commit `f3801a7`. Evidence: `evidence/holdout-inc4/20261224T201304Z-tl8imbco/`.
The older run beside it used the 40x2 ring and is superseded.

| Cases | Result on Blood | First diagnostic |
|---|---|---|
| 2 `AXIS` | FAIL | `NON SUPPORTE`: mode de calcul 'AXIS' |
| 2 `TIMO` | FAIL | `NON SUPPORTE`: 'TIMO' |
| 3 `ORTHOTROPE` | FAIL | `NON SUPPORTE`: 'ORTHOTROPE' |
| 2 `COQ4` | FAIL | `NON SUPPORTE`: 'COQ4' |
| 2 `RELA` | FAIL | `OPERATEUR INCONNU`: 'RELA' |
| 2 `BLOQ 'MAXI'` | FAIL | `VALEUR`: inconnue 'MAXI' |
| 3 negative | PASS, vacuous | the feature itself is refused |

Cast3M: `BLOCKED` on all 16 (the isolated runner exits 77).
Lines after the first diagnostic of each positive deck are still unexercised.
