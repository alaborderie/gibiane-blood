"""The sweep runner against mock engines. Stdlib only:
    python3 -m unittest tests/test_third_party_sweep.py -v
"""
import contextlib
import hashlib
import io
import json
import os
import pathlib
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness"))
sys.dont_write_bytecode = True
import run_third_party_sweep as sweep  # noqa: E402

# The first line of the input tells the mock engine what to do.
ENGINE = r'''
import os, signal, subprocess, sys, time
args = sys.argv[1:]
if args == ["--version"]:
    sys.stdout.buffer.write(b"mock \xe9 1.0\n"); sys.exit(0)
parse = args[0] == "--parse-only"
mode = open(args[-1], "rb").readline().strip().decode()
if mode == "erreur":
    print(" ***** ERREUR  5 ***** dans l'operateur LIRE"); sys.exit(0)
if mode == "erreur_stderr":
    sys.stderr.write("***** ERREUR 7\n"); sys.exit(0)
if mode == "segv":
    os.kill(os.getpid(), signal.SIGSEGV)
if mode == "exit139":
    sys.exit(139)
if mode == "hang":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(os.environ["MOCK_PIDFILE"], "w").write(str(child.pid))
    time.sleep(60)
if mode == "latin1":
    sys.stdout.buffer.write(b"caf\xe9 \xff\n***** ERREUR \xe9\xff\n")
    sys.stderr.buffer.write(b"\xff\x00\xe9"); sys.exit(1)
if mode == "old" and parse:
    sys.stderr.write("usage : gibiane-blood SCRIPT.dgibi | --version\n")
    sys.exit(2)
if mode == "diag_flag" and parse:
    print("***** ERREUR invalid token --parse-only"); sys.exit(0)
if mode == "diag_usage" and parse:
    print("***** ERREUR 1\nusage: engine FILE"); sys.exit(2)
if mode == "syntax_flag" and parse:
    sys.stderr.write("syntax error during --parse-only\n"); sys.exit(2)
if mode == "warned" and parse:
    print("unrecognized option '--parse-only', ignored"); sys.exit(0)
if mode == "flag_first" and parse:
    print("--parse-only: unknown option"); sys.exit(0)
if mode == "unexpected" and parse:
    print("error: unexpected argument '--parse-only' found"); sys.exit(0)
if mode == "longer_flag" and parse:
    print("unknown option --parse-only-extra"); sys.exit(2)
if mode == "erreur_139":
    print("***** ERREUR 1"); sys.exit(139)
if mode == "argparse" and parse:
    print("error: unrecognized arguments: --parse-only"); sys.exit(2)
if mode == "junk" and not parse:
    open("junk.vtk", "w").write("x"); os.mkdir("sub")
    open("sub/more.sauv", "w").write("y")
if mode == "nonzero" and not parse:
    sys.exit(3)
'''


def alive(pid):
    """A killed process may linger as a zombie until its reaper runs."""
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


