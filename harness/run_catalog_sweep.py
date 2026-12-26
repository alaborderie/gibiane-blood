#!/usr/bin/env python3
"""Black-box sweep of an external .dgibi catalogue through gibiane-blood.

Every deck is read once. Those bytes are hashed, then bound read-only into a
network-less bwrap sandbox from a private temporary copy, next to a disposable
working directory: what is hashed is what the engine reads. The binary and
divers/ are copied and hashed the same way, once for the whole sweep. The
copies are removed at the end. The outputs (summary.json, report.md) hold only
file names, statuses, counts and error classes rebuilt from the engine's own
message templates (src/*.blood) and public Gibiane words: no deck source, no
user text, no crash output.

Three registers are kept apart for every deck:
  execution   EXECUTED_NO_ERROR, ERROR, TIMEOUT or CRASH, from this run;
  assertions  whether the deck has its own ERRE test and reached its end
              without firing it (a self-check, never a Cast3M validation);
  oracle      always BLOCKED: no Cast3M is run here.

Exit 0: the sweep completed (failing decks are measurements). 2: the sandbox,
the binary or the catalogue is unusable.
"""
import argparse
import collections
import concurrent.futures
import contextlib
import datetime
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import secrets
import signal
import stat
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "inventory"))
from deck import OPERATORS  # noqa: E402

CATALOG = (str(pathlib.Path.home()) + "/.local/share/gibiane-benchmark/"
           "cast3m-2026-macos-arm64-dd882fe9")
# Sub-directory of the catalogue -> default timeout in seconds.
SUITES = {"verification_Cast3M": 30.0, "dgibi": 10.0}
RUNNER_SHA256 = hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()
STATUSES = ("EXECUTED_NO_ERROR", "ERROR", "TIMEOUT", "CRASH")
# All that VENV may see: the variable naming divers/, which is mounted as the
# data directory. The environment of the host never reaches the engine.
ENVIRONMENT = {"CASTEM_DIVERS": "."}
ORACLE = {"status": "BLOCKED", "reason": "NO_ORACLE_MACOS_ARM64"}
USER_ERROR = "ERREUR UTILISATEUR"
OUTPUT_LIMIT = 256 * 1024 * 1024  # largest file a deck may write
# fault.Fault.render: "***** ERREUR [LABEL] PLACE : message", PLACE being the
# deck path (a fatal error) or "ligne" (OPTI ERRE IGNORE), with ":N" if known.
DIAGNOSTIC = r"^\*{5} ERREUR \[([^\]]*)\] (?:ligne|/deck/%s)(?::\d+)? : (.*)$"
# What the engine says on stderr of a run it goes on with: a warning about a
# result, or a note about something it ignored. A drawing note is one of the
# notes: TRAC or DESS made no picture, or not the one asked for.
WARNING = re.compile(rb"\*\*\* AVERTISSEMENT : ")
NOTE = re.compile(rb"note : ")
DRAWING_NOTE = re.compile(rb"note : (?:TRAC, |\w+ ignore, pas de sortie graphique )")
MESSAGES = {"warnings": WARNING, "notes": NOTE, "drawing_notes": DRAWING_NOTE}
LABELS = frozenset(re.findall(
    r'\.\w+ => "([^"]+)"', (ROOT / "src" / "fault.blood").read_text("utf-8")))
