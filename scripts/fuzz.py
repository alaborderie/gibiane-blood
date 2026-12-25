#!/usr/bin/env python3
"""Mutates the case scripts and checks that the binary always ends cleanly:
exit 0, or exit 1 with a `***** ERREUR` line. Usage: fuzz.py [BINARY] [COUNT] [SEED]"""
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/gibiane-blood").resolve()
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
RNG = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 1)
SOURCES = [c.read_text() for c in sorted((ROOT / "cases").rglob("*.dgibi"))]
TOKEN = re.compile(r"'[^'\n]*'|[A-Za-z&_]\w*|[\d.]+(?:E[-+]?\d+)?|\S|\s+")
POOL = [t for s in SOURCES for t in TOKEN.findall(s) if t.strip()] + ["0", "-1", "0.", "1.E300", "(0. 0.)", "'", "99999999999", "9223372036854775807", "-9223372036854775808", "PAS", "NPAS", "ABS"]


def mutate(source: str) -> str:
    tokens = TOKEN.findall(source)
    for _ in range(RNG.randint(1, 3)):
        i = RNG.randrange(len(tokens))
        action = RNG.randrange(3)
        if action == 0:
            tokens[i] = ""
        elif action == 1:
            tokens[i] = " " + RNG.choice(POOL) + " "
        else:
            tokens.insert(i, " " + RNG.choice(POOL) + " ")
    return "".join(tokens)


def run(job: tuple[int, str]) -> tuple[str, str | None]:
    """How the script ended, and a report when it is not clean."""
    n, source = job
    path = Path(FOLDER) / f"{n}.dgibi"
    path.write_text(source)
    try:
        r = subprocess.run([BINARY, path], capture_output=True, timeout=5)
    except subprocess.TimeoutExpired:
        # A REPETER without a count loops until QUITTER: endless is correct there.
        endless = re.search(r"\bREPE\w*\s+\w+\s*;", source)
        return ("boucle sans fin voulue", None) if endless else ("temps depasse", source)
    if r.returncode == 0:
        return "sans erreur", None
    kind = re.search(rb"^\*{5} ERREUR \[(.+?)\]", r.stdout, re.M)
    if r.returncode == 1 and kind:
        return kind[1].decode(), None
    return "arret brutal", f"code {r.returncode} {r.stderr[-600:].decode(errors='replace')}\n{source}"


with tempfile.TemporaryDirectory() as FOLDER, ThreadPoolExecutor(4) as pool:
    ends = list(pool.map(run, [(n, mutate(RNG.choice(SOURCES))) for n in range(COUNT)]))
bad = [report for _, report in ends if report]
for kind, n in Counter(kind for kind, _ in ends).most_common():
    print(f"{n:6} {kind}")
for b in bad[:5]:
    print(b, "\n---")
print(f"{COUNT - len(bad)}/{COUNT} fins propres")
sys.exit(1 if bad else 0)
