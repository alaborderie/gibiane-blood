#!/usr/bin/env python3
"""Harness tests. The mock engines below exist only for these tests."""
import contextlib
import io
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "scripts"))
import gen_corpus  # noqa: E402
import import_shared_corpus  # noqa: E402
import run_suite  # noqa: E402

# argv: mode manifest input. Always exits 0, like Cast3M after a Gibiane error.
MOCK = r'''
import json, os, pathlib, signal, sys
mode, manifest, inp = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
case = {c["id"]: c for c in json.load(open(manifest))["cases"]}[inp.stem]
if mode == "unavailable":
    sys.exit(77)
if mode == "silent":
    print("docker: cannot connect"); sys.exit(1)
if mode == "second77":
    n = pathlib.Path(__file__).with_suffix(".count")
    n.write_text(n.read_text() + "x" if n.exists() else "x")
    if len(n.read_text()) == 2:
        sys.exit(77)
if mode == "rawbytes":
    sys.stdout.buffer.write(b"\xff\xfe caf\xe9\r\n")
    sys.stderr.buffer.write(b"\x80\x00\n")
    sys.stderr.flush()
if mode == "dupnan":
    print(" RESULT_U_TIP   NaN")
if mode == "nonfinite":
    for label, v in zip(case["quantities"], ["NaN", "Inf", "-Infinity", "1E999"]):
        print(f" {label}   {v}")
    sys.exit(0)
if mode == "split":
    for label, q in case["quantities"].items():
        sys.stdout.write(f" {label}   ")
        sys.stderr.write(f"{q['value']:.5E}\\n")
    sys.exit(0)
if case.get("expect_error") and mode != "swallow":
    print(" ***** ERREUR    37 *****")
for label, q in case["quantities"].items():
    factor = {"off": 1.001, "near": 1.00001}.get(mode, 1.0)
    print(f" {label}   {q['value'] * factor:.5E}")
if mode == "error":
    print(" ***** ERREUR   5 *****")
if mode == "segv":
    sys.stdout.flush()
    os.kill(os.getpid(), signal.SIGSEGV)
if mode == "exit139":
    sys.exit(139)
'''


