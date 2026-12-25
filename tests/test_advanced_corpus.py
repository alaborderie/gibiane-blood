"""Checks on the advanced corpus. Stdlib only:
    python3 -m unittest discover -s tests
No Gibiane engine runs here: these prove the files and references are
consistent, not that Cast3M accepts the syntax. Each reference is recomputed
by a second route (small discrete model, series or equilibrium).
"""
import hashlib
import json
import math
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ADV = ROOT / "corpus/advanced"
GEN = ROOT / "scripts/gen_advanced_corpus.py"
MANIFEST = json.loads((ADV / "manifest.json").read_text())
CASES = {c["id"]: c for c in MANIFEST["cases"]}


def params(case):
    return CASES[case]["parameters"]


def text(case):
    return (ROOT / CASES[case]["file"]).read_text()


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


class Base(unittest.TestCase):
    def check(self, case, label, x):
        s = CASES[case]["quantities"]["RESULT_" + label]
        tol = max(s["atol"], s["rtol"] * abs(s["value"]))
        self.assertLessEqual(abs(x - s["value"]), tol,
                             (case, label, x, s["value"]))


class Files(Base):
    def test_generator_is_deterministic_and_matches_the_tree(self):
        with tempfile.TemporaryDirectory() as a, \
                tempfile.TemporaryDirectory() as b:
            for d in (a, b):
                subprocess.run([sys.executable, "-B", str(GEN), "--out", d],
                               check=True, capture_output=True)
            tree = {p.relative_to(ROOT): p.read_bytes()
                    for p in ADV.rglob("*") if p.is_file()}
            for d in (a, b):
                out = {p.relative_to(d): p.read_bytes()
                       for p in pathlib.Path(d).rglob("*") if p.is_file()}
                self.assertEqual(out, tree)

    def test_counts_ids_hashes_and_lines(self):
        cases = MANIFEST["cases"]
        self.assertEqual(MANIFEST["schema"], "gibiane-corpus/v1")
        self.assertEqual([c["kind"] for c in cases].count("analytical"), 12)
        self.assertEqual([c["kind"] for c in cases].count("negative"), 2)
        others = [c["id"] for m in ("corpus/manifest.json",
                                    "corpus/extended/manifest.json")
                  for c in json.loads((ROOT / m).read_text())["cases"]]
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & set(others))
        for c in cases:
            raw = (ROOT / c["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), c["sha256"])
            self.assertLessEqual(max(map(len, raw.splitlines())), 72, c["id"])
            raw.decode("ascii")

    def test_every_quantity_is_complete_and_printed_once(self):
        for c in MANIFEST["cases"]:
            src = text(c["id"])
            printed = re.findall(r"MESS\w* '(RESULT_\w+)'", src)
            self.assertEqual(printed, list(c["quantities"]), c["id"])
            self.assertTrue(src.endswith("FIN;\n"))
            for s in c["quantities"].values():
                self.assertTrue(math.isfinite(s["value"]))
                self.assertTrue(s["unit"] and s["formula"])
            if c["kind"] == "negative":
                self.assertTrue(c["expect_error"])


class Decks(Base):
    def test_modal_deck_asks_vibr_for_a_table(self):
        src = text("modal_simply_supported_beam")
        self.assertRegex(src, r"VIBR [^;]*'TBAS';")
        self.assertLess(src.index("'TBAS'"), src.index("'MODES'"))

    def test_lame_reports_the_inner_radial_stress(self):
        c = "lame_cylinder_axis"
        self.assertIn("EXTR SC 'SMRR' P1;", text(c))
        self.assertIn("MESS 'RESULT_SR_A' SRR;", text(c))
        q = CASES[c]["quantities"]["RESULT_SR_A"]
        self.assertEqual(q["value"], -params(c)["p"])

    def test_qua8_stress_formula_is_measured_from_mid_height(self):
        q = CASES["quad_qua8_pure_bending"]["quantities"]
        self.assertTrue(q["RESULT_SMXX_TOP"]["formula"].startswith(
            "M*(y-H/2)/I at y=H;"))


class Mathematics(Base):
    def test_lame_against_radial_finite_elements(self):
        c = "lame_cylinder_axis"
        p = params(c)
        e, nu, n = p["E"], p["nu"], p["nr"]
        lam = e * nu / ((1 + nu) * (1 - 2 * nu))
        mu = e / (2 * (1 + nu))
        d = [[lam + 2 * mu, lam], [lam, lam + 2 * mu]]
        h = (p["ro"] - p["ri"]) / n

        def bmat(i, xi):
            r = p["ri"] + h * (i + (1 + xi) / 2)
            na, nb = (1 - xi) / 2, (1 + xi) / 2
            return r, [[-1 / h, 1 / h], [na / r, nb / r]]

        k = [[0.0] * (n + 1) for _ in range(n + 1)]
        for i in range(n):
            for xi in (-3**-0.5, 3**-0.5):
                r, b = bmat(i, xi)
                for a in range(2):
                    for z in range(2):
                        k[i + a][i + z] += r * h / 2 * sum(
                            b[s][a] * d[s][t] * b[t][z]
                            for s in range(2) for t in range(2))
        f = [0.0] * (n + 1)
        f[0] = p["p"] * p["ri"]
        u = solve(k, f)
        self.check(c, "UR_INNER", u[0])
        self.check(c, "UR_OUTER", u[n])
        stress = []  # (radial, hoop) at the two Gauss radii of element 0
        for xi in (-3**-0.5, 3**-0.5):
            _, b = bmat(0, xi)
            eps = [b[s][0] * u[0] + b[s][1] * u[1] for s in range(2)]
            stress.append([d[s][0] * eps[0] + d[s][1] * eps[1]
                           for s in range(2)])
        for s, label in enumerate(("SR_A", "SMTT_INNER")):
            lo, hi = stress[0][s], stress[1][s]
            inner = (lo + hi) / 2 - (hi - lo) * 3**0.5 / 2
            self.check(c, label, inner)

    def test_timoshenko_against_reduced_integration_elements(self):
        c = "timoshenko_cantilever"
        p = params(c)
        n, le = p["n"], p["L"] / p["n"]
        ei = p["E"] * p["I"]
        ga = p["E"] / (2 * (1 + p["nu"])) * p["As"]
        k = [[0.0] * (2 * n + 2) for _ in range(2 * n + 2)]
        shear = [-1 / le, -0.5, 1 / le, -0.5]
        bend = [0.0, -1 / le, 0.0, 1 / le]
        for e in range(n):
            for a in range(4):
                for z in range(4):
                    k[2 * e + a][2 * e + z] += le * (
                        ga * shear[a] * shear[z] + ei * bend[a] * bend[z])
        red = [row[2:] for row in k[2:]]
        f = [0.0] * (2 * n)
        f[-2] = p["F"]
        u = solve(red, f)
        self.check(c, "UY_TIP", u[-2])
        self.check(c, "RZ_TIP", u[-1])

    def test_truss_stiffness(self):
        c = "truss_2d_two_bar"
        p = params(c)
        half = p["L"] / 2
        length = half * math.sqrt(2)
        dirs = [(half, -half), (-half, -half)]  # support to apex
        ea = p["E"] * p["A"]
        k = [[sum(ea / length**3 * d[i] * d[j] for d in dirs)
              for j in range(2)] for i in range(2)]
        u = solve(k, [0.0, -p["P"]])
        self.check(c, "UY_APEX", u[1])
        forces = [ea / length**2 * (d[0] * u[0] + d[1] * u[1]) for d in dirs]
        self.check(c, "N_MAX", max(forces))
        self.check(c, "N_MIN", min(forces))

    def test_quadratic_edge_loads_match_the_traction_resultants(self):
        for c, moment in (("quad_qua8_pure_bending", True),
                          ("quad_tri6_traction", False)):
            p = params(c)
            found = re.findall(
                r"POIN DRT 'PROC' \((\S+) (\S+)\);\n"
                r"FT = (?:FT ET )?\(FORC 'FX' (\S+) PL\);", text(c))
            total = sum(float(f) for _, _, f in found)
            if moment:
                m = sum(float(f) * (float(y) - p["H"] / 2) for _, y, f in found)
                self.assertAlmostEqual(total, 0.0, delta=1e-3)
                self.assertAlmostEqual(m, p["sigma"] * p["H"]**2 / 6, delta=1e-3)
                kappa = m / (p["E"] * p["H"]**3 / 12)
                self.check(c, "UY_TIP", -kappa * p["L"]**2 / 2)
                self.check(c, "UX_TOP", kappa * p["H"] / 2 * p["L"])
                self.check(c, "SMXX_TOP", p["E"] * kappa * p["H"] / 2)
            else:
                self.assertAlmostEqual(total, p["sigma"] * p["H"], delta=1e-3)
                sxx = total / p["H"]
                self.check(c, "UX_END", sxx / p["E"] * p["L"])
                self.check(c, "UY_TOP", -p["nu"] * sxx / p["E"] * p["H"])

    def test_orthotropic_stiffness_inverts_to_the_references(self):
        c = "orthotropic_2d_traction"
        p = params(c)
        nu21 = p["nu12"] * p["E2"] / p["E1"]
        den = 1 - p["nu12"] * nu21
        d = [[p["E1"] / den, p["nu12"] * p["E2"] / den],
             [nu21 * p["E1"] / den, p["E2"] / den]]
        self.assertAlmostEqual(d[0][1] / d[1][0], 1.0, places=12)
        for axis, stress in ((1, [p["sigma"], 0.0]), (2, [0.0, p["sigma"]])):
            eps = solve(d, stress)
            self.check(c, f"AXIS{axis}_UX", eps[0] * p["L"])
            self.check(c, f"AXIS{axis}_UY", eps[1] * p["H"])

    def test_plate_edge_moment_and_energy(self):
        c = "plate_coq4_pure_bending"
        p = params(c)
        total = sum(map(float, re.findall(r"MOME 'MY' (\S+) PL", text(c))))
        self.assertAlmostEqual(total, p["M"] * p["b"])
        q = CASES[c]["quantities"]
        kappa = q["RESULT_RY_TIP"]["value"] / p["L"]
        d = p["E"] * p["h"]**3 / 12 / (1 - p["nu"]**2)
        energy = 0.5 * d * kappa**2 * p["L"] * p["b"]
        work = 0.5 * total * q["RESULT_RY_TIP"]["value"]
        self.assertAlmostEqual(energy / work, 1.0, places=12)
        self.check(c, "UZ_TIP", -kappa * p["L"]**2 / 2)

    def test_tied_bars_as_a_saddle_point_system(self):
        c = "rela_tied_bars"
        p = params(c)
        k1 = p["E1"] * p["A1"] / p["L"]
        k2 = p["E2"] * p["A2"] / p["L"]
        u2, u4, lam = solve([[k1, 0, 1], [0, k2, -1], [1, -1, 0]],
                            [p["F"], 0, 0])
        self.check(c, "U_P2", u2)
        self.check(c, "U_P4", u4)
        self.check(c, "REAC_1", -k1 * u2)
        self.check(c, "REAC_2", -k2 * u4)
        self.assertGreater(lam, 0)

    def test_contact_complementarity(self):
        c = "unilateral_contact_gap"
        p = params(c)
        k = p["E"] * p["A"] / p["L"]
        self.assertGreater(p["F"], k * p["gap"])
        u = min(p["F"] / k, p["gap"])
        self.check(c, "U_END", u)
        self.check(c, "REAC_STOP", k * u - p["F"])
        self.check(c, "REAC_LEFT", -k * u)

    def test_lumped_cooling_within_biot_and_time_step_error(self):
        c = "thermal_transient_lumped"
        p = params(c)
        bi = p["h"] * p["L"] / p["k"]
        self.assertLess(bi, 0.01)
        lo, hi = 0.0, 1.0  # first root of x*tan(x) = Bi
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if mid * math.tan(mid) < bi else (lo, mid)
        x = lo
        fo = p["k"] * p["t"] / (p["rho"] * p["c"] * p["L"]**2)
        amp = 4 * math.sin(x) / (2 * x + math.sin(2 * x))
        for label, pos in (("T_BACK", 0.0), ("T_SURF", 1.0)):
            series = amp * math.cos(x * pos) * math.exp(-x * x * fo)
            euler = amp * math.cos(x * pos) / (
                1 + x * x * fo / p["steps"])**p["steps"]
            for ratio in (series, euler):
                self.check(c, label, p["Te"] + (p["T0"] - p["Te"]) * ratio)

    def test_modal_beam_rayleigh_quotient(self):
        c = "modal_simply_supported_beam"
        p = params(c)
        n, h = p["n"], p["L"] / p["n"]
        ei, m, j = p["E"] * p["I"], p["rho"] * p["A"], p["rho"] * p["I"]
        ke = [[12, 6 * h, -12, 6 * h], [6 * h, 4 * h * h, -6 * h, 2 * h * h],
              [-12, -6 * h, 12, -6 * h], [6 * h, 2 * h * h, -6 * h, 4 * h * h]]
        me = [[156, 22 * h, 54, -13 * h], [22 * h, 4 * h * h, 13 * h, -3 * h * h],
              [54, 13 * h, 156, -22 * h],
              [-13 * h, -3 * h * h, -22 * h, 4 * h * h]]
        re_ = [[36, 3 * h, -36, 3 * h], [3 * h, 4 * h * h, -3 * h, -h * h],
               [-36, -3 * h, 36, -3 * h], [3 * h, -h * h, -3 * h, 4 * h * h]]
        for mode, label in ((1, "FREQ_1"), (2, "FREQ_2")):
            w = mode * math.pi / p["L"]
            num = den = rot = 0.0
            for e in range(n):
                v = [f(w * x) for x in (e * h, (e + 1) * h)
                     for f in (math.sin, lambda t: w * math.cos(t))]
                for a in range(4):
                    for b in range(4):
                        num += ei / h**3 * ke[a][b] * v[a] * v[b]
                        den += m * h / 420 * me[a][b] * v[a] * v[b]
                        rot += j / (30 * h) * re_[a][b] * v[a] * v[b]
            for mass in (den, den + rot):
                self.check(c, label, math.sqrt(num / mass) / (2 * math.pi))

    def test_listmots_semantics(self):
        c = "lang_listmots_ops"
        words = ["UX", "UY", "UZ"]
        ins = words[:1] + ["RX"] + words[1:]
        rem = ins[1:]
        a, b = (3.0, 4.0), (1.0, 2.0)
        for label, x in (
                ("DIME_INSE", len(ins)), ("DIME_ENLE", len(rem)),
                ("EXTR_INSE", int(ins[1] == "RX")),
                ("EXTR_ENLE", int(rem[1] == "UY")), ("NOMC_FY", a[1]),
                ("COLI_UX", 2 * a[0] + 3 * b[0]),
                ("COLI_UY", 2 * a[1] + 3 * b[1]),
                ("PSCA_FIELD", a[0]**2 + a[1]**2),
                ("PSCA_VEC", a[0] * b[0] + a[1] * b[1]),
                ("NORM_VEC", math.hypot(*a)), ("TYPE_OK", 1),
                ("OUBL_EXIS", 0)):
            self.check(c, label, x)


if __name__ == "__main__":
    unittest.main()
