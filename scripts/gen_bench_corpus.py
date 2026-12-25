#!/usr/bin/env python3
"""Generate the scaling benchmark corpus corpus/bench/ (12 decks + manifest).

Stdlib only and deterministic. Edit this file, not its outputs, then rerun:
    python3 -B scripts/gen_bench_corpus.py [--out DIR]

References are closed form, never taken from an engine. No deck has run on real
Cast3M yet. The manifest is a gibiane-corpus/v1 manifest, so harness/run_suite.py
reads it too; the scaling fields (family, h, mesh, dofs) are extra keys.
"""
import argparse
import hashlib
import json
import pathlib
import sys

sys.dont_write_bytecode = True
from gen_extended_corpus import (bending_loads, g, program, q,  # noqa: E402
                                 rectangle)

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "corpus/bench"
EXACT = 1e-4  # nodally exact: only the MESS print rounding remains


def dofs(nodes, per_node, constrained):
    return {"nodes": nodes, "per_node": per_node, "total": nodes * per_node,
            "free": nodes * per_node - constrained}


def line(n, lg):
    """Two half lines, so that the mid-span node has a name."""
    return f"""OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
PM = {g(lg / 2)} 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = (DROI {n // 2} P1 PM) ET (DROI {n // 2} PM P2);"""


def bar(n):
    lg, sec, you, f = 2.0, 1e-2, 210e9, 1e4
    body = f"""{line(n, lg)}
MO = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA = MATE MO 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY' 'UZ';
FO = FORC 'FX' {g(f)} P2;
RI = RIGI MO MA;
U = RESO (RI ET CL1 ET CL2) FO;
UTIP = EXTR U 'UX' P2;
UMID = EXTR U 'UX' PM;"""
    src = program(f"Axial bar, end load F, {n} BARR elements. SI units.", body,
                  [("U_TIP", "UTIP"), ("U_MID", "UMID")])
    u = f * lg / (you * sec)
    return src, {
        "RESULT_U_TIP": q(u, "m", "F*L/(E*A)", 1e-12, EXACT),
        "RESULT_U_MID": q(u / 2, "m", "F*L/(2*E*A)", 1e-12, EXACT),
    }, dict(mesh={"n": n}, h=lg / n, dofs=dofs(n + 1, 3, 3 + 2 * n),
            parameters=dict(L=lg, A=sec, E=you, F=f))


def beam(n):
    lg, you, iz, f = 2.0, 210e9, 8e-6, 1e3
    body = f"""{line(n, lg)}
MO = MODE LI 'MECANIQUE' 'ELASTIQUE' 'POUT';
MA = MATE MO 'YOUN' {g(you)} 'NU' 0.3 'SECT' 1.E-2
     'INRY' {g(iz)} 'INRZ' {g(iz)} 'TORS' 1.6E-5;
CL = BLOQ P1 'DEPL' 'ROTA';
FO = FORC 'FY' {g(f)} P2;
RI = RIGI MO MA;
U = RESO (RI ET CL) FO;
WTIP = EXTR U 'UY' P2;
RTIP = EXTR U 'RZ' P2;"""
    src = program(f"Cantilever, tip load +Y, {n} POUT elements. SI units.",
                  body, [("W_TIP", "WTIP"), ("THETA_TIP", "RTIP")])
    return src, {
        "RESULT_W_TIP": q(f * lg**3 / (3 * you * iz), "m", "F*L^3/(3EI)",
                          1e-12, EXACT),
        "RESULT_THETA_TIP": q(f * lg**2 / (2 * you * iz), "rad",
                              "F*L^2/(2EI)", 1e-12, EXACT),
    }, dict(mesh={"n": n}, h=lg / n, dofs=dofs(n + 1, 6, 6),
            parameters=dict(L=lg, E=you, I=iz, F=f))


def bend(nx, ny):
    """QUA4 plane stress strip under an end moment. Exact 2D solution:
    ux = k*x*(y-H/2), uy = -k*(x^2 + nu*(y-H/2)^2)/2, k = M/(EI)."""
    lg, ht, you, nu, sig = 4.0, 1.0, 210e9, 0.3, 1e7
    loads, join = "", "FT = "
    for j, f in enumerate(bending_loads(sig, ht, ny)):
        if f:
            loads += f"PL = POIN DRT 'PROC' ({g(lg)} {g(j * ht / ny)});\n"
            loads += f"{join}(FORC 'FX' {g(f)} PL);\n"
            join = "FT = FT ET "
    body = f"""OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'CONT';
{rectangle(lg, ht, nx, ny)}
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
PG = POIN GAU 'PROC' (0. {g(ht / 2)});
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' PG;
{loads}U1 = RESO (RI1 ET CLX ET CLY) FT;
PMID = POIN DRT 'PROC' ({g(lg)} {g(ht / 2)});
UY = EXTR U1 'UY' PMID;
UX = EXTR U1 'UX' P3;"""
    src = program(f"Pure bending strip, plane stress, {nx}x{ny} QUA4.", body,
                  [("UY_TIP", "UY"), ("UX_TOP", "UX")])
    kappa = 2 * sig / (you * ht)
    # A priori O(h^2) bound with constant 1: h/H = 1/ny. The observed order is
    # checked separately, from the convergence entry.
    rtol = 1.0 / ny**2
    note = f"; rtol = (h/H)^2 = 1/{ny**2}, bilinear QUA4 locking"
    return src, {
        "RESULT_UY_TIP": q(-kappa * lg**2 / 2, "m",
                           "-M*L^2/(2EI), M=sigma*H^2/6" + note, 1e-12, rtol),
        "RESULT_UX_TOP": q(sig * lg / you, "m", "sigma*L/E" + note, 1e-12,
                           rtol),
    }, dict(mesh={"nx": nx, "ny": ny}, h=lg / nx,
            dofs=dofs((nx + 1) * (ny + 1), 2, ny + 2),
            convergence={"quantity": "RESULT_UY_TIP", "expected_order": 2.0,
                         "tolerance": 0.3},
            parameters=dict(L=lg, H=ht, E=you, nu=nu, sigma=sig))