UNRECOGNIZED = "diagnostic non reconnu"
QUOTED = re.compile(r"(?<!\w)'(.*?)'(?!\w)")
NUMBER = re.compile(r"[-+]?\d+(?:\.\d*)?(?:[EeDd][-+]?\d+)?")
# Machine.unassigned appends the deck's own names to a message.
UNASSIGNED = " (nom(s) sans objet affecte, lu(s) comme MOT : "
UNASSIGNED_CLASS = " (nom sans objet affecte)"
# Public Cast3M keywords that are neither an operator of Blood nor a notice.
KEYWORDS = frozenset("""
    ADVECTION ANISOTROPE ASSI ATTRIBUT AXIS BAEX BASSE BBAR BETON_DYNAR_LMT
    BETON_THM BILIN_EFFX BLACKBURN BLACKBURN_2 CAM_CLAY CHAM CHANGEMENT_PHASE CHML
    CHPO CINEMATIQUE CISAIL_NL COMP COMPRIS CONDUCTION CONS CONT CONTACT CONVECTION
    COQ2 COQ3 COQ6 COQ8 COULEUR CSV DEBU DEFO DENS DIFFUSION DIM3 DIME DINI DFIN DIRE
    DKT DP_SOL DRAGON DRUCKER_PRAGER DRUCKER_PRAGER_2 DST ECHO ELASTIQUE ELEM
    ENDOMMAGEABLE ENDOMMAGEMENT ENDO_PLAS EPTR ERRE EULER EXCE EXCEN FISSURE FLUAGE
    FOUR FTRA FUSION GLOBAL GRAVITE GURSON GURSON2 ICQ4 ICQ8 ICT3 ICT6 IMPI IMPR INCO
    INFERIEURE INFILL_UNI ISOTROPE ISOV J2 JOI1 LANG LEMAITRE LIA4 LIGNE LINE LIQUIDE
    MAGNETODYNAMIQUE MECANIQUE MELANGE METALLURGIE MILI MODAL MODE NAS NOEUD
    NON_LINEAIRE NON_LOCAL NORTON OMBR OMEG ORTHOTROPE OTTOVARI OUGLOVA PARFAIT PETI
    PLAN PLASTIQUE POI1 POINT POLI POLY POLYNOMIAL POREUX POTR POWDERCAP_FEFP
    POWDER_FEFP PRESTON PSURY PY13 PYR5 Q4RI Q8RI QUAD QUAF QUAS RAC2 RAC3 RAP3
    RAYONNEMENT REGLER REST SAUV SAVI SECTION SORT SOURCE SPHE SPLINE STEINBERG SVG
    TALP THERMIQUE TIMO TINF TINI TRAC TRANS TRI3 TRID TUFI TUYA TUYAU UNID VISCOPLASTIQUE
    VISCO_EXTERNE VISQUEUX VTK ZERILLI >EG <EG NU DY NATURE
""".split())
# Every word a diagnostic may show; the notice names are added by main().
WORDS = set(OPERATORS) | KEYWORDS


def add_notice_words(catalog):
    """The public operator names of the catalogue: file names only."""
    WORDS.update(p.stem.upper() for p in (catalog / "notice").glob("*.notice"))


def blood_strings(source):
    """Every string literal of a Blood source, as its parts between holes."""
    found, i, n = [], 0, len(source)

    def literal(i):
        parts = [""]
        while i < n and source[i] != '"':
            c = source[i]
            if c == "\\" and i + 1 < n:
                parts[-1] += {"n": "\n", "t": "\t"}.get(source[i + 1], source[i + 1])
                i += 2
            elif c == "$" and source[i + 1:i + 2] == "{":
                i = code(i + 2, "}")
                parts.append("")
            elif c == "$" and (name := re.match(r"[A-Za-z_]\w*", source[i + 1:i + 80])):
                i += 1 + name.end()
                parts.append("")
            else:
                parts[-1] += c
                i += 1
        found.append(parts)
        return i + 1

    def code(i, closing):
        depth = 0
        while i < n:
            c = source[i]
            if c == '"':
                i = literal(i + 1)
                continue
            if source.startswith("//", i):
                end = source.find("\n", i)
                i = n if end < 0 else end
                continue
            if c == closing and depth == 0:
                return i + 1
            depth += (c == "{") - (c == "}")
            i += 1
        return n

    code(0, None)
    return found


def load_templates():
    constants, templates = set(), {}
    for path in sorted((ROOT / "src").glob("*.blood")):
        for parts in blood_strings(path.read_text("utf-8")):
            parts = [p.rstrip("\n") for p in parts]
            if len(parts) == 1:
                constants.add(parts[0])
            text = "".join(parts)
            # A template of holes only would recognise any text.
            if re.search(r"[A-Za-z]{2}| : ", text):
                pattern = "(.*?)".join(map(re.escape, parts))
                templates[pattern] = (len(text), re.compile(pattern), parts)
    ordered = sorted(templates.values(), key=lambda t: (-t[0], t[1].pattern))
    return frozenset(constants), ordered


