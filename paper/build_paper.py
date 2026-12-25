#!/usr/bin/env python3
"""Build the self-contained French paper.html from repository artifacts.

  python3 paper/build_paper.py [--root REPO] [--out paper/paper.html]
                               [--holdout-run evidence/.../summary.json]

Every number in the paper is read from, or computed from, a file under --root.
Anything absent renders as BLOQUÉ or NON MESURÉ. Cast3M figures are shown only
when oracle/oracle-manifest.json proves a real installation. The output depends
only on those files and git, so rebuilding gives the same bytes.
"""
import argparse
import datetime
import hashlib
import html
import importlib.util
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse

BLOCKED, UNMEASURED = "BLOQUÉ", "NON MESURÉ"
KEYS = ("blood_vs_analytical", "cast3m_vs_analytical", "blood_vs_cast3m")
STATUSES = ("passed", "failed", "blocked", "untested", "excluded")
STATUS_FR = {"passed": "validé", "failed": "en échec", "blocked": "bloqué",
             "untested": "non testé", "excluded": "exclu"}
FILL = {"passed": "#0aac23", "failed": "#dc3c3d", "blocked": "#fbb315",
        "untested": "#c2c2c2", "excluded": "#666666"}
ENGINES = (("blood", "gibiane-blood", "#2a78d6"),
           ("cast3m", "Cast3M", "#eb6834"))
MIN_REPEATS = 3
# Paths whose changes do not make recorded evidence stale.
NON_CODE = ("evidence/", "paper/", "reviews/", "inventory/", "tests/")
REPO_MANIFESTS = ("corpus/manifest.json", "corpus/extended/manifest.json",
                  "corpus/advanced/manifest.json", "corpus/wave56/manifest.json")
# In-repository record of the read-only shared corpus-v1 manifest.
SHARED_RECORD = "corpus/shared_corpus_manifest.json"
THIRD_PARTY = "corpus/third_party/manifest.json"
# The increment 4 holdout set. Its cases are reported apart and enter no total.
HOLDOUT_MANIFEST = "corpus/holdout_inc4/manifest.json"
HOLDOUT_DIR = "corpus/holdout_inc4/"
# The run recorded before increment 4. Pinned, so that a later or altered run
# can never take its place; its fingerprints are still checked.
HOLDOUT_BASELINE = ("evidence/holdout-inc4/20261224T201304Z-tl8imbco/"
                    "summary.json")
# The run shown beside it unless --holdout-run names another one.
HOLDOUT_CURRENT = "evidence/m5-holdout/summary.json"
# Milestone 5 records that no harness summary holds.
M5_TESTS = "evidence/m5-tests/tests.json"
M5_DEM = "evidence/m5-dem3/dem3.json"
# The sweep of increment 4, to say which real deck has started to run since.
SWEEP_BEFORE = "evidence/sweep-inc4/third_party_sweep.json"
LAJE = "tp_zenodo_16934400_laje_iii_sbpec"
SOLVER_NOTE = "evidence/wave6a-solver/README.md"
# Above this load average, the benchmark timings are only indicative.
BUSY_LOAD = 1
# Diagnostics an engine gives for anything it does not know. They say nothing
# about the rule a negative deck tests.
GENERIC_REFUSALS = ("[OPERATEUR INCONNU]", "[NON SUPPORTE]")
NOT_PROBING = "NON PROBANT"
FAMILIES = {"axis": "MODE AXIS", "timo": "TIMO", "ortho": "ORTHOTROPE",
            "coq4": "COQ4", "rela": "RELA", "maxi": "BLOQ 'MAXI'"}
# Sweep statuses of tiers 2 and 3, the first of each being the only success.
PARSE_FR = {"PASS": "analysé sans erreur", "FAIL": "en échec",
            "UNSUPPORTED_FLAG": "option non prise en charge",
            "TIMEOUT": "expiré", "CRASH": "plantage"}
EXEC_FR = {"EXECUTED_NO_ERROR": "exécuté sans erreur",
           "GIBIANE_ERROR": "erreur Gibiane",
           "NONZERO_EXIT": "code de retour non nul",
           "TIMEOUT": "expiré", "CRASH": "plantage"}
SWEEP_TIERS = (("tier_2_syntax_parse", PARSE_FR),
               ("tier_3_execution", EXEC_FR))
BENCH_SCHEMA = "gibiane-perf-bench/v1"
BENCH_MANIFEST = "corpus/bench/manifest.json"
# Below this relative error, print rounding hides the mesh order (the value
# scripts/run_perf_bench.py uses).
PRINT_FLOOR = 1e-5
# Timings, sizes and counts outside this range are not measurements, and the
# extremes of a float overflow the chart's log scales.
PLAUSIBLE = (1e-6, 1e12)
# Validated categorical slots; the marker shape carries identity too.
SERIES = (("#2a78d6", "circle"), ("#eb6834", "square"),
          ("#1baf7a", "triangle"), ("#4a3aa7", "diamond"))


def load_harness():
    """The harness next to this script, whose rules judge the holdout runs.
    It is imported, not copied, so that the two cannot disagree."""
    path = pathlib.Path(__file__).resolve().parents[1] / "harness/run_suite.py"
    spec = importlib.util.spec_from_file_location("run_suite", path)
    module = importlib.util.module_from_spec(spec)
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


HARNESS = load_harness()


def esc(x):
    # A lone surrogate from a JSON string cannot be written as UTF-8.
    safe = str(x).encode("utf-8", "replace").decode("utf-8")
    return html.escape(safe, quote=True)


def finite(x):
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:  # an integer too large for a float
        return False


def num(x, digits=4):
    """HTML-safe rendering of a value read from an artifact."""
    if x is None:
        return UNMEASURED
    return f"{x:.{digits}g}" if finite(x) else esc(x)


def tag(word):
    cls = {"PASS": "ok", "FAIL": "ko", BLOCKED: "bl", UNMEASURED: "nm"}
    return f'<span class="tag {cls.get(word, "nm")}">{esc(word)}</span>'


