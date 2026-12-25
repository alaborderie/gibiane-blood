"""Behaviour of paper/build_paper.py on blocked and synthetic repositories.

  python3 tests/test_paper_builder.py
"""
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "paper/build_paper.py"
H = "a" * 64


class Page(HTMLParser):
    """Visible text, link targets, and anything that would load a resource."""

    def __init__(self, source):
        super().__init__()
        self.words, self.links, self.loads, self.stack = [], [], [], []
        self.unbalanced = []
        self.feed(source)
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "link", "img", "iframe", "object", "embed"):
            self.loads.append(tag)
        if "src" in attrs:
            self.loads.append(attrs["src"])
        if tag == "a":
            self.links.append(attrs["href"])
        if tag not in ("meta", "br"):
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.unbalanced.append(tag)

    def handle_data(self, data):
        if "style" not in self.stack:
            self.words.append(data)


def put(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(content, str):
        content = json.dumps(content)
    path.write_text(content)
    return hashlib.sha256(content.encode()).hexdigest()


def fixture(root, oracle=True):
    """A synthetic repository. Values are chosen to be easy to recognise."""
    item = lambda n, s, **k: dict(name=n, status=s, **k)
    put(root, "inventory/gibiane_coverage.json", {
        "schema": "gibiane-coverage/v1", "scope_note": "synthetic",
        "domains": [{"id": "lang", "title": "Langage", "items": [
            item("OPTI", "passed", evidence="evidence/r1/summary.json"),
            item("MESS", "failed"), item("FIN", "blocked"),
            item("SAUT", "untested"),
            item("CHAI", "excluded", reason="x")]}]})
    manifest_sha = put(root, "corpus/manifest.json", {
        "tolerance_rationale": "synthetic", "cases": [
            {"id": "bar", "sha256": H, "quantities": {"RESULT_U": {
                "value": 2.0, "unit": "m", "atol": 0.0, "rtol": 0.01}}},
            {"id": "never_run", "sha256": H, "quantities": {}}]})
    if oracle:
        put(root, "oracle/oracle-manifest.json", {
            "version": "25", "archive_sha256": "b" * 64,
            "launcher_sha256": "c" * 64,
            "installed_at": "2030-01-01T00:00:00Z"})
    else:
        put(root, "oracle/oracle-manifest.json",
            {"status": "BLOCKED", "reason": "pas de licence"})
    put(root, "toolchain/blood-pin.json",
        {"version": "9.9.9", "commit": "d" * 40, "sha256": "e" * 64})

    def records(value, wall):
        return [{"executed": True, "values": {"RESULT_U": value},
                 "errors": [], "exit_code": 0, "wall_s": wall,
                 "peak_rss_kib": 2048, "timed_out": False}] * 3

    def stats(median, low, high):
        return {"median": median, "iqr": 0.125, "min": low, "max": high,
                "n": 3}

    put(root, "evidence/r1/summary.json", {
        "schema": "gibiane-evidence/v1",
        "created": "2030-01-02T00:00:00+00:00", "git_commit": "f" * 40,
        "git_dirty": False, "repeats": 3, "manifest_sha256": manifest_sha,
        "rss_floor_kib": 1024,
        "engines": {"blood": {"available": True, "version": "blood-eng-1"},
                    "cast3m": {"available": True, "version": "castem-eng-25",
                               "launcher_sha256": "c" * 64}},
        "cases": [{
            "id": "bar", "input_sha256": H,
            "status": {"blood_vs_analytical": "PASS",
                       "cast3m_vs_analytical": "PASS",
                       "blood_vs_cast3m": "PASS"},
            "notes": {},
            "runs": {"blood": records(2.002, 0.25),
                     "cast3m": records(2.0005, 7.5)},
            "bench": {
                "blood": {"wall_s": stats(0.25, 0.2, 0.3),
                          "peak_rss_kib": stats(5120, 4096, 6144)},
                "cast3m": {"wall_s": stats(7.5, 7.0, 8.0),
                           "peak_rss_kib": stats(307200, 204800, 409600)}}}]})


BASELINE = "evidence/holdout-inc4/20261224T201304Z-tl8imbco/summary.json"
LATER = "evidence/later/summary.json"
MANIFEST = "corpus/holdout_inc4/manifest.json"
UNKNOWN = "***** ERREUR [OPERATEUR INCONNU] x.dgibi:1 : 'ZZ'"
RULE = "***** ERREUR [VALEUR] x.dgibi:1 : AXIS exige une dimension 2"


def holdout(root):
    """A two-case holdout set: one positive and one negative deck."""
    cases = []
    for cid, extra in (
            ("inc4_axis_bar", {"quantities": {"RESULT_U": {
                "value": 2.0, "unit": "m", "atol": 0.0, "rtol": 0.01}}}),
            ("inc4_neg_axis_dime3", {"expect_error": True,
                                     "quantities": {}})):
        rel = f"corpus/holdout_inc4/{cid}.dgibi"
        cases.append(dict(id=cid, file=rel, sha256=put(root, rel, cid),
                          **extra))
    sha = put(root, MANIFEST, {"cases": cases})
    return sha, cases


def write_holdout(root, rel, data):
    """Write the summary and, as the harness does, each repeat's raw outputs."""
    put(root, rel, data)
    folder = pathlib.Path(rel).parent
    shutil.rmtree(root / folder / "raw", ignore_errors=True)
    for case in data["cases"]:
        shutil.rmtree(root / folder / case["id"], ignore_errors=True)
    for case in data["cases"]:
        for engine, records in case["runs"].items():
            for i, r in enumerate(records):
                if not r["executed"]:
                    continue
                stem = f"{folder}/{case['id']}/{engine}-{i + 1}"
                errors = r["errors"]
                lines = [f"{k} {v}" for k, v in r["values"].items()]
                lines += [errors] if isinstance(errors, str) else errors
                put(root, stem + ".stdout", "".join(f"{x}\n" for x in lines))
                put(root, stem + ".stderr", "")


def holdout_run(root, rel, sha, cases, value=None, error=UNKNOWN):
    """value None: the engine refuses the positive deck."""
    records = []
    for case in cases:
        negative = case.get("expect_error", False)
        ok = negative or value is not None
        record = {"executed": True, "errors": [] if ok else [UNKNOWN],
                  "values": {}, "exit_code": 0 if ok else 1,
                  "timed_out": False, "duplicates": [], "end_marker": None,
                  "reason": None}
        if negative:
            record.update(errors=[error], exit_code=1)
        elif value is not None:
            record["values"] = {"RESULT_U": value}
        records.append({
            "id": case["id"], "manifest": MANIFEST, "manifest_sha256": sha,
            "input_sha256": case["sha256"], "expect_error": negative,
            "status": {"blood_vs_analytical": "PASS" if ok else "FAIL",
                       "cast3m_vs_analytical": "BLOCKED",
                       "blood_vs_cast3m": "BLOCKED"},
            "runs": {"blood": [record], "cast3m": [
                {"executed": False, "reason": "engine command not found"}]}})
    write_holdout(root, rel, {
        "schema": "gibiane-evidence/v1", "git_commit": "f" * 40,
        "created": "2030-01-03T00:00:00+00:00", "git_dirty": False,
        "repeats": 1, "cases": records})


class PaperTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def holdout_text(self, *args):
        page = self.build(*args)[1].text
        start = page.index("Holdout de l'incrément 4", page.index("2. Résumé"))
        return page[start:page.index("Performances et mémoire", start)]

    def build(self, *args):
        out = self.root / "paper/paper.html"
        subprocess.run([sys.executable, str(SCRIPT), "--root",
                        str(self.root), *args], check=True,
                       capture_output=True)
        source = out.read_text(encoding="utf-8")
        page = Page(source)
        self.assertEqual(page.loads, [])
        self.assertEqual((page.stack, page.unbalanced), ([], []))
        self.assertNotRegex(source, r"url\(|@import")
        for href in page.links:
            self.assertNotRegex(href, r"^(\w+:|//|/)")
        return source, page

    def test_holdout_without_data_still_builds(self):
        self.assertIn("absent ou illisible : aucun résultat holdout",
                      self.holdout_text())
        holdout(self.root)
        text = self.holdout_text()
        self.assertIn("Référence avant implémentation absente", text)
        self.assertNotIn("PASS, sur", text)

    def test_holdout_is_counted_apart_and_refusals_prove_nothing(self):
        fixture(self.root)
        before = self.build()[1].text
        sha, cases = holdout(self.root)
        holdout_run(self.root, BASELINE, sha, cases)
        page = self.build()[1].text
        line = re.search(r"Vérification analytique de Blood : [^.]*\.", before)
        self.assertIn(line[0], page)
        self.assertNotIn("anomalie", page)
        self.assertIn("MODE AXIS 1 FAIL, sur 1 1 NON PROBANT, sur 1",
                      self.holdout_text())

    def test_negative_deck_needs_passing_positives_and_a_real_rule(self):
        sha, cases = holdout(self.root)
        for value, error, verdict in (
                (None, RULE, "NON PROBANT"), (2.0, UNKNOWN, "NON PROBANT"),
                (2.0, RULE, "PASS")):
            holdout_run(self.root, BASELINE, sha, cases, value, error)
            self.assertIn(f"1 {verdict}, sur 1 1 BLOQUÉ",
                          self.holdout_text())

    def test_holdout_loads_a_later_run_only_on_request(self):
        sha, cases = holdout(self.root)
        holdout_run(self.root, BASELINE, sha, cases)
        holdout_run(self.root, LATER, sha, cases, 2.0, RULE)
        holdout_run(self.root, "evidence/old/summary.json", "0" * 64, cases)
        text = self.holdout_text()
        self.assertNotIn("Nouvelle exécution (chargée", text)
        self.assertIn("non chargée", text)
        self.assertIn("exclue, version antérieure du corpus", text)
        text = self.holdout_text("--holdout-run", LATER)
        reference, later = text.split("Nouvelle exécution (chargée")
        self.assertIn("Total 1 FAIL, sur 1", reference)
        self.assertIn("Total 1 PASS, sur 1 1 PASS, sur 1", later)

    def test_holdout_missing_reference_is_not_replaced(self):
        sha, cases = holdout(self.root)
        holdout_run(self.root, LATER, sha, cases, 2.0, RULE)
        text = self.holdout_text()
        self.assertIn("Référence avant implémentation absente", text)
        self.assertNotIn("PASS, sur", text)

    def test_altered_holdout_evidence_is_rejected(self):
        sha, cases = holdout(self.root)
        holdout_run(self.root, LATER, sha, cases, 3.0, RULE)
        text = self.holdout_text("--holdout-run", LATER)
        self.assertIn("Total 1 FAIL, sur 1 1 NON PROBANT", text)

        forged = [dict(cases[0], sha256="0" * 64), cases[1]]
        for records, why in ((forged, "entrées différentes"),
                             (cases[:1], "cas absents"),
                             (cases + cases[:1], "cas en double")):
            holdout_run(self.root, LATER, sha, records, 2.0, RULE)
            text = self.holdout_text("--holdout-run", LATER)
            self.assertIn("Preuve rejetée", text)
            self.assertIn(why, text)
            self.assertNotIn("PASS, sur", text)

        holdout_run(self.root, LATER, sha, cases, 2.0, RULE)
        put(self.root, cases[0]["file"], "edited")
        text = self.holdout_text("--holdout-run", LATER)
        self.assertIn("entrées altérées sur disque", text)
        self.assertNotIn("PASS, sur", text)

    def two_engines(self, blood=2.0, cast3m=2.0, error=RULE):
        """Three repeats of both engines, every status declared PASS."""
        fixture(self.root)
        sha, cases = holdout(self.root)
        holdout_run(self.root, LATER, sha, cases, blood, error)
        run = json.loads((self.root / LATER).read_text())
        fixed = json.loads((self.root / "evidence/r1/summary.json").read_text())
        run.update(engines=fixed["engines"], repeats=3)
        for case in run["cases"]:
            case["status"] = dict.fromkeys(case["status"], "PASS")
            record = case["runs"]["blood"][0]
            case["runs"] = {e: [json.loads(json.dumps(record))
                                for _ in range(3)]
                            for e in ("blood", "cast3m")}
        for record in run["cases"][0]["runs"]["cast3m"]:
            record["values"]["RESULT_U"] = cast3m
        return run

    def judged(self, run):
        write_holdout(self.root, LATER, run)
        return self.holdout_text("--holdout-run", LATER)

    def test_holdout_direct_comparison_matches_the_harness(self):
        self.assertIn("Total 1 PASS, sur 1 1 PASS, sur 1 1 PASS, sur 1 1 PASS,"
                      " sur 1 1 PASS, sur 1 1 PASS, sur 1",
                      self.judged(self.two_engines()))
        # Each engine is within 1 % of 2, but they are 1.9 % apart.
        text = self.judged(self.two_engines(2.019, 1.981))
        self.assertIn("Total 1 PASS, sur 1 1 PASS, sur 1 1 PASS, sur 1 1 PASS,"
                      " sur 1 1 FAIL, sur 1", text)
        # One bad repeat is enough.
        run = self.two_engines()
        run["cases"][0]["runs"]["cast3m"][2]["values"]["RESULT_U"] = 3.0
        self.assertIn("Total 1 PASS, sur 1 1 PASS, sur 1 1 FAIL",
                      self.judged(run))

    def test_holdout_malformed_errors_never_pass(self):
        for errors in (UNKNOWN, [1], {}, None):
            run = self.two_engines()
            write_holdout(self.root, LATER, run)
            for record in run["cases"][1]["runs"]["blood"]:
                record["errors"] = errors
            put(self.root, LATER, run)
            text = self.holdout_text("--holdout-run", LATER)
            self.assertIn("MODE AXIS 1 PASS, sur 1 1 NON MESURÉ", text, errors)

    def test_holdout_summary_must_match_complete_raw_outputs(self):
        folder = self.root / "evidence/later/inc4_axis_bar"
        record = lambda run: run["cases"][0]["runs"]["blood"][1]
        edits = {
            "missing": lambda run: (folder / "blood-2.stdout").unlink(),
            "value": lambda run: (folder / "blood-2.stdout").write_text(
                "RESULT_U 3.0\n"),
            "hidden error": lambda run: (folder / "blood-2.stderr").write_text(
                UNKNOWN + "\n"),
            "dropped repeat": lambda run: (
                run["cases"][0]["runs"]["blood"].pop(),
                put(self.root, LATER, run)),
            "lowered repeats": lambda run: (
                run.update(repeats=2),
                [r.pop() for c in run["cases"] for r in c["runs"].values()],
                put(self.root, LATER, run)),
            "no exit code": lambda run: (
                record(run).pop("exit_code"), put(self.root, LATER, run)),
        }
        for name, edit in edits.items():
            run = self.two_engines()
            write_holdout(self.root, LATER, run)
            edit(run)
            text = self.holdout_text("--holdout-run", LATER)
            # Blood and the direct comparison, first and last column pairs.
            self.assertRegex(text, "MODE AXIS 1 NON MESURÉ, sur 1 .*"
                             "1 NON MESURÉ, sur 1 1 NON (PROBANT|MESURÉ), "
                             "sur 1 Total", name)

    def test_holdout_run_must_be_a_file_inside_the_root(self):
        for path in ("evidence/absent.json", str(SCRIPT)):
            done = subprocess.run(
                [sys.executable, str(SCRIPT), "--root", str(self.root),
                 "--holdout-run", path], capture_output=True, text=True)
            self.assertEqual(done.returncode, 2, path)
            self.assertIn("--holdout-run", done.stderr)

    def test_empty_repository(self):
        source, page = self.build()
        self.assertIn("BILAN INTERMÉDIAIRE", page.text)
        self.assertNotIn("LIVRAISON FINALE", page.text)
        self.assertIn("BLOQUÉ", page.text)
        self.assertIn("NON MESURÉ", page.text)
        self.assertNotIn("<svg", source)
        # No measurement exists, so no decimal or scientific number may.
        body = re.sub(r"\b\d\. ", "", page.text).replace("gpt-6.3-astra", "")
        self.assertNotRegex(body, r"\d+[.,]\d|\de-?\d")

    def test_blocked_oracle_hides_every_cast3m_figure(self):
        fixture(self.root, oracle=False)
        _, page = self.build()
        for leaked in ("7.5", "2.0005", "300", "castem-eng-25"):
            self.assertNotIn(leaked, page.text)
        self.assertIn("pas de licence", page.text)
        self.assertIn("2.002", page.text)
        # "passed" without a verified oracle is not counted as validated.
        self.assertIn("Langage 0/5 0.0 % 1 2 1 1", page.text)
        self.assertIn("reclassé bloqué", page.text)

    def test_home_directories_never_reach_the_page(self):
        fixture(self.root, oracle=False)
        # Built from parts so that this source names no home directory itself.
        home = pathlib.PurePosixPath("/", "home", "alice")
        nested = pathlib.PurePosixPath("/", "tmp", "a", "home", "bob")
        put(self.root, "oracle/ORACLE_STATUS.md",
            f"Archive `{home}/.local/share/x.run`, essai {nested}/.")
        source, _ = self.build()
        self.assertNotIn(str(home), source)
        self.assertIn("~/.local/share/x.run", source)
        self.assertIn(f"{nested}/", source)

    def test_verified_fixture(self):
        fixture(self.root)
        source, page = self.build()
        text = page.text
        self.assertIn("Langage 1/5 20.0 % 1 1 1 1", text)
        # |2.002 - 2| and |2.002 - 2.0005|, absolute then relative.
        self.assertIn("2.002 0.002 0.001 2.0005 0.0015 0.0007498", text)
        self.assertIn("0.25 0.125 0.2 / 0.3 5 6 1", text)
        self.assertIn("7.5 0.125 7 / 8 300 400 1", text)
        for wanted in ("b" * 64, "e" * 64, "castem-eng-25", "blood-eng-1",
                       "never_run", "1e-3"):
            self.assertIn(wanted, text)
        self.assertEqual(source.count("<svg"), 4)
        self.assertIn("evidence/r1/summary.json",
                      " ".join(page.links).replace("../", ""))
        sha = hashlib.sha256(
            (self.root / "evidence/r1/summary.json").read_bytes()).hexdigest()
        self.assertIn(sha, text)
        self.assertIn("BILAN INTERMÉDIAIRE", text)
        self.assertEqual(self.build()[0], source)

    def test_stale_evidence_publishes_no_error(self):
        fixture(self.root)
        manifest = self.root / "corpus/manifest.json"
        manifest.write_text(manifest.read_text().replace("2.0,", "3.0,"))
        _, page = self.build()
        self.assertIn("preuve périmée", page.text)
        self.assertNotIn("0.0007498", page.text)

    def test_complete_repository_is_final(self):
        fixture(self.root)
        git = lambda *a: subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t",
             "-c", "user.email=t@example.invalid", *a],
            check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        put(self.root, "engine.blood", "x")
        git("add", "engine.blood", "corpus", "oracle", "toolchain")
        git("commit", "-qm", "code")
        head = git("rev-parse", "HEAD")
        inventory = self.root / "inventory/gibiane_coverage.json"
        data = json.loads(inventory.read_text())
        data["domains"][0]["items"] = data["domains"][0]["items"][:1]
        put(self.root, "inventory/gibiane_coverage.json", data)
        manifest = json.loads((self.root / "corpus/manifest.json").read_text())
        manifest["cases"] = manifest["cases"][:1]
        summary = json.loads(
            (self.root / "evidence/r1/summary.json").read_text())
        summary["manifest_sha256"] = put(self.root, "corpus/manifest.json",
                                         manifest)
        git("commit", "-qam", "corpus")
        summary["git_commit"] = git("rev-parse", "HEAD")
        put(self.root, "evidence/r1/summary.json", summary)
        put(self.root, "reviews/FINAL_REVIEW.md",
            "Reviewer: codex gpt-6.3-astra\nVerdict: approve\n")
        git("add", "-A", ".")
        git("commit", "-qm", "evidence")
        self.assertNotEqual(head, git("rev-parse", "HEAD"))
        self.assertIn("LIVRAISON FINALE", self.build()[1].text)
        # An earlier approval cannot override the final review.
        put(self.root, "reviews/w2.md",
            "codex gpt-6.3-astra\nVerdict: approve\n")
        for body in ("codex gpt-6.3-astra\nVerdict: REQUEST_CHANGES\n",
                     "codex gpt-6.3-astra\nVerdict: approve\n"
                     "Verdict: reject\n",
                     "Verdict: approve\n", None):
            final = self.root / "reviews/FINAL_REVIEW.md"
            final.unlink() if body is None else final.write_text(body)
            git("add", "-A", ".")
            git("commit", "-qm", "review")
            text = self.build()[1].text
            self.assertNotIn("LIVRAISON FINALE", text, body)
            self.assertIn("pas de reviews/FINAL_REVIEW.md favorable", text)
        put(self.root, "reviews/FINAL_REVIEW.md",
            "codex gpt-6.3-astra\n**Verdict:** approve\n")
        git("add", "-A", ".")
        git("commit", "-qm", "review")
        self.assertIn("LIVRAISON FINALE", self.build()[1].text)
        # Changing the engine afterwards makes the evidence outdated.
        put(self.root, "engine.blood", "y")
        git("commit", "-qam", "change")
        text = self.build()[1].text
        self.assertIn("le code a changé depuis les preuves", text)
        self.assertNotIn("LIVRAISON FINALE", text)

    def edit_summary(self, change):
        path = self.root / "evidence/r1/summary.json"
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))

    def test_summary_freshness_uses_utc_instants(self):
        # The oracle was installed at 2030-01-01T00:00:00Z.
        for created, trusted in (
                ("2030-01-01T01:00:00+01:00", True),
                ("2030-01-01T00:30:00+01:00", False),
                ("2030-01-01T00:00:00", False),
                ("9999-99-99T00:00:00Z", False),
                (2030, False)):
            fixture(self.root)

            def change(d):
                d["created"] = created
                d["engines"]["cast3m"]["launcher_sha256"] = "c" * 64
                d["proof_tiers"] = {
                    "cast3m_numerical_comparison": {
                        "oracle_verified": True}}

            self.edit_summary(change)
            text = self.build()[1].text
            if trusted:
                self.assertIn("bar PASS PASS PASS", text)
            else:
                self.assertIn("bar PASS BLOQUÉ BLOQUÉ", text)
            check = self.assertIn if trusted else self.assertNotIn
            for value in ("2.0005", "7.5", "castem-eng-25"):
                check(value, text)

    def test_cast3m_data_needs_the_oracle_launcher_hash(self):
        def engine(d):
            return d["engines"]["cast3m"]

        for change, shown in (
                (lambda d: engine(d).pop("launcher_sha256"), "absente"),
                (lambda d: engine(d).update(launcher_sha256="9" * 64),
                 "différente"),
                (lambda d: d.update(oracle_launcher_sha256="9" * 64),
                 "différente")):
            fixture(self.root)
            self.edit_summary(change)
            text = self.build()[1].text
            self.assertIn(f"lanceur Cast3M {shown}", text)
            for leaked in ("2.0005", "7.5", "castem-eng-25"):
                self.assertNotIn(leaked, text)
        fixture(self.root)

        def top_level(d):
            d["oracle_launcher_sha256"] = engine(d).pop("launcher_sha256")

        self.edit_summary(top_level)
        self.assertIn("2.0005", self.build()[1].text)

    def test_passed_item_needs_a_real_evidence_file(self):
        outside = tempfile.NamedTemporaryFile("w", delete=False)
        outside.write("x")
        outside.close()
        self.addCleanup(pathlib.Path(outside.name).unlink)
        fixture(self.root)
        put(self.root, "evidence/empty", "")
        for ref in ("evidence/nope.json", "evidence/empty", "evidence/r1",
                    outside.name, f"../{pathlib.Path(outside.name).name}",
                    ["evidence/r1/summary.json", "evidence/nope"], []):
            path = self.root / "inventory/gibiane_coverage.json"
            data = json.loads(path.read_text())
            data["domains"][0]["items"][0]["evidence"] = ref
            path.write_text(json.dumps(data))
            text = self.build()[1].text
            self.assertIn("Langage 0/5", text, ref)
            self.assertIn("reclassé bloqué", text)

    def test_worst_absolute_and_relative_errors_are_independent(self):
        fixture(self.root)

        def change(d):
            case = d["cases"][0]
            # Repeat 1 has the larger absolute gap, repeat 2 the larger ratio.
            for name, values in (("blood", (102.0, 2.0, 2.0)),
                                 ("cast3m", (100.0, 1.0, 2.0))):
                case["runs"][name] = [dict(r, values={"RESULT_U": v})
                                      for r, v in zip(case["runs"][name],
                                                      values)]

        self.edit_summary(change)
        self.assertIn("100 2 1", self.build()[1].text)

    def test_non_finite_and_hostile_values(self):
        for value in ("NaN", "Infinity", "<img src=x>", True):
            fixture(self.root)

            def change(d):
                for r in d["cases"][0]["runs"]["blood"]:
                    r["values"] = {"RESULT_U": value}

            self.edit_summary(change)
            source, page = self.build()  # also rejects any injected element
            self.assertNotIn("<img", source)
            self.assertIn(str(value), page.text)
            self.assertIn("bar FAIL PASS FAIL", page.text)

    def test_five_proof_levels(self):
        fixture(self.root, oracle=False)
        text = self.build()[1].text
        for level in ("1. Inventaire", "2. Analyse syntaxique",
                      "3. Exécution", "4. Assertions internes",
                      "5. Comparaison au vrai Cast3M"):
            self.assertIn(level, text)
        self.assertIn("Le moteur lit tout le fichier. NON MESURÉ", text)
        self.assertIn("réussissent. NON MESURÉ", text)
        self.assertIn("tolérances justifiées. BLOQUÉ", text)
        self.assertIn("dgibi_catalog_meta.json absent", text)

        fixture(self.root)
        put(self.root, "inventory/dgibi_catalog_meta.json", {
            "local_catalog_v1": {"present": False},
            "reference_counts": {"sources": [
                {"label": "web", "count": 1578},
                {"label": "pdf", "count": 1457},
                {"label": "tree", "count": 1300}]}})
        text = self.build()[1].text
        self.assertIn("tolérances justifiées. 1 PASS, 0 FAIL, sur 2 cas", text)
        for count in ("web 1578", "pdf 1457", "tree 1300",
                      "catalog-v1 NON MESURÉ"):
            self.assertIn(count, text)
        for total in ("4335", "4 335", "3035", "2878", "2757"):
            self.assertNotRegex(text, rf"\b{total}\b")

    def test_empty_or_partial_values_cannot_stay_pass(self):
        for values in ({}, {"OTHER": 2.0}, None):
            fixture(self.root)

            def change(d):
                # One bad repeat out of three is enough.
                for runs in d["cases"][0]["runs"].values():
                    runs[2] = dict(runs[2], values=values)

            self.edit_summary(change)
            text = self.build()[1].text
            self.assertIn("tolérances justifiées. 0 PASS, 1 FAIL, sur 2 cas",
                          text, values)
            self.assertIn("reclassé FAIL", text)

    def test_evidence_from_a_rejected_run_blocks_the_item(self):
        for ref in ("evidence/r1/summary.json", "evidence/r1/logs/bar.log"):
            fixture(self.root)
            put(self.root, "evidence/r1/logs/bar.log", "ok\n")
            path = self.root / "inventory/gibiane_coverage.json"
            data = json.loads(path.read_text())
            data["domains"][0]["items"][0]["evidence"] = ref
            path.write_text(json.dumps(data))
            self.assertIn("Langage 1/5", self.build()[1].text, ref)
            self.edit_summary(lambda d: d["engines"]["cast3m"].update(
                launcher_sha256="9" * 64))
            text = self.build()[1].text
            self.assertIn("Langage 0/5", text, ref)
            self.assertIn("sans lanceur Cast3M vérifié", text)

    def deliverable(self, verdict_body, change=lambda d: None,
                    extra=lambda: None):
        """A committed repository that passes every gate, unless changed."""
        git = lambda *a: subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t", "-c",
             "user.email=t@t", *a], check=True, capture_output=True,
            text=True).stdout.strip()
        fixture(self.root)
        put(self.root, ".gitignore", "paper/\n")
        put(self.root, "inventory/gibiane_coverage.json", {
            "schema": "gibiane-coverage/v1", "domains": [{
                "id": "lang", "title": "Langage", "items": [{
                    "name": "OPTI", "status": "passed",
                    "evidence": "evidence/r1/summary.json"}]}]})
        manifest = json.loads((self.root / "corpus/manifest.json").read_text())
        manifest["cases"] = manifest["cases"][:1]
        sha = put(self.root, "corpus/manifest.json", manifest)
        put(self.root, "reviews/FINAL_REVIEW.md",
            "codex gpt-6.3-astra\n" + verdict_body)
        extra()
        git("init", "-q")
        git("add", "-A", ".")
        git("commit", "-qm", "one")
        head = git("rev-parse", "HEAD")
        def stamp(d):
            d.update(git_commit=head, manifest_sha256=sha)
            change(d)

        self.edit_summary(stamp)
        git("add", "-A", ".")
        git("commit", "-qm", "two")
        return self.build()[1].text

    def test_prose_about_resolved_findings_does_not_block_delivery(self):
        self.assertIn("LIVRAISON FINALE", self.deliverable(
            "Verdict: APPROVE\n\n"
            "Previous REQUEST_CHANGES resolved. Nothing left to reject.\n"))

    def test_both_engines_must_supply_every_repeat(self):
        for engine in ("blood", "cast3m"):
            def change(d):
                runs = d["cases"][0]["runs"]
                runs[engine] = runs[engine][:1]

            text = self.deliverable("Verdict: APPROVE\n", change)
            self.assertIn("BILAN INTERMÉDIAIRE", text, engine)
            self.assertNotIn("LIVRAISON FINALE", text, engine)
            self.assertIn("répétée au moins 3 fois", text, engine)
            shutil.rmtree(self.root / ".git")

    def multi_manifest(self):
        """An --all-manifests run: repo, extended and shared corpus-v1 cases.

        The shared id "bar" collides with the repo one, as in the harness.
        """
        fixture(self.root)
        main = hashlib.sha256(
            (self.root / "corpus/manifest.json").read_bytes()).hexdigest()

        def quantity(value):
            return {"value": value, "unit": "m", "atol": 0.0, "rtol": 0.01}

        extended = put(self.root, "corpus/extended/manifest.json", {
            "tolerance_rationale": "extended", "cases": [{
                "id": "ext", "sha256": "1" * 64,
                "quantities": {"RESULT_E": quantity(4.0)}}]})
        shared = "5" * 64  # the external manifest, known only by its record
        put(self.root, "corpus/shared_corpus_manifest.json", {
            "files": [{"path": "manifest.json", "sha256": shared}],
            "corpus": {"comparison_rule": "shared-rule", "cases": [{
                "id": "bar", "sha256": "2" * 64,
                "references": {"u_tip": quantity(8.0)}}]}})

        def records(label, value):
            return [{"executed": True, "values": {label: value}, "errors": [],
                     "exit_code": 0, "timed_out": False}] * 3

        def add(d):
            d["cases"][0].update(manifest_sha256=main,
                                 format="gibiane-corpus/v1")
            for cid, fmt, sha, source, label, value in (
                    ("ext", "gibiane-corpus/v1", "1", extended,
                     "RESULT_E", 4.004),
                    ("corpus-v1.bar", "corpus-v1", "2", shared,
                     "u_tip", 8.016)):
                d["cases"].append({
                    "id": cid, "format": fmt, "input_sha256": sha * 64,
                    "manifest_sha256": source,
                    "status": {"blood_vs_analytical": "PASS"}, "notes": {},
                    "runs": {"blood": records(label, value)}})
            d["proof_tiers"] = {
                "inventory": 4, "selected": 3, "syntax_parse": None,
                "execution": {"positive_cases": 3, "blood": 3, "cast3m": 1},
                "internal_assertions": None, "analytical_verified": 3,
                "cast3m_numerical_comparison": {
                    "PASS": 1, "FAIL": 0, "BLOCKED": 2, "numeric_cases": 3,
                    "oracle_verified": True, "verified_pass": 1}}

        self.edit_summary(add)

    def test_all_manifests_run_is_fresh_for_every_corpus(self):
        self.multi_manifest()
        text = self.build()[1].text
        self.assertNotIn("preuve périmée", text)
        for row in ("bar U m 2 2.002 0.002 0.001",
                    "ext E m 4 4.004 0.004 0.001",
                    "corpus-v1.bar u_tip m 8 8.016 0.016 0.002"):
            self.assertIn(row, text)
        self.assertIn("3 cas PASS, 0 FAIL, 1 non mesurés, sur 4", text)
        self.assertIn("4 3 NON MESURÉ 3 / 3 1 / 3 NON MESURÉ 3 / 3 "
                      "PASS 1, FAIL 0, BLOQUÉ 2, sur 3", text)
        self.assertNotIn("proof_tiers déclare", text)
        self.assertIn("Le moteur lit tout le fichier. NON MESURÉ", text)
        self.assertIn("réussissent. NON MESURÉ", text)

    def test_shared_only_run_does_not_overwrite_the_repo_case(self):
        self.multi_manifest()
        summary = json.loads(
            (self.root / "evidence/r1/summary.json").read_text())
        alone = dict(summary["cases"][2], id="bar")
        put(self.root, "evidence/r2/summary.json", dict(
            summary, created="2030-01-03T00:00:00+00:00", cases=[alone]))
        text = self.build()[1].text
        self.assertNotIn("preuve périmée", text)
        self.assertIn("bar U m 2 2.002", text)
        self.assertIn("corpus-v1.bar u_tip m 8 8.016", text)

    def test_each_case_is_checked_against_its_own_manifest(self):
        rows = ("bar U m 2 2.002", "ext E m 4 4.004",
                "corpus-v1.bar u_tip m 8 8.016")
        for index, row in enumerate(rows):
            # Unknown hash, another manifest's hash, or the run-level fallback.
            for wrong in ("9" * 64, "5" * 64 if index != 2 else "1" * 64):
                self.multi_manifest()
                self.edit_summary(
                    lambda d: d["cases"][index].update(manifest_sha256=wrong))
                text = self.build()[1].text
                self.assertEqual(text.count("preuve périmée"), 1, row)
                for other in rows:
                    check = self.assertNotIn if other == row else self.assertIn
                    check(other, text)
        self.multi_manifest()
        self.edit_summary(
            lambda d: [c.pop("manifest_sha256") for c in d["cases"]])
        text = self.build()[1].text
        # Only the main manifest matches the run-level hash.
        self.assertEqual(text.count("preuve périmée"), 2)
        self.assertIn(rows[0], text)

    def test_declared_cast3m_tiers_need_the_oracle_launcher_hash(self):
        self.multi_manifest()
        self.edit_summary(lambda d: d["engines"]["cast3m"].update(
            launcher_sha256="9" * 64))
        text = self.build()[1].text
        self.assertIn("4 3 NON MESURÉ 3 / 3 BLOQUÉ NON MESURÉ 3 / 3 BLOQUÉ",
                      text)
        self.assertIn("tolérances justifiées. BLOQUÉ", text)

    def test_unverified_oracle_claim_blocks_every_cast3m_column(self):
        self.multi_manifest()
        self.edit_summary(
            lambda d: d["proof_tiers"]["cast3m_numerical_comparison"].update(
                oracle_verified=False))
        text = self.build()[1].text
        self.assertIn("4 3 NON MESURÉ 3 / 3 BLOQUÉ NON MESURÉ 3 / 3 BLOQUÉ",
                      text)
        self.assertIn("Cast3M : BLOQUÉ", text)
        self.assertIn("bar PASS BLOQUÉ BLOQUÉ", text)
        for leaked in ("2.0005", "7.5", "castem-eng-25"):
            self.assertNotIn(leaked, text)

    def test_inflated_proof_tiers_are_recomputed_and_reported(self):
        self.multi_manifest()

        def inflate(d):
            d["proof_tiers"].update(analytical_verified=34, syntax_parse=33,
                                    internal_assertions=33)
            d["proof_tiers"]["execution"].update(blood=36, cast3m=35)
            d["proof_tiers"]["cast3m_numerical_comparison"].update(
                PASS=33, verified_pass=33)

        self.edit_summary(inflate)
        text = self.build()[1].text
        self.assertIn("4 3 NON MESURÉ 3 / 3 1 / 3 NON MESURÉ 3 / 3 "
                      "PASS 1, FAIL 0, BLOQUÉ 2, sur 3", text)
        self.assertNotIn("PASS 33", text)
        self.assertNotIn("déclaré : 33", text)
        self.assertIn("proof_tiers déclare 33 (cast3m PASS), 1 vérifié(s)",
                      text)
        self.assertIn("proof_tiers déclare 34 (analytical_verified), 3", text)

    def test_a_later_stale_case_is_not_an_inflated_claim(self):
        self.multi_manifest()

        def two_passes(d):
            bar, ext = d["cases"][:2]
            ext["status"]["blood_vs_cast3m"] = "PASS"
            ext["runs"]["cast3m"] = ext["runs"]["blood"]
            d["cases"] = [bar, ext]
            d["proof_tiers"].update(analytical_verified=2)
            d["proof_tiers"]["cast3m_numerical_comparison"].update(
                PASS=2, verified_pass=2)

        self.edit_summary(two_passes)
        # The manifest now asks ext for a quantity the run never measured.
        path = self.root / "corpus/extended/manifest.json"
        path.write_text(path.read_text().replace("RESULT_E", "RESULT_F"))
        text = self.build()[1].text
        self.assertIn("preuve périmée", text)
        self.assertIn("4 1 NON MESURÉ 1 / 1 1 / 1 NON MESURÉ 1 / 1 "
                      "PASS 1, FAIL 0, BLOQUÉ 0, sur 1", text)
        self.assertNotIn("proof_tiers déclare", text)


    def all_cases_run(self):
        """The real manifests (54 cases) and a Blood run covering each one."""
        fixture(self.root)
        repo = SCRIPT.parents[1]
        cases = []

        def record(cid, fmt, sha, input_sha, quantities, negative):
            values = {k: q["value"] for k, q in quantities.items()}
            run = {"executed": True, "values": values, "exit_code": 0,
                   "errors": ["***** ERREUR"] if negative else [],
                   "timed_out": False}
            cases.append({
                "id": cid, "format": fmt, "manifest_sha256": sha,
                "input_sha256": input_sha, "notes": {},
                "status": {"blood_vs_analytical": "PASS"},
                "runs": {"blood": [run] * 3}})

        taken = set()
        for rel in ("corpus/manifest.json", "corpus/extended/manifest.json",
                    "corpus/advanced/manifest.json"):
            text = (repo / rel).read_text()
            sha = put(self.root, rel, text)
            for c in json.loads(text)["cases"]:
                taken.add(c["id"])
                record(c["id"], "gibiane-corpus/v1", sha, c["sha256"],
                       c.get("quantities", {}), c.get("expect_error"))
        rel = "corpus/shared_corpus_manifest.json"
        shared = json.loads((repo / rel).read_text())
        put(self.root, rel, shared)
        sha = next(f["sha256"] for f in shared["files"]
                   if f.get("path") == "manifest.json")
        for c in shared["corpus"]["cases"]:
            cid = ("corpus-v1." if c["id"] in taken else "") + c["id"]
            record(cid, "corpus-v1", sha, c["sha256"],
                   c.get("references", {}), c.get("expect_error"))
        self.edit_summary(lambda d: d.update(cases=cases))
        return cases

    def test_all_54_cases_of_every_manifest_are_fresh(self):
        self.assertEqual(len(self.all_cases_run()), 54)
        text = self.build()[1].text
        self.assertNotIn("preuve périmée", text)
        self.assertIn("54 cas PASS, 0 FAIL, 0 non mesurés, sur 54", text)
        self.assertIn("lame_cylinder_axis PASS BLOQUÉ BLOQUÉ", text)

    def third_party_manifest(self):
        put(self.root, "corpus/third_party/manifest.json", {"cases": [
            {"id": f"tp_{n}", "sha256": str(n) * 64} for n in (1, 2, 3)]})

    def third_party(self, change=lambda report: None):
        """Three third-party files, one of them never swept."""
        self.third_party_manifest()

        def record(cid, sha, parse, run, corpus="third_party"):
            tier = lambda status, code, line: {
                "status": status, "exit_code": code, "first_error_line": line}
            return {"id": cid, "corpus": corpus, "sha256": sha,
                    "tier_1_inventory": {"status": "PASS"},
                    "tier_2_syntax_parse": tier(*parse),
                    "tier_3_execution": tier(*run),
                    "tier_4_internal_assertions": "passed",
                    "tier_5_oracle_numeric_compare": "PASS"}

        report = {
            "schema": "gibiane-third-party-sweep/v1",
            "created": "2030-01-03T00:00:00+00:00", "git_commit": "f" * 40,
            "engine": {"version": "sweep-eng"},
            "summary": {"third_party": {"tier_2_syntax_parse": {"PASS": 99}}},
            "cases": [
                record("tp_1", "1" * 64, ("PASS", 0, None),
                       ("EXECUTED_NO_ERROR", 0, None)),
                record("tp_2", "2" * 64, ("PASS", 0, None),
                       ("GIBIANE_ERROR", 1, "***** ERREUR <img src=x>")),
                record("bar", H, ("PASS", 0, None),
                       ("EXECUTED_NO_ERROR", 0, None),
                       "corpus/manifest.json")]}
        change(report)
        put(self.root, "evidence/s1/third_party_sweep.json", report)

    def test_sweep_shows_tiers_2_and_3_and_inflates_nothing(self):
        verdict = "Verdict: APPROVE\n"
        before = self.deliverable(verdict, extra=self.third_party_manifest)
        self.assertIn("LIVRAISON FINALE", before)
        self.third_party()
        source, page = self.build()  # also rejects any injected element
        text = page.text
        self.assertIn("fichiers .dgibi tiers 3 2 analysé sans erreur, "
                      "1 NON MESURÉ, sur 3 1 exécuté sans erreur, 1 erreur "
                      "Gibiane, 1 NON MESURÉ, sur 3 NON MESURÉ BLOQUÉ "
                      "(hors oracle Cast3M)", text)
        self.assertIn("corpus analytiques (hors totaux) 1 1 analysé", text)
        self.assertIn("tp_3 NON MESURÉ NON MESURÉ NON MESURÉ BLOQUÉ", text)
        self.assertIn("***** ERREUR <img src=x>", text)
        self.assertNotIn("<img", source)
        self.assertNotIn("99", text.split("Balayage .dgibi :")[1]
                         .split("Source")[0])
        for total in ("Vérification analytique de Blood",
                      "Comparaison différentielle avec Cast3M"):
            line = re.search(total + r" : [^.]*\.", before)[0]
            self.assertIn(line, text)
        # The untracked sweep dirties the tree; committed, it opens no gate
        # and closes none.
        for args in (("add", "-A"), ("commit", "-qm", "sweep")):
            subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t",
                            "-c", "user.email=t@t", *args], check=True)
        self.assertIn("LIVRAISON FINALE", self.build()[1].text)
        (self.root / "reviews/FINAL_REVIEW.md").unlink()
        self.assertNotIn("LIVRAISON FINALE", self.build()[1].text)

    def test_stale_or_inconsistent_sweep_records_are_not_counted(self):
        fixture(self.root)

        def change(report):
            report["cases"][0]["sha256"] = "9" * 64
            report["cases"][1]["tier_2_syntax_parse"]["exit_code"] = 1

        self.third_party(change)
        text = self.build()[1].text
        self.assertIn("fichiers .dgibi tiers 3 NON MESURÉ 1 erreur Gibiane, "
                      "2 NON MESURÉ, sur 3", text)
        self.assertIn("1 enregistrement(s) périmé(s)", text)
        self.assertIn("succès déclaré sans code de retour nul", text)
        # never_run is in the manifest but not in the sweep.
        self.assertIn("corpus analytiques (hors totaux) 2 1 analysé sans "
                      "erreur, 1 NON MESURÉ, sur 2", text)

    def test_sweep_success_needs_integer_zero_and_no_diagnostic(self):
        tiers = ("tier_2_syntax_parse", "tier_3_execution")
        for field, value, reason in (
                ("exit_code", False, "sans code de retour nul"),
                ("first_error_line", "***** ERREUR <img src=x>",
                 "avec une ligne d'erreur")):
            fixture(self.root)

            def change(report):
                for tier in tiers:
                    report["cases"][0][tier][field] = value

            self.third_party(change)
            source, page = self.build()
            text = page.text
            # tp_1 is the rejected record: only tp_2 still counts.
            self.assertIn("fichiers .dgibi tiers 3 1 analysé sans erreur, "
                          "2 NON MESURÉ, sur 3 1 erreur Gibiane, "
                          "2 NON MESURÉ, sur 3", text, field)
            self.assertIn("tp_1 NON MESURÉ NON MESURÉ", text, field)
            for tier in tiers:
                self.assertEqual(text.count(
                    f"tp_1, {tier} : succès déclaré {reason}"), 1, field)
            self.assertNotIn("<img", source)

    def test_each_invalid_sweep_status_is_one_anomaly(self):
        fixture(self.root)

        def change(report):
            for record in report["cases"][:2]:
                record["tier_2_syntax_parse"]["status"] = "BOGUS"

        self.third_party(change)
        text = self.build()[1].text
        self.assertEqual(text.count("statut inconnu 'BOGUS'"), 2)
        self.assertIn("2 anomalie(s) dans les artefacts", text)

    def test_missing_sweep_is_unmeasured(self):
        fixture(self.root)
        text = self.build()[1].text
        self.assertIn("NON MESURÉ Aucun evidence/*/third_party_sweep.json", text)
        self.assertNotIn("Détail par fichier tiers", text)

    def bench(self, change=lambda report: None, oracle=False):
        """The archived benchmark and its manifest, in a synthetic repo."""
        repo = SCRIPT.parents[1]
        fixture(self.root, oracle=oracle)
        put(self.root, "corpus/bench/manifest.json",
            (repo / "corpus/bench/manifest.json").read_text())
        report = json.loads(
            (repo / "evidence/bench-inc2/bench.json").read_text())
        change(report)
        put(self.root, "evidence/bench-inc2/bench.json", report)
        source, page = self.build()
        section = page.text.partition("Passage à l'échelle et convergence")[2]
        return source, section.partition("9. Revues")[0]

    def marks(self, source):
        """Data points drawn by the two scaling charts."""
        section = source.partition("Passage à l'échelle")[2]
        return section.partition("</section>")[0].count('class="dot"><title>')

    def test_archived_benchmark_renders_scaling_and_convergence(self):
        source, text = self.bench()
        self.assertIn("12 cas à jour sur 12", text)
        self.assertIn("dont 12 PASS", text)
        self.assertIn("1.877, 1.968 2.0 ± 0.3 PASS", text)
        self.assertIn("GNU /usr/bin/time", text)
        self.assertIn("1.41 1788 KiB (1.7 Mio)", text)
        self.assertIn("22460 KiB (21.9 Mio)", text)
        self.assertIn("bench_3d_cub8_6 3d_cub8 882 3.56e-12 59.22 58.57 "
                      "62.29 62.67 14828 14916 PASS BLOQUÉ", text)
        self.assertNotIn("Cast3M (lanceur vérifié)", text)
        # Two charts of twelve marks each, with no script and the same CSP.
        self.assertEqual(source.count("<polyline"), 8)
        self.assertEqual(self.marks(source), 24)
        self.assertIn("content=\"default-src 'none'; "
                      "style-src 'unsafe-inline'\"", source)

    def test_missing_benchmark_is_unmeasured(self):
        fixture(self.root)
        source, page = self.build()
        self.assertIn("NON MESURÉ Aucun evidence/*/bench.json", page.text)
        self.assertNotIn("<polyline", source)

    def test_corrupt_benchmark_is_an_anomaly(self):
        for content, message in (
                ("{not json", "bench.json : JSON illisible"),
                ("[" * 100000, "bench.json : JSON illisible"),
                ("[1]", "un objet JSON était attendu"),
                ('{"schema": "other", "cases": []}', "schéma de banc"),
                ('{"schema": "gibiane-perf-bench/v1", "cases": 3}',
                 "schéma de banc")):
            put(self.root, "evidence/b/bench.json", content)
            text = self.build()[1].text
            self.assertIn(message, text, content[:40])
            self.assertIn("Aucun evidence/*/bench.json exploitable", text)

    def test_benchmark_cast3m_needs_the_verified_launcher(self):
        def measured(digest):
            def change(report):
                report["created"] = "2030-01-03T00:00:00+00:00"
                report["oracle_verified"] = True
                report["engines"]["cast3m"]["launcher_sha256"] = digest
                for case in report["cases"]:
                    case["engines"]["cast3m"] = dict(
                        case["engines"]["blood"],
                        wall_ms=dict.fromkeys(
                            ("median", "min", "p95", "max"), 987654.0),
                        peak_rss_kib={"median": 876543, "max": 876543})
                    case["comparison"] = {
                        "available": True,
                        "wall_ratio_blood_over_cast3m": 765432.0}
            return change

        for digest, oracle in ((None, True), ("9" * 64, True),
                               ("c" * 64, False)):
            source, text = self.bench(measured(digest), oracle=oracle)
            for leaked in ("987654", "876543", "765432",
                           "Cast3M (lanceur vérifié)"):
                self.assertNotIn(leaked, source)
            self.assertIn("14828 14916 PASS BLOQUÉ", text)
        source, text = self.bench(measured("c" * 64), oracle=True)
        self.assertIn("Cast3M (lanceur vérifié)", text)
        self.assertIn("987654.00", text)
        self.assertNotIn("765432", source)
        # A verified benchmark still adds nothing to the Cast3M counts.
        self.assertIn("Comparaison différentielle avec Cast3M : 1 cas PASS, "
                      "0 FAIL, 1 sans comparaison, sur 2.",
                      self.build()[1].text)

    def test_stale_benchmark_case_is_excluded(self):
        def change(report):
            report["cases"][-1]["input_sha256"] = "9" * 64
            report["cases"][-4]["input_sha256"] = "9" * 64  # a 2d_bend mesh

        source, text = self.bench(change)
        self.assertIn("10 cas à jour sur 12", text)
        self.assertIn("dont 10 PASS", text)
        self.assertIn("PÉRIMÉ 2 enregistrement(s)", text)
        self.assertNotIn("59.22", source)
        self.assertEqual(self.marks(source), 20)
        self.assertNotIn("1.877", text)
        self.assertIn("un maillage n'est pas un PASS à jour", text)

    def test_hostile_benchmark_values(self):
        hostile = "<img src=x>\ud800"

        def change(report):
            report["created"] = hostile
            report["git_commit"] = hostile
            report["host"] = {"cpus": hostile, "loadavg_start": hostile}
            report["rss_floor_kib"] = float("nan")
            report["engines"]["blood"]["launch_floor"] = {
                "wall_ms": "NaN", "rss_kib": False}
            report["convergence"] = hostile
            cases = report["cases"]
            for case, value in zip(cases, (
                    "NaN", float("nan"), float("inf"), False, -1, 10 ** 400,
                    hostile)):
                blood = case["engines"]["blood"]
                blood["wall_ms"] = dict.fromkeys(blood["wall_ms"], value)
                blood["peak_rss_kib"] = {"median": value, "max": value}
                blood["max_rel_error"] = value
                case["family"] = hostile
            cases[6]["engines"]["blood"]["notes"] = [hostile]
            cases[7]["engines"]["blood"]["values"] = {"RESULT_UY_TIP": "NaN"}
            cases[8]["engines"] = hostile
            report["cases"] += [hostile, {"id": hostile}, {"id": [1]}]

        source, text = self.bench(change)
        self.assertNotIn("<img", source)
        self.assertNotRegex(source, r'="[^"]*\b(nan|inf)\b')
        self.assertIn("&lt;img src=x&gt;", source)
        # Only the five untouched cases, less the two broken ones, are drawn.
        self.assertEqual(self.marks(source), 6)
        # Case 7 has a NaN value, case 8 no engines, case 6 a failure note.
        self.assertIn("dont 9 PASS", text)

    def test_benchmark_pass_needs_every_execution_to_succeed(self):
        def engine(report):
            return report["cases"][0]["engines"]["blood"]

        for change in (
                lambda e: e.update(exit_codes=[0, 0, 1, 0, 0, 0]),
                lambda e: e.update(exit_codes=[0, 0, False, 0, 0, 0]),
                lambda e: e.update(exit_codes=[0] * 5),
                lambda e: e.update(exit_codes=[]),
                lambda e: e.pop("exit_codes"),
                lambda e: e.update(exit_code=1),
                lambda e: e.update(exit_code=False),
                lambda e: e.update(notes=["***** ERREUR"]),
                lambda e: e.update(warnings=["***** ERREUR"]),
                lambda e: e.update(timed_out=True)):
            source, text = self.bench(lambda r: change(engine(r)))
            self.assertIn("dont 11 PASS", text)
            self.assertIn("2.7e-14 NON MESURÉ NON MESURÉ NON MESURÉ NON "
                          "MESURÉ NON MESURÉ NON MESURÉ FAIL", text)
            self.assertEqual(self.marks(source), 22)
            self.assertIn("bench_bar_n20, blood : PASS déclaré mais",
                          self.build()[1].text)

    def test_benchmark_cast3m_trust_needs_flag_and_real_instants(self):
        # The fixture's oracle was installed at 2030-01-01T00:00:00Z.
        later = "2030-01-03T00:00:00+00:00"
        for flag, created, shown in (
                (True, later, True),
                (True, "2029-12-31T23:30:00-01:00", True),
                (False, later, False), (None, later, False),
                (1, later, False), ("true", later, False),
                (True, "2030-01-01T00:30:00+01:00", False),
                (True, "2030-01-03T00:00:00", False),
                (True, "9999-99-99T00:00:00Z", False),
                (True, 2030, False)):
            def change(report):
                report["created"] = created
                if flag is not None:
                    report["oracle_verified"] = flag
                report["engines"]["cast3m"]["launcher_sha256"] = "c" * 64

            _, text = self.bench(change, oracle=True)
            check = self.assertIn if shown else self.assertNotIn
            check("Cast3M (lanceur vérifié)", text, (flag, created))

    def test_extreme_benchmark_measurements_cannot_crash_the_charts(self):
        for value in (1e308, 5e-324, 1.7976931348623157e308):
            def change(report):
                blood = report["cases"][0]["engines"]["blood"]
                blood["wall_ms"]["median"] = value
                blood["peak_rss_kib"]["median"] = value
                floor = report["engines"]["blood"]["launch_floor"]
                floor.update(wall_ms=value, rss_kib=value)

            source, text = self.bench(change)
            self.assertEqual(self.marks(source), 22, value)
            self.assertIn("2.7e-14 NON MESURÉ 1.76", text)


if __name__ == "__main__":
    unittest.main()
