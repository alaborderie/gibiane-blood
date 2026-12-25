#!/usr/bin/env python3
"""Random imposed values, factors, loads and curve knots that rounding blurred.

Each number `x` of a bar held at A and driven at B is written as is, or as
`(big + x) - big`, which loses digits. The bar then answers through BLOQ or RELA,
one-sided or not, in RESO and in PASAPAS. The exact answer comes from fractions: the
binary must give it, to a millionth of the smallest force of the script, or refuse.
Numbers that lose nothing must never be refused.
Usage: check_imposed.py [BINARY] [COUNT]"""
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/gibiane-blood").resolve()
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 3000


def check(seed: int, folder: Path) -> str:
    rng = random.Random(seed)
    blurred = []

    def told(x: str) -> str:
        """`x`, or a sum that gives it with fewer digits."""
        if rng.random() < 0.6:
            return x
        big = f"1.E{rng.randint(0, 15)}"
        blurred.append((big, x))
        return f"(({big} + {x}) - {big})"

    young = rng.choice(["1000.", "2.1E9", "7.E4"])
    k = Fraction(young)
    sense = rng.choice(["", "", "MAXI", "MINI"])
    d = rng.choice(["0.001", "0.1", "0.25", "3.E-5"])
    c = rng.choice(["1.", "0.1", "3.", "1.E-3"]) if rng.random() < 0.5 else None
    place = Fraction(d) / Fraction(c or 1)
    # A push that nearly balances the bar at that place, and a small one.
    near = f"{float(k * place):.6g}" if rng.random() < 0.7 else "10."
    near = near if "." in near or "e" in near else near + "."
    small = rng.choice(["0.01", "3.", "1.E-4", "-0.05"])
    push = Fraction(near) + Fraction(small)
    pull = k * place - push
    free = sense == "MAXI" and pull > 0 or sense == "MINI" and pull < 0
    want = {"R": Fraction(0) if free else pull, "U": push / k if free else place}
    support = f"RELA {sense} C UX B" if c else f"BLOQ {sense} UX B"
    lines = ["OPTI DIME 2 ELEM SEG2 MODE PLAN; A = 0. 0.; B = 1. 0.; L = DROI 1 A B;",
             f"M = MODE L MECANIQUE ELASTIQUE BARR; E = MATE M YOUN {young} SECT 1.; H = (BLOQ UX A) ET (BLOQ UY L);",
             f"D = {told(d)}; C = {told(c or '1.')};",
             f"Q = {support}; F1 = FORC FX {told(near)} B; F2 = FORC FX {small} B;"]
    if not c and not sense and rng.random() < 0.5:
        # The knot at time 1 may be known to its rounding only.
        lines += [f"EU = EVOL MANU (PROG 0. {told('1.')} 2.) (PROG 0. 1. {rng.choice(['1.', '5.', '1.E6'])});",
                  "T = TABLE; T . MODELE = M; T . CARACTERISTIQUES = E; T . BLOCAGES_MECANIQUES = H ET Q; T . TEMPS_CALCULES = PROG 0. 1.;",
                  "T . CHARGEMENT = (CHAR DIMP (DEPI Q D) EU) ET (CHAR MECA F1 EU) ET (CHAR MECA F2 EU); PASAPAS T;",
                  "U = T . DEPLACEMENTS . 1; R = T . REACTIONS . 1;"]
    else:
        lines.append("K = (RIGI M E) ET H ET Q; U = RESO K ((DEPI Q D) ET F1 ET F2); R = REAC Q U;")
    lines.append("MESS 'U' (EXTR U UX B);\nMESS 'R' (EXTR R FX B);")
    path = folder / f"{seed}.dgibi"
    path.write_text("\n".join(lines) + "\n")
    run = subprocess.run([BINARY, path], capture_output=True, text=True, timeout=60)
    out = run.stdout + run.stderr
    got = dict(re.findall(r"^ ([UR])\s+(\S+)", out, re.M))
    # Reals alone, as PASAPAS uses, round forces of this size.
    size = max(abs(k * place), abs(push))
    least = min(abs(Fraction(small)), abs(Fraction(near)), k * place)
    slack = {"R": 2e-6 * max(abs(want["R"]), least) + 1e-14 * size}
    # A place alone is shown as the number that the script made of it.
    shift = max((abs(Fraction(float(b) + float(x) - float(b)) - Fraction(x)) for b, x in blurred if x == d), default=0) / Fraction(c or 1)
    slack["U"] = 2e-6 * max(abs(want["U"]), least / k) + 1e-14 * size / k + shift
    for name, x in got.items():
        if abs(Fraction(x) - want[name]) > slack[name]:
            return f"cas {seed} : {name} vaut {x} au lieu de {float(want[name])}\n{path.read_text()}"
    path.unlink()
    if len(got) == 2:
        return "exact"
    if "precision insuffisante" not in out:
        return f"cas {seed} : {out[-300:]}"
    # Two loads may be too far apart for the reals of PASAPAS.
    return "refus" if blurred or "pres dans un reel" in out else f"cas {seed} : refus sans raison, {out[-300:]}"


def main() -> int:
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(6) as pool:
        found = list(pool.map(lambda s: check(s, Path(folder)), range(COUNT)))
    wrong = [line for line in found if line not in ("exact", "refus")]
    print("\n".join(wrong))
    print(f"{found.count('exact')} reponses exactes, {found.count('refus')} refus, {len(wrong)} ecarts sur {COUNT} cas")
    return 1 if wrong or "exact" not in found else 0


if __name__ == "__main__":
    sys.exit(main())
