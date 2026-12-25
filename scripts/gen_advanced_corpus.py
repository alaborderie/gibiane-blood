#!/usr/bin/env python3
"""Generate corpus/advanced/**/*.dgibi and corpus/advanced/manifest.json.

Stdlib only and deterministic. Edit this file, not its outputs, then rerun:
    python3 scripts/gen_advanced_corpus.py [--out DIR]

Reference values come from closed-form mathematics, never from an engine.
Syntax follows the public Cast3M operator notices (see
docs/gibiane_spec_references.md). No case has been run on real Cast3M, so
syntax, component names and sign conventions stay unverified until then.
"""
import argparse
import hashlib
import json
import math
import pathlib

from gen_extended_corpus import g, program, q, rectangle

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "corpus/advanced"


def solid(mo="'ELASTIQUE'"):
    return f"MO1 = MODE SU 'MECANIQUE' {mo};"


def nodal_loads(name, comp, edge, loads):
    """One FORC per node, assembled into `name`. loads: [(x, y, value)]."""
    out = ""
    for i, (x, y, value) in enumerate(loads):
        out += f"PL = POIN {edge} 'PROC' ({g(x)} {g(y)});\n"
        out += f"{name} = " if not i else f"{name} = {name} ET "
        out += f"(FORC '{comp}' {g(value)} PL);\n"
    return out


# ------------------------------------------------------------ axisymmetric

def lame_cylinder_axis():
    ri, ro, hz, p, you, nu, nr = 0.1, 0.2, 0.01, 1e7, 210e9, 0.3, 80
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'AXIS';
P1 = {g(ri)} 0.;
P2 = {g(ro)} 0.;
P3 = {g(ro)} {g(hz)};
P4 = {g(ri)} {g(hz)};
BAS = DROI {nr} P1 P2;
DRT = DROI 1 P2 P3;
HAU = DROI {nr} P3 P4;
GAU = DROI 1 P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';
{solid()}
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
* Both faces held axially: plane strain along the cylinder axis
CLB = BLOQ 'UZ' BAS;
CLH = BLOQ 'UZ' HAU;
FP = PRES 'MASS' MO1 {g(p)} GAU;
U1 = RESO (RI1 ET CLB ET CLH) FP;
URI = EXTR U1 'UR' P1;
URO = EXTR U1 'UR' P2;
SG = SIGM MO1 MA1 U1;
SN = CHAN 'NOEUD' MO1 SG;
SC = CHAN 'CHPO' MO1 SN;
STT = EXTR SC 'SMTT' P1;
SRR = EXTR SC 'SMRR' P1;
"""
    res = [("UR_INNER", "URI"), ("UR_OUTER", "URO"), ("SMTT_INNER", "STT"),
           ("SR_A", "SRR")]
    a = p * ri**2 / (ro**2 - ri**2)
    b = a * ro**2

    def ur(r):
        return (1 + nu) / you * ((1 - 2 * nu) * a * r + b / r)
    note = "; A=p*ri^2/(ro^2-ri^2), B=A*ro^2"
    mesh = "; rtol covers 80 linear elements through the wall"
    return (program("Lame thick cylinder, internal pressure, plane strain.",
                    body, res), {
        "RESULT_UR_INNER": q(ur(ri), "m", "(1+nu)/E*((1-2nu)*A*ri+B/ri)"
                             + note + mesh, 1e-10, 2e-3),
        "RESULT_UR_OUTER": q(ur(ro), "m", "(1+nu)/E*((1-2nu)*A*ro+B/ro)"
                             + note + mesh, 1e-10, 2e-3),
        "RESULT_SMTT_INNER": q(
            a + b / ri**2, "Pa", "p*(ri^2+ro^2)/(ro^2-ri^2); rtol covers "
            "first-order extrapolation from Gauss points to the face", 1.0, 1e-2),
        "RESULT_SR_A": q(
            -p, "Pa", "-p, radial stress at the loaded face r=ri; rtol covers "
            "first-order extrapolation from Gauss points (2.9% at 80 el.)",
            1.0, 4e-2),
    }, dict(ri=ri, ro=ro, p=p, E=you, nu=nu, nr=nr))


# ------------------------------------------------------------------- beams

def timoshenko_cantilever():
    lg, b, h, you, nu, force, n = 1.0, 0.1, 0.2, 210e9, 0.3, -1e4, 40
    sec, iz, iy = b * h, b * h**3 / 12, h * b**3 / 12
    asec, tors = 5 * sec / 6, 4.58e-5
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'TIMO';
* VECT fixes the local Oy axis to global Y
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'SECT' {g(sec)}
      'INRY' {g(iy)} 'INRZ' {g(iz)} 'TORS' {g(tors)}
      'SECY' {g(asec)} 'SECZ' {g(asec)} 'VECT' (0. 1. 0.);
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX' 'UY' 'UZ' 'RX' 'RY' 'RZ';
F1 = FORC 'FY' {g(force)} P2;
U1 = RESO (RI1 ET CL1) F1;
UY = EXTR U1 'UY' P2;
RZ = EXTR U1 'RZ' P2;
"""
    gm = you / (2 * (1 + nu))
    w = force * lg**3 / (3 * you * iz) + force * lg / (gm * asec)
    return (program("Short deep Timoshenko cantilever, transverse tip load.",
                    body, [("UY_TIP", "UY"), ("RZ_TIP", "RZ")]), {
        "RESULT_UY_TIP": q(w, "m", "F*L^3/(3EI)+F*L/(G*As), G=E/(2(1+nu)), "
                           "As=5/6*b*h; rtol covers 40 elements", 1e-10, 1e-3),
        "RESULT_RZ_TIP": q(force * lg**2 / (2 * you * iz), "rad",
                           "F*L^2/(2EI)", 1e-10, 1e-3),
    }, dict(L=lg, b=b, h=h, E=you, nu=nu, F=force, As=asec, I=iz, n=n))


