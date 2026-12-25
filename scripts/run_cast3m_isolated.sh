#!/usr/bin/env bash
# Run one .dgibi file in a fresh temporary directory. Cast3M's stdout and stderr are
# relayed verbatim, so this works as the harness CAST3M_CMD.
#
#   run_cast3m_isolated.sh [--launcher PATH] [--timeout SECONDS] [--dry-run] <input.dgibi> [<out-dir>]
#
# Without <out-dir>, nothing is kept and there is no time limit unless --timeout is
# given, so a caller that kills the process group also kills Cast3M.
# With <out-dir> (absent or empty; default limit 600 s), it receives result.json,
# input.dgibi, stdout.txt, stderr.txt, time.txt and artifacts/ (files the run created).
# Exit: the launcher's status (124 on --timeout), 64 usage, 65 bad input, 77 Cast3M
# not installed or not verified. Cast3M can exit 0 after a Gibiane error: read stdout.
# --launcher bypasses the manifest: it needs <out-dir>, which records oracle_verified=false.
set -euo pipefail

ROOT=${GIBIANE_BENCHMARK_ROOT:-$HOME/.local/share/gibiane-benchmark}
die() { echo "run_cast3m_isolated: $2" >&2; exit "$1"; }
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

launcher='' limit='' dry=0
while (($#)); do
  case $1 in
    --launcher) (($# >= 2)) || die 64 "--launcher needs a value"; launcher=$2; shift 2 ;;
    --timeout) (($# >= 2)) || die 64 "--timeout needs a value"; limit=$2; shift 2 ;;
    --dry-run) dry=1; shift ;;
    -h | --help) sed -n '2,14p' "$0"; exit 0 ;;
    -*) die 64 "unknown option: $1" ;;
    *) break ;;
  esac
done
(($# == 1 || $# == 2)) || die 64 "usage: $0 [options] <input.dgibi> [<out-dir>]"
[[ -z $limit || $limit =~ ^[1-9][0-9]*$ ]] || die 64 "--timeout must be a positive integer"
input=$1 out=${2-}
[[ -z $out || -n $limit ]] || limit=600
[[ -f $input ]] || die 65 "no such input: $input"
[[ -x /usr/bin/time ]] || die 77 "/usr/bin/time is missing"

verified=false version=unknown
manifest=$ROOT/oracle-manifest.json
if [[ -z $launcher ]]; then
  [[ -e $manifest || -L $manifest ]] || die 77 "Cast3M is not installed (no $manifest). See oracle/ORACLE_STATUS.md"
  fields=$([[ -f $manifest ]] && python3 -I "$here/cast3m_manifest.py" "$manifest" run 2>/dev/null) ||
    die 77 "unreadable or invalid manifest: $manifest"
  [[ $fields != blocked ]] || die 77 "Cast3M is not installed ($manifest records a BLOCKED status). See oracle/ORACLE_STATUS.md"
  { read -r _; read -r launcher; read -r recorded; read -r version; } <<<"$fields"
  [[ -f $launcher && -x $launcher ]] || die 77 "the launcher recorded in $manifest is missing or not executable"
  [[ $(sha256sum "$launcher" | cut -d' ' -f1) == "$recorded" ]] || die 77 "launcher SHA256 differs from the manifest"
  verified=true
elif [[ -z $out ]]; then
  die 77 "--launcher is unverified: give an <out-dir> to record it"
fi
[[ -x $launcher ]] || die 77 "launcher is not executable: $launcher"
launcher=$(realpath -s -- "$launcher")

if ((dry)); then
  echo "would run: $launcher input.dgibi (timeout ${limit:-none}, oracle_verified=$verified)"
  echo "input sha256: $(sha256sum "$input" | cut -d' ' -f1)"
  exit 0
fi

if [[ -n $out ]]; then
  mkdir -p "$out"
  [[ -z $(ls -A "$out") ]] || die 65 "output directory is not empty: $out"
  # noclobber claims the directory, so two runs given the same one cannot both proceed.
  (set -C; : >"$out/stdout.txt") 2>/dev/null || die 65 "output directory is in use: $out"
  out=$(realpath "$out")
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/cast3m-run.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/cwd" "$work/home" "$work/tmp"
cp -- "$input" "$work/cwd/input.dgibi"

# timeout(1) moves its child to a new process group, so it is used only when there is a limit.
cmd=("$launcher" input.dgibi)
[[ -z $limit ]] || cmd=(timeout -k 10 "$limit" "${cmd[@]}")
run() {
  cd "$work/cwd" && exec env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$work/home" TMPDIR="$work/tmp" LANG=C.UTF-8 \
    /usr/bin/time -v -o "$1" "${cmd[@]}" </dev/null
}

status=0
if [[ -z $out ]]; then
  (run "$work/time.txt") || status=$?
  exit "$status"
fi

cp -- "$input" "$out/input.dgibi"
sha=$(sha256sum "$out/input.dgibi" | cut -d' ' -f1)
started=$(date -u +%FT%TZ)
t0=$(date +%s%N)
(run "$out/time.txt" >"$out/stdout.txt" 2>"$out/stderr.txt") || status=$?
t1=$(date +%s%N)
cat -- "$out/stdout.txt"
cat -- "$out/stderr.txt" >&2

mkdir "$out/artifacts"
find "$work/cwd" -mindepth 1 -maxdepth 1 ! -name input.dgibi -exec cp -a -t "$out/artifacts" -- {} +

python3 -I - "$out" "$sha" "$status" "$((t1 - t0))" "$started" "$launcher" \
  "$(sha256sum "$launcher" | cut -d' ' -f1)" "$version" "$verified" <<'PY'
import json, os, re, sys
out, sha, status, ns, started, launcher, lsha, version, verified = sys.argv[1:]
m = re.search(r"Maximum resident set size \(kbytes\): (\d+)", open(out + "/time.txt").read())
result = {
    "input_sha256": sha,
    "exit_code": int(status),
    "wall_seconds": int(ns) / 1e9,
    "peak_rss_kib": int(m.group(1)) if m else None,
    "started_at": started,
    "launcher": launcher,
    "launcher_sha256": lsha,
    "version": version,
    "oracle_verified": verified == "true",
    "artifacts": sorted(os.listdir(out + "/artifacts")),
}
with open(out + "/result.json", "w") as f:
    json.dump(result, f, indent=2)
    f.write("\n")
PY
exit "$status"
