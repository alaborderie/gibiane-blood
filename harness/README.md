# Harness

```sh
python3 harness/run_suite.py --blood target/release/gibiane-blood \
    --cast3m scripts/run_cast3m_isolated.sh --repeats 5
python3 harness/test_harness.py
```

`--manifest` repeats. `--all-manifests` adds `corpus/`, `corpus/extended/`,
`corpus/advanced/`, `corpus/wave56/`, `corpus/m6/` and the read-only shared `corpus-v1` when
present. A shared case whose id a repo corpus
already uses is listed as `corpus-v1.<id>`. Other duplicate ids are refused.

`GIBIANE_BLOOD_CMD`, `CAST3M_CMD` and `CAST3M_VERSION_CMD` set the same things.
The engine gets the input path as its last argument, or wherever `{input}` is.

A case may ask for directories. They are temporary and new for every run:

- `"data_dir": "fixtures/csv"`: fixtures below the manifest's directory, with no
  `..` and no links. A copy is given to gibiane-blood as `--data-dir`.
- `"needs_out_dir": true`: an empty directory, given as `--out-dir`.
- `"shared_data_out_dir": true`: one directory given as both, for `SAUV` then
  `REST`, filled from `data_dir` first when there is one.

Cast3M takes no such options and gets the fixtures in its working directory.
`run_cast3m_isolated.sh` forwards the input deck only, so those cases still need
work in the wrapper before an installed Cast3M can read their fixtures. The
fixtures are not in the manifest's hashes; `git_commit` and `git_dirty` pin them.

Contract with both engines:

- Results are stdout/stderr lines `RESULT_NAME  <number>` (from `MESS`). The
  shared `corpus-v1` uses `GBM name = <number>`, then `GBM_END` after them in the same stream.
- A Gibiane error is a line starting `***** ERREUR`. The exit code is not enough.
- A Cast3M wrapper that cannot run must exit 77.

`blood_vs_cast3m` is `BLOCKED` unless both engines ran every repeat. A crash or a
repeated `RESULT_` name fails the run. `summary.json` spells non-finite values as
strings. Evidence goes to
`evidence/<UTC time>-*/`. Cases come from `gen_corpus.py`.

`engines.cast3m.launcher_sha256` is set only when `--cast3m` is the isolated
wrapper, Cast3M ran, and the launcher matched `oracle-manifest.json` before and
after every run. It is `null` for any other command.

`proof_tiers` separates inventory, syntax parse, execution, internal assertions
and the Cast3M numerical comparison. `null` means unmeasured. A `PASS` counts as
Cast3M evidence only in `verified_pass`.

Unverified until Cast3M runs them: the Gibiane syntax of every case, the `MESS`
output format, the sign conventions of `REAC`, and whether Cast3M reports an
error for `singular_stiffness` and `division_by_zero`. Negative cases only
require some error diagnostic, not the same error code.

## Catalogue sweep (`run_catalog_sweep.py`)

Runs every `.dgibi` of an external catalogue (`--catalog-dir`) in a network-less
bwrap sandbox, without copying it, and writes `summary.json` and `report.md`
into `--out-dir`. The engine gets `--env CASTEM_DIVERS=.`, which names the
read-only `divers/`, and no other variable. Execution status, the decks' own `ERRE` tests and the Cast3M
oracle (always `BLOCKED`) are reported apart. Needs `bwrap` and `prlimit`.
Results of the Cast3M 2026 catalogue: `evidence/wave7a-catalog-sweep/`.
