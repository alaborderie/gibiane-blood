#!/usr/bin/env python3
"""Random relations on a chain of springs, checked against an exact solution.

Half of the chains also lean on bars that stand almost upright, or not.
Relations come with twins, true multiples and nearly proportional ones, near 0
or 1e11. The exact answer is found with fractions, trying every set of active
relations. The binary must give it in any order, or refuse in every order; when
an answer exists, refusing is accepted only next to an equality (or a MAXI and a
MINI that make one), which a nearly proportional relation repeats to rounding.
Reactions are checked node by node, asked together and one by one, with a large
load elsewhere every third time, then put back as loads in place of the relations.
Usage: check_relations.py [BINARY] [COUNT]"""
import itertools
import math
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
FLIP = {"MAXI": "MINI", "MINI": "MAXI", "": ""}


def problem(seed: int):
    """(far, held end or None, loads, relations as (sense, {node: factor}, value))"""
    rng = random.Random(seed)
    far = rng.choice([0, 0, 1000, 10**11])
    end = far + rng.choice([-1, 0, 1]) if rng.random() < 0.4 else None
    loads = [rng.randint(-5, 5) for _ in range(3)]
    relations = []
    while len(relations) < rng.randint(2, 4):
        if relations and rng.random() < 0.8:
            sense, terms, value = rng.choice(relations)
            kind = rng.choice(["twin", "multiple", "near", "near", "side"])
            if kind == "multiple":
                by = rng.choice([2, 3, -1, -4, 0.5])
                sense, terms, value = sense if by > 0 else FLIP[sense], {n: f * by for n, f in terms.items()}, value * by
            if kind == "near":
                n = rng.choice(list(terms))
                terms = {**terms, n: terms[n] * (1 - rng.choice([1, -1]) * rng.choice([5e-14, 1e-12, 1e-6]))}
            if kind == "side":
                sense = rng.choice(["MAXI", "MINI"])
        else:
            a, b = rng.sample(range(4), 2)
            sense, terms, value = rng.choice(["MAXI", "MINI", "MAXI", "MINI", ""]), {a: 1.0, b: -1.0}, rng.choice([0.0, 0.0, 0.5, -0.25])
        relations.append((sense, terms, value))
    return far, end, loads, relations


def tiny(seed: int):
    """The same with factors down to 1e-24: multipliers reach 1e33."""
    return framed(seed, (1e-24, 1e-21, 1e-21, 1e-15, 1e-12))


def framed(seed: int, sizes=(1e-8, 1e-8, 1e-4, 0.5, 1.0, 300.0, 1e6)):
    """An equality, often made of two opposite relations, with two that differ
    from it by a small part of one factor: together they may leave one point, far
    below or above the scale of the values given."""
    rng = random.Random(f"framed {seed}")
    a, b = rng.sample((1, 2, 3), 2)
    small = rng.choice(sizes)
    terms = {a: small, b: -1.0}
    if rng.random() < 0.3:
        terms[6 - a - b] = rng.choice([1e-6, 0.5, -2.0])
    value = rng.choice([0.0, 0.25, -0.25, 1e-3, 3e-9, 100.0])
    relations = [("MAXI", terms, value), ("MINI", terms, value)] if rng.random() < 0.7 else [("", terms, value)]
    part = rng.choice([5e-14, 1e-11, 5e-8, 5e-8, 1e-3])
    senses = rng.choice([("MAXI", "MAXI"), ("MAXI", "MAXI"), ("MINI", "MINI"), ("MAXI", "MINI")])
    room = rng.choice([0.0, 0.0, 0.0, 1e-16, 1e-9, 0.5])
    for sense, way in zip(senses, (1, -1)):
        by = rng.choice([1, 1, 2, -4])
        near = {**terms, a: small * (1 + way * part)}
        given = value + (room if sense == "MAXI" else -room)
        relations.append((sense if by > 0 else FLIP[sense], {n: f * by for n, f in near.items()}, given * by))
    return 0, None, [rng.randint(-5, 5) for _ in range(3)], relations


