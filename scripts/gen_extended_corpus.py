#!/usr/bin/env python3
"""Generate corpus/extended/**/*.dgibi and corpus/extended/manifest.json.

Stdlib only and deterministic. Edit this file, not its outputs, then rerun:
    python3 scripts/gen_extended_corpus.py [--out DIR]

Reference values come from closed-form mathematics, never from an engine.
No case has been run on real Cast3M yet, so Gibiane syntax, component names
and sign conventions stay unverified until the oracle runs them.
"""
import argparse
import hashlib
import json
import math
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "corpus/extended"
EXACT = 1e-4  # exact discrete solution: only MESS print rounding remains


def q(value, unit, formula, atol=1e-9, rtol=EXACT):
    return {"value": value, "unit": unit, "atol": atol, "rtol": rtol,
            "formula": formula}


def g(x):
    """Gibiane float literal."""
    m, _, e = f"{float(x):.10E}".partition("E")
    m = m.rstrip("0")
    return f"{m}E{int(e)}" if int(e) else m


def program(title, body, results=(), mess="MESS", opti="OPTI"):
    out = "".join(f"* {t}\n" for t in title.split("\n"))
    out += f"{opti} 'ECHO' 0;\n" + body.strip("\n") + "\n"
    out += "".join(f"{mess} 'RESULT_{n}' {v};\n" for n, v in results)
    return out + "FIN;\n"


# --------------------------------------------------------------- language

def lang_control_flow():
    body = """
* Sum 1..100
S1 = 0;
REPE B1 100;
  S1 = S1 + &B1;
FIN B1;
* Primes up to 200 by trial division, leaving early with QUIT
NP = 0;
REPE B2 199;
  NN = &B2 + 1;
  PRM = VRAI;
  REPE B3 (NN - 2);
    DD = &B3 + 1;
    SI ((DD * DD) > NN);
      QUIT B3;
    FINSI;
    RR = NN - ((NN / DD) * DD);
    SI (RR EGA 0);
      PRM = FAUX;
      QUIT B3;
    FINSI;
  FIN B3;
  SI PRM;
    NP = NP + 1;
  FINSI;
FIN B2;
* Squares of odd numbers below 50, evens skipped with ITER
S2 = 0;
REPE B4 49;
  II = &B4;
  SI ((II - ((II / 2) * 2)) EGA 0);
    ITER B4;
  FINSI;
  S2 = S2 + (II ** 2);
FIN B4;
* Geometric series
S3 = 0.;
REPE B5 20;
  S3 = S3 + (0.5 ** (&B5 - 1));
FIN B5;
* Multiples of 3 or 5 but not of 15, up to 30
NL = 0;
REPE B6 30;
  II = &B6;
  M3 = (II - ((II / 3) * 3)) EGA 0;
  M5 = (II - ((II / 5) * 5)) EGA 0;
  M15 = (II - ((II / 15) * 15)) EGA 0;
  SI ((M3 OU M5) ET (NON M15));
    NL = NL + 1;
  FINSI;
FIN B6;
* Nested SI: -1, 0 or +1 weighted by the sign of (i - 5)
S4 = 0;
REPE B7 12;
  II = &B7;
  SI (II < 5);
    S4 = S4 - 1;
  SINON;
    SI (II > 5);
      S4 = S4 + 10;
    SINON;
      S4 = S4 + 100;
    FINSI;
  FINSI;
FIN B7;
"""
    res = [("SUM_100", "S1"), ("PRIME_COUNT", "NP"), ("ODD_SQUARES", "S2"),
           ("GEOMETRIC", "S3"), ("LOGIC_COUNT", "NL"), ("NESTED_IF", "S4")]
    return program("Control flow: SI/SINO, REPE/QUIT/ITER, logic.", body, res), {
        "RESULT_SUM_100": q(5050, "-", "n(n+1)/2, n=100", 0.0, 0.0),
        "RESULT_PRIME_COUNT": q(46, "-", "pi(200)", 0.0, 0.0),
        "RESULT_ODD_SQUARES": q(20825, "-", "m(2m-1)(2m+1)/3, m=25", 0.0, 0.0),
        "RESULT_GEOMETRIC": q(2 - 2.0**-19, "-", "2-2^-19"),
        "RESULT_LOGIC_COUNT": q(12, "-", "10+6-2*2", 0.0, 0.0),
        "RESULT_NESTED_IF": q(166, "-", "-4+100+7*10", 0.0, 0.0),
    }, {}


