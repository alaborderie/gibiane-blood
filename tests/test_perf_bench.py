"""Tests of the benchmark corpus generator and of scripts/run_perf_bench.py.

Run: python3 -B -m unittest tests/test_perf_bench.py -v
The end-to-end test uses $GIBIANE_BLOOD_CMD, else builds with `blood`.
"""
import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORPUS = ROOT / "corpus/bench"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
import run_perf_bench as bench  # noqa: E402

HAS_GNU_TIME = bench.setup_engines("", "", "/usr/bin/time")[
    "blood"]["instrument"] == "gnu-time"


class Corpus(unittest.TestCase):
    def test_regeneration_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("a", "b"):
                subprocess.run(
                    [sys.executable, "-B", ROOT / "scripts/gen_bench_corpus.py",
                     "--out", f"{d}/{name}"], check=True, capture_output=True)
            committed = {p.name: p.read_bytes() for p in CORPUS.iterdir()}
            for name in ("a", "b"):
                fresh = {p.name: p.read_bytes()
                         for p in pathlib.Path(d, name).iterdir()}
                self.assertEqual(fresh, committed)

    def test_manifest_hashes_sizes_and_columns(self):
        cases = json.loads((CORPUS / "manifest.json").read_text())["cases"]
        self.assertEqual(
            [c["id"] for c in cases],
            [f"bench_bar_n{n}" for n in (20, 100, 400)]
            + [f"bench_beam_n{n}" for n in (20, 100, 400)]
            + [f"bench_2d_bend_{m}" for m in ("8x2", "16x4", "32x8")]
            + [f"bench_3d_cub8_{n}" for n in (2, 4, 6)])
        self.assertEqual([c["dofs"]["total"] for c in cases],
                         [63, 303, 1203, 126, 606, 2406, 54, 170, 594,
                          81, 375, 1029])
        self.assertEqual(len(list(CORPUS.glob("*.dgibi"))), 12)
        for c in cases:
            data = (ROOT / c["file"]).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), c["sha256"])
            self.assertGreater(c["h"], 0)
            self.assertTrue(c["quantities"])
            for line in data.decode("ascii").splitlines():
                self.assertLessEqual(len(line), 72, f"{c['id']}: {line}")
            for label in c["quantities"]:
                self.assertIn(f"MESS '{label}'".encode(), data)


class Statistics(unittest.TestCase):
    def test_summary(self):
        s = bench.summary([50.0, 10.0, 40.0, 20.0, 30.0])
        self.assertEqual((s["median"], s["min"], s["max"], s["n"]),
                         (30.0, 10.0, 50.0, 5))
        self.assertAlmostEqual(s["p95"], 48.0)
        self.assertEqual(bench.summary([7.0])["p95"], 7.0)

    def family(self, errors):
        cases, records = [], []
        for h, e in zip((0.4, 0.2, 0.1), errors):
            cases.append({"family": "f", "h": h, "convergence": {
                "quantity": "Q", "expected_order": 2.0, "tolerance": 0.3}})
            ok = {"status": "PASS", "rel_errors": {"Q": e}}
            records.append({"engines": {"blood": ok,
                                        "cast3m": {"status": "BLOCKED"}}})
        return bench.convergence(cases, records)

    def test_convergence_order(self):
        blood, cast3m = self.family([0.16, 0.04, 0.01])
        self.assertEqual(blood["status"], "PASS")
        self.assertAlmostEqual(blood["overall_order"], 2.0)
        self.assertEqual(cast3m["status"], "BLOCKED")
        self.assertEqual(self.family([0.16, 0.08, 0.04])[0]["status"], "FAIL")
        self.assertEqual(self.family([1e-9, 1e-9, 1e-9])[0]["status"],
                         "NOT_APPLICABLE")