class Suite(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.mock = self.tmp / "mock.py"
        self.mock.write_text(MOCK)

    def cmd(self, mode):
        return (f"{sys.executable} {self.mock} {mode} "
                f"{ROOT / 'corpus/manifest.json'}")

    def run_suite(self, blood, cast3m, *cases, repeats=1):
        args = ["--blood", self.cmd(blood) if blood else "/nonexistent",
                "--cast3m", self.cmd(cast3m) if cast3m else "/nonexistent",
                "--evidence", str(self.tmp / "ev"), "--repeats", str(repeats)]
        for c in cases:
            args += ["--case", c]
        before = set((self.tmp / "ev").glob("*"))
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_suite.main(args)
        (out,) = set((self.tmp / "ev").glob("*")) - before
        rep = json.loads((out / "summary.json").read_text())
        return code, rep, {c["id"]: tuple(c["status"].values())
                           for c in rep["cases"]}, out

    def test_all_pass_over_whole_corpus(self):
        code, _, st, _ = self.run_suite("good", "good")
        self.assertEqual(code, 0)
        self.assertEqual(set(st.values()), {("PASS",) * 3})

    def test_tolerance(self):
        _, _, st, _ = self.run_suite("near", "good", "axial_bar")
        self.assertEqual(st["axial_bar"], ("PASS",) * 3)
        code, _, st, _ = self.run_suite("off", "good", "axial_bar")
        self.assertEqual(code, 1)
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "FAIL"))

    def test_error_detected_although_exit_code_is_zero(self):
        _, rep, st, _ = self.run_suite("error", "good", "axial_bar")
        self.assertEqual(rep["cases"][0]["runs"]["blood"][0]["exit_code"], 0)
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "FAIL"))

    def test_negative_case_needs_a_diagnostic(self):
        _, _, st, _ = self.run_suite("swallow", "good", "type_mismatch")
        self.assertEqual(st["type_mismatch"], ("FAIL", "PASS", "FAIL"))

    def test_blocked_without_oracle(self):
        for oracle in (None, "unavailable", "silent"):
            for case in ("axial_bar", "type_mismatch"):
                with self.subTest(oracle=oracle, case=case):
                    code, _, st, _ = self.run_suite("good", oracle, case)
                    self.assertEqual(code, 2)
                    self.assertEqual(st[case], ("PASS", "BLOCKED", "BLOCKED"))

    def test_missing_blood_fails(self):
        _, _, st, _ = self.run_suite(None, "good", "axial_bar")
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "BLOCKED"))

    def test_provenance_and_repeats(self):
        _, rep, _, out = self.run_suite("good", "good", "thermal_1d", repeats=3)
        case = rep["cases"][0]
        data = (ROOT / case["input"]).read_bytes()
        self.assertEqual(case["input_sha256"], run_suite.sha256(data))
        self.assertEqual(case["bench"]["blood"]["wall_s"]["n"], 3)
        self.assertGreater(case["bench"]["blood"]["peak_rss_kib"]["median"], 0)
        self.assertTrue((out / "thermal_1d/cast3m-3.stdout").read_text())
        self.assertRegex(rep["git_commit"], r"^[0-9a-f]{40}$")

    def test_unavailable_on_a_later_repeat_blocks(self):
        code, rep, st, _ = self.run_suite("good", "second77", "axial_bar",
                                          repeats=3)
        self.assertEqual(code, 2)
        self.assertEqual(st["axial_bar"], ("PASS", "BLOCKED", "BLOCKED"))
        self.assertNotIn("cast3m", rep["cases"][0]["bench"])

    def test_crash_fails_negative_case_despite_diagnostic(self):
        for mode in ("segv", "exit139"):
            with self.subTest(mode=mode):
                code, _, st, _ = self.run_suite(mode, "good", "type_mismatch")
                self.assertEqual(code, 1)
                self.assertEqual(st["type_mismatch"], ("FAIL", "PASS", "FAIL"))

    def test_duplicate_result_cannot_hide_a_nan(self):
        _, rep, st, _ = self.run_suite("dupnan", "good", "axial_bar")
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "FAIL"))
        self.assertIn("duplicate RESULT_U_TIP",
                      str(rep["cases"][0]["notes"]["blood_vs_analytical"]))

    def test_raw_output_is_archived_byte_for_byte(self):
        _, _, st, out = self.run_suite("rawbytes", "good", "axial_bar")
        self.assertEqual(st["axial_bar"], ("PASS",) * 3)
        stem = out / "axial_bar/blood-1"
        self.assertTrue(stem.with_suffix(".stdout").read_bytes().startswith(
            b"\xff\xfe caf\xe9\r\n"))
        self.assertEqual(stem.with_suffix(".stderr").read_bytes(),
                         b"\x80\x00\n")

    def test_non_finite_values_fail_and_json_stays_strict(self):
        def reject(token):
            raise AssertionError(f"non-RFC 8259 token {token}")

        _, rep, st, out = self.run_suite("nonfinite", "good", "axial_bar")
        json.loads((out / "summary.json").read_text(), parse_constant=reject)
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "FAIL"))
        values = rep["cases"][0]["runs"]["blood"][0]["values"]
        self.assertEqual(
            [values[k] for k in ("RESULT_U_TIP", "RESULT_U_MID",
                                 "RESULT_SIGMA", "RESULT_EPSILON")],
            ["NaN", "Infinity", "-Infinity", "Infinity"])

    def test_label_and_number_from_two_streams_do_not_join(self):
        _, rep, st, _ = self.run_suite("split", "good", "axial_bar")
        self.assertEqual(rep["cases"][0]["runs"]["blood"][0]["values"], {})
        self.assertEqual(st["axial_bar"], ("FAIL", "PASS", "FAIL"))
        self.assertEqual(run_suite.parse("RESULT_X\n1.0\n")[0], {})

    def test_version_probe_survives_non_utf8_output(self):
        probe = self.tmp / "version.py"
        probe.write_text("import sys\nsys.stdout.buffer.write(b'v1 \\xff')\n")
        self.assertEqual(run_suite.capture(f"{sys.executable} {probe}"),
                         "v1 \ufffd")

    def test_tampered_input_is_refused(self):
        m = json.loads((ROOT / "corpus/manifest.json").read_text())
        (self.tmp / "corpus").mkdir()
        bad = self.tmp / "corpus/manifest.json"
        m["cases"] = m["cases"][:1]
        rel = self.tmp / m["cases"][0]["file"]
        rel.parent.mkdir(parents=True)
        rel.write_text("FIN;\n")
        bad.write_text(json.dumps(m))
        with self.assertRaisesRegex(SystemExit, "SHA256 mismatch"):
            run_suite.main(["--manifest", str(bad)])


