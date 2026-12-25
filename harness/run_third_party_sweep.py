#!/usr/bin/env python3
"""Sweep .dgibi files through gibiane-blood: syntax parse, then execution.

Measures tier 2 (`--parse-only`) and tier 3 (execution) on the third-party
corpus, and optionally on the analytical manifests. It never claims tier 4
(internal assertions) or tier 5 (numeric comparison with Cast3M): a clean
parse or run is not compatibility evidence.

Each run gets a byte-identical copy of the hash-verified input, alone in a
private temporary directory. Sibling files of the script are not copied.
Without --blood only tier 1 (hash verification) is measured.

An input must resolve inside its manifest's root: the repository (for a copy of
it, the folder above corpus/) for repo-style manifests, the manifest's folder
for corpus-v1, and "source" for a recorded shared corpus.

Exit 0: the sweep completed (tier 2/3 failures are measurements). 1: with
--strict-parse, some tier 2 status is not PASS. 2: integrity error, unreadable
manifest or unusable engine or output directory.
"""
import argparse
import datetime
import json
import math
import os
import pathlib
import platform
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from run_suite import capture, git, resolve, sha256, strict  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
THIRD_PARTY = "corpus/third_party/manifest.json"
EXTRA_CORPORA = ("corpus/manifest.json", "corpus/extended/manifest.json",
                 "corpus/advanced/manifest.json", "corpus/m6/manifest.json",
                 "corpus/shared_corpus_manifest.json")
DIAGNOSTIC = b"***** ERREUR"
# The exact flag: --parse-only-extra is another one.
FLAG = r"(?<![A-Za-z0-9_-])--parse-only(?![A-Za-z0-9_-])"
FLAG_RE = re.compile(FLAG)
_REJECTED = (r"\b(?:unrecogni[sz]ed|unknown|unsupported|invalid|unexpected)"
             r"[ \t]+(?:command[- ]line[ \t]+)?"
             r"(?:flag|option|argument|switch(?:e)?)s?\b")
_GAP = r"[ \t:='\"`,]*"
# An argument parser rejecting the flag, named after or before the reason.
REFUSED_FLAG_RE = re.compile(
    rf"{_REJECTED}{_GAP}{FLAG}|{FLAG}{_GAP}(?:is[ \t]+(?:an?[ \t]+)?)?"
    rf"{_REJECTED}", re.I)
MAX_TIMEOUT_S = 86400
POLICY = (
    "tier_2_syntax_parse PASS and tier_3_execution EXECUTED_NO_ERROR NEVER "
    "establish Cast3M compatibility. tier_4_internal_assertions is "
    "not_measured and tier_5_oracle_numeric_compare is blocked: this runner "
    "checks no assertion and runs no Cast3M oracle.")
NOT_RUN = {"status": "NOT_RUN"}


class ManifestError(Exception):
    pass


def relative(path):
    path = pathlib.Path(path)
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def repository_root(manifest):
    """Where a repo-style manifest's "file" paths start. No file is probed."""
    if manifest.is_relative_to(ROOT):
        return ROOT
    # A copy of the repository keeps the manifest somewhere under corpus/.
    return next((d.parent for d in manifest.parents if d.name == "corpus"),
                manifest.parent)


def load_manifest(path):
    """Any of the corpus formats -> (info, cases in one shape)."""
    path = pathlib.Path(path).resolve()
    try:
        raw = path.read_bytes()
        m = json.loads(raw)
        schema, root, key, entries = m.get("schema"), None, "file", None
        if schema in ("gibiane-third-party-corpus/v1", "gibiane-corpus/v1"):
            entries, root = m["cases"], repository_root(path)
        else:
            # corpus-v1, bare or recorded under "corpus" with its "source" dir.
            inner = m.get("corpus", m)
            if (inner.get("schema_version") == 1
                    and inner.get("corpus_version") == "v1"):
                schema, key, entries = "corpus-v1", "path", inner["cases"]
                root = (pathlib.Path(m["source"]).expanduser()
                        if "corpus" in m else path.parent)
                if not root.is_absolute():
                    raise ManifestError(f"source is not absolute: {path}")
        if entries is None:
            raise ManifestError(f"unknown manifest format: {path}")
        third = schema == "gibiane-third-party-corpus/v1"
        cases = []
        for c in entries:
            if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", c["id"]):
                raise ManifestError(f"unsafe case id: {c['id']!r}")
            rel = pathlib.Path(c[key])
            case = {"id": c["id"], "rel": rel, "root": root,
                    "source": root / rel,
                    "sha256": c["sha256"],
                    "corpus": "third_party" if third else relative(path),
                    "expect_error": bool(c.get("expect_error"))}
            if third:
                case["license"] = c["license"]
            cases.append(case)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ManifestError(f"unreadable manifest {path}: {exc!r}") from exc
    return {"path": relative(path), "sha256": sha256(raw), "schema": schema,
            "case_count": len(cases)}, cases


