#!/usr/bin/env python3
"""Time, memory and mesh-convergence benchmark of gibiane-blood, and of Cast3M
when the verified oracle is installed.

    python3 -B scripts/run_perf_bench.py --blood build/gibiane-blood \\
        --out-dir /tmp/bench-out

Writes bench.json (gibiane-perf-bench/v1) and bench_report.md into --out-dir,
which must be absent or empty. Every run gets a fresh directory and the same
minimal environment. Exit: 0 all PASS, 1 any FAIL, 2 usage, corpus SHA256
mismatch or deck path outside the corpus root, or no FAIL but something
BLOCKED (Cast3M absent, for instance).

Instruments, named per engine in the report:
  gnu-time   /usr/bin/time -f %M around the engine. Peak RSS is what wait4
             reports to that small process, not to this Python one.
  wait4      fallback without GNU time: RSS cannot go below this process's
             own peak, recorded as rss_floor_kib.
  wrapper    scripts/run_cast3m_isolated.sh and its result.json, for Cast3M.
             It runs the engine under timeout(1), whose own memory (8 MiB
             with uutils coreutils) is a floor on the RSS it reports.

Once the oracle is verified, blood also runs through the wrapper as
"blood_wrapped". The wall ratio compares that with Cast3M, under one
instrument. The RSS ratio uses blood's direct figure, which has no wrapper
floor, and is withheld if Cast3M's figure is at that floor.
"""
import argparse
import datetime
import json
import math
import os
import pathlib
import platform
import signal
import stat
import statistics
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "harness"))
import run_suite as suite  # noqa: E402

SCHEMA = "gibiane-perf-bench/v1"
ENGINES = ("blood", "cast3m")
PRINT_FLOOR = 1e-5  # below this relative error, MESS rounding dominates


# ------------------------------------------------------------------ one run

def clean_env(work):
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(work),
           "TMPDIR": str(work), "LANG": "C.UTF-8"}
    if os.environ.get("GIBIANE_BENCHMARK_ROOT"):
        env["GIBIANE_BENCHMARK_ROOT"] = str(oracle_manifest().parent)
    return env


def oracle_manifest():
    root = pathlib.Path(os.environ.get("GIBIANE_BENCHMARK_ROOT")
                        or suite.BENCHMARK_ROOT).resolve()
    return root / "oracle-manifest.json"


def spawn(cmd, work, timeout):
    """Run cmd in its own process group. SIGKILL the group after timeout."""
    out, err = work / ".stdout", work / ".stderr"
    with open(out, "wb") as o, open(err, "wb") as e:
        start = time.perf_counter()
        try:
            p = subprocess.Popen(cmd, cwd=work, stdin=subprocess.DEVNULL,
                                 stdout=o, stderr=e, start_new_session=True,
                                 env=clean_env(work))
        except OSError as exc:
            return {"exit_code": 126, "stdout": "", "stderr": str(exc),
                    "wall_ms": None, "ru_maxrss": None, "timed_out": False}
        expired = threading.Event()

        def kill():
            expired.set()
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        timer = threading.Timer(timeout, kill)
        timer.start()
        try:
            _, status, usage = os.wait4(p.pid, 0)
        except BaseException:
            kill()
            raise
        finally:
            timer.cancel()
        wall = (time.perf_counter() - start) * 1000
        p.returncode = os.waitstatus_to_exitcode(status)
    return {"exit_code": p.returncode, "wall_ms": wall,
            "ru_maxrss": usage.ru_maxrss, "timed_out": expired.is_set(),
            "stdout": out.read_bytes().decode("utf-8", "replace"),
            "stderr": err.read_bytes().decode("utf-8", "replace")}