CONSTANTS, TEMPLATES = load_templates()


def fill(value, before, unknown, depth):
    """What may be published of the text found in a template's hole."""
    if not value:
        return ""
    # What this function returns is returned as it is: a class redacted once
    # does not change when it is redacted again, which compare_sweeps.py checks.
    if value == "N" or (len(value) == 5 and value[4] == "…"
                        and any(len(w) > 8 and w[:4] == value[:4] for w in WORDS)):
        return value
    if NUMBER.fullmatch(value):
        # The lexer's own "octet N" names a byte, not the deck's data.
        return value if (before.endswith("octet ")
                         and re.fullmatch(r"\d{1,3}", value)) else "N"
    upper = value.upper()
    # Gibiane names operators by their first four characters.
    if unknown:
        if re.fullmatch(r"[^\w\s]{1,3}", value):
            return value
        known = any(w[:4] == upper[:4] for w in WORDS)
        return upper[:4] if known else "…"
    if value in CONSTANTS or re.fullmatch(r"[^\w\s]{1,3}", value):
        return value
    if upper.rstrip() in WORDS:
        return upper if len(upper) <= 8 else upper[:4] + "…"
    # Type names, "MOT, FLOTTANT", or "OPE : literal of the engine".
    if all(part in CONSTANTS for part in value.split(", ")):
        return value
    if depth < 2:
        inner = rebuild(value, depth + 1, 8)
        if inner is not None:
            return inner
    # "MOT some text": a type name the engine knows, then the deck's value.
    head, space, _ = value.partition(" ")
    return f"{head} …" if space and head in CONSTANTS else "…"


def reason(text):
    """A reason the engine writes itself, possibly quoting a name, or None."""
    if text in CONSTANTS or text.removesuffix(" attendu") in CONSTANTS:
        return text
    head, quote, _ = text.partition(" : '")
    return f"{head} : '…'" if quote and head in CONSTANTS else None


def rebuild(message, depth=0, weight=2):
    """The message made again from the best engine template, or None."""
    op, colon, why = message.partition(" : ")
    if colon and op in WORDS and reason(why) is not None:
        return f"{op} : {reason(why)}"
    for size, pattern, parts in TEMPLATES:
        if size < weight:
            break
        m = pattern.fullmatch(message)
        if m:
            unknown = "".join(parts).startswith("'' n'est ni un operateur")
            out = parts[0]
            for before, value, after in zip(parts, m.groups(), parts[1:]):
                out += fill(value, before, unknown, depth) + after
            return out
    return None


def redact(label, message):
    """An error class that carries no text of the deck beyond Gibiane words."""
    if label == USER_ERROR:
        return "ERRE declenche par le jeu"
    if message.endswith(UNASSIGNED_CLASS):
        message = message.removesuffix(UNASSIGNED_CLASS) + UNASSIGNED
    message, unassigned, _ = message.partition(UNASSIGNED)
    out = rebuild(message.strip())
    if out is None:
        return UNRECOGNIZED
    out = out[:160]
    return out + UNASSIGNED_CLASS if unassigned else out


# A comment, a string, punctuation or a word, as src/lexer.blood splits them.
LEXEME = re.compile(r"(?P<newline>\n)|(?P<blank>[\s,:]+)|'(?P<string>(?:[^'\n]|'')*)'?"
                    r"|(?P<punct>[;()=.])|(?P<word>[^\s,:';()=.]+)")


def statements(source):
    """Each statement as (kind, upper-cased text) tokens; comments dropped."""
    tokens, position, fresh = [], 0, True
    while position < len(source):
        column_one = position == 0 or source[position - 1] == "\n"
        if source[position] == "*" and (column_one or (fresh and not tokens)):
            end = source.find("\n", position)
            position = len(source) if end < 0 else end
            continue
        m = LEXEME.match(source, position)
        kind, position = m.lastgroup, m.end()
        if kind in ("newline", "blank"):
            fresh = fresh or kind == "newline"
            continue
        fresh = False
        if m.group(kind) == ";" and kind == "punct":
            yield tokens
            tokens = []
        else:
            tokens.append((kind, m.group(kind).upper()))


