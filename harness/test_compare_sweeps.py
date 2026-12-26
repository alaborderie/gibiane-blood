#!/usr/bin/env python3
"""Tests of compare_sweeps.py on made-up summaries and a fake engine."""
import contextlib
import copy
import hashlib
import io
import itertools
import json
import pathlib
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import compare_sweeps  # noqa: E402
from test_catalog_sweep import (  # noqa: E402
    BLOOD, ENGINE, REQUIRED, SANDBOXED, run_sweep)

OK = ("EXECUTED_NO_ERROR", 0, None, None)
TIMEOUT = ("TIMEOUT", None, None, None)
CRASH = ("CRASH", 139, "CRASH", "SIGSEGV")


def error(message, label="NON SUPPORTE", code=1):
    return ("ERROR", code, label, message)


MANU = error("MANU : option 'CHML'")
CHAN = error("CHAN : option 'CHAM' (disponibles : POI1, TRI3)")
MODE = error("MODE : modele ou element 'CHARGEMENT'")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def record(name, result, content=None, warnings=0, notes=0, drawing_notes=0,
           **assertions):
    status, code, label, message = result
    return {
        "suite": "dgibi", "deck": f"{name}.dgibi", "sha256": digest(content or name),
        "execution": {"status": status, "exit_code": code, "label": label,
                      "error": message, "warnings": warnings, "notes": notes,
                      "drawing_notes": drawing_notes,
                      "seconds": 10.1 if status == "TIMEOUT" else 0.1},
        "assertions": {"has_internal_test": False, "has_fin": True, "erre_fired": False,
                       "test_present_reached_end": False, **assertions},
        "oracle": {"status": "BLOCKED", "reason": "NONE"}}


def summary(records, binary="one", **run):
    return {
        "schema": "gibiane-catalog-sweep/v1",
        "run": {"started_at": "2026-01-01T00:00:00+00:00", "commit": "c" * 40,
                "catalog": "PRIVATE-catalogue", "blood_sha256": digest(binary),
                "runner_sha256": digest("runner"), "vocabulary_sha256": digest("words"),
                "data_sha256": digest("data"), "platform": "PRIVATE-host",
                "workers": 4, "memory_mib": 2048, "timeouts": {"dgibi": 10.0},
                "environment": {}, "private_copies": True, "mounts": "none", "load_average": [1.0, 1.0],
                "hashes_verified": f"{len(records)}/{len(records)}", **run},
        "suites": {"dgibi": compare_sweeps.sweep.aggregate(records)},
        "decks": records}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        (self.tmp / "notices" / "notice").mkdir(parents=True)
        (self.tmp / "notices" / "notice" / "CHARGEMENT.notice").touch()

    def run_tool(self, paths, *extra):
        self.err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(self.err):
            return compare_sweeps.main([*map(str, paths), "--out-dir",
                                        str(self.tmp / "out"), "--catalog-dir",
                                        str(self.tmp / "notices"), *extra])

    def compare(self, *summaries, expected=None, extra=()):
        paths = []
        for i, s in enumerate(summaries):
            paths.append(self.tmp / f"PRIVATE-{i}.json")
            paths[-1].write_text(json.dumps(s))
        n = len(summaries[0]["decks"]) if expected is None else expected
        code = self.run_tool(paths, "--expected-entries", str(n), *extra)
        if code == 2:
            return code, None
        return code, json.loads((self.tmp / "out" / "comparison.json").read_text())

    def pair(self, before, after, **kw):
        """The one comparison of two lists of records, or of two summaries."""
        a, b = (s if isinstance(s, dict) else summary(s, binary)
                for s, binary in ((before, "one"), (after, "two")))
        code, result = self.compare(a, b, **kw)
        return code, result["comparisons"][0]

    def assert_unreliable(self, code, pair, why):
        self.assertEqual((code, pair["verdict"]), (1, "NOT_RELIABLE"))
        self.assertIn(why, " ".join(pair["not_reliable_because"]))


