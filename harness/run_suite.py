#!/usr/bin/env python3
"""Run the same .dgibi files on Cast3M and gibiane-blood and compare.

Engine commands are split like a shell; "{input}" is replaced by the input path,
else the path is appended. Exit 0: all PASS. 1: any FAIL. 2: no FAIL, some
BLOCKED.

Two manifest formats are read, told apart by their header:
  gibiane-corpus/v1: "RESULT_NAME <number>" lines, paths from the repo root,
    |x - ref| <= max(atol, rtol*|ref|).
  corpus-v1 (schema_version 1): "GBM name = <number>" lines then "GBM_END",
    paths from the manifest directory, |a - b| <= atol + rtol*max(|a|, |b|).

A case of either format may also ask for directories, all of them temporary and
made anew for every run:
  "data_dir": "DIR"          read-only fixtures below the manifest's directory,
                             copied and given to gibiane-blood as --data-dir
  "needs_out_dir": true      an empty directory, given as --out-dir
  "shared_data_out_dir": true  one directory given as both (SAUV then REST),
                             first filled from "data_dir" when there is one
Cast3M takes no such options: it gets the fixtures in its working directory.

Statuses come from stdout/stderr, never from the exit code alone: Cast3M can
exit 0 after a Gibiane error. The error contract is "***** ERREUR". Cast3M is
BLOCKED unless its output shows a result line, GBM_END or that diagnostic.
"""
import argparse
import datetime
import hashlib
import json
import math
import os
import pathlib
import platform
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
WRAPPER = ROOT / "scripts/run_cast3m_isolated.sh"
BENCHMARK_ROOT = str(pathlib.Path.home()) + "/.local/share/gibiane-benchmark"
SHARED_MANIFEST = pathlib.Path(BENCHMARK_ROOT) / "corpus-v1/manifest.json"
# [^\S\n] is whitespace within a line: a match never spans two lines.
NUMBER = (r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[EeDd][-+]?\d+)?"
          r"|[-+]?(?:NaN|Inf(?:inity)?))[^\S\n]*$")
RESULT_RE = re.compile(r"^[^\S\n]*(RESULT_[A-Z0-9_]+)[^\S\n]+" + NUMBER,
                       re.M | re.I)
GBM_RE = re.compile(r"^[^\S\n]*GBM[^\S\n]+([A-Z0-9_]+)[^\S\n]*=[^\S\n]*" + NUMBER,
                    re.M | re.I)
GBM_END_RE = re.compile(r"^[^\S\n]*GBM_END[^\S\n]*$", re.M)
ERROR_RE = re.compile(r"^[^\S\n]*\*{5}[^\S\n]*ERREUR\b.*$", re.M)
UNAVAILABLE_CODES = (77, 126, 127)


def parse(*streams, pattern=RESULT_RE, key=str.upper):
    """Return (values, errors, duplicated labels). First value is kept.

    Each stream is parsed on its own; duplicates count across all of them.
    """
    values, duplicates = {}, []
    for k, v in (m for s in streams for m in pattern.findall(s)):
        k = key(k)
        if k in values:
            duplicates.append(k)
        else:
            values[k] = float(v.upper().replace("D", "E"))
    errors = [e.strip() for s in streams for e in ERROR_RE.findall(s)]
    return values, errors, duplicates


