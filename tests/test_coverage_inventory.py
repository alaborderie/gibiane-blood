"""Behaviour of scripts/check_coverage_inventory.py.

Run with: python3 -m unittest tests/test_coverage_inventory.py -v
"""
import importlib.util
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_coverage_inventory.py"
SHA = "a" * 64
MAPPER = REPO / "inventory" / "map_evidence.py"
RUNS = [pathlib.PurePosixPath(pin["summary"]).parent for pin in json.loads(
    (REPO / "inventory" / "gibiane_coverage.json").read_text(
        encoding="utf-8"))["evidence_runs"]]


def run_script(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True, text=True)


def fixture_root(tmp):
    root = pathlib.Path(tmp) / "repo"
    for rel in ["inventory", "corpus", *RUNS]:
        shutil.copytree(REPO / rel, root / rel)
    return root


def load_coverage(root):
    return json.loads(
        (root / "inventory" / "gibiane_coverage.json").read_text(encoding="utf-8"))


def save_coverage(root, data):
    (root / "inventory" / "gibiane_coverage.json").write_text(
        json.dumps(data), encoding="utf-8")


def load_meta(root):
    return json.loads(
        (root / "inventory" / "dgibi_catalog_meta.json").read_text(encoding="utf-8"))


def save_meta(root, data):
    (root / "inventory" / "dgibi_catalog_meta.json").write_text(
        json.dumps(data), encoding="utf-8")


