"""Checks on the extended corpus. Stdlib only:
    python3 -m unittest discover -s tests
No Gibiane engine runs here: these prove the files and references are
consistent, not that Cast3M accepts the syntax.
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
EXT = ROOT / "corpus/extended"
GEN = ROOT / "scripts/gen_extended_corpus.py"
sys.path.insert(0, str(GEN.parent))
sys.dont_write_bytecode = True
import gen_extended_corpus as gen  # noqa: E402

MANIFEST = json.loads((EXT / "manifest.json").read_text())
CASES = {c["id"]: c for c in MANIFEST["cases"]}


def value(case, label):
    return CASES[case]["quantities"]["RESULT_" + label]["value"]


def within(case, label, x):
    s = CASES[case]["quantities"]["RESULT_" + label]
    return abs(x - s["value"]) <= max(s["atol"], s["rtol"] * abs(s["value"]))


def statements(case):
    text = (ROOT / CASES[case]["file"]).read_text()
    code = "\n".join(x for x in text.splitlines() if not x.startswith("*"))
    return [s.split() for s in code.split(";") if s.strip()]


def solve(a, b):
    """Gaussian elimination on sparse rows {col: val}; SPD, no pivoting."""
    n = len(b)
    a = [dict(r) for r in a]
    b = b[:]
    for i in range(n):
        piv = a[i][i]
        upper = [(j, v) for j, v in a[i].items() if j > i]
        for k, _ in upper:  # symmetric pattern
            f = a[k].get(i, 0.0) / piv
            if f:
                for j, v in upper:
                    a[k][j] = a[k].get(j, 0.0) - f * v
                b[k] -= f * b[i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = sum(v * x[j] for j, v in a[i].items() if j > i)
        x[i] = (b[i] - s) / a[i][i]
    return x


class Files(unittest.TestCase):
    def test_generator_is_deterministic_and_matches_the_tree(self):
        with tempfile.TemporaryDirectory() as d:
            for _ in range(2):
                subprocess.run([sys.executable, "-B", str(GEN), "--out", d],
                               check=True, capture_output=True)
            new = pathlib.Path(d) / "corpus/extended"
            names = {p.relative_to(new) for p in new.rglob("*") if p.is_file()}
            self.assertEqual(names, {p.relative_to(EXT)
                                     for p in EXT.rglob("*") if p.is_file()})
            for n in names:
                self.assertEqual((new / n).read_bytes(),
                                 (EXT / n).read_bytes(), str(n))

    def test_required_cases(self):
        self.assertEqual(MANIFEST["schema"], "gibiane-corpus/v1")
        self.assertEqual(len(CASES), len(MANIFEST["cases"]))
        self.assertGreaterEqual(len(CASES), 18)
        self.assertEqual({c["domain"] for c in CASES.values()},
                         set(gen.CASES) | {"negative"})
        self.assertEqual(
            sum(c["kind"] == "negative" for c in CASES.values()), 3)

    def test_each_case_file(self):
        for cid, case in CASES.items():
            with self.subTest(cid):
                data = (ROOT / case["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(),
                                 case["sha256"])
                text = data.decode("ascii")
                self.assertTrue(text.startswith("* "))
                self.assertTrue(text.endswith("\nFIN;\n"))
                self.assertIn("'ECHO' 0;", text)
                self.assertLessEqual(max(map(len, text.splitlines())), 72)
                code = "".join(x for x in text.splitlines()
                               if not x.startswith("*"))
                self.assertEqual(code.count("("), code.count(")"))
                self.assertEqual(code.count("'") % 2, 0)
                if case.get("expect_error"):
                    self.assertEqual(case["quantities"], {})
                    continue
                printed = re.findall(r"^MESS(?:AGE)? '(RESULT_\w+)' \w+;$",
                                     text, re.M)
                self.assertEqual(printed, list(case["quantities"]))
                for s in case["quantities"].values():
                    self.assertEqual(
                        set(s), {"value", "unit", "atol", "rtol", "formula",
                                 "domain"})
                    self.assertTrue(math.isfinite(s["value"]))

    def test_blocks_are_closed(self):
        openers = {"SI": "FINSI", "REPE": "FIN", "DEBP": "FINP",
                   "DEBPROC": "FINPROC"}
        for cid, case in CASES.items():
            stack = []
            for words in statements(cid):
                head = words[0]
                if head in openers:
                    stack.append(openers[head])
                elif head in ("FINSI", "FINP", "FINPROC") or (
                        head == "FIN" and len(words) > 1):
                    self.assertEqual(stack.pop(), head, cid)
            self.assertEqual(stack, ["FINSI"] if cid == "neg_unclosed_si"
                             else [], cid)


class Cast3mForms(unittest.TestCase):
    def test_uniaxial_2d_resultant(self):
        for cid in ("plane_stress_traction", "plane_stress_tri3_traction",
                    "plane_strain_compression"):
            with self.subTest(cid):
                p = CASES[cid]["parameters"]
                self.assertEqual(p["ny"], 2)
                text = (ROOT / CASES[cid]["file"]).read_text()
                loads = re.findall(r"FORC 'FX' (\S+) (\w+);", text)
                # single points only, trapezoidal weights f/2, f, f/2
                self.assertEqual([n for _, n in loads], ["P2", "PF", "P3"])
                v = [float(x) for x, _ in loads]
                self.assertEqual(v[0], v[2])
                self.assertEqual(v[1], 2 * v[0])
                self.assertAlmostEqual(sum(v), p["sigma"] * p["H"])

    def test_scalar_source_names_its_mesh(self):
        text = (EXT / "thermal/thermal_1d_source_parabolic.dgibi").read_text()
        self.assertRegex(text, r"(?m)^FQ = SOUR MO1 \S+ SU;$")

    def test_modal_root_dofs_blocked_once(self):
        text = (EXT / "dynamics/modal_cantilever_beam.dgibi").read_text()
        blocks = re.findall(r"= BLOQ (P1|LI) (.*);", text)
        dofs = [d for _, names in blocks for d in names.replace("'", "").split()]
        self.assertEqual(sorted(dofs), ["RX", "RY", "RZ", "UX", "UY", "UZ"])

    def test_vibr_requests_modes_table(self):
        files = sorted((EXT / "dynamics").glob("*.dgibi"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path.name):
                text = path.read_text()
                calls = re.findall(r"\bVIBR\b[^;]*;", text)
                self.assertTrue(calls)
                for call in calls:
                    self.assertIn("'TBAS'", call)
                if "'MODES'" in text:
                    self.assertLess(text.index("'TBAS'"),
                                    text.index("'MODES'"))


class References(unittest.TestCase):
    """Recompute references by a second route (brute force or small FE)."""

    def test_language(self):
        primes = [n for n in range(2, 201)
                  if all(n % d for d in range(2, n))]
        self.assertEqual(value("lang_control_flow", "PRIME_COUNT"),
                         len(primes))
        self.assertEqual(value("lang_control_flow", "ODD_SQUARES"),
                         sum(i * i for i in range(1, 50, 2)))
        self.assertEqual(value("lang_control_flow", "LOGIC_COUNT"),
                         sum((i % 3 == 0 or i % 5 == 0) and i % 15 != 0
                             for i in range(1, 31)))
        self.assertEqual(value("lang_control_flow", "NESTED_IF"),
                         sum(-1 if i < 5 else 10 if i > 5 else 100
                             for i in range(1, 13)))
        x = [i / 2 for i in range(11)]
        self.assertEqual(value("lang_tables_lists_evol", "EVOL_INTG"),
                         sum((a * a + b * b) / 4 for a, b in zip(x, x[1:])))

    def test_bending_with_bilinear_quads(self):
        p = gen.BEND
        nx, ny, nu = p["nx"], p["ny"], p["nu"]
        a, b = p["L"] / nx, p["H"] / ny
        c = p["E"] / (1 - nu * nu)
        d = [[c, c * nu, 0], [c * nu, c, 0], [0, 0, c * (1 - nu) / 2]]
        corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
        ke = [[0.0] * 8 for _ in range(8)]
        g = 1 / math.sqrt(3)
        for xi, eta in [(-g, -g), (g, -g), (g, g), (-g, g)]:
            bm = [[0.0] * 8 for _ in range(3)]
            for i, (sx, sy) in enumerate(corners):
                dx = sx * (1 + sy * eta) / (2 * a)
                dy = sy * (1 + sx * xi) / (2 * b)
                bm[0][2 * i] = bm[2][2 * i + 1] = dx
                bm[1][2 * i + 1] = bm[2][2 * i] = dy
            for i in range(8):
                for j in range(8):
                    ke[i][j] += a * b / 4 * sum(
                        bm[r][i] * d[r][s] * bm[s][j]
                        for r in range(3) for s in range(3))

        def node(i, j):
            return i * (ny + 1) + j

        ndof = 2 * node(nx, ny) + 2
        k = [{} for _ in range(ndof)]
        for i in range(nx):
            for j in range(ny):
                dofs = [2 * node(i + di, j + dj) + c_
                        for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1))
                        for c_ in (0, 1)]
                for r, gr in enumerate(dofs):
                    for s, gs in enumerate(dofs):
                        k[gr][gs] = k[gr].get(gs, 0.0) + ke[r][s]
        f = [0.0] * ndof
        for j, v in enumerate(gen.bending_loads(p["sigma"], p["H"], ny)):
            f[2 * node(nx, j)] = v
        fixed = {2 * node(0, j) for j in range(ny + 1)}
        fixed.add(2 * node(0, ny // 2) + 1)
        for q in fixed:
            for j in list(k[q]):
                k[j].pop(q, None)
            k[q] = {q: 1.0}
            f[q] = 0.0
        u = solve(k, f)
        case = "beam_2d_pure_bending"
        self.assertTrue(within(case, "UY_TIP",
                               u[2 * node(nx, ny // 2) + 1]))
        self.assertTrue(within(case, "UX_TOP", u[2 * node(nx, ny)]))
        # nodal SMXX at midspan top: element strains extrapolated, averaged
        sig = []
        for i in (nx // 2 - 1, nx // 2):
            lo = [u[2 * node(i + t, ny - 1) + 1] for t in (0, 1)]
            hi = [u[2 * node(i + t, ny) + 1] for t in (0, 1)]
            side = 0 if i == nx // 2 else 1
            ex = (u[2 * node(i + 1, ny)] - u[2 * node(i, ny)]) / a
            ey = (hi[side] - lo[side]) / b
            sig.append(c * (ex + nu * ey))
        self.assertTrue(within(case, "SMXX_TOP", sum(sig) / 2), sig)

    def test_axial_modes_with_consistent_mass(self):
        p = CASES["modal_axial_bar"]["parameters"]
        h = p["L"] / p["n"]
        for mode in (1, 2):
            t = (2 * mode - 1) * math.pi / (2 * p["n"])
            w2 = 6 * p["E"] / (p["rho"] * h * h) * (
                1 - math.cos(t)) / (2 + math.cos(t))
            self.assertTrue(within("modal_axial_bar", f"FREQ_{mode}",
                                   math.sqrt(w2) / (2 * math.pi)))

    def test_cantilever_mode_with_hermite_beams(self):
        p = CASES["modal_cantilever_beam"]["parameters"]
        n, h = p["n"], p["L"] / p["n"]
        ei, m = p["E"] * p["I"], p["rho"] * p["A"] * h / 420
        ke = [[12, 6 * h, -12, 6 * h],
              [6 * h, 4 * h * h, -6 * h, 2 * h * h],
              [-12, -6 * h, 12, -6 * h],
              [6 * h, 2 * h * h, -6 * h, 4 * h * h]]
        me = [[156, 22 * h, 54, -13 * h],
              [22 * h, 4 * h * h, 13 * h, -3 * h * h],
              [54, 13 * h, 156, -22 * h],
              [-13 * h, -3 * h * h, -22 * h, 4 * h * h]]
        k = [{} for _ in range(2 * n)]
        mm = [{} for _ in range(2 * n)]
        for e in range(n):
            for r in range(4):
                for s in range(4):
                    i, j = 2 * e + r - 2, 2 * e + s - 2
                    if i < 0 or j < 0:
                        continue
                    k[i][j] = k[i].get(j, 0) + ei / h**3 * ke[r][s]
                    mm[i][j] = mm[i].get(j, 0) + m * me[r][s]
        v = [1.0] * (2 * n)
        for _ in range(30):
            mv = [sum(c * v[j] for j, c in row.items()) for row in mm]
            w = solve(k, mv)
            lam = sum(a * b for a, b in zip(w, mv)) / sum(
                w[i] * c * w[j] for i, row in enumerate(mm)
                for j, c in row.items())
            top = max(map(abs, w))
            v = [x / top for x in w]
        self.assertTrue(within("modal_cantilever_beam", "FREQ_1",
                               math.sqrt(lam) / (2 * math.pi)))
        self.assertAlmostEqual(
            1 + math.cos(gen.BETA1) * math.cosh(gen.BETA1), 0, places=12)

    def test_plastic_bar_on_the_traction_curve(self):
        p = CASES["nonlinear_plastic_bar"]["parameters"]
        text = (EXT / "nonlinear/nonlinear_plastic_bar.dgibi").read_text()
        lists = [[float(x) for x in re.search(
            rf"^{n} = PROG (.*);$", text, re.M).group(1).split()]
            for n in ("EPSL", "SIGL")]
        (_, e1, e2), (_, s1, s2) = lists
        s = p["F"] / p["A"]
        eps = e1 + (s - s1) * (e2 - e1) / (s2 - s1)
        self.assertTrue(within("nonlinear_plastic_bar", "U_END",
                               eps * p["L"]))
        self.assertTrue(within("nonlinear_plastic_bar", "EPS_PLAS",
                               eps - s / p["E"]))


if __name__ == "__main__":
    unittest.main()