class Runner(unittest.TestCase):
    GOOD = 'cat "$1"'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        (self.tmp / "empty").mkdir()
        env = mock.patch.dict(os.environ, {
            "GIBIANE_BENCHMARK_ROOT": str(self.tmp / "empty")})
        env.start()
        self.addCleanup(env.stop)
        # The mock engine prints the deck, so the deck holds its "results".
        deck = b"RESULT_A 1.0\n"
        (self.tmp / "m").mkdir()
        (self.tmp / "m/deck.dgibi").write_bytes(deck)
        self.manifest = self.tmp / "m/manifest.json"
        self.manifest.write_text(json.dumps({
            "schema": "gibiane-corpus/v1", "cases": [{
                "id": "mock", "family": "mock", "file": "m/deck.dgibi",
                "sha256": hashlib.sha256(deck).hexdigest(), "h": 1.0,
                "dofs": {"total": 1, "free": 1},
                "quantities": {"RESULT_A": {
                    "value": 1.0, "atol": 0.0, "rtol": 1e-6}}}]}))
        self.runs = 0

    def script(self, body, name="engine"):
        path = self.tmp / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return str(path)

    def bench(self, blood, *extra, cast3m="/nonexistent/cast3m"):
        self.runs += 1
        out = self.tmp / f"out{self.runs}"
        argv = ["--manifest", str(self.manifest), "--blood", blood,
                "--cast3m", cast3m, "--out-dir", str(out), *extra]
        with contextlib.redirect_stdout(io.StringIO()):
            code = bench.main(argv)

        def strict(token):
            raise AssertionError(f"non-RFC JSON token {token}")

        report = json.loads((out / "bench.json").read_text(),
                            parse_constant=strict)
        self.assertEqual(report["schema"], "gibiane-perf-bench/v1")
        self.assertTrue((out / "bench_report.md").read_text())
        return code, report, report["cases"][0]["engines"]

    def test_repeats_and_warmup(self):
        log = self.tmp / "log"
        engine = self.script(f'echo x >>{log}; sleep 0.05; cat "$1"')
        code, report, got = self.bench(engine, "--repeats", "3",
                                       "--warmup", "2")
        self.assertEqual(code, 2)  # Cast3M absent
        self.assertEqual(len(log.read_text().split()), 5)
        wall = got["blood"]["wall_ms"]
        self.assertEqual(wall["n"], 3)
        self.assertGreaterEqual(wall["min"], 50)
        self.assertTrue(wall["min"] <= wall["median"] <= wall["p95"]
                        <= wall["max"])
        self.assertEqual(got["blood"]["max_rel_error"], 0.0)
        self.assertEqual(got["cast3m"]["status"], "BLOCKED")
        self.assertIs(report["oracle_verified"], False)

    @unittest.skipUnless(HAS_GNU_TIME, "no GNU time")
    def test_rss_is_the_childs_not_pythons(self):
        ballast = bytearray(b"x") * (200 << 20)  # raise this process's peak
        _, report, got = self.bench(self.script(self.GOOD), "--repeats", "2")
        self.assertEqual(report["engines"]["blood"]["instrument"], "gnu-time")
        self.assertGreater(report["rss_floor_kib"], 100 << 10)
        self.assertLess(got["blood"]["peak_rss_kib"]["max"], 16 << 10)
        hungry = self.script(
            f"{sys.executable} -S -c 'b = bytearray(b\"x\") * (60 << 20)'\n"
            'cat "$1"', "hungry")
        _, _, got = self.bench(hungry, "--repeats", "1")
        self.assertGreater(got["blood"]["peak_rss_kib"]["median"], 60 << 10)
        self.assertLess(got["blood"]["peak_rss_kib"]["median"], 100 << 10)
        del ballast

    def test_fallback_records_the_floor(self):
        _, report, got = self.bench(self.script(self.GOOD), "--time-bin", "",
                                    "--repeats", "1")
        self.assertEqual(report["engines"]["blood"]["instrument"], "wait4")
        self.assertGreater(report["rss_floor_kib"], 0)
        self.assertIn("floored", report["engines"]["blood"]["rss_method"])
        self.assertEqual(got["blood"]["status"], "PASS")

    def test_exit_77_is_blocked(self):
        for cast3m in (self.script("exit 77", "c"),
                       str(ROOT / "scripts/run_cast3m_isolated.sh")):
            code, report, got = self.bench(self.script(self.GOOD),
                                           "--repeats", "1", cast3m=cast3m)
            self.assertEqual(code, 2)
            self.assertEqual(got["cast3m"]["status"], "BLOCKED")
            self.assertNotIn("wall_ms", got["cast3m"])
            self.assertIsNone(report["engines"]["cast3m"]["launcher_sha256"])
            self.assertFalse(report["cases"][0]["comparison"]["available"])
            self.assertIs(report["oracle_verified"], False)

    def test_unverified_cast3m_command_gets_no_sha_and_no_ratio(self):
        code, report, got = self.bench(
            self.script(self.GOOD), "--repeats", "1",
            cast3m=self.script(self.GOOD, "other"))
        self.assertEqual((code, got["cast3m"]["status"]), (0, "PASS"))
        self.assertIsNone(report["engines"]["cast3m"]["launcher_sha256"])
        self.assertFalse(report["cases"][0]["comparison"]["available"])
        self.assertIs(report["oracle_verified"], False)

    @unittest.skipUnless(HAS_GNU_TIME, "the wrapper needs GNU time")
    def test_verified_wrapper(self):
        # A stand-in launcher in a throwaway oracle root: not Cast3M.
        launcher = self.script(self.GOOD, "launcher")
        digest = hashlib.sha256(pathlib.Path(launcher).read_bytes())
        oracle = self.tmp / "empty/oracle-manifest.json"
        entry = {"launcher": launcher, "version": "stand-in",
                 "launcher_sha256": digest.hexdigest()}
        oracle.write_text(json.dumps(entry))
        wrapper = str(ROOT / "scripts/run_cast3m_isolated.sh")
        code, report, got = self.bench(self.script(self.GOOD), "--repeats",
                                       "1", cast3m=wrapper)
        self.assertEqual(code, 0)
        self.assertEqual(report["engines"]["cast3m"]["launcher_sha256"],
                         entry["launcher_sha256"])
        self.assertIs(report["oracle_verified"], True)
        self.assertEqual(sorted(got), ["blood", "blood_wrapped", "cast3m"])
        self.assertEqual(got["blood_wrapped"]["status"], "PASS")
        same = report["cases"][0]["comparison"]
        self.assertTrue(same["available"])
        self.assertGreater(same["wall_ratio_blood_over_cast3m"], 0)
        # A shell is smaller than the wrapper's floor: no RSS ratio.
        self.assertIsNone(same["rss_ratio_blood_over_cast3m"])

        oracle.write_text(json.dumps(dict(entry, launcher_sha256="0" * 64)))
        _, report, got = self.bench(self.script(self.GOOD), "--repeats", "1",
                                    cast3m=wrapper)
        self.assertEqual(got["cast3m"]["status"], "BLOCKED")
        self.assertIsNone(report["engines"]["cast3m"]["launcher_sha256"])
        self.assertIs(report["oracle_verified"], False)

    def fake_oracle(self, body):
        """A stand-in launcher in a throwaway oracle root: not Cast3M."""
        launcher = self.script(body, "launcher")
        digest = hashlib.sha256(pathlib.Path(launcher).read_bytes())
        oracle = self.tmp / "empty/oracle-manifest.json"
        oracle.write_text(json.dumps({
            "launcher": launcher, "version": "stand-in",
            "launcher_sha256": digest.hexdigest()}))
        return str(ROOT / "scripts/run_cast3m_isolated.sh")

    @unittest.skipUnless(HAS_GNU_TIME, "the wrapper needs GNU time")
    def test_launcher_that_rewrites_itself_is_not_trusted(self):
        rewrite = self.GOOD + '\necho "# changed" >>"$0"'
        # The second form also updates the manifest to match its new self.
        forge = (rewrite + '\nnew=$(sha256sum "$0" | cut -c1-64)\n'
                 f'sed -i -E "s/[0-9a-f]{{64}}/$new/" '
                 f'{self.tmp}/empty/oracle-manifest.json')
        for body in (rewrite, forge):
            code, report, got = self.bench(
                self.script(self.GOOD), "--repeats", "1", "--warmup", "0",
                cast3m=self.fake_oracle(body))
            self.assertEqual((code, got["cast3m"]["status"]), (2, "BLOCKED"))
            self.assertIn("SHA256", " ".join(got["cast3m"]["notes"]))
            self.assertIsNone(report["engines"]["cast3m"]["launcher_sha256"])
            self.assertIs(report["oracle_verified"], False)
            self.assertFalse(report["cases"][0]["comparison"]["available"])

    @unittest.skipUnless(HAS_GNU_TIME, "the wrapper needs GNU time")
    def test_unavailable_mixed_run_is_not_verified(self):
        calls = self.tmp / "calls"
        body = (f'if [ -e "{calls}" ]; then\n'
                '  echo "# changed" >>"$0"\n'
                '  exit 77\n'
                'fi\n'
                f'touch "{calls}"\n'
                'cat "$1"')
        code, report, got = self.bench(
            self.script(self.GOOD), "--repeats", "2", "--warmup", "0",
            cast3m=self.fake_oracle(body))
        self.assertEqual((code, got["cast3m"]["status"]), (2, "BLOCKED"))
        self.assertIn("SHA256", " ".join(got["cast3m"]["notes"]))
        self.assertIsNone(report["engines"]["cast3m"]["launcher_sha256"])
        self.assertIs(report["oracle_verified"], False)
        self.assertFalse(report["cases"][0]["comparison"]["available"])

    def test_deck_outside_the_corpus_root_is_refused(self):
        deck = (self.tmp / "m/deck.dgibi").read_bytes()
        (self.tmp / "outside.dgibi").write_bytes(deck)
        (self.tmp / "m/link.dgibi").symlink_to(self.tmp / "outside.dgibi")
        (self.tmp / "m/dir").symlink_to(self.tmp)
        manifest = json.loads(self.manifest.read_text())
        log = self.tmp / "log"
        # The root of this manifest is m/: its decks sit beside it.
        for bad in (str(self.tmp / "m/deck.dgibi"), "../outside.dgibi",
                    "link.dgibi", "dir/outside.dgibi"):
            manifest["cases"][0]["file"] = bad
            self.manifest.write_text(json.dumps(manifest))
            with self.subTest(bad), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exit_:
                    self.bench(self.script(f"echo x >>{log}"))
                self.assertEqual(exit_.exception.code, 2)
        self.assertFalse(log.exists())

    def test_non_regular_deck_is_refused_without_opening_it(self):
        os.mkfifo(self.tmp / "m/fifo.dgibi")
        (self.tmp / "m/folder.dgibi").mkdir()
        (self.tmp / "m/inside.dgibi").symlink_to("deck.dgibi")
        manifest = json.loads(self.manifest.read_text())
        case = manifest["cases"][0]
        log = self.tmp / "log"
        engine = self.script(f"echo x >>{log}")
        # Opening a FIFO blocks for ever, so each run is a child with a limit.
        for names, expected in (
                (["fifo.dgibi", "../outside.dgibi"], "regular file"),
                (["fifo.dgibi"], "regular file"),
                (["deck.dgibi", "fifo.dgibi"], "regular file"),
                (["folder.dgibi"], "regular file"),
                (["inside.dgibi"], "symlink")):
            manifest["cases"] = [dict(case, id=f"c{i}", file=name)
                                 for i, name in enumerate(names)]
            self.manifest.write_text(json.dumps(manifest))
            with self.subTest(names):
                run = subprocess.run(
                    [sys.executable, "-B", ROOT / "scripts/run_perf_bench.py",
                     "--manifest", self.manifest, "--blood", engine,
                     "--out-dir", self.tmp / "never"],
                    capture_output=True, text=True, timeout=20)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(expected, run.stderr)
        self.assertFalse(log.exists())
        self.assertFalse((self.tmp / "never").exists())

    def test_cast3m_crash_without_output_fails(self):
        cast3ms = [self.script("kill -SEGV $$", "c")]
        if HAS_GNU_TIME:
            cast3ms.append(self.fake_oracle("kill -SEGV $$"))
        for cast3m in cast3ms:
            code, _, got = self.bench(self.script(self.GOOD), "--repeats",
                                      "1", cast3m=cast3m)
            self.assertEqual((code, got["cast3m"]["status"]), (1, "FAIL"))
            self.assertIn("crash", " ".join(got["cast3m"]["notes"]))

    def test_non_finite_extra_result_fails(self):
        for value in ("NaN", "-Infinity", "1E999"):
            with self.subTest(value):
                self.assert_fails(f"{self.GOOD}; echo RESULT_EXTRA {value}",
                                  "RESULT_EXTRA")

    def assert_fails(self, body, note, *extra):
        code, _, got = self.bench(self.script(body), "--repeats", "2", *extra)
        self.assertEqual((code, got["blood"]["status"]), (1, "FAIL"))
        self.assertIn(note, " ".join(got["blood"]["notes"]))
        self.assertNotIn("wall_ms", got["blood"])
        return got["blood"]

    def test_gibiane_error_with_exit_0_fails(self):
        self.assert_fails(self.GOOD + "; echo '***** ERREUR [X] boom'",
                          "Gibiane error")

    def test_wrong_value_and_missing_value_fail(self):
        self.assert_fails("echo RESULT_A 1.1", "expected 1")
        self.assert_fails("true", "RESULT_A missing")

    def test_crash_fails(self):
        self.assert_fails("kill -SEGV $$", "crash")
        self.assert_fails("kill -SEGV $$", "crash", "--time-bin", "")

    def test_timeout_kills_the_process_group(self):
        pid = self.tmp / "pid"
        self.assert_fails(f"sleep 60 & echo $! >{pid}; wait", "timeout",
                          "--timeout", "0.5")
        stat = pathlib.Path(f"/proc/{pid.read_text().strip()}/stat")
        for _ in range(50):
            if not stat.exists() or stat.read_text().split()[2] == "Z":
                return
            time.sleep(0.1)
        self.fail("grandchild survived the timeout")

    def test_nan_fails_and_stays_strict_json(self):
        got = self.assert_fails("echo RESULT_A NaN", "RESULT_A=nan")
        self.assertEqual(got["max_rel_error"], "NaN")
        self.assertEqual(got["values"]["RESULT_A"], "NaN")

    def test_sha256_mismatch_runs_nothing(self):
        (self.tmp / "m/deck.dgibi").write_bytes(b"RESULT_A 2.0\n")
        log = self.tmp / "log"
        with contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as exit_:
                self.bench(self.script(f"echo x >>{log}"))
        self.assertEqual(exit_.exception.code, 2)
        self.assertIn("SHA256 mismatch", err.getvalue())
        self.assertFalse(log.exists())
        self.assertFalse((self.tmp / "out1").exists())

    def test_non_empty_out_dir_is_refused(self):
        (self.tmp / "out1").mkdir()
        (self.tmp / "out1/keep").write_text("mine")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exit_:
                self.bench(self.script(self.GOOD))
        self.assertEqual(exit_.exception.code, 2)
        self.assertEqual(os.listdir(self.tmp / "out1"), ["keep"])


