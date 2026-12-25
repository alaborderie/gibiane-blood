#!/usr/bin/env python3
"""Generate the increment 4 holdout corpus, corpus/holdout_inc4/.

Stdlib only and deterministic. Edit this file, not its outputs, then rerun:
    python3 -B scripts/gen_inc4_corpus.py [--out DIR]

The decks were written before increment 4 was developed. References and
tolerances come from mechanics (see corpus/holdout_inc4/README.md), never
from an engine. No deck has run on real Cast3M, so syntax, component names,
material and sign conventions stay unverified until then.
"""
import argparse
import hashlib
import json
import math
import pathlib
import sys

sys.dont_write_bytecode = True
from gen_extended_corpus import g, program, q, rectangle  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "corpus/holdout_inc4"
EXACT = 1e-4  # exact discrete solution: only MESS print rounding remains


def exact(value, unit, formula, scale=None):
    """Nodally exact quantity. A zero reference needs a scale for its atol."""
    return q(value, unit, formula,
             1e-6 * abs(scale if scale is not None else value), EXACT)


def nodal(name, comp, edge, points):
    """One FORC per node of `edge`. points: [(coords, value)]."""
    out = ""
    for i, (xyz, value) in enumerate(points):
        at = " ".join(g(c) for c in xyz)
        head = f"{name} = " if not i else f"{name} = {name} ET "
        out += f"PL = POIN {edge} 'PROC' ({at});\n"
        out += f"{head}(FORC '{comp}' {g(value)} PL);\n"
    return out


def trapeze(total, n):
    return [total / n * (0.5 if i in (0, n) else 1.0) for i in range(n + 1)]


# ------------------------------------------------------------- MODE AXIS

def inc4_axis_solid_tension():
    r, hz, sig, you, nu, nr, nz = 0.04, 0.1, 8e7, 70e9, 0.33, 4, 5
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'AXIS';
{rectangle(r, hz, nr, nz)}
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
CLZ = BLOQ 'UZ' BAS;
CLR = BLOQ 'UR' GAU;
* Negative pressure pulls on the top face
FT = PRES 'MASS' MO1 {g(-sig)} HAU;
U1 = RESO (RI1 ET CLZ ET CLR) FT;
UR = EXTR U1 'UR' P3;
UZ = EXTR U1 'UZ' P3;
UA = EXTR U1 'UR' P4;
RE = REAC CLZ U1;
FZ = MAXI (RESU RE) 'AVEC' (MOTS 'FZ');
"""
    ur, uz = -nu * sig * r / you, sig * hz / you
    return ("Solid cylinder through the axis, uniaxial tension.", body,
            [("UR_OUTER", "UR"), ("UZ_TOP", "UZ"), ("UR_AXIS", "UA"),
             ("REAC_Z", "FZ")], {
                "RESULT_UR_OUTER": exact(ur, "m", "-nu*sigma*R/E"),
                "RESULT_UZ_TOP": exact(uz, "m", "sigma*H/E"),
                "RESULT_UR_AXIS": exact(0.0, "m", "symmetry on r=0", ur),
                "RESULT_REAC_Z": exact(
                    -sig * math.pi * r**2, "N",
                    "-sigma*pi*R^2, forces taken over the full circle"),
            }, dict(R=r, H=hz, sigma=sig, E=you, nu=nu, nr=nr, nz=nz))


def inc4_axis_cylinder_external():
    ri, ro, hz, p, you, nu, nr = 0.05, 0.15, 0.02, 4e7, 110e9, 0.34, 160
    nz = 8
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'AXIS';
P1 = {g(ri)} 0.;
P2 = {g(ro)} 0.;
P3 = {g(ro)} {g(hz)};
P4 = {g(ri)} {g(hz)};
BAS = DROI {nr} P1 P2;
DRT = DROI {nz} P2 P3;
HAU = DROI {nr} P3 P4;
GAU = DROI {nz} P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)};
RI1 = RIGI MO1 MA1;
* Top face free: no axial stress
CLZ = BLOQ 'UZ' BAS;
FP = PRES 'MASS' MO1 {g(p)} DRT;
U1 = RESO (RI1 ET CLZ) FP;
URI = EXTR U1 'UR' P1;
URO = EXTR U1 'UR' P2;
UZ = EXTR U1 'UZ' P4;
"""
    a = -p * ro**2 / (ro**2 - ri**2)
    b = a * ri**2

    def ur(r):
        return ((1 - nu) * a * r + (1 + nu) * b / r) / you
    tol = 2.5e-3
    note = (f"; A=-p*ro^2/(ro^2-ri^2), B=A*ri^2; rtol {tol:g}, the discrete "
            f"QUA4 error on {nr}x{nz} stays below half of it")
    return ("Thick cylinder, external pressure, axially free.", body,
            [("UR_INNER", "URI"), ("UR_OUTER", "URO"), ("UZ_TOP", "UZ")], {
                "RESULT_UR_INNER": q(ur(ri), "m",
                                     "((1-nu)*A*ri+(1+nu)*B/ri)/E" + note,
                                     1e-10, tol),
                "RESULT_UR_OUTER": q(ur(ro), "m",
                                     "((1-nu)*A*ro+(1+nu)*B/ro)/E" + note,
                                     1e-10, tol),
                "RESULT_UZ_TOP": q(-2 * nu * a * hz / you, "m",
                                   "-2*nu*A*H/E" + note, 1e-10, tol),
            }, dict(ri=ri, ro=ro, H=hz, p=p, E=you, nu=nu, nr=nr, nz=nz))