def operands(tokens):
    """The top-level items of an instruction, or of the right of its `=`."""
    if ("punct", "=") in tokens:
        tokens = tokens[tokens.index(("punct", "=")) + 1:]
    items, depth, index = [], 0, False
    for kind, text in tokens:
        if kind == "punct" and text == "(":
            if depth == 0 and not index:
                items.append(("group", text))
            depth += 1
            index = False
        elif kind == "punct" and text == ")":
            depth -= 1
        elif depth == 0:
            if kind == "punct" and text == ".":
                index = True
            elif index:
                index = False
            else:
                items.append((kind, text))
    return items


def groups(tokens):
    """The inside of every parenthesised sub-expression, nested ones included."""
    opened = []
    for i, token in enumerate(tokens):
        if token == ("punct", "("):
            opened.append(i)
        elif token == ("punct", ")") and opened:
            yield tokens[opened.pop() + 1:i]


def calls_erre(items, variables):
    """Whether ERRE is the first item, or follows a leading operand."""
    calls = [(k in ("word", "string") and t[:4] == "ERRE"
              and not (k == "word" and t in variables)) for k, t in items[:2]]
    if not calls:
        return False
    kind, first = items[0]
    operand = kind == "group" or (kind == "word" and (
        first in variables or NUMBER.fullmatch(first) is not None))
    return calls[0] or (operand and any(calls[1:]))


def scan_deck(source):
    """Static facts about a deck: does it test itself, does it say FIN.

    Nothing after the FIN that ends the script is read, as in the engine; a
    FIN inside a block only stops the run there.

    `ERRE` counts only where it is called: first item of an instruction, or
    after a leading operand, the same inside any parentheses. As an argument
    (`MESS 'ERRE'`, `OPTI ERRE`) or alone in parentheses (`('ERRE')`) it is a
    word.
    """
    has_test = has_fin = False
    depth = 0  # open SI, DEBPROC and REPETER blocks
    variables = set()
    for tokens in statements(source):
        if ("punct", "=") in tokens:
            # `NAME*TYPE = ...` assigns NAME.
            variables.update(t.partition("*")[0] for k, t in tokens[:tokens.index(("punct", "="))]
                             if k == "word")
        items = operands(tokens)
        if not items:
            continue
        if ("punct", "=") not in tokens:
            word = items[0][1]
            if word == "FIN" and len(items) == 1:
                has_fin = True
                if depth == 0:
                    break
            elif word == "SI" or word[:4] in ("DEBP", "REPE"):
                depth += 1
            elif word == "FIN" or word[:4] in ("FINS", "FINP"):
                depth = max(depth - 1, 0)
        has_test = has_test or calls_erre(items, variables) or any(
            len(inner) > 1 and calls_erre(inner, variables)
            for inner in map(operands, groups(tokens)))
    return has_test, has_fin


def mem_available_kib():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return None


