# Cast3M oracle status: BLOCKED

Checked 2026-12-24 on host `linux` (Ubuntu 26.04.1, x86_64). Cast3M is **not installed**.
No compatibility claim against Cast3M can be made yet.

## What was checked

| Where | Result |
| --- | --- |
| File system (`find /` on the root device, name `*castem*`/`*cast3m*`, excluding `/proc`, `/tmp`, `~/.t3`, `~/.claude`), `PATH`, `dpkg`, Docker images | no installation or archive found |
| `https://www-cast3m.cea.fr/index.php?page=dlcastem` | HTTP 403 |
| `https://www-cast3m.cea.fr/`, `/robots.txt`, 2026 release note PDFs | HTTP 403 |
| `http://www-cast3m.cea.fr/index.php?xml=download1` | HTTP 302 to HTTPS (not followed; the site refuses this host) |
| apt, Docker Hub, AUR, anaconda.org search for `cast3m`/`castem` | no Cast3M package |
| `https://audilab.bme.mcgill.ca/sw/cast3m.html` (third party) | links back to CEA, offers no package |

The 403 was not bypassed. No third-party copy was fetched.

Web search results (not the pages themselves, which return 403) indicate that a 2026 release
exists and that CEA asks for a form and acceptance of the "Education & Recherche" licence
before download. Treat both as unconfirmed.
Licence: <https://www-cast3m.cea.fr/CT_INTERNET_Cast3M_recherche_FR_ANG.pdf>

## Action needed from the user

1. From a browser CEA accepts, open <https://www-cast3m.cea.fr/index.php?page=dlcastem>.
2. Check that your use fits the licence, fill the form and accept it yourself.
3. Download the Linux 64-bit 2026 package (or the newest one offered). Put it at
   `~/.local/share/gibiane-benchmark/downloads/<original file name>`
   or leave it in `~/Downloads/`. Take the binary package, not the sources one.
   `scripts/install_cast3m.sh --inspect <archive>` classifies it from the listing and extracts
   nothing: exit 0 `binary_dist`, 66 `sources`, 67 `unknown`, 65 unsafe or unreadable.
4. Run `scripts/install_cast3m.sh --archive <that path>`.
   - Exit 66 means the archive holds source files (`.eso`, Fortran, `sources/`),
     including inside nested tars. It is refused unextracted, to keep this project clean-room.
   - Exit 3 means the archive ships an installer. Read it, then run again **in a terminal**
     with `--installer <relative path>`.
   - If CEA publishes a checksum, pass it with `--expected-sha256`.
5. Run `scripts/run_cast3m_isolated.sh oracle/smoke/smoke.dgibi <empty dir>` and check that
   `stdout.txt` shows `GIBIANE_SMOKE` with the value 5.

The package layout and the launcher's behaviour have not been seen. The scripts assume a tar
archive and a `bin/castemNN` launcher that takes the input file as its argument. Override with
`--launcher` if the real package differs.

## Provenance

None yet: no version, no SHA256. A successful install writes
`~/.local/share/gibiane-benchmark/oracle-manifest.json`, copies it to
`oracle/oracle-manifest.json`, and lists the shipped `.dgibi` examples in `examples.list`
beside the shared manifest (the examples themselves stay out of git).

## Disk usage

Shared root: 8 KiB (lock file and empty `releases/`). Free on `/home`: 26 GB.

## Harness use and integrity

`scripts/run_cast3m_isolated.sh` is the harness `CAST3M_CMD`; it exits 77 while blocked.
The installer refuses a release whose files differ from their record in
`release-index.json`, kept outside the releases. The
runner checks only the launcher's SHA256, to keep hashing the whole release out of timings.
Run `scripts/install_cast3m.sh` without arguments to check the whole release.

## Checks

`tests/test_oracle_scripts.sh` passes. It uses a stub launcher, so it proves the scripts
(lock, idempotence, isolation, recording, harness exit codes, tamper refusal) and nothing about Cast3M.
