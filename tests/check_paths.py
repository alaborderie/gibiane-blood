#!/usr/bin/env python3
"""Reactions taken through every way to solve, against exact fractions.

A chain of three springs, held at its end by a blocking, a one-sided one or a
relation, carries loads from 1e-6 to 1e17. Its reaction goes through operations
that cancel it, or nearly, next to a small number of the script, then through a
second and a third RESO, with and without the support, and through PASAPAS. Each
number shown must be right beside the smallest number of the script, or the binary
must refuse. It may do so for a third computed by the script, which is not a third,
and for a step of PASAPAS, which takes reals; never for an ordinary script, whose
numbers are less than 1e6 apart. Usage: check_paths.py [BINARY] [COUNT]"""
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
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
STIFF = 1000
SUPPORTS = {
    "bloq": "BLOQ UX P3",
    "maxi": "BLOQ MAXI UX P3",
    "mini": "BLOQ MINI UX P3",
    "rela": "RELA 1. 'UX' P3",
    "near": "RELA MAXI 1.E-8 'UX' P0 + 1. 'UX' P3",
}
# What is left of a field `{0}` by each operation, as a share of it.
WAYS = [
    ("({0} * 0.1) - ({0} / 10.)", "0"), ("({0} * (1. / 3.)) - ({0} / 3.)", "0"), ("({0} * 0.7) - ({0} * 7. / 10.)", "0"),
    ("{0} * 0.1 * 10.", "1"), ("{0} / 0.3 * 0.3", "1"), ("{0} / 7. * 7.", "1"), ("(COLI {0} 0.6 {0} 0.4)", "1"),
    ("(0. - 1.) * {0}", "-1"), ("({0} * 3.) - (2. * {0})", "1"), ("{0} - {0}", "0"), ("{0} ET {0}", "2"),
    ("({0} * (1. / 3.)) ET ({0} / 1.5)", "1"),
]


def held(loads):
    """The reaction at the held end P3 and the motions, P0 and P3 held."""
    a, b, c = loads
    u1, u2 = (2 * a + b) / Fraction(3 * STIFF), (a + 2 * b) / Fraction(3 * STIFF)
    return -STIFF * u2 - c, [u1, u2, Fraction(0)]


def loose(loads):
    """The motions with P0 held alone."""
    a, b, c = loads
    u1 = (a + b + c) / Fraction(STIFF)
    u2 = u1 + (b + c) / Fraction(STIFF)
    return [u1, u2, u2 + c / Fraction(STIFF)]


