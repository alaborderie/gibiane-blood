#!/usr/bin/env python3
"""Classify oracle-manifest.json for install_cast3m.sh and run_cast3m_isolated.sh.

Usage: cast3m_manifest.py <manifest> run|install

Prints "blocked" for a status-only record, or "install" followed by the launcher,
its SHA256 and the version. Exits non-zero for anything else: unreadable, partial,
malformed or contradictory. No other text of the manifest is printed.

Running needs only the launcher fields. Checking the whole release also needs the
release fields, and a record that names any of them must name them all.
"""
import json
import re
import sys

LAUNCH = ("launcher", "launcher_sha256", "version")
RELEASE = ("release", "release_sha256", "archive_sha256")
STATUS_KEYS = {"schema", "status", "reason", "recorded_at"}


def well_formed(key):
    value = manifest.get(key)
    if not (isinstance(value, str) and value):
        return False
    return not key.endswith("_sha256") or re.fullmatch("[0-9a-f]{64}", value) is not None


with open(sys.argv[1]) as f:
    manifest = json.load(f)
full = sys.argv[2] == "install" or any(k in manifest for k in RELEASE)
if (manifest.keys() <= STATUS_KEYS and type(manifest.get("schema")) is int
        and manifest["schema"] == 1 and manifest.get("status") == "BLOCKED"):
    print("blocked")
elif "status" not in manifest and all(map(well_formed, LAUNCH + RELEASE if full else LAUNCH)):
    print("install", *(manifest[k] for k in LAUNCH), sep="\n")
else:
    sys.exit(1)