# ------------------------------------------------------------------ TIMO

def inc4_timo_three_point_xz():
    lg, b, h, you, nu, force, half = 0.6, 0.08, 0.15, 200e9, 0.25, -5e4, 20
    sec, iy, iz = b * h, b * h**3 / 12, h * b**3 / 12
    ay, az, tors = 0.5 * sec, 5 * sec / 6, 1.6e-5
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
PM = {g(lg / 2)} 0. 0.;
P2 = {g(lg)} 0. 0.;
LI = (DROI {half} P1 PM) ET (DROI {half} PM P2);
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'TIMO';
* Local Oy is global Y. SECY differs from SECZ on purpose.
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'SECT' {g(sec)}
      'INRY' {g(iy)} 'INRZ' {g(iz)} 'TORS' {g(tors)}
      'SECY' {g(ay)} 'SECZ' {g(az)} 'VECT' (0. 1. 0.);
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX' 'UZ';
CL2 = BLOQ P2 'UZ';
CL3 = BLOQ LI 'UY' 'RX' 'RZ';
F1 = FORC 'FZ' {g(force)} PM;
U1 = RESO (RI1 ET CL1 ET CL2 ET CL3) F1;
WM = EXTR U1 'UZ' PM;
R1 = EXTR U1 'RY' P1;
R2 = EXTR U1 'RY' P2;
RE = REAC (CL1 ET CL2) U1;
F1Z = EXTR RE 'FZ' P1;
"""
    gm = you / (2 * (1 + nu))
    w = force * lg**3 / (48 * you * iy) + force * lg / (4 * gm * az)
    rot = -force * lg**2 / (16 * you * iy)
    tol = 2e-3
    note = (f"; rtol covers 1/(4n^2)={1 / (4 * half**2):.1e} of a reduced "
            f"integration element, n={half} per half span")
    return ("Simply supported short beam in XZ, mid-span load (TIMO).", body,
            [("UZ_MID", "WM"), ("RY_LEFT", "R1"), ("RY_RIGHT", "R2"),
             ("REAC_LEFT", "F1Z")], {
                "RESULT_UZ_MID": q(w, "m", "F*L^3/(48EIy)+F*L/(4*G*SECZ)"
                                   + note, 1e-10, tol),
                "RESULT_RY_LEFT": q(rot, "rad", "-F*L^2/(16EIy)" + note,
                                    1e-10, tol),
                "RESULT_RY_RIGHT": q(-rot, "rad", "F*L^2/(16EIy)" + note,
                                     1e-10, tol),
                "RESULT_REAC_LEFT": exact(-force / 2, "N", "-F/2"),
            }, dict(L=lg, b=b, h=h, E=you, nu=nu, F=force, Iy=iy, SECY=ay,
                    SECZ=az, n_half=half))


def inc4_timo_moment_torsion():
    lg, you, nu, mom, torque, n = 0.5, 71e9, 0.32, 3000.0, 800.0, 10
    sec, iy, iz, tors, az = 6e-3, 1.8e-5, 5e-6, 1.2e-5, 5e-3
    body = f"""
