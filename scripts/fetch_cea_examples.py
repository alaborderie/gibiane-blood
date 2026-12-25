#!/usr/bin/env python3
"""Record access status of the CEA example pages (corpus/cea/provenance.json).

Plain request, no header spoofing, no retry around 403/CAPTCHA. Nothing from a
refused page is stored. On HTTP 200 the page hash is recorded and extraction is
left to a human who checks the licence first.
"""
import datetime
import hashlib
import json
import pathlib
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
URL = "https://www-cast3m.cea.fr/index.php?exemple={}&page=exemples"


def fetch(name):
    rec = {"name": name, "url": URL.format(name), "file": None, "sha256": None,
           "retrieved": datetime.date.today().isoformat(),
           "attribution": "Cast3M examples, (c) CEA. Not redistributed here."}
    try:
        with urllib.request.urlopen(rec["url"], timeout=40) as r:
            body = r.read()
            rec.update(http_status=r.status, state="accessible_not_extracted",
                       page_sha256=hashlib.sha256(body).hexdigest())
    except urllib.error.HTTPError as e:
        rec.update(http_status=e.code, state="blocked")
    except OSError as e:
        rec.update(http_status=None, state="unreachable", error=str(e))
    return rec


if __name__ == "__main__":
    recs = [fetch(n) for n in ("poutre1", "traction", "waam1")]
    out = ROOT / "corpus/cea/provenance.json"
    out.write_text(json.dumps(recs, indent=2) + "\n")
    for r in recs:
        print(r["name"], r["http_status"], r["state"])
