"""Checks on the increment 4 holdout corpus. Stdlib only:
    python3 -B -m unittest tests/test_inc4_corpus.py
No Gibiane engine runs here. Each reference is recomputed by a second route
(small discrete model, energy, active set search), and plausible wrong models
must fall outside the tolerances, so a PASS means something.
"""
import hashlib
import itertools
import json
import math
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOLD = ROOT / "corpus/holdout_inc4"
GEN = ROOT / "scripts/gen_inc4_corpus.py"
MANIFEST = json.loads((HOLD / "manifest.json").read_text())
CASES = {c["id"]: c for c in MANIFEST["cases"]}


def params(case):
    return CASES["inc4_" + case]["parameters"]


def solve(a, b):
    """Gaussian elimination with partial pivoting, dense."""
    n = len(b)
    m = [row[:] + [v] for row, v in zip(a, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(i + 1, n):
            f = m[r][i] / m[i][i]
            if f:
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def axisymmetric_q4(p, nr, nz):
    """Own QUA4 solve of the pressurised ring, 2x2 Gauss, uz = 0 on z = 0.

    Returns (ur at ri, z=0), (ur at ro, z=0), (uz at ri, z=H). Banded
    Gaussian elimination without pivoting: the matrix is positive definite.
    """
    e, nu = p["E"], p["nu"]
    lam, mu = e * nu / ((1 + nu) * (1 - 2 * nu)), e / (2 * (1 + nu))
    d = [[lam + 2 * mu * (i == j) if i < 3 and j < 3 else mu * (i == j)
          for j in range(4)] for i in range(4)]  # rr, zz, tt, rz
    dr, dz = (p["ro"] - p["ri"]) / nr, p["H"] / nz

    def dof(i, j, c):  # numbered along z first, for a narrow band
        return 2 * (i * (nz + 1) + j) + c

    size = 2 * (nr + 1) * (nz + 1)
    band = 2 * (nz + 3)
    k = [dict() for _ in range(size)]
    f = [0.0] * size
    gauss = (-3**-0.5, 3**-0.5)
    corners = ((0, 0, -1, -1), (1, 0, 1, -1), (1, 1, 1, 1), (0, 1, -1, 1))
    for i in range(nr):
        local = [[0.0] * 8 for _ in range(8)]  # same for every j
        for x, y in itertools.product(gauss, gauss):
            r = p["ri"] + dr * (i + (1 + x) / 2)
            b = [[0.0] * 8 for _ in range(4)]
            for a, (_, _, sx, sy) in enumerate(corners):
                n_a = (1 + x * sx) * (1 + y * sy) / 4
                d_r = sx * (1 + y * sy) / (2 * dr)
                d_z = sy * (1 + x * sx) / (2 * dz)
                b[0][2 * a], b[1][2 * a + 1], b[2][2 * a] = d_r, d_z, n_a / r
                b[3][2 * a], b[3][2 * a + 1] = d_z, d_r
            db = [[sum(d[s][t] * b[t][c] for t in range(4)) for c in range(8)]
                  for s in range(4)]
            for row in range(8):
                for col in range(8):
                    local[row][col] += r * dr * dz / 4 * sum(
                        b[s][row] * db[s][col] for s in range(4))
        for j in range(nz):
            ids = [dof(i + di, j + dj, c)
                   for di, dj, _, _ in corners for c in (0, 1)]
            for row, m in enumerate(ids):
                for col, n in enumerate(ids):
                    k[m][n] = k[m].get(n, 0.0) + local[row][col]
    for j in range(nz):  # external pressure, per radian
        for end in (j, j + 1):
            f[dof(nr, end, 0)] -= p["p"] * p["ro"] * dz / 2
    for i in range(nr + 1):
        m = dof(i, 0, 1)
        for n in list(k[m]):
            k[n].pop(m, None)
        k[m], f[m] = {m: 1.0}, 0.0
    for m in range(size):
        for n in range(m + 1, min(size, m + band)):
            factor = k[n].get(m, 0.0) / k[m][m]
            if factor:
                for col, v in k[m].items():
                    if col > m:
                        k[n][col] = k[n].get(col, 0.0) - factor * v
                f[n] -= factor * f[m]
    u = [0.0] * size
    for m in range(size - 1, -1, -1):
        u[m] = (f[m] - sum(v * u[n] for n, v in k[m].items() if n > m)) / k[m][m]
    return u[dof(0, 0, 0)], u[dof(nr, 0, 0)], u[dof(0, nz, 1)]


def shape(deck):
    """Deck reduced to its instructions, for duplicate detection."""
    text = re.sub(r"(?m)^\*.*$|^MESS.*$|^OPTI 'ECHO' 0;$", "", deck)
    return " ".join(text.upper().split())


class Base(unittest.TestCase):
    def spec(self, case, label):
        return CASES["inc4_" + case]["quantities"]["RESULT_" + label]

    def within(self, case, label, x):
        s = self.spec(case, label)
        return abs(x - s["value"]) <= max(s["atol"],
                                          s["rtol"] * abs(s["value"]))

    def check(self, case, label, x):
        self.assertTrue(self.within(case, label, x),
                        (case, label, x, self.spec(case, label)["value"]))

    def refuse(self, case, label, wrong):
        self.assertFalse(self.within(case, label, wrong),
                         (case, label, wrong, "wrong model would pass"))


class Files(Base):
    def test_generator_is_deterministic_and_matches_the_tree(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, "-B", str(GEN), "--out", d],
                           check=True, capture_output=True)
            out = {p.relative_to(d): p.read_bytes()
                   for p in pathlib.Path(d).rglob("*") if p.is_file()}
        tree = {p.relative_to(ROOT): p.read_bytes()
                for p in HOLD.rglob("*")
                if p.is_file() and p.name != "README.md"}
        self.assertEqual(out, tree)

    def test_harness_loads_the_manifest_and_hashes_match(self):
        sys.path.insert(0, str(ROOT / "harness"))
        self.addCleanup(sys.path.pop, 0)
        import run_suite
        cases, info = run_suite.load_manifest(HOLD / "manifest.json")
        self.assertEqual(info["cases"], 16)
        for c in cases:
            raw = c["source"].read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), c["sha256"])
            self.assertLessEqual(max(map(len, raw.splitlines())), 72, c["id"])
            printed = re.findall(r"MESS '(RESULT_\w+)'", raw.decode("ascii"))
            self.assertEqual(printed, list(c["quantities"]), c["id"])
            self.assertEqual(bool(c.get("expect_error")), not c["quantities"])
            for s in c["quantities"].values():
                self.assertTrue(math.isfinite(s["value"]) and s["formula"])
                self.assertGreater(max(s["atol"], s["rtol"] * abs(s["value"])),
                                   0.0)

    def test_no_case_duplicates_an_existing_one(self):
        others = [p for d in ("corpus", "cases")
                  for p in (ROOT / d).rglob("*.dgibi")
                  if HOLD not in p.parents]
        self.assertGreater(len(others), 40)
        seen = {shape(p.read_text(errors="replace")) for p in others}
        mine = [shape((ROOT / c["file"]).read_text()) for c in CASES.values()]
        self.assertEqual(len(set(mine)), len(mine))
        self.assertFalse(set(mine) & seen)
        ids, sets = set(), []
        for path in (ROOT / "corpus").rglob("manifest.json"):
            if path.parent == HOLD or "third_party" in path.parts:
                continue
            for c in json.loads(path.read_text())["cases"]:
                ids.add(c["id"])
                sets.append(c.get("parameters"))
        self.assertFalse(ids & set(CASES))
        for c in CASES.values():
            if c["parameters"]:
                self.assertNotIn(c["parameters"], sets, c["id"])


