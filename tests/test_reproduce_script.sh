#!/usr/bin/env bash
# Tests de scripts/reproduce_all.sh : syntaxe, shellcheck, options et garde-fous.
# Aucune compilation ni execution complete reelle ici (stubs pour le harnais).
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
script=$repo/scripts/reproduce_all.sh
real_python=$(command -v python3)
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

bash -n "$script" "$0"
if command -v shellcheck >/dev/null; then
  shellcheck "$script" "$0"
else
  echo "skip: shellcheck absent"
fi

# --help and -h: usage, exit 0, no side effect.
for flag in --help -h; do
  "$script" "$flag" >"$out/help" 2>"$out/err"
  [[ ! -s $out/err ]] || fail "$flag wrote stderr: $(cat "$out/err")"
  for wanted in --check-only --all-manifests --repeats --out --evidence-dir "oracle Cast3M"; do
    grep -q -- "$wanted" "$out/help" || fail "$flag lacks $wanted"
  done
done

# Invalid arguments: exit 2 with a message on stderr. --repeats is bounded to
# 1..100 so a gigantic value cannot reach argparse in the harness.
expect_bad() {
  local rc=0
  "$script" "$@" >"$out/bad" 2>"$out/bad.err" || rc=$?
  ((rc == 2)) || fail "args '$*' gave exit $rc, wanted 2"
  [[ -s $out/bad.err ]] || fail "args '$*' wrote no stderr"
}
expect_bad --inconnu
expect_bad --repeats
expect_bad --repeats 0
expect_bad --repeats 101
expect_bad --repeats abc
expect_bad --repeats "$(printf '1%05000d' 0)"
expect_bad --out
expect_bad --evidence-dir
expect_bad --evidence-dir /tmp/preuves-hors-depot
expect_bad --evidence-dir evidence
expect_bad --evidence-dir evidence/../hors-evidence

# Invalid --evidence-dir is rejected before any dependency check: even with an
# empty PATH (no blood, no python3) the script must exit 2.
for bad_path in /tmp/preuves-hors-depot evidence; do
  rc=0
  PATH=/nonexistent /bin/bash "$script" --evidence-dir "$bad_path" \
    >"$out/nopath" 2>"$out/nopath.err" || rc=$?
  ((rc == 2)) || fail "bad --evidence-dir '$bad_path' with empty PATH gave $rc, wanted 2"
  grep -q 'sous-dossier strict' "$out/nopath.err" || fail "empty PATH rejection lacks explanation"
done

# Symlinked <repo>/evidence (here -> /tmp) must be refused with exit 2.
symlink_repo=$out/symlink-repo
mkdir -p "$symlink_repo/scripts" "$out/outside-evidence"
cp "$script" "$symlink_repo/scripts/reproduce_all.sh"
ln -s "$out/outside-evidence" "$symlink_repo/evidence"
rc=0
/bin/bash "$symlink_repo/scripts/reproduce_all.sh" --check-only \
  >"$out/symlink.log" 2>"$out/symlink.err" || rc=$?
((rc == 2)) || fail "symlinked evidence gave $rc, wanted 2"
grep -q 'lien symbolique' "$out/symlink.err" || fail "symlinked evidence lacks explanation"

# --check-only: exit 0 when all required tools are present, 1 with a clear
# MANQUANT message otherwise. It must print the plan and the oracle caveat.
missing=0
for tool in bash python3 clang blood sha256sum tar flock realpath bwrap prlimit; do
  command -v "$tool" >/dev/null || missing=1
done
before=$(git -C "$repo" status --porcelain --untracked-files=all)
rc=0
"$script" --check-only >"$out/check" 2>"$out/check.err" || rc=$?
if ((missing)); then
  ((rc == 1)) || fail "--check-only without tools gave $rc, wanted 1"
  grep -q 'MANQUANT' "$out/check.err" || fail "--check-only lacks MANQUANT"