class Counts(Case):
    def test_successes_regressions_and_moves_are_apart(self):
        code, c = self.pair(
            [record("a", MANU), record("b", CHAN), record("c", OK), record("d", MANU),
             record("e", MODE), record("f", OK), record("g", MODE)],
            [record("a", OK), record("b", OK), record("c", MODE), record("d", CHAN),
             record("e", MODE), record("f", OK), record("g", CRASH)])
        self.assertEqual((code, c["verdict"]), (0, "RELIABLE"))
        self.assertEqual({k: c[k] for k in (
            "compared_entries", "newly_finished", "regressions", "net",
            "moved_blockers", "unclear_moves", "same_blocker")},
            {"compared_entries": 7, "newly_finished": 2, "regressions": 1, "net": 1,
             "moved_blockers": 2, "unclear_moves": 0, "same_blocker": 1})
        self.assertIn({"before": "ERROR", "after": "CRASH", "entries": 1},
                      c["status_transitions"])

    def test_a_diagnostic_with_exit_0_is_no_success(self):
        ignored = error("SI attend un LOGIQUE, pas un MOT", "TYPE", 0)
        _, result = self.compare(summary([record("a", MANU)]),
                                 summary([record("a", ignored)], "two"))
        c = result["comparisons"][0]
        self.assertEqual((c["newly_finished"], c["moved_blockers"]), (0, 1))
        self.assertEqual(c["changes"]["rc0_with_diagnostic"], {"gained": 1, "lost": 0})
        self.assertEqual([r["rc0_with_diagnostic"] for r in result["runs"]], [0, 1])

    def test_end_assertions_and_oracle_are_apart(self):
        fired = record("a", error("ERRE declenche par le jeu", "ERREUR UTILISATEUR"),
                       has_internal_test=True, erre_fired=True)
        held = record("a", OK, has_internal_test=True, test_present_reached_end=True)
        _, result = self.compare(summary([fired]), summary([held], "two"))
        changes = result["comparisons"][0]["changes"]
        self.assertEqual(changes["erre_fired"], {"gained": 0, "lost": 1})
        self.assertEqual(changes["test_present_reached_end"], {"gained": 1, "lost": 0})
        for run in result["runs"]:
            self.assertEqual(run["oracle"],
                             {"status": "BLOCKED", "entries": 1, "proven": None})

    def test_warnings(self):
        _, result = self.compare(
            summary([record("a", OK), record("b", MANU, warnings=1)]),
            summary([record("a", OK, warnings=3), record("b", MANU)], "two"))
        self.assertEqual(result["comparisons"][0]["warnings"],
                         {"gained": 1, "lost": 1, "newly_finished": 0})
        self.assertEqual([r["warnings"] for r in result["runs"]], [
            {"lines": 1, "entries": 1, "finished_entries": 0},
            {"lines": 3, "entries": 1, "finished_entries": 1}])

    def test_notes_warnings_and_their_union(self):
        code, result = self.compare(
            summary([record(n, MANU) for n in "abcd"] + [record("e", OK, notes=1)]),
            summary([record("a", OK, notes=3, drawing_notes=2), record("b", OK, warnings=1),
                     record("c", OK, warnings=2, notes=1), record("d", OK),
                     record("e", OK)], "two"))
        after, c = result["runs"][1], result["comparisons"][0]
        self.assertEqual((code, c["verdict"]), (0, "RELIABLE"))
        self.assertEqual({k: list(after[k].values()) for k in compare_sweeps.MESSAGES}, {
            "warnings": [3, 2, 2], "notes": [4, 2, 2], "drawing_notes": [2, 1, 1],
            "warnings_or_notes": [7, 3, 3]})
        self.assertEqual({k: list(c[k].values()) for k in compare_sweeps.MESSAGES}, {
            "warnings": [2, 0, 2], "notes": [2, 1, 2], "drawing_notes": [1, 0, 1],
            "warnings_or_notes": [3, 1, 3]})
        text = (self.tmp / "out" / "comparison.md").read_text()
        self.assertIn("| Finished with a warning or a note | 1 | 3 |", text)
        self.assertIn("| With a note about a drawing, newly finished | 1 |", text)

    def test_notes_a_sweep_did_not_record_are_unknown(self):
        def before_notes(binary):
            s = summary([record("a", OK, warnings=1)], binary)
            for key in ("notes", "drawing_notes"):
                del s["decks"][0]["execution"][key]
            return s
        code, result = self.compare(before_notes("one"), before_notes("two"))
        c = result["comparisons"][0]
        self.assertEqual((code, c["reserved_because"]),
                         (3, ["notes are not recorded for 1 entries"]))
        for facts in (c, result["runs"][1]):
            self.assertIsNotNone(facts["warnings"])
            for kind in ("notes", "drawing_notes", "warnings_or_notes"):
                self.assertIsNone(facts[kind])
        self.assertIn("| Finished with a note | not recorded | not recorded |",
                      (self.tmp / "out" / "comparison.md").read_text())

    def test_the_format_of_a_comparison(self):
        """v2: `remarks` is a list of texts, `notes` counts or null."""
        new = summary([record("a", OK, notes=1)])
        legacy = copy.deepcopy(new)
        for key in ("warnings", "notes", "drawing_notes"):
            del legacy["decks"][0]["execution"][key]
        other = summary([record("a", OK, notes=1)], "two")
        same = "same binary twice: any change is noise, not progress"
        for name, before, after, remarks, recorded in (
                ("new", new, new, [same], True), ("new, two binaries", new, other, [], True),
                ("legacy", legacy, legacy, [same], False),
                ("legacy then new", legacy, new, [same], False)):
            with self.subTest(name):
                _, result = self.compare(before, after)
                self.assertEqual(result["schema"], "gibiane-sweep-comparison/v2")
                c = result["comparisons"][0]
                self.assertEqual(c["remarks"], remarks)
                self.assertEqual(c["notes"], {
                    "gained": 0, "lost": 0, "newly_finished": 0} if recorded else None)
                self.assertEqual(result["runs"][0]["notes"], {
                    "lines": 1, "entries": 1, "finished_entries": 1} if recorded else None)
                text = (self.tmp / "out" / "comparison.md").read_text()
                self.assertEqual([line for line in text.splitlines()
                                  if line.startswith("- Remark: ")],
                                 [f"- Remark: {r}." for r in remarks])
                self.assertNotIn("- Note: ", text)

    def test_a_comparison_is_not_read_as_a_sweep(self):
        s = summary([record("a", OK)])
        _, result = self.compare(s, s)
        for version in ("v1", "v2"):
            result["schema"] = f"gibiane-sweep-comparison/{version}"
            self.assertEqual(self.compare(s, result, expected=1)[0], 2)
            self.assertIn("R2: not a gibiane-catalog-sweep/v1 summary", self.err.getvalue())

    def test_paths_with_one_content_are_two_entries_and_one_content(self):
        before = [record("a", MANU, "same"), record("sub/a", MANU, "same"),
                  record("b", MANU), record("c", CHAN), record("d", CHAN)]
        after = [record("a", OK, "same"), record("sub/a", OK, "same"),
                 *before[2:]]
        code, result = self.compare(summary(before), summary(after, "two"))
        self.assertEqual(code, 0)
        self.assertEqual(result["comparisons"][0]["newly_finished"], 2)
        first = result["runs"][0]
        self.assertEqual((first["entries"], first["distinct_contents"]), (5, 4))
        self.assertEqual(
            [(b["blocker"]["error"].split("'")[1], b["entries"], b["distinct_contents"])
             for b in first["blockers"]], [("CHML", 3, 2), ("CHAM", 2, 2)])

    def test_a_longer_list_of_options_is_the_same_blocker(self):
        longer = error("CHAN : option 'CHAM' (disponibles : POI1, TRI3, QUAF)")
        code, c = self.pair([record("a", CHAN)], [record("a", longer)])
        self.assertEqual((code, c["same_blocker"], c["moved_blockers"]), (0, 1, 0))
        other = error("CHAN : option 'LIGNE' (disponibles : POI1, TRI3)")
        _, c = self.pair([record("a", CHAN)], [record("a", other)])
        self.assertEqual((c["same_blocker"], c["moved_blockers"]), (0, 1))

    def test_a_message_the_runner_does_not_know_is_no_proof_of_a_move(self):
        for hidden in ("CHAN : …", "diagnostic non reconnu"):
            code, c = self.pair([record("a", error(hidden))], [record("a", CHAN)])
            self.assertEqual((code, c["verdict"]), (3, "RESERVED"))
            self.assertEqual((c["unclear_moves"], c["moved_blockers"]), (1, 0))
        code, c = self.pair([record("a", error("CHAN : …"))], [record("a", MANU)])
        self.assertEqual((code, c["unclear_moves"], c["moved_blockers"]), (0, 0, 1))


