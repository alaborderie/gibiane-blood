# Harness

```sh
python3 harness/run_suite.py --blood target/release/gibiane-blood \
    --cast3m scripts/run_cast3m_isolated.sh --repeats 5
python3 harness/test_harness.py
GIBIANE_BLOOD=build/gibiane-blood python3 harness/test_catalog_sweep.py
GIBIANE_BLOOD=build/gibiane-blood python3 harness/test_compare_sweeps.py
```

Naming a binary in `GIBIANE_BLOOD` makes every test of the two sweep suites
mandatory: a missing binary or sandbox then fails them. Each suite runs that
binary on made-up scripts, and a fake engine for crashes and timeouts. Without
the variable, a test whose tools are missing is skipped.
`scripts/reproduce_all.sh` runs both suites with the binary it built.

It also runs every Blood test, with `blood test --timeout 300`: 300 s for each
test, because the default 30 s can pass on a loaded machine. A test that fails or
takes longer still fails the reproduction. Give the same option by hand there.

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
bwrap sandbox, and writes `summary.json` and `report.md`
into `--out-dir`. The engine reads private temporary copies: of each deck, from
the bytes that were hashed, and of the binary and `divers/`, made once per sweep.
They are removed at the end. The engine gets `--env CASTEM_DIVERS=.`, which names the
read-only `divers/`, and no other variable. Execution status, the decks' own `ERRE` tests and the Cast3M
oracle (always `BLOCKED`) are reported apart. Needs `bwrap` (bubblewrap) and
`prlimit` (util-linux), and so do `scripts/reproduce_all.sh` and the sandboxed
tests of the two sweep suites.
Results of the Cast3M 2026 catalogue: `evidence/wave7a-catalog-sweep/`.

## Comparison of sweeps (`compare_sweeps.py`)

Compares two or more `summary.json` of the sweep, in the order given. It runs no
deck. To compare revisions, use **one checkout of the harness for all of them**
and change only `--blood-bin`: the classes of errors are rebuilt from the
templates of that checkout, so another one can rename a blocker.

```sh
for r in before after; do
  python3 -B harness/run_catalog_sweep.py --blood-bin <binary-$r> \
    --catalog-dir <external-catalogue> --out-dir <outside-git>/$r \
    --workers 4 --memory-mib 2048
done
python3 -B harness/compare_sweeps.py <outside-git>/before/summary.json \
  <outside-git>/after/summary.json --out-dir <aggregates> \
  --details-dir <outside-git>/names --follow "MANU :" --follow "CHAN :" \
  --follow "'CHARGEMENT'"
```

Run the sweeps one after the other, on a machine with the same load. With three
summaries or more, each is compared with the next, then the first with the last,
and the chains of blockers over all of them are counted. `--follow TEXT` lists
the chains with that text in a blocker.

Each summary is checked first: conditions and results that no sweep can record
are refused, even when they are the same in every run. A chain counts only the
entries that every run holds once, with one content. `--follow` also gives the
entries blocked there in each run: a blocker that no entry left has no chain.

`comparison.json` and `comparison.md` hold no deck name and no path. A class of
errors is shown as the redaction of the sweep gives it back, with the words of
this checkout and of `--catalog-dir`. The rest is `…`, and classes that differ only
there are told apart by `[hidden part N]`. The text of `--follow` is given back
only when a blocker shows it. The names
are in the `summary.json` files and in `--details-dir`, which is refused inside
a git work tree: keep both out of git.

| Verdict | Exit | When |
|---|---:|---|
| `RELIABLE` | 0 | the same 1545 entries (`--expected-entries`), contents and conditions, all recorded |
| `RESERVED` | 3 | a condition, the warnings, the notes or the private copies are not recorded (sweeps older than this tool), an entry went into or out of `TIMEOUT`, or a blocker may only be reworded |
| `NOT_RELIABLE` | 1 | entries missing, added, recorded twice or changed; contents that do not match `SHA256SUMS`; other limits, workers, platform, data, runner or redaction words; totals that are not those of the records; one content that has an `ERRE` test or a `FIN` in one record and not in another, in any of the runs |
| none | 2 | a summary that no sweep can have written, or an output directory that cannot be used |

The counts are printed whatever the verdict: read them with it.

- An entry is a suite and a path. Two paths with one content are two entries;
  the distinct contents are counted beside them.
- `newly_finished`, `regressions` and `net` count entries whose script ends
  without a diagnostic. Another first blocker is a move, never a success. The
  list of options at the end of a message is ignored. `unclear_moves` counts
  those where the runner does not know one of the messages: `CHAN : …` before and
  `CHAN : option 'GRAVITE'` after can be a move or a rewording. Only the raw
  messages tell, and no summary holds them.
- A **warning** (`*** AVERTISSEMENT :`) doubts a result. A **note** (`note :`) says
  what the engine ignored. A **drawing note** is a note about `TRAC` or `DESS`: no
  picture, or not the one asked for. Only what the engine writes on stderr counts.
  "A warning or a note" counts an entry with both once. The entries that newly
  finish with each are counted too: they did not do all that the script asks.
  Sweeps that did not record notes have none known, and are `RESERVED`.
- An exit 0 with a diagnostic is an `ERROR`, and is also counted alone.
- `ERRE fired` and `Has a test and finished` are about the deck's own test.
  They do not show that a value is right. Only Cast3M would, and it is `BLOCKED`.

`comparison.json` says its format in `schema`: check it before reading. It is
`gibiane-sweep-comparison/v2`, also for a comparison of old sweeps. The format
of the sweeps that are read stays `gibiane-catalog-sweep/v1`. From v1 to v2:

| Key | v1 | v2 |
|---|---|---|
| `comparisons[].notes` | list of texts about the comparison | counts of the engine's notes, `gained`, `lost` and `newly_finished`, or `null` when a sweep did not record them |
| `comparisons[].remarks` | absent | the list of texts that was in `notes` |
| `comparisons[].warnings` | `gained`, `lost` | also `newly_finished` |
| `comparisons[].drawing_notes`, `comparisons[].warnings_or_notes` | absent | as `notes` |
| `runs[].notes`, `runs[].drawing_notes`, `runs[].warnings_or_notes` | absent | `lines`, `entries` and `finished_entries`, as `runs[].warnings`, or `null` |

A reader of v1 takes the texts from `remarks` instead of `notes`. To have an old
comparison in v2, compare its `summary.json` files again: no deck is run.
