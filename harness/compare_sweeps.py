#!/usr/bin/env python3
"""Compares two or more runs of run_catalog_sweep.py over one corpus.

    compare_sweeps.py BEFORE/summary.json AFTER/summary.json ... --out-dir DIR

The runs are given in order. An entry is one path of one suite: two paths with
the same content are two entries, and are also counted as one content. Nothing
is run here: the summaries are read, checked against each other and counted.

comparison.json and comparison.md hold counts, digests and error classes, no
deck name and no path. A class is shown as the sweep's own redaction gives it
back: whatever that does not recognize is hidden, and classes that differ only
there are numbered. --details-dir also writes the names, and is refused inside
a git work tree.

Each comparison has a verdict:
  RELIABLE      same entries, same contents, same conditions, all recorded;
  RESERVED      nothing contradicts that, but something was not recorded, or
                a result depends on the time limit;
  NOT_RELIABLE  entries, contents, conditions or records differ or are damaged.

Exit 0: every comparison is RELIABLE. 1: one is NOT_RELIABLE. 3: one is
RESERVED. 2: a summary or an output directory cannot be used.
"""
import argparse
import collections
import datetime
import hashlib
import json
import math
import os
import pathlib
import re
import sys
import typing

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import run_catalog_sweep as sweep  # noqa: E402

SCHEMA = "gibiane-catalog-sweep/v1"  # what is read
# What is written, whatever the age of the sweeps. Change it when a key changes
# its type or its meaning: harness/README.md says what each version changed.
COMPARISON_SCHEMA = "gibiane-sweep-comparison/v2"
CORPUS_ENTRIES = 1545
FINISHED = "EXECUTED_NO_ERROR"
SHA256 = re.compile(r"[0-9a-f]{64}")
# A difference makes the runs incomparable; absent means unknown, never equal.
CONDITIONS = ("catalog", "platform", "workers", "memory_mib", "timeouts",
              "environment", "mounts")
FINGERPRINTS = ("runner_sha256", "vocabulary_sha256", "data_sha256")
USER_CLASS = sweep.redact(sweep.USER_ERROR, "")
# The options an operator has: it grows with the engine, the blocker is the same.
OPTIONS = re.compile(r" \(disponibles : [^()]*\)")
VERDICTS = ("RELIABLE", "RESERVED", "NOT_RELIABLE")
EXITS = {"RELIABLE": 0, "RESERVED": 3, "NOT_RELIABLE": 1}


class Unusable(Exception):
    """A summary that cannot be read as a sweep. The text quotes no input."""


class Outcome(typing.NamedTuple):
    """FINISHED, or the first blocker of an entry."""
    status: str
    label: str | None = None
    error: str | None = None


def outcome(record):
    e = record["execution"]
    return Outcome(e["status"], e["label"], e["error"] and OPTIONS.sub("", e["error"]))


def order(steps):
    """Sorts outcomes, whose label and error may be None."""
    return [[part or "" for part in step] for step in steps]


class Publisher:
    """Turns outcomes into what the aggregates may show."""

    def __init__(self, outcomes):
        self.shown = {}
        hidden = collections.defaultdict(list)
        for o in sorted(set(outcomes), key=lambda o: order([o])):
            text = o.error
            if o.status == "CRASH" or o.label == "SANS DIAGNOSTIC" or text is None:
                pass  # check_record made these from the exit code alone
            elif sweep.redact(o.label, text) != text:
                hidden[o.status, o.label, sweep.redact(o.label, text)].append(o)
                continue
            self.shown[o] = o._asdict()
        for (status, label, text), found in hidden.items():
            for i, o in enumerate(found, 1):
                self.shown[o] = {"status": status, "label": label,
                                 "error": f"{text} [hidden part {i}]"}
        self.hidden = sum(map(len, hidden.values()))

    def __call__(self, o):
        return self.shown[o]


