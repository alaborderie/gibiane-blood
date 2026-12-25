#!/usr/bin/env python3
"""One factor written in many ways, and independent errors that must not cancel.

`scale`: a reaction of up to 1e17 is taken twice with the same factor, written as
a decimal, a quotient, a computed real, an item of a list or a point of a curve;
0.01 is left, in RESO and in PASAPAS. `pair`: two such reactions, at the two ends of
a chain held in its middle, are multiplied by a third or by decimals, then joined by
a relation, a stop or bars, next to a load of 1. Each number shown must be right, or
the binary must refuse; it may not when every factor is a decimal or an exact
quotient of the field itself. Usage: check_decimals.py [BINARY] [COUNT]"""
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
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
STIFF = 1000


def short_decimals():
    """Decimals whose real has few digits in base two: they look exact and are not."""
    found = []
    for m in range(1, 100000):
        n = (m / 1e7).as_integer_ratio()[0]
        while n % 2 == 0:
            n //= 2
        if n < 2**40 and Fraction(m / 1e7) != Fraction(m, 10**7):
            found.append(m)
    return found


SHORT = short_decimals()


def times(rng, field, m, p):
    """`field` times m / 10^p; whether nothing in it is rounded."""
    k = format(Fraction(m, 10**p).__float__(), ".15g")
    k = k if "." in k or "e" in k else k + "."
    k = k.replace("e", "E") if "." in k.split("e")[0] else k.replace("e", ".E")
    return rng.choice([
        (f"({field} * {k})", True), (f"({field} * {m}. / 1.E{p})", True), (f"({field} / 1.E{p} * {m}.)", True),
        (f"(COLI {field} {k})", True), (f"({k} * {field})", True), (f"({field} * 3. * {k} / 3.)", True),
        (f"({field} * ({m}. / 1.E{p}))", False), (f"({field} * (1. - (1. - {k})))", False),
        (f"({field} * (EXTR (PROG 5. {k}) 2))", True), (f"({field} * (EXTR (PROG 5. ({m}. / 1.E{p})) 2))", False),
        (f"({field} * (IPOL 1. (PROG 0. 1.) (PROG 0. {k})))", True), (f"({field} / (1.E{p} / {m}.))", False),
        (f"({field} * ({k} ** 1))", False), (f"({field} * (ABS (0. - {k})))", False),
    ])


def show(name, value):
    return f"MESS '{name}' {value};"


def scale(seed):
    rng = random.Random(f"scale {seed}")
    m, p = (rng.choice(SHORT), 7) if rng.random() < 0.6 else (rng.randint(1, 99999), rng.randint(1, 9))
    if rng.random() < 0.2:
        m, p = 10**15 // rng.randint(3, 999), 15
    big = rng.choice(["1.E17", "3.E16", "1.E13", "250."])
    (one, sure), (two, safe) = times(rng, "R", m, p), times(rng, "R", m, p)
    order = rng.choice([f"({one} - {two}) ET S", f"S ET ({one} - {two})", f"({one} ET S) - {two}"])
    k = Fraction(m, 10**p)
    lines = [
        "OPTI DIME 2 ELEM SEG2 MODE PLAN; P0 = 0. 0.; P1 = 1. 0.; L = DROI 1 P0 P1; M = MODE L MECANIQUE ELASTIQUE BARR;",
        f"MA = MATE M YOUN {STIFF}. SECT 1.; BL = (BLOQ UY L) ET (BLOQ UX P0); K = (RIGI M MA) ET BL; S = FORC FX 0.01 P1;",
        f"B = {rng.choice(['BLOQ MAXI UX P1', 'BLOQ UX P1', 'RELA 1. UX P1'])}; U = RESO (K ET B) (FORC FX {big} P1); R = REAC B U;",
    ]
    if rng.random() < 0.6:
        lines += [f"V = {order};", show("V", "(EXTR V FX P1)"), "X = RESO K V;", show("X", "(EXTR X UX P1)")]
        want = {"V": Fraction(1, 100), "X": Fraction(1, 100 * STIFF)}
    else:
        # The factor is a point of the curve, met or between two others.
        sure = False
        text = format(float(k), ".15g")
        text = text if "." in text or "e" in text else text + "."
        text = text.replace("e", "E") if "." in text.split("e")[0] else text.replace("e", ".E")
        curve = rng.choice([f"(PROG 0. 1.) (PROG 0. {text})", f"(PROG 0. 1. 2.) (PROG 0. {text} 0.)", f"(PROG 0. 2.) (PROG 0. (2. * {text}))", f"(PROG 0. 1.) (PROG 0. ({m}. / 1.E{p}))"])
        lines += [f"E = EVOL MANU {curve}; E1 = EVOL MANU (PROG 0. 1.) (PROG 0. 1.); TB = TABLE; TB . MODELE = M; TB . CARACTERISTIQUES = MA; TB . BLOCAGES_MECANIQUES = BL; TB . TEMPS_CALCULES = PROG 0. 1.;",
                  f"TB . CHARGEMENT = {' ET '.join(rng.sample([f'(CHAR MECA R E)', f'(CHAR MECA (0. - 1. * {two}) E1)', '(CHAR MECA S E1)'], 3))};", "PASAPAS TB; G = TB . DEPLACEMENTS . 1;", show("G", "(EXTR G UX P1)")]
        want = {"G": Fraction(1, 100 * STIFF)}
    return lines, want, sure and safe, Fraction(1, 100)