def lang_procedures_recursion():
    body = """
DEBP FACTO N*'ENTIER';
  SI (N <EG 1);
    R = 1;
  SINON;
    M = N - 1;
    R = N * (FACTO M);
  FINSI;
RESPRO R;
FINP;
DEBP FIBO N*'ENTIER';
  SI (N <EG 2);
    R = 1;
  SINON;
    M1 = N - 1;
    M2 = N - 2;
    R = (FIBO M1) + (FIBO M2);
  FINSI;
RESPRO R;
FINP;
* Optional argument with a default
DEBP SCALE X*'FLOTTANT' FAC/'FLOTTANT';
  SI (NON (EXIS FAC));
    FAC = 2.;
  FINSI;
  R = X * FAC;
RESPRO R;
FINP;
* Arguments read with ARGU, two results
DEBP SUMPRO;
  ARGU A*'ENTIER' B*'ENTIER';
  S = A + B;
  P = A * B;
RESPRO S P;
FINP;
* Typed optional arguments are matched by type, not position
DEBP BYTYPE I/'ENTIER' X/'FLOTTANT';
  R = X * (FLOT I);
RESPRO R;
FINP;
* Assignments inside a procedure stay local
DEBP MYSCOP Z*'FLOTTANT';
  KEEP = 99.;
  R = Z + KEEP;
RESPRO R;
FINP;
F10 = FACTO 10;
F12 = FIBO 12;
V1 = SCALE 3.5;
V2 = SCALE 3.5 4.;
SS PP = SUMPRO 6 7;
V3 = BYTYPE 2.5 3;
KEEP = 10.;
V4 = MYSCOP 1.;
"""
    res = [("FACT_10", "F10"), ("FIB_12", "F12"), ("DEFAULT_ARG", "V1"),
           ("GIVEN_ARG", "V2"), ("ARGU_SUM", "SS"), ("ARGU_PROD", "PP"),
           ("TYPED_ARGS", "V3"), ("LOCAL_RET", "V4"), ("CALLER_VAR", "KEEP")]
    return program("Procedures: DEBP/ARGU/RESPRO/FINP and recursion.",
                   body, res), {
        "RESULT_FACT_10": q(math.factorial(10), "-", "10!", 0.0, 0.0),
        "RESULT_FIB_12": q(144, "-", "F(12), F(1)=F(2)=1", 0.0, 0.0),
        "RESULT_DEFAULT_ARG": q(7.0, "-", "3.5*2"),
        "RESULT_GIVEN_ARG": q(14.0, "-", "3.5*4"),
        "RESULT_ARGU_SUM": q(13, "-", "6+7", 0.0, 0.0),
        "RESULT_ARGU_PROD": q(42, "-", "6*7", 0.0, 0.0),
        "RESULT_TYPED_ARGS": q(7.5, "-", "2.5*3"),
        "RESULT_LOCAL_RET": q(100.0, "-", "1+99"),
        "RESULT_CALLER_VAR": q(10.0, "-", "caller value unchanged"),
    }, {}


def lang_tables_lists_evol():
    body = """
TB = TABL;
REPE B1 10;
  TB . &B1 = &B1 * &B1;
FIN B1;
S1 = 0;
REPE B2 10;
  S1 = S1 + (TB . &B2);
FIN B2;
TS = TABL;
TS . 'NOM' = 'ACIER';
TS . 'YOUN' = 210.E9;
TS . 'SUB' = TABL;
TS . 'SUB' . 1 = 3.5;
V1 = (TS . 'YOUN') / 1.E9;
V2 = TS . 'SUB' . 1;
SI ((TS . 'NOM') EGA 'ACIER');
  V3 = 1;
SINON;
  V3 = 0;
FINSI;
LX = PROG 0. PAS 0.5 5.;
NX = DIME LX;
LY = PROG 0.;
REPE B3 (NX - 1);
  XX = EXTR LX (&B3 + 1);
  LY = LY ET (PROG (XX * XX));
FIN B3;
SX = SOMM LX;
YMAX = MAXI LY;
YMIN = MINI LY;
Y3 = EXTR LY 3;
LN = LECT 1 PAS 1 10;
NL = DIME LN;
SN = 0;
REPE B4 NL;
  SN = SN + (EXTR LN &B4);
FIN B4;
YI = IPOL 1.25 LX LY;
EV = EVOL 'MANU' 'X' LX 'Y' LY;
VINT = INTG EV;
LO = EXTR EV 'ORDO';
YEND = EXTR LO NX;
"""
    res = [("TABLE_SUM", "S1"), ("STR_KEY", "V1"), ("NESTED_TABLE", "V2"),
           ("STR_EQUAL", "V3"), ("PROG_DIME", "NX"), ("PROG_SUM", "SX"),
           ("LIST_MAX", "YMAX"), ("LIST_MIN", "YMIN"), ("LIST_THIRD", "Y3"),
           ("LECT_DIME", "NL"), ("LECT_SUM", "SN"), ("IPOL", "YI"),
           ("EVOL_INTG", "VINT"), ("EVOL_LAST", "YEND")]
    return program("Tables, PROG/LECT lists, EVOL, IPOL, INTG.", body, res), {
        "RESULT_TABLE_SUM": q(385, "-", "n(n+1)(2n+1)/6, n=10", 0.0, 0.0),
        "RESULT_STR_KEY": q(210.0, "-", "210e9/1e9"),
        "RESULT_NESTED_TABLE": q(3.5, "-", "stored value"),
        "RESULT_STR_EQUAL": q(1, "-", "true", 0.0, 0.0),
        "RESULT_PROG_DIME": q(11, "-", "(5-0)/0.5+1", 0.0, 0.0),
        "RESULT_PROG_SUM": q(27.5, "-", "0.5*55"),
        "RESULT_LIST_MAX": q(25.0, "-", "5^2"),
        "RESULT_LIST_MIN": q(0.0, "-", "0^2"),
        "RESULT_LIST_THIRD": q(1.0, "-", "x=1"),
        "RESULT_LECT_DIME": q(10, "-", "1..10", 0.0, 0.0),
        "RESULT_LECT_SUM": q(55, "-", "n(n+1)/2", 0.0, 0.0),
        "RESULT_IPOL": q(1.625, "-", "(1+2.25)/2"),
        "RESULT_EVOL_INTG": q(41.875, "-", "trapezoid of x^2, h=0.5 on [0,5]"),
        "RESULT_EVOL_LAST": q(25.0, "-", "5^2"),
    }, {}