def unclear(before, after):
    """Whether two blockers may be one message, which the redaction hid.

    A message the runner's templates do not know shows its operator at most
    (`CHAN : …`). It may be a rewording of the other one.
    """
    if (before.status, after.status) != ("ERROR", "ERROR") or before.label != after.label:
        return False
    if sweep.UNRECOGNIZED in (before.error, after.error):
        return True
    a, b = before.error.partition(" : "), after.error.partition(" : ")
    return a[0] == b[0] and "…" in (a[2], b[2])


def rc0_diagnostic(record):
    e = record["execution"]
    return e["status"] == "ERROR" and e["exit_code"] == 0


# What an entry may be told on the way, and how it reads. The last one is the
# union: an entry with both counts once.
MESSAGES = {"warnings": "a warning", "notes": "a note",
            "drawing_notes": "a note about a drawing",
            "warnings_or_notes": "a warning or a note"}


def messages(record):
    """Lines of each of MESSAGES; None when the sweep did not record them."""
    e = record["execution"]
    found = {k: e.get(k) for k in ("warnings", "notes", "drawing_notes")}
    both = found["warnings"], found["notes"]
    return {**found, "warnings_or_notes": None if None in both else sum(both)}


def number(value, least=0):
    return type(value) in (int, float) and math.isfinite(value) and value >= least


def text(value):
    return isinstance(value, str) and value != "" and bool(value.encode("utf-8"))