def case(seed: int):
    rng = random.Random(seed)
    kind = rng.choice(list(SUPPORTS))
    big = rng.choice(["1.E17", "1.E17", "3.E16", "1.E12", "1.E6", "250.", "0.7"])
    if kind == "mini":
        big = "-" + big
    small = rng.choice(["1.", "0.01", "-3.", "0.3", "1.E-6"])
    first = [Fraction(0), Fraction(0), Fraction(0)]
    where = rng.randint(1, 3)
    first[where - 1] = Fraction(big)
    pull, _ = held(first)
    way, share = rng.choice(WAYS)
    spot = rng.randint(1, 3)
    order = rng.random() < 0.5
    added = f"(FORC FX {small} P{spot})"
    made = way.format("R")
    lines = [
        "OPTI DIME 2 ELEM SEG2 MODE PLAN; " + " ".join(f"P{n} = {n}. 0.;" for n in range(4)),
        "L = (DROI 1 P0 P1) ET (DROI 1 P1 P2) ET (DROI 1 P2 P3); M = MODE L MECANIQUE ELASTIQUE BARR;",
        f"MA = MATE M YOUN {STIFF}. SECT 1.; BL = (BLOQ UY L) ET (BLOQ UX P0); K = (RIGI M MA) ET BL;",
        f"B = {SUPPORTS[kind]}; U = RESO (K ET B) (FORC FX {big} P{where}); R = REAC B U;",
        # A sum starts with parentheses: operators have no precedence.
        f"V = ({made}) ET {added};" if order else f"V = {added} ET ({made});",
    ]
    want = {}
    sent = [Fraction(0), Fraction(0), Fraction(share) * pull]
    sent[spot - 1] += Fraction(small)
    lines.append(f"MESS 'V' (EXTR V FX P{spot});")
    want["V"] = sent[spot - 1], 1
    lines.append("X = RESO K V; MESS 'X1' (EXTR X UX P1); MESS 'X3' (EXTR X UX P3);")
    want["X1"], want["X3"] = (loose(sent)[0], STIFF), (loose(sent)[2], STIFF)
    # The load and what the support gives back, in one field or as two solutions.
    lines.append(f"FA = (FORC FX {big} P{where}) ET {added}; BB = BLOQ UX P3; Y = RESO (K ET BB) FA; Q = REAC BB Y; Z = Q - R;")
    lines.append("MESS 'Z' (EXTR Z FX P3); T = RESO K Z; MESS 'T' (EXTR T UX P3);")
    only = [Fraction(0)] * 3
    only[spot - 1] = Fraction(small)
    want["Z"] = held(only)[0], 1
    want["T"] = loose([0, 0, held(only)[0]])[2], STIFF
    lines.append(f"W = ((RESO K R) + (RESO K {added})) - (RESO K R); MESS 'W' (EXTR W UX P3);")
    want["W"] = loose(only)[2], STIFF
    lines.append("E = EVOL MANU T (PROG 0. 1.) F (PROG 0. 1.); TB = TABLE; TB . MODELE = M; TB . CARACTERISTIQUES = MA; TB . BLOCAGES_MECANIQUES = BL;")
    lines.append(f"TB . CHARGEMENT = (CHAR MECA ({made}) E) ET (CHAR MECA {added} E); TB . TEMPS_CALCULES = PROG 0. 1.;")
    lines.append("PASAPAS TB; G = TB . DEPLACEMENTS . 1; MESS 'G' (EXTR G UX P3);")
    want["G"] = want["X3"]
    apart = abs(Fraction(big) / Fraction(small)) < 10**6
    return lines, want, abs(Fraction(small)), apart


def check(seed: int, folder: Path):
    lines, want, small, ordinary = case(seed)
    found = 0
    # A refusal ends the script: try each number alone after what it needs.
    groups = [("V", "X1", "X3"), ("Z", "T"), ("W",), ("G",)]
    starts = [(5, 7), (7, 9), (9, 10), (10, 13)]
    for names, (a, b) in zip(groups, starts):
        path = folder / f"{seed}.dgibi"
        path.write_text("\n".join(lines[:5] + lines[a:b]))
        run = subprocess.run([BINARY, path], capture_output=True, text=True, timeout=60)
        out = run.stdout + run.stderr
        rounds = "(1. / 3.)" in lines[4] or names == ("G",)
        if "ERREUR" in out and ("precision insuffisante" not in out or ordinary or not rounds):
            return f"cas {seed} : {out[-250:]}\n" + "\n".join(lines[3:5] + lines[a:b])
        for name in names:
            told = re.search(rf"^ {name}\s+(\S+)", out, re.M)
            if told is None:
                continue
            exact, stiff = want[name]
            if abs(Fraction(told[1]) - exact) > abs(exact) / 10**6 + small / stiff / 10**5:
                return f"cas {seed} : {name} vaut {told[1]} au lieu de {float(exact)}\n" + "\n".join(lines[3:5] + lines[a:b])
            found += 1
    return found


def main() -> int:
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda s: check(s, Path(folder)), range(COUNT)))
    wrong = [r for r in results if isinstance(r, str)]
    for line in wrong[:10]:
        print(line)
    told = sum(r for r in results if isinstance(r, int))
    print(f"{told} nombres exacts sur {7 * COUNT}, {7 * (COUNT - len(wrong)) - told} refuses, {len(wrong)} ecarts sur {COUNT} cas")
    return 1 if wrong or not told else 0


if __name__ == "__main__":
    sys.exit(main())
