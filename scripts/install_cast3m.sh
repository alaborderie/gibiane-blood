#!/usr/bin/env bash
# Install the CEA Cast3M oracle from an archive the user downloaded from CEA.
# No download and no license acceptance happens here (see oracle/ORACLE_STATUS.md).
#
#   install_cast3m.sh --archive <official.tar[.gz|.bz2|.xz]>
#                     [--expected-sha256 HEX] [--installer RELPATH]
#                     [--launcher RELPATH] [--version LABEL]
#   install_cast3m.sh --inspect <archive>   classify the listing, extract nothing
#
# --archive classifies a staged copy under the lock and refuses sources unextracted.
# --inspect exits 0 binary_dist, 66 sources, 67 unknown, 65 unsafe or unreadable.
# Exit: 0 installed or already installed, 2 user action needed, 3 archive ships an
# installer to inspect, 64 usage, 65 bad input, manifest or release, 66 source archive,
# 73 disk, 75 lock busy.
# A release is reused only if every file still matches release-index.json.
set -euo pipefail

SHARED_ROOT=$HOME/.local/share/gibiane-benchmark
ROOT=${GIBIANE_BENCHMARK_ROOT:-$SHARED_ROOT}
LOCK_WAIT=${GIBIANE_LOCK_WAIT:-600}
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

die() { echo "install_cast3m: $2" >&2; exit "$1"; }

archive='' inspect='' expected='' installer='' launcher_rel='' version=''
while (($#)); do
  case $1 in
    --archive | --inspect | --expected-sha256 | --installer | --launcher | --version)
      (($# >= 2)) || die 64 "$1 needs a value" ;;&
    --archive) archive=$2 ;;
    --inspect) inspect=$2 ;;
    --expected-sha256) expected=${2,,} ;;
    --installer) installer=$2 ;;
    --launcher) launcher_rel=$2 ;;
    --version) version=$2 ;;
    -h | --help) sed -n '2,15p' "$0"; exit 0 ;;
    *) die 64 "unknown argument: $1" ;;
  esac
  shift 2
done