# A corpus-v1 engine: argv is mode, input.
GBM_MOCK = r'''
import sys
mode = sys.argv[1]
if mode == "split":
    sys.stdout.write("GBM u = ")
    sys.stderr.write("1000.0\n")
    print("GBM_END")
    sys.exit(0)
if mode == "endfirst":
    print("GBM_END")
value = {"edge": "0.100100050000000E+04", "off": "0.100100200000000E+04"}.get(
    mode, "0.100000000000000E+04")
print(f"GBM u = {value}")
if mode == "dup":
    sys.stderr.write(f"GBM u = {value}\n")
if mode not in ("noend", "endfirst"):
    print("GBM_END")
'''


class Manifests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.mock = self.tmp / "gbm.py"
        self.mock.write_text(GBM_MOCK)
        self.v1 = self.write_v1("v1", "gbm_case")

    def write_v1(self, folder, case_id, references=None):
        d = self.tmp / folder
        d.mkdir()
        (d / "c.dgibi").write_bytes(b"FIN;\n")
        if references is None:
            # atol + rtol*max = 0.5 + 0.5005...; max(atol, rtol*|ref|) would be 0.5
            references = {"u": {"value": 1000.0, "atol": 0.5, "rtol": 5e-4}}
        (d / "manifest.json").write_text(json.dumps({
            "schema_version": 1, "corpus_version": "v1", "cases": [{
                "id": case_id, "path": "c.dgibi", "references": references,
                "sha256": run_suite.sha256(b"FIN;\n")}]}))
        return d / "manifest.json"

    def run_args(self, *args):
        ev = self.tmp / "ev"
        before = set(ev.glob("*"))
        with contextlib.redirect_stdout(io.StringIO()):
            code = run_suite.main(["--evidence", str(ev), *map(str, args)])
        (out,) = set(ev.glob("*")) - before
        return code, json.loads((out / "summary.json").read_text()), out

    def gbm(self, blood, cast3m="good", manifest=None):
        cmd = f"{sys.executable} {self.mock} "
        code, rep, _ = self.run_args(
            "--manifest", manifest or self.v1, "--blood", cmd + blood,
            "--cast3m", cmd + cast3m if cast3m else "/nonexistent")
        return code, rep, tuple(rep["cases"][0]["status"].values())

    def test_corpus_v1_metrics_and_tolerance_rule(self):
        self.assertEqual(self.gbm("good")[2], ("PASS",) * 3)
        self.assertEqual(self.gbm("edge")[2], ("PASS",) * 3)
        self.assertEqual(self.gbm("off")[2], ("FAIL", "PASS", "FAIL"))
        self.assertFalse(run_suite.close(1001.0005, 1000.0,
                                         {"atol": 0.5, "rtol": 5e-4}))

    def test_corpus_v1_needs_end_marker_unique_metrics_and_one_stream(self):
        for mode, note in (("noend", "GBM_END missing"), ("dup", "duplicate u"),
                           ("split", "u missing")):
            with self.subTest(mode=mode):
                _, rep, st = self.gbm(mode)
                self.assertEqual(st, ("FAIL", "PASS", "FAIL"))
                self.assertIn(note, str(rep["cases"][0]["notes"]))
                self.assertEqual(rep["proof_tiers"]["analytical_verified"], 0)

    def test_end_marker_before_the_metrics_fails(self):
        _, rep, st = self.gbm("endfirst", "endfirst")
        self.assertEqual(st, ("FAIL", "FAIL", "FAIL"))
        self.assertIn("GBM_END", str(rep["cases"][0]["notes"]))

    def test_combined_run_keeps_the_main_manifest_hash(self):
        main = ROOT / "corpus/manifest.json"
        _, rep, _ = self.run_args(
            "--manifest", self.v1, "--manifest", main,
            "--blood", "/nonexistent", "--cast3m", "/nonexistent")
        self.assertEqual(rep["manifest_sha256"],
                         run_suite.sha256(main.read_bytes()))
        hashes = {m["path"]: m["sha256"] for m in rep["manifests"]}
        self.assertEqual(
            [c["manifest_sha256"] for c in rep["cases"]],
            [hashes[c["manifest"]] for c in rep["cases"]])

    def test_case_without_references_cannot_pass(self):
        manifest = self.write_v1("empty", "no_refs", references={})
        code, rep, st = self.gbm("good", manifest=manifest)
        self.assertEqual((code, st[1:]), (1, ("BLOCKED", "BLOCKED")))
        self.assertEqual(st[0], "FAIL")

    def test_several_manifests_and_proof_tiers(self):
        cmd = f"{sys.executable} {self.mock} good"
        code, rep, _ = self.run_args(
            "--manifest", ROOT / "corpus/manifest.json",
            "--manifest", self.v1, "--blood", cmd, "--cast3m", "/nonexistent",
            "--case", "gbm_case", "--case", "axial_bar")
        self.assertEqual(code, 1)  # the GBM mock prints no RESULT_ line
        self.assertEqual([c["format"] for c in rep["cases"]],
                         ["gibiane-corpus/v1", "corpus-v1"])
        t = rep["proof_tiers"]
        self.assertEqual(t["inventory"],
                         sum(m["cases"] for m in rep["manifests"]))
        self.assertEqual(t["selected"], 2)
        self.assertIsNone(t["syntax_parse"])
        self.assertIsNone(t["internal_assertions"])
        self.assertEqual(t["execution"],
                         {"positive_cases": 2, "blood": 2, "cast3m": 0})
        self.assertEqual(t["analytical_verified"], 1)
        self.assertEqual(t["cast3m_numerical_comparison"], {
            "PASS": 0, "FAIL": 0, "BLOCKED": 2, "numeric_cases": 2,
            "oracle_verified": False, "verified_pass": 0})

    def test_duplicate_case_ids_are_refused(self):
        other = self.write_v1("other", "gbm_case")
        with self.assertRaises(SystemExit), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            run_suite.main(["--manifest", str(self.v1),
                            "--manifest", str(other)])
        self.assertIn("duplicate case id: gbm_case", err.getvalue())

    def test_shared_id_collision_is_qualified(self):
        v1 = self.write_v1("clash", "thermal_1d")
        for order in ((v1, ROOT / "corpus/manifest.json"),
                      (ROOT / "corpus/manifest.json", v1)):
            _, rep, _ = self.run_args(
                "--manifest", order[0], "--manifest", order[1],
                "--blood", "/nonexistent", "--cast3m", "/nonexistent",
                "--case", "thermal_1d", "--case", "corpus-v1.thermal_1d")
            self.assertEqual(
                {c["id"]: c["format"] for c in rep["cases"]},
                {"thermal_1d": "gibiane-corpus/v1",
                 "corpus-v1.thermal_1d": "corpus-v1"})

    def test_all_manifests_loads_every_corpus(self):
        code, rep, _ = self.run_args(
            "--all-manifests", "--blood", "/nonexistent",
            "--cast3m", "/nonexistent", "--case", "lang_control_flow")
        repo = [ROOT / "corpus/manifest.json",
                ROOT / "corpus/extended/manifest.json",
                ROOT / "corpus/advanced/manifest.json",
                ROOT / "corpus/wave56/manifest.json",
                ROOT / "corpus/m6/manifest.json"]
        shared = [run_suite.SHARED_MANIFEST] * run_suite.SHARED_MANIFEST.is_file()
        self.assertEqual([m["path"] for m in rep["manifests"]],
                         [str(p) for p in repo + shared])

    def test_all_manifests_cases_are_unique_and_hashed(self):
        _, rep, _ = self.run_args("--all-manifests", "--blood", "/nonexistent",
                                  "--cast3m", "/nonexistent")
        # 17 base, 20 extended, 14 advanced, 10 wave56, 13 m6, 3 shared when
        # installed.
        shared = 3 * run_suite.SHARED_MANIFEST.is_file()
        self.assertEqual([m["cases"] for m in rep["manifests"]],
                         [17, 20, 14, 10, 13] + [3] * bool(shared))
        ids = [c["id"] for c in rep["cases"]]
        self.assertEqual((len(ids), len(set(ids))), (74 + shared,) * 2)
        for c in rep["cases"]:
            manifest = pathlib.Path(c["manifest"]).read_bytes()
            self.assertEqual(c["manifest_sha256"],
                             run_suite.sha256(manifest), c["id"])
            source = (pathlib.Path(c["input"]).expanduser()
                      if c["format"] == "corpus-v1" else ROOT / c["input"])
            self.assertEqual(c["input_sha256"],
                             run_suite.sha256(source.read_bytes()), c["id"])

    def test_stub_gets_no_launcher_hash_even_with_a_valid_manifest(self):
        root, _ = self.oracle()
        cmd = f"{sys.executable} {self.mock} good"
        _, rep, _ = self.run_args(
            "--manifest", self.v1, "--blood", cmd, "--cast3m", cmd,
            "--oracle-manifest", root / "oracle-manifest.json")
        self.assertIsNone(rep["engines"]["cast3m"]["launcher_sha256"])
        self.assertEqual(
            rep["proof_tiers"]["cast3m_numerical_comparison"]["verified_pass"], 0)

    def oracle(self, extra=""):
        """A fake installation: exercises the wrapper, is not Cast3M."""
        root = self.tmp / "root"
        root.mkdir(exist_ok=True)
        launcher = root / "castem99"
        launcher.write_text("#!/bin/sh\necho 'GBM u = 1000.0'\necho GBM_END\n"
                            + extra)
        launcher.chmod(0o755)
        digest = run_suite.sha256(launcher.read_bytes())
        (root / "oracle-manifest.json").write_text(json.dumps({
            "launcher": str(launcher), "launcher_sha256": digest,
            "version": "99"}))
        return root, digest

    def wrapped(self, root):
        _, rep, _ = self.run_args(
            "--manifest", self.v1,
            "--blood", f"{sys.executable} {self.mock} good",
            "--cast3m", run_suite.WRAPPER,
            "--oracle-manifest", root / "oracle-manifest.json")
        return rep

    @unittest.skipUnless(pathlib.Path("/usr/bin/time").exists(),
                         "the wrapper needs /usr/bin/time")
    def test_launcher_hash_only_when_verified_before_and_after(self):
        root, digest = self.oracle()
        rep = self.wrapped(root)
        self.assertEqual(rep["engines"]["cast3m"]["launcher_sha256"], digest)
        self.assertEqual(rep["cases"][0]["status"]["blood_vs_cast3m"], "PASS")
        # The launcher alters itself while running: the after check refuses it.
        root, _ = self.oracle(extra='echo "#" >> "$0"\n')
        self.assertIsNone(
            self.wrapped(root)["engines"]["cast3m"]["launcher_sha256"])
        # Altered before the run: the wrapper exits 77, nothing is recorded.
        rep = self.wrapped(root)
        self.assertIsNone(rep["engines"]["cast3m"]["launcher_sha256"])
        self.assertEqual(rep["cases"][0]["status"]["blood_vs_cast3m"], "BLOCKED")