def table(head, rows, cls=""):
    """head: plain strings. rows: lists of HTML fragments."""
    out = [f'<div class="scroll"><table class="{cls}"><thead><tr>']
    out += [f"<th>{esc(h)}</th>" for h in head]
    out.append("</tr></thead><tbody>")
    for r in rows:
        out.append("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


# ---------------------------------------------------------------- loading

class Repo:
    def __init__(self, root, out):
        self.root, self.out = root.resolve(), out.resolve()
        self.anomalies = []
        self.hashes = {}
        self.facts = {}  # counts a section has judged, for the summary

    def read(self, rel):
        path = self.root / rel
        if not path.is_file():
            return None
        data = path.read_bytes()
        self.hashes[str(rel)] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8", "replace")

    def json(self, rel):
        text = self.read(rel)
        if text is None:
            return None
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            self.anomalies.append(f"{rel} : JSON illisible ({exc})")
            return None
        if not isinstance(data, dict):
            self.anomalies.append(f"{rel} : un objet JSON était attendu")
            return None
        return data

    def link(self, rel, label=None):
        href = os.path.relpath(self.root / rel, self.out.parent)
        return (f'<a href="{esc(urllib.parse.quote(href))}">'
                f"{esc(label or rel)}</a>")

    def git(self, *args):
        p = subprocess.run(["git", "-C", str(self.root), *args],
                           capture_output=True, text=True)
        return p.stdout.rstrip() if p.returncode == 0 else None

    def git_meta(self):
        # Only trust git when --root is itself the top of a work tree.
        top = self.git("rev-parse", "--show-toplevel")
        if not top or pathlib.Path(top).resolve() != self.root:
            return {"commit": None, "branch": None, "dirty": None,
                    "date": None, "files": []}
        args = ["status", "--porcelain", "--untracked-files=all"]
        if self.out.is_relative_to(self.root):
            args += ["--", ".",
                     f":(exclude){self.out.relative_to(self.root).as_posix()}"]
        status = self.git(*args)
        return {"commit": self.git("rev-parse", "HEAD"),
                "branch": self.git("rev-parse", "--abbrev-ref", "HEAD"),
                "dirty": None if status is None else bool(status),
                "date": self.git("log", "-1", "--format=%cI"),
                "files": (self.git("ls-files") or "").splitlines()}


def oracle_state(repo):
    """(verified, manifest, reason). Verified needs version and both hashes."""
    m = repo.json("oracle/oracle-manifest.json")
    if m is None:
        return False, None, "aucun manifeste oracle/oracle-manifest.json lisible"
    if str(m.get("status", "")).upper() == "BLOCKED":
        return False, m, str(m.get("reason", "manifeste marqué BLOCKED"))
    bad = [k for k in ("archive_sha256", "launcher_sha256")
           if not re.fullmatch(r"[0-9a-f]{64}", str(m.get(k, "")))]
    if str(m.get("version", "unknown")) in ("", "unknown"):
        bad.append("version")
    if bad:
        return False, m, "manifeste incomplet : " + ", ".join(bad)
    return True, m, ""


def load_run(repo, path, verified, oracle):
    """One evidence summary with untrusted Cast3M data cut, or None."""
    rel = path.relative_to(repo.root).as_posix()
    data = repo.json(rel)
    if data is None:
        return None
    if (data.get("schema") != "gibiane-evidence/v1"
            or not isinstance(data.get("cases"), list)):
        repo.anomalies.append(f"{rel} : schéma de preuve non reconnu")
        return None
    installed = instant((oracle or {}).get("installed_at"))
    created = instant(data.get("created"))
    trusted = bool(
        verified and created and installed and created >= installed)
    # The run must name the very launcher the oracle manifest records.
    engine = (data.get("engines") or {}).get("cast3m") or {}
    named = [x for x in (engine.get("launcher_sha256"),
                         data.get("oracle_launcher_sha256")) if x]
    if trusted and set(named) != {oracle["launcher_sha256"]}:
        trusted = False
        data["_rejected"] = "différente du manifeste" if named else "absente"
    tiers = data.get("proof_tiers")
    if isinstance(tiers, dict):
        compared = tiers.get("cast3m_numerical_comparison")
        if (isinstance(compared, dict)
                and compared.get("oracle_verified", True) is not True):
            trusted = False
    data["_rel"], data["_oracle"] = rel, trusted
    return data


def load_runs(repo, verified, oracle):
    """All evidence summaries, oldest first."""
    runs = [load_run(repo, path, verified, oracle)
            for path in sorted((repo.root / "evidence").rglob("summary.json"))]
    return sorted((r for r in runs if r),
                  key=lambda r: str(r.get("created", "")))


def is_holdout(case, ids):
    return (str(case.get("manifest", "")).startswith(HOLDOUT_DIR)
            or case.get("id") in ids)


def without_holdout(runs, ids):
    """The runs as every section but the holdout one sees them."""
    out = []
    for run in runs:
        kept = [c for c in run["cases"] if not is_holdout(c, ids)]
        if len(kept) == len(run["cases"]):
            out.append(run)
        elif kept:
            # _all_cases: proof_tiers claims cover the whole run.
            out.append(dict(run, cases=kept, _all_cases=run["cases"]))
    return out


def executed(case, engine):
    rs = case.get("runs", {}).get(engine) or []
    return rs if rs and all(r.get("executed") for r in rs) else []


def clean(case, engine):
    """Every repeat ran without any problem visible in its record."""
    rs = executed(case, engine)
    return bool(rs) and all(
        r.get("exit_code") == 0 and not r.get("errors")
        and not r.get("timed_out") and not r.get("duplicates")
        and r.get("end_marker") is not False for r in rs)


def current(run, case):
    """The record was produced from today's manifest and input."""
    spec = case.get("_spec") or {}
    source = spec.get("_manifest_sha256")
    return bool(
        source
        and (case.get("manifest_sha256")
             or run.get("manifest_sha256")) == source
        and case.get("input_sha256") == spec.get("sha256"))


def measured(case, engine):
    """Every repeat holds finite values, one for each expected quantity."""
    spec = case.get("_spec") or {}
    expected = set(spec.get("quantities") or {})
    needs_values = bool(expected) or not spec.get("expect_error")
    for r in executed(case, engine):
        values = r.get("values") or {}
        if ((needs_values and not values) or not expected <= set(values)
                or not all(finite(v) for v in values.values())):
            return False
    return True


def case_status(run, case, key):
    status = case.get("status", {}).get(key)
    needs_cast3m = key != "blood_vs_analytical"
    if needs_cast3m and not (run["_oracle"] and executed(case, "cast3m")):
        return BLOCKED
    if key != "cast3m_vs_analytical" and not executed(case, "blood"):
        return "FAIL" if status == "FAIL" else UNMEASURED
    used = {"blood_vs_analytical": ("blood",),
            "cast3m_vs_analytical": ("cast3m",),
            "blood_vs_cast3m": ("blood", "cast3m")}[key]
    if status == "PASS" and not all(measured(case, e) for e in used):
        return "FAIL"
    return {"PASS": "PASS", "FAIL": "FAIL", "BLOCKED": BLOCKED}.get(
        status, UNMEASURED)


def load_corpus(repo):
    """(manifests, specs). Specs are keyed by the harness case id, in order.

    Each spec carries the SHA256 of the manifest the harness would have loaded:
    the file itself, or for corpus-v1 the external one the record names.
    """
    manifests, specs = [], {}

    def add(rel, sha, cases, rationale, ids):
        manifests.append({"rel": rel, "sha": sha, "rationale": rationale,
                          "cases": cases})
        for cid, case in zip(ids, cases):
            if cid in specs:
                repo.anomalies.append(f"{rel} : identifiant en double {cid}")
            else:
                specs[cid] = dict(case, _manifest_sha256=sha)

    for rel in REPO_MANIFESTS:
        m = repo.json(rel)
        if m is not None:
            cases = m.get("cases", [])
            add(rel, repo.hashes[rel], cases, m.get("tolerance_rationale", ""),
                [c["id"] for c in cases])
    record = repo.json(SHARED_RECORD)
    if record is not None:
        shared = record.get("corpus") or {}
        sha = next((f.get("sha256") for f in record.get("files", [])
                    if f.get("path") == "manifest.json"), None)
        cases = [dict(c, quantities=c.get("references", {}))
                 for c in shared.get("cases", [])]
        # Same rule as harness/run_suite.py: qualify only a reused repo id.
        taken = set(specs)
        ids = [("corpus-v1." if c["id"] in taken else "") + c["id"]
               for c in cases]
        add(SHARED_RECORD, sha, [dict(c, id=i) for c, i in zip(cases, ids)],
            shared.get("comparison_rule", ""), ids)
    return manifests, specs


def latest_cases(runs, spec):
    """For each case id, its most recent record. Manifest order first."""
    last = {}
    repo_ids = {i for i in spec if not i.startswith("corpus-v1.")}
    for run in runs:
        for case in run["cases"]:
            cid = case["id"]
            # A run of the shared manifest alone does not prefix its ids.
            if (case.get("format") == "corpus-v1" and cid in repo_ids
                    and "corpus-v1." + cid in spec):
                cid = "corpus-v1." + cid
            case["_spec"] = spec.get(cid)
            last[cid] = (run, case)
    out = []
    for cid in list(spec) + [c for c in last if c not in spec]:
        run, case = last.get(cid, (None, None))
        fresh = bool(case and current(run, case))
        out.append({"id": cid, "spec": spec.get(cid), "run": run,
                    "case": case, "fresh": fresh})
    return out


def unmeasured_passes(repo, cases):
    for e in cases:
        run, case = e["run"], e["case"]
        if case and any(case.get("status", {}).get(k) == "PASS"
                        and case_status(run, case, k) == "FAIL" for k in KEYS):
            repo.anomalies.append(
                f"{run['_rel']} : cas {e['id']} déclaré PASS sans mesure "
                "finie pour chaque grandeur et répétition, reclassé FAIL")


def has_evidence(repo, value):
    """Every referenced path is a non-empty file inside the repository."""
    paths = value if isinstance(value, list) else [value]
    for rel in paths:
        if not isinstance(rel, str) or not rel:
            return False
        try:
            path = (repo.root / rel).resolve()
            if not (path.is_relative_to(repo.root) and path.is_file()
                    and path.stat().st_size):
                return False
        except (OSError, ValueError):
            return False
    return bool(paths)


def from_trusted_runs(repo, value, runs):
    """No cited file belongs to a run whose Cast3M data was rejected."""
    trusted = {r["_rel"] for r in runs if r["_oracle"]}
    for rel in value if isinstance(value, list) else [value]:
        path = (repo.root / rel).resolve()
        for folder in path.parents:
            if folder == repo.root:
                break
            summary = folder / "summary.json"
            if summary.is_file():
                if summary.relative_to(repo.root).as_posix() not in trusted:
                    return False
                break
    return True


def coverage(repo, verified, runs):
    data = repo.json("inventory/gibiane_coverage.json")
    if data is None:
        return None, []
    domains = []
    for d in data.get("domains", []):
        counts = dict.fromkeys(STATUSES, 0)
        for item in d.get("items", []):
            status, where = item.get("status"), f"{d['id']}/{item.get('name')}"
            if status not in STATUSES:
                repo.anomalies.append(f"{where} : statut inconnu {status!r}, "
                                      "compté non testé")
                status = "untested"
            if status == "passed" and not (
                    verified and has_evidence(repo, item.get("evidence"))):
                repo.anomalies.append(
                    f"{where} : déclaré validé sans oracle vérifié ou sans "
                    "preuve, reclassé bloqué")
                status = "blocked"
            if status == "passed" and not from_trusted_runs(
                    repo, item["evidence"], runs):
                repo.anomalies.append(
                    f"{where} : preuve issue d'une exécution sans lanceur "
                    "Cast3M vérifié, reclassé bloqué")
                status = "blocked"
            counts[status] += 1
        domains.append((d.get("title", d["id"]), counts))
    return data, domains


def reviews(repo):
    out = []
    for path in sorted((repo.root / "reviews").rglob("*")):
        if path.suffix not in (".md", ".json", ".txt") or not path.is_file():
            continue
        if path.name.lower() == "readme.md":
            continue
        rel = path.relative_to(repo.root).as_posix()
        text = repo.read(rel)
        found = [v.strip(" .,\r*`\"_") for v in re.findall(
            r'^\W*verdict\W*[:=]\W*(.+)', text, re.I | re.M)]
        out.append({"rel": rel, "astra": "gpt-6.3-astra" in text,
                    "verdicts": found})
    return out


def final_review_ok(revs):
    """Only reviews/FINAL_REVIEW.md can open the final gate."""
    return any(
        r["rel"] == "reviews/FINAL_REVIEW.md" and r["astra"]
        and r["verdicts"]
        and all(v.lower() in ("approve", "approved") for v in r["verdicts"])
        for r in revs)


def fully_repeated(run, case):
    """Both engines ran the recorded number of repeats, at least the minimum."""
    n = run.get("repeats", 0)
    return n >= MIN_REPEATS and all(
        len(executed(case, engine)) == n for engine in ("blood", "cast3m"))


def open_points(repo, git, verified, cov, domains, cases, pin, revs):
    """Why this is not a final delivery. Empty list: it is."""
    why = []
    if not verified:
        why.append("oracle Cast3M non vérifié")
    if pin is None:
        why.append("version de Blood non épinglée")
    if git["commit"] is None or git["dirty"] is not False:
        why.append("arbre git absent ou modifié au moment de la génération")
    if cov is None:
        why.append("inventaire de couverture absent")
    else:
        left = sum(c[s] for _, c in domains
                   for s in ("failed", "blocked", "untested"))
        if left or not domains:
            why.append(f"{left} éléments d'inventaire non validés")
    if not cases:
        why.append("aucun corpus ni aucune preuve d'exécution")
    bad = [c["id"] for c in cases if not (
        c["fresh"] and all(case_status(c["run"], c["case"], k) == "PASS"
                           for k in KEYS)
        and c["run"].get("git_dirty") is False
        and fully_repeated(c["run"], c["case"]))]
    if bad:
        why.append(f"{len(bad)} cas sans preuve complète, à jour, propre et "
                   f"répétée au moins {MIN_REPEATS} fois")
    commits = {c["run"].get("git_commit") for c in cases if c["run"]}
    if len(commits) > 1:
        why.append("les preuves proviennent de plusieurs commits")
    elif commits and git["commit"]:
        changed = repo.git("diff", "--name-only", commits.pop(), git["commit"])
        if changed is None or any(
                not f.startswith(NON_CODE) and not f.endswith(".md")
                for f in changed.splitlines()):
            why.append("le code a changé depuis les preuves")
    if not final_review_ok(revs):
        why.append("pas de reviews/FINAL_REVIEW.md favorable de gpt-6.3-astra")
    if repo.anomalies:
        why.append(f"{len(repo.anomalies)} anomalie(s) dans les artefacts")
    return why


# ---------------------------------------------------------------- figures

def svg(width, height, title, body):
    return (f'<svg viewBox="0 0 {width} {height:.0f}" role="img" '
            f'aria-label="{esc(title)}"><title>{esc(title)}</title>'
            f'{"".join(body)}</svg>')


def text(x, y, s, anchor="start", cls=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
            f'class="{cls}">{esc(s)}</text>')


def rect(x, y, w, h, fill, tip):
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" '
            f'height="{h}" fill="{fill}"><title>{esc(tip)}</title></rect>')


def line(x1, y1, x2, y2, cls="grid"):
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'class="{cls}"/>')


def legend(entries):
    return '<p class="legend">' + "".join(
        f'<span><i style="background:{fill}"></i>{esc(label)}</span>'
        for label, fill in entries) + "</p>"


def coverage_figure(domains):
    body, y = [], 6
    for title, c in domains:
        total = sum(c.values())
        x = 230.0
        body.append(text(222, y + 12, title, "end"))
        for s in STATUSES:
            if c[s]:
                w = 440 * c[s] / total
                body.append(rect(x, y, w - 2 if w > 3 else w, 16, FILL[s],
                                 f"{title} : {c[s]} {STATUS_FR[s]} / {total}"))
                x += w
        body.append(text(678, y + 12, f"{c['passed']}/{total}"))
        y += 24
    return (legend((STATUS_FR[s], FILL[s]) for s in STATUSES)
            + svg(740, y, "Couverture par domaine, en proportion", body))


