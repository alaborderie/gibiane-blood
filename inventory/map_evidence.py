#!/usr/bin/env python3
"""Link inventory items to the decks of the pinned evidence runs.

  map_evidence.py           fail if gibiane_coverage.json differs from a rebuild
  map_evidence.py --write   regenerate it (then run summarize_coverage.py --write)

Decks are read as the Blood lexer and interpreter read them: see deck.py. No
engine is run. Every repeat of every case is re-read from its raw output and
judged again with the harness's own functions; a recorded status that differs is
an error. Detection is static: a feature is "exposed" when it occurs in
a deck's code. What that proves depends on how Blood did on the whole deck, and
is never agreement with Cast3M, which only `status: passed` claims. This script
never sets or removes `passed`.
"""
import hashlib
import importlib.util
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HARNESS = _module("gibiane_run_suite", "harness/run_suite.py")
READER = _module("gibiane_deck", "inventory/deck.py")
Deck, four = READER.Deck, READER.four

# The runs the inventory rests on. They live in code, not in the JSON, so a
# regeneration cannot forget one. Replace a run only by one holding its cases.
REGISTERED_RUNS = (
    {"id": "m6",
     "summary": "evidence/m6-all/summary.json",
     "sha256": "072c6111f6c40a6ecbd332863a41270746a5f651184e828fcb424f610a688acd",
     "git_commit": "97d7c395fe3350b779227988bed5cc7a130c7ee6"},
    {"id": "holdout_m6",
     "summary": "evidence/m6-holdout/summary.json",
     "sha256": "d146df98c9a4b49f3056f82433777579226a1942ad54ace1e3e8c3c577e23d6b",
     "git_commit": "97d7c395fe3350b779227988bed5cc7a130c7ee6"},
)
MANIFESTS = tuple(f"corpus/{d}manifest.json" for d in (
    "", "extended/", "advanced/", "holdout_inc4/", "wave56/", "m6/"))
INVENTORY = "inventory/gibiane_coverage.json"
CLASSES = ("blood_analytical_pass", "expected_refusal",
           "refusal_non_probative", "in_failed_deck", "in_negative_deck")
NO_ORACLE = ("Blood seul conforme (analytique ou refus attendu); "
             "oracle Cast3M indisponible")

def op(*names):
    """An operator or instruction word the deck calls, in any spelling."""
    wanted = {four(name) for name in names}
    return lambda deck: bool(deck.ops & wanted)


def said(verbs, *options):
    """A literal word among the arguments of a call to one of `verbs`."""
    verbs = {four(verb) for verb in verbs.split()}
    wanted = {four(option) for option in options}
    return lambda deck: any(verb in verbs and words & wanted
                            for verb, words, _ in deck.calls)


def variant(verb, *kinds):
    """A call to `verb` whose first argument is one of these literal words.

    Later words are component names and the like, whatever they spell.
    """
    wanted = {(four(verb), four(kind)) for kind in kinds}
    return lambda deck: bool(deck.variants & wanted)


def opti(option, value=None):
    """An `OPTI` keyword, with this value if one is given."""
    option, value = four(option), value and four(value)
    return lambda deck: any(found == option and value in (None, given)
                            for found, given in deck.options)


def sorts(form):
    """A `SORT` whose format word, its first argument, is `form`."""
    return lambda deck: four(form) in deck.formats


def fed(verb, *producers):
    """A call to `verb` on something one of `producers` made."""
    wanted = set(producers)
    return lambda deck: any(name == verb and behind & wanted
                            for name, _, behind in deck.calls)


def key(*names):
    """A quoted table index, which the engine compares whole."""
    return lambda deck: bool(deck.keys & set(names))


def marked(mark):
    """A procedure parameter written NAME*TYPE or NAME/TYPE."""
    return lambda deck: mark in deck.params


def code(pattern):
    compiled = re.compile(pattern, re.M)
    return lambda deck: bool(compiled.search(deck.code))


def every(*checks):
    return lambda deck: all(check(deck) for check in checks)


def without(check):
    return lambda deck: not check(deck)


def either(*checks):
    return lambda deck: any(check(deck) for check in checks)


def cases(*ids):
    """Reviewed by hand, for behaviour no token identifies."""
    return lambda deck: deck.case_id in ids