class Chains(Case):
    def test_chains_over_several_runs(self):
        runs = [{"a": MANU, "b": MANU, "c": MANU, "d": MODE},
                {"a": CHAN, "b": CHAN, "c": MANU, "d": MODE},
                {"a": MODE, "b": MODE, "c": OK, "d": MODE},
                {"a": MODE, "b": OK, "c": MODE, "d": MODE}]
        code, result = self.compare(
            *(summary([record(n, r) for n, r in run.items()], str(i))
              for i, run in enumerate(runs)), extra=["--follow", "CHAN :"])
        self.assertEqual(code, 0)
        manu, chan, mode = ((("NON SUPPORTE", s),) for s in (
            "MANU : option 'CHML'", "CHAN : option 'CHAM'",
            "MODE : modele ou element 'CHARGEMENT'"))
        ok = ((None, None),)
        self.assertEqual(
            {tuple((s["label"], s["error"]) for s in c["steps"]):
             (c["entries"], c["finished"]) for c in result["chains"]},
            {manu + chan + mode: (1, False), manu + chan + mode + ok: (1, True),
             manu + ok + mode: (1, False)})
        self.assertEqual([(f["entries"], f["finished"]) for f in result["followed"]],
                         [(2, 1)])
        self.assertEqual([(c["before"], c["after"]) for c in result["comparisons"]],
                         [("R1", "R2"), ("R2", "R3"), ("R3", "R4"), ("R1", "R4")])
        last = result["comparisons"][-1]
        self.assertEqual((last["newly_finished"], last["regressions"]), (1, 0))

    def followed(self, *runs):
        code, result = self.compare(*(summary(run, str(i)) for i, run in enumerate(runs)),
                                    extra=["--follow", "MANU :"])
        f = result["followed"][0]
        return code, f["entries"], f["finished"], result["chains_leave_out"]

    def test_only_an_entry_all_runs_hold_unchanged_has_a_chain(self):
        kept = [record("k", MANU)], [record("k", OK)]
        self.assertEqual(self.followed(*kept), (0, 1, 1, {
            "not_in_every_run": 0, "duplicated": 0, "changed_content": 0}))
        for reason, before, after in (
                ("changed_content", [record("a", MANU, "x")], [record("a", OK, "y")]),
                ("not_in_every_run", [record("a", MANU)], [record("b", OK)]),
                ("duplicated", [record("a", MANU)], [record("a", OK), record("a", OK)])):
            with self.subTest(reason):
                code, entries, finished, left = self.followed(
                    kept[0] + before, kept[1] + after)
                self.assertEqual((code, entries, finished), (1, 1, 1))
                self.assertGreater(left.pop(reason), 0)
                self.assertEqual(set(left.values()), {0})

    def test_a_content_that_changes_and_comes_back_has_no_chain(self):
        runs = [record("a", MANU, "x")], [record("a", CHAN, "y")], [record("a", OK, "x")]
        code, entries, _, left = self.followed(*runs)
        self.assertEqual((code, entries, left["changed_content"]), (1, 0, 1))

    def test_the_report_gives_the_verdict_and_what_is_left_out(self):
        self.followed([record("a", MANU, "x"), record("b", MANU)],
                      [record("a", OK, "y"), record("b", OK)])
        text = (self.tmp / "out" / "comparison.md").read_text()
        self.assertIn("## Chains with `MANU :`: NOT_RELIABLE", text)
        self.assertIn("Entries left out: 1 changed content.", text)


