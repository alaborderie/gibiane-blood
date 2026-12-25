# Blood toolchain status

Checked on 2026-12-24 on Linux (Linux x86_64, AMD Ryzen 7 3700X, clang 23.1.7).

| | |
|---|---|
| Repository | https://github.com/anomalyco/blood (owner `anomalyco`; not `jkindrix/blood`) |
| Release | v0.0.22, tag commit `0d07ddcf89721ce27cff19f8a346029fc0f28937` |
| Archive SHA-256 | `f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b`, equal to the release's `SHA256SUMS.txt` |
| `blood --version` | `blood 0.0.22 (#22a8a91f, store vintage #97d9c993)` |
| Installed in | `~/.local/share/blood-toolchain/0.0.22` (241 MB), linked from `~/.local/bin/blood` |

Blood was not installed before. The official prebuilt archive is used, so nothing is compiled from source and the temporary clone and archive were deleted. `scripts/install_blood.sh` was run three ways: from a local archive, again on an existing install (no change), and with a real download into an empty folder (3.6 s, same compiler byte for byte).

## Native compile and run

A one-file package printing a square root:

```
$ blood build hello.main -o ./hello
ok: built hello.main -> ./hello
$ ./hello
bonjour depuis Blood natif, racine de 2 = 1.4142135623730951
$ file hello
hello: ELF 64-bit LSB pie executable, x86-64, dynamically linked, stripped
$ blood run hello.main
bonjour depuis Blood natif, racine de 2 = 1.4142135623730951
```

## gibiane-blood, increment 1

| Measure | Result | Evidence |
|---|---|---|
| First build of the package | 15.0 s, one run | |
| Build from an empty store, later (other caches possibly warm) | 8.8 s, one run | |
| Rebuild after an edit | 3.0 s, one run | |
| Binary | 740,744 bytes, stripped; two builds gave identical files | |
| `blood test` | 30 passed, 0 failed | [test.log](../evidence/increment-1/test.log) |
| Native `.dgibi` cases | 13 of 13 (5 numeric, 8 expected errors) | [cases.log](../evidence/increment-1/cases.log) |
| Mutated scripts | 12,000 of 12,000 ended cleanly | [fuzz.log](../evidence/increment-1/fuzz.log) |
| Shared `corpus-v1` | 3 of 3 scripts, unmodified, within the manifest tolerances | [bar](../evidence/increment-1/bar_axial.out), [beam](../evidence/increment-1/beam_cantilever.out), [thermal](../evidence/increment-1/thermal_1d.out) |

These compare with closed-form solutions. Comparison with Cast3M itself is **BLOCKED** until the oracle is available.

## Language limits met

No Blood limitation blocked a feature. Three rules shaped the code:

- A binding from `match` is a copy, so changing it in place is refused (`cannot_mutate_immutable_borrow`). Lists and fields are rebuilt instead.
- `priv` methods are visible only in their own file, so methods shared between the files of `run` are `pub`.
- A closure cannot be stored in a local variable. Small named functions are used.

`blood check` is clean. `blood lint` leaves 4 warnings and 1 advice: two catch-alls in test helpers, one `str` copy per loop turn, one digit push known to be ASCII, and one buffer growth hint.