def truss_2d_two_bar():
    span, sec, you, load = 2.0, 1e-4, 210e9, 1e4
    half = span / 2
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
* Supports {g(span)} m apart, loaded apex below: two bars at 45 degrees
P1 = {g(-half)} 0.;
P2 = {g(half)} 0.;
P3 = 0. {g(-half)};
LI = (DROI 1 P1 P3) ET (DROI 1 P3 P2);
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX' 'UY';
CL2 = BLOQ P2 'UX' 'UY';
F1 = FORC 'FY' {g(-load)} P3;
U1 = RESO (RI1 ET CL1 ET CL2) F1;
UY = EXTR U1 'UY' P3;
NX = EXCO (SIGM MO1 MA1 U1) 'EFFX';
NMAX = MAXI NX;
NMIN = MINI NX;
"""
    res = [("UY_APEX", "UY"), ("N_MAX", "NMAX"), ("N_MIN", "NMIN")]
    n = load / math.sqrt(2)
    return (program("Symmetric two-bar truss, vertical apex load.", body, res), {
        "RESULT_UY_APEX": q(-load * span / (math.sqrt(2) * you * sec), "m",
                            "-P*L/(sqrt2*E*A), L = support span", 1e-10),
        "RESULT_N_MAX": q(n, "N", "P/sqrt2 (tension)", 1e-2),
        "RESULT_N_MIN": q(n, "N", "P/sqrt2 (tension, symmetry)", 1e-2),
    }, dict(L=span, A=sec, E=you, P=load))


# --------------------------------------------------------------- quadratic

def quad_qua8_pure_bending():
    lg, ht, you, nu, sig, nx, ny = 4.0, 1.0, 210e9, 0.3, 1e7, 4, 2
    he = ht / ny
    # Linear traction on 3-node edges: Simpson weights are exact.
    loads = [0.0] * (2 * ny + 1)
    for e in range(ny):
        for k, w in enumerate((1, 4, 1)):
            node = 2 * e + k
            loads[node] += w * he / 6 * sig * (node / ny - 1)
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA8' 'MODE' 'PLAN' 'CONT';
{rectangle(lg, ht, nx, ny)}
{solid()}
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
PG = POIN GAU 'PROC' (0. {g(ht / 2)});
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' PG;
{nodal_loads('FT', 'FX', 'DRT',
             [(lg, j * he / 2, f) for j, f in enumerate(loads) if f])}\
U1 = RESO (RI1 ET CLX ET CLY) FT;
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
    note = "; quadratic field is exact for QUA8"
    return (program("QUA8 pure bending strip, plane stress.", body, res), {
        "RESULT_UY_TIP": q(-kappa * lg**2 / 2, "m",
                           "-M*L^2/(2EI)=-sigma*L^2/(E*H)" + note, 1e-10),
        "RESULT_UX_TOP": q(sig * lg / you, "m", "sigma*L/E" + note, 1e-10),
        "RESULT_SMXX_TOP": q(sig, "Pa", "M*(y-H/2)/I at y=H" + note, 10.0),
    }, dict(L=lg, H=ht, E=you, nu=nu, sigma=sig, nx=nx, ny=ny))


def quad_tri6_traction():
    lg, ht, you, nu, sig, nx, ny = 2.0, 1.0, 210e9, 0.3, 1e7, 4, 2
    he = ht / ny
    loads = [0.0] * (2 * ny + 1)
    for e in range(ny):
        for k, w in enumerate((1, 4, 1)):
            loads[2 * e + k] += w * he / 6 * sig
    body = f"""