def sides(seed: int) -> dict:
    """{node: abscissa of the far end} of the bars that stand on the chain."""
    rng = random.Random(f"sides {seed}")
    return {n: n + rng.choice([-1, 1]) * rng.choice([0, 1e-9, 1e-7, 1e-5, 1e-3, 0.1, 0.75]) for n in (1, 2, 3) if rng.random() < 0.6} if seed % 2 == 0 else {}


def solve(rows, rhs):
    """Exact elimination, or None when singular."""
    m = [list(r) + [b] for r, b in zip(rows, rhs)]
    for i in range(len(m)):
        p = next((k for k in range(i, len(m)) if m[k][i]), None)
        if p is None:
            return None
        m[i], m[p] = m[p], m[i]
        m[i] = [x / m[i][i] for x in m[i]]
        for k in range(len(m)):
            if k != i and m[k][i]:
                m[k] = [x - m[k][i] * y for x, y in zip(m[k], m[i])]
    return [r[-1] for r in m]


def exact(far, end, loads, relations, bars):
    """The displacements, or None when the relations contradict each other."""
    held = {0: Fraction(far)} | ({3: Fraction(end)} if end is not None else {})
    free = [n for n in range(4) if n not in held]
    stiff = [[Fraction(STIFF * v) for v in row] for row in ([1, -1, 0, 0], [-1, 2, -1, 0], [0, -1, 2, -1], [0, 0, -1, 1])]
    force = {n: loads[n - 1] - sum(stiff[n][h] * u for h, u in held.items()) for n in free}
    for n in set(bars) & set(free):
        lean = Fraction(bars[n]) - n
        across = STIFF * lean**2 / Fraction(math.hypot(lean, 1)) ** 3
        stiff[n][n] += across
        force[n] += across * far
    rows = []
    for sense, terms, value in relations:
        way = -1 if sense == "MINI" else 1
        rows.append((sense, [way * Fraction(terms.get(n, 0)) for n in free], way * (Fraction(value) - sum(Fraction(f) * held[n] for n, f in terms.items() if n in held))))
    size = len(free)
    for count in range(size + 1):
        for active in itertools.combinations(rows, count):
            a = [[stiff[n][m] for m in free] + [r[1][i] for r in active] for i, n in enumerate(free)]
            a += [r[1] + [Fraction(0)] * count for r in active]
            x = solve(a, [force[n] for n in free] + [r[2] for r in active])
            if x is None or any(p < 0 and r[0] for p, r in zip(x[size:], active)):
                continue
            left = [b - sum(c * u for c, u in zip(row, x)) for _, row, b in rows]
            if all(g >= 0 and (s or g == 0) for g, (s, _, _) in zip(left, rows)):
                return [(held | dict(zip(free, x)))[n] - far for n in range(4)]
    return None


def forces(u, loads, bars, end):
    """The exact pull of the relations at each node that no support holds."""
    out = {}
    for n in (1, 2, 3):
        if n == 3 and end is not None:
            continue
        pull = STIFF * sum(u[n] - u[m] for m in (n - 1, n + 1) if m <= 3) - loads[n - 1]
        if n in bars:
            lean = Fraction(bars[n]) - n
            pull += STIFF * lean**2 / Fraction(math.hypot(lean, 1)) ** 3 * u[n]
        out[n] = pull
    return out


