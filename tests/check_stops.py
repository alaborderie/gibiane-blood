#!/usr/bin/env python3
"""Random beams on random one-sided stops, checked from what the binary prints.

For a convex problem three conditions are sufficient: no stop is crossed, none
pulls, and a stop that pushes is touched. A refusal is accepted only when the
beam has no other support and its loads pass through one stop, about which it
can then turn freely. Two beams out of three come with forces of 1e11 on a
support or on another beam and its stop, which must change nothing; stiffnesses
and loads are assembled in random order. Usage: check_stops.py [BINARY] [COUNT]"""
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build/gibiane-blood").resolve()
COUNT = int(sys.argv[2]) if len(sys.argv) > 2 else 2000


def problem(seed: int):
    rng = random.Random(seed)
    n = rng.choice([10, 40, 150])
    clamped = rng.random() < 0.6
    law, shear = ("TIMO", "SECY 0.5") if seed % 2 else ("POUT", "")
    loads = [(rng.randint(2, n + 1), rng.uniform(-200, 200)) for _ in range(rng.randint(2, 8))]
    stops = []
    for i in range(1, n + 2):
        if clamped:
            if i > 1 and rng.random() < 0.6:
                side = rng.choice(["MINI", "MAXI"])
                stops.append((side, i, rng.choice([0, 1, 1]) * rng.uniform(0, 0.01) * (-1 if side == "MINI" else 1)))
        else:
            stops += [("MINI", i, -rng.uniform(0.001, 0.01)), ("MAXI", i, rng.uniform(0.001, 0.01))]
    heavy = [None, "support", "beam"][seed % 3]
    lines = [f"OPTI DIME 2 ELEM SEG2 MODE PLAN; A = 0. 0.; B = 10. 0.; L = DROI {n} A B;",
             f"M = MODE L MECANIQUE ELASTIQUE {law};",
             f"KL = RIGI M (MATE M YOUN 1.E6 NU 0.3 SECT 1. INRZ 1.E-2 {shear});"]
    stiff = ["KL", "(BLOQ UX L)"] + ["(BLOQ UY RZ A)"] * clamped
    force = [f"(FORC FY {f:.6f} (L POIN {i}))" for i, f in loads]
    for k, (side, i, gap) in enumerate(stops):
        lines.append(f"C{k} = BLOQ {side} UY (L POIN {i}); D{k} = DEPI C{k} {gap:.9f};")
        stiff.append(f"C{k}")
        force.append(f"D{k}")
    if heavy == "support":
        force.append(f"(FORC {'FY' if clamped else 'FX'} {rng.choice([-1, 1])}.E11 A)")
    if heavy == "beam":
        side = rng.choice(["MINI", "MAXI"])
        lines += ["G = 0. 9.; H = 1. 9.; LH = DROI 2 G H; MH = MODE LH MECANIQUE ELASTIQUE POUT;",
                  f"KH = RIGI MH (MATE MH YOUN 1.E6 NU 0.3 SECT 1. INRZ 1.E-2); CH = BLOQ {side} UY H;"]
        stiff += ["KH", "(BLOQ UX LH)", "(BLOQ UY RZ G)", "CH"]
        force.append(f"(FORC FY {'-' if side == 'MINI' else ''}1.E11 H)")
    rng.shuffle(stiff)
    rng.shuffle(force)
    # One ET per line: a long directive is hard to read when a case fails.
    lines.append(f"K = {stiff[0]}; F = {force[0]};")
    lines += [f"K = K ET {k};" for k in stiff[1:]] + [f"F = F ET {f};" for f in force[1:]]
    lines.append("U = RESO K F;")
    lines += [f"MESS 'R' (EXTR U UY (L POIN {i})) (EXTR (REAC C{k} U) FY (L POIN {i}));" for k, (_, i, _) in enumerate(stops)]
    return "\n".join(lines), stops, loads, clamped


def check(seed: int, folder: Path):
    source, stops, loads, clamped = problem(seed)
    deck = folder / f"{seed}.dgibi"
    deck.write_text(source)
    out = subprocess.run([BINARY, deck], capture_output=True, text=True, timeout=60).stdout
    deck.unlink()
    shown = re.findall(r"^ R\s+(\S+)\s+(\S+)", out, re.M)
    if len(shown) != len(stops):
        pivot = sum(i * f for i, f in loads) / sum(f for _, f in loads)
        free = not clamped and abs(pivot - round(pivot)) < 1e-6 and "[MATRICE SINGULIERE]" in out
        return "libre" if free else f"cas {seed} : {out[:300]}"
    for (side, i, gap), pair in zip(stops, shown):
        up = 1 if side == "MINI" else -1
        room, push = (float(pair[0]) - gap) * up, float(pair[1]) * up
        if room < -1e-9 or push < -1e-5 or (push > 0 and room > 1e-9):
            return f"cas {seed} : {side} au point {i}, jeu {room}, poussee {push}"
    return "ok"


def main() -> int:
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        found = list(pool.map(lambda s: check(s, Path(folder)), range(COUNT)))
    wrong = [f for f in found if f not in ("ok", "libre")]
    for line in wrong:
        print(line)
    print(f"{found.count('ok')} equilibres verifies, {found.count('libre')} refus justifies, {len(wrong)} ecarts sur {COUNT}")
    return 1 if wrong or not found.count("ok") else 0


if __name__ == "__main__":
    sys.exit(main())