class Sweep(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = pathlib.Path(d.name).resolve()
        engine = self.tmp / "engine.py"
        engine.write_text(ENGINE)
        self.blood = shlex.join([sys.executable, str(engine)])
        self.runs = 0

    def manifest(self, *modes, root=None):
        root = root or self.tmp / "repo"
        root.mkdir(exist_ok=True)
        cases = []
        for mode in modes:
            data = f"{mode}\nFIN ;\n".encode()
            (root / f"{mode}.dgibi").write_bytes(data)
            cases.append({"id": mode, "file": f"{mode}.dgibi", "license": "MIT",
                          "sha256": hashlib.sha256(data).hexdigest()})
        path = root / "manifest.json"
        path.write_text(json.dumps(
            {"schema": "gibiane-third-party-corpus/v1", "cases": cases}))
        return path

    def run_sweep(self, manifest, *extra, blood=True):
        self.runs += 1
        self.out = self.tmp / f"out{self.runs}"
        args = ["--third-party-manifest", str(manifest), "--out-dir",
                str(self.out), *extra]
        if blood:
            args += ["--blood", self.blood]
        with contextlib.redirect_stdout(io.StringIO()):
            code = sweep.main(args)
        report = json.loads(
            (self.out / "third_party_sweep.json").read_text("utf-8"),
            parse_constant=self.fail)
        return code, report, {c["id"]: c for c in report["cases"]}

    def statuses(self, case):
        return (case["tier_2_syntax_parse"]["status"],
                case["tier_3_execution"]["status"])

    def test_clean_run_never_claims_tier_4_or_5(self):
        code, report, cases = self.run_sweep(self.manifest("ok"))
        self.assertEqual(code, 0)
        self.assertEqual(self.statuses(cases["ok"]), ("PASS", "EXECUTED_NO_ERROR"))
        self.assertEqual(cases["ok"]["tier_4_internal_assertions"], "not_measured")
        self.assertEqual(cases["ok"]["tier_5_oracle_numeric_compare"], "blocked")
        summary = report["summary"]["third_party"]
        self.assertEqual(summary["tier_4_internal_assertions"], "not_measured")
        self.assertEqual(summary["tier_5_oracle_numeric_compare"], "blocked")
        self.assertIn("NEVER", report["policy"])
        self.assertGreater(cases["ok"]["tier_3_execution"]["peak_rss_kib"], 0)
        self.assertTrue((self.out / "third_party_sweep.md").is_file())

    def test_diagnostic_beats_exit_0_on_either_stream(self):
        _, _, cases = self.run_sweep(self.manifest("erreur", "erreur_stderr"))
        for case in cases.values():
            self.assertEqual(self.statuses(case), ("FAIL", "GIBIANE_ERROR"))
            self.assertIn("***** ERREUR",
                          case["tier_3_execution"]["first_error_line"])

    def test_crash_by_signal_or_wrapper_exit(self):
        code, _, cases = self.run_sweep(self.manifest("segv", "exit139"))
        self.assertEqual(code, 0)
        for case in cases.values():
            self.assertEqual(self.statuses(case), ("CRASH", "CRASH"))

    def test_nonzero_exit_without_diagnostic(self):
        _, _, cases = self.run_sweep(self.manifest("nonzero"))
        self.assertEqual(self.statuses(cases["nonzero"]),
                         ("PASS", "NONZERO_EXIT"))

    def test_timeout_kills_the_process_group(self):
        pidfile = self.tmp / "pid"
        with mock.patch.dict(os.environ, MOCK_PIDFILE=str(pidfile)):
            _, _, cases = self.run_sweep(self.manifest("hang"),
                                         "--timeout", "1")
        self.assertEqual(self.statuses(cases["hang"]), ("TIMEOUT", "TIMEOUT"))
        child = int(pidfile.read_text())
        deadline = time.monotonic() + 5
        while alive(child) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(alive(child), "grandchild survived the timeout")

    def test_invalid_utf8_is_archived_byte_for_byte(self):
        _, report, cases = self.run_sweep(self.manifest("latin1"))
        for name in ("parse", "exec"):
            raw = self.out / "raw/latin1"
            self.assertEqual((raw / f"{name}.out").read_bytes(),
                             b"caf\xe9 \xff\n***** ERREUR \xe9\xff\n")
            self.assertEqual((raw / f"{name}.err").read_bytes(), b"\xff\x00\xe9")
        self.assertIn("\ufffd", report["engine"]["version"])
        self.assertIn("***** ERREUR",
                      cases["latin1"]["tier_2_syntax_parse"]["first_error_line"])

    def test_missing_parse_only_is_never_a_pass(self):
        manifest = self.manifest("old", "argparse")
        code, _, cases = self.run_sweep(manifest)
        self.assertEqual(code, 0)
        for case in cases.values():
            self.assertEqual(self.statuses(case),
                             ("UNSUPPORTED_FLAG", "EXECUTED_NO_ERROR"))
        self.assertEqual(self.run_sweep(manifest, "--strict-parse")[0], 1)

    def test_parse_errors_that_name_the_flag_are_not_unsupported(self):
        modes = ("diag_flag", "diag_usage", "syntax_flag", "warned")
        _, _, cases = self.run_sweep(self.manifest(*modes), "--skip-exec")
        for mode in modes:
            self.assertEqual(self.statuses(cases[mode])[0], "FAIL", mode)

    def test_rejection_wording_order_and_exact_flag_name(self):
        modes = ("flag_first", "unexpected", "longer_flag")
        _, _, cases = self.run_sweep(self.manifest(*modes), "--skip-exec")
        for mode in modes:
            self.assertEqual(self.statuses(cases[mode])[0], "FAIL", mode)

    def test_crash_outranks_a_printed_diagnostic_on_purpose(self):
        # A crash is strictly worse than a Gibiane error: report the crash.
        _, _, cases = self.run_sweep(self.manifest("erreur_139"))
        self.assertEqual(self.statuses(cases["erreur_139"]), ("CRASH", "CRASH"))
        self.assertEqual(
            cases["erreur_139"]["tier_3_execution"]["first_error_line"],
            "***** ERREUR 1")

    def test_timeout_must_be_finite_and_bounded(self):
        manifest = self.manifest("ok")
        for value in ("inf", "nan", "0", "-1", "86401", "1e300"):
            with self.subTest(value), mock.patch.object(
                    sweep.subprocess, "Popen") as popen, \
                    contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    self.run_sweep(manifest, "--timeout", value)
                self.assertEqual(caught.exception.code, 2)
                popen.assert_not_called()

    def test_external_manifests_cannot_leave_their_root(self):
        data = b"ok\n"
        sha = hashlib.sha256(data).hexdigest()
        (self.tmp / "outside.dgibi").write_bytes(data)
        (self.tmp / "above.dgibi").write_bytes(data)
        ext = self.tmp / "ext"
        ext.mkdir()
        (ext / "link.dgibi").symlink_to(self.tmp / "outside.dgibi")
        entries = [{"id": "link", "sha256": sha, "name": "link.dgibi"},
                   # Only an ancestor directory has it.
                   {"id": "above", "sha256": sha, "name": "above.dgibi"}]

        def cases_of(key):
            return [{"id": e["id"], "sha256": sha, key: e["name"],
                     "license": "MIT"} for e in entries]

        v1 = {"schema_version": 1, "corpus_version": "v1",
              "cases": cases_of("path")}
        layouts = {
            "third": {"schema": "gibiane-third-party-corpus/v1",
                      "cases": cases_of("file")},
            "analytical": {"schema": "gibiane-corpus/v1",
                           "cases": cases_of("file")},
            "bare": v1,
            "recorded": {"source": str(ext), "corpus": v1},
        }
        for name, body in layouts.items():
            with self.subTest(name):
                path = (self.tmp if name == "recorded" else ext) / f"{name}.json"
                path.write_text(json.dumps(body))
                code, _, cases = self.run_sweep(path)
                self.assertEqual(code, 2)
                for case in cases.values():
                    self.assertEqual(case["tier_1_inventory"]["status"],
                                     "INTEGRITY_ERROR", case["id"])
                    self.assertEqual(self.statuses(case),
                                     ("NOT_RUN", "NOT_RUN"))

    def test_external_repo_copy_resolves_from_the_folder_above_corpus(self):
        copy = self.tmp / "copy"
        folder = copy / "corpus/third_party"
        folder.mkdir(parents=True)
        (folder / "a.dgibi").write_bytes(b"ok\n")
        (folder / "manifest.json").write_text(json.dumps({
            "schema": "gibiane-third-party-corpus/v1", "cases": [{
                "id": "a", "license": "MIT",
                "file": "corpus/third_party/a.dgibi",
                "sha256": hashlib.sha256(b"ok\n").hexdigest()}]}))
        code, _, cases = self.run_sweep(folder / "manifest.json")
        self.assertEqual((code, self.statuses(cases["a"])[0]), (0, "PASS"))

    def test_skip_exec(self):
        _, _, cases = self.run_sweep(self.manifest("ok"), "--skip-exec")
        self.assertEqual(self.statuses(cases["ok"]), ("PASS", "NOT_RUN"))
        self.assertFalse((self.out / "raw/ok/exec.out").exists())

    def test_hash_mismatch_and_missing_file_exit_2(self):
        manifest = self.manifest("ok", "changed", "gone")
        (manifest.parent / "changed.dgibi").write_bytes(b"ok\nother ;\n")
        (manifest.parent / "gone.dgibi").unlink()
        code, _, cases = self.run_sweep(manifest)
        self.assertEqual(code, 2)
        for name in ("changed", "gone"):
            self.assertEqual(cases[name]["tier_1_inventory"]["status"],
                             "INTEGRITY_ERROR")
            self.assertEqual(self.statuses(cases[name]), ("NOT_RUN", "NOT_RUN"))
            self.assertFalse((self.out / "raw" / name).exists())
        self.assertEqual(self.statuses(cases["ok"])[0], "PASS")

    def test_symlink_and_dotdot_escapes_are_rejected(self):
        repo = self.tmp / "repo"
        manifest = self.manifest("link", "up", root=repo)
        outside = self.tmp / "outside.dgibi"
        (repo / "link.dgibi").rename(outside)
        (repo / "link.dgibi").symlink_to(outside)
        data = json.loads(manifest.read_text())
        (repo / "up.dgibi").rename(self.tmp / "up.dgibi")
        data["cases"][1]["file"] = "../up.dgibi"
        manifest.write_text(json.dumps(data))
        with mock.patch.object(sweep, "ROOT", repo):
            code, _, cases = self.run_sweep(manifest)
        self.assertEqual(code, 2)
        for case in cases.values():
            self.assertEqual(case["tier_1_inventory"]["status"],
                             "INTEGRITY_ERROR")

    def test_unreadable_manifest_and_missing_engine_exit_2(self):
        bad = self.tmp / "bad.json"
        bad.write_text("{")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sweep.main(["--third-party-manifest", str(bad)]), 2)
            self.assertEqual(sweep.main([
                "--third-party-manifest", str(self.manifest("ok")),
                "--blood", str(self.tmp / "no-such-engine")]), 2)

    def test_extra_manifest_formats_stay_separate(self):
        third = self.manifest("ok")
        data = b"ok\n"
        sha = hashlib.sha256(data).hexdigest()
        shared = self.tmp / "shared"
        shared.mkdir()
        (shared / "a.dgibi").write_bytes(data)
        recorded = self.tmp / "recorded.json"
        recorded.write_text(json.dumps({"source": str(shared), "corpus": {
            "schema_version": 1, "corpus_version": "v1",
            "cases": [{"id": "ok", "path": "a.dgibi", "sha256": sha}]}}))
        code, report, cases = self.run_sweep(
            third, "--extra-manifest", str(recorded))
        self.assertEqual(code, 0)
        self.assertEqual(sorted(cases), ["m2.ok", "ok"])
        self.assertEqual(report["summary"]["third_party"]["cases"], 1)
        self.assertEqual(report["summary"]["extra_corpora"]["cases"], 1)
        self.assertEqual([m["schema"] for m in report["manifests"]],
                         ["gibiane-third-party-corpus/v1", "corpus-v1"])

    def test_all_corpora_includes_advanced_manifest(self):
        repo = self.tmp / "repo-copy"
        shutil.copytree(ROOT / "corpus", repo / "corpus")
        shared = repo / "corpus/shared_corpus_manifest.json"
        source = pathlib.Path(
            json.loads(shared.read_text())["source"]).expanduser()
        if not source.is_dir():
            shared.unlink()
        def run_and_check(expected):
            code, report, cases = self.run_sweep(
                repo / "corpus/third_party/manifest.json",
                "--all-corpora", blood=False)
            self.assertEqual(code, 0)
            self.assertEqual(len(cases), expected)
            self.assertEqual(len(report["cases"]), expected)
            paths = [m["path"] for m in report["manifests"]]
            advanced = "corpus/advanced/manifest.json"
            self.assertIn(advanced, paths)
            self.assertEqual(
                paths.index(advanced),
                paths.index("corpus/extended/manifest.json") + 1)
            self.assertEqual(
                next(m for m in report["manifests"]
                     if m["path"] == advanced)["case_count"], 14)
            self.assertEqual(
                sum(m["case_count"] for m in report["manifests"]), expected)
            for case in report["cases"]:
                self.assertEqual(
                    case["tier_1_inventory"]["status"], "PASS", case["id"])
            raw_ids = []
            for m in report["manifests"]:
                _, loaded = sweep.load_manifest(repo / m["path"])
                raw_ids += [c["id"] for c in loaded]
            self.assertEqual(len(raw_ids), expected)
            self.assertEqual(len(cases), expected)
            _, advanced_cases = sweep.load_manifest(repo / advanced)
            for case in advanced_cases:
                self.assertIn(case["id"], cases)

        with mock.patch.object(sweep, "ROOT", repo):
            if shared.exists():
                with self.subTest(expected=80):
                    run_and_check(80)
                shared.unlink()
            with self.subTest(expected=77):
                run_and_check(77)

    def test_files_created_stay_in_the_temporary_cwd(self):
        before = sorted(os.listdir(ROOT))
        cwd = self.tmp / "caller"
        cwd.mkdir()
        previous = os.getcwd()
        os.chdir(cwd)
        self.addCleanup(os.chdir, previous)
        _, _, cases = self.run_sweep(self.manifest("junk"))
        self.assertEqual(cases["junk"]["tier_3_execution"]["files_created"], 2)
        self.assertEqual(cases["junk"]["tier_2_syntax_parse"]["files_created"], 0)
        self.assertEqual(os.listdir(cwd), [])
        self.assertEqual(sorted(os.listdir(ROOT)), before)
        self.assertEqual(list(self.out.rglob("junk.vtk")), [])

    def test_real_third_party_corpus(self):
        built = ROOT / "build/gibiane-blood"
        if built.is_file():
            self.blood = str(built)
        code, report, cases = self.run_sweep(
            ROOT / "corpus/third_party/manifest.json")
        self.assertEqual(code, 0)
        self.assertEqual(len(cases), 13)
        for case in cases.values():
            self.assertEqual(case["tier_1_inventory"]["status"], "PASS")
            self.assertNotIn("NOT_RUN", self.statuses(case))
            self.assertEqual(case["tier_5_oracle_numeric_compare"], "blocked")


if __name__ == "__main__":
    unittest.main()