def error_figure(points):
    """points: (row label, series index, relative error)."""
    if not points:
        return f"<p>{tag(UNMEASURED)} Aucune erreur relative à tracer.</p>"
    positive = [e for _, _, e in points if e > 0]
    lo = math.floor(math.log10(min(positive))) if positive else -16
    hi = math.ceil(math.log10(max(positive))) if positive else 0
    hi = max(hi, lo + 1)
    left, zero, x0, x1 = 300, 318, 345, 720

    def xpos(e):
        if e == 0:
            return zero
        return x0 + (x1 - x0) * (math.log10(e) - lo) / (hi - lo)

    rows = list(dict.fromkeys(label for label, _, _ in points))
    bottom = 8 + 20 * len(rows)
    body = [line(zero, 4, zero, bottom), text(zero, bottom + 14, "0", "middle")]
    step = max(1, (hi - lo) // 8)
    for p in range(lo, hi + 1, step):
        x = xpos(10.0 ** p)
        body += [line(x, 4, x, bottom),
                 text(x, bottom + 14, f"1e{p}", "middle")]
    for i, label in enumerate(rows):
        y = 16 + 20 * i
        body.append(text(left, y + 4, label, "end"))
        for name, series, err in points:
            if name != label:
                continue
            _, engine, colour = ENGINES[series]
            versus = "analytique" if series == 0 else "Cast3M"
            cy = y - 4 if series == 0 else y + 4
            body.append(
                f'<circle cx="{xpos(err):.1f}" cy="{cy}" r="4" '
                f'fill="{colour}" class="dot"><title>'
                f"{esc(label)}, Blood / {versus} : {num(err)}</title></circle>")
    body.append(text((x0 + x1) / 2, bottom + 30,
                     "erreur relative maximale (échelle log)", "middle"))
    return (legend([("Blood / analytique", ENGINES[0][2]),
                    ("Blood / Cast3M", ENGINES[1][2])])
            + svg(740, bottom + 36, "Erreurs relatives, échelle log", body))


def bar_figure(title, unit, rows, scale=1.0):
    """rows: (case id, series index, stats dict)."""
    if not rows:
        return f"<p>{tag(UNMEASURED)} {esc(title)} : aucune mesure.</p>"
    top = max(s["max"] for _, _, s in rows) * scale or 1.0
    body, y, previous = [], 6, None
    for cid, series, s in rows:
        if previous not in (None, cid):
            y += 8
        _, name, colour = ENGINES[series]
        med, low, high = (s[k] * scale for k in ("median", "min", "max"))
        px = lambda v: 210 + 420 * v / top
        if cid != previous:
            body.append(text(202, y + 10, cid, "end"))
        body += [rect(210, y, px(med) - 210, 12, colour,
                      f"{cid}, {name} : médiane {num(med)} {unit}, "
                      f"min {num(low)}, max {num(high)}, n={s['n']}"),
                 line(px(low), y + 6, px(high), y + 6, "whisker"),
                 line(px(low), y + 2, px(low), y + 10, "whisker"),
                 line(px(high), y + 2, px(high), y + 10, "whisker"),
                 text(px(high) + 6, y + 10, f"{num(med)} {unit}")]
        y, previous = y + 14, cid
    return (legend((n, c) for _, n, c in ENGINES)
            + svg(740, y + 6, title, body))


# ---------------------------------------------------------------- sections

def errors_for(entry, label):
    """(blood value, blood-analytic worst, cast3m value, blood-cast3m worst).

    Worst case over repeats. Each part is None when it was not measured.
    """
    run, case = entry["run"], entry["case"]
    ref = entry["spec"]["quantities"][label]["value"]
    blood = [(r.get("values") or {}).get(label) for r in executed(case, "blood")]
    cast = [(r.get("values") or {}).get(label) for r in executed(case, "cast3m")
            ] if run["_oracle"] else []

    def worst(pairs):
        """(largest absolute, largest relative), each over all repeats."""
        if not pairs or not all(finite(a) and finite(b) for a, b in pairs):
            return None
        return (max(abs(a - b) for a, b in pairs),
                max(abs(a - b) / abs(b) for a, b in pairs)
                if all(b for _, b in pairs) else None)

    return (blood[0] if blood else None,
            worst([(v, ref) for v in blood]),
            cast[0] if cast else None,
            worst(list(zip(blood, cast)))
            if len(blood) == len(cast) else None)


def results_section(repo, cases, verified):
    out, status_rows, rows, points = [], [], [], []
    for e in cases:
        if e["case"] is None:
            status_rows.append([esc(e["id"]), tag(UNMEASURED),
                                tag(BLOCKED), tag(BLOCKED), "", UNMEASURED])
            continue
        run, case = e["run"], e["case"]
        stats = [case_status(run, case, k) for k in KEYS]
        if not e["fresh"]:
            stats = [BLOCKED if s == BLOCKED else UNMEASURED for s in stats]
        notes = []
        for key, shown in zip(KEYS, stats):
            if shown == "FAIL":
                notes += case.get("notes", {}).get(key, [])
        if not e["fresh"]:
            notes.append("preuve périmée ou hors manifeste")
        status_rows.append(
            [esc(e["id"])] + [tag(s) for s in stats]
            + ["<br>".join(esc(n) for n in dict.fromkeys(notes)),
               repo.link(run["_rel"],
                         str(run.get("git_commit", "?"))[:10])])
        if not e["fresh"]:
            continue
        for label, spec in e["spec"].get("quantities", {}).items():
            value, ana, cast, diff = errors_for(e, label)
            missing = BLOCKED if not (run["_oracle"]
                                      and executed(case, "cast3m")
                                      ) else UNMEASURED
            rows.append([
                esc(e["id"]), esc(label.removeprefix("RESULT_")),
                esc(spec.get("unit", "")), num(spec["value"], 8),
                num(value, 8), num(ana and ana[0]), num(ana and ana[1]),
                tag(missing) if cast is None else num(cast, 8),
                tag(missing) if diff is None else num(diff[0]),
                tag(missing) if diff is None else num(diff[1])])
            name = f"{e['id']} {label.removeprefix('RESULT_')}"
            for series, err in enumerate((ana, diff)):
                if err and err[1] is not None:
                    points.append((name, series, err[1]))
    if not verified:
        out.append(f'<p class="banner">{tag(BLOCKED)} Aucune comparaison '
                   "différentielle avec Cast3M : l'oracle n'est pas "
                   "vérifié. Aucune valeur Cast3M n'est publiée.</p>")
    for run in {e["run"]["_rel"]: e["run"] for e in cases
                if e["run"] and e["run"].get("_rejected")}.values():
        out.append(f"<p>{tag(BLOCKED)} {repo.link(run['_rel'])} : empreinte "
                   f"du lanceur Cast3M {run['_rejected']}, données Cast3M "
                   "écartées.</p>")
    if not cases:
        out.append(f"<p>{tag(UNMEASURED)} Aucun cas ni aucune preuve.</p>")
        return "".join(out)
    out.append("<h3>Statut par cas (dernière exécution de chaque cas)</h3>")
    out.append(table(["cas", "Blood / analytique", "Cast3M / analytique",
                      "Blood / Cast3M", "motifs d'échec", "preuve (commit)"],
                     status_rows))
    out.append("<h3>Écarts absolus et relatifs (pire répétition)</h3>")
    if rows:
        out.append(table(["cas", "grandeur", "unité", "analytique", "Blood",
                          "écart abs.", "écart rel.", "Cast3M",
                          "abs. Blood−Cast3M", "rel. Blood−Cast3M"],
                         rows, "num"))
    else:
        out.append(f"<p>{tag(UNMEASURED)} Aucune valeur exploitable.</p>")
    out.append(error_figure(points))
    return "".join(out)


def performance_section(cases):
    rows, times, memory, floors = [], [], [], set()
    for e in cases:
        for series, (engine, name, _) in enumerate(ENGINES):
            case, run = e["case"], e["run"]
            bench = None
            if case and executed(case, engine) and (
                    engine == "blood" or run["_oracle"]):
                bench = case.get("bench", {}).get(engine)
            if not bench:
                missing = BLOCKED if engine == "cast3m" else UNMEASURED
                rows.append([esc(e["id"]), name] + [tag(missing)] * 8)
                continue
            wall, rss = bench["wall_s"], bench["peak_rss_kib"]
            floor = run.get("rss_floor_kib")
            floors.add(floor)
            at_floor = floor and rss["median"] <= 1.05 * floor
            key = KEYS[0] if engine == "blood" else KEYS[1]
            rows.append([
                esc(e["id"]), name, tag(case_status(run, case, key)),
                esc(wall["n"]), num(wall["median"]), num(wall["iqr"]),
                f"{num(wall['min'])} / {num(wall['max'])}",
                num(rss["median"] / 1024)
                + (" (au plancher)" if at_floor else ""),
                num(rss["max"] / 1024),
                num(floor / 1024 if floor else None)])
            times.append((e["id"], series, wall))
            memory.append((e["id"], series, rss))
    if not rows:
        return f"<p>{tag(UNMEASURED)} Aucune mesure de performance.</p>"
    notes = sorted({e["run"].get("measurement_notes", "") for e in cases
                    if e["run"]})
    return (
        "<p>Les deux moteurs d'un même cas sont mesurés dans la même "
        "exécution du harnais. Un temps associé à un statut autre que PASS "
        "ne décrit pas un calcul correct.</p>"
        + table(["cas", "moteur", "exactitude", "n", "médiane (s)", "IQR (s)",
                 "min / max (s)", "RSS crête médian (Mio)", "max (Mio)",
                 "plancher (Mio)"], rows, "num")
        + "<h3>Temps mur (médiane, moustaches min–max)</h3>"
        + bar_figure("Temps mur", "s", times)
        + "<h3>Mémoire résidente de crête (médiane, moustaches min–max)</h3>"
        + bar_figure("Mémoire de crête", "Mio", memory, 1 / 1024)
        + "".join(f'<p class="note">Note du harnais : {esc(n)}</p>'
                  for n in notes if n))


def mapping(x):
    return x if isinstance(x, dict) else {}


def positive(x):
    """A plausible timing, size or count, else None."""
    low, high = PLAUSIBLE
    return x if finite(x) and low <= x <= high else None


def instant(value):
    """A timezone-aware ISO 8601 time, else None."""
    try:
        when = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return when if when.utcoffset() is not None else None


def run_failure(record, runs):
    """Why the record does not show `runs` successful executions, or None."""
    codes = record.get("exit_codes")
    if not (runs and isinstance(codes, list) and len(codes) == runs):
        return "codes de retour absents ou en nombre différent des exécutions"
    # type(), not ==: JSON false equals 0 in Python.
    every = codes + ([record["exit_code"]] if "exit_code" in record else [])
    if not all(type(c) is int and c == 0 for c in every):
        return "code de retour non nul ou non entier"
    # The runner writes a note for every problem, so a success has none.
    if record.get("notes", []) != []:
        return "diagnostic d'échec dans les notes"
    if "***** ERREUR" in str(record.get("warnings", "")):
        return "ligne ***** ERREUR"
    if any(record.get(k) not in (None, False) for k in ("timed_out", "crashed")):
        return "expiration ou plantage signalé"
    return None


def latest_bench(repo):
    """(path, report) of the most recent scaling benchmark, or None."""
    found = []
    for path in sorted(repo.root.glob("evidence/*/bench.json")):
        rel = path.relative_to(repo.root).as_posix()
        data = repo.json(rel)
        if data is None:
            continue
        if (data.get("schema") != BENCH_SCHEMA
                or not isinstance(data.get("cases"), list)):
            repo.anomalies.append(f"{rel} : schéma de banc non reconnu")
            continue
        found.append((str(data.get("created", "")), rel, data))
    return max(found, key=lambda f: f[:2])[1:] if found else None


def bench_judge(repo, where, record, spec, runs):
    """(verdict, relative errors). A declared PASS is checked again against
    its executions and the manifest's references and tolerances."""
    record = mapping(record)
    values = mapping(record.get("values"))
    quantities = mapping(spec.get("quantities"))
    rel, held = {}, bool(quantities)
    for label, q in quantities.items():
        x, ref = values.get(label), q.get("value")
        if not (finite(x) and finite(ref)):
            held = False
            continue
        gap = abs(x - ref)
        error = gap / abs(ref) if ref else gap
        if finite(error):
            rel[label] = error
        held = held and gap <= max(q.get("atol", 0), q.get("rtol", 0)
                                   * abs(ref))
    status = record.get("status")
    if status == "PASS":
        why = run_failure(record, runs) or (
            None if held else "valeurs absentes ou hors tolérance")
        if why:
            repo.anomalies.append(f"{where} : PASS déclaré mais {why}, "
                                  "reclassé FAIL")
        return ("FAIL" if why else "PASS"), rel
    if status == "FAIL":
        return "FAIL", rel
    return (BLOCKED if status == "BLOCKED" else UNMEASURED), rel


def bench_cells(record, verdict, rel):
    """Error, wall (ms) and RSS (KiB) cells. No timing without a PASS."""
    record = mapping(record) if verdict == "PASS" else {}
    wall = mapping(record.get("wall_ms"))
    rss = mapping(record.get("peak_rss_kib"))

    def cell(x, spec):
        return format(x, spec) if positive(x) else tag(UNMEASURED)

    worst = max(rel.values()) if rel else None
    return ([tag(UNMEASURED) if worst is None else num(worst, 3)]
            + [cell(wall.get(k), ".2f")
               for k in ("median", "min", "p95", "max")]
            + [cell(rss.get(k), ".0f") for k in ("median", "max")])


def bench_orders(family, members, engine, judged):
    """One convergence row, recomputed from the values of the fresh cases."""
    spec = members[0]["convergence"]
    label = spec["quantity"]
    expected, tolerance = spec["expected_order"], spec["tolerance"]
    name = dict((k, n) for k, n, _ in ENGINES)[engine]

    def row(status, detail):
        return [esc(family), name, esc(label.removeprefix("RESULT_")), detail,
                f"{expected:.1f} ± {tolerance:.1f}", tag(status)]

    mesh = sorted(members, key=lambda c: -c["h"])
    results = [judged.get((c["id"], engine)) for c in mesh]
    if not all(r and r[0] == "PASS" and label in r[1] for r in results):
        return row(UNMEASURED, "un maillage n'est pas un PASS à jour")
    h = [c["h"] for c in mesh]
    e = [r[1][label] for r in results]
    if len(set(h)) != len(h) or len(h) < 2 or min(e) < PRINT_FLOOR:
        return row(UNMEASURED, "ordre non calculable (moins de deux maillages "
                   "distincts, ou erreurs au niveau de l'arrondi d'affichage)")
    orders = [math.log(e[i + 1] / e[i]) / math.log(h[i + 1] / h[i])
              for i in range(len(h) - 1)]
    ok = all(abs(p - expected) <= tolerance for p in orders)
    return row("PASS" if ok else "FAIL",
               ", ".join(f"{p:.3f}" for p in orders))


def log_ticks(lo, hi):
    return [m * 10.0 ** p
            for p in range(math.floor(math.log10(lo)),
                           math.ceil(math.log10(hi)) + 1)
            for m in (1, 2, 5) if lo <= m * 10.0 ** p <= hi]


def marker(shape, x, y, colour, tip):
    if shape == "circle":
        tag_name, at = "circle", f'cx="{x:.1f}" cy="{y:.1f}" r="4.5"'
    elif shape == "square":
        tag_name = "rect"
        at = f'x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8"'
    else:
        up = ((0, -5), (5, 4), (-5, 4))
        four = ((0, -6), (6, 0), (0, 6), (-6, 0))
        tag_name = "polygon"
        at = 'points="' + " ".join(
            f"{x + dx:.1f},{y + dy:.1f}"
            for dx, dy in (up if shape == "triangle" else four)) + '"'
    return (f'<{tag_name} {at} fill="{colour}" class="dot">'
            f"<title>{esc(tip)}</title></{tag_name}>")


def scaling_figure(title, unit, series, baseline):
    """series: (family, [(free DOFs, value)]). Both axes are logarithmic."""
    points = [p for _, ps in series for p in ps]
    if not points:
        return f"<p>{tag(UNMEASURED)} {esc(title)} : aucune mesure à jour.</p>"
    xs = [math.log10(x) for x, _ in points]
    ys = [math.log10(y) for _, y in points]
    if baseline:
        ys.append(math.log10(baseline))
    x_lo, x_hi = min(xs) - 0.1, max(xs) + 0.1
    y_lo, y_hi = min(ys) - 0.1, max(ys) + 0.1
    left, right, top, bottom = 60, 660, 10, 260

    def px(x):
        return left + (right - left) * ((math.log10(x) - x_lo) / (x_hi - x_lo))

    def py(y):
        return bottom - (bottom - top) * ((math.log10(y) - y_lo)
                                          / (y_hi - y_lo))

    body = []
    for t in log_ticks(10 ** x_lo, 10 ** x_hi):
        body += [line(px(t), top, px(t), bottom),
                 text(px(t), bottom + 14, f"{t:g}", "middle")]
    for t in log_ticks(10 ** y_lo, 10 ** y_hi):
        body += [line(left, py(t), right, py(t)),
                 text(left - 6, py(t) + 4, f"{t:g}", "end")]
    if baseline:
        body += [f'<line x1="{left}" y1="{py(baseline):.1f}" x2="{right}" '
                 f'y2="{py(baseline):.1f}" class="whisker" '
                 'stroke-dasharray="4 4"/>',
                 text(right + 6, py(baseline) + 4, "/bin/true")]
    for i, (family, ps) in enumerate(series):
        if not ps:
            continue
        colour, shape = SERIES[i % len(SERIES)]
        ps = sorted(ps)
        path = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in ps)
        body.append(f'<polyline points="{path}" fill="none" stroke="{colour}" '
                    'stroke-width="2"/>')
        body += [marker(shape, px(x), py(y), colour,
                        f"{family}, {x:g} DOF libres : {y:.3g} {unit}")
                 for x, y in ps]
        body.append(text(px(ps[-1][0]) + 8, py(ps[-1][1]) - 6, family))
    body += [text((left + right) / 2, bottom + 32,
                  "DOF libres (échelle log)", "middle"),
             text(left, bottom + 32, f"{unit} (log)", "end")]
    return (f"<h4>{esc(title)}</h4>"
            + legend((f, SERIES[i % len(SERIES)][0])
                     for i, (f, _) in enumerate(series))
            + svg(740, bottom + 40, title, body))


