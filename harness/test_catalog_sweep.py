#!/usr/bin/env python3
"""Tests of run_catalog_sweep.py on fake decks and a fake engine."""
import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import run_catalog_sweep as sweep  # noqa: E402

BLOOD = pathlib.Path(os.environ.get(
    "GIBIANE_BLOOD", sweep.ROOT / "build" / "gibiane-blood"))
UNKNOWN = "n'est ni un operateur, ni une procedure, ni un objet connu"
# Whoever names an engine wants every test: a missing tool then fails them.
REQUIRED = "GIBIANE_BLOOD" in os.environ
SANDBOXED = shutil.which("bwrap") and shutil.which("prlimit")


def run_sweep(catalog, out, engine, *extra):
    with contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        return sweep.main(["--catalog-dir", str(catalog), "--blood-bin",
                           str(engine), "--out-dir", str(out),
                           "--workers", "2", *extra])

# The first line of each fake deck says what the fake engine does with it.
ENGINE = r"""#!/bin/sh
[ "$1" = --version ] && exit 0
deck=$7
read -r _ action < "$deck"
fail() { echo "***** ERREUR [$1] $deck:2 : $2"; exit 1; }
case $action in
  ok) echo done; echo "*** AVERTISSEMENT : printed by the deck" ;;
  warned) echo "*** AVERTISSEMENT : PRIVATE WARNING" >&2
    echo "*** AVERTISSEMENT : again" >&2 ;;
  noted) echo "note : TRAC ignore, pas de sortie graphique sans OPTI 'TRAC' 'SVG'" >&2
    echo "note : PRIVATE NOTE" >&2; echo "note : printed by the deck"
    echo "*** AVERTISSEMENT : and a warning" >&2; echo " note : not at the start" >&2 ;;
  unknown) fail "OPERATEUR INCONNU" "'secretname' n'est ni un operateur, ni une procedure, ni un objet connu" ;;
  erre) fail "ERREUR UTILISATEUR" "private deck text" ;;
  ignored) echo "***** ERREUR [TYPE] ligne:2 : SI attend un LOGIQUE, pas un MOT"
    echo "***** ERREUR [ERREUR UTILISATEUR] ligne:3 : erreur 5" ;;
  usage) exit 2 ;;
  trap) echo "panic: PRIVATE CRASH TEXT" >&2; exit 101 ;;
  signal) kill -SEGV $$ ;;
  sleep) sleep 30 ;;
  probe)
    [ "$(ls /deck | wc -l)" = 1 ] || exit 3
    [ "$(find . -type f | wc -l)" = 0 ] || exit 4
    ( echo x >> "$deck" ) 2>/dev/null && exit 5
    ( : > /data/x ) 2>/dev/null && exit 6
    [ "$(tail -n +3 /proc/net/dev | grep -vc ' *lo:')" = 0 ] || exit 7
    [ "$#:$5 $6" = "7:--env CASTEM_DIVERS=." ] || exit 8
    [ -z "$HOME$USER$CASTEM_DIVERS" ] || exit 9
    : > "$4/written" ;;
esac
"""


