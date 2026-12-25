# Third-party open-source `.dgibi` sources and metadata inventory

Status: Wave 1 (`W1-sources`) catalog, 2026-12-24. Machine-readable form: `corpus/third_party_catalog.json`.

Access rules applied: metadata/API checks only (no cloning, no source-code reading, no CEA implementation source, no competing Rust implementation inspection, no 403/CAPTCHA/login bypass). All HTTP statuses below were recorded from scripted GET on 2026-12-24.

## Catalogued third-party sources

| ID | License (verified) | HTTP | `.dgibi` count | Domains covered | Link |
|---|---|---:|---:|---|---|
| `zenodo-cradis` | CC-BY-4.0 (`zenodo` API) | 200 | 1 | fracture, XFEM, crack-tip plasticity, dislocation coupling | [Zenodo 8207501](https://zenodo.org/records/8207501) (DOI 10.5281/zenodo.8207501) |
| `zenodo-laje-cast3m` | CC-BY-4.0 (`zenodo` API) | 200 | 1 | slabs/plates, didactic modeling | [Zenodo 16934400](https://zenodo.org/records/16934400) (DOI 10.5281/zenodo.16934400) |
| `github-pleiades-cast3m-components` | GPL-3.0 (GitHub API/license file) | 200 | 80 | linear/small-strain, plasticity, finite strain/hyperelasticity, contact/friction, CZM, 1-D pipes | [thelfer/Pleiades-Cast3M-components](https://github.com/thelfer/Pleiades-Cast3M-components) |
| `github-fz-cast3m` | BSD-3-Clause | 200 | 3 | beams, linear elasticity, parametric scripts | [Funz/fz-Cast3M](https://github.com/Funz/fz-Cast3M) |
| `github-kd-railway` | CC0-1.0 | 200 | 4 | modal dynamics, time-history dynamics, railway bridge | [lekhuong/KD-Railway](https://github.com/lekhuong/KD-Railway) |
| `github-dem-crack-mesher` | MIT | 200 | 4 | meshing, crack-surface reconstruction, CFD geometry | [onajjar/dem-crack-surface-mesher](https://github.com/onajjar/dem-crack-surface-mesher) |
| `github-ms207` | GPL-3.0 | 200 | 2 | plates in tension, linear elasticity, cross-code check | [baristelmen/ms207](https://github.com/baristelmen/ms207) |
| `github-tfel` | GPL-3.0 + CeCILL-A/legacy `COPYING` (GitHub reports Other; verify per-file) | 200 | 15 | nonlinear behaviour laws, plasticity, creep, hyperelasticity, finite strain, 3-D pipes, UMAT | [thelfer/tfel](https://github.com/thelfer/tfel) |

Total catalogued `.dgibi` files: **110** across 8 sources. Zenodo file download URLs returned HTTP 200; no files were downloaded into the repository.

DOMAIN coverage is intentionally sparse where no explicit-license third-party source was found:
- **Domain coverage present**: linear elasticity, beams/plates/slabs, nonlinear/plasticity, dynamics, contact, meshing, fracture/CZM, pipes.
- **Thermal gap**: no explicit-license third-party `.dgibi` thermal corpus was located in this scan. Official CEA examples include thermal cases but are not open-licensed; the read-only local `corpus-v1/thermal_1d.dgibi` is a clean-room local reference, not a third-party benchmark.
- **Unlicensed repositories excluded**: teaching/example collections without an explicit license were not catalogued as corpus sources. Any competing Rust implementation repository was excluded without inspection.
- Auxiliary MIT-licensed resources with no standalone `.dgibi` corpus (editor tooling / notebook / model-generation backend) are listed under `auxiliary_licensed_resources` in `corpus/third_party_catalog.json`.

## Metadata-only `.dgibi` base inventory (`inventory/dgibi_catalog_meta.json`)

- The shared read-only catalog `~/.local/share/gibiane-benchmark/catalog-v1/` is now present. `(cd .../catalog-v1 && sha256sum -c SHA256SUMS)` verified `catalog-v1.json: OK` (SHA256 `36ebbe364d563cc2357831fc5597a18f5320ba613046c551fac7333c55f00d5b`) and `README.md: OK`. The metadata file now stores a compact verified read-only reference to `catalog-v1.json` instead of duplicating the 1,300-entry array.
- Reference metadata: exact count **1,300**; casing audit **241 mixed-case / 1,059 lowercase / 0 case-insensitive collisions**; five verification stages (`inventory`, `parse`, `execute`, `internal_assertions`, `oracle_numeric_compare`) all **blocked** for all 1,300 entries; entry status `inventoried_blocked_source` with source-rights/version disclaimer preserved.
- The earlier local read-only `.../corpus-v1/` holds 3 clean-room cases (`bar_axial.dgibi`, `beam_cantilever.dgibi`, `thermal_1d.dgibi`) with a manifest; it was not duplicated.
- Version-reconciled reference counts recorded without summing: CEA web `index.php?page=exemples` **1,578 results** (consulted copy), CEA 2023 `Classification_Cas_tests_Cast3M_2023.pdf` **1,457 cases in `dgibi/`**, GitHub metadata tree `66c53ced...` **1,300 `.dgibi` entries in `dgibi/`**. These are overlapping version snapshots, not additive totals.
- Original upstream metadata source: `GET https://api.github.com/repos/cast3m/cast3m/git/trees/66c53ced90cd00ae9cda59f99693a7b8d7daca39?recursive=1` (metadata only, no file contents/source fetched). The GitHub mirror establishes neither official version nor reuse rights; authorized distribution must come from a privileged source.