def lang_math_truncation():
    body = """
* Long keyword forms must resolve to their 4-character names.
* Trigonometric arguments are in degrees.
DEBPROC TWICE X*'FLOTTANT';
  R = 2. * X;
RESPRO R;
FINPROC;
V1 = SIN 30.;
V2 = COS 60.;
V3 = EXP 1.;
V4 = LOG 10.;
V5 = LOG (EXP 2.);
V6 = ABS -3.5;
I1 = ENTIER 7.9;
V7 = (FLOTTANT 3) / (FLOTTANT 2);
I2 = 7 / 2;
I3 = 2 ** 10;
V8 = 2. ** 0.5;
TB = TABLE;
KEY = CHAINE 'K' 7;
TB . KEY = 42;
I4 = TB . 'K7';
LX = PROGRAMME 4. 5. 6.;
V9 = EXTRAIRE LX 2;
V10 = TWICE 2.25;
"""
    res = [("SIN30", "V1"), ("COS60", "V2"), ("EXP1", "V3"), ("LN10", "V4"),
           ("LN_EXP2", "V5"), ("ABS", "V6"), ("ENTI", "I1"),
           ("FLOT_DIV", "V7"), ("INT_DIV", "I2"), ("INT_POW", "I3"),
           ("SQRT2", "V8"), ("CHAI_KEY", "I4"), ("EXTRAIRE", "V9"),
           ("LONG_PROC", "V10")]
    src = program("Math functions and 4-character keyword truncation.", body,
                  res, mess="MESSAGE", opti="OPTION")
    return src, {
        "RESULT_SIN30": q(0.5, "-", "sin(30 deg)"),
        "RESULT_COS60": q(0.5, "-", "cos(60 deg)"),
        "RESULT_EXP1": q(math.e, "-", "e"),
        "RESULT_LN10": q(math.log(10), "-", "ln 10"),
        "RESULT_LN_EXP2": q(2.0, "-", "ln(e^2)"),
        "RESULT_ABS": q(3.5, "-", "|-3.5|"),
        "RESULT_ENTI": q(7, "-", "integer part of 7.9", 0.0, 0.0),
        "RESULT_FLOT_DIV": q(1.5, "-", "3./2."),
        "RESULT_INT_DIV": q(3, "-", "integer division 7/2", 0.0, 0.0),
        "RESULT_INT_POW": q(1024, "-", "2^10", 0.0, 0.0),
        "RESULT_SQRT2": q(math.sqrt(2), "-", "sqrt 2"),
        "RESULT_CHAI_KEY": q(42, "-", "CHAI builds key K7", 0.0, 0.0),
        "RESULT_EXTRAIRE": q(5.0, "-", "2nd list item"),
        "RESULT_LONG_PROC": q(4.5, "-", "2*2.25"),
    }, {}


# ---------------------------------------------------------- 2D elasticity

def rectangle(lg, ht, nx, ny):
    return f"""P1 = 0. 0.;
P2 = {g(lg)} 0.;
P3 = {g(lg)} {g(ht)};
P4 = 0. {g(ht)};
BAS = DROI {nx} P1 P2;
DRT = DROI {ny} P2 P3;
HAU = DROI {nx} P3 P4;
GAU = DROI {ny} P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';"""