def cub8(n):
    """Unit cube, uniform traction on x=1: linear field, exact on any mesh."""
    you, nu, sig = 210e9, 0.3, 1e7
    loads, join = "", "FT = "
    for j in range(n + 1):
        for k in range(n + 1):
            f = sig / n**2 * (0.5 if j in (0, n) else 1) * (
                0.5 if k in (0, n) else 1)
            loads += f"PL = VO POIN 'PROC' (1. {g(j / n)} {g(k / n)});\n"
            loads += f"{join}(FORC 'FX' {g(f)} PL);\n"
            join = "FT = FT ET "
    body = f"""OPTI 'DIME' 3 'ELEM' 'CUB8';
A1 = 0. 0. 0.;
A2 = 0. 1. 0.;
A3 = 0. 1. 1.;
A4 = 0. 0. 1.;
L1 = DROI {n} A1 A2;
L2 = DROI {n} A2 A3;
L3 = DROI {n} A3 A4;
L4 = DROI {n} A4 A1;
S0 = DALL L1 L2 L3 L4 'PLAN';
VO = S0 VOLU {n} 'TRAN' (1. 0. 0.);
PY0 = VO POIN 'PLAN' (0. 0. 0.) (1. 0. 0.) (0. 0. 1.) 1.E-6;
PZ0 = VO POIN 'PLAN' (0. 0. 0.) (1. 0. 0.) (0. 1. 0.) 1.E-6;
MO1 = MODE VO 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' S0;
CLY = BLOQ 'UY' PY0;
CLZ = BLOQ 'UZ' PZ0;
{loads}U1 = RESO (RI1 ET CLX ET CLY ET CLZ) FT;
PC = VO POIN 'PROC' (1. 1. 1.);
UX = EXTR U1 'UX' PC;
UY = EXTR U1 'UY' PC;
UZ = EXTR U1 'UZ' PC;"""
    src = program(f"Unit cube in uniaxial traction, {n}x{n}x{n} CUB8.", body,
                  [("UX_END", "UX"), ("UY_END", "UY"), ("UZ_END", "UZ")])
    return src, {
        "RESULT_UX_END": q(sig / you, "m", "sigma*L/E", 1e-12, EXACT),
        "RESULT_UY_END": q(-nu * sig / you, "m", "-nu*sigma*b/E", 1e-12,
                           EXACT),
        "RESULT_UZ_END": q(-nu * sig / you, "m", "-nu*sigma*h/E", 1e-12,
                           EXACT),
    }, dict(mesh={"nx": n, "ny": n, "nz": n}, h=1 / n,
            dofs=dofs((n + 1)**3, 3, 3 * (n + 1)**2),
            parameters=dict(L=1.0, E=you, nu=nu, sigma=sig))


def cases():
    for n in (20, 100, 400):
        yield f"bench_bar_n{n}", "bar", bar(n)
    for n in (20, 100, 400):
        yield f"bench_beam_n{n}", "beam", beam(n)
    for nx, ny in ((8, 2), (16, 4), (32, 8)):
        yield f"bench_2d_bend_{nx}x{ny}", "2d_bend", bend(nx, ny)
    for n in (2, 4, 6):
        yield f"bench_3d_cub8_{n}", "3d_cub8", cub8(n)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--out", type=pathlib.Path, default=ROOT / BASE)
    out = ap.parse_args(argv).out
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, family, (src, quantities, extra) in cases():
        data = src.encode("ascii")
        (out / f"{name}.dgibi").write_bytes(data)
        entries.append({"id": name, "family": family, "kind": "analytical",
                        "file": f"{BASE}/{name}.dgibi",
                        "sha256": hashlib.sha256(data).hexdigest(), **extra,
                        "quantities": quantities})
    manifest = {
        "schema": "gibiane-corpus/v1",
        "units": "SI: m, Pa, N, rad",
        "tolerance_rationale": "Bar, beam and CUB8 decks are exact at the "
        "nodes, so rtol 1e-4 only absorbs print rounding. The QUA4 bending "
        "decks carry a discretisation error bounded by (h/H)^2.",
        "oracle_validation": "No case has been run on real Cast3M yet.",
        "cases": entries,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(entries)} decks to {out}")


if __name__ == "__main__":
    main()