# Classify an archive without writing anything to disk, nested tars included.
# Clean room: one CEA source file is enough to refuse the whole archive.
inspect_archive() {
  python3 -I - "$1" <<'PY'
import hashlib, io, posixpath, sys, tarfile
SOURCE = (".eso", ".f", ".f77", ".f90", ".f95", ".f03", ".f08", ".for")
NESTED = (".tar", ".tgz", ".tar.gz", ".tar.bz2", ".tar.xz")

def unsafe(what):
    print(f"unsafe archive entry: {what}", file=sys.stderr)
    sys.exit(65)

# Where a path lands inside the root once symlinks are followed, None if outside.
def resolve(parts, links):
    todo, done, hops = list(parts), [], 0
    while todo:
        part = todo.pop(0)
        if part == "..":
            if not done:
                return None
            done.pop()
        elif part not in ("", "."):
            done.append(part)
            target = links.get(tuple(done))
            if target is not None:
                hops += 1
                if hops > 40 or target.startswith("/"):
                    return None
                done.pop()
                todo[:0] = target.split("/")
    return done

# gzip, bzip2 or xz magic, or a tar header with a valid checksum.
def looks_nested(head):
    if head.startswith((b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00")):
        return True
    try:
        tarfile.TarInfo.frombuf(head, "utf-8", "surrogateescape")
    except tarfile.HeaderError:
        return False
    return True

def scan(t, depth, where):
    members, links, hard, sources = t.getmembers(), {}, [], []
    for m in members:
        shown = repr(where + m.name)
        parts = [p for p in m.name.split("/") if p not in ("", ".")]
        if m.name.startswith("/") or ".." in parts or m.isdev():
            unsafe(shown)
        parent = resolve(parts[:-1], links)
        if parent is None:
            unsafe(shown)
        key = tuple(parent + parts[-1:])
        if key in links and not (m.issym() and m.linkname == links[key]):
            unsafe(f"{shown} replaces a link")
        if m.issym():
            links[key] = m.linkname
        elif m.islnk():
            hard.append((shown, m.linkname))
        lower = [p.lower() for p in parts]
        if "sources" in (lower if m.isdir() else lower[:-1]) or (
                not m.isdir() and m.name.lower().endswith(SOURCE)):
            sources.append(where + m.name)
    for key, target in links.items():
        if target.startswith("/") or resolve(key, links) is None:
            unsafe(f"{where + '/'.join(key)!r} -> {target!r}")
    for shown, target in hard:
        parts = target.split("/")
        parent = resolve(parts[:-1], links)
        # A hard link to a symlink would copy its relative target elsewhere.
        if target.startswith("/") or resolve(parts, links) is None or parent is None \
                or tuple(parent + parts[-1:]) in links:
            unsafe(f"{shown} => {target!r}")
    for m in members:
        # By content, so a renamed or extensionless tar is opened too. Link
        # targets are regular members, so they are covered here.
        if not m.isreg():
            continue
        named = m.name.lower().endswith(NESTED)
        data = t.extractfile(m)
        if not (named or looks_nested(data.read(512))):
            continue
        data.seek(0)
        try:
            inner = tarfile.open(fileobj=io.BytesIO(data.read()))
        except tarfile.ReadError:
            if named:
                raise
            continue  # compressed, but not a tar
        with inner:
            if depth == 2:
                unsafe(f"{where + m.name!r} is nested too deep to inspect")
            sources += scan(inner, depth + 1, f"{where}{m.name}!")[1]
    return members, sources

with open(sys.argv[1], "rb") as f:
    sha = hashlib.file_digest(f, "sha256").hexdigest()
    f.seek(0)
    with tarfile.open(fileobj=f) as t:
        members, sources = scan(t, 0, "")
files = [(m, m.name.lower().split("/")) for m in members if not m.isdir()]
executable = any((m.issym() or m.islnk() or m.mode & 0o111) and ("bin" in p[:-1] or p[-1].startswith("castem"))
                 for m, p in files)
libs = any(p[-1].endswith((".a", ".so")) or ".so." in p[-1] for _, p in files)
dgibi = any("dgibi" in m.name.lower().split("/")[:None if m.isdir() else -1] for m in members)
kind = "sources" if sources else "binary_dist" if executable else "unknown"
yn = lambda v: "yes" if v else "no"
print(f"kind={kind}\ndgibi={yn(dgibi)}\nlibs={yn(libs)}\nfile_count={len(files)}\narchive_sha256={sha}")
if sources:
    print(f"first source entry: {sources[0]!r}", file=sys.stderr)
sys.exit({"binary_dist": 0, "sources": 66, "unknown": 67}[kind])
PY
}

if [[ -n $inspect ]]; then
  [[ -f $inspect ]] || die 65 "no such archive: $inspect"
  rc=0; inspect_archive "$inspect" || rc=$?
  case $rc in 0 | 66 | 67) exit "$rc" ;; *) die 65 "cannot safely read $inspect" ;; esac
fi
mkdir -p "$ROOT/releases"
exec 9>"$ROOT/install.lock"
flock -w "$LOCK_WAIT" 9 || die 75 "another install holds $ROOT/install.lock"

# Work on a private copy taken under the lock: what is inspected is what gets
# hashed and extracted, whatever happens to the source path meanwhile.
if [[ -n $archive ]]; then
  [[ -f $archive ]] || die 65 "no such archive: $archive"
  staging=$(mktemp -d "$ROOT/.staging.XXXXXX")
  trap 'rm -rf -- "$staging"' EXIT
  (($(stat -f -c '%a * %S' "$ROOT") > $(stat -L -c %s "$archive"))) || die 73 "no room to stage $archive"
  staged=$staging/archive
  cp -- "$archive" "$staged" || die 73 "cannot stage $archive"
  rc=0; inspect_archive "$staged" >/dev/null || rc=$?
  case $rc in
    0 | 67) ;; # unknown passes: it may hold an installer
    66) die 66 "refusing a CEA source archive: $archive. Nothing was extracted. Download the binary package." ;;
    *) die 65 "cannot safely read $archive" ;;
  esac
fi