OPTI 'DIME' 2 'ELEM' 'TRI6' 'MODE' 'PLAN' 'CONT';
{rectangle(lg, ht, nx, ny)}
{solid()}
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' BAS;
{nodal_loads('FT', 'FX', 'DRT',
             [(lg, j * he / 2, f) for j, f in enumerate(loads)])}\
U1 = RESO (RI1 ET CLX ET CLY) FT;
UXL = EXTR U1 'UX' P3;
UYH = EXTR U1 'UY' P3;
SG = SIGM MO1 MA1 U1;
SXX = MAXI (EXCO SG 'SMXX');
SXN = MINI (EXCO SG 'SMXX');
"""
    res = [("UX_END", "UXL"), ("UY_TOP", "UYH"), ("SMXX_MAX", "SXX"),
           ("SMXX_MIN", "SXN")]
    return (program("TRI6 uniaxial tension, plane stress.", body, res), {
        "RESULT_UX_END": q(sig * lg / you, "m", "sigma*L/E", 1e-12),
        "RESULT_UY_TOP": q(-nu * sig * ht / you, "m", "-nu*sigma*H/E", 1e-12),
        "RESULT_SMXX_MAX": q(sig, "Pa", "sigma", 1.0),
        "RESULT_SMXX_MIN": q(sig, "Pa", "sigma", 1.0),
    }, dict(L=lg, H=ht, E=you, nu=nu, sigma=sig, nx=nx, ny=ny))


# --------------------------------------------------------------- materials

def orthotropic_2d_traction():
    lg, ht, sig, nx, ny = 2.0, 1.0, 1e7, 4, 2
    e1, e2, nu12, g12 = 200e9, 70e9, 0.25, 30e9
    right = [(lg, j * ht / ny, sig * ht / ny * (0.5 if j in (0, ny) else 1))
             for j in range(ny + 1)]
    top = [(i * lg / nx, ht, sig * lg / nx * (0.5 if i in (0, nx) else 1))
           for i in range(nx + 1)]
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'CONT';
{rectangle(lg, ht, nx, ny)}
{solid("'ELASTIQUE' 'ORTHOTROPE'")}
* Material axis 1 is global X
MA1 = MATE MO1 'DIRECTION' (1. 0.) 'PARALLELE'
      'YG1' {g(e1)} 'YG2' {g(e2)} 'YG3' {g(e2)}
      'NU12' {g(nu12)} 'NU23' 0.3 'NU13' {g(nu12)}
      'G12' {g(g12)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' BAS;
KT = RI1 ET CLX ET CLY;
{nodal_loads('F1', 'FX', 'DRT', right)}\
{nodal_loads('F2', 'FY', 'HAU', top)}\
U1 = RESO KT F1;
U2 = RESO KT F2;
UX1 = EXTR U1 'UX' P3;
UY1 = EXTR U1 'UY' P3;
UX2 = EXTR U2 'UX' P3;
UY2 = EXTR U2 'UY' P3;
"""
    res = [("AXIS1_UX", "UX1"), ("AXIS1_UY", "UY1"), ("AXIS2_UX", "UX2"),
           ("AXIS2_UY", "UY2")]
    return (program("Orthotropic plane stress tension along axes 1 and 2.",
                    body, res), {
        "RESULT_AXIS1_UX": q(sig * lg / e1, "m", "sigma*L/E1", 1e-12),
        "RESULT_AXIS1_UY": q(-nu12 * sig * ht / e1, "m", "-nu12*sigma*H/E1",
                             1e-12),
        "RESULT_AXIS2_UX": q(-nu12 * sig * lg / e1, "m",
                             "-nu21*sigma*L/E2 = -nu12*sigma*L/E1", 1e-12),
        "RESULT_AXIS2_UY": q(sig * ht / e2, "m", "sigma*H/E2", 1e-12),
    }, dict(L=lg, H=ht, E1=e1, E2=e2, nu12=nu12, G12=g12, sigma=sig,
            nx=nx, ny=ny))