class Reliability(Case):
    def test_missing_and_added_entries(self):
        code, c = self.pair([record("a", MANU), record("b", MANU)],
                            [record("a", MANU), record("c", OK)])
        self.assert_unreliable(code, c, "1 before, 1 after")
        self.assertEqual((c["compared_entries"], c["newly_finished"]), (1, 0))

    def test_an_entry_missing_from_both_runs(self):
        code, c = self.pair([record("a", OK)], [record("a", OK)], expected=2)
        self.assert_unreliable(code, c, "1 distinct entries, 2 expected")

    def test_the_whole_corpus_is_expected_by_default(self):
        paths = [self.tmp / f"{i}.json" for i in range(2)]
        for n, code in ((1545, 0), (1544, 1)):
            records = [record(str(i), MANU) for i in range(n)]
            for i, path in enumerate(paths):
                path.write_text(json.dumps(summary(records, str(i))))
            self.assertEqual(self.run_tool(paths), code, n)

    def test_a_duplicate_is_not_counted_as_a_result(self):
        code, c = self.pair([record("a", MANU), record("b", MANU)],
                            [record("a", MANU), record("a", OK), record("b", MANU)])
        self.assert_unreliable(code, c, "1 entries recorded more than once")
        self.assertEqual((c["compared_entries"], c["newly_finished"]), (1, 0))

    def test_changed_content(self):
        code, c = self.pair([record("a", MANU, "x")], [record("a", OK, "y")])
        self.assert_unreliable(code, c, "1 entries changed content")
        self.assertEqual(c["newly_finished"], 0)

    def test_conditions_that_differ(self):
        records = [record("a", OK)]
        for key, value in {
                "workers": 8, "memory_mib": 4096, "timeouts": {"dgibi": 30.0},
                "platform": "other", "catalog": "other", "mounts": "other",
                "environment": {"A": "b"}, "runner_sha256": digest("x"),
                "vocabulary_sha256": digest("x"), "data_sha256": digest("x")}.items():
            with self.subTest(key):
                code, c = self.pair(records, summary(records, "two", **{key: value}))
                self.assert_unreliable(code, c, f"{key} differs")

    def test_contents_not_verified_or_no_digest_of_the_binary(self):
        records = [record("a", OK)]
        code, c = self.pair(records, summary(records, "two", hashes_verified="0/1"))
        self.assert_unreliable(code, c, "SHA256SUMS")
        after = summary(records, "two")
        del after["run"]["blood_sha256"]
        code, c = self.pair(records, after)
        self.assert_unreliable(code, c, "digest of the binary")

    def test_conditions_that_no_sweep_records_are_refused(self):
        # The same in both runs: being equal does not make them conditions.
        for key, values in {
                "data_sha256": ("?", None, "A" * 64), "runner_sha256": ("", 1),
                "vocabulary_sha256": ("0" * 63,), "blood_sha256": ("x", None),
                "timeouts": ({}, None, 10, {"dgibi": 0}, {"dgibi": True},
                             {"dgibi": "10"}, {"dgibi": float("nan")},
                             {"dgibi": float("inf")}, {"other": 10.0},
                             {"dgibi": 10.0, "verification_Cast3M": 30.0}),
                "workers": (0, -1, True, 2.5, "4", None), "memory_mib": (0, True, None),
                "environment": (None, [], {"A": 1}), "platform": ("", None, 3),
                "mounts": ("", None), "catalog": ("", None), "commit": ("main", 3),
                "started_at": ("yesterday", None), "private_copies": (False, 1, None),
                "load_average": (None, [1.0], [1.0, -1]),
                "hashes_verified": ("all", None, 1)}.items():
            for value in values:
                with self.subTest(key, value=value):
                    bad = summary([record("a", OK)], **{key: value})
                    self.assertEqual(self.compare(bad, bad)[0], 2)
                    self.assertIn("R1", self.err.getvalue())

    def test_the_conditions_a_sweep_can_record_are_accepted(self):
        for change in ({"workers": 1}, {"timeouts": {"dgibi": 1}}, {"commit": None},
                       {"environment": {"A": ""}}, {"load_average": [0, 0.5]}):
            with self.subTest(change):
                good = summary([record("a", OK)], **change)
                self.assertEqual(self.compare(good, good)[0], 0)

    def test_a_run_that_does_not_attest_its_inputs_is_reserved(self):
        after = summary([record("a", OK)], "two")
        del after["run"]["private_copies"]
        code, c = self.pair([record("a", OK)], after)
        self.assertEqual((code, c["verdict"]), (3, "RESERVED"))

    def test_totals_that_are_not_those_of_the_records(self):
        for key, inner in (("execution", "ERROR"), ("assertions", "erre_fired")):
            damaged = summary([record("a", OK)], "two")
            damaged["suites"]["dgibi"][key][inner] = 1
            code, c = self.pair([record("a", OK)], damaged)
            self.assert_unreliable(code, c, "totals")

    TESTED = {"has_internal_test": True, "test_present_reached_end": True}

    def test_a_fact_of_the_script_that_changes_is_no_gain(self):
        other = record("b", MANU)
        full = record("a", OK, **self.TESTED)
        for name, before in {
                "FIN": record("a", OK, has_internal_test=True, has_fin=False),
                "test": record("a", OK)}.items():
            for one, two in ((before, full), (full, before)):
                with self.subTest(name, gain=two is full):
                    code, c = self.pair([one, other], [two, other])
                    self.assert_unreliable(code, c, "1 contents have a test or a FIN")
                    self.assertEqual(c["contradictory_contents"], 1)
                    self.assertEqual(c["changes"]["test_present_reached_end"],
                                     {"gained": 0, "lost": 0})
                    self.assertEqual(c["compared_entries"], 2)

    def test_a_script_with_the_same_facts_can_gain(self):
        code, c = self.pair([record("a", MANU, has_internal_test=True)],
                            [record("a", OK, **self.TESTED)])
        self.assertEqual((code, c["contradictory_contents"]), (0, 0))
        self.assertEqual(c["changes"]["test_present_reached_end"], {"gained": 1, "lost": 0})

    def test_a_blocked_script_has_the_same_facts_too(self):
        code, c = self.pair([record("a", MANU)], [record("a", CHAN, has_internal_test=True)])
        self.assert_unreliable(code, c, "1 contents")

    def test_one_content_at_two_paths_has_one_set_of_facts(self):
        run = [record("a", OK, "same"), record("b", OK, "same", **self.TESTED)]
        code, c = self.pair(run, run)
        self.assert_unreliable(code, c, "1 contents")
        self.assertEqual(self.pair(run[:1] + [record("b", OK, "same")], run[:1] + [
            record("b", OK, "same")])[0], 0)

    def test_facts_are_checked_between_runs_that_are_not_adjacent(self):
        # R1 and R3 are never compared: only the content links them.
        plain, tested = record("a", OK, "x"), record("a", OK, "x", **self.TESTED)
        between = record("a", OK, "y")
        code, result = self.compare(*(summary([r], str(i)) for i, r in enumerate(
            (plain, between, tested, between))))
        self.assertEqual(code, 1)
        self.assertEqual([c["contradictory_contents"] for c in result["comparisons"]],
                         [1, 1, 1, 1])
        code, result = self.compare(*(summary([r], str(i)) for i, r in enumerate(
            (plain, between, plain, between))))
        self.assertEqual([c["contradictory_contents"] for c in result["comparisons"]],
                         [0, 0, 0, 0])

    def old(self, binary, commit):
        s = summary([record("a", OK)], binary, commit=commit * 40)
        for key in ("runner_sha256", "vocabulary_sha256", "data_sha256",
                    "private_copies"):
            del s["run"][key]
        for key in ("warnings", "notes", "drawing_notes"):
            del s["decks"][0]["execution"][key]
        return s

    def test_what_old_sweeps_did_not_record_is_unknown_not_equal(self):
        code, result = self.compare(self.old("one", "c"), self.old("two", "c"))
        c = result["comparisons"][0]
        self.assertEqual((code, c["verdict"], c["warnings"]), (3, "RESERVED", None))
        self.assertIsNone(result["runs"][0]["warnings"])
        self.assertIn("warnings are not recorded", " ".join(c["reserved_because"]))
        code, c = self.pair(self.old("one", "c"), self.old("two", "d"))
        self.assert_unreliable(code, c, "commit differs")

    def test_a_change_of_timeout_is_reserved(self):
        code, c = self.pair([record("a", TIMEOUT)], [record("a", OK)])
        self.assertEqual((code, c["verdict"], c["newly_finished"]), (3, "RESERVED", 1))
        code, c = self.pair([record("a", TIMEOUT)], [record("a", TIMEOUT)])
        self.assertEqual((code, c["same_blocker"]), (0, 1))

    def test_the_same_binary_twice_is_said(self):
        same = summary([record("a", OK)])
        _, c = self.pair(same, same)
        self.assertIn("same binary", c["remarks"][0])

    def refuse(self, bad):
        self.assertEqual(self.compare(summary([record("a", OK)]), bad)[0], 2)
        self.assertIn("R2", self.err.getvalue())
        self.assertNotIn("SECRET", self.err.getvalue())
        self.assertFalse((self.tmp / "out").exists())

    def test_damaged_summaries_are_refused(self):
        for name, change in {
                "schema": lambda s: s.update(schema="SECRET"),
                "no decks": lambda s: s.pop("decks"),
                "empty decks": lambda s: s.update(decks=[]),
                "record": lambda s: s["decks"].append("SECRET"),
                "digest": lambda s: s["decks"][0].update(sha256="SECRET"),
                "suite": lambda s: s["decks"][0].update(suite="SECRET"),
                "seconds": lambda s: s["decks"][0]["execution"].update(seconds=-1),
                "warnings": lambda s: s["decks"][0]["execution"].update(warnings=None),
                "notes": lambda s: s["decks"][0]["execution"].update(notes=-1),
                "more drawing notes than notes": lambda s: s["decks"][0]["execution"].update(
                    notes=1, drawing_notes=2),
                "drawing notes without notes": lambda s: s["decks"][0]["execution"].pop("notes"),
                "notes without drawing notes": lambda s: s["decks"][0]["execution"].pop(
                    "drawing_notes"),
                "notes without warnings": lambda s: s["decks"][0]["execution"].pop("warnings"),
                "oracle": lambda s: s["decks"][0]["oracle"].update(status="PASS"),
                **{f"path {p}": lambda s, p=p: s["decks"][0].update(deck=p) for p in (
                    "/SECRET.dgibi", "../SECRET.dgibi", "./a.dgibi", "b//a.dgibi",
                    "SECRET", "\ud800.dgibi")}}.items():
            with self.subTest(name):
                bad = summary([record("a", OK)], "two")
                change(bad)
                self.refuse(bad)

    def test_a_key_given_twice_is_refused(self):
        path = self.tmp / "twice.json"
        good = json.dumps(summary([record("a", OK)]))
        path.write_text(good.replace('"workers": 4', '"workers": 4, "workers": 4'))
        self.assertEqual(self.run_tool([path, path], "--expected-entries", "1"), 2)
        path.write_text(good)
        self.assertEqual(self.run_tool([path, path], "--expected-entries", "1"), 0)

    def test_results_that_contradict_themselves_are_refused(self):
        user = ("ERROR", 1, "ERREUR UTILISATEUR", "ERRE declenche par le jeu")
        early = record("a", TIMEOUT)
        early["execution"]["seconds"] = 3.0
        for name, bad in {
                "finished, ERRE fired": record("a", OK, erre_fired=True),
                "finished, test reached, no test": record(
                    "a", OK, test_present_reached_end=True),
                "finished, test reached, no FIN": record(
                    "a", OK, has_internal_test=True, has_fin=False,
                    test_present_reached_end=True),
                "finished, test there, not reached": record("a", OK, has_internal_test=True),
                "error, test reached": record("a", MANU, has_internal_test=True,
                                              test_present_reached_end=True),
                "ERRE is the blocker, not fired": record("a", user),
                "finished, exit 1": record("a", ("EXECUTED_NO_ERROR", 1, None, None)),
                "finished, exit false": record("a", ("EXECUTED_NO_ERROR", False, None, None)),
                "finished, error": record("a", ("EXECUTED_NO_ERROR", 0, "TYPE", "x")),
                "error, no message": record("a", ("ERROR", 1, "TYPE", None)),
                "error, crash code": record("a", ("ERROR", 139, "TYPE", "x")),
                "error, unknown label": record("a", ("ERROR", 1, "SECRET", "x")),
                "crash, exit 1": record("a", ("CRASH", 1, "CRASH", "exit 1")),
                "crash, other signal": record("a", ("CRASH", 139, "CRASH", "SECRET")),
                "timeout, exit 1": record("a", ("TIMEOUT", 1, None, None)),
                "timeout before the limit": early,
                "unknown status": record("a", ("SECRET", 0, None, None))}.items():
            with self.subTest(name):
                good = summary([record("a", OK)], "two")
                good["decks"] = [bad]
                self.refuse(good)

    def test_erre_cannot_fire_without_a_diagnostic(self):
        results = ("ERROR", 2, "SANS DIAGNOSTIC", "exit 2"), TIMEOUT
        for result in results:
            with self.subTest(result):
                self.refuse(summary([record("a", result, has_internal_test=True,
                                            erre_fired=True)], "two"))
        for result in results:
            with self.subTest(result, fired=False):
                quiet = record("a", result, has_internal_test=True)
                self.assertEqual(self.pair([quiet], [quiet])[0], 0)

    def test_the_results_accepted_are_those_the_runner_writes(self):
        """Every mix of the fields, against what run_deck makes of every ending."""
        sweep = compare_sweeps.sweep
        codes = (None, 0, 1, 2, 77, 99, 100, 101, 139, -9)
        first = ("TYPE", "SI attend un LOGIQUE, pas un MOT")
        user = (sweep.USER_ERROR, "text of the deck")
        deck = self.tmp / "a.dgibi"
        fields = ("has_internal_test", "has_fin", "erre_fired", "test_present_reached_end")

        def key(r):
            e = r["execution"]
            return (e["status"], e["exit_code"], e["label"], e["error"],
                    *(r["assertions"][f] for f in fields))
        written = {}
        for code, (diagnostic, erre), source in itertools.product(
                codes, ((None, False), (first, False), (first, True), (user, True)),
                ("FIN;", "ERRE 5; FIN;", "ERRE 5;", "X = 1;")):
            deck.write_text(source)
            with unittest.mock.patch.object(sweep, "Sandbox") as sandbox:
                sandbox.run.return_value = (
                    code, diagnostic, erre, dict.fromkeys(sweep.MESSAGES, 0), "", 10.1)
                made = sweep.run_deck(sandbox, "dgibi", self.tmp, deck, 10)
            written[key(made)] = made
        blockers = {k[2:4] for k in written} | {("CRASH", None), (None, "exit 2")}
        self.assertEqual({k[0] for k in written}, set(sweep.STATUSES))
        self.assertIn(("CRASH", 139, "CRASH", "SIGSEGV", True, True, True, False), written)
        accepted = set()
        for status, code, blocker, flags in itertools.product(
                sweep.STATUSES, codes, blockers, itertools.product((True, False), repeat=4)):
            made = record("a", (status, code, *blocker), **dict(zip(fields, flags)))
            made["execution"]["seconds"] = 10.1
            with contextlib.suppress(ValueError):
                compare_sweeps.check_record(made, {"dgibi": 10})
                accepted.add(key(made))
        self.assertEqual(accepted, set(written))

    def test_every_coherent_result_is_accepted(self):
        fired = record("a", ("ERROR", 1, "ERREUR UTILISATEUR", "ERRE declenche par le jeu"),
                       has_internal_test=True, erre_fired=True)
        for good in (
                fired, record("a", MANU, erre_fired=True), record("a", CRASH),
                record("a", ("CRASH", 101, "CRASH", "exit 101")), record("a", TIMEOUT),
                record("a", CRASH, erre_fired=True),
                record("a", ("TIMEOUT", None, *MANU[2:]), erre_fired=True),
                record("a", ("TIMEOUT", None, *MANU[2:])),
                record("a", ("ERROR", 2, "SANS DIAGNOSTIC", "exit 2")),
                record("a", OK, has_internal_test=True, has_fin=False)):
            with self.subTest(good["execution"]):
                self.assertEqual(self.pair([good], [good])[0], 0)