def bench_section(repo, verified, oracle):
    """Scaling, memory and convergence from the latest bench.json. Its figures
    feed no total and open no delivery gate."""
    title = "<h3>Passage à l'échelle et convergence (banc corpus/bench)</h3>"
    bench = latest_bench(repo)
    if bench is None:
        return (f"{title}<p>{tag(UNMEASURED)} Aucun evidence/*/bench.json "
                "exploitable : passage à l'échelle, mémoire du processus "
                "moteur et convergence non mesurés.</p>")
    rel, data = bench
    manifest = repo.json(BENCH_MANIFEST) or {}
    specs = {c["id"]: c for c in manifest.get("cases", [])
             if isinstance(c.get("id"), str)}
    records, stale = {}, []
    for r in data["cases"]:
        r = mapping(r)
        cid = r.get("id")
        spec = specs.get(cid) if isinstance(cid, str) else None
        if (spec and cid not in records and spec.get("sha256")
                and r.get("input_sha256") == spec["sha256"]):
            records[cid] = r
        else:
            stale.append(str(cid))

    engines = mapping(data.get("engines"))
    blood = mapping(engines.get("blood"))
    cast3m = mapping(engines.get("cast3m"))
    created = instant(data.get("created"))
    installed = instant((oracle or {}).get("installed_at"))
    trusted = bool(
        verified and data.get("oracle_verified") is True
        and cast3m.get("launcher_sha256") == oracle["launcher_sha256"]
        and created and installed and created >= installed)
    config = mapping(data.get("config"))
    count, warmup = config.get("repeats"), config.get("warmup")
    # exit_codes lists the warmup runs as well as the measured ones.
    executions = (count + warmup if type(count) is int and type(warmup) is int
                  and count >= 1 and warmup >= 0 else None)

    judged, rows, cast_rows, times, memory = {}, [], [], {}, {}
    for cid, spec in specs.items():
        family = str(spec.get("family", "?"))
        dofs = positive(mapping(spec.get("dofs")).get("free"))
        head = [esc(cid), esc(family), num(dofs, 8)]
        times.setdefault(family, [])
        memory.setdefault(family, [])
        record = records.get(cid)
        if record is None:
            word = "PÉRIMÉ" if cid in stale else UNMEASURED
            rows.append(head + [tag(word)] * 8
                        + [tag(word if trusted else BLOCKED)])
            continue
        runs = mapping(record.get("engines"))
        for name in ("blood", "cast3m") if trusted else ("blood",):
            judged[cid, name] = bench_judge(
                repo, f"{rel} : {cid}, {name}", runs.get(name), spec,
                executions)
        status, errors = judged[cid, "blood"]
        cast_status = judged[cid, "cast3m"][0] if trusted else BLOCKED
        rows.append(head + bench_cells(runs.get("blood"), status, errors)
                    + [tag(status), tag(cast_status)])
        if trusted:
            cast_rows.append(
                head + bench_cells(runs.get("cast3m"), *judged[cid, "cast3m"])
                + [tag(cast_status)])
        if status == "PASS" and dofs:
            timing = mapping(runs.get("blood"))
            wall = positive(mapping(timing.get("wall_ms")).get("median"))
            rss = positive(mapping(timing.get("peak_rss_kib")).get("median"))
            if wall:
                times[family].append((dofs, wall))
            if rss:
                memory[family].append((dofs, rss / 1024))

    floor = mapping(blood.get("launch_floor"))
    idle_wall = positive(floor.get("wall_ms"))
    idle_rss = positive(floor.get("rss_kib"))
    harness = positive(data.get("rss_floor_kib"))
    gnu = blood.get("instrument") == "gnu-time"
    host = mapping(data.get("host"))
    load = host.get("loadavg_start")
    load = load[0] if isinstance(load, list) and load else None
    repeats = positive(config.get("repeats"))
    passed = sum(v[0] == "PASS" for (_, n), v in judged.items()
                 if n == "blood")
    repo.facts["bench"] = (passed, len(specs), count, rel)

    def kib(x):
        return (f"{x:.0f} KiB ({x / 1024:.1f} Mio)" if x
                else tag(UNMEASURED))

    out = [
        title,
        f"<p>Source : {repo.link(rel)}, créé le "
        f"{esc(data.get('created', '?'))}, commit "
        f"<code>{esc(str(data.get('git_commit', '?'))[:10])}</code>"
        f"{'' if data.get('git_dirty') is False else ' (arbre modifié)'}. "
        f"Machine : {num(positive(host.get('cpus')))} CPU, charge moyenne au "
        f"départ {num(load, 3)} ; {num(repeats)} répétitions mesurées. Ce "
        "commit peut différer de celui du document."
        + (" La machine n'était pas au repos : les temps sont indicatifs."
           if finite(load) and load > BUSY_LOAD else "") + "</p>",
        f"<p>{len(records)} cas à jour sur {len(specs)} du manifeste "
        f"{BENCH_MANIFEST}, dont {passed} PASS analytiques pour Blood. Ces "
        "comptes ne s'ajoutent à aucun autre et n'établissent aucune "
        "compatibilité avec Cast3M.</p>"]
    if stale:
        out.append(f"<p>{tag('PÉRIMÉ')} {len(stale)} enregistrement(s) dont "
                   "l'identifiant ou le SHA256 ne correspond pas au manifeste "
                   "actuel, écartés des comptes, des courbes et de la "
                   f"convergence : {esc(', '.join(stale))}.</p>")
    if gnu:
        out.append(
            "<p>La mémoire est le pic résident (RSS) du processus moteur "
            "enfant, relevé par GNU <code>/usr/bin/time</code> "
            "(<code>%M</code>). Le harnais Python (<code>ru_maxrss</code> de "
            "<code>wait4</code> / <code>RUSAGE_CHILDREN</code>) ne peut pas "
            "descendre sous sa propre empreinte : les « plancher » du tableau "
            "précédent relèvent de cette limite, pas du moteur.</p>")
    else:
        out.append(
            f"<p>{tag(UNMEASURED)} GNU <code>/usr/bin/time</code> n'est pas "
            "l'instrument déclaré pour Blood : les RSS ci-dessous peuvent "
            "être planchés par le harnais et ne sont pas des pics propres au "
            "moteur.</p>")
    out.append(table(
        ["référence", "temps mur (ms)", "RSS crête"],
        [["ne rien faire (/bin/true, même instrument)",
          f"{idle_wall:.2f}" if idle_wall else tag(UNMEASURED),
          kib(idle_rss)],
         ["plancher du harnais Python (hors GNU time)", "", kib(harness)]],
        "num"))
    head = ["cas", "famille", "DOF libres", "erreur rel. max",
            "médiane (ms)", "min (ms)", "p95 (ms)", "max (ms)",
            "RSS médian (KiB)", "RSS max (KiB)"]
    out.append(table(head + ["Blood", "Cast3M"], rows, "num"))
    if trusted:
        out.append(
            "<h4>Cast3M (lanceur vérifié)</h4><p>Mesures faites à travers le "
            "script d'isolement, donc avec un autre instrument que les "
            "chiffres Blood ci-dessus. Aucun rapport n'est calculé.</p>"
            + table(head + ["Cast3M"], cast_rows, "num"))
    else:
        out.append(f"<p>{tag(BLOCKED)} Cast3M : le banc ne porte pas "
                   "à la fois oracle_verified, l'empreinte du lanceur vérifié "
                   "et une date postérieure à son installation. Aucun temps, aucune mémoire ni aucun rapport "
                   "Cast3M n'est publié.</p>")
    out.append(scaling_figure(
        "Temps mur médian de Blood selon la taille", "ms",
        list(times.items()), idle_wall))
    out.append(scaling_figure(
        "RSS crête médian de Blood selon la taille", "Mio",
        list(memory.items()), idle_rss / 1024 if idle_rss else None))

    families = {}
    for spec in specs.values():
        c = mapping(spec.get("convergence"))
        if (isinstance(c.get("quantity"), str) and positive(spec.get("h"))
                and finite(c.get("expected_order"))
                and finite(c.get("tolerance"))):
            families.setdefault(str(spec.get("family", "?")), []).append(spec)
    out.append("<h4>Convergence empirique en maillage</h4><p>Ordres "
               "<code>log(e2/e1) / log(h2/h1)</code> recalculés à partir des "
               "valeurs des cas à jour et des références du manifeste. Les "
               "familles sans ligne n'ont pas d'ordre à mesurer.</p>")
    orders = []
    for family, members in families.items():
        orders.append(bench_orders(family, members, "blood", judged))
        if trusted:
            orders.append(bench_orders(family, members, "cast3m", judged))
        else:
            label = members[0]["convergence"]["quantity"]
            orders.append([esc(family), "Cast3M",
                           esc(label.removeprefix("RESULT_")), "", "",
                           tag(BLOCKED)])
    out.append(table(["famille", "moteur", "grandeur", "ordres observés",
                      "attendu", "statut"], orders, "num")
               if orders else f"<p>{tag(UNMEASURED)} Aucune famille.</p>")
    return "".join(out)


# ---------------------------------------------------------------- holdout

def load_holdout(repo):
    """(manifest, its SHA256, specs by id, decks altered on disk)."""
    manifest = repo.json(HOLDOUT_MANIFEST)
    if manifest is None:
        return None, None, {}, []
    sha = repo.hashes[HOLDOUT_MANIFEST]
    specs, altered = {}, []
    for case in manifest.get("cases", []):
        specs[case["id"]] = dict(case, _manifest_sha256=sha)
        rel = str(case.get("file", ""))
        if repo.read(rel) is None or repo.hashes[rel] != case.get("sha256"):
            altered.append(case["id"])
    if altered:
        repo.anomalies.append(
            f"{HOLDOUT_MANIFEST} : entrées absentes ou différentes de leur "
            f"empreinte : {', '.join(altered)}")
    return manifest, sha, specs, altered


def holdout_faults(run, specs, sha):
    """Why this run is no evidence about today's holdout set. Empty: it is."""
    cases = [c for c in run["cases"] if is_holdout(c, specs)]
    ids = [str(c.get("id")) for c in cases]
    why = []
    if any((c.get("manifest_sha256") or run.get("manifest_sha256")) != sha
           for c in cases):
        why.append("empreinte du manifeste différente")
    changed = [str(c.get("id")) for c in cases
               if c.get("id") in specs
               and c.get("input_sha256") != specs[c["id"]].get("sha256")]
    if changed:
        why.append("entrées différentes de la version courante : "
                   + ", ".join(changed))
    for label, found in (
            ("cas absents", [i for i in specs if i not in ids]),
            ("cas en double", sorted({i for i in ids if ids.count(i) > 1})),
            ("cas inconnus", [i for i in ids if i not in specs])):
        if found:
            why.append(f"{label} : {', '.join(found)}")
    return why


def family_of(cid):
    """The feature a case tests, from inc4_<feature>_* or inc4_neg_<feature>_*."""
    words = cid.split("_")
    return words[2 if words[1:2] == ["neg"] else 1] if len(words) > 2 else cid


def strings(value):
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def record_fault(r):
    """Why a repeat record is not shaped as the harness writes it, or None."""
    if not isinstance(r, dict) or type(r.get("executed")) is not bool:
        return "enregistrement mal formé"
    if not r["executed"]:
        return None if isinstance(r.get("reason"), str) else "motif absent"
    for field, ok in (
            ("exit_code", type(r.get("exit_code")) is int),
            ("timed_out", type(r.get("timed_out")) is bool),
            ("values", isinstance(r.get("values"), dict)
             and all(finite(v) or type(v) is float
                     for v in r["values"].values())),
            ("errors", strings(r.get("errors"))),
            ("duplicates", strings(r.get("duplicates")))):
        if not ok:
            return f"champ {field} absent ou mal typé"
    return None