def strict(obj):
    """Spell non-finite floats as strings so the JSON stays RFC 8259."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return ("NaN" if math.isnan(obj)
                else "Infinity" if obj > 0 else "-Infinity")
    if isinstance(obj, dict):
        return {k: strict(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [strict(v) for v in obj]
    return obj


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def resolve(cmd):
    """Command string -> argv with an absolute program, or None if missing."""
    if not cmd:
        return None
    argv = shlex.split(cmd)
    found = shutil.which(argv[0])
    if not found:
        return None
    argv = [os.path.abspath(found)] + argv[1:]
    # Runs happen in a temp dir, so make existing file arguments absolute.
    return [os.path.abspath(a) if os.path.isfile(a) else a for a in argv]


def check_directories(case, here):
    """Validate a case's directory fields; "fixtures" is the resolved data_dir."""
    for field in ("needs_out_dir", "shared_data_out_dir"):
        if not isinstance(case.get(field, False), bool):
            raise ValueError(f"{case['id']}: {field} must be true or false")
    case["fixtures"] = None
    if "data_dir" not in case:
        return
    rel = case["data_dir"]
    bad = ValueError(f"{case['id']}: data_dir must name a directory below "
                     f"the manifest's, without '..' or links: {rel!r}")
    if not isinstance(rel, str):
        raise bad
    pure = pathlib.PurePosixPath(rel)
    if pure.is_absolute() or ".." in pure.parts or not pure.parts:
        raise bad
    # Every component, so that a link cannot lead out and back in.
    if any((here / pathlib.PurePosixPath(*pure.parts[:i + 1])).is_symlink()
           for i in range(len(pure.parts))) or not (here / pure).is_dir():
        raise bad
    for entry in (here / pure).rglob("*"):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError(f"{case['id']}: fixture is not an ordinary file "
                             f"or directory: {entry}")
    case["fixtures"] = here / pure


def copy_tree(source, target):
    """Contents only: the copy is writable whatever the fixtures allow."""
    target.mkdir(exist_ok=True)
    for entry in sorted(source.iterdir()):
        if entry.is_dir():
            copy_tree(entry, target / entry.name)
        else:
            (target / entry.name).write_bytes(entry.read_bytes())


def directories(case, work, flags):
    """Fill `work` for one run and return the engine's directory options."""
    fixtures = case.get("fixtures")
    if not flags:
        if fixtures:
            copy_tree(fixtures, work)
        return []
    if case.get("shared_data_out_dir"):
        data = out = work / "io"
        data.mkdir()
    else:
        data = work / "data" if fixtures else None
        out = work / "out" if case.get("needs_out_dir") else None
        if out:
            out.mkdir()
    if fixtures:
        copy_tree(fixtures, data)
    options = ["--data-dir", str(data)] if data else []
    return options + (["--out-dir", str(out)] if out else [])


def load_manifest(path):
    """Either corpus format -> list of cases in one shape."""
    raw = path.read_bytes()
    m = json.loads(raw)
    here = path.resolve().parent
    if m.get("schema") == "gibiane-corpus/v1":
        fmt, cases = "gibiane-corpus/v1", []
        for c in m["cases"]:
            # "file" is relative to the repo (or copy of it) holding the manifest.
            source = next((d / c["file"] for d in here.parents
                           if (d / c["file"]).is_file()), here.parent / c["file"])
            cases.append(dict(c, source=source, input=c["file"]))
    elif m.get("schema_version") == 1 and m.get("corpus_version") == "v1":
        fmt, cases = "corpus-v1", [
            dict(c, source=here / c["path"], quantities=c["references"],
                 input=str(here / c["path"]).replace(str(pathlib.Path.home()), "~"))
            for c in m["cases"]]
    else:
        raise ValueError(f"unknown manifest format: {path}")
    for c in cases:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", c["id"]):
            raise ValueError(f"unsafe case id: {c['id']!r}")
        check_directories(c, here)
        c["format"], c["manifest"] = fmt, str(path)
        c["manifest_sha256"] = sha256(raw)
    return cases, {"path": str(path), "sha256": sha256(raw), "format": fmt,
                   "cases": len(cases)}