def deck(far, end, loads, relations, bars, order, seed: int) -> str:
    lines = ["OPTI DIME 2 ELEM SEG2 MODE PLAN; " + " ".join(f"P{n} = {n}. 0.;" for n in range(4)),
             "L = (DROI 1 P0 P1) ET (DROI 1 P1 P2) ET (DROI 1 P2 P3); M = MODE L MECANIQUE ELASTIQUE BARR;",
             f"K = (RIGI M (MATE M YOUN {STIFF}. SECT 1.)) ET (BLOQ UY L); B0 = BLOQ UX P0; K = K ET B0; F = DEPI B0 {far:.1f};"]
    for n, x in bars.items():
        lines.append(f"T{n} = {x!r} 1.; B{n}{n} = BLOQ UX T{n}; F = F ET (DEPI B{n}{n} {far:.1f});")
        lines.append(f"LT = DROI 1 P{n} T{n}; MT = MODE LT MECANIQUE ELASTIQUE BARR; K = (RIGI MT (MATE MT YOUN {STIFF}. SECT 1.)) ET K ET B{n}{n} ET (BLOQ UY T{n});")
    if end is not None:
        lines.append(f"B3 = BLOQ UX P3; K = K ET B3; F = F ET (DEPI B3 {end:.1f});")
    lines += [f"F = F ET (FORC FX {f}. P{n + 1});" for n, f in enumerate(loads) if f]
    # What the structure stands on without the relations, and its loads.
    lines.append("KS = K; FS = F;")
    if seed % 3 == 0:
        lines.append("F = F ET (FORC FY 1.E12 P0);")
    for k in order:
        sense, terms, value = relations[k]
        # A leading sign would be read as an operator: every factor has its own.
        told = " + ".join(f"({f!r}) 'UX' P{n}" if f >= 0 else f"(0. - {-f!r}) 'UX' P{n}" for n, f in terms.items())
        lines.append(f"R{k} = RELA {sense} {told}; K = K ET R{k}; F = F ET (DEPI R{k} {value!r});")
    lines.append("U = RESO K F; R = REAC K U;")
    lines += [f"MESS 'R' ((EXTR U UX P{n}) - {far:.1f});" for n in range(4)]
    lines.append("MESS 'S' (MAXI (EXCO (RESU R) FX));")
    used = sorted({n for _, terms, _ in relations for n in terms})
    lines.append(f"G = REAC ({' ET '.join(f'R{k}' for k in order)}) U;")
    lines += [f"MESS 'G' {n} (EXTR G FX P{n});" for n in used]
    # The same forces in place of the relations give the same displacements.
    lines.append("W = RESO KS FS G;")
    lines += [f"MESS 'W' ((EXTR W UX P{n}) - {far:.1f});" for n in range(4)]
    # One by one last: rounding may not tell their sum, which is then refused.
    lines.append(f"A = {' + '.join(f'(REAC R{k} U)' for k in reversed(order))};")
    lines += [f"MESS 'A' {n} (EXTR A FX P{n});" for n in used]
    return "\n".join(lines)


def composed_deck(text: str, relations, order, seed: int, far) -> str:
    """The same deck, up to the reactions, then `composed`."""
    used = sorted({n for _, terms, _ in relations for n in terms})
    lines = [text[: text.index("G = REAC")], *composed(order, seed, used[-1])]
    lines += [f"MESS 'V' {n} (EXTR V FX P{n});" for n in used]
    lines.append("X = RESO KS FS V;")
    lines += [f"MESS 'X' {n} ((EXTR X UX P{n}) - {far:.1f});" for n in used]
    # Ten times a tenth of one, less the sum of both, plus the other: zero.
    met = sorted({*relations[order[0]][1], *relations[order[-1]][1]})
    ends = " ET ".join(f"P{n}" for n in met)
    lines.append(f"LM = MOTS FX; TENTH = FORC FX 0.1 ({ends}); ONE = FORC FX 1. ({ends}); T1 = REAC R{order[0]} U; T2 = REAC R{order[-1]} U;")
    lines.append("N = (PSCA T1 TENTH LM LM) * 10. - (PSCA (T1 + T2) ONE LM LM) + (PSCA T2 ONE LM LM);")
    lines += [f"MESS 'N' {n} (EXTR N SCAL P{n});" for n in met]
    return "\n".join(lines)