class Sandbox:
    def __init__(self, blood, data_dir, memory_mib):
        self.blood = str(pathlib.Path(blood).resolve())
        self.data_dir = None if data_dir is None else str(data_dir.resolve())
        self.memory = memory_mib * 1024 * 1024
        self.bwrap = shutil.which("bwrap")
        self.prlimit = shutil.which("prlimit")
        if not self.bwrap or not self.prlimit:
            raise RuntimeError("bwrap and prlimit are required")
        if not os.access(self.blood, os.X_OK):
            raise RuntimeError(f"not an executable: {self.blood}")

    def command(self, work, data, deck, args):
        cmd = [self.prlimit, f"--as={self.memory}", f"--fsize={OUTPUT_LIMIT}",
               "--core=0", "--",
               self.bwrap, "--unshare-net", "--unshare-pid", "--unshare-ipc",
               "--die-with-parent", "--new-session", "--clearenv",
               "--setenv", "LANG", "C.UTF-8",
               "--ro-bind", "/usr", "/usr",
               "--symlink", "usr/lib", "/lib",
               "--symlink", "usr/lib64", "/lib64",
               "--symlink", "usr/bin", "/bin",
               "--proc", "/proc", "--dev", "/dev",
               "--ro-bind", self.blood, "/blood",
               "--ro-bind", self.data_dir or str(data), "/data",
               "--bind", str(work), "/work", "--chdir", "/work"]
        if deck is not None:
            cmd += ["--ro-bind", str(deck), f"/deck/{deck.name}"]
        return cmd + ["--remount-ro", "/", "--", "/blood"] + args

    def run(self, name, source, timeout):
        """Runs the bytes `source` as the deck `name`; no name: --version.

        (returncode or None on timeout, first diagnostic, whether any
        diagnostic is an ERRE, lines of each of MESSAGES, stderr head, seconds)."""
        with tempfile.TemporaryDirectory(prefix="catalog-sweep-") as tmp:
            tmp = pathlib.Path(tmp)
            work, data = tmp / "work", tmp / "data"
            (work / "out").mkdir(parents=True)
            data.mkdir()
            deck = None
            if name is not None:
                deck = tmp / "deck" / name
                deck.parent.mkdir()
                deck.write_bytes(source)
            args = ["--version"] if deck is None else [
                "--data-dir", "/data", "--out-dir", "/work/out",
                *(word for name, value in ENVIRONMENT.items()
                  for word in ("--env", f"{name}={value}")),
                f"/deck/{deck.name}"]
            out_path, err_path = tmp / "stdout", tmp / "stderr"
            start = time.monotonic()
            with open(out_path, "wb") as out, open(err_path, "wb") as err:
                child = subprocess.Popen(
                    self.command(work, data, deck, args), stdin=subprocess.DEVNULL,
                    stdout=out, stderr=err, start_new_session=True)
                try:
                    code = child.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    code = None
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
            seconds = time.monotonic() - start
            with open(err_path, "rb") as f:
                stderr = f.read(4096).decode("utf-8", "replace")
            diagnostic, erre, messages = None, False, dict.fromkeys(MESSAGES, 0)
            if deck is not None:
                pattern = re.compile(DIAGNOSTIC % re.escape(deck.name))
                for path in (out_path, err_path):
                    with open(path, "rb") as f:
                        for raw in f:
                            # stderr is the engine's; the deck writes on stdout.
                            if path == err_path:
                                for kind, start in MESSAGES.items():
                                    messages[kind] += start.match(raw) is not None
                            if not raw.startswith(b"***** ERREUR"):
                                continue
                            m = pattern.match(raw.decode("utf-8", "replace").rstrip())
                            if m:
                                label = m[1] if m[1] in LABELS else "INCONNU"
                                diagnostic = diagnostic or (label, m[2])
                                erre = erre or label == USER_ERROR
            return code, diagnostic, erre, messages, stderr, seconds


def classify(code, diagnostic):
    """(status, error label, redacted error class) of one run."""
    label = message = None
    if diagnostic:
        label, message = diagnostic[0], redact(*diagnostic)
    if code is None:
        return "TIMEOUT", label, message
    if code < 0 or code >= 100:
        # bwrap reports a child killed by signal N as exit 128 + N.
        number = -code if code < 0 else code - 128
        try:
            name = signal.Signals(number).name
        except ValueError:
            name = f"exit {code}"
        return "CRASH", "CRASH", name
    if code == 0 and not diagnostic:
        return "EXECUTED_NO_ERROR", None, None
    if not diagnostic:
        label, message = "SANS DIAGNOSTIC", f"exit {code}"
    return "ERROR", label, message


def run_deck(sandbox, suite, root, deck, timeout):
    data = deck.read_bytes()
    try:
        source = data.decode("utf-8")
    except UnicodeDecodeError:
        source = data.decode("cp1252", "replace")
    has_test, has_fin = scan_deck(source)
    code, diagnostic, erre, messages, stderr, seconds = sandbox.run(
        deck.name, data, timeout)
    if stderr.startswith("bwrap:"):
        raise RuntimeError(f"sandbox failure on {deck.name}: {stderr.strip()}")
    status, label, message = classify(code, diagnostic)
    return {
        "suite": suite,
        "deck": deck.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "execution": {"status": status, "exit_code": code, "label": label,
                      "error": message, **messages,
                      "seconds": round(seconds, 3)},
        "assertions": {
            "has_internal_test": has_test,
            "has_fin": has_fin,
            "erre_fired": erre,
            "test_present_reached_end": (
                has_test and has_fin and status == "EXECUTED_NO_ERROR"),
        },
        "oracle": dict(ORACLE),
    }