class Privacy(Case):
    RAW = "/deck/SECRET.dgibi : text of the deck"

    def published(self):
        return [p.read_text() for p in sorted((self.tmp / "out").iterdir())]

    def assert_nothing_private(self, *private):
        for text in [*self.published(), self.err.getvalue()]:
            for word in private:
                self.assertNotIn(word, text)

    def test_a_raw_diagnostic_is_not_published(self):
        for raw in (self.RAW, "SECRET", "CHAN : option 'SECRET'",
                    "MANU : option 'CHML' SECRET", "CHAN : SECRET (disponibles : SECRET)",
                    "lecture impossible de /home/SECRET (octet 123456789)"):
            for status, code in (("ERROR", 1), ("TIMEOUT", None)):
                with self.subTest(raw, status=status):
                    hidden = record("a", (status, code, "TYPE", raw))
                    self.compare(summary([hidden]), summary([record("a", OK)], "two"),
                                 summary([hidden], "three"), extra=["--follow", raw])
                    self.assert_nothing_private("SECRET", "123456789", "of the deck")

    def test_hidden_classes_stay_apart(self):
        code, result = self.compare(
            summary([record("a", error("CHAN : SECRET one")),
                     record("b", error("CHAN : SECRET one"))]),
            summary([record("a", error("CHAN : SECRET two")),
                     record("b", error("CHAN : SECRET one"))], "two"))
        c = result["comparisons"][0]
        self.assertEqual((c["moved_blockers"], c["same_blocker"]), (1, 1))
        self.assertEqual(result["partly_hidden_blockers"], 2)
        self.assertEqual(len({b["blocker"]["error"] for b in result["runs"][1]["blockers"]}), 2)
        self.assert_nothing_private("SECRET")

    def test_a_followed_text_is_given_back_only_when_it_is_public(self):
        runs = summary([record("a", MANU)]), summary([record("a", OK)], "two")
        for text, shown in (("MANU :", "MANU :"), (self.RAW, None), ("SECRET", None)):
            _, result = self.compare(*runs, extra=["--follow", text])
            f = result["followed"][0]
            self.assertEqual((f["text"], f["entries"]), (shown, 1 if shown else 0))
            self.assert_nothing_private("SECRET")

    def test_a_blocker_that_never_changes_is_followed_without_a_chain(self):
        a = [record("a", MODE), record("b", MODE), record("c", MANU)]
        b = [record("a", MODE), record("b", MODE), record("c", OK)]
        self.compare(summary(a), summary(b, "two"), extra=[
            "--follow", "'CHARGEMENT'", "--follow", "MANU :", "--follow", "SECRET"])
        result = json.loads((self.tmp / "out" / "comparison.json").read_text())
        self.assertEqual(
            [(f["text"], f["blocked_entries"], f["entries"]) for f in result["followed"]],
            [("'CHARGEMENT'", {"R1": 2, "R2": 2}, 0), ("MANU :", {"R1": 1, "R2": 0}, 1),
             (None, {"R1": 0, "R2": 0}, 0)])
        _, constant, moved, unknown = (self.tmp / "out" / "comparison.md").read_text(
            ).split("## Chains with ")
        self.assertIn("Entries blocked there: 2 in R1, 2 in R2.", constant)
        self.assertIn("No chain of changes has it.", constant)
        self.assertNotIn("No chain", moved)
        self.assertIn("1 finished in the last run", moved)
        self.assertIn("Entries blocked there: 0 in R1, 0 in R2.", unknown)
        self.assert_nothing_private("SECRET")

    def test_errors_about_arguments_and_directories_quote_nothing(self):
        s = summary([record("a", OK)])
        (self.tmp / "SECRET-file").touch()
        (self.tmp / "SECRET-link").symlink_to(self.tmp)
        for where in ("SECRET-file", "SECRET-file/sub", "SECRET-link/sub"):
            code, _ = self.compare(s, s, extra=["--details-dir", str(self.tmp / where)])
            self.assertEqual(code, 2)
            self.assertNotIn("SECRET", self.err.getvalue())
        for extra in (["--top", "SECRET"], ["--SECRET"]):
            with self.assertRaises(SystemExit):
                self.compare(s, s, extra=extra)
            self.assertNotIn("SECRET", self.err.getvalue())

    def test_parts_that_join_alike_are_two_blockers(self):
        outcome = compare_sweeps.Outcome
        for a, b in ((outcome("ERROR", "A", "B | C"), outcome("ERROR", "A | B", "C")),
                     (outcome("CRASH", "CRASH", "X"), outcome("ERROR", "CRASH", "X"))):
            published = compare_sweeps.Publisher([a, b])
            self.assertNotEqual(a, b)
            self.assertNotEqual(published(a), published(b))
        # A TIMEOUT with a diagnostic is not that diagnostic.
        _, c = self.pair([record("a", ("TIMEOUT", None, *MANU[2:]))], [record("a", MANU)])
        self.assertEqual((c["moved_blockers"], c["same_blocker"]), (1, 0))

    def test_names_go_to_the_details_only(self):
        before = [record("SECRETDECK", MANU), record("GONEDECK", MANU)]
        details = self.tmp / "details"
        self.compare(summary(before), summary([record("SECRETDECK", OK)], "two"),
                     extra=["--details-dir", str(details)])
        for path in (self.tmp / "out").iterdir():
            text = path.read_text()
            for private in ("DECK", "PRIVATE", ".dgibi", str(self.tmp)):
                self.assertNotIn(private, text, path.name)
        named = json.loads((details / "details.json").read_text())[0]
        self.assertEqual(named["newly_finished"], ["dgibi/SECRETDECK.dgibi"])
        self.assertEqual(named["only_before"], ["dgibi/GONEDECK.dgibi"])

    def test_details_are_refused_in_a_git_work_tree(self):
        (self.tmp / "tree").mkdir()
        (self.tmp / "tree" / ".git").write_text("gitdir: elsewhere\n")
        (self.tmp / "link").symlink_to(self.tmp / "tree")
        s = summary([record("a", OK)])
        for where in ("tree", "tree/new/sub", "link/sub"):
            with self.assertRaises(SystemExit) as stop:
                self.compare(s, s, extra=["--details-dir", str(self.tmp / where)])
            self.assertEqual(stop.exception.code, 2)
        self.assertEqual([p.name for p in (self.tmp / "tree").iterdir()], [".git"])

    def test_the_same_input_gives_the_same_bytes(self):
        a, b = summary([record("a", MANU), record("b", CHAN)]), \
            summary([record("b", MODE), record("a", OK)], "two")
        seen = []
        for _ in range(2):
            self.compare(a, b)
            seen.append([(self.tmp / "out" / n).read_bytes()
                         for n in ("comparison.json", "comparison.md")])
        self.assertEqual(*seen)


