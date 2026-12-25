#!/usr/bin/env python3
"""Generate corpus/analytical, corpus/negative and corpus/manifest.json.

The .dgibi files are plain Gibiane run unchanged by both engines. Edit this file,
not its outputs, then rerun it.
"""
import hashlib
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RTOL = 1e-4
TOL_REASON = (
    "Linear elements (BARR, Hermite POUT, QUA4 on a linear field) give exact "
    "nodal values, so the only expected gap is MESS print rounding (about 6 "
    "significant digits, <= 5e-6 relative). rtol 1e-4 leaves a 20x margin and "
    "still rejects any modelling error. atol is a floor in the quantity's unit. "
    "Pass if |x - ref| <= max(atol, rtol*|ref|).")


def q(value, unit, atol, formula):
    return {"value": value, "unit": unit, "atol": atol, "rtol": RTOL,
            "formula": formula}


def g(x):
    """Gibiane float literal."""
    m, _, e = f"{float(x):.10E}".partition("E")
    m = m.rstrip("0")
    return f"{m}E{int(e)}" if int(e) else m


def report(*labels):
    return "".join(f"MESS 'RESULT_{n}' {v};\n" for n, v in labels) + "FIN;\n"


def line(n):
    h = n // 2
    return f"LI = (DROI {h} P1 PM) ET (DROI {h} PM P2);\n"


def axial_bar(n, lg, sec, you, force):
    src = f"""* Clamped bar under axial end load. SI units.
* L={lg} m, A={sec} m2, E={you:g} Pa, F={force} N, N={n}
OPTI 'ECHO' 0;
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
PM = {g(lg / 2)} 0. 0.;
P2 = {g(lg)} 0. 0.;
{line(n)}MO = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA = MATE MO 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY' 'UZ';
FO = FORC 'FX' {g(force)} P2;
RI = RIGI MO MA;
U = RESO (RI ET CL1 ET CL2) FO;
UTIP = EXTR U 'UX' P2;
UMID = EXTR U 'UX' PM;
SIGF = SIGM MO MA U;
SAX = (MAXI SIGF) / {g(sec)};
EP = EPSI MO MA U;
EAX = MAXI EP;
RE = REAC U CL1;
RX = EXTR RE 'FX' P1;
""" + report(("U_TIP", "UTIP"), ("U_MID", "UMID"), ("SIGMA", "SAX"),
             ("EPSILON", "EAX"), ("REACTION", "RX"))
    u = force * lg / (you * sec)
    return src, {
        "RESULT_U_TIP": q(u, "m", 1e-10, "F*L/(E*A)"),
        "RESULT_U_MID": q(u / 2, "m", 1e-10, "F*L/(2*E*A)"),
        "RESULT_SIGMA": q(force / sec, "Pa", 1.0, "F/A"),
        "RESULT_EPSILON": q(force / sec / you, "-", 1e-10, "F/(E*A)"),
        "RESULT_REACTION": q(-force, "N", 1e-3, "-F"),
    }


def cantilever_beam(n, lg, you, iz, force):
    src = f"""* Euler-Bernoulli cantilever, transverse tip load +Y. SI units.
* L={lg} m, E={you:g} Pa, I={iz:g} m4, F={force} N, N={n}
OPTI 'ECHO' 0;
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
PM = {g(lg / 2)} 0. 0.;
P2 = {g(lg)} 0. 0.;
{line(n)}MO = MODE LI 'MECANIQUE' 'ELASTIQUE' 'POUT';
MA = MATE MO 'YOUN' {g(you)} 'NU' 0.3 'SECT' 1.E-2
     'INRY' {g(iz)} 'INRZ' {g(iz)} 'TORS' {g(2 * iz)};
CL = BLOQ P1 'DEPL' 'ROTA';
FO = FORC 'FY' {g(force)} P2;
RI = RIGI MO MA;
U = RESO (RI ET CL) FO;
WTIP = EXTR U 'UY' P2;
RTIP = EXTR U 'RZ' P2;
RE = REAC U CL;
VR = -1. * (EXTR RE 'FY' P1);
MR = -1. * (EXTR RE 'MZ' P1);
""" + report(("W_TIP", "WTIP"), ("THETA_TIP", "RTIP"), ("V_ROOT", "VR"),
             ("M_ROOT", "MR"))
    ei = you * iz
    return src, {
        "RESULT_W_TIP": q(force * lg**3 / (3 * ei), "m", 1e-9, "F*L^3/(3*E*I)"),
        "RESULT_THETA_TIP": q(force * lg**2 / (2 * ei), "rad", 1e-9,
                              "F*L^2/(2*E*I)"),
        "RESULT_V_ROOT": q(force, "N", 1e-3, "F (minus the FY reaction)"),
        "RESULT_M_ROOT": q(force * lg, "N*m", 1e-3, "F*L (minus the MZ reaction)"),
    }