def verified_launcher(manifest):
    """SHA256 of the installed launcher the oracle manifest vouches for, or None."""
    try:
        m = json.loads(manifest.read_text())
        launcher = pathlib.Path(m["launcher"])
        if not (launcher.is_absolute() and os.access(launcher, os.X_OK)):
            return None
        digest = sha256(launcher.read_bytes())
        return digest if digest == m["launcher_sha256"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def is_isolated_wrapper(argv):
    """True only for the bundled wrapper with options that keep its verification."""
    if not argv or os.path.realpath(argv[0]) != os.path.realpath(WRAPPER):
        return False
    rest = [a for a in argv[1:] if a != "{input}"]
    return not rest or (len(rest) == 2 and rest[0] == "--timeout"
                        and rest[1].isdigit())


def execute(argv, source, timeout, env=None, case=None, flags=False):
    """One run in a fresh directory, on a byte-identical copy of the input.

    The fixtures fill the working directory. The input copy lives in a second
    one and the streams are captured in unnamed files, so no fixture name can
    collide with them.
    """
    with tempfile.TemporaryDirectory(prefix="gib-") as d, \
            tempfile.TemporaryDirectory(prefix="gib-") as own:
        work = pathlib.Path(d)
        options = directories(case or {}, work, flags)
        inp = pathlib.Path(own) / source.name
        inp.write_bytes(source.read_bytes())
        # Engine options go before the input, wherever that is.
        at = next((i for i, a in enumerate(argv) if "{input}" in a), len(argv))
        cmd = [a.replace("{input}", str(inp))
               for a in argv[:at] + options + argv[at:]]
        if at == len(argv):
            cmd.append(str(inp))
        # Unnamed files: there is no capture path to collide with.
        with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            start = time.perf_counter()
            try:
                p = subprocess.Popen(cmd, cwd=d, stdin=subprocess.DEVNULL,
                                     stdout=o, stderr=e, start_new_session=True,
                                     env=env)
            except OSError as exc:
                return {"exit_code": 126, "stdout": b"", "stderr": str(exc).encode(),
                        "wall_s": 0.0, "peak_rss_kib": 0, "timed_out": False}
            expired = threading.Event()

            def kill():
                expired.set()
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

            timer = threading.Timer(timeout, kill)
            timer.start()
            _, status, usage = os.wait4(p.pid, 0)
            wall = time.perf_counter() - start
            timer.cancel()
            p.returncode = os.waitstatus_to_exitcode(status)
            o.seek(0)
            e.seek(0)
            return {"exit_code": p.returncode, "wall_s": wall,
                    "peak_rss_kib": usage.ru_maxrss,
                    "timed_out": expired.is_set(),
                    "stdout": o.read(), "stderr": e.read()}


def ended(streams):
    """GBM_END was printed, and after every GBM line of each stream with any.

    Order between two streams is unknown, so a stream's metrics need their
    marker in that same stream.
    """
    found = False
    for s in streams:
        end = GBM_END_RE.search(s)  # the first one: a repeat cannot rescue
        found = found or bool(end)
        if any(not end or m.start() > end.start() for m in GBM_RE.finditer(s)):
            return False
    return found


def manifest_digest(manifests):
    """One hash for the run: corpus/manifest.json's when it was loaded."""
    main = (ROOT / "corpus/manifest.json").resolve()
    for m in manifests:
        if pathlib.Path(m["path"]).resolve() == main:
            return m["sha256"]
    hashes = sorted(m["sha256"] for m in manifests)
    return hashes[0] if len(hashes) == 1 else sha256("\n".join(hashes).encode())


def interpret(run, oracle, fmt):
    # Decoding is for parsing only; the archived bytes stay untouched.
    streams = [run[k].decode("utf-8", "replace") for k in ("stdout", "stderr")]
    gbm, end = fmt == "corpus-v1", None
    values, errors, duplicates = parse(
        *streams, **({"pattern": GBM_RE, "key": str.lower} if gbm else {}))
    if gbm:
        end = ended(streams)
    executed, reason = True, None
    if run["exit_code"] in UNAVAILABLE_CODES:
        executed, reason = False, f"engine unavailable (exit {run['exit_code']})"
    elif oracle and not values and not errors and not end:
        executed, reason = False, "no evidence that Cast3M executed the input"
    return dict(run, values=values, errors=errors, duplicates=duplicates,
                executed=executed, reason=reason, end_marker=end)


def close(x, ref, spec, fmt="gibiane-corpus/v1"):
    if not (math.isfinite(x) and math.isfinite(ref)):
        return False
    if fmt == "corpus-v1":
        return abs(x - ref) <= spec["atol"] + spec["rtol"] * max(abs(x), abs(ref))
    return abs(x - ref) <= max(spec["atol"], spec["rtol"] * abs(ref))


def run_problems(case, r):
    """Why this single run is not acceptable on its own (empty list: fine)."""
    bad = []
    if r["timed_out"]:
        bad.append("timeout")
    # Negative: killed by a signal. >= 128: the same, reported by a wrapper.
    elif r["exit_code"] < 0 or r["exit_code"] >= 128:
        bad.append(f"crash (exit code {r['exit_code']})")
    bad += [f"duplicate {k}" for k in r["duplicates"]]
    if case.get("expect_error"):
        if not r["errors"]:
            bad.append("expected a Gibiane error diagnostic, got none")
        return bad
    if r["errors"]:
        bad.append("Gibiane error: " + r["errors"][0])
    if r["exit_code"] != 0:
        bad.append(f"exit code {r['exit_code']}")
    if r.get("end_marker") is False:
        bad.append("GBM_END missing or before a GBM line")
    return bad


def blocked_reason(runs):
    """One unexecuted repeat blocks the whole engine. None if all ran."""
    if not runs:
        return "not executed"
    for i, r in enumerate(runs):
        if not r["executed"]:
            return f"run {i + 1}: {r['reason']}"
    return None


def unmeasurable(case):
    """A positive case with nothing to compare can never PASS."""
    if case.get("expect_error") or case["quantities"]:
        return None
    return "no reference quantities: execution alone proves nothing"


def against_analytical(case, runs):
    why = unmeasurable(case) or blocked_reason(runs)
    if why:
        return "BLOCKED", [why]
    bad = []
    for i, r in enumerate(runs):
        notes = run_problems(case, r)
        for label, spec in case["quantities"].items():
            if label not in r["values"]:
                notes.append(f"{label} missing")
            elif not close(r["values"][label], spec["value"], spec,
                           case["format"]):
                notes.append(f"{label}={r['values'][label]:.8g} expected "
                             f"{spec['value']:.8g}")
        bad += [f"run {i + 1}: {n}" for n in notes]
    return ("FAIL" if bad else "PASS"), bad


def against_oracle(case, blood, oracle):
    if unmeasurable(case):
        return "BLOCKED", [unmeasurable(case)]
    for name, runs in (("Cast3M", oracle), ("gibiane-blood", blood)):
        why = blocked_reason(runs)
        if why:
            return "BLOCKED", [f"{name}: {why}"]
    bad = []
    for i, (b, c) in enumerate(zip(blood, oracle)):
        notes = [f"gibiane-blood: {n}" for n in run_problems(case, b)]
        notes += [f"Cast3M: {n}" for n in run_problems(case, c)]
        for label, spec in case["quantities"].items():
            x, ref = b["values"].get(label), c["values"].get(label)
            if x is None or ref is None:
                notes.append(f"{label} missing")
            elif not close(x, ref, spec, case["format"]):
                notes.append(f"{label}: blood {x:.8g} vs Cast3M {ref:.8g}")
        bad += [f"run {i + 1}: {n}" for n in notes]
    return ("FAIL" if bad else "PASS"), bad


def stats(xs):
    q1, _, q3 = (statistics.quantiles(xs, n=4, method="inclusive")
                 if len(xs) > 1 else (xs[0], xs[0], xs[0]))
    return {"median": statistics.median(xs), "iqr": q3 - q1, "min": min(xs),
            "max": max(xs), "n": len(xs)}


def capture(cmd):
    argv = resolve(cmd)
    if not argv:
        return "unknown"
    try:
        p = subprocess.run(argv, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    text = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
    return text[:500] if p.returncode == 0 and text else "unknown"


def git(*args):
    p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True,
                       text=True)
    return p.stdout.strip() if p.returncode == 0 else "unknown"


def proof_tiers(inventory, cases, records, verified):
    """What each level of evidence covers. null means the harness cannot measure it."""
    positive = [c for c in records if not c["expect_error"]]
    numeric = [c for c in positive if c["quantities"]]
    compared = {s: sum(c["status"]["blood_vs_cast3m"] == s for c in numeric)
                for s in ("PASS", "FAIL", "BLOCKED")}
    return {
        "inventory": inventory,
        "selected": len(cases),
        "syntax_parse": None,
        "execution": {
            "positive_cases": len(positive),
            **{e: sum(c["clean"][e] for c in positive)
               for e in ("blood", "cast3m")}},
        "internal_assertions": None,
        "analytical_verified": sum(
            c["status"]["blood_vs_analytical"] == "PASS" for c in numeric),
        "cast3m_numerical_comparison": dict(
            compared, numeric_cases=len(numeric), oracle_verified=verified,
            verified_pass=compared["PASS"] if verified else 0),
    }


def tier_lines(t):
    def shown(v):
        return "unmeasured" if v is None else v

    x, c = t["execution"], t["cast3m_numerical_comparison"]
    return [
        "## Proof tiers", "",
        f"1. inventory: {t['inventory']} cases ({t['selected']} selected)",
        f"2. syntax_parse: {shown(t['syntax_parse'])}",
        f"3. execution (positive cases): blood {x['blood']}/{x['positive_cases']}, "
        f"cast3m {x['cast3m']}/{x['positive_cases']}",
        f"4. internal_assertions: {shown(t['internal_assertions'])}; "
        f"analytical_verified (blood): {t['analytical_verified']}/{c['numeric_cases']}",
        f"5. cast3m_numerical_comparison: PASS {c['PASS']}, FAIL {c['FAIL']}, "
        f"BLOCKED {c['BLOCKED']}; oracle "
        + ("verified" if c["oracle_verified"] else
           "NOT verified, so no PASS here is Cast3M evidence")]


def markdown(report):
    lines = [f"# Suite run {report['created']}", "",
             f"Commit `{report['git_commit']}`"
             f"{' (dirty)' if report['git_dirty'] else ''}. "
             f"Repeats: {report['repeats']}.", "",
             "| case | blood_vs_analytical | cast3m_vs_analytical | "
             "blood_vs_cast3m | blood median s | cast3m median s |",
             "|---|---|---|---|---|---|"]
    for c in report["cases"]:
        t = [c["bench"].get(e, {}).get("wall_s", {}).get("median")
             for e in ("blood", "cast3m")]
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            c["id"], *(c["status"][k] for k in STATUS_KEYS),
            *("-" if v is None else f"{v:.4f}" for v in t)))
    lines += ["", "## Totals", ""]
    lines += [f"- {k}: {v}" for k, v in report["totals"].items()]
    lines += ["", *tier_lines(report["proof_tiers"]),
              "", report["measurement_notes"], ""]
    return "\n".join(lines)