class Pure(unittest.TestCase):
    def test_redaction_keeps_gibiane_words_only(self):
        self.assertEqual(sweep.redact("ERREUR UTILISATEUR", "secret"),
                         "ERRE declenche par le jeu")
        self.assertEqual(sweep.redact("OPERATEUR INCONNU", f"'droite' {UNKNOWN}"),
                         f"'DROI' {UNKNOWN}")
        self.assertEqual(sweep.redact("OPERATEUR INCONNU", f"'zzsecret' {UNKNOWN}"),
                         f"'…' {UNKNOWN}")
        self.assertEqual(
            sweep.redact("NON SUPPORTE", "MODE : modele ou element 'EULER'"),
            "MODE : modele ou element 'EULER'")
        self.assertEqual(
            sweep.redact("NON SUPPORTE",
                         "MODE : modele ou element 'PRIVATE DECK TEXT'"),
            "MODE : modele ou element '…'")
        self.assertEqual(sweep.redact("SYNTAXE", "caractere inattendu (octet 194)"),
                         "caractere inattendu (octet 194)")
        self.assertEqual(
            sweep.redact("ENTREE-SORTIE", "REST : fichier absent du repertoire "
                         "de donnees : 'PRIVATE.sauv'"),
            "REST : fichier absent du repertoire de donnees : '…'")
        self.assertEqual(sweep.redact("VALEUR", "PRIVATE DECK TEXT"),
                         sweep.UNRECOGNIZED)
        for message in ("PROG : nombre attendu, pas MOT PRIVATE DECK TEXT",
                        "indice PRIVATE DECK TEXT absent de la table",
                        "LIRE : '..' refuse dans le nom de fichier 'PRIVATE/..'",
                        "SI attend un LOGIQUE, pas un MOT (nom(s) sans objet "
                        "affecte, lu(s) comme MOT : PRIVATE)"):
            self.assertNotIn("PRIVATE", sweep.redact("TYPE", message), message)

    def test_scan_deck(self):
        self.assertEqual(sweep.scan_deck("SI A; ERRE 5; FINSI;\nFIN;"), (True, True))
        self.assertEqual(sweep.scan_deck("'ERRE' 5;\n'FIN' ;"), (True, True))
        self.assertEqual(sweep.scan_deck("X*ENTIER = 1; X ERRE 5; FIN;"), (True, True))
        self.assertEqual(sweep.scan_deck("X = 1; (X > 0) ERRE 5; FIN;"), (True, True))
        self.assertEqual(sweep.scan_deck(
            "DEBP P; FIN; FINP; REPE B 2; 'FIN' B; ERRE 5; FIN;"), (True, True))
        self.assertEqual(sweep.scan_deck("REPE B 2;\n'FIN' B;\nOPTI 'ERRE' 1;"),
                         (False, False))
        self.assertEqual(sweep.scan_deck(
            "* ERRE 5; FIN;\nOPTI ERRE IGNORE;\nMESS 'ERREUR de maillage';"),
            (False, False))
        for source in ("MESS 'ERRE'; FIN;", "MESS 'a; ERRE 5;'; FIN;",
                       "X = MOT 'ERRE'; FIN;", "T . 'ERRE' = 1; FIN;",
                       "FIN; ERRE 5;", "SI A; FIN; FINSI; FIN; ERRE 5;"):
            self.assertEqual(sweep.scan_deck(source), (False, True), source)
        for source in ("MESS (ERRE 5); FIN;", "MESS ((ERRE 5)); FIN;",
                       "MESS ('ERRE' 5); FIN;", "X = (ERRE 5); FIN;",
                       "X = 1; MESS (X ERRE 5); FIN;", "MESS T.(ERRE 5); FIN;"):
            self.assertEqual(sweep.scan_deck(source), (True, True), source)
        for source in ("MESS ('ERRE'); FIN;", "MESS (ERRE); FIN;",
                       "MESS ('(ERRE 5)'); FIN;", "* MESS (ERRE 5);\nFIN;",
                       "FIN; MESS (ERRE 5);"):
            self.assertEqual(sweep.scan_deck(source), (False, True), source)

    def test_classify(self):
        self.assertEqual(sweep.classify(0, None)[0], "EXECUTED_NO_ERROR")
        self.assertEqual(sweep.classify(None, None)[0], "TIMEOUT")
        self.assertEqual(sweep.classify(139, None)[::2], ("CRASH", "SIGSEGV"))
        self.assertEqual(sweep.classify(-9, None)[0], "CRASH")
        self.assertEqual(sweep.classify(1, None)[:2], ("ERROR", "SANS DIAGNOSTIC"))


@unittest.skipUnless(SANDBOXED or REQUIRED,
                     "bwrap and prlimit are required")