def put_file(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def passing_case(case_id, **overrides):
    """Synthetic fixture, never evidence: a real Blood record whose runs are
    copied to Cast3M, as agreement would look."""
    summary = json.loads(
        (REPO / RUNS[0] / "summary.json").read_text("utf-8"))
    record = next(c for c in summary["cases"] if c["id"] == case_id)
    record["runs"]["cast3m"] = json.loads(json.dumps(record["runs"]["blood"]))
    record["status"] = dict.fromkeys(record["status"], "PASS")
    record["status"].update(overrides)
    return record


def put_raw(root, case_id, folder="evidence"):
    """The raw outputs beside a synthetic summary, Cast3M's copied from Blood's."""
    for path in (REPO / RUNS[0] / case_id).glob("blood-*"):
        for engine in ("blood", "cast3m"):
            put_file(root, f"{folder}/{case_id}/"
                     f"{path.name.replace('blood', engine)}",
                     path.read_text("utf-8"))


def installed_manifest(launcher=SHA, **overrides):
    """Synthetic fixture with the fields scripts/install_cast3m.sh writes."""
    manifest = {
        "version": "25", "archive_sha256": "c" * 64,
        "launcher": "/opt/cast3m/bin/castem25", "launcher_sha256": launcher,
        "release": "/opt/cast3m", "release_sha256": "d" * 64,
        "installed_at": "2026-12-01T00:00:00Z"}
    manifest.update(overrides)
    return manifest


def harness_summary(cases, verified=True, launcher=SHA, **overrides):
    """Synthetic fixture with the fields harness/run_suite.py writes."""
    summary = {
        "schema": "gibiane-evidence/v1",
        "created": "2026-12-02T00:00:00+00:00",
        "repeats": 3,
        "engines": {"cast3m": {"launcher_sha256": launcher}},
        "proof_tiers": {"cast3m_numerical_comparison": {
            "oracle_verified": verified}},
        "cases": cases,
    }
    summary.update(overrides)
    return summary


def put_valid_oracle(root, launcher=SHA):
    put_file(root, "oracle/oracle-manifest.json",
             json.dumps(installed_manifest(launcher)))


def put_valid_summary(root, cases=None, summary_overrides=None):
    cases = cases if cases is not None else [passing_case("axial_bar")]
    for record in cases:
        put_raw(root, record["id"])
    summary = harness_summary(cases)
    summary.update(summary_overrides or {})
    put_file(root, "evidence/summary.json", json.dumps(summary))


def make_passed(root, cases=("axial_bar",), evidence=("evidence/summary.json",)):
    data = load_coverage(root)
    item = ledger_and_items(data)[1]["operators/EXTR"]
    item.pop("reason", None)
    item["status"] = "passed"
    item["cases"] = list(cases)
    item["evidence"] = list(evidence)
    save_coverage(root, data)
    return data, item


class CoverageInventoryTest(unittest.TestCase):
    def test_current_repo_passes_with_expected_counts(self):
        result = run_script(REPO, "--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(
            "373 items (0 passed, 0 failed, 248 blocked, 125 untested)",
            result.stdout)

    def test_dropping_items_below_minimum_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            data = load_coverage(root)
            data["domains"][0]["items"].pop()
            save_coverage(root, data)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("below minimum 373", result.stderr)

    def test_passed_item_requires_valid_evidence(self):
        for case in ("missing", "empty", "traversal", "missing_file"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                data = load_coverage(root)
                item = data["domains"][0]["items"][0]
                item["status"] = "passed"
                item["cases"] = ["axial_bar"]
                item.pop("evidence", None)
                if case == "empty":
                    item["evidence"] = []
                elif case == "traversal":
                    (root.parent / "outside.txt").write_text("outside", encoding="utf-8")
                    item["evidence"] = ["../outside.txt"]
                elif case == "missing_file":
                    item["evidence"] = ["evidence/does-not-exist.json"]
                save_coverage(root, data)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("evidence", result.stderr)

    def test_verified_oracle_evidence_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root, cases=[
                passing_case("axial_bar"), passing_case("cantilever_beam")])
            make_passed(root, cases=("axial_bar", "cantilever_beam"))
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 0, result.stderr)

    # Finding 1 regression: non-JSON evidence cannot satisfy passed.
    def test_non_json_only_evidence_rejected_for_passed_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_file(root, "evidence/e.txt", "FAIL")
            make_passed(root, evidence=("evidence/e.txt",))
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("valid JSON evidence summary", result.stderr)

    def test_non_json_artifact_may_accompany_verified_json_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root)
            put_file(root, "evidence/raw.txt", "FAIL")
            make_passed(root, evidence=("evidence/raw.txt", "evidence/summary.json"))
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 0, result.stderr)

    # Finding 2 regression: verified manifest is mandatory for any passed item.
    def test_passed_item_rejected_without_verified_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_summary(root)
            make_passed(root)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("oracle-manifest", result.stderr)

    def test_passed_item_oracle_summary_must_be_verified_and_match_manifest(self):
        sha_b = "b" * 64
        cases = [passing_case("axial_bar")]
        good = harness_summary(cases)
        scenarios = {
            "unverified_summary": (
                harness_summary(cases, verified=False), installed_manifest()),
            "top_level_flags_only": (
                {"oracle_verified": True, "launcher_sha256": SHA,
                 "cases": cases}, installed_manifest()),
            "missing_launcher": (
                harness_summary(cases, launcher=None), installed_manifest()),
            "manifest_mismatch": (
                harness_summary(cases, launcher=sha_b), installed_manifest()),
            "second_launcher": (
                harness_summary(cases, oracle_launcher_sha256=sha_b),
                installed_manifest()),
            "run_before_install": (
                harness_summary(cases, created="2026-11-30T00:00:00+00:00"),
                installed_manifest()),
            "blocked_manifest": (
                good, {"schema": 1, "status": "BLOCKED", "reason": "none"}),
            "incomplete_manifest": (
                good, installed_manifest(version="unknown")),
        }
        for name, (summary, manifest) in scenarios.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                put_file(root, "evidence/summary.json", json.dumps(summary))
                put_file(root, "oracle/oracle-manifest.json", json.dumps(manifest))
                make_passed(root)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(
                    "oracle-manifest.json:" if name.endswith("_manifest")
                    else "summary.json", result.stderr)

    def test_explicit_oracle_manifest_flag_enables_passed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_summary(root)
            make_passed(root)
            external = pathlib.Path(tmp) / "external-manifest.json"
            external.write_text(
                json.dumps(installed_manifest()), encoding="utf-8")
            failed = run_script(root, "--check")
            self.assertEqual(failed.returncode, 1)
            result = run_script(root, "--check", "--oracle-manifest", str(external))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_root_oracle_manifest_location_is_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_summary(root)
            put_file(root, "oracle-manifest.json",
                     json.dumps(installed_manifest()))
            make_passed(root)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 0, result.stderr)

    # Finding 3 regression: cited case outcomes must PASS.
    def test_passed_item_rejects_failed_or_blocked_case_outcomes(self):
        for outcome in ("FAIL", "BLOCKED"):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                put_valid_oracle(root)
                put_valid_summary(root, cases=[
                    passing_case("axial_bar", blood_vs_cast3m=outcome)])
                make_passed(root)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("blood_vs_cast3m", result.stderr)

    def test_passed_item_rejects_missing_or_empty_cases_and_missing_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root)
            data, item = make_passed(root)
            item["cases"] = []
            save_coverage(root, data)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("non-empty 'cases'", result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root, cases=[passing_case("axial_bar")])
            make_passed(root, cases=("axial_bar", "cantilever_beam"))
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("case 'cantilever_beam' missing", result.stderr)

    def test_passed_item_rejects_auxiliary_fail_or_blocked(self):
        for key, outcome in (("blood_vs_analytical", "FAIL"),
                             ("cast3m_vs_analytical", "BLOCKED")):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                put_valid_oracle(root)
                put_valid_summary(root, cases=[
                    passing_case("axial_bar", **{key: outcome})])
                make_passed(root)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(key, result.stderr)

    def test_blocked_item_requires_reason(self):
        for case in ("missing", "empty"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                data = load_coverage(root)
                item = data["domains"][0]["items"][0]
                self.assertEqual(item["status"], "blocked")
                if case == "missing":
                    item.pop("reason", None)
                else:
                    item["reason"] = "   "
                save_coverage(root, data)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("without a non-empty reason", result.stderr)

    def test_duplicate_item_and_invalid_status_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            data = load_coverage(root)
            items = data["domains"][0]["items"]
            items.append(dict(items[0]))
            save_coverage(root, data)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("duplicate item", result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            data = load_coverage(root)
            data["domains"][0]["items"][0]["status"] = "excluded"
            save_coverage(root, data)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("invalid status", result.stderr)

    # Finding 4 regression: summed totals are rejected anywhere in metadata.
    def test_meta_rejects_combined_total_note_and_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            meta = load_meta(root)
            meta["reference_counts"]["reconciliation_note"] = (
                "Combined total: 4,335 across all sources")
            save_meta(root, meta)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("combined total", result.stderr.lower())

        for value in (4335, "4,335", "4 335"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["local_catalog_v1"]["source_rights"]["statement"] = (
                    f"combined: {value}")
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1)
                self.assertIn("forbidden combined total", result.stderr)

    def test_meta_rejects_nested_sum_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            meta = load_meta(root)
            meta["local_catalog_v1"]["reference_counts"]["summed_total"] = 4335
            save_meta(root, meta)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("forbidden summed-total key", result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            meta = load_meta(root)
            meta["local_catalog_v1"]["reference_counts"]["nested"] = {"sum": 1}
            save_meta(root, meta)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("forbidden summed-total key", result.stderr)

    def test_meta_rejects_nested_aggregate_keys_uniformly(self):
        forbidden_keys = (
            "grand_total", "combined_total", "summed_total", "cumulative_total",
            "total_combined", "merged_total", "sum_total", "sum",
            "aggregate_total", "grand_sum", "total",
        )
        for key in forbidden_keys:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["local_catalog_v1"]["reference_counts"]["nested"] = {
                    "deeper": {key: 4334}}
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("forbidden", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_meta_rejects_combined_total_claim_after_negated_sentence(self):
        for separator in (".", ";", "!", "?", ","):
            with self.subTest(separator=separator), \
                    tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["reference_counts"]["reconciliation_note"] = (
                    f"No overlap{separator} Combined total is 4334.")
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("combined total", result.stderr.lower())

    def test_meta_rejects_cross_newline_comma_and_colon_total_claims(self):
        notes = (
            "Combined\ntotal is 4334.",
            "No overlap, combined total is 4334.",
            "No overlap: combined total is 4334.",
        )
        for note in notes:
            with self.subTest(note=note), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["reference_counts"]["reconciliation_note"] = note
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("combined total", result.stderr.lower())
                self.assertNotIn("Traceback", result.stderr)

    def test_meta_rejects_all_cross_clause_and_newline_total_claims(self):
        notes = (
            "Combined\ntotal is 4334.",
            "No overlap\n Combined total is 4334.",
            "No overlap. Combined total is 4334.",
            "No overlap, combined total is 4334.",
            "No overlap: combined total is 4334.",
            "No overlap; combined total is 4334.",
        )
        for note in notes:
            with self.subTest(note=note), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["reference_counts"]["reconciliation_note"] = note
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("combined total", result.stderr.lower())
                self.assertNotIn("Traceback", result.stderr)

    def test_meta_rejects_optional_group_total_phrases(self):
        notes = (
            "Sum of sources is 4334.",
            "Total across all references is 4334.",
        )
        for note in notes:
            with self.subTest(note=note), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["reference_counts"]["reconciliation_note"] = note
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("combined total", result.stderr.lower())
                self.assertNotIn("Traceback", result.stderr)

    def test_meta_accepts_negated_combined_total_phrases(self):
        notes = (
            "No combined total is defined.",
            "Without a combined total.",
        )
        for note in notes:
            with self.subTest(note=note), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                meta["reference_counts"]["reconciliation_note"] = note
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_meta_rejects_summed_total_defined_and_inconsistent_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            meta = load_meta(root)
            meta["reference_counts"]["summed_total_defined"] = True
            save_meta(root, meta)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("summed_total_defined", result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            meta = load_meta(root)
            meta["local_catalog_v1"]["verification_stages"]["counts"][
                "inventory"]["blocked"] = 1299
            save_meta(root, meta)
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1)
            self.assertIn("counts sum to 1299", result.stderr)

    # Finding 5 regression: malformed types fail cleanly, never traceback.
    def test_malformed_meta_types_fail_without_traceback(self):
        mutations = {
            "stage_order_unhashable": lambda m: m["local_catalog_v1"][
                "verification_stages"].update(stage_order=[[]]),
            "stage_order_dict": lambda m: m["local_catalog_v1"][
                "verification_stages"].update(stage_order=[{}]),
            "stage_counts_list": lambda m: m["local_catalog_v1"][
                "verification_stages"]["counts"].update(inventory=[]),
            "reference_sources_string": lambda m: m["reference_counts"].update(
                sources="not-a-list"),
            "casing_audit_list": lambda m: m["local_catalog_v1"].update(
                casing_audit=[]),
            "local_count_list": lambda m: m["local_catalog_v1"].update(
                count=[]),
        }
        for name, mutate in mutations.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                meta = load_meta(root)
                mutate(meta)
                save_meta(root, meta)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertNotIn("Traceback", result.stderr)

    def test_render_is_deterministic_and_keeps_denominators_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_a = pathlib.Path(tmp) / "a.md"
            out_b = pathlib.Path(tmp) / "nested" / "b.md"
            first = run_script(REPO, "--render", str(out_a))
            second = run_script(REPO, "--render", str(out_b))
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            bytes_a = out_a.read_bytes()
            self.assertEqual(bytes_a, out_b.read_bytes())
            text = bytes_a.decode("utf-8")

            coverage = load_coverage(REPO)
            for domain in coverage["domains"]:
                items = domain["items"]
                counts = {s: sum(i["status"] == s for i in items)
                          for s in ("passed", "failed", "blocked", "untested")}
                row = (f"| {domain['id']} | {counts['passed']} | "
                       f"{counts['failed']} | {counts['blocked']} | "
                       f"{counts['untested']} | {len(items)} |")
                self.assertIn(row, text)
            self.assertIn("| **total** | 0 | 0 | 248 | 125 | 373 |", text)
            self.assertIn("0/373 (0.0%)", text)
            self.assertIn("1,578", text)
            self.assertIn("1,457", text)
            self.assertIn("1,300", text)
            self.assertNotIn("4,335", text)
            self.assertNotIn("4335", text)
            self.assertIn("never summed", text)


def ledger_and_items(data):
    items = {f"{d['id']}/{i['name']}": i
             for d in data["domains"] for i in d["items"]}
    return data["case_ledger"], items


def mark_passed(root, key, cases):
    """Hand-mark one item, citing the synthetic summary."""
    data = load_coverage(root)
    item = ledger_and_items(data)[1][key]
    item.update(status="passed", cases=list(cases),
                evidence=["evidence/summary.json"])
    item.pop("reason", None)
    save_coverage(root, data)


class PassedItemProofTest(unittest.TestCase):
    def check(self, key, cases, records, tamper=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root, cases=records)
            if tamper:
                tamper(root)
            mark_passed(root, key, cases)
            return run_script(root, "--check")

    def rejected(self, message, *args, **kwargs):
        result = self.check(*args, **kwargs)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(message, result.stderr)

    def test_complete_synthetic_proof_is_accepted(self):
        result = self.check("operators/EXTR", ["axial_bar"],
                            [passing_case("axial_bar")])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_printed_result_of_an_unchanged_deck_can_prove_its_operator(self):
        result = self.check("language/ENTI", ["lang_math_truncation"],
                            [passing_case("lang_math_truncation")])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_call_without_an_output_witness_stays_exposure(self):
        self.rejected("needs an engine trace", "linear_mechanics/BARR",
                      ["axial_bar"], [passing_case("axial_bar")])

    def test_case_that_does_not_exercise_the_item(self):
        self.rejected("does not exercise linear_mechanics/POUT",
                      "linear_mechanics/POUT", ["axial_bar"],
                      [passing_case("axial_bar")])

    def test_negative_deck_cannot_prove_a_positive_item(self):
        self.rejected("wrong kind of deck", "language/OPTI",
                      ["division_by_zero"],
                      [passing_case("division_by_zero")])

    def test_item_without_detector_cannot_pass(self):
        self.rejected("nothing links", "language/EVAL", ["axial_bar"],
                      [passing_case("axial_bar")])

    def test_recorded_pass_over_absent_cast3m_runs(self):
        """The reviewer's forgery: verdicts edited, Cast3M still exit 77."""
        real = json.loads(
            (REPO / RUNS[0] / "summary.json").read_text("utf-8"))
        record = next(c for c in real["cases"]
                      if c["id"] == "division_by_zero")
        record["status"] = dict.fromkeys(record["status"], "PASS")

        def real_outputs(root):
            shutil.copytree(REPO / RUNS[0] / "division_by_zero",
                            root / "evidence" / "division_by_zero",
                            dirs_exist_ok=True)

        self.rejected("but the repeats give 'BLOCKED'",
                      "negative/division_by_zero", ["division_by_zero"],
                      [record], real_outputs)

    def test_each_repeat_is_judged(self):
        def absent(record, root_edit):
            record["runs"]["cast3m"][2].update(
                exit_code=77, values={}, executed=False,
                reason="engine unavailable (exit 77)")
            root_edit.append("")

        def disagreeing(record, root_edit):
            record["runs"]["cast3m"][1]["values"]["RESULT_U_TIP"] = 1.0
            root_edit.append(" RESULT_U_TIP 1.0\n")

        for name, change, number, message in (
                ("absent", absent, 3, "'BLOCKED'"),
                ("disagreeing", disagreeing, 2, "'FAIL'")):
            with self.subTest(name=name):
                record, text = passing_case("axial_bar"), []
                change(record, text)

                def raw(root, number=number, text=text):
                    path = root / f"evidence/axial_bar/cast3m-{number}.stdout"
                    kept = [] if not text[0] else [
                        line for line in path.read_text("utf-8").splitlines(True)
                        if "RESULT_U_TIP" not in line]
                    path.write_text("".join(kept) + text[0], "utf-8")

                self.rejected(message, "operators/EXTR",
                              ["axial_bar"], [record], raw)

    def test_recorded_values_must_come_from_the_raw_output(self):
        record = passing_case("axial_bar")
        record["runs"]["cast3m"][0]["values"]["RESULT_U_TIP"] *= 1.0000001
        self.rejected("its raw output does not give", "operators/EXTR",
                      ["axial_bar"], [record])

    def test_missing_repeat(self):
        record = passing_case("axial_bar")
        del record["runs"]["cast3m"][2]
        self.rejected("expected 3 cast3m repeats", "operators/EXTR",
                      ["axial_bar"], [record])


def mapper():
    spec = importlib.util.spec_from_file_location("map_evidence", MAPPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The runs recorded before increment 4: Blood failed on some of their decks.
# They keep the failure and refusal rules tested now that no pinned run fails.
FAILING_PINS = (
    {"id": "inc3",
     "summary": "evidence/20261224T204018Z-55ia8g5e/summary.json",
     "sha256": "59befa1141b0f7b67572906bd693f10af6c5a51841c22889507a4f7f105a0746",
     "git_commit": "4f5bfadca16faa627dd3f11b0f79686a02179962"},
    {"id": "holdout_inc4",
     "summary": "evidence/holdout-inc4/20261224T204024Z-lc_nqoxf/summary.json",
     "sha256": "121f1bacb00ed2f4e947ff512fb6605b60f3ad73a585c40e4b1a471cb5224efe",
     "git_commit": "4f5bfadca16faa627dd3f11b0f79686a02179962"},
)


def failing_mapper():
    module = mapper()
    module.REGISTERED_RUNS = FAILING_PINS
    return module


def unledgered():
    """The inventory without its ledger: these older runs lack later cases."""
    data = load_coverage(REPO)
    del data["case_ledger"]
    return data


class RegisteredRunTest(unittest.TestCase):
    def test_regeneration_restores_a_dropped_run(self):
        data = load_coverage(REPO)
        data["evidence_runs"] = data["evidence_runs"][:1]
        fresh = mapper().build(data)
        self.assertEqual(fresh, load_coverage(REPO))

    def test_failure_of_a_registered_run_cannot_be_marked_passed(self):
        module = failing_mapper()
        data = load_coverage(REPO)
        ledger_and_items(data)[1]["solvers/RELA"]["status"] = "passed"
        del data["case_ledger"]
        with self.assertRaisesRegex(module.Stale, "yet a registered run fails"):
            module.build(data)

    def test_a_run_cannot_be_unregistered_while_its_cases_are_known(self):
        module = mapper()
        module.REGISTERED_RUNS = module.REGISTERED_RUNS[:1]
        with self.assertRaisesRegex(module.Stale, "have no run"):
            module.build(load_coverage(REPO))


class OperatorVariantTest(unittest.TestCase):
    def test_variants_are_distinct_features(self):
        module = mapper()
        for text, yes, no in (
                ("A = MANU 'CHPO' P 1 'T' 1.;", "MANU_CHPO", "MANU_CHML"),
                ("A = MANU 'CHML' M 'X' 1.;", "MANU_CHML", "MANU_CHPO"),
                ("B = CHAN 'CHPO' MO A;", "CHAN_CHPO", "CHAN_CHAM"),
                ("B = CHAN 'CHAM' MO A;", "CHAN_CHAM", "CHAN_NOEUD"),
                ("Y = EXTR EV 'ORDO';", "EXTR", "ORDO"),
                ("E = EVOL 'MANU' 'X' A 'Y' B;\nI = INTG E;",
                 "INTG_EVOL", "ORDO"),
                ("E = EVOL 'MANU' 'X' A 'Y' B;\nI = INTG MO F;",
                 "EVOL", "INTG_EVOL")):
            with self.subTest(text=text):
                deck = module.Deck("x", text)
                self.assertTrue(module.DETECTORS[f"operators/{yes}"](deck))
                self.assertFalse(module.DETECTORS[f"operators/{no}"](deck))

    def test_committed_chpo_decks_do_not_count_for_chml(self):
        items = ledger_and_items(load_coverage(REPO))[1]
        # Only the deck that writes MANU 'CHML' counts, not the MANU 'CHPO' ones.
        self.assertEqual(items["operators/MANU_CHML"]["cases"],
                         ["m6_hand_fields"])
        self.assertIn("thermal_transient_lumped",
                      items["operators/MANU_CHPO"]["cases"])


class EngineSpellingTest(unittest.TestCase):
    """Decks are matched the way the engine reads them."""

    def matches(self, key, text):
        module = mapper()
        return module.DETECTORS[key](module.Deck("x", text))

    def test_long_short_and_lower_case_forms(self):
        for key, spellings in (
                ("language/ENTI", ("I = ENTI 7.9;", "I = ENTIER 7.9;",
                                   "i = entier 7.9;")),
                ("language/FLOT", ("V = FLOT 3;", "V = (FLOTTANT 3) / 2;")),
                ("language/MESS", ("MESS 'A';", "MESSAGE 'A';")),
                ("language/OPTI", ("OPTION 'ECHO' 0;",)),
                ("control_flow/SINO", ("SI V;\nSINON;\nFINSI;",)),
                ("meshing/DROI", ("L = P1 D 4 P2;",)),
                ("linear_mechanics/BARR",
                 ("M = MODE L 'MECANIQUE' 'ELASTIQUE' 'BARRE';",
                  "M = MODE L 'meca' 'elas' 'barr';"))):
            for text in spellings:
                with self.subTest(text=text):
                    self.assertTrue(self.matches(key, text))

    def test_look_alikes_are_not_the_operator(self):
        for key, text in (
                # identifiers, members, parameters and procedure names
                ("language/ENTI", "ENTIERS = 3;\nB = ENTIERS;"),
                ("language/FLOT", "FLOTTE = 1.;\nB = FLOTTE + 1.;"),
                ("language/MESS", "A B MESSAGE = P 1;\nC = MESSAGE;"),
                ("language/ENTI", "A = TB . ENTIER;"),
                ("language/FLOT", "DEBP F FLOTTE*'MOT';\nA = FLOTTE;\nFINP;"),
                ("language/MESS", "DEBP MESSAGES X*'MOT';\nFINP;"),
                ("meshing/DROI", "D = 3.;\nE = 2. * D;"),
                # strings
                ("language/ENTI", "DEBP F N*'ENTIER';\nFINP;"),
                ("language/FLOT", "A = 'FLOTTANT';"),
                ("language/MESS", "A = 'x; MESSAGE y';"),
                ("language/ENTI", "A = 'l''ENTIER';"),
                # comments, in column 1 or where a statement starts
                ("language/ENTI", "* I = ENTIER 7.9;\nA = 1;"),
                ("language/FLOT", "A = 1;\n   * FLOTTANT 3\nB = 2;"),
                ("language/MESS", "*MESSAGE 'A';"),
                # distinct names and texts that only share letters
                ("language/MOT", "L = MOTS 'UX';"),
                ("control_flow/SI", "A = SIN 30.;"),
                ("language/ENTI", "A = ENT 1;"),
                ("linear_mechanics/plane_stress",
                 "M = MODE L 'MECANIQUE';\nMESS 'CONTRAINTE';"),
                ("linear_mechanics/BARR", "T . 'BARRE' = 1;")):
            with self.subTest(text=text):
                self.assertFalse(self.matches(key, text))

    def test_a_star_continuing_a_statement_is_a_product(self):
        self.assertTrue(
            self.matches("language/ENTI", "A = 2.\n * (ENTIER 3.5);"))

    def test_reported_forms_are_linked_to_their_deck(self):
        items = ledger_and_items(load_coverage(REPO))[1]
        for key in ("language/ENTI", "language/FLOT", "language/MESS"):
            self.assertIn("lang_math_truncation", items[key]["cases"], key)

    def test_every_operator_a_versioned_deck_calls_reaches_an_item(self):
        module, data = mapper(), load_coverage(REPO)
        table = (REPO / "src" / "operator.blood").read_text("utf-8")
        table = table.split("match syntax.four(name)")[1].split("_ => return")[0]
        engine = set(re.findall(r'"([A-Z]+)"', table))
        self.assertGreater(len(engine), 90)
        # Reached through an item named after what they do.
        behaviour = {"OU": "language/logicals", "NON": "language/logicals",
                     "EGA": "language/comparisons",
                     "CHAN": "operators/CHAN_CHPO", "MANU": "operators/MANU_CHPO",
                     "INTG": "operators/INTG_EVOL", "VIBR": "dynamics/VIBR_proche",
                     "VMIS": "linear_mechanics/VMIS_stress",
                     "PASA": "nonlinear/PASAPAS"}
        for case_id, entry in data["case_ledger"].items():
            if entry["input"].startswith("~"):
                continue
            deck = module.Deck(
                case_id, (REPO / entry["input"]).read_text("utf-8"))
            reached = {module.four(key.split("/")[1])
                       for key, found in module.DETECTORS.items()
                       if found(deck)}
            for name in deck.ops & engine - reached:
                with self.subTest(case=case_id, operator=name):
                    self.assertIn(name, behaviour)


# item -> the wave56 decks that exercise it. Sixteen items were added with them.
WAVE56 = {
    "language/real_table_keys": ["w6c_redu_manu_keys"],
    "language/LIST": ["w5g_list_resu"],
    "meshing/CERC": ["w5_select_cerc"],
    "meshing/ELIM": ["w5_mesh_topo", "w5_select_cerc"],
    "meshing/ELEM": ["w5_mesh_topo", "w6a_multifrontal_3d",
                     "w6c_redu_manu_keys"],
    "meshing/ENVE": ["w5_mesh_topo", "w6a_multifrontal_3d"],
    "meshing/VIDE": ["w5_select_cerc"],
    "meshing/INVE": ["w5_select_cerc"],
    "meshing/UNIQ": ["w5_select_cerc"],
    "meshing/ORIE": ["w5_select_cerc"],
    "meshing/ARET": ["w5_mesh_topo"],
    "meshing/REGE": ["w5_mesh_topo"],
    "meshing/FACE": ["w6d_dini_face_intcomp"],
    "meshing/DINI_DFIN": ["w6d_dini_face_intcomp"],
    "operators/MESU": ["w5_mesh_topo", "w5_select_cerc"],
    "operators/INT_COMP": ["w6d_dini_face_intcomp"],
    "operators/REDU": ["w6c_redu_manu_keys"],
    "linear_mechanics/PRIN": ["w5_postproc_fields"],
    "solvers/RESO_multifrontal_LDLT": ["w6a_multifrontal_3d"],
    "io/OPTI_SAUV": ["w6b_sauv_rest"],
    "io/SAUV": ["w6b_sauv_rest"],
    "io/OPTI_REST": ["w6b_sauv_rest"],
    "io/REST": ["w6b_sauv_rest"],
    "io/OPTI_SORT": ["w5_sort_svg"],
    "io/SORT": ["w5_sort_svg"],
    "io/SORT_VTK": ["w5_sort_svg"],
    "io/SORT_CSV": ["w5_sort_svg"],
    "io/SORT_EXCEL": ["w5_sort_svg"],
    "io/SORT_NAS": ["w5_sort_svg"],
    "io/LIRE_CSV": ["w5_lire_csv"],
    "visualization/OPTI_TRAC_SVG": ["w5_sort_svg"],
    "visualization/TRAC": ["w5_sort_svg"],
    "visualization/TRAC_mesh": ["w5_sort_svg"],
    "visualization/TRAC_field": ["w5_sort_svg"],
    "visualization/TRAC_deformed": ["w5_sort_svg"],
    "visualization/DESS": ["w5_sort_svg"],
    "visualization/DEFO": ["w5_sort_svg"],
    "visualization/VECT": ["w5_sort_svg"],
}


class Wave56Test(unittest.TestCase):
    """The detectors of the Wave 5 and 6 items, on the decks that carry them."""

    @classmethod
    def setUpClass(cls):
        cls.module = mapper()
        cls.decks = {
            path.stem: cls.module.Deck(path.stem, path.read_text("utf-8"))
            for path in sorted((REPO / "corpus/wave56").glob("*.dgibi"))}

    def test_each_item_is_found_in_its_decks_only(self):
        for key, expected in WAVE56.items():
            with self.subTest(item=key):
                self.assertEqual(
                    [name for name, deck in self.decks.items()
                     if self.module.DETECTORS[key](deck)], expected)

    def test_iterative_solver_items_are_not_claimed(self):
        # Wave 6A is an exact factorisation: no conjugate gradients ship.
        items = ledger_and_items(load_coverage(REPO))[1]
        for name in ("RESO_iterative_CG", "RESO_preconditioners"):
            self.assertNotIn(f"solvers/{name}", self.module.DETECTORS)
            self.assertEqual(items[f"solvers/{name}"]["status"], "untested")

    def test_every_operator_of_the_decks_reaches_an_item(self):
        # What RegisteredRunTest will require once their run is registered.
        behaviour = {"OU", "NON", "EGA", "CHAN", "MANU", "INTG", "VIBR",
                     "VMIS", "PASA"}
        for name, deck in self.decks.items():
            reached = {self.module.four(key.split("/")[1])
                       for key, found in self.module.DETECTORS.items()
                       if found(deck)}
            with self.subTest(deck=name):
                self.assertFalse(deck.unparsed)
                self.assertEqual(
                    deck.ops & self.module.READER.OPERATORS
                    - reached - behaviour, set())

    def check(self, key, expected, *texts):
        for text in texts:
            with self.subTest(key=key, text=text):
                self.assertIs(bool(self.module.DETECTORS[key](
                    self.module.Deck("x", text))), expected)

    def test_alias_of_cerc_and_its_chains(self):
        self.check("meshing/CERC", True, "L = A C 8 O B;",
                   "L = A CERC 2 O B D 3 O;", "L = O D 1 A C 2 O B;")
        self.check("meshing/CERC", False, "C = 3.;\nL = 2. * C;")
        self.check("meshing/DROI", True, "L = A C 2 O B D 3 O;")

    def test_real_keys_are_not_coordinates_or_nested_integers(self):
        self.check("language/real_table_keys", True, "T . 2.5 = 7;",
                   "X = T . -0.5;", "X = T . 1.E-3;")
        self.check("language/real_table_keys", False, "P = 0. 0.;",
                   "X = T.1.2;", "X = T . 1 . 2;", "T . 'A.5' = 1.5;")

    def test_nothing_is_drawn_without_svg(self):
        for name in ("TRAC", "TRAC_mesh", "DESS"):
            self.check(f"visualization/{name}", False,
                       "S = D 1 A B;\nTRAC S;\nDESS E;")
        svg = "OPTI 'TRAC' 'SVG';\nS = DROI 1 A B;\n"
        self.check("visualization/TRAC_mesh", True, svg + "TRAC S;")
        self.check("visualization/TRAC_field", False, svg + "TRAC S;")
        self.check("visualization/TRAC_field", True,
                   svg + "F = SIGM M P U;\nTRAC F M;")
        self.check("visualization/TRAC_deformed", True,
                   svg + "G = DEFO S U;\nTRAC G;")

    def test_formats_are_told_apart(self):
        self.check("io/SORT_CSV", False, "SORT 'EXCE' L 'a';")
        self.check("io/SORT_EXCEL", False, "SORT 'CSV' L 'a';")
        self.check("io/LIRE_CSV", False, "SORT 'CSV' L 'a';")
        self.check("meshing/DINI_DFIN", False, "S = L TRAN 3 (0. 1.);")


# item -> the m6 decks that exercise it: every item written for this corpus.
M6 = {
    **{f"language/{n}": ["m6_lang_surface"] for n in (
        "SAUT", "operator_shadowing", "MOT", "TAN", "ATG", "TEMP")},
    **{f"meshing/{n}": ["m6_mesh_ops"] for n in (
        "SURF", "ROTA", "PAVE", "CONT", "INTE", "MOIN", "HOMO", "SYME",
        "TOUR", "DEPL_move", "DENS")},
    **{f"meshing/{n}": ["m6_mesh_shapes"] for n in (
        "CU20", "TET4", "TE10", "PRI6")},
    "meshing/CHAN": ["m6_mesh_shapes", "m6_thin_shells"],
    "meshing/MANU": ["m6_mesh_shapes", "m6_neg_invalid_mesh"],
    "operators/XTY": ["m6_capa_diffusion", "m6_field_table"],
    "operators/PVEC": ["m6_field_table"],
    "operators/INDE": ["m6_field_table"],
    "linear_mechanics/INVA": ["m6_field_table"],
    "thermal/CAPA": ["m6_capa_diffusion"],
    "couplings/diffusion_species": ["m6_capa_diffusion"],
    "operators/MANU_CHML": ["m6_hand_fields"],
    "operators/CHAN_CHAM": ["m6_hand_fields", "m6_neg_incompatible_supports"],
    "materials/VMIS_kinematic": ["m6_kinematic_plasticity"],
    **{f"linear_mechanics/{n}": ["m6_thin_shells"] for n in (
        "COQ2", "COQ3", "DKT")},
    "dynamics/VIBR_simultaneous": ["m6_vibr_modes"],
    "dynamics/VIBR_interval": ["m6_vibr_modes"],
    **{f"negative/{n}": [f"m6_neg_{n}"] for n in (
        "missing_material", "incompatible_supports", "missing_file",
        "invalid_mesh")},
}


class M6Test(unittest.TestCase):
    """The detectors of the Milestone 6 items, on the decks that carry them."""

    @classmethod
    def setUpClass(cls):
        cls.module = mapper()
        cls.decks = {
            path.stem: cls.module.Deck(path.stem, path.read_text("utf-8"))
            for path in sorted((REPO / "corpus/m6").glob("*.dgibi"))}

    def found(self, key, text):
        return bool(self.module.DETECTORS[key](self.module.Deck("x", text)))

    def test_each_item_is_found_in_its_decks_only(self):
        for key, expected in M6.items():
            with self.subTest(item=key):
                self.assertEqual(
                    [name for name, deck in self.decks.items()
                     if self.module.DETECTORS[key](deck)], expected)

    def test_every_operator_of_the_decks_reaches_an_item(self):
        for name, deck in self.decks.items():
            reached = {self.module.four(key.split("/")[1])
                       for key, found in self.module.DETECTORS.items()
                       if found(deck)}
            with self.subTest(deck=name):
                self.assertFalse(deck.unparsed)
                self.assertFalse(deck.ambiguous)
                self.assertEqual(
                    deck.ops & self.module.READER.OPERATORS - reached, set())

    def test_integration_of_a_field_is_not_claimed(self):
        # Blood integrates curves only: `INTG` of an MCHAML does not ship.
        items = ledger_and_items(load_coverage(REPO))[1]
        self.assertNotIn("operators/INTG", self.module.DETECTORS)
        self.assertEqual(items["operators/INTG"]["status"], "untested")
        self.assertFalse(any("INTG" in d.ops for d in self.decks.values()))

    def test_fields_and_supports_are_no_meshes(self):
        for key, text, expected in (
                ("MANU", "V = MANU 'TRI3' A B C;", True),
                ("MANU", "V = MANU 'CHPO' S 'UX' 1.;", False),
                ("MANU", "V = MANU 'CHML' MO 'X' 1.;", False),
                ("MANU", "K = MANU 'RIGI' S L P;", False),
                ("CHAN", "V = CHAN 'QUADRATIQUE' S;", True),
                ("CHAN", "V = CHAN 'CHPO' MO S;", False),
                ("CHAN", "V = CHAN 'NOEUD' MO S;", False)):
            with self.subTest(text=text):
                self.assertIs(self.found(f"meshing/{key}", text), expected)

    def test_manu_is_told_by_its_first_argument(self):
        head = "OPTI 'DIME' 2;\nA = 0. 0.;\n"
        for key, text, expected in (
                ("meshing/MANU", "V = MANU 'CHPO' A 'TRI3' 1.;", False),
                ("meshing/TRI3", "V = MANU 'CHPO' A 'TRI3' 1.;", False),
                ("meshing/MANU", "V = MANU 'TRI3' A A A;", True),
                ("meshing/TRI3", "V = MANU ('tri3') A A A;", True),
                ("operators/MANU_CHPO", "V = MANU 'CHPO' A 'CHML' 1.;", True),
                ("operators/MANU_CHML", "V = MANU 'CHPO' A 'CHML' 1.;", False),
                ("operators/MANU_CHPO", "V = MANU 'CHML' A 'CHPO' 1.;", False),
                ("operators/MANU_CHML", "V = MANU 'RIGI' A 'CHML' 1.;", False),
                ("meshing/MANU", "V = MANU 'RIGI' A 'TRI3' 1.;", False)):
            with self.subTest(item=key, text=text):
                self.assertIs(self.found(key, head + text), expected)

    def test_hiding_needs_a_reachable_call(self):
        body = "DEBP ABS X*'FLOTTANT';\nY = X + 1.;\nFINP Y;\n"
        dorm = "DEBP DORM;\nV = ABS 2.;\nFINP;\n"
        for text, expected in (
                (dorm, set()),
                ("DEBP CALL;\nV = ABS 2.;\nFINP;\nCALL;", {"ABS"}),
                (dorm + "DEBP MID;\nDORM;\nFINP;", set()),
                (dorm + "DEBP MID;\nDORM;\nFINP;\nMID;", {"ABS"}),
                ("SI FAUX;\nV = ABS 2.;\nFINS;", set()),
                (dorm + "SI FAUX;\nDORM;\nFINS;", set()),
                ("SI (VRAI);\nSINON;\nV = ABS 2.;\nFINS;", set()),
                ("SI VRAI;\nV = ABS 2.;\nFINS;", {"ABS"}),
                ("SI FAUX;\nSINON;\nV = ABS 2.;\nFINS;", {"ABS"}),
                ("FAUX = VRAI;\nSI FAUX;\nV = ABS 2.;\nFINS;", {"ABS"}),
                ("REPE B 2;\nV = ABS 2.;\nFIN B;", {"ABS"})):
            with self.subTest(text=text):
                deck = self.module.Deck("x", body + text + "\nFIN;")
                self.assertFalse(deck.unparsed)
                self.assertEqual(deck.hiding, expected)
                self.assertIs(self.found("language/operator_shadowing",
                                         body + text), bool(expected))

    def test_hiding_follows_execution_order(self):
        head = ("DEBP A;\nV = ABS 2.;\nMESS 'VALUE' V;\nFINP;\nA;\n"
                "DEBP ABS X*'FLOTTANT';\nY = X + 1.;\nFINP Y;\n")
        taken = "SI FAUX;\nA;\nFINS;"
        for text, expected in (
                (taken + "\nFAUX = VRAI;", set()),
                ("REPE B 0;\nA;\nFIN B;", set()),
                ("FAUX = VRAI;\n" + taken, {"ABS"}),
                ("REPE B 1;\nA;\nFIN B;", {"ABS"}),
                ("REPE B 2;\nA;\nFIN B;", {"ABS"}),
                ("A;", {"ABS"}),
                # Below zero only QUIT ends the loop.
                ("REPE B -1;\nA;\nQUIT B;\nFIN B;", {"ABS"}),
                # A second turn sees what the first one assigned.
                (f"REPE B 2;\n{taken}\nFAUX = VRAI;\nFIN B;", {"ABS"}),
                (f"REPE B 1;\n{taken}\nFAUX = VRAI;\nFIN B;", set()),
                ("SI FAUX;\nFAUX = VRAI;\nFINS;\n" + taken, set()),
                ("SI VRAI;\nFAUX = VRAI;\nFINS;\n" + taken, {"ABS"}),
                ("REPE B 0;\nFAUX = VRAI;\nFIN B;\n" + taken, set()),
                # An assignment in a procedure stays local to the call.
                (f"DEBP P;\nFAUX = VRAI;\nFINP;\nP;\n{taken}", set()),
                (f"DEBP P;\nFAUX = VRAI;\n{taken}\nFINP;\nP;", {"ABS"})):
            with self.subTest(text=text):
                deck = self.module.Deck("x", head + text + "\nFIN;")
                self.assertFalse(deck.unparsed)
                self.assertEqual(deck.hiding, expected)

    def test_hiding_reaches_a_fixed_point(self):
        """The bundled engine runs `ABS` in each deck expected to hide it."""
        head = "DEBP ABS X*'FLOTTANT';\nY = X + 1.;\nFINP Y;\n"
        call = "V = ABS 2.;\nMESS 'VALUE' V;\n"
        # Turn 1 assigns FAUX, turn 2 VRAI, and turn 3 alone calls ABS.
        turns = (f"SI VRAI;\nSINON;\n{call}FINS;\n"
                 "SI FAUX;\nVRAI = F;\nFINS;\nFAUX = VRAI;\n")
        loop = "F = FAUX;\nREPE B {};\n" + turns + "FIN B;"
        # The inner call of P alone sees FAUX assigned.
        again = (f"DEBP P;\nSI FAUX;\n{call}SINON;\nFAUX = VRAI;\nP;\nFINS;\n"
                 "FINP;\nP;")
        for text, expected in (
                (loop.format(3), {"ABS"}),
                (loop.format(2), set()),
                (loop.format(-1).replace(
                    "FIN B;", "SI (&B EGA 3);\nQUIT B;\nFINS;\nFIN B;"), {"ABS"}),
                ("F = FAUX;\nREPE A 1;\nREPE B 3;\n" + turns
                 + "FIN B;\nFIN A;", {"ABS"}),
                (f"DEBP P;\nF = FAUX;\nREPE B 3;\n{turns}FIN B;\nFINP;\nP;",
                 {"ABS"}),
                (again, {"ABS"}),
                ("DEBP P;\nP;\nFINP;\nP;", set()),
                ("DEBP P;\nFAUX = VRAI;\nP;\nFINP;\nP;", set())):
            with self.subTest(text=text):
                deck = self.module.Deck("x", head + text + "\nFIN;")
                self.assertFalse(deck.unparsed)
                self.assertEqual(deck.hiding, expected)

    def test_sibling_calls_share_the_states_walked(self):
        """P0..Pn, each calling the next twice, Pn calling P0 again."""
        deck = self.module.Deck
        head = "DEBP ABS X*'FLOTTANT';\nY = X + 1.;\nFINP Y;\n"
        # QUIT also sends each call through `settings`.
        for leave in ("", "REPE B 1;\nQUIT B;\nFIN B;\n"):
            for n in (6, 20):
                chain = "".join(f"DEBP P{i};\nP{i + 1};\nP{i + 1};\nFINP;\n"
                                for i in range(n))
                last = (f"DEBP P{n};\nV = ABS 2.;\nSI FAUX;\nVRAI = FAUX;\n"
                        "FINS;\nFAUX = VRAI;\nP0;\nFINP;\n")
                calls = {"_follow": 0, "settings": 0}

                def counted(name, real):
                    def wrapper(*args, **kwargs):
                        calls[name] += 1
                        # Fails at once rather than after 2**n calls.
                        self.assertLess(calls[name], 50 * n * n)
                        return real(*args, **kwargs)
                    return wrapper

                names = deck._follow.__globals__
                with self.subTest(n=n, leave=leave), \
                        mock.patch.object(deck, "_follow", counted(
                            "_follow", deck._follow)), \
                        mock.patch.dict(names, settings=counted(
                            "settings", names["settings"])):
                    walked = deck("x", head + chain + last + leave
                                  + "P0;\nFIN;")
                    self.assertFalse(walked.unparsed)
                    self.assertEqual(walked.hiding, {"ABS"})
                    self.assertLess(calls["_follow"], 20 * n)

    def test_hiding_needs_a_call_to_the_procedure(self):
        key = "language/operator_shadowing"
        body = "DEBP ABS X*'FLOTTANT';\nY = X + 1.;\nFINP Y;\n"
        self.assertTrue(self.found(key, body + "V = ABS 2.;"))
        self.assertFalse(self.found(key, "V = ABS 2.;\n" + body))
        self.assertFalse(self.found(key, body.replace("ABS", "ABC1")
                                    + "V = ABC1 2.;"))

    def test_plastic_laws_are_told_apart(self):
        law = "M = MODE L 'MECANIQUE' 'ELASTIQUE' 'PLASTIQUE' '{}' 'BARR';"
        for word, item in (("CINEMATIQUE", "kinematic"),
                           ("ISOTROPE", "isotropic")):
            for name in ("kinematic", "isotropic"):
                with self.subTest(word=word, item=name):
                    self.assertIs(self.found(f"materials/VMIS_{name}",
                                             law.format(word)), name == item)


class OptiOrderTest(unittest.TestCase):
    """OPTI is read as keyword/value pairs, SVG output in execution order.

    Expectations follow Machine.options and Machine.sort_out; no engine ran.
    """

    ON, OFF = "OPTI 'TRAC' 'SVG';\n", "OPTI 'TRAC' 'PSC';\n"

    def check(self, key, expected, *texts):
        module = mapper()
        for text in texts:
            with self.subTest(key=key, text=text):
                self.assertIs(
                    bool(module.DETECTORS[key](module.Deck("x", text))),
                    expected)

    def test_a_value_is_not_a_keyword(self):
        for key in ("visualization/TRAC", "visualization/DESS",
                    "visualization/OPTI_TRAC_SVG"):
            self.check(key, False, "OPTI 'SORT' 'SVG';\nTRAC S;\nDESS E;",
                       "OPTI 'SORT' 'TRAC' 'ISOV' 'SVG';\nTRAC S;\nDESS E;",
                       "OPTI 'TRAC' 'X';\nMESS 'SVG';\nTRAC S;\nDESS E;")
        self.check("io/OPTI_SAUV", False, "OPTI 'SORT' 'SAUV';",
                   "OPTI 'REST' 'SAUV' 'FORM';", "OPTI 'SORT' 'SAUVER';")
        self.check("io/OPTI_REST", False, "OPTI 'SAUV' FORM 'REST';",
                   "OPTI SAUV 'REST' 'FORM';")
        self.check("io/OPTI_SORT", False, "OPTI 'SAUV' 'SORT';")
        self.check("io/OPTI_SAUV", True, "OPTI 'DIME' 2 'SAUV' 'a.sauv';",
                   "OPTI SAUV FORM 'a';")
        self.check("io/OPTI_REST", True, "OPTI SAUV 'a' FORM REST 'a';")
        self.check("linear_mechanics/axisymmetric", False,
                   "OPTI 'SORT' 'AXIS';")
        self.check("linear_mechanics/axisymmetric", True,
                   "OPTI 'DIME' 2 'MODE' 'AXIS';")
        self.check("linear_mechanics/plane_stress", True,
                   "OPTI 'MODE' 'PLAN' 'ELEM' 'QUA4' 'CONT';\n"
                   "M = MODE S 'MECANIQUE';")
        self.check("linear_mechanics/plane_stress", False,
                   "OPTI 'ERRE' 'CONT';\nM = MODE S 'MECANIQUE';")

    def test_the_format_of_sort_is_its_first_argument(self):
        self.check("io/SORT_VTK", False, "SORT 'CSV' L 'VTK';",
                   "SORT 'CSV' L 'VTK.csv';")
        self.check("io/SORT_CSV", True, "SORT 'CSV' L 'VTK.csv';")
        self.check("io/SORT_CSV", False, "SORT 'VTK' M 'CSV';")
        self.check("io/SORT_NAS", False, "SORT 'VTK' M 'NAS';")
        self.check("io/SORT_EXCEL", True, "SORT 'EXCEL' L;")

    def test_drawing_needs_svg_on_at_that_point(self):
        on, off = self.ON, self.OFF
        for key, call in (("visualization/TRAC", "TRAC S;\n"),
                          ("visualization/DESS", "DESS E;\n")):
            self.check(
                key, True, on + call, off + on + call, on + call + off,
                on + "SI V;\n" + call + "FINSI;",
                "SI V;\n" + on + "SINON;\n" + on + "FINSI;\n" + call,
                "REPE B 2;\n" + on + call + "FIN B;",
                "DEBP P;\n" + call + "FINP;\n" + on + "P;",
                "DEBP P;\n" + on + "FINP;\nP;\n" + call)
            self.check(
                key, False, call + on, on + off + call,
                on + "OPTI 'TRAC' 'X';\n" + call,
                on + "OPTI 'TRAC' M;\n" + call,
                "SI V;\n" + on + "FINSI;\n" + call,
                on + "SI V;\n" + off + "FINSI;\n" + call,
                "SI V;\n" + on + "SINON;\n" + call + "FINSI;",
                on + "REPE B 2;\n" + off + "FIN B;\n" + call,
                "DEBP P;\n" + on + call + "FINP;",
                "DEBP P;\n" + call + "FINP;\nP;\n" + on,
                on + "DEBP P;\n" + off + "FINP;\nP;\n" + call)

    def test_a_second_call_is_read_from_the_setting_it_starts_with(self):
        key, draw = "visualization/TRAC", "TRAC S;\n"
        shows = "DEBP P;\n" + draw + "FINP;\n"
        self.check(key, True, shows + "P;\n" + self.ON + "P;",
                   "DEBP P;\nFINP;\n" + self.ON + "P;\nP;\n" + draw)

    def test_a_cut_recursion_is_not_reused_outside_it(self):
        """`C` walked inside `A` skips `A`; `C` called directly does not."""
        key, draw = "visualization/TRAC", "TRAC S;\n"
        c = "DEBP C; OPTI 'TRAC' 'X'; A; " + draw + self.ON + "FINP;\n"
        calls = "SI FAUX; A; C; FINS;"
        self.check(key, False, "DEBP A; C; FINP;\n" + c + calls,
                   # The same, through a DAG whose leaf sets the option.
                   "DEBP T; " + self.ON + "FINP;\n"
                   "DEBP A; B; B; FINP;\nDEBP B; T; C; C; FINP;\n" + c + calls)

    def test_infix_opti_reads_its_left_operand(self):
        key, draw = "visualization/TRAC", "TRAC S;\n"
        for left in ("('TRAC') OPTI 'PSC';\n", "('TRAC') OPTI 'X';\n",
                     "M = 'TRAC';\nM OPTI 'PSC';\n"):
            self.check(key, False, self.ON + left + draw)
        self.check(key, True, "('TRAC') OPTI 'SVG';\n" + draw,
                   self.ON + "('ECHO') OPTI 0;\n" + draw)
        self.check("io/OPTI_SAUV", True, "('SAUV') OPTI 'a';")
        self.check("io/OPTI_SAUV", False, "('SORT') OPTI 'SAUV';")

    def test_infix_sort_takes_its_format_from_the_left(self):
        self.check("io/SORT_CSV", True, "'CSV' SORT L 'VTK';",
                   "('CSV') SORT L;")
        self.check("io/SORT_VTK", False, "'CSV' SORT L 'VTK';",
                   "L SORT 'VTK';")
        self.check("io/SORT_EXCEL", True, "'EXCEL' SORT L;")

    def test_a_call_runs_the_procedure_defined_at_that_point(self):
        key, draw = "visualization/TRAC", "TRAC S;\n"
        empty = "DEBP P;\nFINP;\n"
        sets = "DEBP P;\n" + self.ON + "FINP;\n"
        clears = "DEBP P;\n" + self.OFF + "FINP;\n"
        self.check(key, False,
                   empty + "P;\n" + sets + draw,
                   sets + "P;\n" + clears + "P;\n" + draw,
                   # Called before its definition.
                   self.ON + "P;\n" + empty + draw,
                   "P;\n" + sets + draw,
                   "DEBP Q;\nP;\nFINP;\n" + self.ON + "Q;\n" + sets + draw,
                   "REPE B 2;\nP;\nFIN B;\n" + sets + draw)
        self.check(key, True,
                   sets + "P;\n" + clears + draw,
                   clears + "P;\n" + sets + "P;\n" + draw,
                   # A body may call what is defined after it, before it runs.
                   "DEBP Q;\nP;\nFINP;\n" + sets + "Q;\n" + draw)


class SignsInFrontTest(unittest.TestCase):
    """The spellings of tests/wave7c_tests.blood, read as the parser does."""

    def read(self, text):
        return mapper().Deck("x", text)

    def test_accepted(self):
        for text in ("X = > 3 2;", "X = '*' 3 (DIME L);", "X = * 2 3 + 4;",
                     "X = '*' 2 3 4;", "X = '-' 4;", "X = + A;", "X = '*';",
                     "X = '-' ET '>';", "X = 2. * L.;", "P = 0. L.;",
                     "X = (1. + 2.).;", "X = L. EGA 3.;", "T.<chamx1 = 5;",
                     "1ER = 3; X = -1ER; Y = 1E2 + 1D-2;",
                     "X\u00a0= 3;\u00a0", "\u00a3TITI = 3; \u00e9t\u00e9 = 4;",
                     "COMM a, b - * ;", "COMMUN = (3);",
                     "COMM this ?; X = 1;", "COMM ?\n* ; (\n a <= b;",
                     "COMM 'a ; (b)' ?;", "X = MOT 'COMM';"):
            with self.subTest(text=text):
                self.assertFalse(self.read(text).unparsed)

    def test_stray_finsi_and_quoted_signs(self):
        for text in ("FINSI; X = 1;", "REPE B 2; FINSI; FIN B;",
                     "DEBP P N '*' ENTIER M '/' MOT; FINP N;"):
            with self.subTest(text=text):
                self.assertFalse(self.read(text).unparsed)
        self.assertEqual(self.read("DEBP P N '*' ENTIER M '/' MOT; FINP N;").params,
                         {"*", "/"})
        for text in ("SI V; REPE B 2; FINSI; FIN B; FINSI;", "FINSI 3;",
                     "SINON;", "REPE B 2; SINON; FIN B;"):
            with self.subTest(text=text):
                self.assertTrue(self.read(text).unparsed)

    def test_a_label_named_like_a_block_is_no_block(self):
        """As the binary: FINSI and SINON see the SI of a script, no label."""
        for text in ("REPE SI 2; FINSI; MESS &SI; FIN SI;",
                     "REPE SI 2; SI V; X = 1; SINON; X = 2; FINSI; FIN SI;",
                     "REPE SI 2; SI V; FINSI; FINSI; FIN SI;",
                     "REPE SINO 2; FINSI; FIN SINO;",
                     "REPE DEBP 2; FINSI; FIN DEBP;",
                     "DEBP P; REPE SI 2; FINSI; FIN SI; FINP;"):
            with self.subTest(text=text):
                self.assertFalse(self.read(text).unparsed)
        for text in ("REPE SI 2; SINON; FIN SI;", "REPE SI 2; FINSI;",
                     "REPE DEBP 2; FINP;", "SI V; FIN SI;",
                     "SI V; REPE SI 2; FINSI; FIN SI; FINSI;",
                     "SI V; SINON; SINON; FINSI;"):
            with self.subTest(text=text):
                self.assertTrue(self.read(text).unparsed)

    def test_coul_chains_after_a_mesh_only(self):
        calls = [call[0] for call in self.read("X = A DROI 3 B COUL VERT;").calls]
        self.assertEqual(calls, ["DROI", "COUL"])
        calls = [call[0] for call in self.read("X = L ELEM COUL VERT;").calls]
        self.assertEqual(calls, ["ELEM"])

    def test_options_after_a_norm(self):
        deck = self.read("OPTI NORM (MOTS A) (PROG 1.) (MOTS B) (PROG 2.) DIME 3;")
        self.assertEqual(deck.options, {("NORM", None), ("DIME", None)})
        # The binary stops at a third pair and reads nothing after it.
        deck = self.read("OPTI NORM (MOTS A) (PROG 1.) (MOTS B) (PROG 2.)"
                         " (MOTS C) (PROG 3.) DIME 3;")
        self.assertEqual(deck.options, {("NORM", None)})
        deck = self.read("OPTI NORM AUTO DEBU 1 DIME 3;")
        self.assertEqual(deck.options, {("NORM", "AUTO"), ("DEBU", None), ("DIME", None)})

    def test_refused(self):
        for text in ("X = > 3;", "X = (*);", "X = 3 * > 2;", "T . = 3;",
                     "COMM a (b);", "COMM l'eau;", "COMM ?", "X = 3 ?;",
                     "X = MOT 'COMM' ?;", "X = A\u0085;", "X = A\u200b;"):
            with self.subTest(text=text):
                self.assertTrue(self.read(text).unparsed)

    def test_calls_under_a_sign_and_in_a_comment(self):
        self.assertIn("DIME", self.read("X = > (DIME L) 2;").ops)
        self.assertNotIn("TRAC", self.read("COMM TRAC S;").ops)
        # A procedure may bear such a name.
        deck = self.read("DEBP COMMUNE A; FINP; COMMUNE (NBEL S);")
        self.assertFalse(deck.unparsed)
        self.assertIn("NBEL", deck.ops)

    def test_only_a_definition_makes_a_comm_word_a_call(self):
        start = "DEBP P; FINP 1 'MESS'; DEBP COMMUNE"
        deck = self.read(start + "=P; COMMUNE (NBEL S) ?; MESS 1;")
        self.assertTrue(deck.unparsed)
        for text in (start + "=P; COMMUNE 99; MESS 1;",
                     start + "\n = P; COMMUNE NBEL ?; MESS 1;"):
            with self.subTest(text=text):
                deck = self.read(text)
                self.assertFalse(deck.unparsed)
                tokens = mapper().READER.tokenize
                self.assertEqual(tokens(text)[-5:], tokens("P; MESS 1;"))
                self.assertNotIn("NBEL", deck.ops)
        # The definition may still follow; empty instructions do not matter.
        deck = self.read(";;" + start + "=P;; DEBP COMMUNE A; FINP; COMMUNE (NBEL S);")
        self.assertIn("NBEL", deck.ops)

    def test_only_ascii_letters_change_case(self):
        self.assertFalse(self.read("DEBP COMM\u00e9; FINP; COMM\u00c9 ?; MESS 1;").unparsed)
        self.assertTrue(self.read("DEBP COMM\u00e9; FINP; comm\u00e9 ?; MESS 1;").unparsed)
        tokens = mapper().READER.tokenize
        self.assertEqual(tokens("x\u00e9 = \u00df;"),
                         [("name", "X\u00e9"), ("=", "="), ("name", "\u00df"), (";", ";")])
        # U+017F and U+212A fold to S and K, U+0663 is a digit, for Unicode only.
        self.assertEqual(tokens("\u017fI;")[0], ("name", "\u017fI"))
        self.assertEqual(tokens("\u0663;")[0], ("name", "\u0663"))
        self.assertTrue(self.read("X = \u212a;").unparsed)

    def test_digits_before_a_word(self):
        def tokens(text):
            return mapper().READER.tokenize(text)
        for glued, apart in (("X = 1EGA 1;", "X = 1 EGA 1;"),
                             ("X = 1NEG-2;", "X = 1 NEG -2;"),
                             ("X = 1ET 2OU 3;", "X = 1 ET 2 OU 3;"),
                             ("X = T.1ER;", "X = T . 1ER;"),
                             ("X = T.1ET 2;", "X = T . 1 ET 2;"),
                             ("X = T.1.2;", "X = T . 1 . 2;")):
            with self.subTest(text=glued):
                self.assertEqual(tokens(glued), tokens(apart))
        self.assertIn(("name", "1EGAL"), tokens("X = 1EGAL;"))

    def test_a_named_operator_leaves_no_witness(self):
        direct = "V = NBEL S; MESS 'N' V;"
        self.assertIn("N", self.read(direct).witnesses)
        self.assertNotIn(
            "N", self.read("T = MOT 'MESS'; T 'N' 3; " + direct).witnesses)
        self.assertNotIn("N", self.read("T = MOT P; T; " + direct).witnesses)


class SyntaxContextTest(unittest.TestCase):
    """What is called depends on its place and on what is defined by then.

    Expectations follow src/parser.blood and Machine.values; no engine ran.
    """

    def read(self, text):
        return mapper().Deck("x", text)

    def check(self, key, expected, *texts):
        module = mapper()
        for text in texts:
            with self.subTest(key=key, text=text):
                self.assertIs(
                    bool(module.DETECTORS[key](module.Deck("x", text))),
                    expected)

    def test_words_given_to_message_are_not_calls(self):
        self.check("linear_mechanics/TIMO", False,
                   "MESSAGE 'MODE' 'TIMO';", "MESS MODE TIMO;",
                   "A = CHAINE 'MODE' 'TIMO';", "T . 'MODE' = 'TIMO';")
        self.check("linear_mechanics/MODE", False, "MESSAGE 'MODE' 'TIMO';")
        self.check("linear_mechanics/TIMO", True,
                   "M = MODE L 'MECANIQUE' 'TIMO';",
                   "MESS 'A' (MODE L 'TIMO');", "M = 'MODE' L 'TIMO';")

    def test_quoted_infix_and_quoted_operator(self):
        self.check("operators/ET", True, "X = A 'et' B;", "X = 'ET' A B;")
        self.check("operators/ET", False, "X = EXTR A 'ET';", "MESS 'ET';")
        self.check("language/ENTI", True, "I = 'entier' 7.9;")
        self.check("language/ENTI", False, "A = 'entier';", "MESS 'entier';")

    def test_typed_targets_define_their_name_and_not_their_type(self):
        deck = self.read("A*ENTIER = 3; B*'FLOTTANT' C * MOT = P 1; T . 1 = A;")
        self.assertFalse(deck.unparsed)
        self.assertEqual(deck.writes, {"A": 1, "B": 1, "C": 1})
        # The name hides an operator from then on, the type hides none.
        self.check("meshing/DROI", False, "D*FLOTTANT = 3.; L = P1 D 4 P2;")
        self.check("language/ENTI", True, "A*ENTIER = 3; I = ENTIER 7.9;")
        self.check("language/FLOT", True, "A*FLOTTANT = FLOTTANT 3;")
        for refused in ("A* = 3;", "A*3 = 3;", "A*(ENTIER) = 3;",
                        "A/ENTIER = 3;", "T . 1*ENTIER = 3;"):
            self.assertTrue(self.read(refused).unparsed, refused)

    def test_translations_chain_after_a_line_or_another_one(self):
        def calls(text):
            deck = self.read(text)
            self.assertFalse(deck.unparsed)
            return [(name, words) for name, words, _ in deck.calls]
        none = frozenset()
        self.assertEqual(calls("S = DROI 2 A B TRANS 1 V 'TRAN' 1 W;")[:1],
                         [("DROI", frozenset({"A", "B"}))])
        names = lambda text: [name for name, _ in calls(text)]
        self.assertEqual(names("S = DROI 2 A B TRANS 1 V 'TRAN' 1 W;"),
                         ["DROI", "TRAN", "TRAN"])
        self.assertEqual(names("S = A D 2 B TRAN 1 V;"), ["DROI", "TRAN"])
        self.assertEqual(names("S = L TRAN 1 V TRAN 1 W;"), ["TRAN", "TRAN"])
        # An option of VOLU, not an operator.
        self.assertEqual(calls("V = 1.; V = 1. VOLU 2 'TRAN' V;"),
                         [("VOLU", frozenset({"TRAN"}))])
        self.assertEqual(calls("V = 1.; V = VOLU V 2 'TRAN' V;"),
                         [("VOLU", frozenset({"TRAN"}))])
        self.assertEqual(calls("V = 1.; TRAN = 2; V = V D TRAN;"),
                         [("DROI", none)])

    def test_only_earlier_definitions_hide_an_operator(self):
        self.check("language/ENTI", True, "A=ENTIER 3.2; ENTIER=0;")
        self.check("language/ENTI", False, "ENTIER=0; A=ENTIER 3.2;")
        self.check("meshing/DROI", True, "L=P1 D 4 P2; D=3.;")
        self.check("meshing/DROI", False, "D=3.; L=P1 D 4 P2;")
        self.check("language/ENTI", True, "ENTIER=0; OUBL ENTIER; A=ENTIER 1.;")

    def test_a_procedure_hides_the_operator_it_is_named_after(self):
        svg = "OPTI 'TRAC' 'SVG'; "
        for key, setup, define, call in (
                ("visualization/OPTI_TRAC_SVG", "",
                 "DEBP OPTI A*'MOT' B*'MOT'; FINP;", "OPTI 'TRAC' 'SVG';"),
                ("visualization/TRAC", svg,
                 "DEBP TRAC S*'MOT'; FINP;", "TRAC S;"),
                ("visualization/DESS", svg,
                 "DEBP DESS S*'MOT'; FINP;", "DESS E;"),
                ("io/SORT", "", "DEBP SORT A*'MOT'; FINP;", "SORT 'CSV' L;"),
                ("io/SORT_CSV", "",
                 "DEBP SORT A*'MOT'; FINP;", "SORT 'CSV' L;"),
                ("language/ENTI", "",
                 "DEBP ENTI A*'FLOTTANT'; FINP;", "I = 'ENTI' 7.9;")):
            body = f"DEBP Q; {call} FINP;"
            # Called before the definition: the operator runs.
            self.check(key, True, f"{setup}{call} {define}",
                       f"{setup}{body} Q; {define}",
                       f"{setup}{body} Q; {define} Q;")
            # Called after it: the procedure runs, also from an earlier body.
            self.check(key, False, f"{setup}{define} {call}",
                       f"{setup}{body} {define} Q;",
                       f"{setup}{body} DEBP R; Q; FINP; {define} R;")

    def test_a_hiding_procedure_still_runs_its_body(self):
        deck = ("OPTI 'TRAC' 'SVG'; DEBP Q; OPTI 'X'; FINP;\n{}"
                "DEBP OPTI A*'MOT'; TRAC A; FINP;\n{}")
        self.check("visualization/TRAC", True,
                   deck.format("", "Q;"), deck.format("Q; ", "Q;"))
        # OPTI is first run after TRAC is hidden too, though Q ran before.
        self.check("visualization/TRAC", False,
                   deck.format("Q; ", "DEBP TRAC S*'MOT'; FINP; Q;"))

    def test_an_infix_operator_is_never_hidden(self):
        self.check("io/SORT", True, "DEBP SORT; FINP; 'CSV' SORT L;")

    def test_uncertain_definitions_claim_nothing(self):
        for text in (
                "SI V; ENTIER=0; FINSI; A=ENTIER 3.2;",
                "REPE B 2; A=ENTIER 3.2; ENTIER=0; FIN B;",
                "DEBP P; A=ENTIER 3.2; FINP; ENTIER=0; P;"):
            with self.subTest(text=text):
                deck = self.read(text)
                self.assertNotIn("ENTI", deck.ops)
                self.assertEqual(deck.ambiguous, {"ENTIER"})
        self.check("language/ENTI", True, "SI V; A=ENTIER 3.2; FINSI;")

    def test_a_script_the_parser_refuses_runs_nothing(self):
        for text in ("A = ENTIER 1.; SI V;", "A = ENTIER 1.; B = (2.;",
                     "A = ENTIER 1.; MESS 'open;", "A = ENTIER 1."):
            with self.subTest(text=text):
                deck = self.read(text)
                self.assertTrue(deck.unparsed)
                self.assertEqual(deck.ops, set())

    def test_nothing_is_read_after_the_final_fin(self):
        self.check("language/ENTI", False, "FIN; A = ENTIER 1.;")

    def test_operator_unknown_to_blood_is_still_a_call(self):
        self.check("solvers/RELA", True, "R = RELA 1. 'UX' P;")
        self.check("solvers/RELA", False, "RELA = 1.; R = RELA;",
                   "MESS 'RELA' 1.;")

    def test_operand_makers_link_assembly_and_integration(self):
        self.check("solvers/RIGI_ET_assembly", True,
                   "R = RIGI M C; K = R 'ET' B;")
        self.check("solvers/RIGI_ET_assembly", False,
                   "R = DROI 1 A B; K = R ET R; C = RIGI M X;")


class WitnessTest(unittest.TestCase):
    CALL = "I = ENTIER 7.9;\nMESS 'RESULT_ENTI' I;\n"

    def witnesses(self, text):
        return mapper().witnessed("language/ENTI",
                                  mapper().Deck("x", text))

    def test_direct_printed_result_is_a_witness(self):
        self.assertEqual(self.witnesses(self.CALL), ["RESULT_ENTI"])

    def test_static_mention_is_not_a_witness(self):
        call = self.CALL
        for name, text in {
                "false branch": f"SI FAUX;\n{call}FINSI;\n",
                "uncalled procedure": f"DEBP P;\n{call}FINP;\n",
                "empty loop": f"REPE B 0;\n{call}FIN B;\n",
                "after FIN": f"FIN;\n{call}",
                "FIN in a branch": f"SI VRAI;\n FIN;\nFINSI;\n{call}",
                "quoted word": "MESS 'RESULT_ENTI' 'ENTIER' 7.9;",
                "result not printed": "I = ENTIER 7.9;\nMESS 'RESULT_ENTI' 7;",
                "not the whole value": "I = 0 * (ENTIER 7.9);\n"
                                       "MESS 'RESULT_ENTI' I;",
                "reassigned": "I = ENTIER 7.9;\nI = 7;\n"
                              "MESS 'RESULT_ENTI' I;",
                "reassigned in a branch": "I = ENTIER 7.9;\nSI VRAI;\n"
                                          " I = 7;\nFINSI;\n"
                                          "MESS 'RESULT_ENTI' I;",
                "another print of the label": f"{call}MESS 'RESULT_ENTI' 7;",
                "label built at run time": f"{call}T = 'RESULT_ENTI';\n"
                                           "MESS T 7;",
                "text after the label":
                    "I = ENTIER 7.9;\nMESS 'RESULT_ENTI ignored' I;",
                "padded label":
                    "I = ENTIER 7.9;\nMESS ' RESULT_ENTI' I;",
                "extra operand": "I = ENTIER 7.9;\nMESS 'RESULT_ENTI' I 'x';",
                "left operand": f"{call}('RESULT_ENTI') MESS '7';",
                "MESS inside a value": f"{call}x = MESS 'a' 7;",
                "MESS in parentheses": f"{call}OPTI (MESS 'a' 7);",
                "label as a bare name": f"{call}MESS RESULT_ENTI 7;",
                "label joined at run time":
                    f"{call}MESS 'RESULT_' '+' 'ENTI' 7;",
                "unrelated left operand elsewhere": f"{call}1 MESS 'a';",
                "competing print first":
                    f"MESS 'RESULT_ENTI ignored' 9;\n{call}",
                "shadowed operator": "DEBP ENTIER X*FLOTTANT;\n"
                                     "FINP X;\n" + call,
                }.items():
            with self.subTest(name=name):
                self.assertEqual(self.witnesses(text), [], text)

    def test_reviewer_forgeries_stay_exposure(self):
        for name, prefix in {
                "false branch": "SI FAUX; I=ENTIER 7.9; MESS 'BAD' I; FINSI;",
                "uncalled procedure":
                    "DEBP P; I=ENTIER 7.9; MESS 'BAD' I; FINP;",
                }.items():
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                deck = root / "corpus/analytical/axial_bar.dgibi"
                deck.write_text(prefix + "\n" + deck.read_text("utf-8"),
                                "utf-8")
                witness = mapper()
                self.assertTrue(witness.DETECTORS["language/ENTI"](
                    witness.Deck("x", deck.read_text("utf-8"))))
                self.assertEqual(witness.witnessed(
                    "language/ENTI",
                    witness.Deck("x", deck.read_text("utf-8"))), [])

    def test_compared_line_is_the_only_one_and_holds_nothing_else(self):
        def run(stdout, stderr=""):
            return {"stdout": stdout.encode(), "stderr": stderr.encode()}

        line = " RESULT_ENTI 7\n"
        self.assertTrue(mapper().compared_line(run(line), "RESULT_ENTI"))
        for name, bad in {
                "earlier line": run(" RESULT_ENTI ignored 9\n" + line),
                "trailing text": run(" RESULT_ENTI 7 ignored\n"),
                "standard error": run("", line),
                "also on standard error": run(line, line),
                "absent": run("")}.items():
            with self.subTest(name=name):
                self.assertFalse(mapper().compared_line(bad, "RESULT_ENTI"))

    def test_competing_raw_line_refuses_the_proof(self):
        record = passing_case("axial_bar")
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            put_valid_summary(root, cases=[record])
            witness = mapper()
            labels = witness.witnessed("operators/EXTR", witness.Deck(
                "x", (root / "corpus/analytical/axial_bar.dgibi").read_text(
                    "utf-8")))
            for path in (root / "evidence/axial_bar").glob("*.stdout"):
                path.write_text("".join(
                    f" {label} ignored 9\n" for label in labels)
                    + path.read_text("utf-8"), "utf-8")
            mark_passed(root, "operators/EXTR", ["axial_bar"])
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("exactly one line", result.stderr)

    def test_label_must_be_a_compared_quantity(self):
        record = passing_case("axial_bar")
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            manifest = root / "corpus/manifest.json"
            data = json.loads(manifest.read_text("utf-8"))
            case = next(c for c in data["cases"] if c["id"] == "axial_bar")
            text = (root / "corpus/analytical/axial_bar.dgibi").read_text("utf-8")
            witness = mapper()
            for label in witness.witnessed("operators/EXTR",
                                           witness.Deck("x", text)):
                case["quantities"].pop(label, None)
            manifest.write_text(json.dumps(data), "utf-8")
            record["manifest_sha256"] = witness.digest(manifest.read_bytes())
            record["quantities"] = len(case["quantities"])
            put_valid_summary(root, cases=[record])
            mark_passed(root, "operators/EXTR", ["axial_bar"])
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("no execution witness for operators/EXTR",
                          result.stderr)


class EvidenceMappingTest(unittest.TestCase):
    """The committed inventory against the committed evidence."""

    def setUp(self):
        self.data = load_coverage(REPO)
        self.ledger, self.items = ledger_and_items(self.data)

    def test_rebuild_is_reproducible_and_matches_the_committed_files(self):
        result = subprocess.run([sys.executable, str(MAPPER)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            subprocess.run([sys.executable, str(root / "inventory" /
                            "summarize_coverage.py"), "--write"],
                           capture_output=True, check=True)
            self.assertEqual(
                (root / "inventory" / "COVERAGE.md").read_text("utf-8"),
                (REPO / "inventory" / "COVERAGE.md").read_text("utf-8"))

    def test_nothing_agrees_with_cast3m(self):
        self.assertEqual(
            [k for k, i in self.items.items() if i["status"] == "passed"], [])
        self.assertEqual(
            {c["blood_vs_cast3m"] for c in self.ledger.values()}, {"BLOCKED"})

    def test_exercised_families_are_linked_to_cases(self):
        for key, case_id in (
                ("thermal/convection", "thermal_1d_robin_convection"),
                ("thermal/transient_conduction", "thermal_transient_lumped"),
                ("dynamics/MASS", "modal_axial_bar"),
                ("couplings/thermo_mechanics", "thermo_mech_clamped_bar"),
                ("nonlinear/PASAPAS", "nonlinear_plastic_bar")):
            with self.subTest(item=key):
                item = self.items[key]
                self.assertEqual(item["status"], "blocked")
                self.assertIn(case_id,
                              item["exposure"]["blood_analytical_pass"])
                self.assertRegex(self.ledger[case_id]["input_sha256"],
                                 "^[0-9a-f]{64}$")

    NEGATIVE_HOLDOUT = ("inc4_neg_coq4_on_line", "inc4_neg_timo_on_surface",
                        "inc4_neg_axis_dime3")
    INCREMENT_4 = ("linear_mechanics/COQ4", "linear_mechanics/TIMO",
                   "solvers/RELA", "nonlinear/unilateral_contact")

    def test_increment_4_is_blocked_on_the_oracle_alone(self):
        self.assertEqual(
            [k for k, i in self.items.items() if i["status"] == "failed"], [])
        for case_id in self.NEGATIVE_HOLDOUT:
            self.assertEqual(self.ledger[case_id]["result"],
                             "expected_refusal")
        for key in self.INCREMENT_4:
            self.assertEqual(self.items[key]["status"], "blocked", key)

    def test_refusals_are_not_proof(self):
        del self.data["case_ledger"]
        ledger, items = ledger_and_items(failing_mapper().build(self.data))
        for case_id in self.NEGATIVE_HOLDOUT:
            self.assertEqual(ledger[case_id]["result"],
                             "refusal_non_probative")
        for key in self.INCREMENT_4:
            self.assertEqual(items[key]["status"], "failed", key)
        # Its only decks stopped or refused on something else.
        self.assertEqual(items["operators/RESU"]["status"], "untested")
        self.assertIn("in_failed_deck", items["operators/RESU"]["exposure"])

    def test_evidence_that_no_longer_matches_is_rejected(self):
        run = str(RUNS[0])
        for name, rel, message in (
                ("summary", f"{run}/summary.json", "sha256 differs"),
                ("deck", "corpus/analytical/axial_bar.dgibi",
                 "deck differs"),
                ("output", f"{run}/axial_bar/blood-1.stdout",
                 "differs from inventory/map_evidence.py rebuild"),
                ("missing", f"{run}/axial_bar/blood-2.stderr",
                 "missing or outside")):
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                if name == "missing":
                    (root / rel).unlink()
                else:
                    with (root / rel).open("a", encoding="utf-8") as handle:
                        handle.write("\n")
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(message, result.stderr)

    def test_hand_edited_derived_data_is_rejected(self):
        for name in ("untested_to_blocked", "failed_hidden", "no_runs",
                     "not_lower_bound"):
            with self.subTest(name=name), \
                    tempfile.TemporaryDirectory() as tmp:
                root = fixture_root(tmp)
                data = load_coverage(root)
                _, items = ledger_and_items(data)
                if name == "untested_to_blocked":
                    items["operators/RESU"].update(status="blocked", reason="x")
                elif name == "failed_hidden":
                    items["solvers/RELA"]["status"] = "untested"
                elif name == "no_runs":
                    del data["evidence_runs"]
                else:
                    data["denominator"]["is_lower_bound"] = False
                save_coverage(root, data)
                result = run_script(root, "--check")
                self.assertEqual(result.returncode, 1, result.stdout)

    def test_real_run_cannot_carry_a_passed_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fixture_root(tmp)
            put_valid_oracle(root)
            make_passed(root, evidence=(f"{RUNS[0]}/summary.json",))
            result = run_script(root, "--check")
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("oracle_verified == true", result.stderr)

    def test_fixtures_follow_the_real_writers(self):
        """Field paths the validator reads exist in what the tools write."""
        real = json.loads((REPO / RUNS[0] / "summary.json").read_text("utf-8"))
        fixture = harness_summary([])
        self.assertEqual(real["schema"], fixture["schema"])
        self.assertIs(real["proof_tiers"]["cast3m_numerical_comparison"]
                      ["oracle_verified"], False)
        self.assertIn("launcher_sha256", real["engines"]["cast3m"])
        self.assertNotIn("oracle_verified", real)
        with tempfile.TemporaryDirectory() as tmp:
            path = put_file(pathlib.Path(tmp), "oracle-manifest.json",
                            json.dumps(installed_manifest()))
            accepted = subprocess.run(
                [sys.executable, str(REPO / "scripts/cast3m_manifest.py"),
                 str(path), "install"], capture_output=True, text=True)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
        installer = (REPO / "scripts/install_cast3m.sh").read_text("utf-8")
        for field in installed_manifest():
            self.assertRegex(installer, rf"(?m)^\s*{field} ")


if __name__ == "__main__":
    unittest.main()