# argv: a log, then the engine options and the input. Records what it was given
# and writes into the directories, so the tests can see what each run received.
PROBE = r'''
import json, os, pathlib, sys
log, args = pathlib.Path(sys.argv[1]), sys.argv[2:]
options = dict(zip(args[:-1:2], args[1:-1:2]))
def tree(d):
    return {str(p.relative_to(d)): p.read_text()
            for p in sorted(pathlib.Path(d).rglob("*")) if p.is_file()
            and not p.name.startswith(".std") and p.suffix != ".dgibi"}
seen = {"options": options, "cwd": os.getcwd(), "cwd_files": tree("."),
        "trees": {k: tree(v) for k, v in options.items()}}
data, out = options.get("--data-dir"), options.get("--out-dir")
if out:
    pathlib.Path(out, "written").write_text("by the engine")
if data:
    for p in pathlib.Path(data).rglob("*.csv"):
        p.write_text("changed by the engine")
    seen["read_back"] = pathlib.Path(data, "written").is_file()
with log.open("a") as f:
    f.write(json.dumps(seen) + "\n")
print(" RESULT_X 1.0")
'''


class Directories(unittest.TestCase):
    """data_dir, needs_out_dir and shared_data_out_dir."""

    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.here = self.tmp / "corpus"
        (self.here / "fix/sub").mkdir(parents=True)
        (self.here / "fix/a.csv").write_text("1;2\n")
        (self.here / "fix/sub/b.csv").write_text("3\n")
        (self.here / "d.dgibi").write_text("FIN;\n")
        (self.tmp / "probe.py").write_text(PROBE)

    def manifest(self, **fields):
        path = self.here / "manifest.json"
        path.write_text(json.dumps({"schema": "gibiane-corpus/v1", "cases": [dict(
            fields, id="d", file="corpus/d.dgibi",
            sha256=run_suite.sha256(b"FIN;\n"),
            quantities={"RESULT_X": {"value": 1.0, "atol": 0.0, "rtol": 0.0}})]}))
        return path

    def seen(self, engine="blood", repeats=1, template="", **fields):
        """What the probe was given on each run, and the statuses."""
        log = self.tmp / f"{engine}.log"
        log.unlink(missing_ok=True)
        other = "cast3m" if engine == "blood" else "blood"
        with contextlib.redirect_stdout(io.StringIO()):
            run_suite.main([
                "--manifest", str(self.manifest(**fields)),
                f"--{engine}", shlex.join(
                    [sys.executable, str(self.tmp / "probe.py"), str(log)])
                + template,
                f"--{other}", "/nonexistent", "--repeats", str(repeats),
                "--evidence", str(self.tmp / "ev")])
        return [json.loads(line) for line in log.read_text().splitlines()]

    def test_a_case_without_the_fields_gets_no_option(self):
        (run,) = self.seen()
        self.assertEqual((run["options"], run["cwd_files"]), ({}, {}))

    def test_fixtures_are_copied_apart_for_every_run(self):
        first, second = self.seen(data_dir="fix", repeats=2)
        for run in (first, second):
            self.assertEqual(list(run["options"]), ["--data-dir"])
            data = pathlib.Path(run["options"]["--data-dir"])
            self.assertTrue(data.is_relative_to(run["cwd"]))
            self.assertFalse(data.exists())
            self.assertEqual(run["trees"]["--data-dir"],
                             {"a.csv": "1;2\n", "sub/b.csv": "3\n"})
        self.assertNotEqual(first["options"], second["options"])
        # The engine wrote over its copy, never over the fixtures.
        self.assertEqual((self.here / "fix/a.csv").read_text(), "1;2\n")

    def test_read_only_fixtures_give_a_writable_copy(self):
        (self.here / "fix/a.csv").chmod(0o444)
        (run,) = self.seen(data_dir="fix")
        self.assertIn("a.csv", run["trees"]["--data-dir"])

    def test_out_dir_is_empty_and_apart_from_the_data(self):
        first, second = self.seen(data_dir="fix", needs_out_dir=True, repeats=2)
        for run in (first, second):
            self.assertNotEqual(run["options"]["--data-dir"],
                                run["options"]["--out-dir"])
            self.assertEqual(run["trees"]["--out-dir"], {})
            self.assertFalse(run["read_back"])
        (alone,) = self.seen(needs_out_dir=True)
        self.assertEqual(list(alone["options"]), ["--out-dir"])

    def test_shared_directory_is_both_and_starts_from_the_fixtures(self):
        (run,) = self.seen(shared_data_out_dir=True)
        self.assertEqual(run["options"]["--data-dir"],
                         run["options"]["--out-dir"])
        self.assertEqual(run["trees"]["--data-dir"], {})
        self.assertTrue(run["read_back"])
        (filled,) = self.seen(shared_data_out_dir=True, needs_out_dir=True,
                              data_dir="fix")
        self.assertEqual(filled["options"]["--data-dir"],
                         filled["options"]["--out-dir"])
        self.assertIn("a.csv", filled["trees"]["--data-dir"])
        self.assertEqual(sorted(p.name for p in (self.here / "fix").iterdir()),
                         ["a.csv", "sub"])

    def test_options_go_before_a_placed_input(self):
        (run,) = self.seen(needs_out_dir=True, template=" {input}")
        self.assertEqual(list(run["options"]), ["--out-dir"])

    def test_cast3m_gets_the_fixtures_in_its_directory_and_no_option(self):
        (run,) = self.seen("cast3m", data_dir="fix", needs_out_dir=True)
        self.assertEqual(run["options"], {})
        self.assertEqual(run["cwd_files"],
                         {"a.csv": "1;2\n", "sub/b.csv": "3\n"})

    def test_no_fixture_name_collides_with_the_harness_files(self):
        for name in (".stdout", ".stderr", "stdout", "d.dgibi"):
            (self.here / "fix" / name).mkdir()
            (self.here / "fix" / name / "f").write_text("x")
        for engine in ("blood", "cast3m"):
            for template in ("", " {input}"):
                with self.subTest(engine=engine, template=template):
                    # RESULT_X is read back from the captured stream.
                    run, = self.seen(engine, template=template, data_dir="fix")
                    report = max((self.tmp / "ev").iterdir(),
                                 key=lambda p: p.stat().st_mtime_ns)
                    self.assertIn(b"RESULT_X", (
                        report / "d" / f"{engine}-1.stdout").read_bytes())

    def test_data_dir_stays_below_the_manifest(self):
        (self.tmp / "outside").mkdir()
        (self.here / "out_link").symlink_to(self.tmp / "outside")
        (self.here / "in_link").symlink_to("fix")
        for rel in ("..", "../outside", "fix/../fix", str(self.tmp / "outside"),
                    ".", "", "absent", "d.dgibi", "out_link", "in_link",
                    "in_link/sub", 3):
            with self.subTest(rel=rel), self.assertRaisesRegex(
                    ValueError, "data_dir must name a directory below"):
                run_suite.load_manifest(self.manifest(data_dir=rel))

    def test_links_and_pipes_among_the_fixtures_are_refused(self):
        odd = self.here / "fix/sub/odd"
        for make in (lambda: odd.symlink_to("/etc/passwd"),
                     lambda: os.mkfifo(odd)):
            make()
            with self.assertRaisesRegex(ValueError, "not an ordinary file"):
                run_suite.load_manifest(self.manifest(data_dir="fix"))
            odd.unlink()

    def test_flags_must_be_booleans(self):
        for field in ("needs_out_dir", "shared_data_out_dir"):
            with self.assertRaisesRegex(ValueError, "true or false"):
                run_suite.load_manifest(self.manifest(**{field: "false"}))