def uniaxial_2d(title, elem, hyp, sig):
    lg, ht, you, nu, nx, ny = 2.0, 1.0, 210e9, 0.3, 4, 2
    f = sig * ht / ny
    body = f"""
OPTI 'DIME' 2 'ELEM' '{elem}' 'MODE' 'PLAN' '{hyp}';
{rectangle(lg, ht, nx, ny)}
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' BAS;
* Consistent nodal forces of a uniform end traction, one FORC per
* node so that the resultant does not depend on how FORC treats a mesh
PF = POIN DRT 'PROC' ({g(lg)} {g(ht / 2)});
F1 = FORC 'FX' {g(f / 2)} P2;
F2 = FORC 'FX' {g(f)} PF;
F3 = FORC 'FX' {g(f / 2)} P3;
FT = F1 ET F2 ET F3;
U1 = RESO (RI1 ET CLX ET CLY) FT;
UXL = EXTR U1 'UX' P3;
UYH = EXTR U1 'UY' P3;
SG = SIGM MO1 MA1 U1;
SXX = MAXI (EXCO SG 'SMXX');
SXN = MINI (EXCO SG 'SMXX');
SZZ = MAXI (EXCO SG 'SMZZ');
VM = MAXI (VMIS MO1 SG MA1);
RE1 = REAC CLX U1;
PG = POIN GAU 'PROC' (0. {g(ht / 2)});
R1 = EXTR RE1 'FX' P1;
R2 = EXTR RE1 'FX' PG;
R3 = EXTR RE1 'FX' P4;
RX = R1 + R2 + R3;
"""
    res = [("UX_END", "UXL"), ("UY_TOP", "UYH"), ("SMXX_MAX", "SXX"),
           ("SMXX_MIN", "SXN"), ("SMZZ", "SZZ"), ("VMIS", "VM"),
           ("REAC_X", "RX")]
    if hyp == "CONT":
        ux, uy, szz = sig * lg / you, -nu * sig * ht / you, 0.0
        fx, fy, vm = "sigma*L/E", "-nu*sigma*H/E", abs(sig)
        fz, fv = "0 (plane stress)", "|sigma|"
    else:
        ux = (1 - nu**2) * sig * lg / you
        uy = -nu * (1 + nu) * sig * ht / you
        szz, vm = nu * sig, abs(sig) * math.sqrt(1 - nu + nu**2)
        fx, fy = "(1-nu^2)*sigma*L/E", "-nu*(1+nu)*sigma*H/E"
        fz, fv = "nu*sigma", "|sigma|*sqrt(1-nu+nu^2)"
    quantities = {
        "RESULT_UX_END": q(ux, "m", fx, 1e-12),
        "RESULT_UY_TOP": q(uy, "m", fy, 1e-12),
        "RESULT_SMXX_MAX": q(sig, "Pa", "sigma", 1.0),
        "RESULT_SMXX_MIN": q(sig, "Pa", "sigma", 1.0),
        "RESULT_SMZZ": q(szz, "Pa", fz, 1.0),
        "RESULT_VMIS": q(vm, "Pa", fv, 1.0),
        "RESULT_REAC_X": q(-sig * ht, "N", "-sigma*H (unit thickness)", 1e-3),
    }
    return (program(title, body, res), quantities,
            dict(L=lg, H=ht, E=you, nu=nu, sigma=sig, nx=nx, ny=ny))


def plane_stress_traction():
    return uniaxial_2d("Plane stress uniaxial tension, QUA4.",
                       "QUA4", "CONT", 1e7)


def plane_stress_tri3_traction():
    return uniaxial_2d("Plane stress uniaxial tension, TRI3.",
                       "TRI3", "CONT", 1e7)


def plane_strain_compression():
    return uniaxial_2d("Plane strain uniaxial compression, QUA4.",
                       "QUA4", "DEFO", -5e7)


BEND = dict(L=4.0, H=1.0, E=210e9, nu=0.3, sigma=1e7, nx=32, ny=8)


def bending_loads(sig, ht, ny):
    """Consistent nodal forces for sigma*(2y/H - 1) on a linear edge."""
    dy = ht / ny
    s = [sig * (2 * j / ny - 1) for j in range(ny + 1)]
    f = [0.0] * (ny + 1)
    for j in range(ny):
        f[j] += dy * (2 * s[j] + s[j + 1]) / 6
        f[j + 1] += dy * (s[j] + 2 * s[j + 1]) / 6
    return f


def beam_2d_pure_bending():
    p = BEND
    lg, ht, you, nu, sig, nx, ny = (p[k] for k in
                                    ("L", "H", "E", "nu", "sigma", "nx", "ny"))
    loads = ""
    for j, f in enumerate(bending_loads(sig, ht, ny)):
        if not f:
            continue
        loads += f"PL = POIN DRT 'PROC' ({g(lg)} {g(j * ht / ny)});\n"
        loads += ("FT = " if not loads.count("FORC") else "FT = FT ET ")
        loads += f"(FORC 'FX' {g(f)} PL);\n"
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'CONT';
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
UX = EXTR U1 'UX' P3;
SG = SIGM MO1 MA1 U1;
SN = CHAN 'NOEUD' MO1 SG;
SC = CHAN 'CHPO' MO1 SN;
PT = POIN HAU 'PROC' ({g(lg / 2)} {g(ht)});
SXT = EXTR SC 'SMXX' PT;
"""
    res = [("UY_TIP", "UY"), ("UX_TOP", "UX"), ("SMXX_TOP", "SXT")]
    kappa = 2 * sig / (you * ht)
    note = "; rtol covers QUA4 discretisation on 32x8"
    return (program("Pure bending strip, linear end traction, plane stress.",
                    body, res), {
        "RESULT_UY_TIP": q(-kappa * lg**2 / 2, "m",
                           "-M*L^2/(2EI), M=sigma*H^2/6" + note, 1e-9, 0.02),
        "RESULT_UX_TOP": q(sig * lg / you, "m", "sigma*L/E" + note,
                           1e-9, 0.02),
        "RESULT_SMXX_TOP": q(sig, "Pa", "M*y/I at x=L/2, y=H/2" + note,
                             1.0, 0.02),
    }, p)


# ---------------------------------------------------------- 3D elasticity

def solid_3d_traction_cub8():
    lg, b, h, you, nu, sig, nx = 2.0, 0.2, 0.1, 210e9, 0.3, 1e7, 4
    f = sig * b * h / 4
    body = f"""