@unittest.skipUnless(SANDBOXED or REQUIRED, "needs bwrap and prlimit")
class EndToEnd(Case):
    def test_erre_before_every_ending_of_a_real_run_is_read(self):
        # A loaded machine can take over a second to start the sandbox. The two
        # sleeping scripts reach any limit below their own end.
        limit, sleep = 10, 30
        catalog, binary = self.tmp / "catalog", self.tmp / "engine"
        engine = ENGINE.replace("case $action in", """case $action in
  late-*) echo "***** ERREUR [ERREUR UTILISATEUR] ligne:3 : erreur 5" ;;
esac
case $action in
  late-crash) kill -SEGV $$ ;;
  late-sleep) sleep %d ;;
  late-exit) exit 2 ;;""" % sleep)
        self.assertNotEqual(engine, ENGINE)
        self.assertIn(f"  sleep) sleep {sleep} ;;", engine)
        binary.write_text(engine)
        binary.chmod(0o755)
        names = ("late-crash", "late-sleep", "late-exit", "late-end", "ignored", "usage",
                 "sleep", "signal", "trap", "ok")
        (catalog / "dgibi").mkdir(parents=True)
        for name in names:
            (catalog / "dgibi" / f"{name}.dgibi").write_text(f"* {name}\nERRE 5;\nFIN;\n")
        out = self.tmp / "sweep"
        self.assertEqual(run_sweep(catalog, out, binary, "--suite", "dgibi",
                                   "--timeout", str(limit)), 0)
        made = json.loads((out / "summary.json").read_text())
        self.assertEqual({r["deck"][:-6]: (r["execution"]["status"],
                                           r["assertions"]["erre_fired"])
                          for r in made["decks"]}, {
            "late-crash": ("CRASH", True), "late-sleep": ("TIMEOUT", True),
            "late-exit": ("ERROR", True), "late-end": ("ERROR", True),
            "ignored": ("ERROR", True), "usage": ("ERROR", False),
            "sleep": ("TIMEOUT", False), "signal": ("CRASH", False),
            "trap": ("CRASH", False), "ok": ("EXECUTED_NO_ERROR", False)})
        runs = {r["deck"][:-6]: r["execution"] for r in made["decks"]}
        self.assertEqual({name: runs[name]["exit_code"] for name in (
            "late-crash", "signal", "trap", "late-sleep", "sleep")}, {
            "late-crash": 139, "signal": 139, "trap": 101, "late-sleep": None, "sleep": None})
        for name in ("late-sleep", "sleep"):
            self.assertGreaterEqual(runs[name]["seconds"], limit)
            self.assertLess(runs[name]["seconds"], sleep)
        # This catalogue has no SHA256SUMS: read, and not trusted for that only.
        code, result = self.compare(made, made)
        self.assertEqual((code, {w.partition(": ")[2] for w in result["comparisons"][0][
            "not_reliable_because"]}), (1, {
                "not every content matches the catalogue's SHA256SUMS"}))

    def test_two_real_sweeps_of_a_fake_engine(self):
        catalog, summaries = self.tmp / "catalog", []
        for name in ("ok", "unknown", "erre", "warned"):
            path = catalog / "dgibi" / f"{name}.dgibi"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"* {name}\nFIN;\n")
        (catalog / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  dgibi/{p.name}\n"
            for p in (catalog / "dgibi").iterdir()))
        for name, engine in (("before", ENGINE), ("after", ENGINE.replace(
                "  erre) fail", "  erre) echo done ;;\n  never) fail"))):
            binary = self.tmp / name
            binary.write_text(engine)
            binary.chmod(0o755)
            out = self.tmp / f"{name}-out"
            self.assertEqual(run_sweep(catalog, out, binary, "--suite", "dgibi"), 0)
            summaries.append(json.loads((out / "summary.json").read_text()))
        code, result = self.compare(*summaries)
        c = result["comparisons"][0]
        self.assertEqual((code, c["not_reliable_because"], c["reserved_because"]),
                         (0, [], []))
        self.assertEqual((c["newly_finished"], c["regressions"], c["same_blocker"]),
                         (1, 0, 1))
        self.assertEqual(result["runs"][1]["warnings"],
                         {"lines": 2, "entries": 1, "finished_entries": 1})


