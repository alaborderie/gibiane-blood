"""Checks on the third-party permissive .dgibi corpus. Stdlib only:
    python3 -m unittest discover -s tests
These prove provenance, hashes, licenses and honest initial stages, not that
Cast3M accepts the files.
"""
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TP = ROOT / "corpus/third_party"
MANIFEST_PATH = TP / "manifest.json"
SCRIPT = ROOT / "scripts/fetch_third_party_corpus.py"
sys.path.insert(0, str(SCRIPT.parent))
sys.dont_write_bytecode = True
import fetch_third_party_corpus as ftp  # noqa: E402

ALLOWED = {"CC0-1.0", "MIT", "BSD-3-Clause", "CC-BY-4.0"}
MANIFEST = json.loads(MANIFEST_PATH.read_text())
SOURCES = {s["source_id"]: s for s in MANIFEST["sources"]}
CASES = MANIFEST["cases"]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ThirdPartyCorpus(unittest.TestCase):
    def test_schema_and_policy_no_fake_pass(self):
        self.assertEqual(MANIFEST["schema"], "gibiane-third-party-corpus/v1")
        policy = MANIFEST["policy"]
        self.assertIn("NEVER get PASS", policy["compatibility_rule"])
        self.assertIn("never", policy["compatibility_rule"].lower())
        self.assertEqual(set(policy["allowed_licenses"]), ALLOWED)
        self.assertEqual(len(SOURCES), 5)
        self.assertEqual(len(CASES), 13)
        self.assertEqual(MANIFEST["counts"]["dgibi_files"], 13)
        self.assertEqual(MANIFEST["counts"]["sources"], 5)
        self.assertEqual(MANIFEST["counts"]["licenses"], 5)
        self.assertEqual(len({c["id"] for c in CASES}), len(CASES))

    def test_every_case_file_and_hash(self):
        for c in CASES:
            with self.subTest(c["id"]):
                for key in ("id", "source_id", "license", "upstream_url",
                            "pinned_ref", "file", "sha256", "size_bytes",
                            "kind", "stages"):
                    self.assertIn(key, c)
                self.assertEqual(c["kind"], "third_party")
                self.assertIn(c["license"], ALLOWED)
                self.assertIn(c["source_id"], SOURCES)
                self.assertTrue(c["file"].startswith(
                    f"corpus/third_party/{c['source_id']}/"))
                self.assertTrue(c["file"].endswith(".dgibi"))
                self.assertTrue(c["upstream_url"].startswith("https://"))
                self.assertTrue(c["pinned_ref"])
                p = ROOT / c["file"]
                self.assertTrue(p.is_file(), c["file"])
                self.assertEqual(p.stat().st_size, c["size_bytes"])
                self.assertLessEqual(c["size_bytes"], 5 * 1024 * 1024)
                self.assertEqual(sha256(p), c["sha256"])

    def test_upstream_licenses_present_and_hashed(self):
        for sid, s in SOURCES.items():
            with self.subTest(sid):
                self.assertIn(s["license"], ALLOWED)
                self.assertIn(s["pinned_ref_kind"], ("commit_sha", "doi"))
                self.assertTrue(s["upstream_url"].startswith("https://"))
                self.assertTrue(s["license_url"].startswith("https://"))
                lf = ROOT / s["license_file"]
                self.assertTrue(lf.is_file(), s["license_file"])
                self.assertGreater(lf.stat().st_size, 0)
                self.assertEqual(sha256(lf), s["license_sha256"])
                if s["license"] == "CC-BY-4.0":
                    af = ROOT / s["attribution_file"]
                    self.assertTrue(af.is_file(), s["attribution_file"])
                    text = af.read_text()
                    self.assertIn(s["pinned_ref"], text)
                    self.assertIn("CC-BY-4.0", text)

    def test_all_stages_start_not_run_or_blocked(self):
        for c in CASES:
            with self.subTest(c["id"]):
                st = c["stages"]
                self.assertEqual(st["inventory"], "pass")
                for name in ("parse", "execute", "internal_assertions"):
                    self.assertEqual(st[name], "not_run")
                    self.assertNotEqual(st[name], "pass")
                self.assertEqual(st["oracle_numeric_compare"], "blocked")
                self.assertNotEqual(st["oracle_numeric_compare"], "pass")

    def test_skipped_entries_have_reasons(self):
        for sk in MANIFEST["skipped"]:
            with self.subTest(sk.get("upstream_path")):
                self.assertIn(sk["source_id"], SOURCES)
                self.assertTrue(sk["upstream_path"])
                self.assertTrue(sk["reason"])
                self.assertTrue(
                    "exceeds" in sk["reason"] or "binary" in sk["reason"])
        self.assertTrue(any("binary" in sk["reason"]
                            for sk in MANIFEST["skipped"]))

    def test_verify_cli_offline_passes(self):
        r = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--verify"],
            capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("verified", r.stdout)