class Axisymmetric(Base):
    def test_solid_cylinder_hooke_and_axial_balance(self):
        c, p = "axis_solid_tension", params("axis_solid_tension")
        e, nu = p["E"], p["nu"]
        lam, mu = e * nu / ((1 + nu) * (1 - 2 * nu)), e / (2 * (1 + nu))
        # Unknown strains (err = ett, ezz) under szz = sigma, srr = 0.
        err, ezz = solve([[2 * lam + 2 * mu, lam],
                          [2 * lam, lam + 2 * mu]], [0.0, p["sigma"]])
        self.check(c, "UR_OUTER", err * p["R"])
        self.check(c, "UZ_TOP", ezz * p["H"])
        n, total = 2000, 0.0
        for i in range(n):
            total += p["sigma"] * 2 * math.pi * (i + 0.5) * (p["R"] / n)**2
        self.check(c, "REAC_Z", -total)
        self.refuse(c, "UR_OUTER", 0.0)
        self.refuse(c, "REAC_Z", -p["sigma"] * p["R"])  # per radian, planar
        self.refuse(c, "REAC_Z", -total / (2 * math.pi))

    def test_external_pressure_discretisation_error(self):
        c, p = "axis_cylinder_external", params("axis_cylinder_external")
        src = (ROOT / CASES["inc4_" + c]["file"]).read_text()
        nr = int(re.search(r"BAS = DROI (\d+) P1 P2;", src).group(1))
        nz = int(re.search(r"DRT = DROI (\d+) P2 P3;", src).group(1))
        labels = ("UR_INNER", "UR_OUTER", "UZ_TOP")
        for label, x in zip(labels, axisymmetric_q4(p, nr, nz)):
            s = self.spec(c, label)
            self.assertEqual(s["rtol"], 2.5e-3)
            self.assertLess(abs(x / s["value"] - 1), s["rtol"] / 2, label)
        # The first version of the deck, 40x2, did not meet its tolerance.
        self.refuse(c, "UZ_TOP", axisymmetric_q4(p, 40, 2)[2])

    def test_external_pressure_wrong_models_fail(self):
        c, p = "axis_cylinder_external", params("axis_cylinder_external")
        e, nu = p["E"], p["nu"]
        a = -p["p"] * p["ro"]**2 / (p["ro"]**2 - p["ri"]**2)
        b = a * p["ri"]**2
        # Plane strain ends instead of free ends, then the wrong sign.
        self.refuse(c, "UR_OUTER", (1 + nu) / e * (
            (1 - 2 * nu) * a * p["ro"] + b / p["ro"]))
        self.refuse(c, "UR_OUTER", -self.spec(c, "UR_OUTER")["value"])