def run_once(engine, deck, timeout):
    """One run of one engine on the deck bytes."""
    with tempfile.TemporaryDirectory(prefix="gibperf-") as d:
        work = pathlib.Path(d)
        (work / "input.dgibi").write_bytes(deck)
        argv, instrument = engine["argv"], engine["instrument"]
        if instrument == "wrapper":
            limit = max(1, math.ceil(timeout))
            extra = (["--launcher", engine["launcher"]]
                     if "launcher" in engine else [])
            # The wrapper enforces the limit itself (and kills the engine's
            # own process group); ours is only a backstop.
            real = "launcher" not in engine  # Cast3M, not a --launcher run
            before = real and suite.verified_launcher(oracle_manifest())
            r = spawn(argv + extra + ["--timeout", str(limit), "input.dgibi",
                                      "out"], work, limit + 30)
            after = real and suite.verified_launcher(oracle_manifest())
            r.update(wall_ms=None, rss_kib=None, launcher_sha256=None,
                     timed_out=r["timed_out"] or r["exit_code"] == 124)
            try:
                res = json.loads((work / "out/result.json").read_text())
                r["wall_ms"] = res["wall_seconds"] * 1000
                r["rss_kib"] = res["peak_rss_kib"]
                if res["oracle_verified"] is True:
                    r["launcher_sha256"] = res["launcher_sha256"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
            # The launcher must match oracle-manifest.json before and after
            # the run, and that hash must be the one pinned at startup, so a
            # launcher rewriting itself (and the manifest) is not trusted.
            pinned = engine.get("pinned")
            if (real and (before != pinned or after != pinned
                          or r["launcher_sha256"] not in (pinned, None))):
                r.update(untrusted=True, launcher_sha256=None)
            return r
        if instrument == "gnu-time":
            report = work / ".time"
            r = spawn([engine["time_bin"], "-f", "%M", "-o", str(report)]
                      + argv + ["input.dgibi"], work, timeout)
            try:  # the last line: GNU time may prefix a status message
                r["rss_kib"] = int(report.read_text().split()[-1])
            except (OSError, ValueError, IndexError):
                r["rss_kib"] = None
        else:
            r = spawn(argv + ["input.dgibi"], work, timeout)
            r["rss_kib"] = r["ru_maxrss"]
        return r


# -------------------------------------------------------------- judging

def judge(case, run, oracle):
    """(blocked reason or None, problems, parsed values, relative errors)."""
    streams = (run["stdout"], run["stderr"])
    values, errors, duplicates = suite.parse(*streams)
    if run.get("untrusted"):
        return ("Cast3M launcher SHA256 does not match oracle-manifest.json "
                "before and after the run", [], values, {})
    if run["exit_code"] in suite.UNAVAILABLE_CODES:
        tail = run["stderr"].strip().splitlines()[-1:] or [""]
        return (f"engine unavailable (exit {run['exit_code']}) {tail[0]}"
                .strip(), [], values, {})
    crashed = run["exit_code"] < 0 or run["exit_code"] >= 128
    if (oracle and not values and not errors and not crashed
            and not run["timed_out"]):
        return ("no evidence that Cast3M executed the input (exit "
                f"{run['exit_code']})", [], values, {})
    problems = []
    if run["timed_out"]:
        problems.append("timeout")
    elif crashed:
        problems.append(f"crash (exit code {run['exit_code']})")
    elif run["exit_code"] != 0:
        problems.append(f"exit code {run['exit_code']}")
    if errors:
        problems.append("Gibiane error: " + errors[0])
    problems += [f"duplicate {k}" for k in duplicates]
    problems += [f"non-finite {k}={v}" for k, v in values.items()
                 if not math.isfinite(v)]
    rel = {}
    for label, spec in case["quantities"].items():
        if label not in values:
            problems.append(f"{label} missing")
            continue
        x, ref = values[label], spec["value"]
        rel[label] = abs(x - ref) / abs(ref) if ref else abs(x - ref)
        if not suite.close(x, ref, spec):
            problems.append(f"{label}={x:.8g} expected {ref:.8g}")
    return None, problems, values, rel


def summary(xs):
    """p95 interpolates linearly between order statistics."""
    p95 = (statistics.quantiles(xs, n=20, method="inclusive")[-1]
           if len(xs) > 1 else xs[0])
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs),
            "p95": p95, "n": len(xs)}


def rss_summary(xs):
    return {"median": statistics.median(xs), "max": max(xs), "n": len(xs)}


def bench_case(case, engines, repeats, warmup, timeout):
    """Alternate the engine order on every repeat, warmups included."""
    runs = {n: [] for n in engines}
    stopped = {n: engines[n]["argv"] is None for n in engines}
    names = list(engines)
    for i in range(warmup + repeats):
        for name in (names[::-1] if i % 2 else names):
            if stopped[name]:
                continue
            r = run_once(engines[name], case["deck"], timeout)
            r["measured"] = i >= warmup
            (r["blocked"], r["problems"], r["values"],
             r["rel"]) = judge(case, r, name == "cast3m")
            runs[name].append(r)
            stopped[name] = bool(r["blocked"]) or r["timed_out"]
    return runs