else
  ((rc == 0)) || fail "--check-only gave $rc: $(cat "$out/check.err")"
  grep -q 'Mode --check-only' "$out/check" || fail "--check-only lacks notice"
  grep -q 'BLOQUE' "$out/check" || fail "--check-only lacks BLOQUE caveat"
  grep -q 'repeats 5' "$out/check" || fail "--check-only lacks default repeats"
  grep -q 'blood test --timeout 300,' "$out/check" || fail "plan lacks the blood test timeout"
  grep -q 'blood build -o build/gibiane-blood' "$out/check" || fail "plan lacks build"
  for suite in test_catalog_sweep test_compare_sweeps; do
    grep -q "harness/$suite.py" "$out/check" || fail "plan lacks $suite"
  done
  grep -q 'harness/run_suite.py' "$out/check" || fail "plan lacks harness"
  grep -q 'paper/build_paper.py --out paper/paper.html' "$out/check" || fail "plan lacks paper"

  # Options are reflected in the plan, without writing.
  "$script" --check-only --repeats 3 >"$out/check3"
  grep -q 'repeats 3' "$out/check3" || fail "--repeats 3 not in plan"
  "$script" --check-only --repeats=7 >"$out/check7"
  grep -q 'repeats 7' "$out/check7" || fail "--repeats=7 not in plan"
  "$script" --check-only --all-manifests --out /tmp/paper-test.html --evidence-dir evidence/check-only-test >"$out/check-options"
  grep -q -- '--all-manifests' "$out/check-options" || fail "--all-manifests not in plan"
  grep -q 'paper/build_paper.py --out /tmp/paper-test.html' "$out/check-options" || fail "--out not in plan"
  grep -q 'evidence/check-only-test' "$out/check-options" || fail "--evidence-dir not in plan"
fi

after=$(git -C "$repo" status --porcelain --untracked-files=all)
[[ $before == "$after" ]] || fail "--check-only changed git status"

# Regression: harness exit 2 without a fresh summary.json must NEVER be read as
# a successful blocked oracle. Stubs make every earlier step succeed.
fake=$(mktemp -d "${TMPDIR:-/tmp}/repro-test.XXXXXX")
trap 'rm -rf -- "$out" "$fake"' EXIT
mkdir -p "$fake/repo/scripts" "$fake/bin"
cp "$script" "$fake/repo/scripts/reproduce_all.sh"
cat >"$fake/repo/scripts/run_cases.py" <<'SH'
#!/bin/sh
exit 0
SH
chmod +x "$fake/repo/scripts/run_cases.py"
for tool in blood clang bash bwrap prlimit; do
  cat >"$fake/bin/$tool" <<'SH'
#!/bin/sh
exit 0
SH
  chmod +x "$fake/bin/$tool"
done
cat >"$fake/bin/python3" <<SH
#!/bin/sh
for arg in "\$@"; do
  case \$arg in
    *harness/run_suite.py) exit 2 ;;
    -) exec "$real_python" "\$@" ;;
  esac
done
exit 0
SH
chmod +x "$fake/bin/python3"

rc=0
PATH="$fake/bin:$PATH" /bin/bash "$fake/repo/scripts/reproduce_all.sh" \
  >"$out/fake" 2>&1 || rc=$?
((rc == 1)) || fail "harness exit 2 without summary gave $rc, wanted 1: $(cat "$out/fake")"
grep -q 'aucune preuve fraiche valable' "$out/fake" || fail "missing invalid-summary diagnostic"
grep -q 'STATUT : ECHEC' "$out/fake" || fail "missing failure status"
if grep -q 'STATUT : reproduction terminee' "$out/fake"; then
  fail "harness exit 2 without summary was accepted"
fi

# Regression: a custom --evidence-dir inside <repo>/evidence/ is accepted and
# its measured PASS results reach the generated HTML paper (not NON MESURÉ).
custom=$out/custom-repo
mkdir -p "$custom/scripts" "$custom/harness" "$custom/tests" "$custom/corpus" \
  "$custom/paper" "$custom/build" "$custom/bin"
cp "$script" "$custom/scripts/reproduce_all.sh"
cp "$repo/harness/run_suite.py" "$custom/harness/run_suite.py"
cp "$repo/paper/build_paper.py" "$custom/paper/build_paper.py"
cat >"$custom/scripts/run_cases.py" <<'SH'
#!/bin/sh
exit 0
SH
cat >"$custom/scripts/run_cast3m_isolated.sh" <<'SH'
#!/bin/sh
exit 77
SH
chmod +x "$custom/scripts/run_cases.py" "$custom/scripts/run_cast3m_isolated.sh"
printf 'raise SystemExit(0)\n' >"$custom/harness/test_harness.py"
for suite in test_catalog_sweep test_compare_sweeps; do
  cat >"$custom/harness/$suite.py" <<'PY'