STATUS_KEYS = ("blood_vs_analytical", "cast3m_vs_analytical", "blood_vs_cast3m")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--blood", default=os.environ.get(
        "GIBIANE_BLOOD_CMD", str(ROOT / "target/release/gibiane-blood")))
    ap.add_argument("--cast3m", default=os.environ.get(
        "CAST3M_CMD", str(WRAPPER)))
    ap.add_argument("--blood-version-cmd")
    ap.add_argument("--cast3m-version-cmd",
                    default=os.environ.get("CAST3M_VERSION_CMD"))
    ap.add_argument("--manifest", type=pathlib.Path, action="append",
                    help="repeatable; default corpus/manifest.json")
    ap.add_argument("--all-manifests", action="store_true",
                    help="repo, extended corpus, plus advanced, wave56, "
                         "m6 and shared corpus-v1 if present")
    ap.add_argument("--oracle-manifest", type=pathlib.Path,
                    help="oracle-manifest.json the isolated wrapper must use")
    ap.add_argument("--evidence", type=pathlib.Path, default=ROOT / "evidence")
    ap.add_argument("--case", action="append", help="case id (repeatable)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=600)
    a = ap.parse_args(argv)
    if a.repeats < 1:
        ap.error("--repeats must be >= 1")

    if a.oracle_manifest and a.oracle_manifest.name != "oracle-manifest.json":
        ap.error("--oracle-manifest must name a file called oracle-manifest.json")
    paths = list(a.manifest or [])
    if a.all_manifests:
        paths += [ROOT / "corpus/manifest.json",
                  ROOT / "corpus/extended/manifest.json"]
        for optional in ("advanced", "wave56", "m6"):
            if (ROOT / f"corpus/{optional}/manifest.json").is_file():
                paths.append(ROOT / f"corpus/{optional}/manifest.json")
        if SHARED_MANIFEST.is_file():
            paths.append(SHARED_MANIFEST)
    paths = paths or [ROOT / "corpus/manifest.json"]
    cases, manifests = [], []
    for path in {p.resolve(): p for p in paths}.values():
        try:
            loaded, info = load_manifest(path)
        except ValueError as exc:
            ap.error(str(exc))
        cases += loaded
        manifests.append(info)
    # The shared corpus reuses some repo ids: qualify its copy, whatever the order.
    repo = {c["id"] for c in cases if c["format"] != "corpus-v1"}
    for c in cases:
        if c["format"] == "corpus-v1" and c["id"] in repo:
            c["id"] = "corpus-v1." + c["id"]
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        ap.error("duplicate case id: "
                 + ", ".join(sorted({i for i in ids if ids.count(i) > 1})))
    inventory = len(cases)
    if a.case:
        unknown = set(a.case) - set(ids)
        if unknown:
            ap.error(f"unknown case: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in a.case]
    for c in cases:
        if sha256(c["source"].read_bytes()) != c["sha256"]:
            sys.exit(f"SHA256 mismatch for {c['input']}: regenerate the manifest")

    engines = {"blood": resolve(a.blood), "cast3m": resolve(a.cast3m)}
    commit = git("rev-parse", "HEAD")
    now = datetime.datetime.now(datetime.timezone.utc)
    a.evidence.mkdir(parents=True, exist_ok=True)
    out = pathlib.Path(tempfile.mkdtemp(
        prefix=now.strftime("%Y%m%dT%H%M%SZ-"), dir=a.evidence))
    floor_argv = resolve("true")
    floor = execute(floor_argv, paths[0], 30)["peak_rss_kib"]
    wrapped = is_isolated_wrapper(engines["cast3m"])
    oracle_env, oracle_manifest = None, None
    if wrapped:
        root = (a.oracle_manifest.resolve().parent if a.oracle_manifest else
                pathlib.Path(os.environ.get("GIBIANE_BENCHMARK_ROOT")
                             or BENCHMARK_ROOT).resolve())
        oracle_env = dict(os.environ, GIBIANE_BENCHMARK_ROOT=str(root))
        oracle_manifest = root / "oracle-manifest.json"
    checks = []  # per executed Cast3M run: verified hash before and after, or None
    report = {
        "schema": "gibiane-evidence/v1", "created": now.isoformat(),
        "git_commit": commit, "git_dirty": bool(git("status", "--porcelain")),
        "host": {"platform": platform.platform(), "cpus": os.cpu_count()},
        "repeats": a.repeats,
        "manifest_sha256": manifest_digest(manifests),
        "manifests": manifests,
        "engines": {
            n: {"command": getattr(a, n), "available": engines[n] is not None,
                "program_sha256": sha256(pathlib.Path(engines[n][0]).read_bytes())
                if engines[n] else None}
            for n in engines},
        "rss_floor_kib": floor,
        "measurement_notes":
            "Runs are serial, engine order alternates per repeat, each in a "
            "fresh temp directory. Peak RSS is ru_maxrss of the launched "
            f"command tree, with a floor near {floor} KiB inherited from the "
            "harness. A container or daemon wrapper hides the engine's memory "
            "and adds start-up time: do not compare engines unless both run "
            "under the same wrapper.",
        "cases": [],
    }
    report["engines"]["blood"]["version"] = capture(
        a.blood_version_cmd or (shlex.join(engines["blood"] + ["--version"])
                                if engines["blood"] else None))
    report["engines"]["cast3m"]["version"] = capture(a.cast3m_version_cmd)

    for case in cases:
        source = case["source"]
        runs = {"blood": [], "cast3m": []}
        for i in range(a.repeats):
            order = ("cast3m", "blood") if i % 2 else ("blood", "cast3m")
            for name in order:
                if not engines[name]:
                    continue
                check = name == "cast3m" and wrapped
                before = verified_launcher(oracle_manifest) if check else None
                r = interpret(execute(engines[name], source, a.timeout,
                                      oracle_env if check else None,
                                      case, name == "blood"),
                              name == "cast3m", case["format"])
                if name == "cast3m" and r["executed"]:
                    after = verified_launcher(oracle_manifest) if check else None
                    checks.append(before if before == after else None)
                runs[name].append(r)
                stem = out / case["id"] / f"{name}-{i + 1}"
                stem.parent.mkdir(exist_ok=True)
                stem.with_suffix(".stdout").write_bytes(r["stdout"])
                stem.with_suffix(".stderr").write_bytes(r["stderr"])
        for name in runs:
            if not engines[name]:
                runs[name] = [{"executed": False,
                               "reason": "engine command not found"}]
        status, notes = {}, {}
        for key, (s, n) in zip(STATUS_KEYS, (
                against_analytical(case, runs["blood"]),
                against_analytical(case, runs["cast3m"]),
                against_oracle(case, runs["blood"], runs["cast3m"]))):
            status[key], notes[key] = s, n
        # An absent gibiane-blood is a failure of the product, not a block.
        if status["blood_vs_analytical"] == "BLOCKED":
            status["blood_vs_analytical"] = "FAIL"
        clean = {n: not blocked_reason(rs)
                 and not any(run_problems(case, r) for r in rs)
                 for n, rs in runs.items()}
        bench, records = {}, {}
        for name, rs in runs.items():
            if not blocked_reason(rs):
                bench[name] = {
                    "wall_s": stats([r["wall_s"] for r in rs]),
                    "peak_rss_kib": stats([r["peak_rss_kib"] for r in rs])}
            records[name] = [{k: v for k, v in r.items()
                              if k not in ("stdout", "stderr")} for r in rs]
        report["cases"].append({
            "id": case["id"], "input": case["input"],
            "manifest": case["manifest"], "format": case["format"],
            "manifest_sha256": case["manifest_sha256"],
            "expect_error": bool(case.get("expect_error")),
            "quantities": len(case["quantities"]), "clean": clean,
            "input_sha256": case["sha256"], "status": status, "notes": notes,
            "bench": bench, "runs": records})
        print(case["id"], " ".join(f"{k}={v}" for k, v in status.items()))

    verified = checks[0] if checks and len(set(checks)) == 1 else None
    report["engines"]["cast3m"]["launcher_sha256"] = verified
    report["proof_tiers"] = proof_tiers(inventory, cases, report["cases"],
                                        verified is not None)
    report["totals"] = {
        k: {s: sum(c["status"][k] == s for c in report["cases"])
            for s in ("PASS", "FAIL", "BLOCKED")} for k in STATUS_KEYS}
    (out / "summary.json").write_text(json.dumps(
        strict(report), indent=2, allow_nan=False) + "\n")
    (out / "summary.md").write_text(markdown(report))
    print("evidence:", out)
    seen = {c["status"][k] for c in report["cases"] for k in STATUS_KEYS}
    return 1 if "FAIL" in seen else 2 if "BLOCKED" in seen else 0


if __name__ == "__main__":
    sys.exit(main())