class RealEngine(unittest.TestCase):
    def test_all_twelve_cases_pass(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            engine = os.environ.get("GIBIANE_BLOOD_CMD")
            if not engine:
                if not shutil.which("blood"):
                    self.skipTest("no GIBIANE_BLOOD_CMD and no blood compiler")
                engine = str(tmp / "gibiane-blood")
                subprocess.run(["blood", "build", "-o", engine], cwd=ROOT,
                               check=True, capture_output=True)
            (tmp / "oracle").mkdir()  # no Cast3M, whatever the host has
            run = subprocess.run(
                [sys.executable, "-B", ROOT / "scripts/run_perf_bench.py",
                 "--blood", engine, "--out-dir", tmp / "out"],
                capture_output=True, text=True,
                env=dict(os.environ, GIBIANE_BENCHMARK_ROOT=str(tmp / "oracle")))
            self.assertEqual(run.returncode, 2, run.stdout + run.stderr)
            report = json.loads((tmp / "out/bench.json").read_text())
            self.assertIs(report["oracle_verified"], False)
            self.assertEqual(len(report["cases"]), 12)
            for c in report["cases"]:
                blood = c["engines"]["blood"]
                self.assertEqual(blood["status"], "PASS",
                                 f"{c['id']}: {blood['notes']}")
                self.assertEqual(blood["wall_ms"]["n"], 5)
                if HAS_GNU_TIME:
                    self.assertLess(blood["peak_rss_kib"]["max"], 64 << 10)
                self.assertEqual(c["engines"]["cast3m"]["status"], "BLOCKED")
            order = report["convergence"][0]
            self.assertEqual((order["family"], order["status"]),
                             ("2d_bend", "PASS"))
            sys.stderr.write("\n" + (tmp / "out/bench_report.md").read_text())


if __name__ == "__main__":
    unittest.main()