def raw_fault(repo, folder, engine, records, repeats):
    """Why the records of one engine are not borne out by its raw outputs."""
    if not isinstance(records, list) or not records:
        return "aucun enregistrement"
    for r in records:
        why = record_fault(r)
        if why:
            return why
    kept = {p.name for p in folder.glob(f"{engine}-*.std*")}
    # The one record the harness writes, with no output, for a missing command.
    if not kept and records == [
            {"executed": False, "reason": "engine command not found"}]:
        return None
    if type(repeats) is not int or len(records) != repeats:
        return "nombre d'enregistrements différent du nombre de répétitions"
    wanted = [[f"{engine}-{i + 1}.{end}" for end in ("stdout", "stderr")]
              for i in range(repeats)]
    if kept != {name for pair in wanted for name in pair}:
        return "sorties brutes absentes ou en trop"
    for i, (record, pair) in enumerate(zip(records, wanted)):
        streams = []
        for name in pair:
            path = folder / name
            if not (path.is_file()
                    and path.resolve().is_relative_to(repo.root)):
                return f"{name} illisible"
            data = path.read_bytes()
            repo.hashes[path.relative_to(repo.root).as_posix()] = (
                hashlib.sha256(data).hexdigest())
            streams.append(data)
        seen = HARNESS.interpret(
            {"stdout": streams[0], "stderr": streams[1],
             "exit_code": record.get("exit_code")},
            engine == "cast3m", "gibiane-corpus/v1")
        fields = ("executed", "reason") + (
            ("values", "errors", "duplicates", "end_marker")
            if record["executed"] else ())
        # As JSON, so that NaN equals NaN and 1 differs from true.
        differ = [f for f in fields
                  if json.dumps(seen[f], sort_keys=True)
                  != json.dumps(record.get(f), sort_keys=True)]
        if differ:
            return (f"répétition {i + 1} : {', '.join(differ)} contredit les "
                    "sorties brutes")
    return None


def verified_case(repo, run, cid, case):
    """(case without the records nothing bears out, engines so removed)."""
    folder = repo.root / pathlib.PurePosixPath(run["_rel"]).parent / cid
    records = mapping(case.get("runs"))
    kept, unproven = {}, set()
    for engine, _, _ in ENGINES:
        why = raw_fault(repo, folder, engine, records.get(engine),
                        run.get("repeats"))
        if why:
            repo.anomalies.append(
                f"{run['_rel']} : cas {cid}, {engine}, preuve écartée ({why})")
            unproven.add(engine)
        kept[engine] = [] if why else records[engine]
    return dict(case, runs=kept), unproven


def refuses(case, engine):
    """Every repeat ends on a diagnostic that is not a refusal of the unknown."""
    rs = executed(case, engine)
    return bool(rs) and all(
        r.get("errors") and not r.get("timed_out")
        and not any(g in str(line) for line in r["errors"]
                    for g in GENERIC_REFUSALS)
        for r in rs)


def holdout_statuses(repo, run, cases, unproven):
    """{id: the three statuses, in KEYS order}. cases: verified records.

    Every repeat is judged again by the harness rules. A PASS needs both the
    summary and that judgement. A negative deck proves something only if the
    engine passes every positive case of the same feature and does not merely
    refuse what it does not know.
    """
    out = {}
    order = sorted(cases, key=lambda i: bool(
        cases[i]["_spec"].get("expect_error")))
    for cid in order:
        case, spec = cases[cid], cases[cid]["_spec"]
        negative = bool(spec.get("expect_error"))
        judged = dict(spec, format="gibiane-corpus/v1",
                      quantities=spec.get("quantities") or {})
        blood, cast3m = case["runs"]["blood"], case["runs"]["cast3m"]
        stats = []
        for key, used in zip(KEYS, (("blood",), ("cast3m",),
                                    ("blood", "cast3m"))):
            if "cast3m" in used and not run["_oracle"]:
                stats.append(BLOCKED)
                continue
            if unproven[cid].intersection(used):
                stats.append(UNMEASURED)
                continue
            if key == KEYS[2]:
                verdict = HARNESS.against_oracle(judged, blood, cast3m)[0]
            else:
                verdict = HARNESS.against_analytical(
                    judged, blood if used == ("blood",) else cast3m)[0]
            if key == KEYS[0] and verdict == "BLOCKED":
                verdict = "FAIL"  # as the harness: an absent Blood fails
            declared = mapping(case.get("status")).get(key)
            if declared == "PASS" and verdict != "PASS":
                repo.anomalies.append(
                    f"{run['_rel']} : cas {cid} déclaré PASS ({key}), le "
                    f"harnais donne {verdict}")
            elif declared != "PASS" and verdict == "PASS":
                repo.anomalies.append(
                    f"{run['_rel']} : cas {cid} ({key}), résumé sans PASS "
                    "alors que les répétitions passent")
                verdict = UNMEASURED
            stats.append(BLOCKED if verdict == "BLOCKED" else verdict)
        if negative:
            peers = [s for i, s in out.items()
                     if not cases[i]["_spec"].get("expect_error")
                     and family_of(i) == family_of(cid)]
            for i, engine in enumerate(("blood", "cast3m")):
                if stats[i] == "PASS" and not (
                        peers and all(s[i] == "PASS" for s in peers)
                        and refuses(case, engine)):
                    stats[i] = NOT_PROBING
            if stats[2] == "PASS" and stats[:2] != ["PASS", "PASS"]:
                stats[2] = NOT_PROBING
        out[cid] = stats
    return out


def holdout_run_block(repo, run, specs, sha, altered):
    """(HTML, statuses) of one run. A faulty run shows no result at all."""
    faults = holdout_faults(run, specs, sha)
    if altered:
        faults.append("entrées altérées sur disque : " + ", ".join(altered))
    engines = mapping(run.get("engines"))
    blood = mapping(engines.get("blood"))
    cast3m = mapping(engines.get("cast3m"))
    meta = [
        ["preuve brute", repo.link(run["_rel"])],
        ["SHA256 de la preuve", f"<code>{repo.hashes[run['_rel']]}</code>"],
        ["date", esc(run.get("created", "?"))],
        ["commit", f"<code>{esc(run.get('git_commit', '?'))}</code>"
         + ("" if run.get("git_dirty") is False else " (arbre modifié)")],
        ["répétitions", esc(run.get("repeats", "?"))],
        ["Blood", esc(f"{blood.get('version', UNMEASURED)}, binaire SHA256 "
                      f"{blood.get('program_sha256', UNMEASURED)}")],
        ["Cast3M", esc(f"version {cast3m.get('version', 'unknown')}, lanceur "
                       f"SHA256 {cast3m.get('launcher_sha256')}")
         if run["_oracle"] else
         f"{tag(BLOCKED)} aucun oracle vérifié pour cette exécution"]]
    out = [table(["élément", "valeur"], meta, "wrap")]
    if faults:
        repo.anomalies.append(
            f"{run['_rel']} : preuve holdout rejetée ({' ; '.join(faults)})")
        out.append(f'<p class="banner">{tag(BLOCKED)} Preuve rejetée, aucun '
                   f"résultat publié : {esc(' ; '.join(faults))}.</p>")
        return "".join(out), {}
    cases, unproven = {}, {}
    for c in run["cases"]:
        cid = c.get("id")
        if cid in specs:
            kept, unproven[cid] = verified_case(repo, run, cid, c)
            cases[cid] = dict(kept, _spec=specs[cid])
    stats = holdout_statuses(repo, run, cases, unproven)
    if any(unproven.values()):
        out.append(f'<p class="banner">{tag(BLOCKED)} Des enregistrements ne '
                   "sont pas confirmés par les sorties brutes : voir les "
                   "anomalies. Ils ne valident aucun cas.</p>")

    families = list(dict.fromkeys(family_of(i) for i in specs))
    summary = []
    for family in [*families, None]:
        ids = [i for i in specs if family in (None, family_of(i))]
        positive = [i for i in ids if not specs[i].get("expect_error")]
        negative = [i for i in ids if specs[i].get("expect_error")]

        def count(group, column):
            seen = [stats[i][column] for i in group]
            return ", ".join(
                f"{seen.count(s)} {esc(s)}" for s in
                ("PASS", "FAIL", NOT_PROBING, BLOCKED, UNMEASURED)
                if s in seen) + f", sur {len(group)}" if group else "aucun"

        summary.append(
            ["Total" if family is None else
             esc(FAMILIES.get(family, family))]
            + [count(group, column) for column in range(3)
               for group in (positive, negative)])
    out.append("<h4>Résultats par famille</h4>")
    out.append(table(
        ["famille"] + [f"{name}, {kind}" for name in
                       ("Blood / analytique", "Cast3M / analytique",
                        "Blood / Cast3M")
                       for kind in ("positifs", "négatifs")], summary))

    rows, values = [], []
    for cid in sorted(specs, key=lambda i: families.index(family_of(i))):
        case, spec = cases[cid], specs[cid]
        errors = [line for r in executed(case, "blood")
                  for line in r.get("errors") or []]
        rows.append([
            esc(FAMILIES.get(family_of(cid), family_of(cid))), esc(cid),
            "erreur attendue" if spec.get("expect_error") else "valeurs"]
            + [tag(s) for s in stats[cid]]
            + [esc(errors[0]) if errors else ""])
        for label, q in (spec.get("quantities") or {}).items():
            value, ana, cast, diff = errors_for(
                {"run": run, "case": case, "spec": spec}, label)
            missing = UNMEASURED if run["_oracle"] else BLOCKED
            values.append([
                esc(cid), esc(label.removeprefix("RESULT_")),
                esc(q.get("unit", "")), num(q["value"], 8), num(value, 8),
                num(ana and ana[1]),
                tag(missing) if cast is None else num(cast, 8),
                tag(missing) if diff is None else num(diff[1])])
    out.append("<h4>Les cas un par un</h4>")
    out.append(table(
        ["famille", "cas", "attente", "Blood / analytique",
         "Cast3M / analytique", "Blood / Cast3M", "premier diagnostic Blood"],
        rows, "wrap"))
    out.append("<details><summary>Grandeurs des cas positifs</summary>"
               + table(["cas", "grandeur", "unité", "analytique", "Blood",
                        "écart rel.", "Cast3M", "rel. Blood−Cast3M"],
                       values, "num") + "</details>")
    return "".join(out), stats


def holdout_section(repo, runs, explicit, verified, oracle):
    """(HTML, reason keeping delivery closed or None, summary line or "")."""
    manifest, sha, specs, altered = load_holdout(repo)
    if manifest is None:
        return (f"<p>{tag(UNMEASURED)} {HOLDOUT_MANIFEST} absent ou "
                "illisible : aucun résultat holdout.</p>", None, "")
    negative = sum(bool(s.get("expect_error")) for s in specs.values())
    out = [
        f"<p>{len(specs)} cas écrits avant l'implémentation de l'incrément 4 "
        f"({len(specs) - negative} positifs, {negative} négatifs), dans "
        f"{repo.link(HOLDOUT_MANIFEST)}, SHA256 <code>{sha}</code>. Ces cas "
        "sont comptés à part : ils n'entrent dans aucun dénominateur des "
        "autres sections. Une réussite analytique ne prouve pas la "
        "compatibilité avec Cast3M.</p>",
        "<p>Un cas négatif n'est probant que si le moteur réussit tous les cas "
        "positifs de la même famille et si son diagnostic n'est pas un refus "
        "générique (opérateur inconnu, non supporté). Sinon il est marqué "
        f"{NOT_PROBING}, même quand le harnais l'a déclaré PASS.</p>"]
    loaded = {r["_rel"]: r for r in runs
              if any(is_holdout(c, specs) for c in r["cases"])}
    shown = []
    baseline = loaded.get(HOLDOUT_BASELINE)
    if baseline:
        shown.append(("Référence avant implémentation", baseline))
    if explicit:
        rel = explicit.relative_to(repo.root).as_posix()
        if rel != HOLDOUT_BASELINE:
            run = loaded.get(rel) or load_run(repo, explicit, verified, oracle)
            if run:
                shown.append(("Nouvelle exécution (chargée explicitement)",
                              run))
    elif HOLDOUT_CURRENT in loaded:
        shown.append(("Exécution après implémentation",
                      loaded[HOLDOUT_CURRENT]))
    stats, line = {}, ""
    if not baseline:
        out.append(f"<p>{tag(UNMEASURED)} Référence avant implémentation "
                   f"absente ou illisible : {HOLDOUT_BASELINE}.</p>")
    for title, run in shown:
        block, stats = holdout_run_block(repo, run, specs, sha, altered)
        out.append(f"<h3>{title}</h3>{block}")
        if run["_rel"] != HOLDOUT_BASELINE and stats:
            blood = [s[0] for s in stats.values()]
            repo.facts["holdout"] = (blood.count("PASS"), len(specs))
            line = ("Holdout de l'incrément 4, compté à part, Blood / "
                    f"analytique : {blood.count('PASS')} cas PASS, "
                    f"{blood.count('FAIL')} FAIL, sur {len(specs)}.")

    others = []
    names = {run["_rel"] for _, run in shown}
    for rel, run in loaded.items():
        if rel in names:
            continue
        faults = holdout_faults(run, specs, sha)
        others.append([
            repo.link(rel),
            f"<code>{esc(str(run.get('git_commit', '?'))[:10])}</code>",
            esc("exclue, version antérieure du corpus (ancien maillage ou "
                "anciennes entrées) : " + " ; ".join(faults)) if faults else
            "non chargée ; la passer à --holdout-run pour l'afficher"])
    if others:
        out.append("<h3>Autres exécutions, non reprises</h3>"
                   + table(["preuve", "commit", "raison"], others, "wrap"))

    repeats = shown[-1][1].get("repeats") if shown else None
    out.append(
        "<h3>Limites</h3><ul>"
        "<li>Valeurs et diagnostics sont relus dans les sorties brutes et "
        "rejugés par les règles du harnais. Le code de retour et "
        "l'expiration n'y figurent pas et viennent du résumé.</li>"
        "<li>La syntaxe et les conventions de ces entrées ne sont pas "
        "vérifiées par Cast3M tant que l'oracle est bloqué.</li>"
        "<li>Après le premier diagnostic, les lignes restantes d'une entrée "
        "n'ont pas été exercées.</li>"
        f"<li>Répétitions de la dernière exécution affichée : "
        f"{esc(repeats if repeats is not None else UNMEASURED)}. Aucune "
        "mesure de performance n'est tirée de ces cas.</li></ul>")
    readme = HOLDOUT_DIR + "README.md"
    if repo.read(readme) is not None:
        out.append(f"<p>Dérivations et tolérances : {repo.link(readme)}.</p>")

    run = shown[-1][1] if shown else None
    repeated = bool(run and finite(run.get("repeats"))
                    and run["repeats"] >= MIN_REPEATS
                    and run.get("git_dirty") is False)
    open_cases = sum(not (repeated and stats.get(i) == ["PASS"] * 3)
                     for i in specs)
    return "".join(out), (
        f"holdout incrément 4 : {open_cases} cas sur {len(specs)} sans preuve "
        "complète" if open_cases else None), line