def thermal_1d(n, lg, k, t0, t1):
    h = n // 2
    # A mesh node at or next to L/4 (exact when n is a multiple of 4).
    xq = round(n / 4 + 1e-9) * lg / n
    src = f"""* Steady 1D conduction on a one-element-high strip. SI units.
* L={lg} m, k={k} W/(m K), T0={t0} K, T1={t1} K, N={n}
OPTI 'ECHO' 0;
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'DEFO';
P1 = 0. 0.;
PM = {g(lg / 2)} 0.;
P2 = {g(lg)} 0.;
P3 = {g(lg)} 0.1;
P4 = 0. 0.1;
LB = (DROI {h} P1 PM) ET (DROI {h} PM P2);
LR = DROI 1 P2 P3;
LT = DROI {n} P3 P4;
LL = DROI 1 P4 P1;
SU = DALL LB LR LT LL 'PLAN';
MO = MODE SU 'THERMIQUE' 'ISOTROPE';
MA = MATE MO 'K' {g(k)};
CN = COND MO MA;
BL = BLOQ 'T' LL;
BR = BLOQ 'T' LR;
EL = DEPI BL {g(t0)};
ER = DEPI BR {g(t1)};
TE = RESO (CN ET BL ET BR) (EL ET ER);
TMID = EXTR TE 'T' PM;
TQ = EXTR TE 'T' (LB POIN 'PROC' ({g(xq)} 0.));
GR = GRAD MO TE;
GX = EXCO GR 'T,X';
QMAX = (0. - {g(k)}) * (MAXI GX);
QMIN = (0. - {g(k)}) * (MINI GX);
""" + report(("T_MID", "TMID"), ("T_QUARTER", "TQ"), ("FLUX_A", "QMAX"),
             ("FLUX_B", "QMIN"))
    flux = -k * (t1 - t0) / lg
    return src, {
        "RESULT_T_MID": q((t0 + t1) / 2, "K", 1e-2, "T0+(T1-T0)/2"),
        "RESULT_T_QUARTER": q(t0 + (t1 - t0) * xq / lg, "K", 1e-2,
                              f"T0+(T1-T0)*x/L at node x={xq:g}"),
        "RESULT_FLUX_A": q(flux, "W/m2", 1e-2, "-k*(T1-T0)/L"),
        "RESULT_FLUX_B": q(flux, "W/m2", 1e-2, "-k*(T1-T0)/L"),
    }


BAR = dict(lg=2.0, sec=0.01, you=210e9, force=10000.0)
BEAM = dict(lg=2.0, you=210e9, iz=8e-6, force=1000.0)
HEAT = dict(lg=1.0, k=10.0, t0=300.0, t1=400.0)

# n must be even (midpoint node); thermal uses multiples of 4 where possible.
CASES = [
    ("axial_bar", axial_bar, dict(BAR, n=4)),
    ("axial_bar_n10", axial_bar, dict(BAR, n=10)),
    ("axial_bar_n20", axial_bar, dict(BAR, n=20)),
    ("axial_bar_e70_f25k", axial_bar, dict(BAR, n=10, you=70e9, force=25000.0)),
    ("cantilever_beam", cantilever_beam, dict(BEAM, n=4)),
    ("cantilever_beam_n10", cantilever_beam, dict(BEAM, n=10)),
    ("cantilever_beam_n20", cantilever_beam, dict(BEAM, n=20)),
    ("cantilever_beam_l3_f500", cantilever_beam,
     dict(BEAM, n=10, lg=3.0, force=500.0)),
    ("thermal_1d", thermal_1d, dict(HEAT, n=4)),
    ("thermal_1d_n10", thermal_1d, dict(HEAT, n=10)),
    ("thermal_1d_n40", thermal_1d, dict(HEAT, n=40)),
    ("thermal_1d_k50", thermal_1d, dict(HEAT, n=20, k=50.0, t0=250.0, t1=550.0)),
]

HEAD = "* Negative case: a Gibiane error must be reported.\nOPTI 'ECHO' 0;\n"
NEGATIVE = {
    "syntax_error": "X = (1. + 2.;\nMESS 'RESULT_X' X;\nFIN;\n",
    # An unknown word is a plain string in Gibiane, so use it in arithmetic.
    "unknown_operator": "A = ZZNOOP 1. 2.;\nB = A + 1.;\nFIN;\n",
    "division_by_zero": "X = 1. / 0.;\nMESS 'RESULT_X' X;\nFIN;\n",
    "singular_stiffness": """OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = 1. 0. 0.;
LI = DROI 2 P1 P2;
MO = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA = MATE MO 'YOUN' 210.E9 'NU' 0.3 'SECT' 0.01;
FO = FORC 'FX' 1. P2;
U = RESO (RIGI MO MA) FO;
FIN;
""",
    "type_mismatch": "OPTI 'DIME' 2 'ELEM' 'SEG2';\n"
                     "L = DROI 10 'ABC' 'DEF';\nFIN;\n",
}


def build():
    """Return {relative path: text} for every generated file."""
    files, entries = {}, []

    def add(cid, kind, src, extra):
        rel = f"corpus/{kind}/{cid}.dgibi"
        assert all(len(x) <= 72 for x in src.splitlines()), cid
        files[rel] = src
        entries.append(dict(id=cid, kind=kind, file=rel,
                            sha256=hashlib.sha256(src.encode()).hexdigest(),
                            **extra))

    for cid, fn, params in CASES:
        src, quantities = fn(**params)
        add(cid, "analytical", src,
            {"parameters": params, "quantities": quantities})
    for cid, body in NEGATIVE.items():
        add(cid, "negative", HEAD + body,
            {"expect_error": True, "quantities": {}})
    cea = ROOT / "corpus/cea/provenance.json"
    manifest = {
        "schema": "gibiane-corpus/v1",
        "units": "SI: m, m2, m4, Pa, N, N*m, rad, K, W/(m K), W/m2",
        "tolerance_rationale": TOL_REASON,
        "oracle_validation": "No case has been run on real Cast3M yet.",
        "cases": entries,
        "cea_examples": json.loads(cea.read_text()) if cea.exists() else [],
    }
    files["corpus/manifest.json"] = json.dumps(manifest, indent=2) + "\n"
    return files


if __name__ == "__main__":
    for rel, text in build().items():
        (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / rel).write_text(text)
    print("generated", len(CASES), "analytical and", len(NEGATIVE), "negative")
