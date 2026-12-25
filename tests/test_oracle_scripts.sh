#!/usr/bin/env bash
# Tests install and runner with a STUB launcher. This proves the scripts, not Cast3M.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
install=$repo/scripts/install_cast3m.sh run=$repo/scripts/run_cast3m_isolated.sh
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export GIBIANE_BENCHMARK_ROOT=$tmp/root
fail() { echo "FAIL: $*" >&2; exit 1; }
expect() { local want=$1 got=0; shift; "$@" >"$tmp/log" 2>&1 || got=$?; ((got == want)) || fail "exit $got, wanted $want: $*: $(cat "$tmp/log")"; }
json() { python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$1" "$2"; }

bash -n "$install" "$run" "$0"
if command -v shellcheck >/dev/null; then shellcheck "$install" "$run" "$0"; else echo "skip: shellcheck absent"; fi

mkdir -p "$tmp/pkg/bin"
cat >"$tmp/pkg/bin/castem99" <<'STUB'
#!/bin/sh
# test stub, not Cast3M
cat "$1"; echo "cwd=$PWD home=$HOME" >&2; echo made >out.txt
grep -q BYTES "$1" && { printf 'o\0ut'; printf 'e\0rr' >&2; }
grep -q HANG "$1" && sleep 31.7
grep -q SLEEP "$1" && sleep 30
grep -q FAILME "$1" && exit 7
exit 0
STUB
chmod +x "$tmp/pkg/bin/castem99"
echo '* example' >"$tmp/pkg/a.dgibi"
tar -czf "$tmp/stub.tar.gz" -C "$tmp/pkg" .
echo 'hello' >"$tmp/in.dgibi"

expect 2 "$install"
# (a) absent oracle is exit 77, the harness "cannot run" code
expect 77 "$run" "$tmp/in.dgibi"
expect 77 "$run" "$tmp/in.dgibi" "$tmp/o0"
expect 65 "$install" --archive "$tmp/stub.tar.gz" --expected-sha256 deadbeef

# lock: a held lock makes a second installer give up without mutating anything
mkdir -p "$GIBIANE_BENCHMARK_ROOT"
flock "$GIBIANE_BENCHMARK_ROOT/install.lock" sleep 3 &
sleep 0.5
GIBIANE_LOCK_WAIT=1 expect 75 "$install" --archive "$tmp/stub.tar.gz"
[[ ! -e $GIBIANE_BENCHMARK_ROOT/oracle-manifest.json ]] || fail "installed despite lock"
wait

"$install" --archive "$tmp/stub.tar.gz" >/dev/null & p1=$!
"$install" --archive "$tmp/stub.tar.gz" >/dev/null & p2=$!
wait $p1; wait $p2
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json
[[ $(json "$m" version) == 99 && $(json "$m" dgibi_example_count) == 1 ]] || fail manifest
before=$(sha256sum "$m")
expect 0 "$install" --archive "$tmp/stub.tar.gz"
grep -q 'already installed' "$tmp/log" || fail "not idempotent"
[[ $(sha256sum "$m") == "$before" ]] || fail "manifest rewritten"

expect 0 "$run" --dry-run "$tmp/in.dgibi" "$tmp/dry"
[[ ! -e $tmp/dry ]] || fail "dry run wrote output"
expect 0 "$run" "$tmp/in.dgibi" "$tmp/o1"
[[ $(cat "$tmp/o1/stdout.txt") == hello && $(cat "$tmp/o1/artifacts/out.txt") == made ]] || fail output
[[ $(json "$tmp/o1/result.json" input_sha256) == "$(sha256sum "$tmp/in.dgibi" | cut -d' ' -f1)" ]] || fail sha
[[ $(json "$tmp/o1/result.json" oracle_verified) == True && $(json "$tmp/o1/result.json" peak_rss_kib) -gt 0 ]] || fail result
work=$(sed -n 's/^cwd=\(.*\)\/cwd home=.*/\1/p' "$tmp/o1/stderr.txt")
[[ -n $work && ! -e $work ]] || fail "work dir not cleaned"
expect 65 "$run" "$tmp/in.dgibi" "$tmp/o1"

# (b) one argument: verbatim streams, real exit code, nothing left behind
printf 'BYTES FAILME\n' >"$tmp/raw.dgibi"
mkdir "$tmp/scratch"
rc=0; TMPDIR=$tmp/scratch "$run" "$tmp/raw.dgibi" >"$tmp/1.out" 2>"$tmp/1.err" || rc=$?
((rc == 7)) || fail "one-arg exit $rc"
cmp "$tmp/1.out" <(cat "$tmp/raw.dgibi"; printf 'o\0ut') || fail "one-arg stdout"
[[ $(head -n1 "$tmp/1.err") == cwd=* ]] || fail "one-arg stderr header"
cmp <(tail -n +2 "$tmp/1.err") <(printf 'e\0rr') || fail "one-arg stderr"
[[ -z $(ls -A "$tmp/scratch") ]] || fail "one-arg left temp files"
# (c) two arguments: same streams relayed and archived
rc=0; "$run" "$tmp/raw.dgibi" "$tmp/o6" >"$tmp/2.out" 2>"$tmp/2.err" || rc=$?
((rc == 7)) || fail "two-arg exit $rc"
cmp "$tmp/2.out" "$tmp/1.out" || fail "two-arg relayed stdout"
cmp "$tmp/o6/stdout.txt" "$tmp/2.out" || fail "two-arg archived stdout"
cmp "$tmp/o6/stderr.txt" "$tmp/2.err" || fail "two-arg stderr"
cmp <(tail -n +2 "$tmp/2.err") <(printf 'e\0rr') || fail "two-arg stderr bytes"
expect 77 "$run" --launcher "$tmp/pkg/bin/castem99" "$tmp/in.dgibi"
# a caller that kills the process group (the harness timeout) also stops the solver
echo HANG >"$tmp/hang.dgibi"
setsid "$run" "$tmp/hang.dgibi" >/dev/null 2>&1 & group=$!
sleep 1; pgrep -f '^sleep 31.7' >/dev/null || fail "hang stub not running"
kill -KILL -- "-$group"; wait "$group" 2>/dev/null || true; sleep 0.5
if pgrep -f '^sleep 31.7' >/dev/null; then fail "solver survived the group kill"; fi

echo FAILME >"$tmp/bad.dgibi"
expect 7 "$run" "$tmp/bad.dgibi" "$tmp/o2"
[[ $(json "$tmp/o2/result.json" exit_code) == 7 ]] || fail exit_code
echo SLEEP >"$tmp/slow.dgibi"
expect 124 "$run" --timeout 1 "$tmp/slow.dgibi" "$tmp/o3"
expect 0 "$run" --launcher "$tmp/pkg/bin/castem99" "$tmp/in.dgibi" "$tmp/o4"
[[ $(json "$tmp/o4/result.json" oracle_verified) == False ]] || fail override

# (d) a tampered release is refused and never re-recorded
launcher=$(json "$m" launcher)
release=$(json "$m" release)
cp -p "$launcher" "$tmp/launcher.orig"
before=$(sha256sum "$m")
refused() {
  expect 65 "$install" --archive "$tmp/stub.tar.gz"
  expect 65 "$install"
  [[ $(sha256sum "$m") == "$before" ]] || fail "manifest rewritten after tampering: $1"
}
printf '#!/bin/sh\necho RESULT_X 666\n' >"$launcher"
refused launcher
expect 77 "$run" "$tmp/in.dgibi"
expect 77 "$run" "$tmp/in.dgibi" "$tmp/o5"
[[ ! -e $tmp/o5/result.json ]] || fail "tampered run recorded"
cp -p "$tmp/launcher.orig" "$launcher"
echo x >>"$release/src/a.dgibi"; refused "other file"
cp "$tmp/pkg/a.dgibi" "$release/src/a.dgibi"
touch "$release/src/bin/extra"; refused "added file"
rm "$release/src/bin/extra"
expect 0 "$install" --archive "$tmp/stub.tar.gz"
# another release becoming current does not launder a tampered old one
cp -R "$tmp/pkg" "$tmp/pkg2"; mv "$tmp/pkg2/bin/castem99" "$tmp/pkg2/bin/castem97"
tar -czf "$tmp/other.tar.gz" -C "$tmp/pkg2" .
expect 0 "$install" --archive "$tmp/other.tar.gz"
echo '# tampered' >>"$launcher"
before=$(sha256sum "$m")
expect 65 "$install" --archive "$tmp/stub.tar.gz"
[[ $(sha256sum "$m") == "$before" ]] || fail "old tampered release accepted"

# (e) A, then B, then B copied over A's inactive release: B never passes as A
export GIBIANE_BENCHMARK_ROOT=$tmp/root-ab
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json
for n in 1 2; do
  mkdir -p "$tmp/ab$n/bin"
  printf '#!/bin/sh\necho RESULT_X %s\n' "$n" >"$tmp/ab$n/bin/castem99"; chmod +x "$tmp/ab$n/bin/castem99"
  tar -cf "$tmp/ab$n.tar" -C "$tmp/ab$n" .
done
expect 0 "$install" --archive "$tmp/ab1.tar"
a_release=$(json "$m" release)
expect 0 "$install" --archive "$tmp/ab2.tar"
b_release=$(json "$m" release)
rm -rf "$a_release"; cp -a "$b_release" "$a_release"
before=$(sha256sum "$m")
expect 65 "$install" --archive "$tmp/ab1.tar"
[[ $(sha256sum "$m") == "$before" ]] || fail "B accepted under A's archive hash"
# (f) a damaged index is not an absent one: exit 65, release and manifest untouched
index=$GIBIANE_BENCHMARK_ROOT/release-index.json
state() { find "$GIBIANE_BENCHMARK_ROOT/releases" "$m" -printf '%p %i %T@\n' | sort; sha256sum "$m"; }
rm -rf "$a_release"; expect 0 "$install" --archive "$tmp/ab1.tar"
expect 0 "$install" --archive "$tmp/ab2.tar"
cp "$index" "$tmp/index.orig"
kept=$(state)
for bad in '{not json' '[]' '{"x": 1}' ''; do
  printf '%s' "$bad" >"$index"
  expect 65 "$install" --archive "$tmp/ab1.tar"
  expect 65 "$install" --archive "$tmp/ab2.tar"
  expect 65 "$install"
  [[ $(state) == "$kept" ]] || fail "damaged index '$bad' changed state"
done
cp "$tmp/index.orig" "$index"
expect 0 "$install" --archive "$tmp/ab1.tar"
# without the external record, A is rebuilt from its archive, never trusted as found
rm "$GIBIANE_BENCHMARK_ROOT/release-index.json"
expect 0 "$install" --archive "$tmp/ab1.tar"
expect 0 "$run" "$tmp/in.dgibi"
grep -qx 'RESULT_X 1' "$tmp/log" || fail "not A: $(cat "$tmp/log")"
export GIBIANE_BENCHMARK_ROOT=$tmp/root
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json

# (g) source archives are refused from the listing: exit 66, nothing extracted or changed
tree() { find "$GIBIANE_BENCHMARK_ROOT/releases" "$m" -printf '%p %i %T@\n' | sort; sha256sum "$m"; }
kept=$(tree)
n=0
for entry in a.eso b.f c.F90 d.F e.FOR f.F95 g.f77 h.f03 i.F08 Sources/readme; do
  d=$tmp/cea$((n += 1))
  mkdir -p "$d/bin" "$(dirname "$d/$entry")"
  cp "$tmp/pkg/bin/castem99" "$d/bin/"
  echo marker >"$d/$entry"
  tar -czf "$d.tgz" -C "$d" .
  rm -rf -- "$d"
  expect 66 "$install" --inspect "$d.tgz"
  grep -qx 'kind=sources' "$tmp/log" || fail "not sources: $entry"
  expect 66 "$install" --archive "$d.tgz"
  [[ $(tree) == "$kept" ]] || fail "source archive changed state: $entry"
  [[ -z $(find "$tmp" -ipath "*/$entry") ]] || fail "source extracted: $entry"
  GIBIANE_BENCHMARK_ROOT=$tmp/never expect 66 "$install" --archive "$d.tgz"
  [[ -z $(find "$tmp/never/releases" -mindepth 1) && -z $(find "$tmp/never" -name '.staging.*') && ! -e $tmp/never/oracle-manifest.json ]] ||
    fail "source archive left files: $entry"
done

# (h) a binary distribution is recognised without creating anything
mkdir -p "$tmp/dist/bin" "$tmp/dist/dgibi"
cp "$tmp/pkg/bin/castem99" "$tmp/dist/bin/"
echo '* ex1' >"$tmp/dist/dgibi/ex1.dgibi"
tar -czf "$tmp/dist.tgz" -C "$tmp/dist" .
GIBIANE_BENCHMARK_ROOT=$tmp/never-h expect 0 "$install" --inspect "$tmp/dist.tgz"
for line in kind=binary_dist dgibi=yes file_count=2 "archive_sha256=$(sha256sum "$tmp/dist.tgz" | cut -d' ' -f1)"; do
  grep -qx "$line" "$tmp/log" || fail "inspect lacks $line: $(cat "$tmp/log")"
done
[[ ! -e $tmp/never-h ]] || fail "inspect wrote"
tar -czf "$tmp/plain.tgz" -C "$tmp" in.dgibi
expect 67 "$install" --inspect "$tmp/plain.tgz"
grep -qx 'kind=unknown' "$tmp/log" || fail "not unknown"

# (i) nested tars, escaping links and special files are caught in memory
python3 -I - "$tmp" "$tmp/pkg/bin/castem99" <<'PY'
import io, sys, tarfile
tmp, stub = sys.argv[1], open(sys.argv[2], "rb").read()
def tar(entries, mode="w:gz"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as t:
        for name, kind, value in entries:
            i = tarfile.TarInfo(name)
            if kind == "file":
                i.size, i.mode = len(value), 0o755
                t.addfile(i, io.BytesIO(value))
            else:
                i.type = {"sym": tarfile.SYMTYPE, "hard": tarfile.LNKTYPE, "fifo": tarfile.FIFOTYPE}[kind]
                i.linkname, i.mode = value, 0o755
                t.addfile(i)
    return buf.getvalue()
launcher = ("bin/castem99", "file", stub)
eso = tar([("foo.eso", "file", b"x")])
import gzip
cases = {
    "66-nested": [launcher, ("pkg/inner.tgz", "file", eso)],
    "66-noext": [launcher, ("pkg/payload", "file", eso)],
    "66-hardnested": [launcher, ("payload", "file", tar([("foo.eso", "file", b"x")], "w")),
                      ("inner.tar", "hard", "payload")],
    "66-nested2": [launcher, ("a.tar", "file", tar([("b.tar.xz", "file", eso)], "w"))],
    "65-deep": [launcher, ("a.tar", "file", tar([("b.tar", "file", tar([("c.tar", "file", eso)]))]))],
    "65-nestedlink": [launcher, ("in.tar.bz2", "file", tar([("l", "sym", "../x")]))],
    "65-rel": [launcher, ("link", "sym", "../../evil")],
    "65-abs": [launcher, ("link", "sym", "/etc/passwd")],
    "65-chain": [launcher, ("d", "sym", "."), ("e", "sym", "d/..")],
    "65-under": [launcher, ("d", "sym", "."), ("d/e", "sym", "..")],
    "65-hard": [launcher, ("h", "hard", "../evil")],
    "65-hardsym": [launcher, ("a/b/s", "sym", "../.."), ("h", "hard", "a/b/s")],
    "65-replace": [launcher, ("l", "sym", "bin"), ("l", "file", b"x")],
    "65-fifo": [launcher, ("p", "fifo", "")],
    "0-ok": [launcher, ("src/readme.txt", "file", b"x"), ("inc/x.inc", "file", b"x"),
             ("bin/castem", "sym", "castem99"),
             ("doc/man.gz", "file", gzip.compress(b"plain text")), ("lib/l", "sym", "../bin"), ("copy", "hard", "bin/castem99")],
}
for name, entries in cases.items():
    with open(f"{tmp}/case-{name}.tgz", "wb") as f:
        f.write(tar(entries))
PY
kept=$(tree)
for archive in "$tmp"/case-6*.tgz; do
  want=${archive##*/case-}; want=${want%%-*}
  expect "$want" "$install" --inspect "$archive"
  expect "$want" "$install" --archive "$archive"
  [[ $(tree) == "$kept" && -z $(find "$GIBIANE_BENCHMARK_ROOT" -maxdepth 1 -name '.staging.*') ]] || fail "$archive changed state"
done
[[ -z $(find "$tmp" -name foo.eso -o -name inner.tgz) ]] || fail "nested source extracted"
expect 0 "$install" --inspect "$tmp/case-0-ok.tgz"
grep -qx kind=binary_dist "$tmp/log" || fail "harmless src/readme refused"
GIBIANE_BENCHMARK_ROOT=$tmp/root-ok expect 0 "$install" --archive "$tmp/case-0-ok.tgz" --launcher src/bin/castem99

# (j) a path swapped while waiting for the lock is inspected as found under it
export GIBIANE_BENCHMARK_ROOT=$tmp/root-swap
mkdir -p "$GIBIANE_BENCHMARK_ROOT"
cp "$tmp/dist.tgz" "$tmp/swap.tgz"
flock "$GIBIANE_BENCHMARK_ROOT/install.lock" sleep 3 & holder=$!
sleep 0.5
"$install" --archive "$tmp/swap.tgz" >"$tmp/swap.log" 2>&1 & waiting=$!
sleep 0.5
cp "$tmp/case-66-nested.tgz" "$tmp/swap.tgz"
rc=0; wait "$waiting" || rc=$?; wait "$holder"
((rc == 66)) || fail "swap during lock wait: exit $rc: $(cat "$tmp/swap.log")"
[[ -z $(ls -A "$GIBIANE_BENCHMARK_ROOT/releases") ]] || fail "swapped source archive extracted"
# swapped after inspection: the inspected bytes are the ones hashed and extracted
cp "$tmp/dist.tgz" "$tmp/swap.tgz"
mkdir "$tmp/shim"
cat >"$tmp/shim/sha256sum" <<SHIM
#!/bin/sh
case \$1 in */.staging.*/archive) cp "$tmp/case-66-nested.tgz" "$tmp/swap.tgz" ;; esac
exec $(command -v sha256sum) "\$@"
SHIM
chmod +x "$tmp/shim/sha256sum"
PATH=$tmp/shim:$PATH expect 0 "$install" --archive "$tmp/swap.tgz"
cmp -s "$tmp/swap.tgz" "$tmp/case-66-nested.tgz" || fail "shim did not swap"
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json
[[ $(json "$m" archive_sha256) == "$(sha256sum "$tmp/dist.tgz" | cut -d' ' -f1)" ]] || fail "hash is not the inspected file"
[[ -f $(json "$m" release)/src/dgibi/ex1.dgibi && -z $(find "$(json "$m" release)" -name inner.tgz) ]] || fail "extracted the swapped file"
# (k) a user's own $ROOT/staging is not ours to delete
export GIBIANE_BENCHMARK_ROOT=$tmp/root-keep
mkdir -p "$GIBIANE_BENCHMARK_ROOT/staging"
echo mine >"$GIBIANE_BENCHMARK_ROOT/staging/keep.txt"
expect 0 "$install" --archive "$tmp/dist.tgz"
expect 66 "$install" --archive "$tmp/case-66-noext.tgz"
[[ $(cat "$GIBIANE_BENCHMARK_ROOT/staging/keep.txt") == mine ]] || fail "user staging directory deleted"
[[ -z $(find "$GIBIANE_BENCHMARK_ROOT" -maxdepth 1 -name '.staging.*') ]] || fail "temporary staging left"
export GIBIANE_BENCHMARK_ROOT=$tmp/root
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json

python3 -I - "$tmp/evil.tar" <<'PY'
import sys, tarfile, io
with tarfile.open(sys.argv[1], "w") as t:
    i = tarfile.TarInfo("../evil"); t.addfile(i, io.BytesIO())
PY
expect 65 "$install" --inspect "$tmp/evil.tar"
kept=$(tree)
expect 65 "$install" --archive "$tmp/evil.tar"
grep -q 'unsafe archive entry' "$tmp/log" || fail "traversal not caught by inspection"
[[ $(tree) == "$kept" ]] || fail "traversal archive changed state"
[[ -z $(find "$tmp" -name evil) ]] || fail traversal

mkdir "$tmp/inst"; printf '#!/bin/sh\ntouch ran\n' >"$tmp/inst/Install.sh"; tar -cf "$tmp/inst.tar" -C "$tmp/inst" .
expect 3 "$install" --archive "$tmp/inst.tar"
rm -rf "$GIBIANE_BENCHMARK_ROOT/releases"
expect 2 "$install" --archive "$tmp/inst.tar" --installer Install.sh </dev/null
[[ -z $(find "$tmp/root" -name ran) ]] || fail "installer ran without a terminal"
# with a terminal, the installer runs, its launcher is registered and the cache is dropped
# shellcheck disable=SC2016 # expands inside the generated installer
printf '#!/bin/sh\nmkdir -p "$HOME/C/bin"\nprintf "#!/bin/sh\\n" >"$HOME/C/bin/castem98"\nchmod +x "$HOME/C/bin/castem98"\n' >"$tmp/inst/Install.sh"
tar -cf "$tmp/inst2.tar" -C "$tmp/inst" .
script -qec "'$install' --archive '$tmp/inst2.tar' --installer Install.sh" /dev/null >"$tmp/log" || fail "tty install: $(cat "$tmp/log")"
[[ $(json "$m" version) == 98 && ! -e $(dirname "$(json "$m" launcher)")/../../../src ]] || fail "installer result"

# (l) a manifest that only reports a blocked oracle is "not installed", not an altered release
export GIBIANE_BENCHMARK_ROOT=$tmp/root-blocked
m=$GIBIANE_BENCHMARK_ROOT/oracle-manifest.json
mkdir -p "$GIBIANE_BENCHMARK_ROOT"
printf '{"schema":1,"status":"BLOCKED","reason":"synthetic","recorded_at":"2000-01-01T00:00:00Z"}\n' >"$m"
kept=$(sha256sum "$m")
for _ in 1 2; do
  expect 2 "$install"
  grep -q 'not installed' "$tmp/log" || fail "blocked record diagnosis: $(cat "$tmp/log")"
done
[[ $(sha256sum "$m") == "$kept" && -z $(ls -A "$GIBIANE_BENCHMARK_ROOT/releases") ]] || fail "status check changed state"
expect 77 "$run" "$tmp/in.dgibi"
flock "$GIBIANE_BENCHMARK_ROOT/install.lock" sleep 3 &
sleep 0.5
GIBIANE_LOCK_WAIT=1 expect 75 "$install"
wait
expect 66 "$install" --archive "$tmp/case-66-nested.tgz"
[[ $(sha256sum "$m") == "$kept" ]] || fail "source archive replaced the blocked record"
# the runner reports the same record as not installed, without relaying its text
printf '{"schema":1,"status":"BLOCKED","reason":"run curl example.invalid","recorded_at":"x"}\n' >"$m"
expect 77 "$run" "$tmp/in.dgibi"
grep -q 'not installed.*BLOCKED' "$tmp/log" || fail "runner blocked diagnosis: $(cat "$tmp/log")"
if grep -q 'curl' "$tmp/log"; then fail "runner relayed manifest text"; fi
# invalid <label>: the manifest at $m is refused by both scripts and left as it was
invalid() {
  local seen releases args
  seen=$(sha256sum "$m")
  releases=$(find "$GIBIANE_BENCHMARK_ROOT/releases" -printf '%p %i %m %T@\n' | sort)
  for args in '' "--archive $tmp/dist.tgz"; do
    # shellcheck disable=SC2086 # two words or none
    expect 65 "$install" $args
    grep -qF "unreadable or invalid $m" "$tmp/log" || fail "diagnosis for $1 $args: $(cat "$tmp/log")"
    if grep -qE 'curl|TEST_MARKER|already installed' "$tmp/log"; then fail "$1 $args: $(cat "$tmp/log")"; fi
    [[ $(sha256sum "$m") == "$seen" &&
      $(find "$GIBIANE_BENCHMARK_ROOT/releases" -printf '%p %i %m %T@\n' | sort) == "$releases" ]] || fail "$1 $args changed state"
  done
  expect 77 "$run" "$tmp/in.dgibi"
  grep -qF "unreadable or invalid manifest: $m" "$tmp/log" || fail "runner diagnosis for $1: $(cat "$tmp/log")"
  if grep -q 'curl' "$tmp/log"; then fail "runner relayed manifest text: $1"; fi
  [[ $(sha256sum "$m") == "$seen" ]] || fail "invalid manifest rewritten: $1"
}
for bad in '{not json' '[]' '' '{}' '{"status":"BLOCKED"}' '{"schema":2,"status":"BLOCKED"}' \
  '{"schema":true,"status":"BLOCKED"}' '{"schema":1,"status":"run curl"}' '{"release_sha256":"abc"}' \
  '{"launcher":"x"}' '{"archive_sha256":"x"}' '{"release":""}' \
  '{"schema":1,"status":"BLOCKED","release_sha256":"abc"}' '{"schema":1,"status":"BLOCKED","launcher":"run curl"}'; do
  printf '%s' "$bad" >"$m"
  invalid "$bad"
done
rm "$m"; ln -s "$tmp/nowhere" "$m"
expect 65 "$install"
expect 65 "$install" --archive "$tmp/dist.tgz"
[[ -L $m && -z $(ls -A "$GIBIANE_BENCHMARK_ROOT/releases") ]] || fail "dangling manifest replaced"
expect 77 "$run" "$tmp/in.dgibi"
grep -q 'unreadable or invalid manifest' "$tmp/log" || fail "dangling manifest: $(cat "$tmp/log")"
rm "$m"
# the blocked record does not prevent a later install, which is idempotent
printf '{"schema":1,"status":"BLOCKED"}\n' >"$m"
expect 0 "$install" --archive "$tmp/dist.tgz"
expect 0 "$install"
expect 0 "$run" "$tmp/in.dgibi"
cp "$m" "$tmp/record.orig"
# edit <python statement on m>: rewrite the valid record with one change
edit() {
  python3 -I -c 'import json,sys
m=json.load(open(sys.argv[1]));exec(sys.argv[3]);json.dump(m,open(sys.argv[2],"w"))' \
    "$tmp/record.orig" "$m" "$1"
}
for drop in release release_sha256 launcher launcher_sha256 archive_sha256 version; do
  edit "del m['$drop']"; invalid "record without $drop"
done
edit '[m.pop(k) for k in ("release", "launcher", "archive_sha256")]'; invalid "record without the three"
edit 'm.update(schema=1, status="BLOCKED")'; invalid "record that says BLOCKED"
edit 'm.update(schema=1, status="BLOCKED", version="TEST_MARKER")'; invalid "BLOCKED record with a marker"
edit 'm["status"]="TEST_MARKER"'; invalid "record with another status"
for key in launcher_sha256 release_sha256 archive_sha256; do
  edit "m['$key']='abc'"; invalid "record with a malformed $key"
done
# manifest text is never relayed, whichever field points nowhere
for key in launcher release; do
  edit "m['$key']='TEST_MARKER'"
  for cmd in "$install" "$run $tmp/in.dgibi"; do
    got=0; $cmd >"$tmp/log" 2>&1 || got=$?
    if grep -q TEST_MARKER "$tmp/log"; then fail "$key relayed: $(cat "$tmp/log")"; fi
    [[ $key == release && $cmd != "$install" ]] || ((got == 65 || got == 77)) || fail "bad $key: exit $got"
  done
done
# a wrong manifest over an intact release: 0, 65, 0, release untouched, no deletion advised
cp "$tmp/record.orig" "$m"
intact=$(json "$m" release)
files() { find "$intact" -printf '%p %i %m %T@\n' | sort; }
kept=$(files)
other=$(printf '0%.0s' {1..64})
for change in release=TEST_MARKER release="$GIBIANE_BENCHMARK_ROOT" launcher=TEST_MARKER launcher=/bin/true \
  release_sha256="$other" launcher_sha256="$other" archive_sha256="$other"; do
  expect 0 "$install"
  edit "m['${change%%=*}']='${change#*=}'"
  seen=$(sha256sum "$m")
  for args in '' "--archive $tmp/dist.tgz"; do
    # another archive hash is not this install: --archive then rewrites the manifest
    [[ $change == archive_sha256=* && -n $args ]] && continue
    # shellcheck disable=SC2086 # two words or none
    expect 65 "$install" $args
    if grep -qiE 'delet|differ|TEST_MARKER' "$tmp/log"; then fail "$change $args: $(cat "$tmp/log")"; fi
    grep -qE 'does not match the record|no checksums are recorded' "$tmp/log" || fail "$change $args: $(cat "$tmp/log")"
    [[ $(sha256sum "$m") == "$seen" && $(files) == "$kept" ]] || fail "$change $args changed state"
  done
  cp "$tmp/record.orig" "$m"
  expect 0 "$install"
  [[ $(files) == "$kept" ]] || fail "$change touched the release"
done
# the advised recovery rewrites the manifest and reuses the release as it is
edit "m['release']='TEST_MARKER'"
mv "$m" "$tmp/record.aside"
expect 0 "$install" --archive "$tmp/dist.tgz"
[[ $(json "$m" release) == "$intact" && $(files) == "$kept" ]] || fail "recovery rebuilt the release"
# altered content is named as such, still without advising a deletion
cp "$m" "$tmp/record.orig"
touch "$intact/added"
expect 65 "$install"
grep -q 'files differ' "$tmp/log" || fail "altered content: $(cat "$tmp/log")"
if grep -qiE 'delet|does not match the record' "$tmp/log"; then fail "altered content: $(cat "$tmp/log")"; fi
rm "$intact/added"
# the version label is nothing the record can vouch for, so it is never shown
edit 'm["version"]="TEST_MARKER"'
for args in '' "--archive $tmp/dist.tgz"; do
  # shellcheck disable=SC2086 # two words or none
  expect 0 "$install" $args
  grep -q 'already installed' "$tmp/log" || fail "version label $args: $(cat "$tmp/log")"
  if grep -q TEST_MARKER "$tmp/log"; then fail "version relayed $args: $(cat "$tmp/log")"; fi
done
# the runner only needs the launcher fields; the installer also needs the release
edit 'm = {k: m[k] for k in ("launcher", "launcher_sha256", "version")}'
expect 0 "$run" "$tmp/in.dgibi"
expect 65 "$install"
cp "$tmp/record.orig" "$m"
expect 0 "$install"
rm -rf -- "$(json "$m" release)"
expect 65 "$install"
grep -qF "release $GIBIANE_BENCHMARK_ROOT/releases/" "$tmp/log" || fail "removed release unnamed: $(cat "$tmp/log")"
echo "PASS"