OPTI 'DIME' 3 'ELEM' 'SEG2';
P1 = 0. 0. 0.;
P2 = 0. {g(lg)} 0.;
LI = DROI {n} P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'TIMO';
* Beam along Y, local Oy along -X
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'SECT' {g(sec)}
      'INRY' {g(iy)} 'INRZ' {g(iz)} 'TORS' {g(tors)}
      'SECY' {g(az)} 'SECZ' {g(az)} 'VECT' (-1. 0. 0.);
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX' 'UY' 'UZ' 'RX' 'RY' 'RZ';
KT = RI1 ET CL1;
U1 = RESO KT (MOME 'MX' {g(mom)} P2);
U2 = RESO KT (MOME 'MY' {g(torque)} P2);
W = EXTR U1 'UZ' P2;
RX = EXTR U1 'RX' P2;
RY = EXTR U2 'RY' P2;
"""
    gm = you / (2 * (1 + nu))
    note = "; no shear force, so no shear term and no locking"
    return ("Skew TIMO cantilever: tip bending moment, then torque.", body,
            [("UZ_TIP", "W"), ("RX_TIP", "RX"), ("RY_TWIST", "RY")], {
                "RESULT_UZ_TIP": exact(mom * lg**2 / (2 * you * iy), "m",
                                       "M*L^2/(2EIy)" + note),
                "RESULT_RX_TIP": exact(mom * lg / (you * iy), "rad",
                                       "M*L/(EIy)" + note),
                "RESULT_RY_TWIST": exact(torque * lg / (gm * tors), "rad",
                                         "T*L/(G*J)"),
            }, dict(L=lg, E=you, nu=nu, M=mom, T=torque, Iy=iy, J=tors, n=n))


# ------------------------------------------------------------ ORTHOTROPE

def rotated_strain(sig_x, e1, e2, nu12, g12, deg):
    """(ex, ey, gamma_xy) under sigma_x, by rotating into material axes."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    s1, s2, t12 = sig_x * c * c, sig_x * s * s, -sig_x * s * c
    a, b = s1 / e1 - nu12 * s2 / e1, s2 / e2 - nu12 * s1 / e1
    gam = t12 / g12
    return (a * c * c + b * s * s - gam * s * c,
            a * s * s + b * c * c + gam * s * c,
            2 * (a - b) * s * c + gam * (c * c - s * s))