manifest=$ROOT/oracle-manifest.json
field() { python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],""))' "$manifest" "$1"; }
digest() { sha256sum "$1" | cut -d' ' -f1; }
# Every file, link and executable bit of a release, one JSON line each.
snapshot() {
  python3 -I - "$1" <<'PY'
import hashlib, json, os, sys
root = sys.argv[1]
def fail(error):
    raise error
for top, dirs, files in os.walk(root, onerror=fail):
    dirs.sort()
    for name in sorted(files + [d for d in dirs if os.path.islink(os.path.join(top, d))]):
        path = os.path.join(top, name)
        rel = os.path.relpath(path, root)
        if os.path.islink(path):
            print(json.dumps([rel, "link", os.readlink(path)]))
        else:
            with open(path, "rb") as f:
                print(json.dumps([rel, os.stat(path).st_mode & 0o111, hashlib.file_digest(f, "sha256").hexdigest()]))
PY
}
tree_digest() { snapshot "$1" | sha256sum | cut -d' ' -f1; }
# The integrity record of each installed archive lives outside the releases, so
# a release directory cannot vouch for itself.
index=$ROOT/release-index.json
# An absent index means nothing is recorded. A damaged one stops everything here,
# before any release or manifest is touched.
if [[ -e $index || -L $index ]]; then
  python3 -I - "$index" 2>/dev/null <<'PY' || die 65 "unreadable or invalid $index. Nothing was changed."
import json, re, sys
def is_sha(v):
    return isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
with open(sys.argv[1]) as f:
    index = json.load(f)
assert isinstance(index, dict)
for key, r in index.items():
    assert is_sha(key) and isinstance(r, dict)
    assert is_sha(r.get("tree_sha256")) and is_sha(r.get("launcher_sha256"))
    assert isinstance(r.get("launcher"), str) and r["launcher"]
PY
fi
indexed() {
  [[ -f $index ]] || return 0
  python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get(sys.argv[2],{}).get(sys.argv[3],""))' "$index" "$1" "$2"
}
# Abort unless release $1 holds the files recorded for archive $2 and, when the
# manifest describes that install, the manifest agrees with the record. The two
# failures are told apart, and no message repeats a value read from the manifest.
verify() {
  local tree
  tree=$(indexed "$2" tree_sha256)
  [[ -n $tree ]] || die 65 "no checksums are recorded for the archive named in $manifest.
The release was not checked and nothing was changed. Restore $manifest or $index."
  [[ $(tree_digest "$1" 2>/dev/null) == "$tree" ]] ||
    die 65 "release $1 is missing or its files differ from the checksums recorded at install.
Nothing was changed. Move it aside if present, then run again with --archive <official archive>."
  [[ -f $manifest ]] || return 0
  # Another install's manifest is about to be replaced: nothing to compare.
  [[ $(field release) -ef $1 || $(field archive_sha256) == "$2" ]] || return 0
  [[ $(field release) -ef $1 && $(field archive_sha256) == "$2" && $(field release_sha256) == "$tree" &&
    $(field launcher) -ef $1/$(indexed "$2" launcher) &&
    $(field launcher_sha256) == "$(indexed "$2" launcher_sha256)" ]] ||
    die 65 "$manifest does not match the record of the install in $1.
The release files are intact and nothing was changed. Restore the manifest, or move it aside
and run again with --archive <official archive>."
}

# Name the launcher from the installer's own record. The manifest's version label
# is free text that nothing vouches for, so it is not shown.
installed() { echo "already installed: $1/$(indexed "$2" launcher)"; }

# With or without --archive, nothing reuses, shows or replaces an invalid manifest.
state=absent
if [[ -e $manifest || -L $manifest ]]; then
  state=$([[ -f $manifest ]] && python3 -I "$repo/scripts/cast3m_manifest.py" "$manifest" install 2>/dev/null) ||
    die 65 "unreadable or invalid $manifest. Nothing was changed.
Restore it, or move it aside and run again with --archive <official archive>."
fi

if [[ -z $archive ]]; then
  if [[ $state == install* ]]; then
    sha=$(field archive_sha256)
    release=$ROOT/releases/${sha:0:16}
    verify "$release" "$sha"
    installed "$release" "$sha"
    exit 0
  fi
  die 2 "not installed. Download the Linux archive from
  https://www-cast3m.cea.fr/index.php?page=dlcastem (accept the CEA license yourself),
  then run: $0 --archive /path/to/archive"
fi

sha=$(digest "$staged")
[[ -z $expected || $sha == "$expected" ]] || die 65 "SHA256 mismatch: got $sha"
release=$ROOT/releases/${sha:0:16}
reuse=0
if [[ -d $release && -n $(indexed "$sha" tree_sha256) ]]; then
  verify "$release" "$sha"
  if [[ -f $manifest && $(field archive_sha256) == "$sha" ]]; then
    installed "$release" "$sha"
    exit 0
  fi
  reuse=1
  [[ -n $launcher_rel ]] || launcher_rel=$(indexed "$sha" launcher)