class Beams(Base):
    def test_three_point_beam_against_reduced_integration(self):
        c, p = "timo_three_point_xz", params("timo_three_point_xz")
        half = p["n_half"]
        n, le = 2 * half, p["L"] / (2 * half)
        ei = p["E"] * p["Iy"]
        ga = p["E"] / (2 * (1 + p["nu"])) * p["SECZ"]
        # Unknowns (w, t) with t = dw/dx in shear free bending; RY = -t.
        k = [[0.0] * (2 * n + 2) for _ in range(2 * n + 2)]
        shear = [-1 / le, -0.5, 1 / le, -0.5]
        bend = [0.0, -1 / le, 0.0, 1 / le]
        for el in range(n):
            for a in range(4):
                for z in range(4):
                    k[2 * el + a][2 * el + z] += le * (
                        ga * shear[a] * shear[z] + ei * bend[a] * bend[z])
        free = [i for i in range(2 * n + 2) if i not in (0, 2 * n)]
        f = [p["F"] if i == n else 0.0 for i in free]
        x = solve([[k[i][j] for j in free] for i in free], f)
        u = dict(zip(free, x))
        self.check(c, "UZ_MID", u[n])
        self.check(c, "RY_LEFT", -u[1])
        self.check(c, "RY_RIGHT", -u[2 * n + 1])
        self.check(c, "REAC_LEFT", sum(k[0][j] * u[j] for j in free))
        euler = p["F"] * p["L"]**3 / (48 * ei)
        self.refuse(c, "UZ_MID", euler)
        self.refuse(c, "UZ_MID", euler + p["F"] * p["L"] / (
            4 * ga * p["SECY"] / p["SECZ"]))

    def test_moment_and_torque_by_castigliano(self):
        c, p = "timo_moment_torsion", params("timo_moment_torsion")
        n, total = 400, [0.0, 0.0]
        for i in range(n):
            arm = p["L"] - (i + 0.5) * p["L"] / n
            ds = p["L"] / n / (p["E"] * p["Iy"])
            total[0] += p["M"] * arm * ds  # unit force at the tip
            total[1] += p["M"] * ds        # unit moment at the tip
        self.check(c, "UZ_TIP", total[0])
        self.check(c, "RX_TIP", total[1])
        gm = p["E"] / (2 * (1 + p["nu"]))
        self.check(c, "RY_TWIST", p["T"] / (gm * p["J"] / p["L"]))
        self.refuse(c, "RY_TWIST", p["T"] * p["L"] / (p["E"] * p["J"]))