def coverage_section(repo, cov, domains):
    if cov is None:
        return (f"<p>{tag(UNMEASURED)} inventory/gibiane_coverage.json est "
                "absent ou illisible.</p>")
    total = {s: sum(c[s] for _, c in domains) for s in STATUSES}
    rows = []
    for title, c in [*domains, ("Total", total)]:
        n = sum(c.values())
        rows.append([esc(title), f"{c['passed']}/{n}",
                     f"{100 * c['passed'] / n:.1f} %" if n else UNMEASURED]
                    + [str(c[s]) for s in STATUSES[1:]])
    return (
        "<p>Le dénominateur compte tous les éléments, y compris les échecs, "
        "blocages, éléments non testés et exclusions. « Validé » signifie égal "
        "à Cast3M réel dans la tolérance, avec preuve.</p>"
        f"<blockquote lang=\"en\">{esc(cov.get('scope_note', ''))}</blockquote>"
        + table(["domaine", "validés / total", "part", "en échec", "bloqués",
                 "non testés", "exclus"], rows, "num")
        + coverage_figure(domains)
        + "<p>Source : "
        + repo.link("inventory/gibiane_coverage.json") + "</p>")


def method_section(manifests):
    out = [
        "<p>Chaque fichier <code>.dgibi</code> est copié à l'octet près dans "
        "un répertoire neuf, puis exécuté sans adaptation par les deux "
        "moteurs. Les résultats sont lus sur les sorties "
        "(<code>RESULT_*</code>, ou <code>GBM</code> puis <code>GBM_END</code> "
        "pour corpus-v1, et <code>***** ERREUR</code>) et le seul code "
        "de retour ne suffit pas. Une grandeur passe si "
        "<code>|x − réf| ≤ max(atol, rtol·|réf|)</code> ; corpus-v1 applique "
        "<code>|a − b| ≤ atol + rtol·max(|a|, |b|)</code>.</p>"]
    if not manifests:
        out.append(f"<p>{tag(UNMEASURED)} Manifeste corpus/manifest.json "
                   "absent : aucune tolérance préétablie à citer.</p>")
        return "".join(out)
    out.append("<p>Justification des tolérances, telle qu'inscrite dans "
               "chaque manifeste :</p>")
    out += [f"<p><code>{esc(m['rel'])}</code></p><blockquote lang=\"en\">"
            f"{esc(m['rationale'])}</blockquote>" for m in manifests]
    cases = [c for m in manifests for c in m["cases"]]
    rows = [[esc(c["id"]), esc(k), num(q.get("atol")), num(q.get("rtol")),
             esc(q.get("formula", ""))]
            for c in cases for k, q in c.get("quantities", {}).items()]
    negative = [c["id"] for c in cases if c.get("expect_error")]
    out.append("<details><summary>Tolérances par grandeur</summary>"
               + table(["cas", "grandeur", "atol", "rtol", "formule"], rows)
               + "</details>")
    if negative:
        out.append("<p>Cas négatifs (un diagnostic d'erreur est exigé) : "
                   f"{esc(', '.join(negative))}.</p>")
    return "".join(out)


def tier_table(repo, fresh, inventory):
    """Harness tiers per run that supplies current evidence, recomputed.

    proof_tiers in summary.json is only a claim: every count shown here comes
    from the run's current case records. A claim above what all its records
    support, stale ones included, is an anomaly.
    """
    rows = []
    for run in {e["run"]["_rel"]: e["run"] for e in fresh}.values():
        tiers = run.get("proof_tiers")
        if tiers is None:
            continue
        if not (isinstance(tiers, dict)
                and isinstance(tiers.get("cast3m_numerical_comparison"), dict)):
            repo.anomalies.append(f"{run['_rel']} : proof_tiers mal formé")
            continue
        records = [c for c in run["cases"] if current(run, c)]
        positive = [c for c in records if not c["_spec"].get("expect_error")]
        numeric = [c for c in positive if c["_spec"].get("quantities")]
        ran = {e: sum(clean(c, e) for c in positive)
               for e in ("blood", "cast3m")}
        analytic = sum(case_status(run, c, KEYS[0]) == "PASS" for c in numeric)
        diffs = [case_status(run, c, KEYS[2]) for c in numeric]
        passed = diffs.count("PASS")
        claimed = tiers["cast3m_numerical_comparison"]
        # The claim covers the whole run. A stale record is judged on its own
        # values, not on quantities a later manifest may have changed.
        whole = [c if current(run, c) else dict(c, _spec=None)
                 for c in run.get("_all_cases", run["cases"])
                 if not c.get("expect_error") and c.get("quantities") != 0]
        held = {key: sum(case_status(run, c, key) == "PASS" for c in whole)
                for key in (KEYS[0], KEYS[2])}
        for name, value, verified in (
                ("analytical_verified", tiers.get("analytical_verified"),
                 held[KEYS[0]]),
                ("cast3m PASS", claimed.get("PASS"), held[KEYS[2]]),
                ("cast3m verified_pass", claimed.get("verified_pass"),
                 held[KEYS[2]])):
            if finite(value) and value > verified:
                repo.anomalies.append(
                    f"{run['_rel']} : proof_tiers déclare {num(value)} "
                    f"({name}), {verified} vérifié(s) dans les cas")
        total = len(positive)
        rows.append([
            repo.link(run["_rel"]), str(inventory), str(len(records)),
            tag(UNMEASURED), f"{ran['blood']} / {total}",
            f"{ran['cast3m']} / {total}" if run["_oracle"] else tag(BLOCKED),
            tag(UNMEASURED), f"{analytic} / {len(numeric)}",
            f"PASS {passed}, FAIL {diffs.count('FAIL')}, BLOQUÉ "
            f"{diffs.count(BLOCKED)}, sur {len(numeric)}"
            if run["_oracle"] else tag(BLOCKED)])
    if not rows:
        return ""
    return (
        "<h3>Niveaux de preuve par exécution (proof_tiers)</h3><p>Comptes "
        "recalculés à partir des cas à jour de chaque exécution, sans addition "
        "entre exécutions. Les valeurs déclarées par summary.json ne sont pas "
        "reprises.</p>"
        + table(["preuve", "1. inventaire", "cas à jour",
                 "2. analyse syntaxique", "3. exécution Blood (positifs)",
                 "3. exécution Cast3M (positifs)", "4. assertions internes",
                 "vérification analytique Blood",
                 "5. comparaison Cast3M"], rows, "num"))


def latest_sweep(repo):
    """(path, report) of the most recent third-party sweep, or None."""
    found = []
    for path in sorted(repo.root.glob("evidence/*/third_party_sweep.json")):
        rel = path.relative_to(repo.root).as_posix()
        data = repo.json(rel)
        if data is None:
            continue
        if (data.get("schema") != "gibiane-third-party-sweep/v1"
                or not isinstance(data.get("cases"), list)):
            repo.anomalies.append(f"{rel} : schéma de balayage non reconnu")
            continue
        found.append((str(data.get("created", "")), rel, data))
    return max(found, key=lambda f: f[:2])[1:] if found else None


def sweep_status(repo, rel, record, tier, labels):
    """The measured status of one tier, or None when it was not measured."""
    result = record.get(tier)
    status = result.get("status") if isinstance(result, dict) else None
    inventory = record.get("tier_1_inventory")
    if status in (None, "NOT_RUN") or not (
            isinstance(inventory, dict) and inventory.get("status") == "PASS"):
        return None
    where = f"{rel} : {record.get('id')}, {tier}"
    if not isinstance(status, str) or status not in labels:
        repo.anomalies.append(f"{where} : statut inconnu {status!r}")
        return None
    if status == next(iter(labels)):
        # type(), not ==: JSON false equals 0 in Python. The runner records a
        # line for a success only when it holds a Gibiane diagnostic.
        code = result.get("exit_code")
        why = ("sans code de retour nul"
               if type(code) is not int or code != 0 else
               "avec une ligne d'erreur"
               if result.get("first_error_line") not in (None, "") else None)
        if why:
            repo.anomalies.append(
                f"{where} : succès déclaré {why}, compté non mesuré")
            return None
    return status


def sweep_counts(statuses, labels):
    """statuses: one per expected file, None when not measured."""
    if not any(statuses):
        return tag(UNMEASURED)
    shown = [f"{statuses.count(s)} {esc(label)}"
             for s, label in labels.items() if s in statuses]
    if None in statuses:
        shown.append(f"{statuses.count(None)} {UNMEASURED}")
    return ", ".join(shown) + f", sur {len(statuses)}"