def engine_record(engine, runs):
    blocked = ("engine command not found" if engine["argv"] is None else
               next((r["blocked"] for r in runs if r["blocked"]), None))
    if blocked:
        return {"status": "BLOCKED", "notes": [blocked]}
    notes = [f"run {i + 1}: {p}" for i, r in enumerate(runs)
             for p in r["problems"]]
    rel = [e for r in runs for e in r["rel"].values()]
    record = {
        "status": "FAIL" if notes else "PASS", "notes": notes,
        "max_rel_error": (math.nan if any(map(math.isnan, rel))
                          else max(rel)) if rel else None,
        "rel_errors": {
            k: max(r["rel"][k] for r in runs if k in r["rel"])
            for k in {k for r in runs for k in r["rel"]}},
        "values": runs[-1]["values"],
        "warnings": sorted({line.strip() for r in runs
                            for line in r["stdout"].splitlines()
                            if "AVERTISSEMENT" in line}),
        "exit_codes": [r["exit_code"] for r in runs],
    }
    # A failing engine may have skipped the work: publish no timing for it.
    if not notes:
        measured = [r for r in runs if r["measured"]]
        walls = [r["wall_ms"] for r in measured if r["wall_ms"] is not None]
        rss = [r["rss_kib"] for r in measured if r["rss_kib"] is not None]
        record["wall_ms"] = summary(walls) if walls else None
        record["peak_rss_kib"] = rss_summary(rss) if rss else None
        record["samples"] = {"wall_ms": walls, "peak_rss_kib": rss}
    return record


def convergence(cases, records):
    """Empirical order log(e2/e1) / log(h2/h1) along each refined family."""
    out = []
    families = {}
    for case, record in zip(cases, records):
        if "convergence" in case:
            families.setdefault(case["family"], []).append((case, record))
    for family, members in families.items():
        members.sort(key=lambda m: -m[0]["h"])
        spec = members[0][0]["convergence"]
        label = spec["quantity"]
        for name in ENGINES:
            entry = {"family": family, "engine": name, "quantity": label,
                     "expected_order": spec["expected_order"],
                     "tolerance": spec["tolerance"], "orders": [],
                     "overall_order": None, "reason": None}
            out.append(entry)
            rs = [m[1]["engines"][name] for m in members]
            if any(r["status"] != "PASS" for r in rs):
                entry.update(status="BLOCKED", reason="a mesh did not PASS")
                continue
            h = [m[0]["h"] for m in members]
            e = [r["rel_errors"][label] for r in rs]
            entry["h"], entry["errors"] = h, e
            if len(h) < 2 or min(e) < PRINT_FLOOR:
                entry.update(status="NOT_APPLICABLE",
                             reason="fewer than two meshes, or errors at the "
                             "print-rounding floor")
                continue

            def order(i, j):
                return math.log(e[j] / e[i]) / math.log(h[j] / h[i])

            entry["orders"] = [order(i, i + 1) for i in range(len(h) - 1)]
            entry["overall_order"] = order(0, len(h) - 1)
            ok = all(abs(p - spec["expected_order"]) <= spec["tolerance"]
                     for p in entry["orders"])
            entry["status"] = "PASS" if ok else "FAIL"
    return out


def compare(record, verified, floor):
    b, c = (record["engines"][n] for n in ENGINES)
    w = record["engines"].get("blood_wrapped")
    why = None
    if b["status"] != "PASS" or c["status"] != "PASS":
        why = "both engines must PASS"
    elif not verified:
        why = "Cast3M command is not the verified oracle"
    elif not w or w["status"] != "PASS":
        why = "no passing blood run under the wrapper"
    elif not (w["wall_ms"] and c["wall_ms"] and b["peak_rss_kib"]
              and c["peak_rss_kib"]):
        why = "a measurement is missing"
    if why:
        return {"available": False, "reason": why}
    diffs = [abs(b["values"][k] - c["values"][k]) / abs(c["values"][k])
             for k in b["values"]
             if k in c["values"] and c["values"][k]]
    rss = c["peak_rss_kib"]["median"]
    floored = not floor or rss <= 1.2 * floor["rss_kib"]
    return {"available": True,
            "wall_ratio_blood_over_cast3m":
                w["wall_ms"]["median"] / c["wall_ms"]["median"],
            "rss_ratio_blood_over_cast3m":
                None if floored else b["peak_rss_kib"]["median"] / rss,
            "max_rel_difference": max(diffs) if diffs else None}