OPTI 'DIME' 3 'ELEM' 'CUB8';
A1 = 0. 0. 0.;
A2 = 0. {g(b)} 0.;
A3 = 0. {g(b)} {g(h)};
A4 = 0. 0. {g(h)};
L1 = DROI 1 A1 A2;
L2 = DROI 1 A2 A3;
L3 = DROI 1 A3 A4;
L4 = DROI 1 A4 A1;
S0 = DALL L1 L2 L3 L4 'PLAN';
VO = S0 VOLU {nx} 'TRAN' ({g(lg)} 0. 0.);
B1 = POIN VO 'PROC' ({g(lg)} 0. 0.);
B2 = POIN VO 'PROC' ({g(lg)} {g(b)} 0.);
B3 = POIN VO 'PROC' ({g(lg)} {g(b)} {g(h)});
B4 = POIN VO 'PROC' ({g(lg)} 0. {g(h)});
PY0 = VO POIN 'PLAN' (0. 0. 0.) (1. 0. 0.) (0. 0. 1.) 1.E-6;
PZ0 = VO POIN 'PLAN' (0. 0. 0.) (1. 0. 0.) (0. 1. 0.) 1.E-6;
MO1 = MODE VO 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' S0;
CLY = BLOQ 'UY' PY0;
CLZ = BLOQ 'UZ' PZ0;
F1 = FORC 'FX' {g(f)} B1;
F2 = FORC 'FX' {g(f)} B2;
F3 = FORC 'FX' {g(f)} B3;
F4 = FORC 'FX' {g(f)} B4;
FT = F1 ET F2 ET F3 ET F4;
U1 = RESO (RI1 ET CLX ET CLY ET CLZ) FT;
UX = EXTR U1 'UX' B3;
UY = EXTR U1 'UY' B3;
UZ = EXTR U1 'UZ' B3;
SG = SIGM MO1 MA1 U1;
SXX = MAXI (EXCO SG 'SMXX');
SXN = MINI (EXCO SG 'SMXX');
VM = MAXI (VMIS MO1 SG MA1);
"""
    res = [("UX_END", "UX"), ("UY_END", "UY"), ("UZ_END", "UZ"),
           ("SMXX_MAX", "SXX"), ("SMXX_MIN", "SXN"), ("VMIS", "VM")]
    return (program("3D prismatic bar in uniaxial tension, CUB8.", body, res), {
        "RESULT_UX_END": q(sig * lg / you, "m", "sigma*L/E", 1e-12),
        "RESULT_UY_END": q(-nu * sig * b / you, "m", "-nu*sigma*b/E", 1e-12),
        "RESULT_UZ_END": q(-nu * sig * h / you, "m", "-nu*sigma*h/E", 1e-12),
        "RESULT_SMXX_MAX": q(sig, "Pa", "sigma", 1.0),
        "RESULT_SMXX_MIN": q(sig, "Pa", "sigma", 1.0),
        "RESULT_VMIS": q(sig, "Pa", "|sigma|", 1.0),
    }, dict(L=lg, b=b, h=h, E=you, nu=nu, sigma=sig, nx=nx))


# ---------------------------------------------------------------- thermal

def strip(n, k):
    """1 m strip, one element high, with the model and conduction matrix."""
    return f"""OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'DEFO';
{rectangle(1.0, 0.1, n, 1)}
PM = POIN BAS 'PROC' (0.5 0.);
MO1 = MODE SU 'THERMIQUE' 'ISOTROPE';
MA1 = MATE MO1 'K' {g(k)};
CN1 = COND MO1 MA1;"""


def thermal_1d_source_parabolic():
    n, k, t0, src = 10, 10.0, 300.0, 5000.0
    body = f"""
{strip(n, k)}
BL = BLOQ 'T' GAU;
BR = BLOQ 'T' DRT;
TI = (DEPI BL {g(t0)}) ET (DEPI BR {g(t0)});
FQ = SOUR MO1 {g(src)} SU;
TE = RESO (CN1 ET BL ET BR) (FQ ET TI);
TMID = EXTR TE 'T' PM;
PQ = POIN BAS 'PROC' (0.2 0.);
TQ = EXTR TE 'T' PQ;
TMAX = MAXI TE;
"""
    res = [("T_MID", "TMID"), ("T_X02", "TQ"), ("T_MAX", "TMAX")]
    tm = t0 + src / (8 * k)
    return (program("Uniform volumetric source, both ends at T0.", body, res), {
        "RESULT_T_MID": q(tm, "K", "T0+Q*L^2/(8k)", 1e-2, 1e-5),
        "RESULT_T_X02": q(t0 + src * 0.2 * 0.8 / (2 * k), "K",
                          "T0+Q*x*(L-x)/(2k), x=0.2", 1e-2, 1e-5),
        "RESULT_T_MAX": q(tm, "K", "T0+Q*L^2/(8k)", 1e-2, 1e-5),
    }, dict(L=1.0, k=k, Q=src, T0=t0, n=n))


def thermal_1d_robin_convection():
    n, k, t0, hc, text = 10, 10.0, 400.0, 20.0, 300.0
    body = f"""
{strip(n, k)}
MOC = MODE DRT 'THERMIQUE' 'CONVECTION';
MAC = MATE MOC 'H' {g(hc)};
CNC = COND MOC MAC;
FC = CONV MOC MAC 'T' {g(text)};
BL = BLOQ 'T' GAU;
TI = DEPI BL {g(t0)};
TE = RESO (CN1 ET CNC ET BL) (FC ET TI);
TL = EXTR TE 'T' P2;
TMID = EXTR TE 'T' PM;
GX = EXCO (GRAD MO1 TE) 'T,X';
QA = (0. - {g(k)}) * (MAXI GX);
QB = (0. - {g(k)}) * (MINI GX);
"""
    res = [("T_END", "TL"), ("T_MID", "TMID"), ("FLUX_A", "QA"),
           ("FLUX_B", "QB")]
    tl = (k * t0 + hc * text) / (k + hc)
    flux = hc * (tl - text)
    return (program("Fixed T at x=0, convection H, TE at x=L.", body, res), {
        "RESULT_T_END": q(tl, "K", "(k/L*T0+h*Te)/(k/L+h)", 1e-2, 1e-5),
        "RESULT_T_MID": q((t0 + tl) / 2, "K", "(T0+T(L))/2", 1e-2, 1e-5),
        "RESULT_FLUX_A": q(flux, "W/m2", "h*(T(L)-Te)", 1e-2),
        "RESULT_FLUX_B": q(flux, "W/m2", "h*(T(L)-Te)", 1e-2),
    }, dict(L=1.0, k=k, h=hc, T0=t0, Te=text, n=n))


def thermal_1d_flux_bc():
    n, k, t0, qin = 10, 10.0, 300.0, 1000.0
    body = f"""
{strip(n, k)}
FQ = FLUX MO1 {g(qin)} DRT;
BL = BLOQ 'T' GAU;
TI = DEPI BL {g(t0)};
TE = RESO (CN1 ET BL) (FQ ET TI);
TL = EXTR TE 'T' P2;
TMID = EXTR TE 'T' PM;
GX = EXCO (GRAD MO1 TE) 'T,X';
GMAX = MAXI GX;
GMIN = MINI GX;
"""
    res = [("T_END", "TL"), ("T_MID", "TMID"), ("GRAD_MAX", "GMAX"),
           ("GRAD_MIN", "GMIN")]
    return (program("Fixed T at x=0, entering heat flux q at x=L.", body, res), {
        "RESULT_T_END": q(t0 + qin / k, "K", "T0+q*L/k", 1e-2, 1e-5),
        "RESULT_T_MID": q(t0 + qin / (2 * k), "K", "T0+q*L/(2k)", 1e-2, 1e-5),
        "RESULT_GRAD_MAX": q(qin / k, "K/m", "q/k", 1e-2),
        "RESULT_GRAD_MIN": q(qin / k, "K/m", "q/k", 1e-2),
    }, dict(L=1.0, k=k, q=qin, T0=t0, n=n))


# --------------------------------------------------------------- dynamics

def modal_axial_bar():
    lg, sec, you, rho, n = 2.0, 0.01, 210e9, 7800.0, 40
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'RHO' {g(rho)}
      'SECT' {g(sec)};
RI1 = RIGI MO1 MA1;
MS1 = MASS MO1 MA1;
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY' 'UZ';
TM = VIBR 'PROCHE' (PROG 1.) (LECT 2) (RI1 ET CL1 ET CL2) MS1 'TBAS';
FA = TM . 'MODES' . 1 . 'FREQUENCE';
FB = TM . 'MODES' . 2 . 'FREQUENCE';
"""
    res = [("FREQ_1", "FA"), ("FREQ_2", "FB")]
    c = math.sqrt(you / rho)
    note = "; rtol covers 40-element discretisation"
    return (program("First two axial modes of a clamped-free bar.", body, res), {
        "RESULT_FREQ_1": q(c / (4 * lg), "Hz", "sqrt(E/rho)/(4L)" + note,
                           1e-3, 2e-3),
        "RESULT_FREQ_2": q(3 * c / (4 * lg), "Hz",
                           "3*sqrt(E/rho)/(4L)" + note, 1e-3, 2e-3),
    }, dict(L=lg, A=sec, E=you, rho=rho, n=n))