def composed(order, seed: int, node: int):
    """The separate reactions, each through operations that leave it as it was,
    added in any order with 0.01 on P3, then 7 times that sum less 6 times it."""
    rng = random.Random(f"composed {seed}")
    lines, names = [], []
    for k in order:
        a, b = rng.choice(["3.", "7.E5", "1.E15", "0.375", rng.choice(["0.1", "1.E-30", "1.E40"])]), rng.choice(["3.", "-7.", "1.E12", rng.choice(["-0.7", "1.E25"])])
        change = rng.choice(["{0} * {1} / {1}", "{0} / {1} * {1}", "{0} / {1} / {2} * {1} * {2}", "({0} ET BIG) - BIG", "(COLI {0} {1} BIG {2}) / {1} - (BIG * {2} / {1})", "(EXCO FX {0}) * 3. - (2. * {0})", "(COLI {0} {1} {0} 5. {0} -5.) / {1}", "(ABS {0}) - (ABS {0}) + {0}", "0.5 * {0} + ({0} / 2.)"])
        lines.append(f"V{k} = {change.format(f'(REAC R{k} U)', a, b)};")
        names.append(f"V{k}")
    names.append("(FORC FX 0.01 P3)")
    rng.shuffle(names)
    return [f"BIG = FORC FX 1.E33 P{node};", *lines, f"V = {' + '.join(names)};", "V = (V * 7.) - (6. * V);"]


def pinned(relations) -> bool:
    """Whether some relation is an equality, alone or by two opposite ones."""
    def line(sense, terms, value):
        lead = terms[min(terms)]
        return FLIP[sense] if lead < 0 else sense, tuple(sorted((n, round(f / lead, 5)) for n, f in terms.items())), value / lead

    lines = [line(*r) for r in relations]
    return any(s == "" or (FLIP[s], t, v) in lines for s, t, v in lines)


# What may be refused: terms of one COLI 30 digits apart or more, as 5 times a
# reaction beside 1e40 times it. 7.E5 and 1.E15 leave digits for both.
ROUNDS = re.compile(r"\(COLI \(REAC R\d U\) 1\.E(-30|40) \(REAC ")
# Seeds whose reactions, asked one by one, were not summed for want of digits.
UNSUMMED = []
# The same after other operations on each.
UNCOMPOSED = []