class Corpus(unittest.TestCase):
    def test_generated_files_are_current(self):
        for rel, text in gen_corpus.build().items():
            self.assertEqual((ROOT / rel).read_text(), text, rel)

    def test_echoed_source_is_not_a_result(self):
        values, errors, _ = run_suite.parse("MESS 'RESULT_U_TIP' UTIP;\n")
        self.assertEqual((values, errors), ({}, []))

    def test_shared_corpus_records_hashes_without_copying(self):
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d)
            (src / "a.dgibi").write_bytes(b"FIN;\n")
            (src / "out").symlink_to("/etc")
            files = import_shared_corpus.scan(src)
        self.assertEqual(files[0]["sha256"], run_suite.sha256(b"FIN;\n"))
        self.assertEqual(files[1], {"path": "out", "symlink": "/etc"})

    def test_import_refuses_to_write_into_the_source(self):
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d, "corpus")
            src.mkdir()
            case = src / "a.dgibi"
            case.write_bytes(b"FIN;\n")
            alias = pathlib.Path(d, "alias")
            alias.symlink_to(src)
            hard = pathlib.Path(d, "hard.json")
            hard.hardlink_to(case)
            script = str(ROOT / "scripts/import_shared_corpus.py")

            def run(out):
                return subprocess.run(
                    [sys.executable, script, "--source", str(src),
                     "--output", str(out)], capture_output=True, text=True)

            for out in (case, src, src / "new.json", alias / "a.dgibi"):
                with self.subTest(out=out):
                    self.assertEqual(run(out).returncode, 2)
                    self.assertEqual(case.read_bytes(), b"FIN;\n")
                    self.assertEqual([p.name for p in src.iterdir()],
                                     ["a.dgibi"])
            # A hard link outside the tree is replaced, not written through.
            self.assertEqual(run(hard).returncode, 0)
            self.assertEqual(case.read_bytes(), b"FIN;\n")

    def test_coverage_keeps_gaps_in_denominator(self):
        p = subprocess.run(
            [sys.executable, str(ROOT / "inventory/summarize_coverage.py"),
             "--json"], capture_output=True, text=True, check=True)
        total = json.loads(p.stdout)["total"]
        n = sum(total[s] for s in ("passed", "failed", "blocked", "untested",
                                   "excluded"))
        self.assertEqual(n, total["items"])
        self.assertEqual(total["fraction"], total["passed"] / total["items"])


if __name__ == "__main__":
    unittest.main()