BETA1 = 1.875104068711961  # first root of 1+cos(x)*cosh(x)=0


def modal_cantilever_beam():
    lg, sec, iz, you, rho, n = 2.0, 0.01, 8e-6, 210e9, 7800.0, 20
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'POUT';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'RHO' {g(rho)}
      'SECT' {g(sec)} 'INRY' {g(iz)} 'INRZ' {g(iz)}
      'TORS' {g(2 * iz)};
RI1 = RIGI MO1 MA1;
MS1 = MASS MO1 MA1;
CL1 = BLOQ P1 'UY' 'RZ';
* Keep only bending in the XY plane
CL2 = BLOQ LI 'UX' 'UZ' 'RX' 'RY';
TM = VIBR 'PROCHE' (PROG 1.) (LECT 1) (RI1 ET CL1 ET CL2) MS1 'TBAS';
FA = TM . 'MODES' . 1 . 'FREQUENCE';
"""
    f1 = BETA1**2 / (2 * math.pi * lg**2) * math.sqrt(you * iz / (rho * sec))
    return (program("Fundamental bending mode of a cantilever.", body,
                    [("FREQ_1", "FA")]), {
        "RESULT_FREQ_1": q(
            f1, "Hz", "beta1^2/(2 pi L^2)*sqrt(EI/(rho A)); rtol covers "
            "mesh and rotary inertia", 1e-3, 2e-3),
    }, dict(L=lg, A=sec, I=iz, E=you, rho=rho, n=n))


# --------------------------------------------------------------- coupling

def thermo_bar(title, clamped):
    lg, sec, you, al, dt, n = 2.0, 0.01, 210e9, 1.2e-5, 100.0, 4
    cl = "CL = (BLOQ P1 'UX') ET (BLOQ P2 'UX')" if clamped \
        else "CL = BLOQ P1 'UX'"
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
PM = {g(lg / 2)} 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = (DROI {n // 2} P1 PM) ET (DROI {n // 2} PM P2);
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)}
      'ALPH' {g(al)};
RI1 = RIGI MO1 MA1;
{cl};
CT = BLOQ LI 'UY' 'UZ';
DT = MANU 'CHPO' LI 1 'T' {g(dt)};
ST = THET MO1 MA1 DT;
FT = BSIG MO1 MA1 ST;
U1 = RESO (RI1 ET CL ET CT) FT;
UEND = EXTR U1 'UX' P2;
UMID = EXTR U1 'UX' PM;
SG = (SIGM MO1 MA1 U1) - ST;
NX = EXCO SG 'EFFX';
SMX = (MAXI NX) / {g(sec)};
SMN = (MINI NX) / {g(sec)};
RE1 = REAC CL U1;
R0 = EXTR RE1 'FX' P1;
"""
    res = [("U_END", "UEND"), ("U_MID", "UMID"), ("SIG_MAX", "SMX"),
           ("SIG_MIN", "SMN"), ("REAC_X0", "R0")]
    free = al * dt * lg
    u = 0.0 if clamped else free
    s = -you * al * dt if clamped else 0.0
    r = you * sec * al * dt if clamped else 0.0
    fu = "0 (clamped)" if clamped else "alpha*dT*L"
    fs = "-E*alpha*dT" if clamped else "0 (free)"
    fr = "E*A*alpha*dT" if clamped else "0 (free)"
    return (program(title, body, res), {
        "RESULT_U_END": q(u, "m", fu, 1e-10),
        "RESULT_U_MID": q(u / 2, "m", fu + " at L/2", 1e-10),
        "RESULT_SIG_MAX": q(s, "Pa", fs, 10.0),
        "RESULT_SIG_MIN": q(s, "Pa", fs, 10.0),
        "RESULT_REAC_X0": q(r, "N", fr, 0.1),
    }, dict(L=lg, A=sec, E=you, alpha=al, dT=dt, n=n))