mechanical, thermal = said("MODE", "MECA"), said("MODE", "THER")

def draws(verb, accept=lambda behind: True):
    """A `verb` made while SVG output is on, on operands `accept` takes.

    Without `OPTI 'TRAC' 'SVG'` the engine skips TRAC and DESS: they draw
    nothing.
    """
    return lambda deck: any(deck.calls[i][0] == verb and accept(deck.calls[i][2])
                            for i in deck.drawn)


MESHERS = frozenset(("DROI", "CERC", "DALL", "TRAN", "VOLU", "ROTA", "REGL",
                     "SURF", "ELEM", "PLUS", "MOIN", "ENVE", "FACE", "COTE"))
FIELD_MAKERS = frozenset(("SIGM", "EPSI", "RESO", "GRAD", "EXCO"))

SHAPES = ("POI1", "SEG2", "SEG3", "TRI3", "TRI6", "QUA4", "QUA8", "CUB8", "CU20",
          "TET4", "TE10", "PRI6", "PR15", "PYR5", "PY13", "TRI7", "QUA9", "TE15",
          "PR21", "CU27")

# item -> detector. An item absent here keeps its hand-written status: no deck
# can be tied to it without guessing. Object types are inferred from the
# operator that produces them.
DETECTORS = {
    **{f"language/{n}": op(n) for n in (
        "OPTI", "MESS", "FIN", "CHAI", "MOT", "TEXT", "ENTI", "FLOT", "ABS",
        "EXP", "LOG", "SIN", "COS", "TAN", "ATG", "OUBL", "TYPE", "EXIS",
        "ARGU", "NBNO", "NBEL", "LIST", "SAUT", "TEMP")},
    "language/operator_shadowing": lambda deck: bool(deck.hiding),
    "language/real_table_keys": lambda deck: bool(deck.real_keys),
    "language/**": code(r"\*\*"),
    "language/assignment": code(r"^\s*[A-Z_][A-Z0-9_]*\s*="),
    "language/comments": lambda deck: deck.commented,
    "language/quoted_strings": lambda deck: bool(deck.words),
    "language/integer_float_literals": code(r"(?<![\w&])\d"),
    "language/arithmetic": code(r"[\w)']\s+(?:\*\*|[-+*/])\s+[\w('-]"),
    "language/comparisons": either(op("EGA", "NEG"),
                                   code(r"<EG|>EG|\s[<>]\s")),
    "language/logicals": op("OU", "NON"),
    "language/name_truncation": cases("lang_math_truncation"),
    "control_flow/SI": op("SI"),
    "control_flow/SINO": op("SINO"),
    "control_flow/SINON_SI": code(r"(?<!\w)SINON?\s+SI(?!\w)"),
    "control_flow/FINSI": op("FINSI"),
    "control_flow/REPE": op("REPE"),
    "control_flow/FIN_bloc": code(r"^\s*FIN\s+[A-Z]\w*\s*;"),
    "control_flow/QUIT": op("QUIT"),
    "control_flow/ITER": op("ITER"),
    "control_flow/MULT_nested_loops": cases("lang_control_flow"),
    "control_flow/&iterator": code(r"&\w+"),
    "control_flow/ERRE": op("ERRE"),
    **{f"procedures/{n}": op(n) for n in ("DEBP", "FINP", "RESPRO")},
    "procedures/positional_args": op("DEBP"),
    "procedures/typed_args": marked("*"),
    "procedures/optional_args": marked("/"),
    "procedures//'_argument": marked("/"),
    "procedures/recursion": cases("lang_procedures_recursion"),
    "procedures/local_scope": cases("lang_procedures_recursion"),
    "objects/ENTIER": code(r"=\s*-?\d+\s*;"),
    "objects/FLOTTANT": code(r"\d\.(?:\d|E|\s|;|\))"),
    "objects/LOGIQUE": lambda deck: bool(deck.constants),
    "objects/MOT": lambda deck: bool(deck.words),
    "objects/POINT": code(r"=\s*-?\d[\d.E+-]*\s+-?\d[\d.E+-]*(?:\s+-?\d[\d.E+-]*)?\s*;"),
    "objects/MAILLAGE": op("DROI", "DALL"),
    "objects/MMODEL": op("MODE"),
    "objects/MCHAML": op("MATE", "SIGM"),
    "objects/CHPOINT": op("FORC", "DEPI", "RESO"),
    "objects/RIGIDITE": op("RIGI", "COND", "BLOQ"),
    "objects/TABLE": op("TABL"),
    "objects/LISTENTI": op("LECT"),
    "objects/LISTREEL": op("PROG"),
    "objects/LISTMOTS": op("MOTS"),
    "objects/EVOLUTIO": op("EVOL"),
    "objects/CHARGEME": op("CHAR"),
    "objects/PROCEDUR": op("DEBP"),
    "objects/DEFORME": op("DEFO"),
    **{f"meshing/{n}": op(n) for n in (
        "DROI", "DALL", "POIN", "VOLU", "CERC", "ELIM", "ELEM", "ENVE", "PLUS",
        "REGL", "COTE", "DIFF", "VIDE", "INVE", "UNIQ", "ORIE", "ARET", "REGE",
        "FACE", "SURF", "ROTA", "PAVE", "CONT", "INTE", "MOIN", "HOMO", "SYME",
        "TOUR")},
    "meshing/DEPL_move": op("DEPL"),
    "meshing/DENS": either(op("DENS"), opti("DENS")),
    # Meshes only: fields and matrices by hand, and changes of support, are
    # items of their own.
    "meshing/MANU": variant("MANU", *SHAPES),
    "meshing/CHAN": said("CHAN", *SHAPES, "LINE", "QUAD", "QUAF"),
    "meshing/DINI_DFIN": said("TRAN VOLU REGL ROTA", "DINI", "DFIN"),
    # The operator, or the translation option of VOLU.
    "meshing/TRAN": either(op("TRAN"), said("VOLU", "TRAN")),
    **{f"meshing/{n}": either(opti("ELEM", n), variant("MANU", n)) for n in (
        "SEG2", "SEG3", "TRI3", "TRI6", "QUA4", "QUA8", "CUB8", "CU20",
        "TET4", "TE10", "PRI6", "PYR5")},
    **{f"operators/{n}": op(n) for n in (
        "EXTR", "EXCO", "MAXI", "MINI", "GRAD", "NOMC", "SOMM", "RESU",
        "MOTS", "PROG", "LECT", "EVOL", "IPOL", "INSE", "ENLE", "NORM",
        "PSCA", "TABL", "COLI", "DIME", "CHAR", "ET", "COOR", "REDU", "MESU",
        "INT_COMP", "XTY", "PVEC", "INDE")},
    "operators/POIN_select": said("POIN", "PROC", "PLAN"),
    # An operator's quoted variant is a distinct feature.
    **{f"operators/MANU_{kind}": variant("MANU", kind)
       for kind in ("CHML", "CHPO")},
    **{f"operators/{verb}_{kind}": said(verb, kind)
       for verb, kind in (("CHAN", "CHPO"), ("CHAN", "CHAM"),
                          ("CHAN", "NOEUD"))},
    "operators/INTG_EVOL": fed("INTG", "EVOL"),
    # The sorting operator; EXTR's 'ORDO' option is something else.
    "operators/ORDO": op("ORDO"),
    "solvers/RESO_direct": op("RESO"),
    # No token tells the size of a system. In this deck a gdb breakpoint saw
    # algebra.Fronts.of and Fronts.approach run.
    "solvers/RESO_multifrontal_LDLT": cases("w6a_multifrontal_3d"),
    "solvers/RESO_constraints": every(op("RESO"), op("BLOQ")),
    "solvers/RESO_singular_diagnostic": cases("singular_stiffness"),
    "solvers/RESO_unilateral": said("BLOQ", "MAXI"),
    "solvers/RIGI_ET_assembly": fed("ET", "RIGI", "COND"),
    "solvers/REAC": op("REAC"),
    "solvers/BLOQ": op("BLOQ"),
    "solvers/DEPI": op("DEPI"),
    "solvers/RELA": op("RELA"),
    "materials/ELAS_isotropic": every(
        said("MODE", "ELASTIQUE"), without(said("MODE", "ORTHOTROPE"))),
    "materials/ELAS_orthotropic": said("MODE", "ORTHOTROPE"),
    "materials/VMIS_isotropic": every(said("MODE", "PLASTIQUE"),
                                      said("MODE", "ISOTROPE")),
    "materials/VMIS_kinematic": every(said("MODE", "PLASTIQUE"),
                                      said("MODE", "CINEMATIQUE")),
    "materials/MATE": op("MATE"),
    "materials/TRAC_curve": said("MATE", "TRAC"),
    **{f"linear_mechanics/{n}": op(n) for n in (
        "MODE", "RIGI", "SIGM", "EPSI", "FORC", "BSIG", "THET", "MOME",
        "PRES")},
    **{f"linear_mechanics/{n}": said("MODE", n) for n in (
        "BARR", "POUT", "TIMO", "COQ4", "COQ2", "COQ3", "DKT")},
    # Bars and beams in a plane deck are not a continuum hypothesis.
    **{f"linear_mechanics/plane_{name}": every(
        mechanical, opti("MODE", option),
        without(said("MODE", "BARR", "POUT")))
       for name, option in (("stress", "CONT"), ("strain", "DEFO"))},
    "linear_mechanics/axisymmetric": opti("MODE", "AXIS"),
    "linear_mechanics/3D_solid": every(mechanical, opti("ELEM", "CUB8")),
    "linear_mechanics/thermal_strain": op("THET"),
    "linear_mechanics/VMIS_stress": op("VMIS"),
    "linear_mechanics/PRIN": op("PRIN"),
    "linear_mechanics/INVA": op("INVA"),
    **{f"io/{n}": op(n) for n in ("SAUV", "REST", "SORT")},
    **{f"io/OPTI_{n}": opti(n) for n in ("SAUV", "REST", "SORT")},
    "io/LIRE_CSV": said("LIRE", "CSV"),
    **{f"io/SORT_{name}": sorts(option)
       for name, option in (("VTK", "VTK"), ("CSV", "CSV"),
                            ("EXCEL", "EXCE"), ("NAS", "NAS"))},
    "visualization/OPTI_TRAC_SVG": opti("TRAC", "SVG"),
    "visualization/TRAC": draws("TRAC"),
    "visualization/TRAC_mesh": draws("TRAC", lambda behind: behind
                                     and behind <= MESHERS),
    "visualization/TRAC_field": draws("TRAC", lambda behind: behind
                                      & FIELD_MAKERS
                                      and not behind & {"DEFO", "VECT"}),
    "visualization/TRAC_deformed": draws("TRAC",
                                         lambda behind: "DEFO" in behind),
    "visualization/DESS": draws("DESS"),
    **{f"visualization/{n}": op(n) for n in ("DEFO", "VECT")},
    "nonlinear/PASAPAS": op("PASAPAS"),
    "nonlinear/PASAPAS_time_stepping": every(op("PASAPAS"),
                                             key("TEMPS_CALCULES")),
    "nonlinear/plasticity": said("MODE", "PLASTIQUE"),
    "nonlinear/unilateral_contact": said("BLOQ", "MAXI"),
    "thermal/COND": op("COND"),
    "thermal/CAPA": op("CAPA"),
    "thermal/steady_conduction": every(thermal, op("RESO"),
                                       without(op("PASAPAS"))),
    "thermal/transient_conduction": every(thermal, op("PASAPAS")),
    "thermal/PASAPAS_thermal": every(thermal, op("PASAPAS")),
    "thermal/convection": said("MODE", "CONVECTION"),
    "thermal/CONV": op("CONV"),
    "thermal/source_volumic": op("SOUR"),
    "thermal/SOUR": op("SOUR"),
    "thermal/FLUX": op("FLUX"),
    "dynamics/MASS": op("MASS"),
    "dynamics/VIBR_proche": said("VIBR", "PROCHE"),
    "dynamics/VIBR_simultaneous": said("VIBR", "SIMULTANE"),
    "dynamics/VIBR_interval": said("VIBR", "INTERVALLE"),
    "dynamics/modal_basis": either(said("VIBR", "TBAS"), key("MODES")),
    "couplings/thermo_mechanics": every(mechanical, op("THET")),
    "couplings/diffusion_species": said("MODE", "DIFFUSION"),
    "negative/syntax_error": cases("syntax_error", "neg_unclosed_si"),
    "negative/unknown_operator": cases("unknown_operator"),
    "negative/division_by_zero": cases("division_by_zero"),
    "negative/singular_stiffness": cases("singular_stiffness"),
    "negative/type_mismatch": cases("type_mismatch"),
    "negative/missing_object": cases("neg_missing_object"),
    "negative/out_of_bounds_EXTR": cases("neg_oob_extr"),
    "negative/incompatible_element_model": cases("neg_bad_elem_mode"),
    **{f"negative/{n}": cases(f"m6_neg_{n}") for n in (
        "missing_material", "incompatible_supports", "missing_file",
        "invalid_mesh")},
    "third_party/held_out_set": lambda deck: deck.case_id.startswith("inc4_"),
}