fi

need=$(($(stat -c %s "$staged") * 5))
free=$(($(stat -f -c '%a * %S' "$ROOT")))
((free > need)) || die 73 "need about $need bytes free, have $free"

# The release is built at its final path because installers may hard-code it.
if ((!reuse)); then
  rm -rf -- "$release"
  mkdir -p "$release/src" "$release/home"
  python3 -I - "$staged" "$release/src" <<'PY' || { rm -rf -- "$release"; die 65 "cannot safely extract $archive"; }
import sys, tarfile
with tarfile.open(sys.argv[1]) as t:
    t.extractall(sys.argv[2], filter="data")
PY
  if [[ -n $installer ]]; then
    script=$(realpath -e -- "$release/src/$installer") || die 65 "installer not found: $installer"
    [[ $script == "$(realpath "$release")"/src/* ]] || die 65 "installer escapes the archive"
    # The installer may ask to accept a license. Only a person may answer.
    [[ -t 0 ]] || die 2 "--installer needs an interactive terminal"
    chmod u+x "$script"
    (cd "$(dirname "$script")" && HOME=$release/home "$script") 9>&- || die 65 "installer failed"
  fi
fi

if [[ -n $launcher_rel ]]; then
  launcher=$release/$launcher_rel
else
  mapfile -t found < <(find "$release" -path '*/bin/*' \( -type f -o -type l \) -perm -u+x -regex '.*/castem[0-9]*' | sort)
  if ((${#found[@]} != 1)); then
    echo "install_cast3m: expected one bin/castem* launcher, found ${#found[@]}: ${found[*]-}" >&2
    echo "Installer candidates in the archive (read before running one):" >&2
    find "$release/src" -maxdepth 3 -type f -iname '*install*' -printf '  %P\n' >&2
    echo "Re-run with --installer RELPATH (in a terminal) or --launcher RELPATH (under $release)." >&2
    exit 3
  fi
  launcher=${found[0]}
fi
# Drop the extraction cache once an installer has copied Cast3M elsewhere.
if ((!reuse)) && [[ -n $installer && $launcher != "$release"/src/* ]]; then rm -rf -- "$release/src"; fi
[[ -x $launcher ]] || die 65 "launcher is not executable: $launcher"
[[ $(realpath -e -- "$launcher") == "$(realpath "$release")"/* ]] || die 65 "launcher is outside the release"
if ((!reuse)); then
  python3 -I - "$index" "$sha" "$(tree_digest "$release")" "${launcher#"$release"/}" "$(digest "$launcher")" <<'PY'
import json, os, sys
path, sha, tree, launcher, launcher_sha = sys.argv[1:]
index = json.load(open(path)) if os.path.exists(path) else {}
index[sha] = {"tree_sha256": tree, "launcher": launcher, "launcher_sha256": launcher_sha}
with open(path + ".tmp", "w") as f:
    json.dump(index, f, indent=2)
os.replace(path + ".tmp", path)
PY
fi

if [[ -z $version ]]; then
  [[ ${launcher##*/} =~ ^castem([0-9]+)$ ]] && version=${BASH_REMATCH[1]} || version=unknown
fi
examples=$ROOT/examples.list
find "$release" -type f -name '*.dgibi' | sort >"$examples"

python3 -I - "$manifest.tmp" \
  version "$version" \
  source_channel "user-provided official CEA archive" \
  source_url "https://www-cast3m.cea.fr/index.php?page=dlcastem" \
  archive_name "$(basename "$archive")" \
  archive_sha256 "$sha" \
  launcher "$launcher" \
  launcher_sha256 "$(digest "$launcher")" \
  release "$release" \
  release_sha256 "$(indexed "$sha" tree_sha256)" \
  installed_at "$(date -u +%FT%TZ)" \
  dgibi_example_count "$(wc -l <"$examples")" \
  dgibi_example_list "$examples" <<'PY'
import json, sys
a = sys.argv[2:]
with open(sys.argv[1], "w") as f:
    json.dump(dict(zip(a[::2], a[1::2])), f, indent=2)
    f.write("\n")
PY
mv -f "$manifest.tmp" "$manifest"

# Provenance copy for git: hashes and paths only. Test roots never write it.
if [[ $ROOT == "$SHARED_ROOT" ]]; then cp "$manifest" "$repo/oracle/oracle-manifest.json"; fi
echo "installed: $launcher (version $version)"