# ------------------------------------------------------------------ shells

def plate_coq4_pure_bending():
    lg, wd, th, you, nu, mom, nx, ny = 1.0, 0.2, 0.01, 210e9, 0.3, 100.0, 10, 2
    loads = ""
    for j in range(ny + 1):
        m = mom * wd / ny * (0.5 if j in (0, ny) else 1)
        loads += f"PL = POIN DRT 'PROC' ({g(lg)} {g(j * wd / ny)} 0.);\n"
        loads += "FT = " if not j else "FT = FT ET "
        loads += f"(MOME 'MY' {g(m)} PL);\n"
    body = f"""
OPTI 'DIME' 3 'ELEM' 'QUA4';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
P3 = {g(lg)} {g(wd)} 0.;
P4 = 0. {g(wd)} 0.;
BAS = DROI {nx} P1 P2;
DRT = DROI {ny} P2 P3;
HAU = DROI {nx} P3 P4;
GAU = DROI {ny} P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'COQ4';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'EPAI' {g(th)};
RI1 = RIGI MO1 MA1;
* Cylindrical bending: no curvature across the width
CL1 = BLOQ SU 'UY' 'RX' 'RZ';
CL2 = BLOQ GAU 'UX' 'UZ' 'RY';
{loads}U1 = RESO (RI1 ET CL1 ET CL2) FT;
UZ = EXTR U1 'UZ' P2;
RY = EXTR U1 'RY' P2;
"""
    d = you * th**3 / (12 * (1 - nu**2))
    note = ", D=E*h^3/(12(1-nu^2)); rtol covers COQ4 shear treatment"
    return (program("COQ4 cylindrical bending under an edge moment.", body,
                    [("UZ_TIP", "UZ"), ("RY_TIP", "RY")]), {
        "RESULT_UZ_TIP": q(-mom * lg**2 / (2 * d), "m", "-M*L^2/(2D)" + note,
                           1e-9, 5e-3),
        "RESULT_RY_TIP": q(mom * lg / d, "rad", "M*L/D" + note, 1e-9, 5e-3),
    }, dict(L=lg, b=wd, h=th, E=you, nu=nu, M=mom, nx=nx, ny=ny))


# ------------------------------------------------------------- constraints