# The only items a run can witness: operators whose printed result is a number.
# item -> (operator, operator that must be behind its operands, or None).
# Everything else needs an engine trace of executed calls, which does not exist.
WITNESSED = {
    **{f"language/{n}": (n, None) for n in (
        "ENTI", "FLOT", "ABS", "EXP", "LOG", "SIN", "COS", "TAN", "ATG")},
    **{f"operators/{n}": (n, None) for n in (
        "EXTR", "MAXI", "MINI", "SOMM", "NORM", "PSCA", "DIME", "IPOL",
        "MESU")},
    "operators/INTG_EVOL": ("INTG", "EVOL"),
}


def witnessed(key, deck):
    """Labels under which this deck prints a result of the item's operator."""
    if key not in WITNESSED:
        return []
    wanted, source = WITNESSED[key]
    return sorted(label for label, (operator, behind) in deck.witnesses.items()
                  if operator == wanted and (not source or source in behind))


def compared_line(run, label):
    """True when the value the harness reads for `label` is the whole of the
    only line starting with it: standard output, the label and one number."""
    found = [(stream, line) for stream in ("stdout", "stderr")
             for line in run[stream].decode("utf-8", "replace").split("\n")
             if [word.upper() for word in line.split()[:1]] == [label]]
    return (len(found) == 1 and found[0][0] == "stdout"
            and bool(HARNESS.RESULT_RE.fullmatch(found[0][1].rstrip())))