def verified_bytes(case):
    """(input bytes, None) when the file is what the manifest says, else why not."""
    rel, source = case["rel"], case["source"]
    if rel.is_absolute() or ".." in rel.parts:
        return None, "path is absolute or contains '..'"
    try:
        # Checked before the file is touched: every symlink is followed first.
        if not source.resolve().is_relative_to(case["root"].resolve()):
            return None, "symlink escapes the manifest's root"
        if not source.is_file():
            return None, "missing file"
        data = source.read_bytes()
    except (OSError, RuntimeError) as exc:  # RuntimeError: symlink loop
        return None, f"unreadable: {exc}"
    if sha256(data) != case["sha256"]:
        return None, f"sha256 mismatch: got {sha256(data)}"
    return data, None


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def execute(argv, name, data, timeout):
    """One run of argv + [input] in a private cwd that holds only the input."""
    with tempfile.TemporaryDirectory(prefix="gib-sweep-") as d:
        tmp = pathlib.Path(d)
        work = tmp / "cwd"
        work.mkdir()
        inp = work / name
        inp.write_bytes(data)
        # Captures live beside cwd, so they are not counted as created files.
        out, err = tmp / "stdout", tmp / "stderr"
        with open(out, "wb") as o, open(err, "wb") as e:
            start = time.perf_counter()
            try:
                p = subprocess.Popen(argv + [str(inp)], cwd=work,
                                     stdin=subprocess.DEVNULL, stdout=o,
                                     stderr=e, start_new_session=True)
            except OSError as exc:
                return {"exit_code": 126, "wall_s": 0.0, "peak_rss_kib": 0,
                        "timed_out": False, "files_created": 0,
                        "stdout": b"", "stderr": str(exc).encode()}
            expired = threading.Event()

            def expire():
                expired.set()
                kill_group(p.pid)

            timer = threading.Timer(timeout, expire)
            timer.start()
            try:
                _, status, usage = os.wait4(p.pid, 0)
                wall = time.perf_counter() - start
            finally:
                timer.cancel()
                kill_group(p.pid)  # no straggler outlives its case
            p.returncode = os.waitstatus_to_exitcode(status)
        created = sum(len(files) + sum((pathlib.Path(top) / x).is_symlink()
                                       for x in dirs)
                      for top, dirs, files in os.walk(work))
        return {"exit_code": p.returncode, "wall_s": wall,
                "peak_rss_kib": usage.ru_maxrss, "timed_out": expired.is_set(),
                "files_created": created - inp.is_file(), "cwd": str(work),
                "stdout": out.read_bytes(), "stderr": err.read_bytes()}


def has_diagnostic(run):
    return any(DIAGNOSTIC in run[s] for s in ("stdout", "stderr"))


def crashed(run):
    # Negative: killed by a signal. >= 128: the same, reported by a wrapper.
    return run["exit_code"] < 0 or run["exit_code"] >= 128


def output_text(run):
    return b"\n".join((run["stdout"], run["stderr"])).decode("utf-8", "replace")


def refused_parse_only(run):
    """Exit 2 with an explicit rejection of the argument, or a usage text."""
    if run["exit_code"] != 2:
        return False
    text = output_text(run)
    if REFUSED_FLAG_RE.search(text):
        return True
    usage = re.findall(r"^[ \t]*usage[ \t]*:.*$", text, re.M | re.I)
    # A usage text that offers the flag means it is supported.
    return bool(usage) and not any(FLAG_RE.search(line) for line in usage)


def classify_parse(run):
    """Tier 2 status; the first matching rule wins, most severe first.

    TIMEOUT > CRASH > ***** ERREUR (FAIL) > UNSUPPORTED_FLAG > exit != 0 (FAIL)
    > exit 0 with a flag rejection (FAIL) > PASS. A crash outranks a printed
    diagnostic on purpose: it is strictly worse than a normal Gibiane error.
    """
    if run["timed_out"]:
        return "TIMEOUT"
    if crashed(run):
        return "CRASH"
    if has_diagnostic(run):
        return "FAIL"
    if refused_parse_only(run):
        return "UNSUPPORTED_FLAG"
    # Exit 0 after "unknown option --parse-only" parsed nothing we can trust.
    if run["exit_code"] == 0 and not REFUSED_FLAG_RE.search(output_text(run)):
        return "PASS"
    return "FAIL"