def rela_tied_bars():
    lg, you1, a1, you2, a2, force = 1.0, 210e9, 1e-4, 70e9, 2e-4, 1e4
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P1 = 0. 0.;
P2 = {g(lg)} 0.;
P3 = 0. 0.5;
P4 = {g(lg)} 0.5;
LI1 = DROI 2 P1 P2;
LI2 = DROI 2 P3 P4;
MO1 = MODE LI1 'MECANIQUE' 'ELASTIQUE' 'BARR';
MO2 = MODE LI2 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you1)} 'NU' 0.3 'SECT' {g(a1)};
MA2 = MATE MO2 'YOUN' {g(you2)} 'NU' 0.3 'SECT' {g(a2)};
RI1 = (RIGI MO1 MA1) ET (RIGI MO2 MA2);
CL1 = BLOQ P1 'UX';
CL2 = BLOQ P3 'UX';
CL3 = BLOQ (LI1 ET LI2) 'UY';
* Tie the two tips: UX(P2) - UX(P4) = 0
RL = RELA 1. 'UX' P2 - 1. 'UX' P4;
F1 = FORC 'FX' {g(force)} P2;
U1 = RESO (RI1 ET CL1 ET CL2 ET CL3 ET RL) F1;
UA = EXTR U1 'UX' P2;
UB = EXTR U1 'UX' P4;
RE1 = REAC (CL1 ET CL2) U1;
RA = EXTR RE1 'FX' P1;
RB = EXTR RE1 'FX' P3;
"""
    res = [("U_P2", "UA"), ("U_P4", "UB"), ("REAC_1", "RA"), ("REAC_2", "RB")]
    k1, k2 = you1 * a1 / lg, you2 * a2 / lg
    u = force / (k1 + k2)
    return (program("Two parallel bars tied at the tip with RELA.", body, res), {
        "RESULT_U_P2": q(u, "m", "F*L/(E1A1+E2A2)", 1e-11),
        "RESULT_U_P4": q(u, "m", "F*L/(E1A1+E2A2) (tied)", 1e-11),
        "RESULT_REAC_1": q(-k1 * u, "N", "-F*E1A1/(E1A1+E2A2)", 1e-2),
        "RESULT_REAC_2": q(-k2 * u, "N", "-F*E2A2/(E1A1+E2A2)", 1e-2),
    }, dict(L=lg, E1=you1, A1=a1, E2=you2, A2=a2, F=force))


def unilateral_contact_gap():
    lg, sec, you, gap, force = 1.0, 1e-4, 210e9, 1e-4, 1e4
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P1 = 0. 0.;
P2 = {g(lg)} 0.;
LI = DROI 4 P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY';
* Unilateral stop: UX(P2) <= gap
CM = BLOQ 'MAXI' 'UX' P2;
DG = DEPI CM {g(gap)};
F1 = FORC 'FX' {g(force)} P2;
U1 = RESO (RI1 ET CL1 ET CL2 ET CM) (F1 ET DG);
UE = EXTR U1 'UX' P2;
RS = EXTR (REAC CM U1) 'FX' P2;
RL = EXTR (REAC CL1 U1) 'FX' P1;
"""
    res = [("U_END", "UE"), ("REAC_STOP", "RS"), ("REAC_LEFT", "RL")]
    k = you * sec / lg
    return (program("Bar closing a gap against a rigid stop.", body, res), {
        "RESULT_U_END": q(gap, "m", "g, contact active since F > k*g", 1e-10),
        "RESULT_REAC_STOP": q(-(force - k * gap), "N", "-(F-EA*g/L)", 1e-2),
        "RESULT_REAC_LEFT": q(-k * gap, "N", "-EA*g/L", 1e-2),
    }, dict(L=lg, A=sec, E=you, gap=gap, F=force))


# --------------------------------------------------------------- transient

