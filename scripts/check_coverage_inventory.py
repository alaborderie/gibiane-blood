#!/usr/bin/env python3
"""Validate and render the Gibiane / Cast3M coverage inventory.

  check_coverage_inventory.py --check [--root DIR] [--min-items N]
        [--oracle-manifest PATH]
  check_coverage_inventory.py --render OUT.md [--root DIR] [--min-items N]
        [--oracle-manifest PATH]

A passed item needs what the real tools write: an installed oracle manifest
(scripts/install_cast3m.sh) and a harness/run_suite.py summary whose
proof_tiers say oracle_verified with that manifest's launcher, under evidence/
beside its raw outputs. For each cited case every repeat of both engines must
give the verdicts again, and the deck must hold an execution witness: a
compared result printed directly from the item's operator, alone on the one
line of each run that starts with its label. A call merely
present in the deck is exposure, never proof. Every derived field
is also rebuilt from the registered runs by inventory/map_evidence.py.

Stdlib only. --check exits 0 when every audit invariant holds and 1 otherwise.
--render validates first, then writes a deterministic Markdown report.
"""
import argparse
import datetime
import importlib.util
import json
import pathlib
import re
import sys

SCHEMA = "gibiane-coverage/v1"
STATUSES = ("passed", "failed", "blocked", "untested")
DEFAULT_MIN_ITEMS = 373
REFERENCE_COUNTS = (1578, 1457, 1300)
REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SHARED_ORACLE_MANIFEST = pathlib.Path(
    str(pathlib.Path.home()) + "/.local/share/gibiane-benchmark/oracle-manifest.json")
FORBIDDEN_SUM_KEYS = {
    "sum", "sums", "total",
    "sumtotal", "totalsum", "summedtotal", "combinedtotal", "grandtotal",
    "cumulativetotal", "totalcombined", "mergedtotal", "aggregatetotal",
    "sumcount", "totalcount", "grandcount", "combinedcount", "mergedcount",
    "cumulativecount", "aggregatecount",
    "aggregatesum", "cumulativesum", "mergedsum", "grandsum", "combinedsum",
}
COMBINED_TOTAL_RE = re.compile(
    r"\b(?:combined|grand|aggregate|summed|cumulative|merged|sum)\s+total\b|"
    r"\bsum\s+of\s+(?:all\s+)?(?:the\s+)?(?:(?:three|3)\s+)?"
    r"(?:sources|references|counts|denominators)\b|"
    r"\btotal\s+(?:of|across)\s+(?:all\s+)?(?:the\s+)?(?:(?:three|3)\s+)?"
    r"(?:sources|references|counts|denominators)\b|"
    r"\b(?:combined|summed|added|cumulated)\s+(?:across|together)\b",
    re.IGNORECASE)
NEGATION_RE = re.compile(
    r"(?:\b(?:no|not|never|non|without|nor|pas|sans|jamais|ne|avoid)\b|"
    r"\bdo\s+not\b|\bmust\s+not\b|\bdon['\u2019]t\b)",
    re.IGNORECASE)
CLAUSE_BOUNDARIES = ".;!?,:\r\n"
NUMERIC_TOTAL_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:[,\s_]\d{3})+|\d{4,})(?!\d)")


def _normalized_key(key_text):
    return re.sub(r"[^a-z0-9]", "", key_text.lower())


def load_json_file(path):
    def reject_constant(value):
        raise ValueError(f"invalid JSON constant {value!r}")

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    try:
        return json.loads(text, parse_constant=reject_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc


def _is_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_repo_relative_path(rel):
    if not _is_nonempty_str(rel):
        return False
    if "\x00" in rel:
        return False
    posix = pathlib.PurePosixPath(rel)
    windows = pathlib.PureWindowsPath(rel)
    if posix.is_absolute() or windows.is_absolute() or windows.drive:
        return False
    parts = posix.parts
    if ".." in parts:
        return False
    # Catch backslash-separated traversal on POSIX hosts as well.
    if ".." in rel.replace("\\", "/").split("/"):
        return False
    return True


def _resolve_evidence(root_resolved, rel):
    if not _is_repo_relative_path(rel):
        return None, (
            "evidence path must be a repo-relative path without '..': "
            f"{rel!r}")
    candidate = root_resolved / pathlib.Path(rel)
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        return None, f"evidence file missing or unreadable: {rel} ({exc})"
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        return None, f"evidence path escapes repository root: {rel}"
    if not resolved.is_file():
        return None, f"evidence path is not a regular file: {rel}"
    try:
        size = resolved.stat().st_size
    except OSError as exc:
        return None, f"cannot stat evidence file {rel}: {exc}"
    if size <= 0:
        return None, f"evidence file is empty: {rel}"
    return resolved, None


_spec = importlib.util.spec_from_file_location(
    "map_evidence", REPO_ROOT / "inventory" / "map_evidence.py")
MAPPER = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MAPPER)


