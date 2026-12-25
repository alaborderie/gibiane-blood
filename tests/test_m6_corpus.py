"""corpus/m6: files, fingerprints and references. No engine is run.

Run with: python3 -m unittest tests/test_m6_corpus.py -v
"""
import hashlib
import json
import math
import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]
CORPUS = REPO / "corpus/m6"
NAMES = {name: getattr(math, name)
         for name in ("sqrt", "sin", "cos", "atan", "degrees", "pi")}
NAMES.update(max=max, min=min, __builtins__={})


class M6CorpusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads(
            (CORPUS / "manifest.json").read_text("utf-8"))["cases"]

    def test_the_manifest_lists_every_deck_as_it_is(self):
        self.assertEqual(sorted(c["file"] for c in self.cases), sorted(
            str(p.relative_to(REPO)) for p in CORPUS.glob("*.dgibi")))
        for case in self.cases:
            with self.subTest(case=case["id"]):
                self.assertEqual(case["file"],
                                 f"corpus/m6/{case['id']}.dgibi")
                self.assertEqual(case["sha256"], hashlib.sha256(
                    (REPO / case["file"]).read_bytes()).hexdigest())

    def test_references_are_the_value_of_their_formula(self):
        for case in self.cases:
            for label, q in case["quantities"].items():
                with self.subTest(case=case["id"], label=label):
                    value = eval(q["formula"].split(" ; ")[0], NAMES)
                    self.assertTrue(math.isclose(
                        value, q["value"], rel_tol=1e-12, abs_tol=1e-15))
                    self.assertEqual(q["unit"] == "count", q["rtol"] == 0)

    def test_each_deck_prints_its_quantities_and_nothing_else(self):
        for case in self.cases:
            with self.subTest(case=case["id"]):
                printed = re.findall(r"^\s*MESS '(\w+)' \w+;$",
                                     (REPO / case["file"]).read_text("utf-8"),
                                     re.M)
                self.assertEqual(printed, list(case["quantities"]))
                self.assertEqual(bool(case.get("expect_error")), not printed)


if __name__ == "__main__":
    unittest.main()