def digest(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def count(value, least=0):
    return type(value) is int and value >= least


def moment(value):
    return isinstance(value, str) and datetime.datetime.fromisoformat(value) is not None


# What run_catalog_sweep.py writes of a run, when it writes it.
RUN_FIELDS = {
    "started_at": moment,
    "commit": lambda v: v is None or (
        isinstance(v, str) and re.fullmatch(r"[0-9a-f]{40}", v) is not None),
    "catalog": text, "platform": text, "mounts": text,
    "blood_sha256": digest, **{k: digest for k in FINGERPRINTS},
    "private_copies": lambda v: v is True,
    "workers": lambda v: count(v, 1), "memory_mib": lambda v: count(v, 1),
    "timeouts": lambda v: isinstance(v, dict) and v and all(
        k in sweep.SUITES and number(t) and t > 0 for k, t in v.items()),
    "environment": lambda v: isinstance(v, dict) and all(
        text(k) and isinstance(t, str) for k, t in v.items()),
    "load_average": lambda v: isinstance(v, list) and len(v) == 2 and all(map(number, v)),
    "hashes_verified": lambda v: isinstance(v, str)
        and re.fullmatch(r"[0-9]+/[0-9]+", v) is not None,
}


def check_record(record, timeouts):
    """Refuses a record that run_catalog_sweep.py cannot have written."""
    e, a = record["execution"], record["assertions"]
    status, code, label, error = (e[k] for k in ("status", "exit_code", "label", "error"))
    path = record["deck"]
    tested, ended, fired, reached = (a[k] for k in (
        "has_internal_test", "has_fin", "erre_fired", "test_present_reached_end"))
    diagnostic = label in sweep.LABELS | {"INCONNU"} and text(error)
    if code is None:
        limit = timeouts.get(record["suite"], 0)
        coherent = status == "TIMEOUT" and e["seconds"] >= limit - 0.001 and (
            diagnostic or (label is None and error is None))
    elif type(code) is not int:
        coherent = False
    elif diagnostic:
        coherent = status == "ERROR" and 0 <= code < 100
    else:  # a crash, a bare exit code or a clean end: the code says it all
        coherent = (status, label, error) == sweep.classify(code, None)
    if not (coherent and record["suite"] in sweep.SUITES
            and text(path) and path.endswith(".dgibi") and ".." not in path.split("/")
            and not path.startswith("/") and pathlib.PurePosixPath(path).as_posix() == path
            and digest(record["sha256"]) and number(e["seconds"])
            and all(isinstance(f, bool) for f in (tested, ended, fired, reached))
            and reached == (tested and ended and status == FINISHED)
            # ERRE is a diagnostic: it fires with one, and is one when it comes
            # first. A crash hides the diagnostics that came before it.
            and (not fired or diagnostic or status == "CRASH")
            and (fired or label != sweep.USER_ERROR)
            and (label == sweep.USER_ERROR) == (error == USER_CLASS)
            and ("warnings" not in e or count(e["warnings"]))
            # The two notes came together, after the warnings.
            and (("notes" not in e and "drawing_notes" not in e) or (
                "warnings" in e and count(e["drawing_notes"])
                and count(e["notes"], e["drawing_notes"])))
            and record["oracle"]["status"] == "BLOCKED"):
        raise ValueError


def unique(pairs):
    """A JSON object, refused when a key comes twice."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError
    return found


BAD = (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError)


class Run:
    def __init__(self, label, path):
        self.label = label
        try:
            data = path.read_bytes()
            summary = json.loads(data, object_pairs_hook=unique)
        except (OSError, *BAD) as e:
            raise Unusable(f"{label}: unreadable summary ({type(e).__name__})") from None
        if not isinstance(summary, dict) or summary.get("schema") != SCHEMA:
            raise Unusable(f"{label}: not a {SCHEMA} summary")
        self.summary_sha256 = hashlib.sha256(data).hexdigest()
        info, self.suites, records = (summary.get(k) for k in ("run", "suites", "decks"))
        if not (isinstance(info, dict) and isinstance(self.suites, dict)
                and isinstance(records, list) and records):
            raise Unusable(f"{label}: run, suites or decks is missing")
        self.info = info
        for key, valid in RUN_FIELDS.items():
            try:
                good = key not in info or valid(info[key])
            except BAD:
                good = False
            if not good:
                raise Unusable(f"{label}: {key} is not what a sweep records")
        timeouts = info.get("timeouts", {})
        for i, record in enumerate(records):
            try:
                check_record(record, timeouts)
            except BAD:
                raise Unusable(f"{label}: record {i} is damaged, contradicts itself "
                               "or claims an oracle, which no sweep runs") from None
        if timeouts and timeouts.keys() != {r["suite"] for r in records}:
            raise Unusable(f"{label}: timeouts is not for the suites of the records")
        grouped = collections.defaultdict(list)
        for record in records:
            grouped[record["suite"], record["deck"]].append(record)
        self.records = records
        # An entry recorded twice has no single result: it is not compared.
        self.entries = {k: v[0] for k, v in grouped.items() if len(v) == 1}
        self.duplicates = {k for k, v in grouped.items() if len(v) > 1}
        self.identities = set(grouped)

    def problems(self, expected):
        """Reasons not to trust this run, whatever it is compared with."""
        found = []
        if len(self.identities) != expected:
            found.append(f"{len(self.identities)} distinct entries, {expected} expected")
        if self.duplicates:
            found.append(f"{len(self.duplicates)} entries recorded more than once")
        n = len(self.records)
        if self.info.get("hashes_verified") != f"{n}/{n}":
            found.append("not every content matches the catalogue's SHA256SUMS")
        if "blood_sha256" not in self.info:
            found.append("no digest of the binary")
        by_suite = collections.defaultdict(list)
        for r in self.records:
            by_suite[r["suite"]].append(r)

        def totals(suite):
            return [suite.get(k) for k in ("decks", "execution", "assertions")] \
                if isinstance(suite, dict) else None
        if {s: totals(sweep.aggregate(rs)) for s, rs in by_suite.items()} != {
                s: totals(stated) for s, stated in self.suites.items()}:
            found.append("the totals of the summary are not those of its records")
        return found

    def facts(self, publish):
        """The counts of one run, one entry one vote."""
        entries = self.entries.values()
        status = collections.Counter(r["execution"]["status"] for r in entries)
        told = [(messages(r), r["execution"]["status"] == FINISHED) for r in entries]

        def lines(kind):
            found = [(m[kind], finished) for m, finished in told]
            return None if any(n is None for n, _ in found) else {
                "lines": sum(n for n, _ in found),
                "entries": sum(n > 0 for n, _ in found),
                "finished_entries": sum(n > 0 and finished for n, finished in found)}
        blockers = collections.defaultdict(list)
        for r in entries:
            if r["execution"]["status"] != FINISHED:
                blockers[outcome(r)].append(r["sha256"])
        return {
            "label": self.label,
            "summary_sha256": self.summary_sha256,
            "blood_sha256": self.info.get("blood_sha256"),
            "runner_commit": self.info.get("commit"),
            **{k: self.info.get(k) for k in FINGERPRINTS},
            "private_copies": self.info.get("private_copies"),
            "started_at": self.info.get("started_at"),
            "limits": {k: self.info.get(k)
                       for k in ("timeouts", "memory_mib", "workers")},
            "load_average": self.info.get("load_average"),
            "entries": len(self.identities),
            "distinct_contents": len({r["sha256"] for r in self.records}),
            "execution": {s: status[s] for s in sweep.STATUSES},
            "rc0_with_diagnostic": sum(map(rc0_diagnostic, entries)),
            "unrecognized_diagnostics": sum(
                r["execution"]["error"] == sweep.UNRECOGNIZED for r in entries),
            **{kind: lines(kind) for kind in MESSAGES},
            "assertions": {k: sum(r["assertions"][k] for r in entries)
                           for k in ("has_internal_test", "erre_fired",
                                     "test_present_reached_end")},
            "oracle": {"status": "BLOCKED", "entries": len(self.entries),
                       "proven": None},
            "blockers": [{"blocker": publish(b), "entries": len(s),
                          "distinct_contents": len(set(s))}
                         for b, s in sorted(blockers.items(),
                                            key=lambda kv: (-len(kv[1]), order([kv[0]])))],
        }


def contradictions(runs):
    """The contents whose static facts are not the same everywhere.

    Whether a script has its own test and a FIN depends on its bytes alone, for
    one runner: a content has one answer, whatever its path and its run.
    """
    facts = collections.defaultdict(set)
    for r in (r for run in runs for r in run.records):
        facts[r["sha256"]].add((r["assertions"]["has_internal_test"],
                                r["assertions"]["has_fin"]))
    return {content for content, found in facts.items() if len(found) > 1}


def compare(before, after, expected, publish, contradicted):
    """(aggregate, named details) of two runs."""
    wrong = [f"{r.label}: {p}" for r in (before, after)
             for p in r.problems(expected)]
    doubts, remarks = [], []
    only_before = before.identities - after.identities
    only_after = after.identities - before.identities
    if only_before or only_after:
        wrong.append(f"entries in one run only: {len(only_before)} before, "
                     f"{len(only_after)} after")
    common = sorted(before.entries.keys() & after.entries.keys())
    changed = [k for k in common
               if before.entries[k]["sha256"] != after.entries[k]["sha256"]]
    if changed:
        wrong.append(f"{len(changed)} entries changed content")
    held = contradicted & {r["sha256"] for run in (before, after) for r in run.records}
    if held:
        wrong.append(f"{len(held)} contents have a test or a FIN in one record and "
                     "not in another, in these runs or in one compared with them")
    for key in CONDITIONS:
        if key not in before.info or key not in after.info:
            doubts.append(f"{key} is not recorded in both runs")
        elif before.info[key] != after.info[key]:
            wrong.append(f"{key} differs")
    if not (before.info.get("private_copies") and after.info.get("private_copies")):
        doubts.append("a run does not say that the engine read the bytes it hashed")
    unknown = [k for k in FINGERPRINTS
               if not (before.info.get(k) and after.info.get(k))]
    for key in FINGERPRINTS:
        if key in unknown:
            doubts.append(f"{key} is not recorded in both runs")
        elif before.info[key] != after.info[key]:
            wrong.append(f"{key} differs")
    # Without those digests, only the commit tells which runner redacted.
    if {"runner_sha256", "vocabulary_sha256"} & set(unknown) and (
            not before.info.get("commit")
            or before.info["commit"] != after.info.get("commit")):
        wrong.append("the runner's commit differs, and its digest is not recorded")
    if before.info.get("blood_sha256") == after.info.get("blood_sha256"):
        remarks.append("same binary twice: any change is noise, not progress")

    matrix, moves = collections.Counter(), collections.Counter()
    named = {k: [] for k in ("newly_finished", "regressions", "moved_blockers",
                              "unclear_moves")}
    timed, same, hidden, told = 0, 0, 0, collections.Counter()
    changes = collections.Counter()
    usable = [k for k in common if k not in set(changed)]
    for key in usable:
        a, b = before.entries[key], after.entries[key]
        old, new = a["execution"]["status"], b["execution"]["status"]
        matrix[old, new] += 1
        timed += (old == "TIMEOUT") != (new == "TIMEOUT")
        was, now = outcome(a), outcome(b)
        if old != FINISHED and new == FINISHED:
            named["newly_finished"].append(key)
        elif old == FINISHED and new != FINISHED:
            named["regressions"].append(key)
        elif was != now:
            named["unclear_moves" if unclear(was, now) else "moved_blockers"].append(key)
        elif new != FINISHED:
            same += 1
            hidden += "…" in (was.error or "")
        if was != now:
            moves[was, now] += 1
        for name, x, y in (
                ("rc0_with_diagnostic", rc0_diagnostic(a), rc0_diagnostic(b)),
                *((k, a["assertions"][k], b["assertions"][k])
                  for k in ("erre_fired", "test_present_reached_end"))):
            if name == "test_present_reached_end" and a["sha256"] in contradicted:
                continue
            changes[name, "gained"] += y and not x
            changes[name, "lost"] += x and not y
        x, y = messages(a), messages(b)
        for kind in MESSAGES:
            if x[kind] is None or y[kind] is None:
                told[kind, "unknown"] += 1
                continue
            told[kind, "gained"] += y[kind] > 0 and x[kind] == 0
            told[kind, "lost"] += x[kind] > 0 and y[kind] == 0
            told[kind, "newly_finished"] += (
                y[kind] > 0 and old != FINISHED and new == FINISHED)
    for kind in ("warnings", "notes"):
        if told[kind, "unknown"]:
            doubts.append(f"{kind} are not recorded for {told[kind, 'unknown']} entries")
    if timed:
        doubts.append(f"{timed} entries went into or out of TIMEOUT, which the "
                      "load of the machine can do")
    if named["unclear_moves"]:
        doubts.append(f"{len(named['unclear_moves'])} blockers may have moved or only "
                      "been reworded: the runner does not know one of the messages")
    gained, lost = len(named["newly_finished"]), len(named["regressions"])
    verdict = VERDICTS[2 if wrong else 1 if doubts else 0]
    result = {
        "before": before.label, "after": after.label, "verdict": verdict,
        "not_reliable_because": wrong, "reserved_because": doubts, "remarks": remarks,
        "compared_entries": len(usable),
        "not_compared": {
            "only_before": len(only_before), "only_after": len(only_after),
            "duplicated": len(before.duplicates | after.duplicates),
            "changed_content": len(changed)},
        "contradictory_contents": len(held),
        "newly_finished": gained, "regressions": lost, "net": gained - lost,
        "moved_blockers": len(named["moved_blockers"]),
        "unclear_moves": len(named["unclear_moves"]), "same_blocker": same,
        "same_blocker_with_a_hidden_word": hidden,
        "status_transitions": [
            {"before": a, "after": b, "entries": n}
            for (a, b), n in sorted(matrix.items())],
        **{kind: None if told[kind, "unknown"] else {
            k: told[kind, k] for k in ("gained", "lost", "newly_finished")}
           for kind in MESSAGES},
        "changes": {name: {way: changes[name, way] for way in ("gained", "lost")}
                    for name in ("rc0_with_diagnostic", "erre_fired",
                                 "test_present_reached_end")},
        "blocker_transitions": [
            {"before": publish(a), "after": publish(b), "entries": n}
            for (a, b), n in sorted(moves.items(), key=lambda kv: (-kv[1], order(kv[0])))],
    }
    named.update(only_before=sorted(only_before), only_after=sorted(only_after),
                 changed_content=changed,
                 duplicated=sorted(before.duplicates | after.duplicates))
    return result, named


def chains(runs, publish):
    """(chains, entries left out): blocker to blocker over all the runs.

    Only an entry that every run holds once, with one content, has a chain.
    Consecutive runs with the same outcome are one step.
    """
    found = collections.defaultdict(list)
    left = collections.Counter(not_in_every_run=0, duplicated=0, changed_content=0)
    for key in set().union(*(r.identities for r in runs)):
        if not all(key in r.identities for r in runs):
            left["not_in_every_run"] += 1
        elif not all(key in r.entries for r in runs):
            left["duplicated"] += 1
        elif len({r.entries[key]["sha256"] for r in runs}) > 1:
            left["changed_content"] += 1
        else:
            steps = [outcome(r.entries[key]) for r in runs]
            steps = [s for i, s in enumerate(steps) if i == 0 or s != steps[i - 1]]
            if len(steps) > 1:
                found[tuple(steps)].append(runs[0].entries[key]["sha256"])
    return [{"steps": list(map(publish, steps)), "entries": len(d),
             "distinct_contents": len(set(d)), "finished": steps[-1].status == FINISHED}
            for steps, d in sorted(found.items(), key=lambda kv: (-len(kv[1]), order(kv[0])))
            ], dict(left)


def follow(text, links, runs):
    """The chains with `text` in a published blocker, and who is blocked there.

    `runs` are the published facts. The text is given back only when it is part
    of a published blocker: it is public then.
    """
    blocked = {r["label"]: sum(b["entries"] for b in r["blockers"]
                               if text in show(b["blocker"])) for r in runs}
    hits = [c for c in links if any(text in show(s) for s in c["steps"])]
    return {"text": text if any(blocked.values()) else None,
            "blocked_entries": blocked,
            "entries": sum(c["entries"] for c in hits),
            "finished": sum(c["entries"] for c in hits if c["finished"]),
            "chains": hits}


def show(blocker):
    """One line for a published blocker; an ERROR goes without its status."""
    return " | ".join(part for part in (
        None if blocker["status"] == "ERROR" else blocker["status"],
        None if blocker["status"] == "CRASH" else blocker["label"],
        blocker["error"]) if part)


def report(result, top):
    cell = lambda s: str(s).replace("|", "\\|")

    def table(head, rows):
        return ["| " + " | ".join(head) + " |",
                "|---|" + "---:|" * (len(head) - 1),
                *("| " + " | ".join(map(cell, row)) + " |" for row in rows), ""]

    def cut(rows, what):
        return [f"{len(rows) - top} more {what} in comparison.json.", ""] \
            if len(rows) > top else []

    runs = result["runs"]
    lines = [
        "# Comparison of catalogue sweeps", "",
        f"Verdict: **{result['verdict']}**. Oracle: **BLOCKED**, no Cast3M was "
        "run. A finished script and a silent `ERRE` test are not evidence that "
        "a value is right.", "", "## Runs", ""]
    rows = [
        ("Binary", lambda r: str(r["blood_sha256"])[:12]),
        ("Runner commit", lambda r: str(r["runner_commit"])[:12]),
        ("Entries", lambda r: r["entries"]),
        ("Distinct contents", lambda r: r["distinct_contents"]),
        *((s, lambda r, s=s: r["execution"][s]) for s in sweep.STATUSES),
        ("Exit 0 with a diagnostic (in ERROR)", lambda r: r["rc0_with_diagnostic"]),
        ("Diagnostic not recognized", lambda r: r["unrecognized_diagnostics"]),
        *((f"{title} {words}", lambda r, kind=kind, k=k: r[kind][k] if r[kind]
           else "not recorded") for title, k in (
               ("Entries with", "entries"), ("Finished with", "finished_entries"))
          for kind, words in MESSAGES.items()),
        ("Has its own ERRE test", lambda r: r["assertions"]["has_internal_test"]),
        ("ERRE fired", lambda r: r["assertions"]["erre_fired"]),
        ("Has a test and finished", lambda r: r["assertions"]["test_present_reached_end"]),
        ("Proven against Cast3M", lambda r: "BLOCKED"),
    ]
    lines += table(["", *(r["label"] for r in runs)],
                   [(title, *map(value, runs)) for title, value in rows])
    for c in result["comparisons"]:
        lines += [f"## {c['before']} to {c['after']}: {c['verdict']}", ""]
        lines += [f"- Not reliable: {w}." for w in c["not_reliable_because"]]
        lines += [f"- Reserve: {w}." for w in c["reserved_because"]]
        lines += [f"- Remark: {w}." for w in c["remarks"]]
        if lines[-1]:
            lines.append("")
        lines += table(["Entries", "Count"], [
            ("Compared", c["compared_entries"]),
            *((f"Not compared: {k.replace('_', ' ')}", n)
              for k, n in c["not_compared"].items()),
            ("Newly finished", c["newly_finished"]),
            ("Regressions", c["regressions"]),
            ("Net", f"{c['net']:+d}"),
            ("Moved to another blocker (not a success)", c["moved_blockers"]),
            ("Moved or only reworded, unknown", c["unclear_moves"]),
            ("Same blocker", c["same_blocker"]),
            ("Same blocker, of which a word is hidden and may differ",
             c["same_blocker_with_a_hidden_word"]),
            *((f"{name}, {way}", c["changes"][key][way]) for name, key in (
                ("Exit 0 with a diagnostic", "rc0_with_diagnostic"),
                ("ERRE fired", "erre_fired"),
                ("Has a test and finished", "test_present_reached_end"))
              for way in ("gained", "lost")),
            *((f"With {words}, {way.replace('_', ' ')}",
               c[kind][way] if c[kind] else "not recorded")
              for kind, words in MESSAGES.items()
              for way in ("gained", "lost", "newly_finished"))])
        moves = c["blocker_transitions"]
        lines += table(["Before", "After", "Entries"],
                       [(show(m["before"]), show(m["after"]), m["entries"]) for m in moves[:top]])
        lines += cut(moves, "transitions")
    for r in runs:
        lines += [f"## First blockers of {r['label']}", ""]
        lines += table(["Blocker", "Entries", "Distinct contents"],
                       [(show(b["blocker"]), b["entries"], b["distinct_contents"])
                        for b in r["blockers"][:top]])
        lines += cut(r["blockers"], "blockers")
    left = [f"{n} {k.replace('_', ' ')}" for k, n in result["chains_leave_out"].items() if n]
    left = [f"Entries left out: {', '.join(left)}.", ""] if left else []
    if len(runs) > 2:
        lines += [f"## Chains over all the runs: {result['verdict']}", "", *left]
        lines += table(["Chain", "Entries", "Distinct contents"],
                       [(" → ".join(map(show, c["steps"])), c["entries"], c["distinct_contents"])
                        for c in result["chains"][:top]])
        lines += cut(result["chains"], "chains")
    for i, f in enumerate(result["followed"], 1):
        name = f"`{f['text']}`" if f["text"] else f"text {i}"
        lines += [f"## Chains with {name}: {result['verdict']}", "", *left,
                  "Entries blocked there: " + ", ".join(
                      f"{n} in {label}" for label, n in f["blocked_entries"].items()) + ".",
                  ""]
        if not f["chains"]:
            lines += ["No chain of changes has it.", ""]
            continue
        lines += [f"{f['entries']} entries changed blocker or finished on such a chain, "
                  f"{f['finished']} finished in the last run.", ""]
        lines += table(["Chain", "Entries", "Distinct contents"],
                       [(" → ".join(map(show, c["steps"])), c["entries"], c["distinct_contents"])
                        for c in f["chains"][:top]])
        lines += cut(f["chains"], "chains")
    return "\n".join(lines)


def write(directory, files):
    fd = sweep.open_out_dir(directory)
    try:
        for name, text in files.items():
            sweep.publish(fd, name, text)
    finally:
        os.close(fd)


def dump(value):
    return json.dumps(value, indent=1, ensure_ascii=False) + "\n"


class Parser(argparse.ArgumentParser):
    """argparse quotes the arguments in its errors: they may be names."""

    def error(self, message):
        self.refuse("invalid arguments")

    def refuse(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: {message}\n")


def main(argv=None):
    ap = Parser(description=__doc__.splitlines()[0])
    ap.add_argument("summaries", nargs="+", type=pathlib.Path)
    ap.add_argument("--out-dir", type=pathlib.Path, required=True)
    ap.add_argument("--details-dir", type=pathlib.Path,
                    help="also write the names of the entries, outside git")
    ap.add_argument("--expected-entries", type=int, default=CORPUS_ENTRIES)
    ap.add_argument("--catalog-dir", type=pathlib.Path, default=pathlib.Path(sweep.CATALOG),
                    help="its notice names are words that may be shown")
    ap.add_argument("--follow", action="append", default=[], metavar="TEXT",
                    help="count the chains with TEXT in a blocker; repeatable")
    ap.add_argument("--top", type=int, default=20, help="rows per table")
    args = ap.parse_args(argv)
    if len(args.summaries) < 2:
        ap.refuse("two summaries at least")
    if args.expected_entries < 1 or args.top < 1:
        ap.refuse("--expected-entries and --top must be positive")
    if args.details_dir:
        real = args.details_dir.resolve()
        if any((p / ".git").exists() for p in (real, *real.parents)):
            ap.refuse("--details-dir names decks: it must be outside any git work tree")
    try:
        sweep.add_notice_words(args.catalog_dir)
        runs = [Run(f"R{i}", p) for i, p in enumerate(args.summaries, 1)]
        publish = Publisher(outcome(r) for run in runs for r in run.records)
        pairs = list(zip(runs, runs[1:]))
        if len(runs) > 2:
            pairs.append((runs[0], runs[-1]))
        contradicted = contradictions(runs)
        compared = [compare(a, b, args.expected_entries, publish, contradicted)
                    for a, b in pairs]
        comparisons = [c for c, _ in compared]
        links, left_out = chains(runs, publish)
        facts = [r.facts(publish) for r in runs]
        result = {
            "schema": COMPARISON_SCHEMA,
            "verdict": max((c["verdict"] for c in comparisons), key=VERDICTS.index),
            "expected_entries": args.expected_entries,
            "partly_hidden_blockers": publish.hidden,
            "runs": facts,
            "comparisons": comparisons,
            "chains": links,
            "chains_leave_out": left_out,
            "followed": [follow(text, links, facts) for text in args.follow],
        }
        write(args.out_dir, {"comparison.json": dump(result),
                             "comparison.md": report(result, args.top)})
        if args.details_dir:
            write(args.details_dir, {"details.json": dump([
                {"before": c["before"], "after": c["after"],
                 **{k: ["/".join(key) for key in keys] for k, keys in named.items()}}
                for c, named in compared])})
    except Unusable as e:
        print(e, file=sys.stderr)
        return 2
    except (RuntimeError, OSError) as e:
        # Their own text holds the path.
        why = e.strerror if isinstance(e, OSError) else "a link or a special file"
        print(f"an output directory cannot be used: {why}", file=sys.stderr)
        return 2
    for c in comparisons:
        print(f"{c['before']} to {c['after']}: {c['verdict']}, "
              f"+{c['newly_finished']} -{c['regressions']} net {c['net']:+d}, "
              f"{c['moved_blockers']} moved, {c['unclear_moves']} unclear")
        for why in c["not_reliable_because"] + c["reserved_because"]:
            print(f"  {why}")
    return EXITS[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