def off_axis(cid_title, lg, ht, nx, ny, sig, e1, e2, e3, nu12, nu23, nu13,
             g12, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    right = [((lg, i * ht / ny), v)
             for i, v in enumerate(trapeze(sig * ht, ny))]
    left = [((0.0, i * ht / ny), -v)
            for i, v in enumerate(trapeze(sig * ht, ny))]
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'CONT';
{rectangle(lg, ht, nx, ny)}
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'ORTHOTROPE';
* Material axis 1 at {deg} degrees from global X
MA1 = MATE MO1 'DIRECTION' ({g(c)} {g(s)}) 'PARALLELE'
      'YG1' {g(e1)} 'YG2' {g(e2)} 'YG3' {g(e3)}
      'NU12' {g(nu12)} 'NU23' {g(nu23)} 'NU13' {g(nu13)}
      'G12' {g(g12)};
RI1 = RIGI MO1 MA1;
* Isostatic supports: shear strain stays free
CL1 = BLOQ P1 'UX' 'UY';
CL2 = BLOQ P2 'UY';
{nodal('FR', 'FX', 'DRT', right)}\
{nodal('FL', 'FX', 'GAU', left)}\
U1 = RESO (RI1 ET CL1 ET CL2) (FR ET FL);
UX3 = EXTR U1 'UX' P3;
UY3 = EXTR U1 'UY' P3;
UX4 = EXTR U1 'UX' P4;
"""
    ex, ey, gam = rotated_strain(sig, e1, e2, nu12, g12, deg)
    ux3 = ex * lg + gam * ht
    note = "; uniform stress, exact for QUA4; u=ex*x+gxy*y, v=ey*y"
    return (cid_title, body,
            [("UX_P3", "UX3"), ("UY_P3", "UY3"), ("UX_P4", "UX4")], {
                "RESULT_UX_P3": exact(ux3, "m", "ex*L+gxy*H" + note),
                "RESULT_UY_P3": exact(ey * ht, "m", "ey*H" + note),
                "RESULT_UX_P4": exact(gam * ht, "m", "gxy*H" + note,
                                      ex * lg),
            }, dict(L=lg, H=ht, nx=nx, ny=ny, sigma=sig, E1=e1, E2=e2, E3=e3,
                    nu12=nu12, nu23=nu23, nu13=nu13, G12=g12, angle=deg))


def inc4_ortho_off_axis():
    return off_axis("Orthotropic plane stress, material axes at 30 degrees.",
                    1.5, 0.5, 6, 2, 3e7, 140e9, 10e9, 10e9, 0.3, 0.4, 0.3,
                    5e9, 30.0)


def inc4_ortho_isotropic_limit():
    you, nu = 120e9, 0.22
    return off_axis("Control: isotropic constants entered as ORTHOTROPE.",
                    0.8, 0.4, 4, 2, 2.5e7, you, you, you, nu, nu, nu,
                    you / (2 * (1 + nu)), 37.0)


def inc4_ortho_plane_strain():
    lg, ht, sig, nx, ny = 1.2, 0.6, 5e7, 4, 3
    e1, e2, e3 = 180e9, 60e9, 25e9
    nu12, nu23, nu13, g12 = 0.28, 0.35, 0.2, 20e9
    right = [((lg, i * ht / ny), v)
             for i, v in enumerate(trapeze(sig * ht, ny))]
    body = f"""
OPTI 'DIME' 2 'ELEM' 'QUA4' 'MODE' 'PLAN' 'DEFO';
{rectangle(lg, ht, nx, ny)}
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'ORTHOTROPE';
* Material axis 1 is global Y, load is along material axis 2
MA1 = MATE MO1 'DIRECTION' (0. 1.) 'PARALLELE'
      'YG1' {g(e1)} 'YG2' {g(e2)} 'YG3' {g(e3)}
      'NU12' {g(nu12)} 'NU23' {g(nu23)} 'NU13' {g(nu13)}
      'G12' {g(g12)};
RI1 = RIGI MO1 MA1;
CLX = BLOQ 'UX' GAU;
CLY = BLOQ 'UY' BAS;
{nodal('FR', 'FX', 'DRT', right)}\
U1 = RESO (RI1 ET CLX ET CLY) FR;
UX = EXTR U1 'UX' P3;
UY = EXTR U1 'UY' P3;
"""
    s3 = nu23 * sig * e3 / e2
    ex = sig / e2 - nu23 * s3 / e2
    ey = -nu12 * sig / e1 - nu13 * s3 / e1
    note = "; s3=nu23*s*E3/E2 from e3=0; nu_ij/E_i = nu_ji/E_j"
    return ("Orthotropic plane strain tension across material axis 1.", body,
            [("UX_P3", "UX"), ("UY_P3", "UY")], {
                "RESULT_UX_P3": exact(ex * lg, "m",
                                      "(s/E2-nu23*s3/E2)*L" + note),
                "RESULT_UY_P3": exact(ey * ht, "m",
                                      "(-nu12*s/E1-nu13*s3/E1)*H" + note),
            }, dict(L=lg, H=ht, sigma=sig, E1=e1, E2=e2, E3=e3, nu12=nu12,
                    nu23=nu23, nu13=nu13, G12=g12, nx=nx, ny=ny))


# ------------------------------------------------------------------ COQ4

def inc4_coq4_tilted_membrane():
    lg, wd, th, you, nu, sig, deg = 0.8, 0.3, 4e-3, 73e9, 0.31, 6e7, 35.0
    nx, ny = 6, 3
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    nodes = [(lg * c, j * wd / ny, lg * s) for j in range(ny + 1)]
    loads = trapeze(sig * wd * th, ny)
    body = f"""
OPTI 'DIME' 3 'ELEM' 'QUA4';
* Strip in the plane turned {deg:g} degrees about Y
P1 = 0. 0. 0.;
P2 = {g(lg * c)} 0. {g(lg * s)};
P3 = {g(lg * c)} {g(wd)} {g(lg * s)};
P4 = 0. {g(wd)} 0.;
BAS = DROI {nx} P1 P2;
DRT = DROI {ny} P2 P3;
HAU = DROI {nx} P3 P4;
GAU = DROI {ny} P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'COQ4';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'EPAI' {g(th)};
RI1 = RIGI MO1 MA1;
CL1 = BLOQ GAU 'UX' 'UZ' 'RX' 'RY' 'RZ';
CL2 = BLOQ P1 'UY';
{nodal('FX', 'FX', 'DRT', [(p, v * c) for p, v in zip(nodes, loads)])}\
{nodal('FZ', 'FZ', 'DRT', [(p, v * s) for p, v in zip(nodes, loads)])}\
U1 = RESO (RI1 ET CL1 ET CL2) (FX ET FZ);
UX = EXTR U1 'UX' P3;
UY = EXTR U1 'UY' P3;
UZ = EXTR U1 'UZ' P3;
"""
    d = sig * lg / you
    note = "; uniform membrane stress, exact for COQ4"
    return ("COQ4 strip tilted in space, in-plane tension.", body,
            [("UX_P3", "UX"), ("UY_P3", "UY"), ("UZ_P3", "UZ")], {
                "RESULT_UX_P3": exact(d * c, "m", "sigma*L/E*cos" + note),
                "RESULT_UY_P3": exact(-nu * sig * wd / you, "m",
                                      "-nu*sigma*b/E" + note),
                "RESULT_UZ_P3": exact(d * s, "m", "sigma*L/E*sin" + note),
            }, dict(L=lg, b=wd, h=th, E=you, nu=nu, sigma=sig, angle=deg,
                    nx=nx, ny=ny))


def inc4_coq4_corner_twist():
    a, th, you, nu, force, n = 0.5, 5e-3, 70e9, 0.33, 5.0, 8
    body = f"""
OPTI 'DIME' 3 'ELEM' 'QUA4';
P1 = 0. 0. 0.;
P2 = {g(a)} 0. 0.;
P3 = {g(a)} {g(a)} 0.;
P4 = 0. {g(a)} 0.;
BAS = DROI {n} P1 P2;
DRT = DROI {n} P2 P3;
HAU = DROI {n} P3 P4;
GAU = DROI {n} P4 P1;
SU = DALL BAS DRT HAU GAU 'PLAN';
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'COQ4';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' {g(nu)} 'EPAI' {g(th)};
RI1 = RIGI MO1 MA1;
* Three corners held, load on the fourth: uniform twisting moment
CL1 = BLOQ P1 'UX' 'UY' 'UZ';
CL2 = BLOQ P2 'UY' 'UZ';
CL3 = BLOQ P4 'UZ';
F1 = FORC 'FZ' {g(force)} P3;
U1 = RESO (RI1 ET CL1 ET CL2 ET CL3) F1;
PC = POIN SU 'PROC' ({g(a / 2)} {g(a / 2)} 0.);
W3 = EXTR U1 'UZ' P3;
WC = EXTR U1 'UZ' PC;
RX = EXTR U1 'RX' P3;
RY = EXTR U1 'RY' P3;
"""
    gm = you / (2 * (1 + nu))
    k = 3 * force / (gm * th**3)  # w = k*x*y
    tol = 2 * th / a
    note = (f"; w=k*x*y, k=3P/(G*h^3) (Kirchhoff); rtol = 2h/a = {tol:g} "
            "for the free edge shear boundary layer")
    return ("COQ4 square plate twisted by one corner force.", body,
            [("UZ_CORNER", "W3"), ("UZ_CENTRE", "WC"), ("RX_CORNER", "RX"),
             ("RY_CORNER", "RY")], {
                "RESULT_UZ_CORNER": q(k * a * a, "m", "k*a^2" + note,
                                      1e-9, tol),
                "RESULT_UZ_CENTRE": q(k * a * a / 4, "m", "k*a^2/4" + note,
                                      1e-9, tol),
                "RESULT_RX_CORNER": q(k * a, "rad", "dw/dy=k*a" + note,
                                      1e-9, tol),
                "RESULT_RY_CORNER": q(-k * a, "rad", "-dw/dx=-k*a" + note,
                                      1e-9, tol),
            }, dict(a=a, h=th, E=you, nu=nu, P=force, n=n))


# ------------------------------------------------------------------ RELA

def inc4_rela_offset_ratio():
    lg, you1, a1, you2, a2 = 1.5, 200e9, 3e-4, 70e9, 5e-4
    force, off = 2.5e4, 1.2e-4
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P1 = 0. 0.;
P2 = {g(lg)} 0.;
P3 = 0. 0.4;
P4 = {g(lg)} 0.4;
LI1 = DROI 3 P1 P2;
LI2 = DROI 3 P3 P4;
MO1 = MODE LI1 'MECANIQUE' 'ELASTIQUE' 'BARR';
MO2 = MODE LI2 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you1)} 'NU' 0.3 'SECT' {g(a1)};
MA2 = MATE MO2 'YOUN' {g(you2)} 'NU' 0.3 'SECT' {g(a2)};
RI1 = (RIGI MO1 MA1) ET (RIGI MO2 MA2);
CL1 = BLOQ P1 'UX';
CL2 = BLOQ P3 'UX';
CL3 = BLOQ (LI1 ET LI2) 'UY';
* UX(P2) - 2 UX(P4) = offset
RL = RELA 1. 'UX' P2 - 2. 'UX' P4;
DR = DEPI RL {g(off)};
F1 = FORC 'FX' {g(force)} P2;
U1 = RESO (RI1 ET CL1 ET CL2 ET CL3 ET RL) (F1 ET DR);
UA = EXTR U1 'UX' P2;
UB = EXTR U1 'UX' P4;
GAP = UA - (2. * UB);
RE = REAC (CL1 ET CL2) U1;
RA = EXTR RE 'FX' P1;
RB = EXTR RE 'FX' P3;
"""
    k1, k2 = you1 * a1 / lg, you2 * a2 / lg
    u4 = (force - k1 * off) / (2 * k1 + k2 / 2)
    u2 = 2 * u4 + off
    return ("RELA with unequal coefficients and an imposed offset.", body,
            [("U_P2", "UA"), ("U_P4", "UB"), ("RELATION", "GAP"),
             ("REAC_1", "RA"), ("REAC_2", "RB")], {
                "RESULT_U_P2": exact(u2, "m", "2*u4+d"),
                "RESULT_U_P4": exact(u4, "m", "(F-k1*d)/(2*k1+k2/2)"),
                "RESULT_RELATION": exact(off, "m", "constraint residual"),
                "RESULT_REAC_1": exact(-k1 * u2, "N", "-k1*u2"),
                "RESULT_REAC_2": exact(-k2 * u4, "N", "-k2*u4"),
            }, dict(L=lg, E1=you1, A1=a1, E2=you2, A2=a2, F=force,
                    offset=off))


def inc4_rela_slider_45():
    lx, ly, you, ax, ay, force = 1.25, 0.8, 110e9, 2e-4, 3e-4, 1.8e4
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P0 = 0. 0.;
PX = {g(-lx)} 0.;
PY = 0. {g(-ly)};
LX = DROI 1 PX P0;
LY = DROI 1 PY P0;
MOX = MODE LX 'MECANIQUE' 'ELASTIQUE' 'BARR';
MOY = MODE LY 'MECANIQUE' 'ELASTIQUE' 'BARR';
MAX1 = MATE MOX 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(ax)};
MAY1 = MATE MOY 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(ay)};
RI1 = (RIGI MOX MAX1) ET (RIGI MOY MAY1);
CL1 = BLOQ PX 'UX' 'UY';
CL2 = BLOQ PY 'UX' 'UY';
* The joint slides on the line UX = UY
RL = RELA 1. 'UX' P0 - 1. 'UY' P0;
F1 = FORC 'FX' {g(force)} P0;
U1 = RESO (RI1 ET CL1 ET CL2 ET RL) F1;
UX = EXTR U1 'UX' P0;
UY = EXTR U1 'UY' P0;
RE = REAC (CL1 ET CL2) U1;
RX = EXTR RE 'FX' PX;
RY = EXTR RE 'FY' PY;
"""
    kx, ky = you * ax / lx, you * ay / ly
    u = force / (kx + ky)
    return ("RELA coupling two components of one node.", body,
            [("UX_P0", "UX"), ("UY_P0", "UY"), ("REAC_X", "RX"),
             ("REAC_Y", "RY")], {
                "RESULT_UX_P0": exact(u, "m", "F/(kx+ky)"),
                "RESULT_UY_P0": exact(u, "m", "F/(kx+ky), UY=UX"),
                "RESULT_REAC_X": exact(-kx * u, "N", "-kx*u"),
                "RESULT_REAC_Y": exact(-ky * u, "N", "-ky*u"),
            }, dict(Lx=lx, Ly=ly, E=you, Ax=ax, Ay=ay, F=force))


# ------------------------------------------------------------- BLOQ MAXI

def inc4_maxi_open_stop():
    lg, sec, you, force = 0.8, 2.5e-4, 190e9, 1.2e4
    k = you * sec / lg
    gap = 2 * force / k
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P1 = 0. 0.;
P2 = {g(lg)} 0.;
LI = DROI 3 P1 P2;
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY';
* Stop UX(P2) <= gap, never reached by either load
CM = BLOQ 'MAXI' 'UX' P2;
DG = DEPI CM {g(gap)};
KT = RI1 ET CL1 ET CL2 ET CM;
U1 = RESO KT ((FORC 'FX' {g(force)} P2) ET DG);
U2 = RESO KT ((FORC 'FX' {g(-force)} P2) ET DG);
UT = EXTR U1 'UX' P2;
UC = EXTR U2 'UX' P2;
RS = EXTR (REAC CM U1) 'FX' P2;
"""
    return ("Control: a unilateral stop that must stay open.", body,
            [("U_TOWARD", "UT"), ("U_AWAY", "UC"), ("REAC_STOP", "RS")], {
                "RESULT_U_TOWARD": exact(force / k, "m",
                                         "F*L/(EA), below the gap"),
                "RESULT_U_AWAY": exact(-force / k, "m", "-F*L/(EA)"),
                "RESULT_REAC_STOP": exact(0.0, "N", "inactive stop", force),
            }, dict(L=lg, A=sec, E=you, F=force, gap=gap))