def thermal_transient_lumped():
    lg, ht, k, rho, cp, hc = 0.01, 0.001, 400.0, 2700.0, 900.0, 40.0
    t0, text, steps = 400.0, 300.0, 200
    tau = rho * cp * lg / hc
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'DEFO';
{rectangle(lg, ht, 4, 1)}
MOT1 = MODE SU 'THERMIQUE' 'ISOTROPE';
MOC1 = MODE DRT 'THERMIQUE' 'CONVECTION';
MAT1 = MATE MOT1 'K' {g(k)} 'RHO' {g(rho)} 'C' {g(cp)};
MAC1 = MATE MOC1 'H' {g(hc)};
TAMB = MANU 'CHPO' DRT 1 'T' {g(text)};
EVT = EVOL 'MANU' 'T' (PROG 0. {g(2 * tau)}) 'F' (PROG 1. 1.);
TAB = TABL;
TAB . 'MODELE' = MOT1 ET MOC1;
TAB . 'CARACTERISTIQUES' = MAT1 ET MAC1;
TAB . 'CHARGEMENT' = CHAR 'TECO' TAMB EVT;
TAB . 'TEMPERATURES' = TABL;
TAB . 'TEMPERATURES' . 0 = MANU 'CHPO' SU 1 'T' {g(t0)};
TAB . 'TEMPS_CALCULES' = PROG 0. PAS {g(tau / steps)} {g(tau)};
PASAPAS TAB;
TF = TAB . 'TEMPERATURES' . {steps};
TA = EXTR TF 'T' P1;
TB = EXTR TF 'T' P2;
"""
    ref = text + (t0 - text) * math.exp(-1)
    formula = ("Te+(T0-Te)*exp(-h*t/(rho*c*L)) at t=rho*c*L/h; atol covers "
               "Bi=h*L/k=0.001 and 200 implicit Euler steps")
    return (program("Lumped-capacity cooling by convection, PASAPAS.", body,
                    [("T_BACK", "TA"), ("T_SURF", "TB")]), {
        "RESULT_T_BACK": q(ref, "K", formula, 0.25, 0.0),
        "RESULT_T_SURF": q(ref, "K", formula, 0.25, 0.0),
    }, dict(L=lg, k=k, rho=rho, c=cp, h=hc, T0=t0, Te=text, t=tau,
            steps=steps))


def modal_simply_supported_beam():
    lg, b, you, rho, n = 4.0, 0.1, 210e9, 7800.0, 40
    sec, iz = b**2, b**4 / 12
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'POUT';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'RHO' {g(rho)}
      'SECT' {g(sec)} 'INRY' {g(iz)} 'INRZ' {g(iz)}
      'TORS' {g(1.406e-5)};
RI1 = RIGI MO1 MA1;
MS1 = MASS MO1 MA1;
CL1 = BLOQ P1 'UY';
CL2 = BLOQ P2 'UY';
* Keep only bending in the XY plane
CL3 = BLOQ LI 'UX' 'UZ' 'RX' 'RY';
KT = RI1 ET CL1 ET CL2 ET CL3;
TM = VIBR 'PROCHE' (PROG 1.) (LECT 2) KT MS1 'TBAS';
FA = TM . 'MODES' . 1 . 'FREQUENCE';
FB = TM . 'MODES' . 2 . 'FREQUENCE';
"""
    f1 = math.pi / (2 * lg**2) * math.sqrt(you * iz / (rho * sec))
    note = "; rtol covers 40 elements and rotary inertia"
    return (program("First two bending modes, simply supported beam.", body,
                    [("FREQ_1", "FA"), ("FREQ_2", "FB")]), {
        "RESULT_FREQ_1": q(f1, "Hz", "pi/(2L^2)*sqrt(EI/(rho A))" + note,
                           1e-3, 3e-3),
        "RESULT_FREQ_2": q(4 * f1, "Hz", "4*pi/(2L^2)*sqrt(EI/(rho A))" + note,
                           1e-3, 3e-3),
    }, dict(L=lg, A=sec, I=iz, E=you, rho=rho, n=n))


# ---------------------------------------------------------------- language