def sweep_section(repo, manifests):
    """Tiers 2 and 3 of the latest sweep, recounted from its file records.

    A record counts only if its manifest still lists that id with that SHA256.
    The sweep's own summary is ignored, and its numbers feed no other total.
    """
    title = "<h3>Balayage .dgibi : analyse syntaxique et exécution</h3>"
    third = repo.json(THIRD_PARTY) or {}
    wanted = {THIRD_PARTY: {c["id"]: c.get("sha256")
                            for c in third.get("cases", [])}}
    for m in manifests:
        wanted[m["rel"]] = {c["id"].removeprefix("corpus-v1."): c.get("sha256")
                            for c in m["cases"]}
    sweep = latest_sweep(repo)
    if sweep is None:
        return (f"{title}<p>{tag(UNMEASURED)} Aucun "
                "evidence/*/third_party_sweep.json : niveaux 2 et 3 non "
                f"mesurés pour les {len(wanted[THIRD_PARTY])} fichiers "
                "tiers.</p>")
    rel, data = sweep
    records, stale = {}, 0
    for r in data["cases"]:
        if not isinstance(r, dict):
            stale += 1
            continue
        group, cid = str(r.get("corpus")), str(r.get("id"))
        group = THIRD_PARTY if group == "third_party" else group
        # The runner prefixes "mN." to an id reused by an earlier manifest.
        if cid not in wanted.get(group, {}):
            cid = re.sub(r"^m\d+\.", "", cid)
        sha = wanted.get(group, {}).get(cid)
        if sha and r.get("sha256") == sha and (group, cid) not in records:
            records[group, cid] = r
        else:
            stale += 1

    def statuses(keys):
        """Per tier, one status per key. Call once: it records anomalies."""
        return [[sweep_status(repo, rel, records[k], tier, labels)
                 if k in records else None for k in keys]
                for tier, labels in SWEEP_TIERS]

    third_keys = [(THIRD_PARTY, i) for i in wanted[THIRD_PARTY]]
    # Once any analytical file is swept, all of them form the denominator.
    extra_keys = ([(g, i) for g in wanted if g != THIRD_PARTY
                   for i in wanted[g]]
                  if any(g != THIRD_PARTY for g, _ in records) else [])
    rows, third_found = [], statuses(third_keys)
    ran = dict(zip(third_keys, third_found[1]))
    repo.facts["sweep"] = (
        sum(s == next(iter(EXEC_FR)) for s in ran.values()), len(third_keys),
        rel, records.get((THIRD_PARTY, LAJE))
        if ran.get((THIRD_PARTY, LAJE)) == next(iter(EXEC_FR)) else None)
    for name, keys, found in (
            ("fichiers .dgibi tiers", third_keys, third_found),
            ("corpus analytiques (hors totaux)", extra_keys,
             statuses(extra_keys))):
        if keys:
            rows.append(
                [name, str(len(keys))]
                + [sweep_counts(column, labels)
                   for column, (_, labels) in zip(found, SWEEP_TIERS)]
                + [tag(UNMEASURED), f"{tag(BLOCKED)} (hors oracle Cast3M)"])
    files = []
    for key, *found in zip(third_keys, *third_found):
        record = records.get(key, {})
        cells, lines = [esc(key[1])], []
        for (tier, labels), status in zip(SWEEP_TIERS, found):
            cells.append(esc(labels[status]) if status else tag(UNMEASURED))
            line = status and record[tier].get("first_error_line")
            if line:
                lines.append(esc(line))
        files.append(cells + [tag(UNMEASURED), tag(BLOCKED),
                              "<br>".join(dict.fromkeys(lines))])
    engine = data.get("engine") or {}
    version = (engine.get("version") if isinstance(engine, dict) else None)
    out = [
        title,
        f"<p>Source : {repo.link(rel)}, commit "
        f"<code>{esc(str(data.get('git_commit', '?'))[:10])}</code>"
        f"{' (arbre modifié)' if data.get('git_dirty') else ''}, moteur "
        f"{esc(version or UNMEASURED)}. Ce commit peut différer de celui du "
        "document. Une analyse ou une exécution sans erreur n'établit aucune "
        "compatibilité avec Cast3M. Ces comptes ne s'ajoutent ni aux PASS "
        "analytiques ni à la comparaison Cast3M. Les cas négatifs des corpus "
        "analytiques attendent une erreur.</p>",
        table(["ensemble", "fichiers", "2. Analyse syntaxique --parse-only",
               "3. Exécution isolée", "4. assertions internes",
               "5. comparaison Cast3M"], rows)]
    if stale:
        out.append(f"<p>{tag(UNMEASURED)} {stale} enregistrement(s) périmé(s) "
                   "ou hors manifeste, non comptés.</p>")
    if files:
        out.append("<details><summary>Détail par fichier tiers</summary>"
                   + table(["fichier", "2. analyse", "3. exécution",
                            "4. assertions", "5. Cast3M",
                            "première ligne d'erreur"], files, "wrap")
                   + "</details>")
    return "".join(out)


def proof_section(repo, cov, domains, cases, catalog, manifests):
    fresh = [e for e in cases if e["fresh"]]
    total = len(cases)
    items = sum(sum(c.values()) for _, c in domains)

    def ran(engine):
        done = [e for e in fresh if executed(e["case"], engine)
                and (engine == "blood" or e["run"]["_oracle"])]
        if not done:
            return tag(BLOCKED if engine == "cast3m" else UNMEASURED)
        ok = sum(clean(e["case"], engine) for e in done)
        return (f"{len(done)} / {total} cas lancés, dont {ok} sans erreur "
                "relevée")

    compared = [s for s in (case_status(e["run"], e["case"], KEYS[2])
                            for e in fresh) if s in ("PASS", "FAIL")]
    real = (f"{compared.count('PASS')} PASS, {compared.count('FAIL')} FAIL, "
            f"sur {total} cas" if compared else tag(BLOCKED))
    analytic = [case_status(e["run"], e["case"], KEYS[0]) for e in fresh]
    unmeasured = tag(UNMEASURED)
    per_run = tier_table(repo, fresh, total)
    rows = [
        ["1. Inventaire", "L'élément ou le fichier est recensé.",
         f"{items} éléments, {total} cas" if cov else unmeasured,
         "Un recensement ne prouve aucun comportement."],
        ["2. Analyse syntaxique", "Le moteur lit tout le fichier.",
         unmeasured,
         "Voir le balayage .dgibi ci-dessous, compté à part."],
        ["3. Exécution", "Le moteur lance le fichier.",
         f"Blood : {ran('blood')}<br>Cast3M : {ran('cast3m')}",
         "Une exécution n'est pas une réussite."],
        ["4. Assertions internes",
         "Les contrôles écrits dans le .dgibi réussissent.",
         unmeasured,
         "Non relevées par le harnais. La vérification analytique externe "
         f"({analytic.count('PASS')} PASS, {analytic.count('FAIL')} FAIL) "
         "n'est pas comptée ici."],
        ["5. Comparaison au vrai Cast3M",
         "Entrées identiques, écarts dans les tolérances justifiées.", real,
         "Seul niveau qui établit la compatibilité."]]
    out = ["<p>Chaque niveau se prouve séparément. Aucun n'est déduit d'un "
           "autre.</p>",
           table(["niveau", "exigence", "preuve disponible", "portée"], rows),
           per_run, sweep_section(repo, manifests)]
    out.append("<h3>Catalogues de fichiers .dgibi de référence</h3>")
    counts = (catalog or {}).get("reference_counts") or {}
    if not counts.get("sources"):
        out.append(f"<p>{unmeasured} inventory/dgibi_catalog_meta.json absent "
                   "ou sans comptages de référence.</p>")
        return "".join(out)
    refs = [[esc(c.get("label", c.get("id", "?"))), num(c.get("count"), 12),
             esc(c.get("count_unit", "")), esc(c.get("provenance", ""))]
            for c in counts["sources"]]
    shared = catalog.get("local_catalog_v1") or {}
    refs.append(["catalogue partagé catalog-v1",
                 num(shared.get("count"), 12) if shared.get("present")
                 else unmeasured,
                 "", "présent" if shared.get("present") else "absent"])
    out.append("<p>Ces instantanés se recouvrent dans une mesure inconnue. "
               "Ils ne sont jamais additionnés. Ils relèvent du seul niveau 1 "
               f"; les niveaux 2 à 5 sont {unmeasured} pour eux.</p>")
    out.append(table(["source", "nombre", "unité", "provenance"], refs))
    for key, value in (("reconciliation_note",
                        counts.get("reconciliation_note")),
                       ("blocked_reason", catalog.get("blocked_reason"))):
        if value:
            out.append(f'<blockquote lang="en">{esc(value)}</blockquote>')
    out.append("<p>Source : "
               + repo.link("inventory/dgibi_catalog_meta.json") + "</p>")
    return "".join(out)


def architecture_section(repo, git, pin):
    out = [
        "<p>Contrat visé : <code>gibiane-blood</code> est un moteur autonome "
        "écrit avec Blood (<code>anomalyco/blood</code>). Il lit le "
        "<code>.dgibi</code>, n'appelle jamais Cast3M et ne contient pas de "
        "réponses préenregistrées. Ce contrat est une exigence, pas un "
        "résultat de mesure.</p>"]
    if pin:
        out.append(table(["champ de l'épinglage", "valeur"],
                         [[esc(k), f"<code>{esc(v)}</code>"]
                          for k, v in pin.items()]))
    else:
        out.append(f"<p>{tag(UNMEASURED)} toolchain/blood-pin.json absent."
                   "</p>")
    for rel in ("toolchain/BLOOD_STATUS.md", "ARCHITECTURE.md",
                "docs/ARCHITECTURE.md"):
        body = repo.read(rel)
        if body:
            out.append(f"<details open><summary>{repo.link(rel)}</summary>"
                       f"<pre>{esc(body)}</pre></details>")
        elif rel.startswith("toolchain"):
            out.append(f"<p>{tag(UNMEASURED)} {rel} absent : provenance de la "
                       "compilation native non documentée.</p>")
    sources = [f for f in git["files"] if f.endswith((".blood", ".bld"))]
    if sources:
        out.append("<p>Sources Blood suivies par git :</p><ul>" + "".join(
            f"<li>{repo.link(f)}</li>" for f in sources) + "</ul>")
    else:
        out.append(f"<p>{tag(UNMEASURED)} Aucune source Blood suivie par git "
                   "détectée.</p>")
    return "".join(out)


def review_summary(repo, revs):
    """Count of the archived reviews, and the limits the latest one states."""
    if not revs:
        return ""
    approved = sum(
        bool(r["verdicts"])
        and all(v.upper().startswith("APPROVE") for v in r["verdicts"])
        for r in revs)
    astra = sum(r["astra"] for r in revs)
    out = (f"<p>{len(revs)} revues archivées dans reviews/, dont {astra} "
           f"citent gpt-6.3-astra et {approved} inscrivent un verdict "
           "APPROVE.</p>")
    for r in reversed(revs):
        found = re.search(r"^- \*\*Limits:\*\*\s*(.+)$",
                          repo.read(r["rel"]), re.M)
        if found:
            out += (f"<p>Limites reportées par {repo.link(r['rel'])} :</p>"
                    f'<blockquote lang="en">'
                    f"{esc(found[1].replace('`', ''))}</blockquote>")
            break
    return out


def review_section(repo, revs, runs, git, why):
    out = ["<h3>Revues indépendantes (codex/gpt-6.3-astra)</h3>"]
    if revs:
        out.append(table(["fichier", "modèle cité", "verdict inscrit"], [
            [repo.link(r["rel"]),
             "gpt-6.3-astra" if r["astra"] else "non identifié",
             esc(", ".join(r["verdicts"]) or "non inscrit")]
            for r in revs]))
    else:
        out.append(f"<p>{tag(UNMEASURED)} Aucune revue dans reviews/.</p>")
    out.append("<h3>Limites et écarts ouverts</h3><ul>")
    out += [f"<li>{esc(w)}</li>" for w in why]
    out += [f"<li>{esc(a)}</li>" for a in repo.anomalies]
    out.append(
        "<li>Les résultats ne valent que pour les fichiers, grandeurs, "
        "versions et machine listés. Ils n'établissent aucune compatibilité "
        "générale avec Cast3M.</li></ul>")
    out.append("<h3>Historique des exécutions</h3>")
    if runs:
        rows = []
        for r in runs:
            cells = [esc(r.get("created", "?")),
                     f"<code>{esc(str(r.get('git_commit', '?'))[:10])}</code>"
                     + (" (modifié)" if r.get("git_dirty") else ""),
                     esc(r.get("repeats", "?")), str(len(r["cases"]))]
            for key in KEYS:
                seen = [case_status(r, c, key) for c in r["cases"]]
                cells.append(", ".join(
                    f"{seen.count(s)} {s}" for s in
                    ("PASS", "FAIL", BLOCKED, UNMEASURED) if s in seen))
            cells.append(repo.link(r["_rel"], "summary.json"))
            rows.append(cells)
        out.append(table(["date", "commit", "répét.", "cas",
                          "Blood / analytique", "Cast3M / analytique",
                          "Blood / Cast3M", "preuve brute"], rows))
    else:
        out.append(f"<p>{tag(UNMEASURED)} Aucune exécution archivée.</p>")
    commit = git["commit"] or "<commit>"
    commands = "\n".join([
        f"git checkout {commit}",
        "scripts/install_blood.sh",
        "scripts/install_cast3m.sh --archive <archive officielle CEA>",
        "python3 harness/run_suite.py --blood <binaire gibiane-blood> "
        "--cast3m scripts/run_cast3m_isolated.sh --repeats 5",
        "python3 paper/build_paper.py"])
    out.append("<h3>Reproduction</h3><p>Depuis la racine du dépôt :</p>"
               f"<pre>{esc(commands)}</pre>")
    absent = [c for c in ("scripts/install_blood.sh",
                          "scripts/install_cast3m.sh",
                          "scripts/run_cast3m_isolated.sh",
                          "harness/run_suite.py")
              if not (repo.root / c).is_file()]
    if absent:
        out.append(f"<p>{tag(UNMEASURED)} Scripts absents de ce commit : "
                   f"{esc(', '.join(absent))}.</p>")
    out.append("<h3>Empreintes SHA256 des artefacts lus</h3>")
    out.append(table(["fichier", "SHA256"], [
        [repo.link(k), f"<code>{v}</code>"]
        for k, v in sorted(repo.hashes.items())]))
    return "".join(out)