def inc4_maxi_two_stops():
    a, sec, you, force = 0.5, 1.5e-4, 120e9, 3e4
    k = you * sec / a
    g2, g3 = 0.2 * force / k, 0.7 * force / k
    body = f"""
OPTI 'DIME' 2 'ELEM' 'SEG2' 'MODE' 'PLAN' 'CONT';
P1 = 0. 0.;
P2 = {g(a)} 0.;
P3 = {g(2 * a)} 0.;
LI = (DROI 1 P1 P2) ET (DROI 1 P2 P3);
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'BARR';
MA1 = MATE MO1 'YOUN' {g(you)} 'NU' 0.3 'SECT' {g(sec)};
RI1 = RIGI MO1 MA1;
CL1 = BLOQ P1 'UX';
CL2 = BLOQ LI 'UY';
C2 = BLOQ 'MAXI' 'UX' P2;
C3 = BLOQ 'MAXI' 'UX' P3;
D2 = DEPI C2 {g(g2)};
D3 = DEPI C3 {g(g3)};
F1 = FORC 'FX' {g(force)} P3;
U1 = RESO (RI1 ET CL1 ET CL2 ET C2 ET C3) (F1 ET D2 ET D3);
UA = EXTR U1 'UX' P2;
UB = EXTR U1 'UX' P3;
R1 = EXTR (REAC CL1 U1) 'FX' P1;
R2 = EXTR (REAC C2 U1) 'FX' P2;
R3 = EXTR (REAC C3 U1) 'FX' P3;
"""
    return ("Two unilateral stops with different gaps, both closed.", body,
            [("U_P2", "UA"), ("U_P3", "UB"), ("REAC_FIXED", "R1"),
             ("REAC_STOP2", "R2"), ("REAC_STOP3", "R3")], {
                "RESULT_U_P2": exact(g2, "m", "g2, active"),
                "RESULT_U_P3": exact(g3, "m", "g3, active"),
                "RESULT_REAC_FIXED": exact(-k * g2, "N", "-k*g2"),
                "RESULT_REAC_STOP2": exact(-k * (g3 - 2 * g2), "N",
                                           "-k*(g3-2*g2)"),
                "RESULT_REAC_STOP3": exact(-(force - k * (g3 - g2)), "N",
                                           "-(F-k*(g3-g2))"),
            }, dict(a=a, A=sec, E=you, F=force, g2=g2, g3=g3))