import os
import pathlib
import sys

engine = pathlib.Path(os.environ["GIBIANE_BLOOD"])
root = pathlib.Path(__file__).resolve().parent.parent
if engine != root / "build" / "gibiane-blood" or not engine.is_file():
    sys.exit("not the binary just built")
(root / (pathlib.Path(__file__).stem + ".ran")).touch()
sys.exit((root / (pathlib.Path(__file__).stem + ".fails")).exists())
PY
done
cat >"$custom/tests/test_oracle_scripts.sh" <<'SH'
#!/bin/sh
exit 0
SH
cat >"$custom/tests/test_reproduce_script.sh" <<'SH'
#!/bin/sh
exit 0
SH
cat >"$custom/tests/test_dummy.py" <<'PY'
import unittest


class Dummy(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(True)
PY
cat >"$custom/build/gibiane-blood" <<'SH'
#!/bin/sh
printf ' RESULT_X   2.00000000000000E+00\n'
SH
cat >"$custom/bin/blood" <<SH
#!/bin/sh
echo "\$*" >>"$custom/blood.args"
[ "\$1" != test ] || [ ! -e "$custom/blood-test.fails" ]
SH
chmod +x "$custom/build/gibiane-blood" "$custom/bin/blood"
printf '* test\nFIN;\n' >"$custom/corpus/case1.dgibi"
case_sha=$(sha256sum "$custom/corpus/case1.dgibi" | cut -d' ' -f1)
cat >"$custom/corpus/manifest.json" <<EOF
{"schema":"gibiane-corpus/v1","tolerance_rationale":"test","cases":[{"id":"case1","file":"corpus/case1.dgibi","sha256":"$case_sha","quantities":{"RESULT_X":{"value":2.0,"unit":"-","atol":0.0,"rtol":0.01,"formula":"test"}}}]}
EOF

rc=0
PATH="$custom/bin:$PATH" /bin/bash "$custom/scripts/reproduce_all.sh" \
  --repeats 1 \
  --evidence-dir "$custom/evidence/custom-repro" \
  --out "$custom/paper/custom.html" >"$out/custom.log" 2>&1 || rc=$?
((rc == 0)) || fail "custom inside evidence-dir gave $rc: $(cat "$out/custom.log")"
grep -q 'STATUT : reproduction terminee' "$out/custom.log" || fail "custom run did not finish"
for suite in test_catalog_sweep test_compare_sweeps; do
  [[ -e $custom/$suite.ran ]] || fail "reproduction did not run $suite"
done
[[ $(grep -c '^test' "$custom/blood.args") == 1 ]] || fail "blood test did not run once"
grep -qx 'test --timeout 300' "$custom/blood.args" ||
  fail "blood test ran without its timeout, or on a part of the tests"
paper_html=$custom/paper/custom.html
[[ -s $paper_html ]] || fail "custom run wrote no paper"
grep -q 'href="../evidence/custom-repro/' "$paper_html" ||
  fail "paper did not read evidence/custom-repro"
grep -q '<tr><td>case1</td><td><span class="tag ok">PASS</span></td>' "$paper_html" ||
  fail "paper lacks measured blood PASS"
grep -q '<tr><td>case1</td><td>X</td><td>-</td><td>2</td><td>2</td>' "$paper_html" ||
  fail "paper lacks measured value"

# A failure of blood test or of either sweep suite fails the reproduction.
for suite in blood-test test_catalog_sweep test_compare_sweeps; do
  touch "$custom/$suite.fails"
  rc=0
  PATH="$custom/bin:$PATH" /bin/bash "$custom/scripts/reproduce_all.sh" \
    --repeats 1 --evidence-dir "$custom/evidence/$suite" \
    --out "$custom/paper/$suite.html" >"$out/$suite.log" 2>&1 || rc=$?
  ((rc == 1)) || fail "a failing $suite gave $rc, wanted 1"
  grep -q 'tests unitaires : ECHEC' "$out/$suite.log" || fail "failing $suite not reported"
  rm "$custom/$suite.fails"
done

echo "PASS"