def classify_execution(run):
    """TIMEOUT > CRASH > GIBIANE_ERROR > NONZERO_EXIT > EXECUTED_NO_ERROR."""
    if run["timed_out"]:
        return "TIMEOUT"
    if crashed(run):
        return "CRASH"
    if has_diagnostic(run):
        return "GIBIANE_ERROR"
    if run["exit_code"] != 0:
        return "NONZERO_EXIT"
    return "EXECUTED_NO_ERROR"


def first_error_line(run, status):
    """For display only; the archived bytes stay the evidence."""
    streams = (run["stdout"], run["stderr"])
    line = next((x for s in streams for x in s.splitlines() if DIAGNOSTIC in x),
                None)
    if line is None and status not in ("PASS", "EXECUTED_NO_ERROR"):
        line = next((x for s in streams[::-1] for x in s.splitlines()
                     if x.strip()), None)
    if line is None:
        return None
    text = line.decode("utf-8", "replace").strip()
    # The private cwd is random per run; drop it so reports are comparable.
    if "cwd" in run:
        text = text.replace(run["cwd"] + os.sep, "")
    return text[:300]


def measure(argv, classify, case, data, timeout, stem):
    run = execute(argv, case["source"].name, data, timeout)
    stem.parent.mkdir(parents=True, exist_ok=True)
    stem.with_suffix(".out").write_bytes(run["stdout"])
    stem.with_suffix(".err").write_bytes(run["stderr"])
    status = classify(run)
    return {"status": status, "exit_code": run["exit_code"],
            "wall_s": run["wall_s"], "peak_rss_kib": run["peak_rss_kib"],
            "first_error_line": first_error_line(run, status),
            "files_created": run["files_created"]}


def summarize(records):
    def counts(tier):
        statuses = [r[tier]["status"] for r in records]
        return {s: statuses.count(s) for s in sorted(set(statuses))}

    return {"cases": len(records),
            **{t: counts(t) for t in ("tier_1_inventory",
                                      "tier_2_syntax_parse",
                                      "tier_3_execution")},
            "tier_4_internal_assertions": "not_measured",
            "tier_5_oracle_numeric_compare": "blocked"}