# ---------------------------------------------------------------- negative

NEGATIVE = {
    "inc4_neg_coq4_on_line": (
        "MODE COQ4 on a line mesh.",
        """OPTI 'DIME' 3 'ELEM' 'SEG2';
LI = DROI 2 (0. 0. 0.) (1. 0. 0.);
MO1 = MODE LI 'MECANIQUE' 'ELASTIQUE' 'COQ4';"""),
    "inc4_neg_timo_on_surface": (
        "MODE TIMO on a surface mesh.",
        """OPTI 'DIME' 3 'ELEM' 'QUA4';
P1 = 0. 0. 0.;
P2 = 1. 0. 0.;
LI = DROI 1 P1 P2;
SU = LI TRAN 1 (0. 1. 0.);
MO1 = MODE SU 'MECANIQUE' 'ELASTIQUE' 'TIMO';"""),
    "inc4_neg_axis_dime3": (
        "Axisymmetric mode asked in three dimensions.",
        "OPTI 'DIME' 3 'ELEM' 'CUB8' 'MODE' 'AXIS';"),
}

CASES = {
    "axisymmetric": [inc4_axis_solid_tension, inc4_axis_cylinder_external],
    "beams": [inc4_timo_three_point_xz, inc4_timo_moment_torsion],
    "materials": [inc4_ortho_off_axis, inc4_ortho_isotropic_limit,
                  inc4_ortho_plane_strain],
    "shells": [inc4_coq4_tilted_membrane, inc4_coq4_corner_twist],
    "relations": [inc4_rela_offset_ratio, inc4_rela_slider_45],
    "unilateral": [inc4_maxi_open_stop, inc4_maxi_two_stops],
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
            sha256=hashlib.sha256(src.encode("ascii")).hexdigest(), **extra))

    for domain, fns in CASES.items():
        for fn in fns:
            title, body, results, quantities, params = fn()
            for spec in quantities.values():
                spec["domain"] = domain
            add(fn.__name__, domain, program(title, body, results),
                parameters=params, quantities=quantities)
    for cid, (title, body) in NEGATIVE.items():
        add(cid, "negative", program("Negative case. " + title, body),
            parameters={}, expect_error=True, quantities={})
    manifest = {
        "schema": "gibiane-corpus/v1",
        "units": "SI: m, m2, m4, Pa, N, N*m, rad",
        "tolerance_rationale": (
            "Pass if |x - ref| <= max(atol, rtol*|ref|). Fixed before any "
            "engine ran the decks. Exact discrete solutions use rtol 1e-4 "
            "(MESS print rounding); zero references use atol = 1e-6 of the "
            "case's own scale. Discretised cases state their estimate in the "
            "formula field."),
        "oracle_validation": "BLOCKED: no case has run on real Cast3M.",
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