def pair(seed):
    """u0 at one end, u3 at the other, each on its spring of 1000."""
    rng = random.Random(f"pair {seed}")
    big = rng.choice([Fraction(10) ** 17, Fraction(10) ** 16, Fraction(10) ** 12, Fraction(300)])
    m, p = rng.choice([(1, 1), (7, 2), (rng.choice(SHORT), 7), (rng.randint(1, 999), 4)])
    third = rng.random() < 0.7
    if third:
        share = Fraction(1, 3)
        forms = [("({} * (1. / 3.))", False), ("({} * (1. - (2. / 3.)))", False), ("({} / 3.)", True), ("({} * (2. / 6.))", False), ("({} / 1.5 * 0.5)", True), ("({} * ((2. / 3.) - (1. / 3.)))", False), ("({} * (EXTR (PROG (1. / 3.)) 1))", False)]
        (a, sa), (c, sc) = rng.choice(forms), rng.choice(forms)
        a, c = a.format("A"), c.format("C")
    else:
        share = Fraction(m, 10**p)
        (a, sa), (c, sc) = times(rng, "A", m, p), times(rng, "C", m, p)
    link = rng.choice(["sum", "sum", "high", "low", "bars"])
    small, at = rng.choice([Fraction(1), Fraction(-1), Fraction(1, 100)]), rng.choice([0, 3])
    # Opposite reactions under bars that pass forces on; equal ones for a sum.
    other = -1 if link == "bars" else 1
    parts = [a, c, f"(FORC FX {float(small)} P{at})"]
    rng.shuffle(parts)
    ends = " ET ".join(rng.sample(["(DROI 1 P0 P1)", "(DROI 1 P1 P2)", "(DROI 1 P2 P3)"], 3))
    lines = [
        "OPTI DIME 2 ELEM SEG2 MODE PLAN; P0 = 0. 0.; P1 = 1. 0.; P2 = 2. 0.; P3 = 3. 0.;",
        f"L = {ends}; M = MODE L MECANIQUE ELASTIQUE BARR; MA = MATE M YOUN {STIFF}. SECT 1.; KM = RIGI M MA; BY = BLOQ UY L; B1 = BLOQ UX P1; B2 = BLOQ UX P2; K = KM ET BY ET B1 ET B2;",
        f"AA = BLOQ UX P0; CC = BLOQ UX P3; U = RESO (K ET AA ET CC) ((FORC FX {-float(big)!r} P0) ET (FORC FX {float(-other * big)!r} P3)); A = REAC AA U; C = REAC CC U;".replace("e+", ".E" if "." not in repr(float(big)).split("e")[0] else "E"),
    ]
    f0 = share * big + (small if at == 0 else 0)
    f3 = share * big * other + (small if at == 3 else 0)
    if link == "bars":
        # Held at P0's side only: P1 alone.
        lines.append(f"V = {' ET '.join(parts)}; Y = RESO (KM ET BY ET B1) V;")
        u0 = f0 / STIFF
        u3 = f3 * 2 / STIFF
        if big > 300:
            u3 = None
    else:
        sense = {"sum": "", "high": "MAXI ", "low": "MINI "}[link]
        lines.append(f"H = RELA {sense}1. UX P0 + 1. UX P3; V = {' ET '.join(parts)}; Y = RESO (K ET H) V;")
        u0, u3 = f0 / STIFF, f3 / STIFF
        over = u0 + u3
        if link == "sum" or (link == "high" and over > 0) or (link == "low" and over < 0):
            u0, u3 = u0 - over / 2, u3 - over / 2
    want = {"Y": u0}
    lines.append(show("Y", "(EXTR Y UX P0)"))
    if u3 is not None:
        want["Z"] = u3
        lines.append(show("Z", "(EXTR Y UX P3)"))
    lines += ["T = Y + (Y * 0.1);", show("T", "(EXTR T UX P0)")]
    want["T"] = u0 * Fraction(11, 10)
    return lines, want, sa and sc, abs(small) / STIFF


def check(family, seed, folder):
    lines, want, sure, small = family(seed)
    path = folder / f"{family.__name__}_{seed}.dgibi"
    path.write_text("\n".join(lines))
    run = subprocess.run([BINARY, path], capture_output=True, text=True, timeout=60)
    out = run.stdout + run.stderr
    path.unlink()
    where = f"cas {family.__name__} {seed}"
    if "ERREUR" in out and ("precision insuffisante" not in out or sure):
        return f"{where} : refus {out[-260:]}\n" + "\n".join(lines)
    found = 0
    for name, exact in want.items():
        told = re.search(rf"^ {name}\s+(\S+)", out, re.M)
        if told is None:
            if "ERREUR" not in out:
                return f"{where} : {name} absent"
            continue
        # Beside the small number, or 13 digits shown.
        if abs(Fraction(told[1]) - exact) > abs(exact) / 10**12 + small / 10**5:
            return f"{where} : {name} vaut {told[1]} au lieu de {float(exact)}\n" + "\n".join(lines)
        found += 1
    return found, len(want) - found


def main() -> int:
    wrong = 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(6) as pool:
        for family in (scale, pair):
            results = list(pool.map(lambda s: check(family, s, Path(folder)), range(COUNT)))
            bad = [r for r in results if isinstance(r, str)]
            for line in bad[:5]:
                print(line)
            good = [r for r in results if not isinstance(r, str)]
            wrong += len(bad) + (not sum(r[0] for r in good))
            print(f"{family.__name__} : {sum(r[0] for r in good)} nombres exacts, {sum(r[1] for r in good)} refuses, {len(bad)} ecarts sur {COUNT} cas")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
