#!/usr/bin/env python3
"""Record path, size and SHA256 of the shared corpus. Never copies its files.
The units and references in its manifest.json are recorded alongside.

Writes corpus/shared_corpus_manifest.json. The source is only read. Symlinks are
listed but not followed. Exit 0 if recorded, 77 if the corpus is absent, 2 if --output is refused.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT = pathlib.Path.home() / ".local/share/gibiane-benchmark/corpus-v1"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scan(src):
    files = []
    for d, dirs, names in os.walk(src):
        dirs.sort()
        links = [n for n in dirs if os.path.islink(os.path.join(d, n))]
        for n in sorted(names + links):
            p = pathlib.Path(d, n)
            rel = p.relative_to(src).as_posix()
            if p.is_symlink():
                files.append({"path": rel, "symlink": os.readlink(p)})
            else:
                files.append({"path": rel, "bytes": p.stat().st_size,
                              "sha256": sha256(p)})
    return files


def cases(src):
    """Units and references as the corpus manifest states them, or None."""
    path = src / "manifest.json"
    if path.is_symlink() or not path.is_file():
        return None
    m = json.loads(path.read_bytes())
    return {k: m.get(k) for k in ("schema_version", "corpus_version",
                                  "comparison_rule", "output_format", "cases")}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=pathlib.Path, default=DEFAULT)
    ap.add_argument("--output", type=pathlib.Path,
                    default=ROOT / "corpus/shared_corpus_manifest.json")
    a = ap.parse_args()
    source, output = a.source.resolve(), a.output.resolve()
    if output == source or source in output.parents:
        print(f"refused: --output {a.output} is inside the source corpus",
              file=sys.stderr)
        return 2
    present = a.source.is_dir()
    rec = {"source": str(a.source).replace(str(pathlib.Path.home()), "~"),
           "checked": datetime.date.today().isoformat(),
           "status": "recorded" if present else "absent",
           "files": scan(a.source) if present else []}
    if present and (corpus := cases(a.source)):
        rec["access"] = "read-only reference; no source file is copied"
        rec["corpus"] = corpus
    # Replace rather than write in place: output may be a hard link to a source.
    with tempfile.NamedTemporaryFile("w", dir=output.parent, delete=False) as f:
        f.write(json.dumps(rec, indent=2) + "\n")
    os.chmod(f.name, 0o644)
    os.replace(f.name, output)
    print(f"{rec['status']}: {len(rec['files'])} files -> {a.output}")
    return 0 if present else 77


if __name__ == "__main__":
    sys.exit(main())