# ------------------------------------------------------------------ setup

def setup_engines(blood_cmd, cast3m_cmd, time_bin):
    gnu = None
    if time_bin and os.access(time_bin, os.X_OK):
        probe = subprocess.run([time_bin, "--version"], capture_output=True,
                               text=True)
        if "GNU" in probe.stdout + probe.stderr:
            gnu = os.path.abspath(time_bin)
    direct = "gnu-time" if gnu else "wait4"
    engines = {}
    for name, cmd in (("blood", blood_cmd), ("cast3m", cast3m_cmd)):
        argv = suite.resolve(cmd)
        engines[name] = {"command": cmd, "argv": argv, "instrument": direct,
                         "time_bin": gnu}
    cast3m, blood = engines["cast3m"], engines["blood"]
    if suite.is_isolated_wrapper(cast3m["argv"]):
        cast3m["instrument"] = "wrapper"
        cast3m["pinned"] = suite.verified_launcher(oracle_manifest())
        if cast3m["pinned"] and blood["argv"] and len(blood["argv"]) == 1:
            engines["blood_wrapped"] = dict(
                blood, instrument="wrapper", launcher=blood["argv"][0],
                argv=cast3m["argv"][:1])
    return engines


def launch_floor(engine, repeats, timeout):
    """Time and RSS of /bin/true under the same instrument: what the numbers
    would be for an engine that does nothing."""
    if engine["argv"] is None:
        return None
    probe = dict(engine, argv=["/bin/true"])
    if engine["instrument"] == "wrapper":
        probe = dict(engine, argv=engine["argv"][:1], launcher="/bin/true")
    runs = [run_once(probe, b"", timeout) for _ in range(repeats + 1)][1:]
    walls = [r["wall_ms"] for r in runs if r["wall_ms"] is not None]
    rss = [r["rss_kib"] for r in runs if r["rss_kib"] is not None]
    if not walls or not rss:
        return None
    return {"wall_ms": statistics.median(walls),
            "rss_kib": statistics.median(rss)}


def contained_deck(manifest, name):
    """The deck's path: a regular file under the corpus root, reached through
    no symlink. Only lstat is used: opening a FIFO would block for ever.

    The root is this repository for a manifest inside it. Otherwise it is
    the manifest's directory, or the ancestor from which `name` leads there
    (the gibiane-corpus/v1 layout: corpus/bench/x.dgibi).
    """
    rel = pathlib.PurePosixPath(name)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"deck path must be relative, without '..': {name}")
    here = manifest.resolve().parent
    tail = rel.parent.parts
    if here.is_relative_to(ROOT.resolve()):
        root = ROOT.resolve()
    elif tail and here.parts[-len(tail):] == tail:
        root = here.parents[len(tail) - 1]
    else:
        root = here
    deck, mode = root, os.lstat(root).st_mode
    for part in rel.parts:
        deck = deck / part
        mode = os.lstat(deck).st_mode
        if stat.S_ISLNK(mode):
            raise ValueError(f"deck path goes through a symlink: {name}")
    if not stat.S_ISREG(mode):
        raise ValueError(f"deck is not a regular file: {name}")
    return deck


def load(path):
    """Cases with their verified deck bytes; SystemExit(2) on any mismatch."""
    try:
        cases, info = suite.load_manifest(path)
        if info["format"] != "gibiane-corpus/v1":
            raise ValueError("only gibiane-corpus/v1 manifests are supported")
        # Check every path before opening any of them.
        decks = [contained_deck(path, c["input"]) for c in cases]
        for c, deck in zip(cases, decks):
            c["deck"] = deck.read_bytes()
            if suite.sha256(c["deck"]) != c["sha256"]:
                raise ValueError(f"SHA256 mismatch for {c['input']}")
            if not c["quantities"]:
                raise ValueError(f"no reference quantities: {c['id']}")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"run_perf_bench: {exc}", file=sys.stderr)
        raise SystemExit(2)
    return cases, info


# ----------------------------------------------------------------- report