def thermo_mech_free_expansion():
    return thermo_bar("Uniform dT on a bar free to expand.", False)


def thermo_mech_clamped_bar():
    return thermo_bar("Uniform dT on a bar clamped at both ends.", True)


# -------------------------------------------------------------- nonlinear

def nonlinear_plastic_bar():
    lg, sec, you, sy, hard, force, n = 2.0, 0.01, 210e9, 250e6, 2.1e9, 3e6, 4
    # Traction curve: total strain vs stress, linear hardening past yield.
    e1 = sy / you
    ep_far = 0.1
    e2 = (sy + hard * ep_far) / you + ep_far
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'PLASTIQUE' 'ISOTROPE' 'BARR';
EPSL = PROG 0. {g(e1)} {g(e2)};
SIGL = PROG 0. {g(sy)} {g(sy + hard * ep_far)};
EVT = EVOL 'MANU' 'EPSI' EPSL 'SIGM' SIGL;
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)}
      'TRAC' EVT;
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY' 'UZ';
F1 = FORC 'FX' {g(force)} P2;
EVF = EVOL 'MANU' 'T' (PROG 0. 1.) 'F' (PROG 0. 1.);
TAB = TABL;
TAB . 'MODELE' = MO1;
TAB . 'CARACTERISTIQUES' = MA1;
TAB . 'BLOCAGES_MECANIQUES' = CL1 ET CL2;
TAB . 'CHARGEMENT' = CHAR 'MECA' F1 EVF;
TAB . 'TEMPS_CALCULES' = PROG 0. PAS 0.1 1.;
PASAPAS TAB;
U1 = TAB . 'DEPLACEMENTS' . 10;
UEND = EXTR U1 'UX' P2;
EPM = MAXI (EXCO (TAB . 'VARIABLES_INTERNES' . 10) 'EPSE');
SGM = (MAXI (EXCO (TAB . 'CONTRAINTES' . 10) 'EFFX')) / {g(sec)};
"""
    res = [("U_END", "UEND"), ("EPS_PLAS", "EPM"), ("SIGMA", "SGM")]
    s = force / sec
    ep = (s - sy) / hard
    return (program("Bar loaded past yield, linear hardening, PASAPAS.",
                    body, res), {
        "RESULT_U_END": q((s / you + ep) * lg, "m",
                          "(sigma/E+(sigma-sy)/H)*L", 1e-8, 1e-3),
        "RESULT_EPS_PLAS": q(ep, "-", "(sigma-sy)/H", 1e-7, 1e-3),
        "RESULT_SIGMA": q(s, "Pa", "F/A", 1e3, 1e-3),
    }, dict(L=lg, A=sec, E=you, sigma_y=sy, H=hard, F=force, n=n))


# --------------------------------------------------------------- negative

NEGATIVE = {
    # An unknown word is a plain string, so use it in arithmetic.
    "neg_missing_object": "X = NOSUCH + 1.;\nMESS 'RESULT_X' X;",
    "neg_unclosed_si": "SI FAUX;\n  X = 1.;\n  MESS 'RESULT_X' X;",
    "neg_oob_extr": "LX = PROG 1. 2. 3.;\nX = EXTR LX 7;\n"
                    "MESS 'RESULT_X' X;",
}

CASES = {
    "language": [lang_control_flow, lang_procedures_recursion,
                 lang_tables_lists_evol, lang_math_truncation],
    "mechanics_2d": [plane_stress_traction, plane_strain_compression,
                     plane_stress_tri3_traction, beam_2d_pure_bending],
    "mechanics_3d": [solid_3d_traction_cub8],
    "thermal": [thermal_1d_source_parabolic, thermal_1d_robin_convection,
                thermal_1d_flux_bc],
    "dynamics": [modal_axial_bar, modal_cantilever_beam],
    "couplings": [thermo_mech_free_expansion, thermo_mech_clamped_bar],
    "nonlinear": [nonlinear_plastic_bar],
}


def build():
    """Return {relative path: text} for every generated file."""
    files, entries = {}, []

    def add(cid, domain, src, **extra):
        rel = f"{BASE}/{domain}/{cid}.dgibi"
        long = [x for x in src.splitlines() if len(x) > 72]
        assert not long, (cid, long)
        files[rel] = src
        entries.append(dict(
            id=cid, kind="negative" if domain == "negative" else "analytical",
            domain=domain, file=rel,
            sha256=hashlib.sha256(src.encode()).hexdigest(), **extra))

    for domain, fns in CASES.items():
        for fn in fns:
            src, quantities, params = fn()
            for spec in quantities.values():
                spec["domain"] = domain
            add(fn.__name__, domain, src, parameters=params,
                quantities=quantities)
    for cid, body in NEGATIVE.items():
        src = "* Negative case: a Gibiane error must be reported.\n"
        src += "OPTI 'ECHO' 0;\n" + body + "\nFIN;\n"
        add(cid, "negative", src, parameters={}, expect_error=True,
            quantities={})
    manifest = {
        "schema": "gibiane-corpus/v1",
        "units": "SI: m, Pa, N, N*m, rad, K, K/m, W/(m K), W/m2, Hz",
        "tolerance_rationale": (
            "Pass if |x - ref| <= max(atol, rtol*|ref|). Cases whose discrete "
            "solution is exact use rtol 1e-4 (MESS print rounding). Larger "
            "rtol values state their discretisation allowance in the formula "
            "field or belong to incremental plasticity (1e-3)."),
        "oracle_validation": "No case has been run on real Cast3M yet.",
        "cases": entries,
    }
    files[f"{BASE}/manifest.json"] = json.dumps(manifest, indent=2) + "\n"
    return files


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=pathlib.Path, default=ROOT)
    out = ap.parse_args().out
    files = build()
    for rel, text in files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(text.encode())
    print(f"generated {len(files) - 1} cases and {BASE}/manifest.json")


if __name__ == "__main__":
    main()
