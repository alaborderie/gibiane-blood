#!/usr/bin/env bash
# Reproduction complete de gibiane-blood : tests, compilation, harnais, papier.
#
#   scripts/reproduce_all.sh [--all-manifests] [--repeats N]
#                            [--out CHEMIN] [--evidence-dir DOSSIER]
#   scripts/reproduce_all.sh --check-only [options]
#   scripts/reproduce_all.sh --help
#
# --check-only verifie les outils et affiche le plan sans compiler ni ecrire.
# --all-manifests ajoute corpus/extended et le corpus partage corpus-v1.
# --repeats N  repetitions du harnais (1 a 100, defaut 5).
# --out CHEMIN papier genere (defaut paper/paper.html).
# --evidence-dir DOSSIER sous-dossier strict de evidence/ (defaut evidence).
# Sortie : 0 reproduction terminee, meme si l'oracle Cast3M est BLOQUE ;
#          1 une etape a echoue ; 2 usage incorrect.
# L'oracle Cast3M n'est ni telecharge ni simule ici. Voir oracle/ORACLE_STATUS.md.
set -uo pipefail

script_path=${BASH_SOURCE[0]}
case $script_path in
  */*) script_dir=${script_path%/*} ;;
  *) script_dir=. ;;
esac
root="$(cd "$script_dir/.." && pwd -P)" || exit 1
cd "$root" || exit 1

repeats=5
check_only=0
all_manifests=0
paper_out="paper/paper.html"
evidence_base="evidence"
evidence_explicit=0
# Secondes par test Blood. Les 30 s par defaut expirent sur une machine chargee ;
# un test qui echoue ou qui depasse ce delai fait toujours echouer l'etape.
blood_test_timeout=300

usage() {
  sed -n '2,16p' "$0"
}

die_usage() {
  echo "reproduce_all: $1" >&2
  exit 2
}

valid_repeats() {
  local n=$1
  [[ $n =~ ^[1-9][0-9]{0,2}$ ]] && ((n <= 100))
}

set_repeats() {
  if ! valid_repeats "$1"; then
    die_usage "--repeats attend un entier entre 1 et 100"
  fi
  repeats=$1
}

while (($#)); do
  case $1 in
    --check-only) check_only=1; shift ;;
    --all-manifests) all_manifests=1; shift ;;
    --repeats)
      (($# >= 2)) || die_usage "--repeats attend une valeur"
      set_repeats "$2"
      shift 2
      ;;
    --repeats=*)
      set_repeats "${1#*=}"
      shift
      ;;
    --out)
      (($# >= 2)) || die_usage "--out attend un chemin"
      [[ -n $2 ]] || die_usage "--out attend un chemin"
      paper_out=$2
      shift 2
      ;;
    --out=*)
      paper_out=${1#*=}
      [[ -n $paper_out ]] || die_usage "--out attend un chemin"
      shift
      ;;
    --evidence-dir)
      (($# >= 2)) || die_usage "--evidence-dir attend un dossier"
      [[ -n $2 ]] || die_usage "--evidence-dir attend un dossier"
      evidence_base=$2
      evidence_explicit=1
      shift 2
      ;;
    --evidence-dir=*)
      evidence_base=${1#*=}
      [[ -n $evidence_base ]] || die_usage "--evidence-dir attend un dossier"
      evidence_explicit=1
      shift
      ;;
    -h | --help) usage; exit 0 ;;
    *) die_usage "option inconnue : $1" ;;
  esac
done

canonical_path() {
  if command -v realpath >/dev/null 2>&1; then
    realpath -m -- "$1"
  elif [[ -x /usr/bin/realpath ]]; then
    /usr/bin/realpath -m -- "$1"
  else
    printf '%s\n' "$1"
  fi
}

# paper/build_paper.py n'indexe que le dossier evidence/ du depot. Un dossier
# de preuves externe serait ignore par le papier : on le refuse explicitement,
# avant de dependre d'outils externes comme blood ou python3.
root_real=$(canonical_path "$root")
evidence_root="$root_real/evidence"
if [[ -L "$root/evidence" || -L "$evidence_root" ]]; then
  echo "reproduce_all: $root/evidence est un lien symbolique ; evidence/ doit rester un vrai dossier du depot (paper/build_paper.py n'indexe que evidence/ du depot)" >&2
  exit 2
fi
evidence_path=$(canonical_path "$evidence_base")
evidence_bad=0
if [[ $evidence_path != "$evidence_root" && $evidence_path != "$evidence_root"/* ]]; then
  evidence_bad=1
elif ((evidence_explicit)) && [[ $evidence_path == "$evidence_root" ]]; then
  evidence_bad=1
fi
if ((evidence_bad)); then
  echo "reproduce_all: --evidence-dir doit etre un sous-dossier strict de $evidence_root (paper/build_paper.py n'indexe que evidence/ du depot) : $evidence_base" >&2
  exit 2
fi
evidence_base=$evidence_path

required=(bash python3 clang blood sha256sum tar flock realpath bwrap prlimit)
missing=0
echo "==> Verification des outils"
for tool in "${required[@]}"; do
  if path=$(command -v "$tool" 2>/dev/null); then
    echo "outil ok : $tool ($path)"
  else
    echo "outil MANQUANT : $tool" >&2
    missing=1
  fi
done
if ((missing)); then
  echo "Installez Blood avec ./scripts/install_blood.sh, clang 16+, python3, bubblewrap et util-linux (prlimit)." >&2
  exit 1
fi

if ((check_only)); then
  harness_plan="python3 harness/run_suite.py --blood build/gibiane-blood --cast3m scripts/run_cast3m_isolated.sh --repeats $repeats"
  if ((all_manifests)); then
    harness_plan="$harness_plan --all-manifests"
  fi
  harness_plan="$harness_plan --evidence <nouveau dossier sous $evidence_base>"
  echo
  echo "==> Mode --check-only : aucune compilation, aucun test, aucune ecriture"
  echo "plan :"
  echo "  1. tests : blood test --timeout $blood_test_timeout, harness/test_harness.py, unittest discover tests, test_oracle_scripts.sh, test_reproduce_script.sh"
  echo "  2. compilation : blood build -o build/gibiane-blood"
  echo "  2b. tests du balayage et de sa comparaison, sur faux catalogues : GIBIANE_BLOOD=build/gibiane-blood python3 harness/test_catalog_sweep.py, puis harness/test_compare_sweeps.py"
  echo "  3. cas natifs : ./scripts/run_cases.py build/gibiane-blood"
  echo "  4. harnais : $harness_plan"
  echo "  5. papier : python3 paper/build_paper.py --out $paper_out"
  echo "oracle Cast3M : BLOQUE s'il est absent ou non verifie (voir oracle/ORACLE_STATUS.md)"
  exit 0
fi

failures=0
run_step() {
  local label=$1
  shift
  echo
  echo "==> $label"
  local rc=0
  "$@" || rc=$?
  if ((rc == 0)); then
    echo "--- ok : $label"
  else
    echo "--- ECHEC (code $rc) : $label" >&2
    failures=$((failures + 1))
  fi
  return "$rc"
}

tests_ok=1
run_step "Tests Blood (blood test --timeout $blood_test_timeout)" \
  blood test --timeout "$blood_test_timeout" || tests_ok=0
run_step "Tests du harnais (python3 harness/test_harness.py)" \
  python3 harness/test_harness.py || tests_ok=0
run_step "Tests Python (python3 -m unittest discover -s tests)" \
  python3 -m unittest discover -s tests || tests_ok=0
run_step "Tests des scripts d'oracle (bash tests/test_oracle_scripts.sh)" \
  bash tests/test_oracle_scripts.sh || tests_ok=0
run_step "Tests du script de reproduction (bash tests/test_reproduce_script.sh)" \
  bash tests/test_reproduce_script.sh || tests_ok=0

build_ok=0
mkdir -p build
if run_step "Compilation de gibiane-blood (blood build -o build/gibiane-blood)" \
  blood build -o build/gibiane-blood; then
  build_ok=1
fi

# GIBIANE_BLOOD rend obligatoires les tests qui demandent le binaire ou le bac a
# sable. Les catalogues sont factices : aucun jeu officiel n'est lance ici.
if ((build_ok)); then
  for suite in test_catalog_sweep test_compare_sweeps; do
    run_step "Tests du balayage (python3 harness/$suite.py)" \
      env GIBIANE_BLOOD="$root/build/gibiane-blood" python3 "harness/$suite.py" || tests_ok=0
  done
else
  tests_ok=0
fi

cases_status="non execute"
if ((build_ok)); then
  if run_step "Cas natifs (scripts/run_cases.py build/gibiane-blood)" \
    ./scripts/run_cases.py build/gibiane-blood; then
    cases_status="ok"
  else
    cases_status="ECHEC"
  fi
else
  cases_status="ignore (compilation en echec)"
fi

harness_status="non execute"
if ((build_ok)); then
  echo
  if ((all_manifests)); then
    echo "==> Harnais differentiel (all-manifests, repeats=$repeats)"
  else
    echo "==> Harnais differentiel (corpus principal, repeats=$repeats)"
  fi
  mkdir -p "$evidence_base"
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  evidence_run=$(mktemp -d "$evidence_base/reproduce-$stamp-XXXXXX")
  harness_args=(python3 harness/run_suite.py
    --blood build/gibiane-blood
    --cast3m scripts/run_cast3m_isolated.sh
    --evidence "$evidence_run"
    --repeats "$repeats")
  if ((all_manifests)); then
    harness_args+=(--all-manifests)
  fi
  harness_rc=0
  "${harness_args[@]}" || harness_rc=$?
  mapfile -t summary_files < <(find "$evidence_run" -type f -name summary.json | sort)
  verdict=""
  if ((${#summary_files[@]} == 1)); then
    verdict=$(python3 - "${summary_files[0]}" <<'PY'
import json
import pathlib
import sys

try:
    data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, ValueError):
    print("INVALIDE")
    raise SystemExit

if not isinstance(data, dict) or data.get("schema") != "gibiane-evidence/v1":
    print("INVALIDE")
    raise SystemExit
cases = data.get("cases")
if not isinstance(cases, list) or not cases:
    print("INVALIDE")
    raise SystemExit
keys = ("blood_vs_analytical", "cast3m_vs_analytical", "blood_vs_cast3m")
seen = []
for case in cases:
    if not isinstance(case, dict) or not isinstance(case.get("status"), dict):
        print("INVALIDE")
        raise SystemExit
    for key in keys:
        value = case["status"].get(key)
        if value not in ("PASS", "FAIL", "BLOCKED"):
            print("INVALIDE")
            raise SystemExit
        seen.append(value)
if "FAIL" in seen:
    print("FAIL")
elif "BLOCKED" in seen:
    print("BLOCKED")
else:
    print("PASS")
PY
    ) || verdict="INVALIDE"
  fi
  if [[ $harness_rc -eq 0 && $verdict == "PASS" ]]; then
    harness_status="PASS (comparaisons completes; preuve dans $evidence_run)"
  elif [[ $harness_rc -eq 2 && $verdict == "BLOCKED" ]]; then
    harness_status="BLOQUE (oracle Cast3M absent ou non verifie; preuve fraiche dans $evidence_run)"
  elif [[ $harness_rc -eq 1 && $verdict == "FAIL" ]]; then
    harness_status="ECHEC (au moins un cas FAIL; preuve dans $evidence_run)"
    failures=$((failures + 1))
  else
    harness_status="ERREUR (code $harness_rc, verdict ${verdict:-absent}; aucune preuve fraiche valable dans $evidence_run)"
    failures=$((failures + 1))
  fi
  echo "--- harnais : $harness_status"
else
  harness_status="ignore (compilation en echec)"
fi

paper_status="non execute"
if run_step "Generation du papier (python3 paper/build_paper.py)" \
  python3 paper/build_paper.py --out "$paper_out"; then
  paper_status="$paper_out"
else
  paper_status="ECHEC"
fi

if ((tests_ok)); then
  tests_status="ok"
else
  tests_status="ECHEC"
fi
if ((build_ok)); then
  build_status="ok (build/gibiane-blood)"
else
  build_status="ECHEC"
fi

echo
echo "==> Resume de la reproduction"
echo "tests unitaires : $tests_status"
echo "compilation     : $build_status"
echo "cas natifs      : $cases_status"
echo "harnais Cast3M  : $harness_status"
echo "papier          : $paper_status"

if ((failures > 0)); then
  echo "STATUT : ECHEC ($failures etape(s))"
  exit 1
fi
if [[ $harness_status == BLOQUE* ]]; then
  echo "Compatibilite Cast3M : NON PROUVEE (oracle BLOQUE)"
fi
echo "STATUT : reproduction terminee"
exit 0