def aggregate(records, top=30):
    status = collections.Counter(r["execution"]["status"] for r in records)
    blockers = collections.Counter()
    operators = collections.Counter()
    labels = collections.Counter()
    for r in records:
        e = r["execution"]
        if e["status"] == "ERROR":
            blockers[(e["label"], e["error"])] += 1
            labels[e["label"]] += 1
            if e["label"] == "OPERATEUR INCONNU":
                m = QUOTED.search(e["error"])
                if m:
                    operators[m.group(1)] += 1
    flags = [r["assertions"] for r in records]

    def ranked(counter):
        return sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[:top]

    return {
        "decks": len(records),
        "execution": {s: status[s] for s in STATUSES},
        "assertions": {
            "has_internal_test": sum(f["has_internal_test"] for f in flags),
            "no_internal_test": sum(not f["has_internal_test"] for f in flags),
            "erre_fired": sum(f["erre_fired"] for f in flags),
            "test_present_reached_end": sum(
                f["test_present_reached_end"] for f in flags),
        },
        "oracle": {"BLOCKED": len(records)},
        "error_labels": dict(ranked(labels)),
        "top_blockers": [{"label": k[0], "error": k[1], "decks": n}
                         for k, n in ranked(blockers)],
        "top_unknown_operators": [{"operator": k, "decks": n}
                                  for k, n in ranked(operators)],
        "executed_no_error": [r["deck"] for r in records
                              if r["execution"]["status"] == "EXECUTED_NO_ERROR"],
        "crashes": [{"deck": r["deck"], "exit_code": r["execution"]["exit_code"],
                     "error": r["execution"]["error"]} for r in records
                    if r["execution"]["status"] == "CRASH"],
        "timeouts": [r["deck"] for r in records
                     if r["execution"]["status"] == "TIMEOUT"],
    }


def report(summary):
    cell = lambda s: str(s).replace("|", "\\|")
    run = summary["run"]
    lines = [
        "# Catalogue sweep", "",
        f"- Binary SHA-256: `{run['blood_sha256']}`; commit `{run['commit']}`",
        f"- Started {run['started_at']}; wall {run['wall_seconds']} s; "
        f"{run['workers']} workers; {run['memory_mib']} MiB address space per deck",
        f"- Mounts: {run['mounts']}",
        f"- Deck hashes matching the catalogue's SHA256SUMS: "
        f"{run['hashes_verified']}",
        "- Oracle: **BLOCKED** (`NO_ORACLE_MACOS_ARM64`), no Cast3M execution. "
        "`EXECUTED_NO_ERROR` and the self-assertion register are not "
        "compatibility evidence.", ""]
    for name, s in summary["suites"].items():
        a = s["assertions"]
        lines += [f"## {name} ({s['decks']} decks, timeout "
                  f"{run['timeouts'][name]:g} s)", "",
                  "### Execution", "", "| Status | Decks |", "|---|---:|"]
        lines += [f"| {k} | {v} |" for k, v in s["execution"].items()]
        lines += ["", "### Self-assertions (not a Cast3M validation)", "",
                  "| Measure | Decks |", "|---|---:|"]
        lines += [f"| {k} | {v} |" for k, v in a.items()]
        lines += ["", "### Oracle", "", "| Status | Decks |", "|---|---:|",
                  f"| BLOCKED | {s['oracle']['BLOCKED']} |", "",
                  "### Top first blockers", "",
                  "| # | Decks | Class | Message |", "|---:|---:|---|---|"]
        lines += [f"| {i} | {b['decks']} | {b['label']} | {cell(b['error'])} |"
                  for i, b in enumerate(s["top_blockers"], 1)]
        lines += ["", "### CRASH", ""]
        lines += [f"- `{c['deck']}`: exit {c['exit_code']}, {c['error']}"
                  for c in s["crashes"]] or ["None."]
        for title, key in (("TIMEOUT", "timeouts"),
                           ("EXECUTED_NO_ERROR", "executed_no_error")):
            lines += ["", f"### {title}", ""]
            lines += [f"- `{d}`" for d in s[key]] or ["None."]
        lines.append("")
    return "\n".join(lines)