@unittest.skipUnless(REQUIRED or (SANDBOXED and BLOOD.is_file()),
                     "needs bwrap, prlimit and a built gibiane-blood")
class RealEngine(Case):
    """From scripts to the comparison, with the engine itself."""

    LINE = "OPTI DIME 2 ELEM SEG2; A = 0. 0.; B = 1. 0.;\n"
    WARN = "C = 0. 1.002; D = CERC 4 B A C;\n"
    DECKS = {
        "plain": "MESS 'note : by the deck'; FIN;\n",
        "drawn": LINE + "L = DROI 2 A B; TRAC L; TRAC L; FIN;\n",
        "warned": LINE + WARN + "FIN;\n",
        "both": LINE + WARN + "TRAC D; FIN;\n",
        "other": "FINSI; FIN;\n",
        "tested": "SI (1 EGA 2); ERRE 5; FINSI; FIN;\n",
        "fired": "ERRE 5; FIN;\n",
        "blocked": "SECRETNAME 1; FIN;\n",
    }

    def test_real_scripts_from_the_sweep_to_the_comparison(self):
        decks = self.tmp / "catalog" / "dgibi"
        decks.mkdir(parents=True)
        for name, source in self.DECKS.items():
            (decks / f"{name}.dgibi").write_text(source)
        sums = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in decks.iterdir()}
        (decks.parent / "SHA256SUMS").write_text("".join(
            f"{sha}  dgibi/{p.name}\n" for p, sha in sums.items()))
        nothing = self.tmp / "nothing"
        nothing.write_text("#!/bin/sh\n[ \"$1\" = --version ] || exit 2\n")
        nothing.chmod(0o755)
        made = []
        for i, engine in enumerate((nothing, BLOOD, BLOOD)):
            out = self.tmp / f"sweep-{i}"
            self.assertEqual(run_sweep(decks.parent, out, engine, "--suite", "dgibi"), 0)
            made.append(json.loads((out / "summary.json").read_text()))
        self.assertEqual({p: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in decks.iterdir()}, sums)
        code, result = self.compare(*made)
        self.assertEqual((code, result["verdict"]), (0, "RELIABLE"), result["comparisons"])
        gain, again, _ = result["comparisons"]
        self.assertEqual((gain["newly_finished"], gain["regressions"]), (6, 0))
        self.assertEqual({k: gain[k]["newly_finished"] for k in compare_sweeps.MESSAGES},
                         {"warnings": 2, "notes": 3, "drawing_notes": 2,
                          "warnings_or_notes": 4})
        self.assertEqual({way: gain["changes"][name]["gained"] for way, name in (
            ("fired", "erre_fired"), ("reached", "test_present_reached_end"))},
            {"fired": 1, "reached": 1})
        self.assertEqual((again["net"], again["same_blocker"], again["moved_blockers"]),
                         (0, 2, 0))
        run = result["runs"][1]
        self.assertEqual(run["blood_sha256"], hashlib.sha256(BLOOD.read_bytes()).hexdigest())
        self.assertEqual({k: run[k]["lines"] for k in compare_sweeps.MESSAGES},
                         {"warnings": 2, "notes": 4, "drawing_notes": 3,
                          "warnings_or_notes": 6})
        for path in (self.tmp / "out").iterdir():
            self.assertNotIn("SECRETNAME", path.read_text())


if __name__ == "__main__":
    unittest.main()