class VerifyRejectsUnsafeManifests(unittest.TestCase):
    def copy_tree(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        shutil.copytree(TP, root / "corpus/third_party")
        return root

    def load(self, root):
        return json.loads(
            (root / "corpus/third_party/manifest.json").read_text())

    def save(self, root, manifest):
        (root / "corpus/third_party/manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    def test_traversal_and_absolute_paths_rejected(self):
        for bad in ("../outside.dgibi", "/etc/passwd",
                    "corpus/third_party/../../escape.dgibi"):
            with self.subTest(path=bad):
                root = self.copy_tree()
                m = self.load(root)
                m["cases"][0]["file"] = bad
                self.save(root, m)
                errs = ftp.verify(root)
                self.assertTrue(errs)
                self.assertTrue(any("unsafe file path" in e for e in errs),
                                errs)

    def test_symlink_escape_rejected(self):
        root = self.copy_tree()
        outside_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(outside_tmp.cleanup)
        m = self.load(root)
        case_file = root / m["cases"][0]["file"]
        outside = pathlib.Path(outside_tmp.name) / "outside.dgibi"
        outside.write_bytes(case_file.read_bytes())
        case_file.unlink()
        case_file.symlink_to(outside)
        errs = ftp.verify(root)
        self.assertTrue(errs)
        self.assertTrue(any("unsafe file path" in e for e in errs), errs)

    def test_case_reassigned_to_other_source_rejected(self):
        mit_sha = "bb2d7328ebc7c971689d15d48619be124cd66f9a"
        for forge_url in (False, True):
            with self.subTest(forge_url=forge_url):
                root = self.copy_tree()
                m = self.load(root)
                case = next(c for c in m["cases"]
                            if c["source_id"] == "fz-cast3m")
                case["source_id"] = "dem-crack-surface-mesher"
                case["license"] = "MIT"
                case["pinned_ref"] = mit_sha
                if forge_url:
                    case["upstream_url"] = (
                        "https://raw.githubusercontent.com/onajjar/"
                        f"dem-crack-surface-mesher/{mit_sha}/"
                        "examples/Cast3m/outvar.dgibi")
                self.save(root, m)
                errs = ftp.verify(root)
                self.assertTrue(errs)
                self.assertTrue(any(
                    "not inside declared source_id directory" in e
                    for e in errs), errs)
                if not forge_url:
                    self.assertTrue(any(
                        "does not match pinned source" in e
                        for e in errs), errs)

    def test_symlinked_source_directory_rejected(self):
        root = self.copy_tree()
        mit_dir = root / "corpus/third_party/dem-crack-surface-mesher"
        bsd_dir = root / "corpus/third_party/fz-cast3m"
        shutil.rmtree(mit_dir)
        mit_dir.symlink_to(bsd_dir)
        errs = ftp.verify(root)
        self.assertTrue(errs)
        self.assertTrue(any("symlink rejected" in e for e in errs), errs)

    def test_bsd_source_relabelled_mit_rejected(self):
        root = self.copy_tree()
        m = self.load(root)
        for s in m["sources"]:
            if s["source_id"] == "fz-cast3m":
                s["license"] = "MIT"
        for c in m["cases"]:
            if c["source_id"] == "fz-cast3m":
                c["license"] = "MIT"
        self.save(root, m)
        errs = ftp.verify(root)
        self.assertTrue(errs)
        self.assertTrue(any(
            "fz-cast3m" in e and "BSD-3-Clause" in e and "MIT" in e
            for e in errs), errs)

    def test_cc_by_missing_or_empty_attribution_rejected(self):
        for mode in ("missing", "empty", "no-creator-or-doi"):
            with self.subTest(mode=mode):
                root = self.copy_tree()
                notice = (root / "corpus/third_party/zenodo-16934400/"
                          "NOTICE.txt")
                if mode == "missing":
                    notice.unlink()
                elif mode == "empty":
                    notice.write_text("")
                else:
                    notice.write_text("Upstream: https://zenodo.org\n"
                                      "License: CC-BY-4.0\n")
                errs = ftp.verify(root)
                self.assertTrue(errs)
                self.assertTrue(any("zenodo-16934400" in e for e in errs),
                                errs)
                if mode == "no-creator-or-doi":
                    self.assertTrue(any("missing DOI" in e for e in errs), errs)
                    self.assertTrue(any("missing creator" in e for e in errs),
                                    errs)


if __name__ == "__main__":
    unittest.main()