def fmt(v, spec=".3g"):
    return "-" if v is None else v if isinstance(v, str) else format(v, spec)


def markdown(report):
    eng = report["engines"]
    lines = [
        f"# Performance benchmark, {report['created']}", "",
        f"Commit `{report['git_commit']}`"
        f"{' (dirty)' if report['git_dirty'] else ''}. "
        f"{report['config']['repeats']} measured runs after "
        f"{report['config']['warmup']} warmup, on {report['host']['cpus']} "
        f"CPUs, load average {report['host']['loadavg_start'][0]:.1f} at "
        f"start and {report['host']['loadavg_end'][0]:.1f} at end.", ""]
    for name, e in eng.items():
        floor = e["launch_floor"]
        lines.append(
            f"- {name}: `{e['command']}`, instrument {e['instrument']}"
            + (f", doing nothing costs {floor['wall_ms']:.2f} ms and "
               f"{floor['rss_kib']:.0f} KiB" if floor else ""))
    if eng["cast3m"]["launcher_sha256"]:
        lines.append("- Cast3M launcher SHA256 "
                     f"`{eng['cast3m']['launcher_sha256']}`")
    else:
        lines.append("- No verified Cast3M run: nothing here is Cast3M "
                     "evidence.")
    if "wait4" in (e["instrument"] for e in eng.values()):
        lines.append("- **RSS is floored**: without GNU time it cannot go "
                     f"below {report['rss_floor_kib']} KiB.")
    lines += ["", "## Cases", "",
              "| case | DOFs total/free | h | engine | status | "
              "max rel. error | wall ms median (min / p95 / max) | "
              "peak RSS KiB median / max |",
              "|---|---|---|---|---|---|---|---|"]
    for c in report["cases"]:
        for name, r in c["engines"].items():
            w, m = r.get("wall_ms"), r.get("peak_rss_kib")
            lines.append("| {} | {}/{} | {} | {} | {} | {} | {} | {} |".format(
                c["id"], c["dofs"]["total"], c["dofs"]["free"],
                fmt(c["h"]), name, r["status"],
                fmt(r.get("max_rel_error")),
                f"{w['median']:.2f} ({w['min']:.2f} / {w['p95']:.2f} / "
                f"{w['max']:.2f})" if w else "-",
                f"{m['median']:.0f} / {m['max']:.0f}" if m else "-"))
    lines += ["", "## Mesh convergence", "",
              "| family | engine | status | quantity | orders | expected |",
              "|---|---|---|---|---|---|"]
    for v in report["convergence"]:
        lines.append("| {} | {} | {} | {} | {} | {} +/- {} |".format(
            v["family"], v["engine"], v["status"], v["quantity"],
            ", ".join(f"{p:.3f}" for p in v["orders"]) or v["reason"],
            v["expected_order"], v["tolerance"]))
    both = [c for c in report["cases"] if c["comparison"]["available"]]
    if both:
        lines += ["", "## Head to head (blood / Cast3M)", "",
                  "| case | wall | peak RSS | max value difference |",
                  "|---|---|---|---|"]
        for c in both:
            x = c["comparison"]
            lines.append("| {} | {} | {} | {} |".format(
                c["id"], fmt(x["wall_ratio_blood_over_cast3m"]),
                fmt(x["rss_ratio_blood_over_cast3m"]),
                fmt(x["max_rel_difference"])))
    notes = {}
    for c in report["cases"]:
        for n, r in c["engines"].items():
            for t in r["notes"][:3] + r.get("warnings", []):
                notes.setdefault((n, t), []).append(c["id"])
    if notes:
        lines += ["", "## Notes", ""]
        lines += [f"- {n}: {t} ({', '.join(ids)})"
                  for (n, t), ids in notes.items()]
    lines += ["", "Wall time covers process start, meshing, assembly, solve "
              "and output. Compare it with the do-nothing cost above before "
              "reading anything into a small case. Families without a "
              "convergence row are exact at the nodes, so their error has no "
              "mesh order.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--manifest", type=pathlib.Path,
                    default=ROOT / "corpus/bench/manifest.json")
    ap.add_argument("--blood", default=os.environ.get(
        "GIBIANE_BLOOD_CMD", str(ROOT / "build/gibiane-blood")))
    ap.add_argument("--cast3m", default=os.environ.get(
        "CAST3M_CMD", str(suite.WRAPPER)))
    ap.add_argument("--out-dir", type=pathlib.Path, required=True)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=300,
                    help="seconds per run")
    ap.add_argument("--time-bin", default="/usr/bin/time",
                    help="GNU time; empty to force the wait4 fallback")
    a = ap.parse_args(argv)
    if a.repeats < 1 or a.warmup < 0 or not 0 < a.timeout < math.inf:
        ap.error("need --repeats >= 1, --warmup >= 0 and a finite --timeout")
    out = a.out_dir
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        ap.error(f"--out-dir is not an empty directory: {out}")

    cases, manifest = load(a.manifest)
    engines = setup_engines(a.blood, a.cast3m, a.time_bin)
    out.mkdir(parents=True, exist_ok=True)
    load_start = os.getloadavg()
    floors = {n: launch_floor(e, a.repeats, a.timeout)
              for n, e in engines.items()}
    # What a Python parent hands to a wait4 child.
    with tempfile.TemporaryDirectory(prefix="gibperf-") as d:
        rss_floor = spawn(["/bin/true"], pathlib.Path(d), 30)["ru_maxrss"]

    records, shas, untrusted, blocked = [], [], False, False
    for case in cases:
        runs = bench_case(case, engines, a.repeats, a.warmup, a.timeout)
        record = {k: case.get(k) for k in ("id", "family", "mesh", "h",
                                           "dofs")}
        record["input_sha256"] = case["sha256"]
        record["engines"] = {n: engine_record(engines[n], runs[n])
                             for n in engines}
        records.append(record)
        cast3m_runs = runs["cast3m"]
        shas += [r.get("launcher_sha256") for r in cast3m_runs
                 if not r["blocked"]]
        untrusted |= any(r.get("untrusted") for r in cast3m_runs)
        blocked |= any(r["blocked"]
                       or r["exit_code"] in suite.UNAVAILABLE_CODES
                       for r in cast3m_runs)
        print(case["id"], " ".join(
            f"{n}={record['engines'][n]['status']}" for n in engines),
            flush=True)

    # One hash, vouched for by the wrapper on every executed Cast3M run.
    verified = (shas[0] if engines["cast3m"]["instrument"] == "wrapper"
                and not untrusted and not blocked and shas
                and len(set(shas)) == 1 else None)
    for record in records:
        record["comparison"] = compare(record, verified is not None,
                                       floors["cast3m"])
    orders = convergence(cases, records)
    statuses = ([r["status"] for c in records for r in c["engines"].values()]
                + [v["status"] for v in orders])
    report = {
        "schema": SCHEMA,
        "created": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "git_commit": suite.git("rev-parse", "HEAD"),
        "git_dirty": bool(suite.git("status", "--porcelain")),
        "host": {"platform": platform.platform(), "cpus": os.cpu_count(),
                 "loadavg_start": load_start,
                 "loadavg_end": os.getloadavg()},
        "config": {"repeats": a.repeats, "warmup": a.warmup,
                   "timeout_s": a.timeout},
        "manifest": manifest,
        "oracle_verified": bool(verified),
        "rss_floor_kib": rss_floor,
        "engines": {
            n: {"command": e["command"], "instrument": e["instrument"],
                "rss_method": {
                    "gnu-time": "GNU time %M (wait4 on the engine)",
                    "wait4": "os.wait4 ru_maxrss, floored by this process",
                    "wrapper": "GNU time -v inside run_cast3m_isolated.sh",
                }[e["instrument"]],
                "available": e["argv"] is not None,
                "program_sha256": suite.sha256(pathlib.Path(
                    e.get("launcher") or e["argv"][0]).read_bytes())
                if e["argv"] else None,
                "launch_floor": floors[n]}
            for n, e in engines.items()},
        "cases": records,
        "convergence": orders,
        "totals": {s: statuses.count(s)
                   for s in ("PASS", "FAIL", "BLOCKED", "NOT_APPLICABLE")},
    }
    report["engines"]["cast3m"]["launcher_sha256"] = verified
    (out / "bench.json").write_text(json.dumps(
        suite.strict(report), indent=2, allow_nan=False) + "\n")
    (out / "bench_report.md").write_text(markdown(report))
    print("report:", out / "bench_report.md")
    return 1 if "FAIL" in statuses else 2 if "BLOCKED" in statuses else 0


if __name__ == "__main__":
    sys.exit(main())