def check(family, seed: int, folder: Path):
    far, end, loads, relations = family(seed)
    bars = sides(seed)
    want = exact(far, end, loads, relations, bars)
    orders = list(itertools.permutations(range(len(relations))))
    seen = set()
    for i, order in enumerate(random.Random(seed).sample(orders, min(4 if family is problem else 24, len(orders)))):
        path = folder / f"{family.__name__}_{seed}_{i}.dgibi"
        text = deck(far, end, loads, relations, bars, order, seed)
        path.write_text(text)
        run = subprocess.run([BINARY, path], capture_output=True, text=True, timeout=60)
        out = run.stdout + run.stderr
        got = [float(x) for x in re.findall(r"^ R\s+(\S+)", out, re.M)]
        if len(got) != 4:
            if "[VALEUR]" not in out and "[MATRICE SINGULIERE]" not in out:
                return f"cas {family.__name__} {seed} {order} : {out[-300:]}"
            seen.add("refus")
            continue
        seen.add("reponse")
        if want is None:
            return f"cas {family.__name__} {seed} {order} : contradiction acceptee, {got}"
        slack = 1e-12 * max(1, *map(abs, want)) + 1e-15 * far
        if any(abs(g - w) > slack for g, w in zip(got, want)):
            return f"cas {family.__name__} {seed} {order} : {got} au lieu de {[float(w) for w in want]}"
        total = float(re.search(r"^ S\s+(\S+)", out, re.M)[1])
        rounding = 1e-9 + 1e-15 * STIFF * far
        pulls = forces(want, loads, bars, end)
        # The sum of the reactions is known like the largest one at a node.
        if abs(total + sum(loads)) > rounding + 1e-12 * max(map(abs, pulls.values())):
            return f"cas {family.__name__} {seed} {order} : reactions {total} pour des charges {sum(loads)}"
        for name in "GA":
            told = re.findall(rf"^ {name}\s+(\d)\s+(\S+)", out, re.M)
            if not told and (name == "G" or "precision insuffisante, composante" not in out):
                return f"cas {family.__name__} {seed} {order} : {name} absent, {out[-200:]}"
            for n, x in told:
                if int(n) in pulls and abs(float(x) - pulls[int(n)]) > rounding + 1e-9 * abs(pulls[int(n)]):
                    return f"cas {family.__name__} {seed} {order} : {name} vaut {x} au noeud {n} au lieu de {float(pulls[int(n)])}"
            if not told:
                UNSUMMED.append(seed)
        again = [float(x) for x in re.findall(r"^ W\s+(\S+)", out, re.M)]
        if len(again) != 4 or any(abs(g - w) > slack + 1e-11 for g, w in zip(again, want)):
            return f"cas {family.__name__} {seed} {order} : second RESO {again} au lieu de {[float(w) for w in want]}"
        made = composed_deck(text, relations, order, seed, far)
        path.write_text(made)
        run = subprocess.run([BINARY, path], capture_output=True, text=True, timeout=60)
        out = run.stdout + run.stderr
        path.unlink()
        told = re.findall(r"^ V\s+(\d)\s+(\S+)", out, re.M)
        if not told:
            if "precision insuffisante, composante" not in out or not ROUNDS.search(made[made.index("BIG = "):]):
                return f"cas {family.__name__} {seed} {order} : composition absente, {out[-200:]}"
            UNCOMPOSED.append(seed)
            continue
        push = {**pulls, 3: pulls.get(3, 0) + Fraction(0.01)}
        moved = exact(far, end, [f + push[n + 1] for n, f in enumerate(loads)], [], bars)
        for n, x in told:
            if int(n) in pulls and abs(float(x) - push[int(n)]) > rounding + 1e-9 * abs(push[int(n)]):
                return f"cas {family.__name__} {seed} {order} : V vaut {x} au noeud {n} au lieu de {float(push[int(n)])}"
        reused = re.findall(r"^ X\s+(\d)\s+(\S+)", out, re.M)
        if not reused and "precision insuffisante, " in out and ROUNDS.search(made[made.index("BIG = "):]):
            UNCOMPOSED.append(seed)
            continue
        if not reused or any(abs(float(x) - moved[int(n)]) > slack + 1e-11 for n, x in reused):
            return f"cas {family.__name__} {seed} {order} : V reutilise donne {reused} au lieu de {[float(w) for w in moved]}, {out[-200:]}"
        none = re.findall(r"^ N\s+(\d)\s+(\S+)", out, re.M)
        if not none or any(abs(float(x)) > rounding for _, x in none):
            return f"cas {family.__name__} {seed} {order} : PSCA donne {none} au lieu de zero, {out[-200:]}"
    if len(seen) > 1:
        return f"cas {family.__name__} {seed} : l'ordre change la reponse"
    if want is None:
        return "contradiction"
    if "refus" in seen:
        return "prudent" if pinned(relations) else f"cas {family.__name__} {seed} : refus sans raison, {out[-200:]}"
    return "ok"


def main() -> int:
    wrong = 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(6) as pool:
        for family, count in ((problem, COUNT), (framed, COUNT // 4), (tiny, COUNT // 8)):
            UNSUMMED.clear()
            UNCOMPOSED.clear()
            found = list(pool.map(lambda s: check(family, s, Path(folder)), range(count)))
            kinds = ("ok", "contradiction", "prudent")
            for line in found:
                if line not in kinds:
                    print(line)
            missed = count - sum(map(found.count, kinds))
            wrong += missed + (not found.count("ok"))
            told = zip(kinds, ("solutions exactes", "contradictions refusees", "refus prudents"))
            print(f"{family.__name__} : " + ", ".join(f"{found.count(k)} {name}" for k, name in told) + f", {len(set(UNSUMMED))} sommes de reactions separees et {len(set(UNCOMPOSED))} compositions refusees, {missed} ecarts sur {count}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