def lang_listmots_ops():
    body = """
OPTI 'DIME' 2;
LM = MOTS 'UX' 'UY' 'UZ';
L2 = INSE LM 2 'RX';
L3 = ENLE L2 1;
N2 = DIME L2;
N3 = DIME L3;
M2 = EXTR L2 2;
M3 = EXTR L3 2;
K2 = 0;
SI (M2 EGA 'RX');
  K2 = 1;
FINSI;
K3 = 0;
SI (M3 EGA 'UY');
  K3 = 1;
FINSI;
P1 = 0. 0.;
CHA = MANU 'CHPO' P1 2 'UX' 3. 'UY' 4.;
CHB = MANU 'CHPO' P1 2 'UX' 1. 'UY' 2.;
LU = MOTS 'UX' 'UY';
LF = MOTS 'FX' 'FY';
CHF = NOMC LU LF CHA;
VNOM = EXTR CHF 'FY' P1;
CHC = COLI CHA 2. CHB 3.;
VCX = EXTR CHC 'UX' P1;
VCY = EXTR CHC 'UY' P1;
WK = MAXI (PSCA CHA CHF LU LF);
VA = 3. 4.;
VB = 1. 2.;
DOT = VA PSCA VB;
NV = NORM VA;
KT = 0;
SI ((TYPE LM) EGA 'LISTMOTS');
  KT = 1;
FINSI;
TB = TABL;
TB . 'K' = 1;
OUBL TB 'K';
KO = 0;
SI (EXIS TB 'K');
  KO = 1;
FINSI;
ERRE 0;
"""
    res = [("DIME_INSE", "N2"), ("DIME_ENLE", "N3"), ("EXTR_INSE", "K2"),
           ("EXTR_ENLE", "K3"), ("NOMC_FY", "VNOM"), ("COLI_UX", "VCX"),
           ("COLI_UY", "VCY"), ("PSCA_FIELD", "WK"), ("PSCA_VEC", "DOT"),
           ("NORM_VEC", "NV"), ("TYPE_OK", "KT"), ("OUBL_EXIS", "KO")]

    def n(value, formula):
        return q(value, "-", formula, 0.0, 0.0)
    return (program("LISTMOTS, field renaming and algebra, TYPE, OUBL.",
                    body, res), {
        "RESULT_DIME_INSE": n(4, "3 words plus one insertion"),
        "RESULT_DIME_ENLE": n(3, "4 words minus one removal"),
        "RESULT_EXTR_INSE": n(1, "word 2 is the inserted RX"),
        "RESULT_EXTR_ENLE": n(1, "word 2 of (RX UY UZ) is UY"),
        "RESULT_NOMC_FY": q(4.0, "-", "UY value renamed FY"),
        "RESULT_COLI_UX": q(9.0, "-", "2*3+3*1"),
        "RESULT_COLI_UY": q(14.0, "-", "2*4+3*2"),
        "RESULT_PSCA_FIELD": q(25.0, "-", "3*3+4*4"),
        "RESULT_PSCA_VEC": q(11.0, "-", "3*1+4*2"),
        "RESULT_NORM_VEC": q(5.0, "-", "sqrt(3^2+4^2)"),
        "RESULT_TYPE_OK": n(1, "TYPE of a LISTMOTS"),
        "RESULT_OUBL_EXIS": n(0, "index removed by OUBL"),
    }, {})


# ---------------------------------------------------------------- negative

NEGATIVE = {
    "neg_erre_5": "ERRE 5;",
    # A beam formulation on a surface mesh.
    "neg_bad_elem_mode": """OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'CONT';
""" + rectangle(1.0, 1.0, 1, 1) + """
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'POUT';""",
}

CASES = {
    "axisymmetric": [lame_cylinder_axis],
    "beams": [timoshenko_cantilever, truss_2d_two_bar],
    "quadratic": [quad_qua8_pure_bending, quad_tri6_traction],
    "materials": [orthotropic_2d_traction],
    "shells": [plate_coq4_pure_bending],
    "constraints": [rela_tied_bars, unilateral_contact_gap],
    "transient": [thermal_transient_lumped, modal_simply_supported_beam],
    "language_adv": [lang_listmots_ops],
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
        "units": "SI: m, Pa, N, N*m, rad, K, Hz, s, W/(m K), W/(m2 K)",
        "tolerance_rationale": (
            "Pass if |x - ref| <= max(atol, rtol*|ref|). Cases whose discrete "
            "solution is exact use rtol 1e-4 (MESS print rounding). Larger "
            "tolerances state their discretisation allowance in the formula "
            "field."),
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
