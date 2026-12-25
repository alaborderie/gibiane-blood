#!/usr/bin/env python3
"""Runs every .dgibi case on the native binary and checks what its header expects.

`* ATTENDU name = value rtol` wants a printed `name = value`; `* ERREUR KIND line`
wants that diagnostic and a non-zero exit. Usage: run_cases.py [BINARY] [DIR...]
"""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FLOAT = r"[-+]?\d+(?:\.\d*)?(?:[ED][-+]?\d+)?"


def check(binary: Path, case: Path) -> list[str]:
    source = case.read_text()
    run = subprocess.run([binary, case], capture_output=True, text=True, timeout=60)
    problems = []
    error = re.search(r"^\* ERREUR (.+) (\d+)$", source, re.M)
    if error:
        wanted = f"***** ERREUR [{error[1]}] {case}:{error[2]} :"
        if run.returncode != 1 or not any(l.startswith(wanted) for l in run.stdout.splitlines()):
            problems.append(f"attendu : {wanted}, obtenu (code {run.returncode}) : {run.stdout.strip()}")
        return problems
    if run.returncode != 0:
        return [f"code {run.returncode} : {run.stdout}{run.stderr}".strip()]
    expected = re.findall(rf"^\* ATTENDU (\S+) = ({FLOAT}) (\S+)$", source, re.M)
    if not expected:
        return ["aucune valeur attendue dans l'en-tete"]
    printed = dict(re.findall(rf"^ (\S+) = +({FLOAT})$", run.stdout, re.M))
    for name, value, rtol in expected:
        want = float(value)
        got = float(printed.get(name, "nan"))
        ok = abs(got - want) <= float(rtol) * abs(want)
        print(f"  {name} = {got!r} (attendu {want!r}) {'ok' if ok else 'ECART'}")
        if not ok:
            problems.append(f"{name} : {got!r} au lieu de {want!r}")
    return problems


def main() -> int:
    binary = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/gibiane-blood").resolve()
    folders = [Path(d) for d in sys.argv[2:]] or [ROOT / "cases"]
    cases = sorted(c for d in folders for c in d.rglob("*.dgibi"))
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda c: check(binary, c), cases))
    for case, problems in zip(cases, results):
        print("ECHEC" if problems else "ok   ", case)
        for p in problems:
            print("     ", p)
    failed = sum(map(bool, results))
    print(f"{len(cases) - failed}/{len(cases)} cas reussis")
    return 1 if failed or not cases else 0


if __name__ == "__main__":
    sys.exit(main())
