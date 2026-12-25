#!/usr/bin/env python3
"""Acquire permissive third-party .dgibi files with pinned provenance.

Fetches only explicitly verified permissive-licensed sources into
corpus/third_party/<source_id>/ and writes corpus/third_party/manifest.json.
Every file is pinned to an immutable commit SHA or Zenodo record DOI and
hashed with SHA256. Upstream license texts and attribution notices are kept
next to the files.

Use --verify for offline verification of the existing tree and manifest.
These are real-world compatibility inputs: parsing or executing them never
counts as PASS. Only a real Cast3M oracle differential run can unblock the
numeric comparison stage.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "corpus/third_party"
MANIFEST = OUT_DIR / "manifest.json"
SCHEMA = "gibiane-third-party-corpus/v1"
MAX_BYTES = 5 * 1024 * 1024
ALLOWED_LICENSES = ("CC0-1.0", "MIT", "BSD-3-Clause", "CC-BY-4.0")
STAGES = {
    "inventory": "pass",
    "parse": "not_run",
    "execute": "not_run",
    "internal_assertions": "not_run",
    "oracle_numeric_compare": "blocked",
}
BINARY_EXTS = {
    ".bdf", ".bin", ".dll", ".eso", ".exe", ".gif", ".gz", ".h5", ".ico",
    ".jpeg", ".jpg", ".mat", ".pdf", ".pdb", ".png", ".puml", ".so", ".svg",
    ".tar", ".tgz", ".trmd", ".xlsx", ".zip",
}

# Pinned at 2026-12-24 from each repository's default branch head.
SOURCES = [
    {
        "source_id": "fz-cast3m",
        "provider": "github",
        "repo": "Funz/fz-Cast3M",
        "pinned_ref": "c4038746236f482a9336bd01a76c081d04472b47",
        "license": "BSD-3-Clause",
        "license_path": "LICENSE",
        "files": [
            "examples/Cast3m/outvar.dgibi",
            "examples/Cast3m/poutre.dgibi",
            "examples/Cast3m/poutre_parametric.dgibi",
        ],
    },
    {
        "source_id": "kd-railway",
        "provider": "github",
        "repo": "lekhuong/KD-Railway",
        "pinned_ref": "14bd33d83949a0313df540278d12d804e790d881",
        "license": "CC0-1.0",
        "license_path": "LICENSE",
        "files": [
            "KD_Envelope.dgibi",
            "KD_ModeModal.dgibi",
            "KD_TimeHistory_Trains.dgibi",
            "KD_TimeHistory_Velocities.dgibi",
        ],
    },
    {
        "source_id": "dem-crack-surface-mesher",
        "provider": "github",
        "repo": "onajjar/dem-crack-surface-mesher",
        "pinned_ref": "bb2d7328ebc7c971689d15d48619be124cd66f9a",
        "license": "MIT",
        "license_path": "LICENSE",
        "files": [
            "examples/multiple-holes/output/"
            "castem_tool_ti60_crpa1_smfa5_numsp50_opmin1.dgibi",
            "examples/output/"
            "castem_tool_ti60_crpa1_smfa5_numsp50_opmin1.dgibi",
            "source_codes/castem_tool.dgibi",
            "source_codes/fuite_fissure.dgibi",
        ],
    },
    {
        "source_id": "zenodo-16934400",
        "provider": "zenodo",
        "record_id": "16934400",
        "pinned_ref": "10.5281/zenodo.16934400",
        "license": "CC-BY-4.0",
        "files": ["Laje_III_SBPEC.dgibi"],
    },
    {
        "source_id": "zenodo-8207501",
        "provider": "zenodo",
        "record_id": "8207501",
        "pinned_ref": "10.5281/zenodo.8207501",
        "license": "CC-BY-4.0",
        "files": ["microKIc_MF.dgibi"],
    },
]


# Authoritative code-side bindings used by offline --verify. A manifest cannot
# relabel a source or drop mandatory attribution without failing verification.
PINNED_SOURCES = {
    "fz-cast3m": {
        "license": "BSD-3-Clause",
        "pinned_ref": "c4038746236f482a9336bd01a76c081d04472b47",
        "upstream_url": "https://github.com/Funz/fz-Cast3M",
        "file_url_prefix":
            "https://raw.githubusercontent.com/Funz/fz-Cast3M/"
            "c4038746236f482a9336bd01a76c081d04472b47/",
    },
    "kd-railway": {
        "license": "CC0-1.0",
        "pinned_ref": "14bd33d83949a0313df540278d12d804e790d881",
        "upstream_url": "https://github.com/lekhuong/KD-Railway",
        "file_url_prefix":
            "https://raw.githubusercontent.com/lekhuong/KD-Railway/"
            "14bd33d83949a0313df540278d12d804e790d881/",
    },
    "dem-crack-surface-mesher": {
        "license": "MIT",
        "pinned_ref": "bb2d7328ebc7c971689d15d48619be124cd66f9a",
        "upstream_url":
            "https://github.com/onajjar/dem-crack-surface-mesher",
        "file_url_prefix":
            "https://raw.githubusercontent.com/onajjar/dem-crack-surface-mesher/"
            "bb2d7328ebc7c971689d15d48619be124cd66f9a/",
    },
    "zenodo-16934400": {
        "license": "CC-BY-4.0",
        "pinned_ref": "10.5281/zenodo.16934400",
        "upstream_url": "https://zenodo.org/records/16934400",
        "file_url_prefix":
            "https://zenodo.org/api/records/16934400/files/",
        "attribution_creators": (
            "Rodrigues, Philipe Queiroz",
            "Pereira, Eduardo",
            "Leitão, Fabio Fleming",
            "Andrade, Rodrigo Bezerra",
            "Oliveira, Hugo Luiz",
            "Siqueira, Gustavo Henrique",
        ),
    },
    "zenodo-8207501": {
        "license": "CC-BY-4.0",
        "pinned_ref": "10.5281/zenodo.8207501",
        "upstream_url": "https://zenodo.org/records/8207501",
        "file_url_prefix":
            "https://zenodo.org/api/records/8207501/files/",
        "attribution_creators": (
            "FIVEL Marc",
            "JOVER CARRASCO Elena",
        ),
    },
}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def resolve_contained(base_dir, rel_path):
    """Resolve rel_path under base_dir, rejecting traversal/absolute escapes.

    Rejects absolute paths, NUL/backslashes, '..' components, any symlink in
    any path component below base_dir (including the corpus and source
    directories), and targets resolving outside base_dir.
    """
    if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path:
        raise ValueError(f"invalid path {rel_path!r}")
    if rel_path.startswith(("/", "\\")) or "\\" in rel_path:
        raise ValueError(f"absolute or non-POSIX path rejected: {rel_path!r}")
    if re.match(r"^[A-Za-z]:", rel_path):
        raise ValueError(f"absolute drive path rejected: {rel_path!r}")
    pure = pathlib.PurePosixPath(rel_path)
    if pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"path traversal rejected: {rel_path!r}")
    base = pathlib.Path(base_dir).resolve()
    cur = base
    for part in pure.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(
                f"symlink rejected at {cur.relative_to(base).as_posix()!r}: "
                f"{rel_path!r}")
    target = (base / pure).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"path escapes base directory: {rel_path!r}")
    return target


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def http_get(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": "gibiane-third-party-corpus/1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def http_json(url):
    return json.loads(http_get(url).decode("utf-8"))


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as f:
        f.write(data)
        name = f.name
    pathlib.Path(name).chmod(0o644)
    os.replace(name, path)


def case_id(source_id, upstream_path):
    raw = str(pathlib.Path(upstream_path).with_suffix("")).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return f"tp_{source_id.replace('-', '_')}_{slug}"


def github_urls(src):
    ref = src["pinned_ref"]
    base = f"https://raw.githubusercontent.com/{src['repo']}/{ref}/"
    return {
        "upstream_url": f"https://github.com/{src['repo']}",
        "license_url": base + urllib.parse.quote(src["license_path"]),
        "file_url": lambda p: base + urllib.parse.quote(p),
    }


def fetch_github(src, dest):
    ref = src["pinned_ref"]
    urls = github_urls(src)
    tree_url = (
        f"https://api.github.com/repos/{src['repo']}/git/trees/{ref}"
        "?recursive=1")
    tree = http_json(tree_url)
    if tree.get("truncated"):
        raise RuntimeError(f"{src['source_id']}: git tree truncated")
    blobs = {
        t["path"]: t.get("size", 0)
        for t in tree.get("tree", [])
        if t.get("type") == "blob"
    }
    missing = [p for p in src["files"] if p not in blobs]
    if missing:
        raise RuntimeError(f"{src['source_id']}: missing files {missing}")

    skipped = []
    wanted = set(src["files"]) | {src["license_path"]}
    for path, size in sorted(blobs.items()):
        if path in wanted:
            continue
        ext = pathlib.Path(path).suffix.lower()
        if size > MAX_BYTES:
            skipped.append({
                "source_id": src["source_id"],
                "upstream_path": path,
                "size_bytes": size,
                "reason": f"individual file exceeds {MAX_BYTES} bytes",
            })
        elif ext in BINARY_EXTS:
            skipped.append({
                "source_id": src["source_id"],
                "upstream_path": path,
                "size_bytes": size,
                "reason": "non-.dgibi binary asset not downloaded",
            })

    license_data = http_get(urls["license_url"])
    if not license_data.strip() or b"<html" in license_data[:512].lower():
        raise RuntimeError(f"{src['source_id']}: invalid upstream license")
    license_file = f"corpus/third_party/{src['source_id']}/LICENSE"
    write_atomic(dest / "LICENSE", license_data)

    cases = []
    for path in src["files"]:
        if pathlib.Path(path).suffix.lower() != ".dgibi":
            raise RuntimeError(f"refusing non-.dgibi target {path}")
        if blobs[path] > MAX_BYTES:
            skipped.append({
                "source_id": src["source_id"],
                "upstream_path": path,
                "size_bytes": blobs[path],
                "reason": f"individual file exceeds {MAX_BYTES} bytes",
            })
            continue
        data = http_get(urls["file_url"](path))
        if len(data) > MAX_BYTES:
            raise RuntimeError(f"{src['source_id']}: {path} exceeds limit")
        target = dest / path
        write_atomic(target, data)
        cases.append({
            "id": case_id(src["source_id"], path),
            "source_id": src["source_id"],
            "license": src["license"],
            "upstream_url": urls["file_url"](path),
            "pinned_ref": ref,
            "file": f"corpus/third_party/{src['source_id']}/{path}",
            "sha256": sha256_bytes(data),
            "size_bytes": len(data),
            "kind": "third_party",
            "stages": dict(STAGES),
        })

    source_entry = {
        "source_id": src["source_id"],
        "upstream_url": urls["upstream_url"],
        "pinned_ref": ref,
        "pinned_ref_kind": "commit_sha",
        "license": src["license"],
        "license_url": urls["license_url"],
        "license_file": license_file,
        "license_sha256": sha256_bytes(license_data),
        "case_ids": [c["id"] for c in cases],
    }
    return source_entry, cases, skipped


def fetch_zenodo(src, dest):
    record_url = f"https://zenodo.org/records/{src['record_id']}"
    api_url = f"https://zenodo.org/api/records/{src['record_id']}"
    record = http_json(api_url)
    meta = record.get("metadata", {})
    lic = (meta.get("license") or {}).get("id")
    if (lic or "").lower() != src["license"].lower():
        raise RuntimeError(
            f"{src['source_id']}: license mismatch {lic!r} != {src['license']}")
    doi = record.get("doi")
    if doi != src["pinned_ref"]:
        raise RuntimeError(f"{src['source_id']}: DOI mismatch {doi!r}")
    remote = {f["key"]: f for f in record.get("files", [])}
    skipped = []
    cases = []
    for path in src["files"]:
        if pathlib.Path(path).suffix.lower() != ".dgibi":
            raise RuntimeError(f"refusing non-.dgibi target {path}")
        if path not in remote:
            raise RuntimeError(f"{src['source_id']}: missing {path}")
        f = remote[path]
        if f.get("size", 0) > MAX_BYTES:
            skipped.append({
                "source_id": src["source_id"],
                "upstream_path": path,
                "size_bytes": f["size"],
                "reason": f"individual file exceeds {MAX_BYTES} bytes",
            })
            continue
        file_url = (
            f"https://zenodo.org/api/records/{src['record_id']}/files/"
            f"{urllib.parse.quote(path)}/content")
        data = http_get(file_url)
        if len(data) > MAX_BYTES:
            raise RuntimeError(f"{src['source_id']}: {path} exceeds limit")
        write_atomic(dest / path, data)
        cases.append({
            "id": case_id(src["source_id"], path),
            "source_id": src["source_id"],
            "license": src["license"],
            "upstream_url": file_url,
            "pinned_ref": src["pinned_ref"],
            "file": f"corpus/third_party/{src['source_id']}/{path}",
            "sha256": sha256_bytes(data),
            "size_bytes": len(data),
            "kind": "third_party",
            "stages": dict(STAGES),
        })
    for key, f in sorted(remote.items()):
        if key in src["files"]:
            continue
        if f.get("size", 0) > MAX_BYTES:
            skipped.append({
                "source_id": src["source_id"],
                "upstream_path": key,
                "size_bytes": f["size"],
                "reason": f"individual file exceeds {MAX_BYTES} bytes",
            })

    license_url = "https://creativecommons.org/licenses/by/4.0/legalcode.txt"
    license_data = http_get(license_url)
    if not license_data.strip():
        raise RuntimeError(f"{src['source_id']}: empty license text")
    license_file = f"corpus/third_party/{src['source_id']}/LICENSE.txt"
    write_atomic(dest / "LICENSE.txt", license_data)
    creators = ", ".join(c.get("name", "") for c in meta.get("creators", []))
    notice = (
        f"Upstream: {src['upstream_url'] if 'upstream_url' in src else record_url}\n"
        f"Title: {meta.get('title', '')}\n"
        f"Creators: {creators}\n"
        f"Publication date: {meta.get('publication_date', '')}\n"
        f"Version: {meta.get('version', '')}\n"
        f"DOI: {doi}\n"
        f"License: {src['license']} ({license_url})\n"
    ).encode("utf-8")
    write_atomic(dest / "NOTICE.txt", notice)
    source_entry = {
        "source_id": src["source_id"],
        "upstream_url": record_url,
        "pinned_ref": src["pinned_ref"],
        "pinned_ref_kind": "doi",
        "license": src["license"],
        "license_url": license_url,
        "license_file": license_file,
        "license_sha256": sha256_bytes(license_data),
        "attribution_file": f"corpus/third_party/{src['source_id']}/NOTICE.txt",
        "case_ids": [c["id"] for c in cases],
    }
    return source_entry, cases, skipped


def build_manifest():
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)
    all_sources, all_cases, all_skipped = [], [], []
    for src in SOURCES:
        pin = PINNED_SOURCES.get(src["source_id"])
        if not pin or pin["license"] != src["license"] or pin[
                "pinned_ref"] != src["pinned_ref"]:
            raise RuntimeError(f"source spec disagrees with PINNED_SOURCES: "
                               f"{src['source_id']}")
        if src["license"] not in ALLOWED_LICENSES:
            raise RuntimeError(f"license not allowed: {src['license']}")
        dest = OUT_DIR / src["source_id"]
        dest.mkdir(parents=True)
        if src["provider"] == "github":
            entry, cases, skipped = fetch_github(src, dest)
        elif src["provider"] == "zenodo":
            entry, cases, skipped = fetch_zenodo(src, dest)
        else:
            raise RuntimeError(f"unknown provider {src['provider']}")
        all_sources.append(entry)
        all_cases.extend(cases)
        all_skipped.extend(skipped)
    manifest = {
        "schema": SCHEMA,
        "retrieved_at": datetime.date.today().isoformat(),
        "policy": {
            "purpose": (
                "Real-world third-party .dgibi files for parse, execution and "
                "Cast3M oracle-differential compatibility testing."),
            "compatibility_rule": (
                "These files NEVER get PASS on mere execution or clean parse. "
                "All stages except inventory start not_run/blocked; "
                "oracle_numeric_compare stays blocked until a real Cast3M "
                "oracle differential run proves every quantity."),
            "allowed_licenses": list(ALLOWED_LICENSES),
            "max_file_bytes": MAX_BYTES,
            "initial_stages": dict(STAGES),
            "no_fake_pass": (
                "inventory=pass only records acquisition; parse, execute, "
                "internal_assertions, oracle_numeric_compare are not passed."),
        },
        "sources": all_sources,
        "cases": all_cases,
        "skipped": all_skipped,
        "counts": {
            "sources": len(all_sources),
            "cases": len(all_cases),
            "dgibi_files": len(all_cases),
            "licenses": len(all_sources),
            "skipped": len(all_skipped),
        },
    }
    data = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    write_atomic(MANIFEST, data)
    return manifest


def verify(root=None):
    root = pathlib.Path(ROOT if root is None else root)
    manifest_path = root / "corpus/third_party/manifest.json"
    errors = []
    if not manifest_path.is_file():
        return [f"missing manifest: {manifest_path}"]
    try:
        m = json.loads(manifest_path.read_text())
    except Exception as e:
        return [f"invalid manifest JSON: {e}"]
    if m.get("schema") != SCHEMA:
        errors.append(f"bad schema: {m.get('schema')!r}")
    if "NEVER get PASS" not in json.dumps(m.get("policy", {})):
        errors.append("manifest policy missing no-fake-PASS rule")
    raw_sources = m.get("sources", [])
    source_ids = [s.get("source_id") for s in raw_sources
                  if isinstance(s, dict)]
    if len(raw_sources) != len(PINNED_SOURCES) or set(source_ids) != set(
            PINNED_SOURCES):
        errors.append(
            f"source ids {source_ids!r} != pinned {sorted(PINNED_SOURCES)!r}")
    sources = {s["source_id"]: s for s in raw_sources
               if isinstance(s, dict) and "source_id" in s}
    seen_ids = set()
    for c in m.get("cases", []):
        cid = c.get("id")
        if cid in seen_ids:
            errors.append(f"duplicate case id {cid}")
        seen_ids.add(cid)
        for key in ("id", "source_id", "license", "upstream_url",
                    "pinned_ref", "file", "sha256", "size_bytes", "kind",
                    "stages"):
            if key not in c:
                errors.append(f"{cid}: missing {key}")
        if c.get("kind") != "third_party":
            errors.append(f"{cid}: kind must be third_party")
        if c.get("license") not in ALLOWED_LICENSES:
            errors.append(f"{cid}: license not permissive {c.get('license')}")
        sid = c.get("source_id")
        expected = PINNED_SOURCES.get(sid)
        expected_dir = None
        if expected is None:
            errors.append(f"{cid}: unknown source_id {sid}")
        else:
            if c.get("license") != expected["license"]:
                errors.append(
                    f"{cid}: license {c.get('license')!r} != pinned "
                    f"{expected['license']!r}")
            if c.get("pinned_ref") != expected["pinned_ref"]:
                errors.append(
                    f"{cid}: pinned_ref {c.get('pinned_ref')!r} != pinned "
                    f"{expected['pinned_ref']!r}")
            upstream = c.get("upstream_url")
            if not isinstance(upstream, str) or not upstream.startswith(
                    expected["file_url_prefix"]):
                errors.append(
                    f"{cid}: upstream_url {upstream!r} does not match "
                    f"pinned source {sid}")
            try:
                expected_dir = resolve_contained(
                    root, f"corpus/third_party/{sid}")
            except (ValueError, TypeError) as e:
                errors.append(f"{cid}: unsafe source_id directory: {e}")
                expected_dir = None
        try:
            p = resolve_contained(root, c.get("file"))
        except (ValueError, TypeError) as e:
            errors.append(f"{cid}: unsafe file path: {e}")
            continue
        if expected_dir is not None and expected_dir not in p.parents:
            errors.append(
                f"{cid}: file {c.get('file')!r} is not inside declared "
                f"source_id directory corpus/third_party/{sid}/")
            continue
        if not p.is_file():
            errors.append(f"{cid}: missing file {c.get('file')}")
            continue
        if not c["file"].endswith(".dgibi"):
            errors.append(f"{cid}: non-.dgibi file {c['file']}")
        data = p.read_bytes()
        if len(data) != c["size_bytes"]:
            errors.append(f"{cid}: size mismatch")
        if sha256_bytes(data) != c["sha256"]:
            errors.append(f"{cid}: sha256 mismatch")
        if len(data) > MAX_BYTES:
            errors.append(f"{cid}: exceeds max bytes")
        if c["stages"].get("inventory") != "pass":
            errors.append(f"{cid}: inventory must be pass")
        for stage in ("parse", "execute", "internal_assertions",
                      "oracle_numeric_compare"):
            if c["stages"].get(stage) == "pass":
                errors.append(f"{cid}: fake PASS on {stage}")
            if stage == "oracle_numeric_compare":
                if c["stages"].get(stage) != "blocked":
                    errors.append(f"{cid}: oracle_numeric_compare not blocked")
            elif c["stages"].get(stage) != "not_run":
                errors.append(f"{cid}: {stage} must be not_run")
    for sid, s in sources.items():
        expected = PINNED_SOURCES.get(sid)
        if expected is None:
            errors.append(f"{sid}: source not pinned")
            continue
        if s.get("license") != expected["license"]:
            errors.append(
                f"{sid}: license {s.get('license')!r} != pinned "
                f"{expected['license']!r}")
        if s.get("pinned_ref") != expected["pinned_ref"]:
            errors.append(
                f"{sid}: pinned_ref {s.get('pinned_ref')!r} != pinned "
                f"{expected['pinned_ref']!r}")
        if s.get("license") not in ALLOWED_LICENSES:
            errors.append(f"{sid}: non-permissive license")
        if s.get("upstream_url") != expected["upstream_url"]:
            errors.append(
                f"{sid}: upstream_url {s.get('upstream_url')!r} != pinned "
                f"{expected['upstream_url']!r}")
        try:
            expected_dir = resolve_contained(
                root, f"corpus/third_party/{sid}")
        except (ValueError, TypeError) as e:
            errors.append(f"{sid}: unsafe source_id directory: {e}")
            expected_dir = None
        try:
            lf = resolve_contained(root, s.get("license_file"))
        except (ValueError, TypeError) as e:
            errors.append(f"{sid}: unsafe license path: {e}")
            lf = None
        if lf is not None:
            if expected_dir is not None and expected_dir not in lf.parents:
                errors.append(
                    f"{sid}: license file is not inside declared source_id "
                    f"directory corpus/third_party/{sid}/")
            elif not lf.is_file() or not lf.read_bytes().strip():
                errors.append(f"{sid}: missing/empty upstream license file")
            elif sha256_file(lf) != s.get("license_sha256"):
                errors.append(f"{sid}: license sha256 mismatch")
        if expected["license"] == "CC-BY-4.0":
            notice = s.get("attribution_file")
            if not notice:
                errors.append(f"{sid}: missing attribution file reference")
            else:
                try:
                    af = resolve_contained(root, notice)
                except (ValueError, TypeError) as e:
                    errors.append(f"{sid}: unsafe attribution path: {e}")
                    af = None
                if af is not None:
                    if expected_dir is not None and expected_dir not in af.parents:
                        errors.append(
                            f"{sid}: attribution file is not inside declared "
                            f"source_id directory corpus/third_party/{sid}/")
                    elif not af.is_file() or not af.read_bytes().strip():
                        errors.append(f"{sid}: missing/empty attribution notice")
                    else:
                        text = af.read_text(errors="replace")
                        if expected["pinned_ref"] not in text:
                            errors.append(
                                f"{sid}: attribution notice missing DOI "
                                f"{expected['pinned_ref']}")
                        for creator in expected.get(
                                "attribution_creators", ()):
                            if creator not in text:
                                errors.append(
                                    f"{sid}: attribution notice missing "
                                    f"creator {creator!r}")
        for cid in s.get("case_ids", []):
            if cid not in seen_ids:
                errors.append(f"{sid}: dangling case id {cid}")
    for sk in m.get("skipped", []):
        if not sk.get("reason"):
            errors.append(f"skipped entry without reason: {sk}")
        if "exceeds" not in sk.get("reason", "") and "binary" not in sk.get(
                "reason", ""):
            errors.append(f"skipped entry has unclear reason: {sk}")
    if m.get("counts", {}).get("cases") != len(m.get("cases", [])):
        errors.append("counts.cases mismatch")
    if len(m.get("cases", [])) < 13:
        errors.append("expected at least 13 third-party .dgibi cases")
    return errors


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verify", action="store_true",
                    help="verify fetched corpus offline without network")
    a = ap.parse_args()
    if a.verify:
        errs = verify()
        if errs:
            for e in errs:
                print(f"FAIL: {e}", file=sys.stderr)
            return 1
        print("OK: third-party corpus manifest, files, licenses and stages verified")
        return 0
    m = build_manifest()
    print(
        f"fetched {m['counts']['dgibi_files']} .dgibi files and "
        f"{m['counts']['licenses']} upstream licenses from "
        f"{m['counts']['sources']} sources -> {MANIFEST.relative_to(ROOT)}")
    errs = verify()
    if errs:
        for e in errs:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