CSS = """
body{font:16px/1.55 Charter,"Bitstream Charter",Georgia,serif;color:#191919;
background:#fff;max-width:62rem;margin:0 auto;padding:2rem 1rem}
h1{font-size:1.9rem;line-height:1.2}
h2{font-size:1.3rem;margin-top:2.5rem;border-bottom:1px solid #c2c2c2}
h3{font-size:1.05rem}
.scroll{overflow-x:auto}
table{border-collapse:collapse;font-size:.8rem;margin:1rem 0;width:100%}
th,td{border-bottom:1px solid #e7e7e7;padding:.25rem .5rem;text-align:left;
vertical-align:top}
code,.wrap td{overflow-wrap:anywhere}
th{border-bottom-color:#666}
.num td{font-variant-numeric:tabular-nums}
code,pre{font-family:ui-monospace,"DejaVu Sans Mono",monospace;font-size:.82em}
pre{white-space:pre-wrap;background:#f6f6f6;padding:.75rem}
blockquote{border-left:3px solid #c2c2c2;margin-left:0;padding-left:1rem}
.tag{font:600 .75rem system-ui,sans-serif;border:1px solid;border-left-width:6px;
padding:0 .3rem;white-space:nowrap}
.ok{border-color:#0aac23}.ko{border-color:#dc3c3d}
.bl{border-color:#fbb315}.nm{border-color:#888}
.banner{border:2px solid #191919;padding:.75rem}
.legend{font:.8rem system-ui,sans-serif}
.legend span{margin-right:1rem;white-space:nowrap}
.legend i{display:inline-block;width:.75rem;height:.75rem;margin-right:.3rem}
svg{width:100%;height:auto;font:11px system-ui,sans-serif;fill:#191919}
.grid{stroke:#e7e7e7}.whisker{stroke:#191919}.dot{stroke:#fff;stroke-width:1}
.note{font-size:.85rem;color:#555}
@media print{body{max-width:none;padding:0;font-size:10.5pt}
h2,h3{break-after:avoid}svg,tr{break-inside:avoid}a{color:inherit}
*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def milestone_block(repo, seen, domains, revs, verified):
    """The Milestone 5 figures, or "" when neither of its records exists."""
    tests, dem = repo.json(M5_TESTS), repo.json(M5_DEM)
    if tests is None and dem is None:
        return ""
    unknown = tag(UNMEASURED)
    lines = []

    if "holdout" in repo.facts:
        held, size = repo.facts["holdout"]
        lines.append(
            f"Blood / analytique : {seen.count('PASS')}/{len(seen)} cas du "
            f"corpus et {held}/{size} cas holdout, soit "
            f"<strong>{seen.count('PASS') + held}/{len(seen) + size} PASS"
            "</strong>.")
    else:
        lines.append(f"Harnais corpus et holdout : {unknown}.")

    if "sweep" in repo.facts:
        ok, size, rel, laje = repo.facts["sweep"]
        line = (f"Fichiers tiers non modifiés exécutés sans erreur : "
                f"<strong>{ok}/{size}</strong> ({repo.link(rel)}).")
        before = repo.json(SWEEP_BEFORE) or {}
        was = next((mapping(mapping(r).get("tier_3_execution")).get("status")
                    for r in before.get("cases", [])
                    if mapping(r).get("id") == LAJE), None)
        wall = laje and positive(laje["tier_3_execution"].get("wall_s"))
        if was == "TIMEOUT" and wall:
            line += (
                " <code>Laje_III_SBPEC.dgibi</code> en fait partie : il "
                f"expirait à {num(before.get('timeout_s'))} s au balayage de "
                f"l'incrément 4 et s'exécute ici en {num(wall, 3)} s, avec le "
                "solveur direct multifrontal L D Lᵀ de la Wave 6A"
                + (f" ({repo.link(SOLVER_NOTE)})"
                   if repo.read(SOLVER_NOTE) is not None else "") + ".")
        lines.append(line)
    else:
        lines.append(f"Balayage des fichiers tiers : {unknown}.")

    decks = mapping(dem).get("unmodified_decks")
    if isinstance(decks, list) and decks:
        def ran(deck):
            deck = mapping(deck)
            rel = str(deck.get("deck", ""))
            return (type(deck.get("exit_code")) is int
                    and deck["exit_code"] == 0 and repo.read(rel) is not None
                    and repo.hashes[rel] == deck.get("sha256"))

        lines.append(
            f"Decks DEM <code>castem_tool</code> non modifiés menés à "
            f"<code>FIN</code> : <strong>{sum(map(ran, decks))}/{len(decks)}"
            "</strong>, sur des grilles CSV <strong>synthétiques</strong> "
            "(aucune donnée DEM réelle ; sans ces grilles le balayage les "
            f"compte en erreur). Journal : {repo.link(M5_DEM)}.")
    else:
        lines.append(f"Decks DEM sur grilles synthétiques : {unknown}.")

    if "bench" in repo.facts:
        ok, size, repeats, rel = repo.facts["bench"]
        lines.append(f"Banc : <strong>{ok}/{size}</strong> cas PASS "
                     f"analytiques, ×{num(repeats)} répétitions "
                     f"({repo.link(rel)}).")
    else:
        lines.append(f"Banc : {unknown}.")

    found = re.search(r"\bpicked=(\d+) executed=\d+ passed=(\d+) failed=0 "
                      r"skipped=0 refused=0$",
                      str(mapping(tests).get("blood_test", "")))
    lines.append(
        f"Tests Blood (<code>blood test</code>) : <strong>{found[2]}/"
        f"{found[1]}</strong> ; cas natifs : "
        f"{esc(mapping(tests).get('run_cases', UNMEASURED))} "
        f"({repo.link(M5_TESTS)}, commit <code>"
        f"{esc(str(mapping(tests).get('git_commit', '?'))[:10])}</code>)."
        if found else f"Tests Blood : {unknown}.")

    counts = {s: sum(c[s] for _, c in domains) for s in STATUSES}
    lines.append(
        f"Inventaire : {sum(counts.values())} éléments, {counts['passed']} "
        f"validés, {counts['failed']} en échec, {counts['blocked']} bloqués, "
        f"{counts['untested']} non testés." if domains
        else f"Inventaire : {unknown}.")
    lines.append(f"{sum(r['astra'] for r in revs)} revues indépendantes "
                 "archivées citant gpt-6.3-astra.")
    if not verified:
        lines.append(f"Cast3M : {tag(BLOCKED)} (code 77), aucune comparaison "
                     "validée.")
    return ("<h3>Jalon Milestone 5</h3><ul>"
            + "".join(f"<li>{x}</li>" for x in lines) + "</ul>")


def build(root, out, holdout_run=None):
    repo = Repo(root, out)
    git = repo.git_meta()
    verified, oracle, oracle_why = oracle_state(repo)
    oracle_doc = repo.read("oracle/ORACLE_STATUS.md")
    manifests, specs = load_corpus(repo)
    pin = repo.json("toolchain/blood-pin.json")
    every_run = load_runs(repo, verified, oracle)
    ids = {c.get("id") for c in
           (repo.json(HOLDOUT_MANIFEST) or {}).get("cases", [])}
    runs = without_holdout(every_run, ids)
    cases = latest_cases(runs, specs)
    unmeasured_passes(repo, cases)
    cov, domains = coverage(repo, verified, every_run)
    revs = reviews(repo)
    catalog = repo.json("inventory/dgibi_catalog_meta.json")
    proof = proof_section(repo, cov, domains, cases, catalog, manifests)
    # Read every section input before review_section prints the hash table.
    architecture = architecture_section(repo, git, pin)
    scaling = bench_section(repo, verified, oracle)
    holdout, holdout_open, holdout_line = holdout_section(
        repo, every_run, holdout_run and holdout_run.resolve(), verified,
        oracle)
    reviewed = review_summary(repo, revs)
    why = open_points(repo, git, verified, cov, domains, cases, pin, revs)
    if holdout_open:
        why.append(holdout_open)
    status = "BILAN INTERMÉDIAIRE" if why else "LIVRAISON FINALE"

    unknown = tag(UNMEASURED)
    engine_versions = sorted({
        f"{name} : {r['engines'][key].get('version', 'unknown')}"
        for r in runs for key, name, _ in ENGINES
        if r.get("engines", {}).get(key, {}).get("available")
        and (key == "blood" or r["_oracle"])})
    meta = [
        ["Commit git", f"<code>{esc(git['commit'])}</code>"
         if git["commit"] else unknown],
        ["Branche", esc(git["branch"]) if git["branch"] else unknown],
        ["Arbre de travail", unknown if git["dirty"] is None else
         "modifié" if git["dirty"] else "propre"],
        ["Date du commit", esc(git["date"]) if git["date"] else unknown],
        ["Blood", esc(f"{pin.get('version')} ({pin.get('commit')}), "
                      f"archive SHA256 {pin.get('sha256')}")
         if pin else unknown],
        ["Cast3M", esc(f"version {oracle['version']}, archive SHA256 "
                       f"{oracle['archive_sha256']}, lanceur SHA256 "
                       f"{oracle['launcher_sha256']}")
         if verified else f"{tag(BLOCKED)} {esc(oracle_why)}"],
        ["Versions relevées à l'exécution",
         "<br>".join(map(esc, engine_versions)) or unknown],
        ["Manifeste du corpus (SHA256)",
         f"<code>{repo.hashes['corpus/manifest.json']}</code>"
         if "corpus/manifest.json" in repo.hashes else unknown]]
    meta += [[f"Manifeste {esc(m['rel'])} (SHA256"
              + (" du manifeste externe" if m["rel"] == SHARED_RECORD else "")
              + ")", f"<code>{esc(m['sha'])}</code>" if m["sha"] else unknown]
             for m in manifests if m["rel"] != "corpus/manifest.json"]

    total = sum(sum(c.values()) for _, c in domains)
    passed = sum(c["passed"] for _, c in domains)
    seen = [case_status(e["run"], e["case"], KEYS[0]) if e["fresh"]
            else UNMEASURED for e in cases]
    diffs = [case_status(e["run"], e["case"], KEYS[2]) if e["fresh"]
             else BLOCKED for e in cases]
    summary = [
        "<p><code>gibiane-blood</code> est un successeur indépendant de "
        "Cast3M en cours de développement. Ce document rapporte uniquement "
        "ce que les artefacts du dépôt démontrent au commit indiqué.</p><ul>",
        "<li>Couverture validée contre Cast3M : "
        + (f"{passed} sur {total} éléments inventoriés." if cov else unknown)
        + "</li>",
        "<li>Vérification analytique de Blood : "
        + (f"{seen.count('PASS')} cas PASS, {seen.count('FAIL')} FAIL, "
           f"{len(seen) - seen.count('PASS') - seen.count('FAIL')} non "
           f"mesurés, sur {len(seen)}." if cases else unknown) + "</li>",
        f"<li>{esc(holdout_line)}</li>" if holdout_line else "",
        "<li>Comparaison différentielle avec Cast3M : "
        + (f"{diffs.count('PASS')} cas PASS, {diffs.count('FAIL')} FAIL, "
           f"{len(diffs) - diffs.count('PASS') - diffs.count('FAIL')} sans "
           f"comparaison, sur {len(diffs)}." if verified and cases
           else tag(BLOCKED)) + "</li></ul>",
        "<p>Une réussite analytique ne prouve pas la compatibilité avec "
        "Cast3M. Aucune extrapolation au-delà des cas listés n'est "
        "faite.</p>", reviewed]

    oracle_block = (f"<details><summary>État de l'oracle</summary>"
                    f"<pre>{esc(oracle_doc)}</pre></details>"
                    if oracle_doc else "")
    summary.append(milestone_block(repo, seen, domains, revs, verified))
    sections = [
        ("Résumé et portée des preuves", "".join(summary)),
        ("Méthodologie de validation différentielle",
         method_section(manifests) + oracle_block),
        ("Niveaux de preuve et base .dgibi", proof),
        ("Architecture de gibiane-blood", architecture),
        ("Couverture Gibiane / Cast3M",
         coverage_section(repo, cov, domains)),
        ("Résultats numériques", results_section(repo, cases, verified)),
        ("Holdout de l'incrément 4", holdout),
        ("Performances et mémoire", performance_section(cases) + scaling),
    ]
    sections.append(("Revues, limites et reproductibilité",
                     review_section(repo, revs, runs, git, why)))
    pending = ("<p>Points ouverts : " + esc(" ; ".join(why)) + ".</p>"
               if why else "")
    body = "".join(f"<section><h2>{i}. {esc(t)}</h2>{c}</section>"
                   for i, (t, c) in enumerate(sections, 2))
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        f"<title>gibiane-blood : {status.lower()}</title>"
        f"<style>{CSS}</style></head><body><header>"
        "<h1>gibiane-blood : compatibilité Gibiane / Cast3M d'un moteur "
        "indépendant écrit en Blood</h1>"
        f'<div class="banner"><strong>{status}</strong>{pending}</div>'
        "<h2>1. Métadonnées de reproductibilité</h2>"
        + table(["élément", "valeur"], meta, "wrap")
        + f"</header><main>{body}</main></body></html>\n")


def main(argv=None):
    here = pathlib.Path(__file__).resolve()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=here.parents[1])
    ap.add_argument("--out", type=pathlib.Path,
                    help="default: <root>/paper/paper.html")
    ap.add_argument("--holdout-run", type=pathlib.Path,
                    help="a later holdout summary.json inside --root, shown "
                         "beside the reference; relative to --root")
    a = ap.parse_args(argv)
    if not a.root.is_dir():
        ap.error(f"not a directory: {a.root}")
    run = a.holdout_run and (a.root / a.holdout_run).resolve()
    if run and not (run.is_file() and run.is_relative_to(a.root.resolve())):
        ap.error(f"--holdout-run: not a file inside --root: {a.holdout_run}")
    out = a.out or a.root / "paper/paper.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(a.root, out, run), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