# Items whose behaviour only shows in a deck that is expected to fail.
NEGATIVE_ITEMS = {"control_flow/ERRE", "solvers/RESO_singular_diagnostic"}

# What a diagnostic that stopped a positive deck was about.
CAUSES = {
    "AXIS": ["linear_mechanics/axisymmetric"],
    "TIMO": ["linear_mechanics/TIMO"],
    "COQ4": ["linear_mechanics/COQ4"],
    "ORTHOTROPE": ["materials/ELAS_orthotropic"],
    "RELA": ["solvers/RELA"],
    "MAXI": ["nonlinear/unilateral_contact", "solvers/RESO_unilateral"],
}


class Stale(ValueError):
    """The pinned evidence no longer supports the inventory."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inside(root, rel):
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise Stale(f"missing or outside the repository: {rel}")
    return path


def load_specs(root):
    """Case id -> expectations, from the versioned corpus manifests."""
    specs = {}
    for rel in MANIFESTS:
        if (root / rel).is_file():
            for case in HARNESS.load_manifest(root / rel)[0]:
                specs[case["id"]] = case
    return specs


def verify_case(root, run_dir, repeats, record, specs):
    """(spec, runs, raw output) once every repeat and verdict is re-derived.

    `spec` is None for a deck outside the repository: its expected values are
    not versioned, so only the raw output can be checked, never a verdict.
    """
    case_id, fmt = record["id"], record["format"]
    spec = None
    if not record["input"].startswith("~"):
        spec = specs.get(case_id)
        if spec is None or (
                spec["input"], spec["sha256"], spec["manifest_sha256"],
                spec["format"], bool(spec.get("expect_error")),
                len(spec["quantities"])) != (
                record["input"], record["input_sha256"],
                record["manifest_sha256"], fmt, record["expect_error"],
                record["quantities"]):
            raise Stale(f"{case_id}: corpus manifest differs from the one run")
    runs, output = {}, b""
    for engine in ("blood", "cast3m"):
        recorded = record["runs"].get(engine, [])
        if not isinstance(repeats, int) or repeats < 1 \
                or len(recorded) != repeats:
            raise Stale(f"{case_id}: expected {repeats} {engine} repeats")
        runs[engine] = []
        for number, was in enumerate(recorded, 1):
            streams = {
                stream: inside(
                    root, f"{run_dir}/{case_id}/{engine}-{number}.{stream}"
                ).read_bytes() for stream in ("stdout", "stderr")}
            now = HARNESS.interpret(
                dict(streams, exit_code=was["exit_code"],
                     timed_out=was["timed_out"]), engine == "cast3m", fmt)
            for field in ("values", "errors", "duplicates", "executed",
                          "reason", "end_marker"):
                if HARNESS.strict(now[field]) != was.get(field):
                    raise Stale(f"{case_id}: {engine} repeat {number} records "
                                f"a {field!r} its raw output does not give")
            output += streams["stdout"] + streams["stderr"]
            runs[engine].append(now)
    status = record["status"]
    if spec is None:
        if (status["cast3m_vs_analytical"], status["blood_vs_cast3m"]) != (
                "BLOCKED", "BLOCKED") or any(
                run["executed"] for run in runs["cast3m"]):
            raise Stale(f"{case_id}: Cast3M verdict cannot be re-derived")
        return None, runs, output
    again = {
        "blood_vs_analytical":
            HARNESS.against_analytical(spec, runs["blood"])[0],
        "cast3m_vs_analytical":
            HARNESS.against_analytical(spec, runs["cast3m"])[0],
        "blood_vs_cast3m":
            HARNESS.against_oracle(spec, runs["blood"], runs["cast3m"])[0],
    }
    # The harness counts an absent Blood against the product.
    if again["blood_vs_analytical"] == "BLOCKED":
        again["blood_vs_analytical"] = "FAIL"
    for name, verdict in again.items():
        if status.get(name) != verdict:
            raise Stale(f"{case_id}: {name} is recorded {status.get(name)!r} "
                        f"but the repeats give {verdict!r}")
    return spec, runs, output


def read_deck(root, record):
    source = inside(root, record["input"]).read_bytes()
    if digest(source) != record["input_sha256"]:
        raise Stale(f"{record['id']}: deck differs from the one the run executed")
    return Deck(record["id"], source.decode("utf-8"))


def refused_as_unsupported(runs):
    """Refusing a feature an engine lacks says nothing about the intended check."""
    return any("[NON SUPPORTE]" in error for engine in runs.values()
               for run in engine for error in run["errors"])


def read_case(root, run_dir, repeats, run_id, record, specs):
    """(ledger entry, Deck or None) for one case of a registered run."""
    deck = None
    if not record["input"].startswith("~"):
        deck = read_deck(root, record)
    spec, runs, output = verify_case(root, run_dir, repeats, record, specs)
    errors = runs["blood"][0]["errors"]
    diagnostic = None
    if errors:
        # The temporary directory differs between repeats and runs.
        diagnostic = re.sub(r"/tmp/gib-[^/]+/", "", errors[0])
    if spec is None:
        result = "unverifiable_external"
    elif record["status"]["blood_vs_analytical"] != "PASS":
        result = "blood_fail"
    elif not record["expect_error"]:
        result = "blood_analytical_pass"
    elif refused_as_unsupported(runs):
        result = "refusal_non_probative"
    else:
        result = "expected_refusal"
    entry = {
        "run": run_id,
        "input": record["input"],
        "input_sha256": record["input_sha256"],
        "output_sha256": digest(output),
        "repeats": repeats,
        "result": result,
        "blood_vs_cast3m": record["status"]["blood_vs_cast3m"],
    }
    if diagnostic:
        entry["diagnostic"] = diagnostic
    if deck is None:
        entry["deck_in_repo"] = False
    else:
        # Nothing is claimed from these.
        if deck.unparsed:
            entry["unparsed"] = True
        if deck.ambiguous:
            entry["ambiguous"] = sorted(deck.ambiguous)
    return entry, deck


def read_runs(root):
    ledger, decks, specs = {}, {}, load_specs(root)
    for pin in REGISTERED_RUNS:
        path = inside(root, pin["summary"])
        data = path.read_bytes()
        if digest(data) != pin["sha256"]:
            raise Stale(f"{pin['summary']}: sha256 differs from the pin")
        summary = json.loads(data)
        if (summary.get("schema") != "gibiane-evidence/v1"
                or summary.get("git_commit") != pin["git_commit"]
                or summary.get("git_dirty") is not False):
            raise Stale(f"{pin['summary']}: not a clean run of the pinned commit")
        run_dir = pathlib.PurePosixPath(pin["summary"]).parent
        for record in summary["cases"]:
            case_id = record["id"]
            if case_id in ledger:
                raise Stale(f"duplicate case id across runs: {case_id}")
            ledger[case_id], deck = read_case(
                root, run_dir, summary.get("repeats"), pin["id"], record, specs)
            if deck:
                decks[case_id] = deck
    return ledger, decks


def exposure_of(key, detector, ledger, decks):
    found = {}
    for case_id, deck in sorted(decks.items()):
        if not detector(deck):
            continue
        result = ledger[case_id]["result"]
        if result == "blood_fail":
            result = "in_failed_deck"
        elif (result == "expected_refusal"
              and not key.startswith("negative/") and key not in NEGATIVE_ITEMS):
            result = "in_negative_deck"
        found.setdefault(result, []).append(case_id)
    return {name: found[name] for name in CLASSES if name in found}


def failure_causes(ledger):
    causes = {}
    for case_id, entry in sorted(ledger.items()):
        if entry["result"] != "blood_fail":
            continue
        token = re.search(r"'([A-Z0-9_]+)'", entry.get("diagnostic", ""))
        if not token or token.group(1) not in CAUSES:
            raise Stale(f"{case_id}: add its failure cause to CAUSES: "
                        f"{entry.get('diagnostic')}")
        for key in CAUSES[token.group(1)]:
            causes.setdefault(key, []).append(case_id)
    return causes


def build(data, root=ROOT):
    """The inventory with every derived field recomputed from the pinned runs."""
    data = json.loads(json.dumps(data))
    ledger, decks = read_runs(root)
    specs = load_specs(root)
    forgotten = sorted(set(data.get("case_ledger", {})) - set(ledger))
    if forgotten:
        raise Stale(f"cases already in the ledger have no run: {forgotten}")
    data["evidence_runs"] = [dict(pin) for pin in REGISTERED_RUNS]
    causes = failure_causes(ledger)
    seen = set()
    for domain in data["domains"]:
        for item in domain["items"]:
            key = f"{domain['id']}/{item['name']}"
            if item["status"] == "passed" and key in causes:
                raise Stale(f"{key}: passed, yet a registered run fails on it "
                            f"({causes[key]})")
            detector = DETECTORS.get(key)
            if not detector:
                continue
            seen.add(key)
            exposure = exposure_of(key, detector, ledger, decks)
            item.pop("exposure", None)
            item.pop("witness", None)
            if exposure:
                item["exposure"] = exposure
            # Where a passed status could be earned: not a result in itself.
            witness = [
                case_id for case_id in exposure.get("blood_analytical_pass", [])
                if set(witnessed(key, decks[case_id]))
                & set(specs[case_id]["quantities"])]
            if witness:
                item["witness"] = witness
            if item["status"] == "passed":
                continue
            for field in ("status", "cases", "reason"):
                item.pop(field, None)
            proof = (exposure.get("blood_analytical_pass", [])
                     + exposure.get("expected_refusal", []))
            failed = causes.get(key) or (
                key == "third_party/held_out_set"
                and exposure.get("in_failed_deck"))
            if failed:
                item.update(status="failed", cases=failed, reason=(
                    "gibiane-blood échoue: "
                    + ledger[failed[0]]["diagnostic"]))
            elif proof:
                item.update(status="blocked", cases=proof, reason=NO_ORACLE)
            else:
                item["status"] = "untested"
    missing = sorted(set(DETECTORS) - seen)
    if missing:
        raise Stale(f"detectors without an inventory item: {missing}")
    data["case_ledger"] = dict(sorted(ledger.items()))
    return data


def render(data):
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main(argv):
    path = ROOT / INVENTORY
    text = path.read_text(encoding="utf-8")
    try:
        fresh = render(build(json.loads(text)))
    except Stale as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if "--write" in argv:
        path.write_text(fresh, encoding="utf-8")
    elif fresh != text:
        print(f"ERROR: {INVENTORY} differs from a rebuild; run --write",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