def _is_sha256(value):
    return isinstance(value, str) and \
        re.fullmatch("[0-9a-f]{64}", value) is not None


def _instant(value):
    """A timezone-aware ISO date, else None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _load_verified_manifest(path):
    """((launcher_sha256, installed_at), None) for a real install record."""
    if not path.is_file():
        return None, f"oracle manifest not found: {path}"
    try:
        data = load_json_file(path)
    except ValueError as exc:
        return None, str(exc)
    if not isinstance(data, dict):
        return None, f"{path}: oracle manifest must be a JSON object"
    if "status" in data:
        return None, f"{path}: oracle is {data.get('status')!r}, not installed"
    bad = [key for key in ("archive_sha256", "launcher_sha256")
           if not _is_sha256(data.get(key))]
    if data.get("version") in (None, "", "unknown"):
        bad.append("version")
    installed = _instant(data.get("installed_at"))
    if installed is None:
        bad.append("installed_at")
    if bad:
        return None, f"{path}: incomplete oracle manifest: {', '.join(bad)}"
    return (data["launcher_sha256"], installed), None


def _verified_manifest_shas(root, explicit_manifest, cache):
    if "shas" in cache:
        return cache["shas"], cache["errors"]
    if explicit_manifest is not None:
        explicit = pathlib.Path(explicit_manifest)
        if not explicit.is_absolute():
            rooted = root / explicit
            if rooted.is_file():
                explicit = rooted
        candidates = [explicit]
    else:
        candidates = [
            root / "oracle-manifest.json",
            root / "oracle" / "oracle-manifest.json",
            SHARED_ORACLE_MANIFEST,
        ]

    shas = []
    problems = []
    found = False
    for candidate in candidates:
        if not candidate.is_file():
            if explicit_manifest is not None:
                problems.append(f"oracle manifest not found: {candidate}")
            continue
        found = True
        record, error = _load_verified_manifest(candidate)
        if error:
            problems.append(error)
        else:
            shas.append(record)

    if not shas:
        if not found and explicit_manifest is None:
            problems = ["no oracle-manifest.json found"]
        problems.append(
            "no verified oracle-manifest.json found; passed items are "
            "forbidden")
        cache["shas"], cache["errors"] = [], problems
        return [], problems
    cache["shas"], cache["errors"] = shas, []
    return shas, []


def _same_clause_prefix(text, start):
    index = start
    while index > 0 and text[index - 1] not in CLAUSE_BOUNDARIES:
        index -= 1
    return text[index:start]


def _same_clause_suffix(text, start):
    index = start
    while index < len(text) and text[index] not in CLAUSE_BOUNDARIES:
        index += 1
    return text[start:index]


def _claims_concrete_total(text):
    for match in NUMERIC_TOTAL_RE.finditer(text):
        if len(re.sub(r"\D", "", match.group(0))) >= 4:
            return True
    return False


def _claims_combined_total(text):
    for match in COMBINED_TOTAL_RE.finditer(text):
        prefix = _same_clause_prefix(text, match.start())
        suffix = _same_clause_suffix(text, match.end())
        negated = NEGATION_RE.search(prefix) is not None
        concrete = _claims_concrete_total(suffix)
        if negated and not concrete:
            continue
        return True
    return False


def _scan_meta_for_sums(value, label, errors, note_context=False):
    if isinstance(value, dict):
        for key, sub in value.items():
            key_text = key if isinstance(key, str) else str(key)
            normalized_key = _normalized_key(key_text)
            if "4335" in re.sub(r"[,\s_]", "", key_text):
                errors.append(f"{label}: forbidden combined total key {key_text!r}")
            if normalized_key in FORBIDDEN_SUM_KEYS:
                errors.append(f"{label}: forbidden summed-total key {key_text!r}")
            lower_key = key_text.lower()
            child_note = note_context or lower_key == "note" or \
                "reconciliation" in lower_key
            _scan_meta_for_sums(
                sub, f"{label}.{key_text}", errors, child_note)
    elif isinstance(value, list):
        for index, sub in enumerate(value):
            _scan_meta_for_sums(sub, f"{label}[{index}]", errors, note_context)
    elif isinstance(value, bool):
        return
    elif isinstance(value, (int, float)):
        if value == 4335:
            errors.append(f"{label}: forbidden combined total value {value!r}")
    elif isinstance(value, str):
        normalized = re.sub(r"[,\s_]", "", value)
        if "4335" in normalized:
            errors.append(f"{label}: forbidden combined total value in text")
        if note_context and _claims_combined_total(value):
            errors.append(f"{label}: reconciliation note claims a combined total")


def _is_negative(key):
    return key.startswith("negative/") or key in MAPPER.NEGATIVE_ITEMS


def _case_problems(root, key, entry, summary, record):
    """Why this recorded case cannot prove that the item matches Cast3M."""
    run_dir = pathlib.PurePosixPath(entry).parent
    try:
        spec, runs, _ = MAPPER.verify_case(
            root, run_dir, summary.get("repeats"), record,
            MAPPER.load_specs(root))
        if spec is None:
            return ["has no versioned deck and expected values"]
        deck = MAPPER.read_deck(root, record)
    except (MAPPER.Stale, OSError, KeyError, TypeError, ValueError) as exc:
        return [f"cannot be re-derived: {exc}"]
    problems = [f"{name} is {value!r}, not 'PASS'"
                for name, value in record["status"].items() if value != "PASS"]
    detector = MAPPER.DETECTORS.get(key)
    if detector is None:
        problems.append(f"nothing links {key} to a deck; add a detector")
    elif not detector(deck):
        problems.append(f"does not exercise {key}")
    elif key not in MAPPER.WITNESSED:
        # Finding the text of a call does not show that it ran.
        problems.append(
            f"mentions {key}, but no run output can show it was executed; "
            "that needs an engine trace")
    else:
        labels = set(MAPPER.witnessed(key, deck)) & set(spec["quantities"])
        if not labels:
            problems.append(
                f"has no execution witness for {key}: no compared result is "
                "printed directly from it at top level")
        elif not any(all(MAPPER.compared_line(run, label)
                         for engine in runs.values() for run in engine)
                     for label in labels):
            problems.append(
                f"has no execution witness for {key}: a run does not print "
                "exactly one line holding its label and value alone")
    if bool(spec.get("expect_error")) != _is_negative(key):
        problems.append("is the wrong kind of deck (positive or negative)")
    elif spec.get("expect_error") and MAPPER.refused_as_unsupported(runs):
        problems.append("only shows an unsupported-feature refusal")
    return problems


def _validate_case_records(root, key, entry, summary, required_cases, label,
                           errors, seen):
    records = summary.get("cases")
    if not isinstance(records, list):
        errors.append(f"{label}: JSON evidence {entry} missing 'cases' list")
        return
    for record in records:
        if not isinstance(record, dict):
            errors.append(
                f"{label}: JSON evidence {entry} has non-object case record")
            continue
        case_id = record.get("id")
        if not isinstance(case_id, str) or case_id not in required_cases:
            continue
        seen.add(case_id)
        for problem in _case_problems(root, key, entry, summary, record):
            errors.append(
                f"{label}: JSON evidence {entry} case {case_id!r} {problem}")


def _field(value, *keys):
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _summary_problems(summary, manifests):
    """Why this harness summary cannot carry Cast3M agreement."""
    problems = []
    if summary.get("schema") != "gibiane-evidence/v1":
        problems.append("is not a gibiane-evidence/v1 summary")
    if _field(summary, "proof_tiers", "cast3m_numerical_comparison",
              "oracle_verified") is not True:
        problems.append("must have proof_tiers.cast3m_numerical_comparison."
                        "oracle_verified == true")
    named = [value for value in (
        _field(summary, "engines", "cast3m", "launcher_sha256"),
        summary.get("oracle_launcher_sha256")) if value is not None]
    if not named or not all(_is_sha256(value) for value in named):
        problems.append("must name the launcher in engines.cast3m.launcher_sha256")
    elif manifests:
        created = _instant(summary.get("created"))
        if not any(set(named) == {sha} and created and created >= installed
                   for sha, installed in manifests):
            problems.append("launcher_sha256 and date do not match a verified "
                            "oracle-manifest.json")
    return problems


def _validate_passed_item(root_resolved, key, item, label, required_cases,
                          explicit_manifest, manifest_cache, errors):
    evidence = item.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        errors.append(f"{label} is passed without non-empty evidence list")
        return

    json_summaries = []
    for entry in evidence:
        if not isinstance(entry, str):
            errors.append(f"{label} evidence entry must be a string: {entry!r}")
            continue
        resolved, error = _resolve_evidence(root_resolved, entry)
        if error:
            errors.append(f"{label}: {error}")
            continue
        pure = pathlib.PurePosixPath(entry)
        if pure.suffix.lower() != ".json":
            continue
        if pure.parts[0] != "evidence" or pure.name != "summary.json":
            errors.append(f"{label}: JSON evidence must be a harness "
                          f"evidence/**/summary.json: {entry}")
            continue
        try:
            summary = load_json_file(resolved)
        except ValueError as exc:
            errors.append(f"{label}: invalid JSON evidence {entry}: {exc}")
            continue
        if not isinstance(summary, dict):
            errors.append(f"{label}: JSON evidence must be an object: {entry}")
            continue
        json_summaries.append((entry, summary))

    if not json_summaries:
        errors.append(
            f"{label}: passed item must cite at least one valid JSON evidence summary")

    verified_shas, manifest_errors = _verified_manifest_shas(
        root_resolved, explicit_manifest, manifest_cache)
    if not verified_shas:
        for message in manifest_errors:
            errors.append(f"{label}: {message}")

    for entry, summary in json_summaries:
        for problem in _summary_problems(summary, verified_shas):
            errors.append(f"{label}: JSON evidence {entry} {problem}")

    if json_summaries and required_cases:
        seen = set()
        for entry, summary in json_summaries:
            _validate_case_records(
                root_resolved, key, entry, summary, required_cases, label,
                errors, seen)
        for case_id in required_cases:
            if case_id not in seen:
                errors.append(
                    f"{label}: case {case_id!r} missing from cited JSON evidence summary")


def _validate_derived(root, path, data):
    """Exposure, statuses and ledger must be what the registered runs give."""
    if _field(data, "denominator", "is_lower_bound") is not True:
        return [f"{path}: denominator.is_lower_bound must be true"]
    try:
        fresh = MAPPER.build(data, root)
    except (MAPPER.Stale, OSError, KeyError, TypeError, ValueError) as exc:
        return [f"{path}: evidence does not support the inventory: {exc}"]
    if fresh != data:
        return [f"{path}: differs from inventory/map_evidence.py rebuild; "
                "run it with --write"]
    return []


def validate_coverage(root, min_items, oracle_manifest=None):
    errors = []
    path = root / "inventory" / "gibiane_coverage.json"
    try:
        data = load_json_file(path)
    except ValueError as exc:
        return [str(exc)]
    if not isinstance(data, dict):
        return [f"{path}: top-level JSON value must be an object"]
    if data.get("schema") != SCHEMA:
        errors.append(f"{path}: schema must be {SCHEMA!r}, got {data.get('schema')!r}")
    domains = data.get("domains")
    if not isinstance(domains, list):
        errors.append(f"{path}: 'domains' must be a list")
        return errors

    root_resolved = root.resolve()
    manifest_cache = {}
    domain_ids = set()
    item_keys = set()
    total_items = 0

    for d_index, domain in enumerate(domains):
        if not isinstance(domain, dict):
            errors.append(f"{path}: domains[{d_index}] must be an object")
            continue
        domain_id = domain.get("id")
        if not _is_nonempty_str(domain_id):
            errors.append(f"{path}: domains[{d_index}] has invalid or missing id")
            domain_id = f"<domains[{d_index}]>"
        elif domain_id in domain_ids:
            errors.append(f"{path}: duplicate domain id {domain_id!r}")
        else:
            domain_ids.add(domain_id)
        items = domain.get("items")
        if not isinstance(items, list):
            errors.append(f"{path}: domain {domain_id!r} 'items' must be a list")
            continue
        for i_index, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append(
                    f"{path}: {domain_id} item {i_index} must be an object")
                continue
            total_items += 1
            name = item.get("name")
            if not _is_nonempty_str(name):
                errors.append(
                    f"{path}: {domain_id} item {i_index} has invalid or missing name")
                label = f"{domain_id}/<item {i_index}>"
            else:
                label = f"{domain_id}/{name}"
                key = (domain_id, name)
                if key in item_keys:
                    errors.append(f"{path}: duplicate item {label}")
                else:
                    item_keys.add(key)
            status = item.get("status")
            if not isinstance(status, str) or status not in STATUSES:
                errors.append(
                    f"{path}: {label} has invalid status {status!r}; "
                    f"expected one of {', '.join(STATUSES)}")
                continue
            if status == "passed":
                cases = item.get("cases")
                required_cases = []
                if not isinstance(cases, list) or not cases:
                    errors.append(
                        f"{path}: {label} is passed without a non-empty 'cases' list")
                else:
                    for case_id in cases:
                        if not _is_nonempty_str(case_id):
                            errors.append(
                                f"{path}: {label} has invalid case id {case_id!r}")
                        else:
                            required_cases.append(case_id)
                _validate_passed_item(
                    root_resolved, f"{domain_id}/{name}", item,
                    f"{path}: {label}", required_cases,
                    oracle_manifest, manifest_cache, errors)
            elif status in ("blocked", "failed"):
                if not _is_nonempty_str(item.get("reason")):
                    errors.append(
                        f"{path}: {label} is {status} without a non-empty reason")

    if not errors:
        errors.extend(_validate_derived(root_resolved, path, data))

    if total_items < min_items:
        errors.append(
            f"{path}: total item count {total_items} is below minimum {min_items}; "
            "items must not be dropped from the denominator")
    return errors


def _counts_from_reference_sources(sources, label, errors):
    if not isinstance(sources, list):
        errors.append(f"{label}: reference sources must be a list")
        return None
    if len(sources) != 3:
        errors.append(
            f"{label}: expected exactly 3 reference sources, got {len(sources)}")
    counts = []
    for index, source in enumerate(sources):
        if not isinstance(source, dict):
            errors.append(f"{label}: source {index} must be an object")
            continue
        count = source.get("count")
        if not _is_int(count):
            errors.append(f"{label}: source {index} has non-integer count {count!r}")
            continue
        counts.append(count)
    if sorted(counts) != sorted(REFERENCE_COUNTS):
        errors.append(
            f"{label}: reference counts must be {REFERENCE_COUNTS} kept separate, "
            f"got {counts}")
    if len(set(counts)) != len(counts):
        errors.append(f"{label}: reference counts must be distinct, got {counts}")
    return counts


def _reject_aggregated_totals(mapping, label, errors):
    for key, value in mapping.items():
        if not isinstance(key, str):
            continue
        if _normalized_key(key) in FORBIDDEN_SUM_KEYS and value not in (None, False):
            errors.append(f"{label}: aggregated total field {key!r} is forbidden")


def validate_meta(root):
    errors = []
    path = root / "inventory" / "dgibi_catalog_meta.json"
    if not path.exists():
        return errors
    try:
        data = load_json_file(path)
    except ValueError as exc:
        return [str(exc)]
    if not isinstance(data, dict):
        return [f"{path}: top-level JSON value must be an object"]

    _scan_meta_for_sums(data, str(path), errors)

    rc = data.get("reference_counts")
    if not isinstance(rc, dict):
        errors.append(f"{path}: 'reference_counts' must be an object")
        rc = None
    else:
        _reject_aggregated_totals(rc, path, errors)
        if rc.get("summed_total_defined") is not False:
            errors.append(
                f"{path}: reference_counts.summed_total_defined must be false")
        _counts_from_reference_sources(
            rc.get("sources"), f"{path}: reference_counts", errors)
        has_note = _is_nonempty_str(rc.get("reconciliation_note")) or \
            _is_nonempty_str(rc.get("note"))
        has_non_cumulative = rc.get("non_cumulative") is True or \
            data.get("non_cumulative") is True
        if not (has_note or has_non_cumulative):
            errors.append(
                f"{path}: missing non-cumulative flag or reconciliation note")

    local = data.get("local_catalog_v1")
    if not isinstance(local, dict):
        errors.append(f"{path}: 'local_catalog_v1' must be an object")
        return errors
    catalog_count = local.get("count")
    if catalog_count != 1300 or not _is_int(catalog_count):
        errors.append(
            f"{path}: local_catalog_v1.count must be 1300, got {catalog_count!r}")
        if not _is_int(catalog_count):
            catalog_count = 1300

    stages = local.get("verification_stages")
    if not isinstance(stages, dict):
        errors.append(f"{path}: local_catalog_v1.verification_stages must be an object")
    else:
        stage_order_raw = stages.get("stage_order")
        stage_counts = stages.get("counts")
        stage_order = []
        if not isinstance(stage_order_raw, list) or not stage_order_raw:
            errors.append(f"{path}: verification_stages.stage_order must be a list")
        else:
            for index, stage in enumerate(stage_order_raw):
                if not _is_nonempty_str(stage):
                    errors.append(
                        f"{path}: verification_stages.stage_order[{index}] "
                        "must be a non-empty string")
                elif stage in stage_order:
                    errors.append(
                        f"{path}: duplicate verification stage {stage!r} in stage_order")
                else:
                    stage_order.append(stage)
        if not isinstance(stage_counts, dict):
            errors.append(f"{path}: verification_stages.counts must be an object")
            stage_counts = {}
        if stages.get("all_1300_blocked") is not None and \
                not isinstance(stages.get("all_1300_blocked"), bool):
            errors.append(
                f"{path}: verification_stages.all_1300_blocked must be a boolean")
        all_blocked = stages.get("all_1300_blocked") is True
        for stage in stage_order:
            if stage not in stage_counts:
                errors.append(
                    f"{path}: verification stage {stage!r} has no recorded counts")
                continue
            counts = stage_counts[stage]
            if not isinstance(counts, dict):
                errors.append(
                    f"{path}: verification stage {stage!r} counts must be an object")
                continue
            total = 0
            valid = True
            for status, count in counts.items():
                if not _is_int(count) or count < 0:
                    errors.append(
                        f"{path}: verification stage {stage!r} status {status!r} "
                        f"has invalid count {count!r}")
                    valid = False
                    continue
                total += count
            if valid and total != catalog_count:
                errors.append(
                    f"{path}: verification stage {stage!r} counts sum to {total}, "
                    f"expected {catalog_count}")
            if all_blocked and counts.get("blocked") != catalog_count:
                errors.append(
                    f"{path}: verification stage {stage!r} must be blocked for all "
                    f"{catalog_count} entries")
        extra_stages = [s for s in stage_counts if s not in stage_order]
        if extra_stages:
            errors.append(
                f"{path}: verification stages missing from stage_order: {extra_stages}")

    casing = local.get("casing_audit")
    if casing is not None:
        if not isinstance(casing, dict):
            errors.append(f"{path}: local_catalog_v1.casing_audit must be an object")
        else:
            if casing.get("count") != catalog_count:
                errors.append(
                    f"{path}: casing_audit.count must equal {catalog_count}")
            mixed = casing.get("mixed_case_filename_count")
            lower = casing.get("lowercase_filename_count")
            if not _is_int(mixed) or not _is_int(lower) or \
                    mixed + lower != catalog_count:
                errors.append(
                    f"{path}: casing_audit filename counts must sum to {catalog_count}")
            if casing.get("case_insensitive_path_collisions") != 0:
                errors.append(
                    f"{path}: casing_audit.case_insensitive_path_collisions must be 0")

    snapshot = local.get("source_snapshot")
    if snapshot is not None:
        if not isinstance(snapshot, dict):
            errors.append(f"{path}: local_catalog_v1.source_snapshot must be an object")
        else:
            dgibi_dir = snapshot.get("dgibi_directory")
            if dgibi_dir is not None:
                if not isinstance(dgibi_dir, dict):
                    errors.append(
                        f"{path}: source_snapshot.dgibi_directory must be an object")
                else:
                    entry_count = dgibi_dir.get("entry_count")
                    file_count = dgibi_dir.get("dgibi_file_count")
                    companion = dgibi_dir.get("companion_file_count")
                    if entry_count != catalog_count:
                        errors.append(
                            f"{path}: dgibi_directory.entry_count must equal "
                            f"{catalog_count}")
                    if file_count is not None and file_count != catalog_count:
                        errors.append(
                            f"{path}: dgibi_directory.dgibi_file_count must equal "
                            f"{catalog_count}")
                    if companion is not None and companion != 0:
                        errors.append(
                            f"{path}: dgibi_directory.companion_file_count must be 0")
                    if _is_int(file_count) and _is_int(companion) and \
                            _is_int(entry_count) and \
                            file_count + companion != entry_count:
                        errors.append(
                            f"{path}: dgibi_directory counts are inconsistent")

    local_rc = local.get("reference_counts")
    if local_rc is not None:
        if not isinstance(local_rc, dict):
            errors.append(f"{path}: local_catalog_v1.reference_counts must be an object")
        else:
            refs = local_rc.get("references")
            if not isinstance(refs, dict):
                errors.append(
                    f"{path}: local_catalog_v1.reference_counts.references "
                    "must be an object")
            else:
                _counts_from_reference_sources(
                    list(refs.values()),
                    f"{path}: local_catalog_v1.reference_counts.references",
                    errors)
            integrity = local_rc.get("denominator_integrity")
            if not isinstance(integrity, dict):
                errors.append(
                    f"{path}: local_catalog_v1.reference_counts.denominator_integrity "
                    "must be an object")
            else:
                _reject_aggregated_totals(
                    integrity,
                    f"{path}: local_catalog_v1.reference_counts.denominator_integrity",
                    errors)
                if integrity.get("reference_counts_kept_separate") is not True:
                    errors.append(
                        f"{path}: denominator_integrity.reference_counts_kept_separate "
                        "must be true")
                if integrity.get("summed_total_defined") is not False:
                    errors.append(
                        f"{path}: denominator_integrity.summed_total_defined "
                        "must be false")
                if not _is_nonempty_str(integrity.get("note")) and \
                        not (local_rc.get("non_cumulative") is True or
                             integrity.get("non_cumulative") is True):
                    errors.append(
                        f"{path}: denominator_integrity reconciliation note "
                        "is missing")

    return errors


def validate(root, min_items=DEFAULT_MIN_ITEMS, oracle_manifest=None):
    root = pathlib.Path(root)
    errors = []
    if not root.is_dir():
        return [f"repository root is not a directory: {root}"]
    errors.extend(validate_coverage(root, min_items, oracle_manifest))
    errors.extend(validate_meta(root))
    return errors


def collect_counts(coverage):
    domains = []
    totals = {status: 0 for status in STATUSES}
    totals["total"] = 0
    raw_domains = coverage.get("domains", []) if isinstance(coverage, dict) else []
    if not isinstance(raw_domains, list):
        raw_domains = []
    for domain in raw_domains:
        if not isinstance(domain, dict):
            continue
        counts = {status: 0 for status in STATUSES}
        items = domain.get("items", [])
        if not isinstance(items, list):
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            status = item.get("status")
            if status in counts:
                counts[status] += 1
                totals[status] += 1
        counts["total"] = len(items)
        totals["total"] += len(items)
        domains.append((domain.get("id", ""), counts))
    return domains, totals


def _percent(count, total):
    return 100.0 * count / total if total else 0.0


def render_markdown(root):
    root = pathlib.Path(root)
    coverage = load_json_file(root / "inventory" / "gibiane_coverage.json")
    meta_path = root / "inventory" / "dgibi_catalog_meta.json"
    meta = load_json_file(meta_path) if meta_path.exists() else None

    domains, totals = collect_counts(coverage)
    total = totals["total"]
    lines = [
        "# Gibiane / Cast3M coverage inventory",
        "",
        "Deterministic report generated by `scripts/check_coverage_inventory.py "
        "--render` from `inventory/gibiane_coverage.json`.",
        "",
        f"- schema: `{coverage.get('schema', '')}`",
        f"- date: `{coverage.get('date', '')}`",
        "",
        "## Overall coverage",
        "",
        f"- total items: {total}",
        f"- passed: {totals['passed']}/{total} "
        f"({_percent(totals['passed'], total):.1f}%)",
        f"- failed: {totals['failed']}/{total} "
        f"({_percent(totals['failed'], total):.1f}%)",
        f"- blocked: {totals['blocked']}/{total} "
        f"({_percent(totals['blocked'], total):.1f}%)",
        f"- untested: {totals['untested']}/{total} "
        f"({_percent(totals['untested'], total):.1f}%)",
        "",
        "## Coverage by domain",
        "",
        "| domain | passed | failed | blocked | untested | total |",
        "|---|---|---|---|---|---|",
    ]
    for domain_id, counts in domains:
        lines.append(
            f"| {domain_id} | {counts['passed']} | {counts['failed']} | "
            f"{counts['blocked']} | {counts['untested']} | {counts['total']} |")
    lines.append(
        f"| **total** | {totals['passed']} | {totals['failed']} | "
        f"{totals['blocked']} | {totals['untested']} | {totals['total']} |")
    lines += [
        "",
        "All non-passed statuses remain in the denominator; no item is excluded.",
        "",
        "## .dgibi base reconciliation",
        "",
        "The reference denominators below are separate overlapping snapshots. "
        "They are never summed.",
        "",
    ]

    sources = []
    reconciliation_note = ""
    if isinstance(meta, dict):
        rc = meta.get("reference_counts")
        if isinstance(rc, dict):
            note = rc.get("reconciliation_note") or rc.get("note")
            reconciliation_note = note if isinstance(note, str) else ""
            if isinstance(rc.get("sources"), list):
                for source in rc["sources"]:
                    if isinstance(source, dict):
                        sources.append(source)
        if not sources:
            local = meta.get("local_catalog_v1")
            local_rc = local.get("reference_counts") if isinstance(local, dict) else None
            refs = local_rc.get("references") if isinstance(local_rc, dict) else None
            if isinstance(refs, dict):
                for key, source in refs.items():
                    if isinstance(source, dict):
                        entry = dict(source)
                        entry.setdefault("id", key)
                        sources.append(entry)
            if not reconciliation_note and isinstance(local_rc, dict):
                integrity = local_rc.get("denominator_integrity")
                if isinstance(integrity, dict) and \
                        isinstance(integrity.get("note"), str):
                    reconciliation_note = integrity["note"]

    if sources:
        lines += [
            "| source | label | count | scope |",
            "|---|---|---|---|",
        ]
        for source in sources:
            count = source.get("count")
            count_text = f"{count:,}" if _is_int(count) else str(count)
            label = source.get("label", "")
            scope = (source.get("count_unit") or source.get("scope") or
                     source.get("count_kind") or "")
            lines.append(
                f"| {source.get('id', '')} | {label} | {count_text} | {scope} |")
        if reconciliation_note:
            lines += ["", reconciliation_note]
    else:
        lines.append("`inventory/dgibi_catalog_meta.json` has no reference sources.")

    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Validate or render the Gibiane coverage inventory.")
    parser.add_argument("--check", action="store_true",
                        help="validate inventory invariants (default mode)")
    parser.add_argument("--render", metavar="OUT_PATH",
                        help="render a deterministic Markdown report")
    parser.add_argument("--root", default=str(REPO_ROOT),
                        help="repository root (default: repository root)")
    parser.add_argument("--min-items", type=int, default=DEFAULT_MIN_ITEMS,
                        help=f"minimum total item count (default: {DEFAULT_MIN_ITEMS})")
    parser.add_argument("--oracle-manifest", metavar="PATH", default=None,
                        help="verified oracle-manifest.json to use for passed evidence")
    args = parser.parse_args(argv)

    if args.check and args.render:
        parser.error("--check and --render are mutually exclusive")

    root = pathlib.Path(args.root)
    errors = validate(root, args.min_items, args.oracle_manifest)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print(f"FAILED: {len(errors)} invariant error(s)", file=sys.stderr)
        return 1

    if args.render:
        output = pathlib.Path(args.render)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(render_markdown(root), encoding="utf-8")
        print(f"Rendered {output}")
        return 0

    coverage = load_json_file(root / "inventory" / "gibiane_coverage.json")
    _, totals = collect_counts(coverage)
    print(
        f"OK: {totals['total']} items "
        f"({totals['passed']} passed, {totals['failed']} failed, "
        f"{totals['blocked']} blocked, {totals['untested']} untested)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