def compliance(p):
    """3x3 normal compliance plus G12, in material axes."""
    e1, e2, e3 = p["E1"], p["E2"], p["E3"]
    s12, s13, s23 = -p["nu12"] / e1, -p["nu13"] / e1, -p["nu23"] / e2
    return [[1 / e1, s12, s13], [s12, 1 / e2, s23], [s13, s23, 1 / e3]]


class Materials(Base):
    def off_axis(self, case, angle=None):
        """Strains from the textbook off axis compliance S11', S12', S16'."""
        p = params(case)
        t = math.radians(p["angle"] if angle is None else angle)
        c, s = math.cos(t), math.sin(t)
        a11, a22 = 1 / p["E1"], 1 / p["E2"]
        a12, a66 = -p["nu12"] / p["E1"], 1 / p["G12"]
        s11 = a11 * c**4 + (2 * a12 + a66) * c * c * s * s + a22 * s**4
        s12 = (a11 + a22 - a66) * c * c * s * s + a12 * (c**4 + s**4)
        s16 = ((2 * a11 - 2 * a12 - a66) * s * c**3
               - (2 * a22 - 2 * a12 - a66) * c * s**3)
        ex, ey, gam = (p["sigma"] * v for v in (s11, s12, s16))
        return {"UX_P3": ex * p["L"] + gam * p["H"], "UY_P3": ey * p["H"],
                "UX_P4": gam * p["H"]}

    def test_off_axis_strains(self):
        for case in ("ortho_off_axis", "ortho_isotropic_limit"):
            for label, x in self.off_axis(case).items():
                self.check(case, label, x)
        for wrong in (0.0, 90.0, -30.0):
            got = self.off_axis("ortho_off_axis", wrong)
            self.refuse("ortho_off_axis", "UX_P4", got["UX_P4"])

    def test_isotropic_limit_ignores_the_angle(self):
        case = "ortho_isotropic_limit"
        p = params(case)
        for angle in (0.0, 71.0):
            for label, x in self.off_axis(case, angle).items():
                self.check(case, label, x)
        self.check(case, "UY_P3", -p["nu12"] * p["sigma"] / p["E1"] * p["H"])

    def test_plane_strain_by_solving_for_the_out_of_plane_stress(self):
        c, p = "ortho_plane_strain", params("ortho_plane_strain")
        s = compliance(p)
        # Load on axis 2: s1 = 0, s2 = sigma, s3 such that e3 = 0.
        s3 = -s[2][1] * p["sigma"] / s[2][2]
        e1, e2 = (s[i][1] * p["sigma"] + s[i][2] * s3 for i in (0, 1))
        self.check(c, "UX_P3", e2 * p["L"])
        self.check(c, "UY_P3", e1 * p["H"])
        self.refuse(c, "UX_P3", s[1][1] * p["sigma"] * p["L"])  # plane stress
        self.refuse(c, "UX_P3", p["sigma"] / p["E1"] * p["L"])  # axis ignored


class Shells(Base):
    def test_tilted_membrane_in_local_axes(self):
        c, p = "coq4_tilted_membrane", params("coq4_tilted_membrane")
        t = math.radians(p["angle"])
        force = p["sigma"] * p["b"] * p["h"]
        stretch = force / (p["E"] * p["b"] * p["h"] / p["L"])
        self.check(c, "UX_P3", stretch * math.cos(t))
        self.check(c, "UZ_P3", stretch * math.sin(t))
        self.check(c, "UY_P3", -p["nu"] * stretch / p["L"] * p["b"])
        src = (ROOT / CASES["inc4_" + c]["file"]).read_text()
        for comp, part in (("FX", math.cos(t)), ("FZ", math.sin(t))):
            values = re.findall(rf"FORC '{comp}' (\S+) PL", src)
            self.assertAlmostEqual(sum(map(float, values)), force * part,
                                   delta=1e-4)

    def test_twist_minimises_the_plate_energy(self):
        c, p = "coq4_corner_twist", params("coq4_corner_twist")
        d = p["E"] * p["h"]**3 / (12 * (1 - p["nu"]**2))
        # w = k*x*y: U = D*(1-nu)*k^2*a^2, potential of the load = P*k*a^2.
        k = p["P"] * p["a"]**2 / (2 * d * (1 - p["nu"]) * p["a"]**2)
        self.check(c, "UZ_CORNER", k * p["a"]**2)
        self.check(c, "UZ_CENTRE", k * p["a"]**2 / 4)
        self.check(c, "RX_CORNER", k * p["a"])
        self.check(c, "RY_CORNER", -k * p["a"])
        self.refuse(c, "UZ_CORNER", k * p["a"]**2 * (1 - p["nu"]))
        self.refuse(c, "UZ_CORNER", k * p["a"]**2 / 2)