def catalogue_hashes(root):
    """path -> sha256 from the catalogue's SHA256SUMS, if it has one."""
    hashes = {}
    try:
        with open(root / "SHA256SUMS", encoding="utf-8", errors="replace") as f:
            for line in f:
                digest, _, name = line.rstrip("\n").partition(" ")
                name = name.lstrip(" *")
                hashes[name[2:] if name.startswith("./") else name] = digest
    except FileNotFoundError:
        pass
    return hashes


OUTPUTS = ("summary.json", "report.md")


def check_targets(out_fd):
    """Refuses an existing output that is not a plain file."""
    for name in OUTPUTS:
        try:
            mode = os.stat(name, dir_fd=out_fd, follow_symlinks=False).st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(mode):
            raise RuntimeError(f"refusing to replace {name}: not a regular file")


def open_out_dir(path):
    """A descriptor of the output directory, reached through no symbolic link.

    Each component is made and opened from its parent's descriptor, so a link
    anywhere in the path is refused and cannot be swapped in afterwards.
    """
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(path.anchor or ".", flags)
    try:
        for part in path.parts[1 if path.anchor else 0:]:
            with contextlib.suppress(FileExistsError):
                os.mkdir(part, dir_fd=fd)
            try:
                child = os.open(part, flags, dir_fd=fd)
            except NotADirectoryError:
                raise RuntimeError(f"refusing --out-dir {path}: {part} is a "
                                   "symbolic link or not a directory") from None
            os.close(fd)
            fd = child
        check_targets(fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


def publish(out_fd, name, text):
    """Writes a new file next to `name`, then renames it over `name`."""
    tmp = f".{name}.{secrets.token_hex(8)}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o644, dir_fd=out_fd)
    try:
        with open(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, name, src_dir_fd=out_fd, dst_dir_fd=out_fd)
    except BaseException:
        os.unlink(tmp, dir_fd=out_fd)
        raise


def file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def private_copies(directory, blood, divers):
    """The binary and divers/ that the whole sweep will use."""
    binary = directory / "blood"
    shutil.copy(blood, binary)
    if divers is None:
        return binary, None
    return binary, pathlib.Path(shutil.copytree(divers, directory / "divers", symlinks=True))


def tree_sha256(root):
    """Names and contents of a data directory; None is the empty one."""
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")) if root else []:
        kind = (f"link {os.readlink(path)}" if path.is_symlink()
                else file_sha256(path) if path.is_file() else "other")
        digest.update(f"{path.relative_to(root).as_posix()}\0{kind}\0".encode(
            "utf-8", "surrogateescape"))
    return digest.hexdigest()


def vocabulary_sha256():
    """All that decides how a diagnostic is redacted into an error class."""
    return hashlib.sha256(json.dumps([
        sorted(WORDS), sorted(LABELS), sorted(CONSTANTS),
        [pattern.pattern for _, pattern, _ in TEMPLATES]]).encode()).hexdigest()


def git_head():
    r = subprocess.run(["git", "-C", str(pathlib.Path(__file__).parent),
                        "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() or None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog-dir", type=pathlib.Path, default=pathlib.Path(CATALOG))
    ap.add_argument("--blood-bin", type=pathlib.Path, required=True)
    ap.add_argument("--out-dir", type=pathlib.Path, required=True)
    ap.add_argument("--timeout", type=float, help="seconds, for every suite "
                    "(default: 30 for verification_Cast3M, 10 for dgibi)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--memory-mib", type=int, default=2048)
    ap.add_argument("--suite", action="append", choices=list(SUITES))
    ap.add_argument("--no-divers", action="store_true",
                    help="give an empty --data-dir instead of divers/ read-only")
    args = ap.parse_args(argv)
    if args.workers < 1 or args.memory_mib < 1 or (
            args.timeout is not None and not args.timeout > 0):
        ap.error("--workers, --memory-mib and --timeout must be positive")
    root = args.catalog_dir.resolve()
    suites = args.suite or list(SUITES)
    decks = {s: sorted((root / s).rglob("*.dgibi")) for s in suites}
    empty = [s for s, found in decks.items() if not found]
    if empty:
        print(f"no .dgibi in {root} for: {', '.join(empty)}", file=sys.stderr)
        return 2
    out = args.out_dir.resolve()
    if out.is_relative_to(root):
        ap.error("--out-dir must be outside the catalogue")
    divers = None if args.no_divers or not (root / "divers").is_dir() else root / "divers"
    with tempfile.TemporaryDirectory(prefix="catalog-sweep-inputs-") as private:
        return run_sweep(args, root, suites, decks, divers, pathlib.Path(private))


def run_sweep(args, root, suites, decks, divers, private):
    try:
        blood, data = private_copies(private, args.blood_bin, divers)
        sandbox = Sandbox(blood, data, args.memory_mib)
        code, _, _, _, stderr, _ = sandbox.run(None, None, 30)
        if code != 0:
            raise RuntimeError(f"--version fails in the sandbox ({code}): {stderr.strip()}")
        blood_sha256, data_sha256 = file_sha256(blood), tree_sha256(data)
        out_fd = open_out_dir(args.out_dir)
    except (RuntimeError, OSError, shutil.Error) as e:
        print(e, file=sys.stderr)
        return 2
    add_notice_words(root)
    timeouts = {s: args.timeout or SUITES[s] for s in suites}
    started = datetime.datetime.now(datetime.timezone.utc)
    start = time.monotonic()
    load = [round(os.getloadavg()[0], 2)]
    records, lowest = [], mem_available_kib()
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        futures = [pool.submit(run_deck, sandbox, s, root / s, d, timeouts[s])
                   for s in suites for d in decks[s]]
        try:
            for i, future in enumerate(concurrent.futures.as_completed(futures), 1):
                records.append(future.result())
                now = mem_available_kib()
                if now is not None:
                    lowest = min(lowest or now, now)
                if i % 100 == 0 or i == len(futures):
                    print(f"{i}/{len(futures)} decks, MemAvailable {now} KiB",
                          file=sys.stderr, flush=True)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    load.append(round(os.getloadavg()[0], 2))
    records.sort(key=lambda r: (suites.index(r["suite"]), r["deck"]))
    hashes = catalogue_hashes(root)
    verified = sum(hashes.get(f"{r['suite']}/{r['deck']}") == r["sha256"]
                   for r in records)
    summary = {
        "schema": "gibiane-catalog-sweep/v1",
        "run": {
            "started_at": started.isoformat(timespec="seconds"),
            "wall_seconds": round(time.monotonic() - start, 1),
            "commit": git_head(),
            "catalog": root.name,
            "blood_sha256": blood_sha256,
            "runner_sha256": RUNNER_SHA256,
            "vocabulary_sha256": vocabulary_sha256(),
            "data_sha256": data_sha256,
            # The digests are those of the bytes the engine was given.
            "private_copies": True,
            "platform": platform.platform(),
            "workers": args.workers,
            "memory_mib": args.memory_mib,
            "timeouts": timeouts,
            "environment": dict(ENVIRONMENT),
            "load_average": load,
            "min_mem_available_kib": lowest,
            "hashes_verified": f"{verified}/{len(records)}",
            "mounts": "bwrap --unshare-net; read-only /usr, binary (/blood), one "
                      "deck (/deck/NAME) and /data ("
                      + ("the catalogue's divers/" if divers else "empty")
                      + "); writable disposable /work, --out-dir /work/out",
        },
        "oracle": dict(ORACLE),
        "suites": {s: aggregate([r for r in records if r["suite"] == s])
                   for s in suites},
        "decks": records,
    }
    try:
        check_targets(out_fd)
        publish(out_fd, "summary.json",
                json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
        publish(out_fd, "report.md", report(summary))
    except (RuntimeError, OSError) as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        os.close(out_fd)
    for s, agg in summary["suites"].items():
        print(s, agg["execution"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