def markdown(report):
    engine = report["engine"]

    def cell(value):
        text = "-" if value is None else str(value)
        return re.sub(r"[\x00-\x1f]", " ", text).replace("|", "\\|")

    lines = [f"# Third-party sweep {report['created']}", "", report["policy"], "",
             f"Commit `{report['git_commit']}`"
             f"{' (dirty)' if report['git_dirty'] else ''}. Engine: "
             + (f"`{engine['command']}`, {cell(engine['version'])}" if engine
                else "none, so only tier 1 is measured") + ".", "",
             "## Summary", ""]
    for group, s in report["summary"].items():
        lines.append(f"### {group} ({s['cases']} cases)")
        lines.append("")
        lines += [f"- {k}: {v}" for k, v in s.items() if k != "cases"]
        lines.append("")
    lines += [report["measurement_notes"], "", "## Cases", "",
              "| case | tier 1 | tier 2 parse | tier 3 execution | exec s | "
              "exec peak RSS KiB | first error |",
              "|---|---|---|---|---|---|---|"]
    for c in report["cases"]:
        parse, run = c["tier_2_syntax_parse"], c["tier_3_execution"]
        wall = run.get("wall_s")
        lines.append("| " + " | ".join(map(cell, (
            c["id"] + (" (expects an error)" if c["expect_error"] else ""),
            c["tier_1_inventory"]["status"], parse["status"], run["status"],
            None if wall is None else f"{wall:.3f}", run.get("peak_rss_kib"),
            c["tier_1_inventory"].get("reason")
            or run.get("first_error_line")
            or parse.get("first_error_line")))) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--blood", help="engine command, e.g. build/gibiane-blood")
    ap.add_argument("--third-party-manifest", type=pathlib.Path)
    ap.add_argument("--extra-manifest", type=pathlib.Path, action="append",
                    default=[], help="gibiane-corpus/v1 or corpus-v1; repeatable")
    ap.add_argument("--all-corpora", action="store_true",
                    help="third-party plus the repo, extended, advanced and "
                         "shared corpora")
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--out-dir", type=pathlib.Path,
                    help="new or empty; default evidence/<utc>-sweep-<rand>")
    ap.add_argument("--skip-exec", action="store_true", help="tier 2 only")
    ap.add_argument("--strict-parse", action="store_true",
                    help="exit 1 unless every tier 2 status is PASS")
    a = ap.parse_args(argv)
    if not (math.isfinite(a.timeout) and 0 < a.timeout <= MAX_TIMEOUT_S):
        ap.error(f"--timeout must be > 0 and <= {MAX_TIMEOUT_S} seconds")
    if a.strict_parse and not a.blood:
        ap.error("--strict-parse needs --blood")

    paths = [a.third_party_manifest or ROOT / THIRD_PARTY]
    if a.all_corpora:
        paths += [ROOT / p for p in EXTRA_CORPORA if (ROOT / p).is_file()]
    paths += a.extra_manifest
    manifests, cases = [], []
    try:
        for path in dict.fromkeys(p.resolve() for p in paths):
            info, loaded = load_manifest(path)
            manifests.append(info)
            seen = {c["id"] for c in cases}
            for c in loaded:
                if c["id"] in seen:  # keep raw/<id> distinct
                    c["id"] = f"m{len(manifests)}.{c['id']}"
            cases += loaded
        ids = [c["id"] for c in cases]
        if len(ids) != len(set(ids)):
            raise ManifestError("duplicate case id within a manifest")
    except ManifestError as exc:
        print(exc, file=sys.stderr)
        return 2

    command = resolve(a.blood)
    if a.blood and not command:
        print(f"engine not found: {a.blood}", file=sys.stderr)
        return 2
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        if a.out_dir:
            out = a.out_dir
            out.mkdir(parents=True, exist_ok=True)
            if any(out.iterdir()):
                print(f"--out-dir is not empty: {out}", file=sys.stderr)
                return 2
        else:
            (ROOT / "evidence").mkdir(exist_ok=True)
            out = pathlib.Path(tempfile.mkdtemp(
                prefix=now.strftime("%Y%m%dT%H%M%SZ-sweep-"),
                dir=ROOT / "evidence"))
    except OSError as exc:
        print(f"unusable output directory: {exc}", file=sys.stderr)
        return 2

    engine = None
    if command:
        program = pathlib.Path(command[0])
        engine = {"command": a.blood,
                  "version": capture(a.blood + " --version"),
                  "binary_sha256": sha256(program.read_bytes())}
    true = resolve("true")
    floor = execute(true, "floor", b"", 30)["peak_rss_kib"] if true else None
    records = []
    for case in cases:
        data, problem = verified_bytes(case)
        record = {
            "id": case["id"], "corpus": case["corpus"],
            "path": relative(case["source"]), "sha256": case["sha256"],
            **({"license": case["license"]} if "license" in case else {}),
            "expect_error": case["expect_error"],
            "tier_1_inventory": ({"status": "INTEGRITY_ERROR", "reason": problem}
                                 if problem else {"status": "PASS"}),
            "tier_2_syntax_parse": NOT_RUN, "tier_3_execution": NOT_RUN,
            "tier_4_internal_assertions": "not_measured",
            "tier_5_oracle_numeric_compare": "blocked"}
        if command and not problem:
            raw = out / "raw" / case["id"]
            record["tier_2_syntax_parse"] = measure(
                command + ["--parse-only"], classify_parse, case, data,
                a.timeout, raw / "parse")
            if not a.skip_exec:
                record["tier_3_execution"] = measure(
                    command, classify_execution, case, data, a.timeout,
                    raw / "exec")
        records.append(record)
        print(case["id"], *(record[t]["status"] for t in (
            "tier_1_inventory", "tier_2_syntax_parse", "tier_3_execution")))

    third = [r for r in records if r["corpus"] == "third_party"]
    extra = [r for r in records if r["corpus"] != "third_party"]
    report = {
        "schema": "gibiane-third-party-sweep/v1", "created": now.isoformat(),
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
        "host": {"platform": platform.platform(), "cpus": os.cpu_count()},
        "timeout_s": a.timeout, "policy": POLICY, "engine": engine,
        "rss_floor_kib": floor,
        "measurement_notes":
            "Runs are serial. peak_rss_kib is ru_maxrss of the launched "
            f"command, with a floor near {floor} KiB inherited from this "
            "harness: values at the floor do not measure the engine.",
        "manifests": manifests,
        "summary": {"third_party": summarize(third),
                    "extra_corpora": summarize(extra)},
        "cases": records,
    }
    (out / "third_party_sweep.json").write_text(json.dumps(
        strict(report), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (out / "third_party_sweep.md").write_text(markdown(report), encoding="utf-8")
    print("evidence:", out)
    if any(r["tier_1_inventory"]["status"] != "PASS" for r in records):
        return 2
    if a.strict_parse and any(r["tier_2_syntax_parse"]["status"] != "PASS"
                              for r in records):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