class Constraints(Base):
    def test_offset_relation_as_a_saddle_point_system(self):
        c, p = "rela_offset_ratio", params("rela_offset_ratio")
        k1, k2 = (p[e] * p[a] / p["L"] for e, a in (("E1", "A1"), ("E2", "A2")))
        u2, u4, _ = solve([[k1, 0, 1], [0, k2, -2], [1, -2, 0]],
                          [p["F"], 0, p["offset"]])
        for label, x in (("U_P2", u2), ("U_P4", u4), ("RELATION", u2 - 2 * u4),
                         ("REAC_1", -k1 * u2), ("REAC_2", -k2 * u4)):
            self.check(c, label, x)
        homogeneous = 2 * p["F"] / (2 * k1 + k2 / 2)
        self.refuse(c, "U_P2", homogeneous)      # offset dropped
        self.refuse(c, "U_P2", p["F"] / k1)      # relation ignored

    def test_slider_by_projection_on_the_allowed_line(self):
        c, p = "rela_slider_45", params("rela_slider_45")
        kx = p["E"] * p["Ax"] / p["Lx"]
        ky = p["E"] * p["Ay"] / p["Ly"]
        d = 1 / math.sqrt(2)
        u = p["F"] * d / (kx * d * d + ky * d * d) * d
        self.check(c, "UX_P0", u)
        self.check(c, "UY_P0", u)
        self.check(c, "REAC_X", -kx * u)
        self.check(c, "REAC_Y", -ky * u)
        self.refuse(c, "UX_P0", p["F"] / kx)


def contact(k, f, gaps):
    """min 1/2 u.K.u - f.u with u[i] <= gaps[i], by trying every active set."""
    n, found = len(f), []
    for size in range(n + 1):
        for active in itertools.combinations(range(n), size):
            free = [i for i in range(n) if i not in active]
            u = [gaps[i] if i in active else 0.0 for i in range(n)]
            rhs = [f[i] - sum(k[i][j] * u[j] for j in active) for i in free]
            for i, x in zip(free, solve([[k[i][j] for j in free]
                                         for i in free], rhs)):
                u[i] = x
            r = [sum(k[i][j] * u[j] for j in range(n)) - f[i]
                 for i in range(n)]
            if (all(u[i] <= gaps[i] * (1 + 1e-12) for i in range(n))
                    and all(r[i] <= 1e-9 for i in active)):
                found.append((u, [r[i] if i in active else 0.0
                                  for i in range(n)]))
    assert len(found) == 1, found
    return found[0]


class Unilateral(Base):
    def test_open_stop(self):
        c, p = "maxi_open_stop", params("maxi_open_stop")
        k = p["E"] * p["A"] / p["L"]
        u, r = contact([[k]], [p["F"]], [p["gap"]])
        self.check(c, "U_TOWARD", u[0])
        self.check(c, "REAC_STOP", r[0])
        self.check(c, "U_AWAY", contact([[k]], [-p["F"]], [p["gap"]])[0][0])
        self.refuse(c, "U_TOWARD", p["gap"])        # read as equality
        self.refuse(c, "U_AWAY", -p["gap"])
        self.refuse(c, "REAC_STOP", p["F"])

    def test_two_stops(self):
        c, p = "maxi_two_stops", params("maxi_two_stops")
        k = p["E"] * p["A"] / p["a"]
        u, r = contact([[2 * k, -k], [-k, k]], [0.0, p["F"]],
                       [p["g2"], p["g3"]])
        for label, x in (("U_P2", u[0]), ("U_P3", u[1]), ("REAC_STOP2", r[0]),
                         ("REAC_STOP3", r[1]), ("REAC_FIXED", -k * u[0])):
            self.check(c, label, x)
        self.assertAlmostEqual((-k * u[0] + r[0] + r[1]) / p["F"], -1.0)
        self.refuse(c, "U_P2", p["F"] / k)          # stops ignored


if __name__ == "__main__":
    unittest.main()