class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = pathlib.Path(cls.tmp.name)
        cls.catalog, cls.out = tmp / "catalog", tmp / "out"
        engine = tmp / "engine"
        engine.write_text(ENGINE)
        engine.chmod(0o755)
        suites = {"verification_Cast3M": {"sub/probe": "probe"},
                  "dgibi": {a: a for a in ("ok", "unknown", "erre", "ignored",
                                           "usage", "trap", "signal", "sleep",
                                           "warned", "noted")}}
        for suite, decks in suites.items():
            for name, action in decks.items():
                path = cls.catalog / suite / f"{name}.dgibi"
                path.parent.mkdir(parents=True, exist_ok=True)
                body = "SI X; ERRE 5; FINSI;\n" if action in ("ok", "erre") else ""
                path.write_text(f"* {action}\n{body}PRIVATE_SOURCE = 1;\nFIN;\n")
        (cls.catalog / "divers").mkdir()
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            cls.code = sweep.main([
                "--catalog-dir", str(cls.catalog), "--blood-bin", str(engine),
                "--out-dir", str(cls.out), "--timeout", "2", "--workers", "4"])
        cls.text = (cls.out / "summary.json").read_text()
        cls.summary = json.loads(cls.text)
        cls.decks = {r["deck"]: r for r in cls.summary["decks"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def status(self, name):
        return self.decks[f"{name}.dgibi"]["execution"]["status"]

    def test_statuses(self):
        self.assertEqual(self.code, 0)
        self.assertEqual(self.summary["suites"]["dgibi"]["execution"],
                         {"EXECUTED_NO_ERROR": 3, "ERROR": 4, "TIMEOUT": 1,
                          "CRASH": 2})
        self.assertEqual(self.status("sleep"), "TIMEOUT")
        self.assertEqual(self.status("ignored"), "ERROR")
        # The second diagnostic is an ERRE; the first one stays the blocker.
        ignored = self.decks["ignored.dgibi"]
        self.assertEqual(ignored["execution"]["label"], "TYPE")
        self.assertTrue(ignored["assertions"]["erre_fired"])
        crashes = {c["deck"]: c for c in self.summary["suites"]["dgibi"]["crashes"]}
        self.assertEqual(crashes["trap.dgibi"]["exit_code"], 101)
        self.assertIn("SIGSEGV", crashes["signal.dgibi"]["error"])

    def test_warnings_and_notes_of_the_engine_are_counted(self):
        found = {name: [self.decks[f"{name}.dgibi"]["execution"][k] for k in (
            "warnings", "notes", "drawing_notes")] for name in ("ok", "warned", "noted")}
        self.assertEqual(found, {"ok": [0, 0, 0], "warned": [2, 0, 0], "noted": [1, 2, 1]})
        self.assertNotIn("PRIVATE WARNING", self.text)
        self.assertNotIn("PRIVATE NOTE", self.text)

    def test_the_conditions_are_recorded(self):
        run = self.summary["run"]
        for key in ("runner_sha256", "vocabulary_sha256", "data_sha256"):
            self.assertRegex(run[key], r"^[0-9a-f]{64}$")
        self.assertEqual(len(run["load_average"]), 2)

    def test_the_data_digest_sees_names_and_contents(self):
        tmp = pathlib.Path(self.tmp.name) / "tree"
        (tmp / "sub").mkdir(parents=True)
        seen = [sweep.tree_sha256(tmp)]
        for name, text in (("a", "1"), ("a", "2"), ("sub/a", "2")):
            (tmp / name).write_text(text)
            seen.append(sweep.tree_sha256(tmp))
        self.assertEqual(len(set(seen)), 4)

    def swept_while(self, change, name="swapped"):
        """A sweep of `* erre` where `change` runs just before each engine."""
        tmp = pathlib.Path(self.tmp.name) / name
        deck, engine = tmp / "catalog" / "dgibi" / "a.dgibi", tmp / "engine"
        table = tmp / "catalog" / "divers" / "table"
        for path, text in ((deck, "* erre\nFIN;\n"), (table, "old\n"), (engine, ENGINE)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        engine.chmod(0o755)
        digests = {p: sweep.file_sha256(p) for p in (deck, engine)}
        data = sweep.tree_sha256(table.parent)
        (tmp / "catalog" / "SHA256SUMS").write_text(f"{digests[deck]}  dgibi/a.dgibi\n")
        run = sweep.Sandbox.run

        def changed(sandbox, name, *args):
            if name is not None:
                change(deck, engine, table)
            return run(sandbox, name, *args)
        with unittest.mock.patch.object(sweep.Sandbox, "run", changed):
            self.assertEqual(run_sweep(tmp / "catalog", tmp / "out", engine,
                                       "--suite", "dgibi"), 0)
        found = json.loads((tmp / "out" / "summary.json").read_text())
        record, run = found["decks"][0], found["run"]
        self.assertEqual((record["sha256"], run["blood_sha256"], run["data_sha256"],
                          run["hashes_verified"], run["private_copies"]),
                         (digests[deck], digests[engine], data, "1/1", True))
        return record["execution"]["label"]

    def test_the_engine_reads_the_bytes_that_were_hashed(self):
        fired = "ERREUR UTILISATEUR"
        self.assertEqual(self.swept_while(lambda *paths: None, "still"), fired)

        def swap(deck, engine, table):
            deck.write_text("* ok\nFIN;\n")
            engine.write_text("#!/bin/sh\nexit 0\n")
            table.write_text("new\n")
        self.assertEqual(self.swept_while(swap), fired)

    def test_the_engine_reads_the_data_that_was_hashed(self):
        engine = ENGINE.replace("  erre) fail", """  erre)
    [ "$(cat /data/table)" = old ] || exit 9
    fail""")
        with unittest.mock.patch.dict(globals(), ENGINE=engine):
            self.assertEqual(self.swept_while(
                lambda deck, engine, table: table.write_text("new\n"), "data"),
                "ERREUR UTILISATEUR")

    def test_no_copy_is_left(self):
        tmp = pathlib.Path(self.tmp.name) / "left"
        tmp.mkdir()
        with unittest.mock.patch.object(tempfile, "tempdir", str(tmp)):
            self.assertEqual(run_sweep(self.catalog, self.out, pathlib.Path(
                self.tmp.name) / "engine", "--timeout", "2"), 0)
        self.assertEqual(list(tmp.iterdir()), [])

    def test_a_redacted_class_is_redacted_to_itself(self):
        for label, message in (
                ("NON SUPPORTE", "MODE : modele ou element 'VISCOPLASTIQUE'"),
                ("NON SUPPORTE", "MODE : modele ou element 'PRIVATE'"),
                ("VALEUR", "CERC : les deux extremites ne sont pas a la meme distance "
                           "du centre (1.5 et 2)"),
                ("SYNTAXE", "caractere inattendu (octet 194)"),
                ("OPERATEUR INCONNU", f"'BRUIT' {UNKNOWN}"),
                ("TYPE", "SI attend un LOGIQUE, pas un MOT (nom(s) sans objet affecte, "
                         "lu(s) comme MOT : PRIVATE)")):
            once = sweep.redact(label, message)
            self.assertNotEqual(once, sweep.UNRECOGNIZED)
            self.assertNotIn("PRIVATE", once)
            self.assertEqual(sweep.redact(label, once), once)

    def test_isolation(self):
        self.assertEqual(self.status("sub/probe"), "EXECUTED_NO_ERROR",
                         self.decks["sub/probe.dgibi"]["execution"])

    def test_three_registers_stay_apart(self):
        ok, erre = self.decks["ok.dgibi"], self.decks["erre.dgibi"]
        self.assertTrue(ok["assertions"]["test_present_reached_end"])
        self.assertTrue(erre["assertions"]["erre_fired"])
        self.assertFalse(erre["assertions"]["test_present_reached_end"])
        for r in self.decks.values():
            self.assertEqual(r["oracle"], sweep.ORACLE)

    def test_no_deck_text_in_outputs(self):
        for text in (self.text, (self.out / "report.md").read_text()):
            for private in ("PRIVATE_SOURCE", "private deck text", "secretname",
                            "PRIVATE CRASH TEXT"):
                self.assertNotIn(private, text)
        self.assertEqual(
            self.summary["suites"]["dgibi"]["top_unknown_operators"],
            [{"operator": "…", "decks": 1}])

    def test_links_are_refused_and_never_followed(self):
        tmp = pathlib.Path(self.tmp.name)
        sentinel = tmp / "sentinel"
        sentinel.write_text("intact")
        for target in ("summary.json", "report.md", None):
            out = tmp / f"linked-{target}"
            if target:
                out.mkdir()
                (out / target).symlink_to(sentinel)
            else:
                (tmp / "elsewhere").mkdir()
                out.symlink_to(tmp / "elsewhere")
            self.assertEqual(run_sweep(self.catalog, out, tmp / "engine",
                                       "--timeout", "2"), 2, target)
            self.assertEqual(sentinel.read_text(), "intact")
        self.assertEqual(list((tmp / "elsewhere").iterdir()), [])

    def test_a_link_in_a_parent_of_the_out_dir_is_refused(self):
        tmp = pathlib.Path(self.tmp.name)
        dest, link = tmp / "dest", tmp / "parent-link"
        (dest / "sub").mkdir(parents=True)
        sentinel = dest / "sub" / "summary.json"
        sentinel.write_text("safe")
        link.symlink_to(dest)
        for out in (link / "sub", link / "newsub",
                    pathlib.Path(os.path.relpath(link / "sub"))):
            self.assertEqual(run_sweep(self.catalog, out, tmp / "engine",
                                       "--timeout", "2"), 2, out)
        self.assertEqual(sentinel.read_text(), "safe")
        self.assertEqual([p.name for p in dest.iterdir()], ["sub"])
        self.assertEqual([p.name for p in (dest / "sub").iterdir()],
                         ["summary.json"])

    def test_publish_replaces_a_link_planted_after_the_check(self):
        tmp = pathlib.Path(self.tmp.name)
        sentinel, out = tmp / "late-sentinel", tmp / "late"
        sentinel.write_text("intact")
        fd = sweep.open_out_dir(out)
        self.addCleanup(os.close, fd)
        (out / "summary.json").symlink_to(sentinel)
        sweep.publish(fd, "summary.json", "new")
        self.assertEqual(sentinel.read_text(), "intact")
        self.assertFalse((out / "summary.json").is_symlink())
        self.assertEqual([p.name for p in out.iterdir()], ["summary.json"])


@unittest.skipUnless(REQUIRED or (SANDBOXED and BLOOD.is_file()),
                     "needs bwrap, prlimit and a built gibiane-blood")
class RealEngine(unittest.TestCase):
    """The review's reproducers, against the engine's own output."""

    DECKS = {
        "ignored": "OPTI ERRE IGNORE;\nERRE 5;\nFIN;\n",
        "leak": "X = PROG 'PRIVATE DECK TEXT'; FIN;\n",
        "argument": "MESS 'ERRE'; FIN;\n",
        "grouped": "MESS (ERRE 5); FIN;\n",
        "nested": "MESS ((ERRE 5)); FIN;\n",
        "quoted": "MESS ('ERRE'); FIN;\n",
        "operator": "'ERRE' 5; FIN;\n",
        "divers": "D = 'VENV' 'CASTEM_DIVERS';\nF = 'CHAINE' D '/sub/table.csv';\n"
                  "SI (F NEG './sub/table.csv'); ERRE 1; FINSI;\n"
                  "T = LIRE 'CSV' F;\nFIN;\n",
        "escape": "T = LIRE 'CSV' (CHAI (VENV CASTEM_DIVERS) '/../table.csv');\nFIN;\n",
        "host": "SI ((VENV 'HOME') NEG ' '); ERRE 1; FINSI;\n"
                "SI ((VENV 'PATH') NEG ' '); ERRE 2; FINSI;\n"
                "SI ((VENV 'USER') NEG ' '); ERRE 3; FINSI;\n"
                "SI ((VENV 'LANG') NEG ' '); ERRE 4; FINSI;\nFIN;\n",
    }

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = pathlib.Path(cls.tmp.name)
        (tmp / "catalog" / "dgibi").mkdir(parents=True)
        for name, source in cls.DECKS.items():
            (tmp / "catalog" / "dgibi" / f"{name}.dgibi").write_text(source)
        (tmp / "catalog" / "divers" / "sub").mkdir(parents=True)
        (tmp / "catalog" / "divers" / "sub" / "table.csv").write_text("1;2\n3;4\n")
        assert run_sweep(tmp / "catalog", tmp / "out", BLOOD,
                         "--suite", "dgibi") == 0
        cls.outputs = [(tmp / "out" / n).read_text() for n in sweep.OUTPUTS]
        cls.decks = {r["deck"][:-6]: r
                     for r in json.loads(cls.outputs[0])["decks"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def facts(self, name):
        r = self.decks[name]
        return (r["execution"]["status"], r["execution"]["exit_code"],
                *(r["assertions"][k] for k in (
                    "has_internal_test", "erre_fired", "test_present_reached_end")))

    def test_only_the_data_directory_is_named_by_the_environment(self):
        done = ("EXECUTED_NO_ERROR", 0, True, False, True)
        self.assertEqual(self.facts("divers"), done,
                         self.decks["divers"]["execution"])
        # LANG is set in the sandbox: the engine still does not read it.
        self.assertEqual(self.facts("host"), done,
                         self.decks["host"]["execution"])
        self.assertEqual(self.facts("escape")[:2], ("ERROR", 1))
        self.assertIn("'..' refuse", self.decks["escape"]["execution"]["error"])
        self.assertEqual(json.loads(self.outputs[0])["run"]["environment"],
                         {"CASTEM_DIVERS": "."})

    def test_reproducers(self):
        self.assertEqual(self.facts("ignored"), ("ERROR", 0, True, True, False))
        self.assertEqual(self.facts("argument"),
                         ("EXECUTED_NO_ERROR", 0, False, False, False))
        self.assertEqual(self.facts("operator"), ("ERROR", 1, True, True, False))
        for name in ("grouped", "nested"):
            self.assertEqual(self.facts(name), ("ERROR", 1, True, True, False))
        self.assertEqual(self.facts("quoted"),
                         ("EXECUTED_NO_ERROR", 0, False, False, False))
        self.assertEqual(self.facts("leak")[:2], ("ERROR", 1))
        self.assertEqual(self.decks["leak"]["execution"]["error"],
                         "PROG : nombre attendu, pas MOT …")
        for text in self.outputs:
            self.assertNotIn("PRIVATE", text)


if __name__ == "__main__":
    unittest.main()
