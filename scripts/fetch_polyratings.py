"""Download the Polyratings data dump at a pinned commit into data/raw/polyratings/ (gitignored).

The dump is AGPL-3.0 (https://github.com/Polyratings/polyratings-data, branch `data`). It is not committed:
only data/raw/polyratings/SOURCE.md, which this script writes, is tracked. Each file is checked against the
git blob hash recorded at the pinned commit, so a different or truncated download fails.

Run from the repo root:
    .venv/bin/python scripts/fetch_polyratings.py           # skips files already present and valid
    .venv/bin/python scripts/fetch_polyratings.py --force   # downloads again

Then: PYTHONPATH=src .venv/bin/python -m prereq.analysis.polyratings
"""
import argparse
import datetime
import hashlib
import sys
import urllib.request
from pathlib import Path

REPO = "Polyratings/polyratings-data"
BRANCH = "data"
SHA = "d17883428713b458a15d26a362d0f2994c12e888"      # head of `data` on 2026-12-10 (commit 14:23:18Z)
RAW = f"https://raw.githubusercontent.com/{REPO}/{SHA}/"
OUT = Path("data/raw/polyratings")

# path -> (git blob sha1, size in bytes), from the GitHub tree API at SHA
FILES = {
    "professor-dump.json": ("dd71db8bcbb0105fad1f757e92385405fb98eabf", 70202724),
    "LICENSE": ("0ad25db4bd1d86c452db3f9602ccdbe172438f52", 34523),
    "README.md": ("20267e597339ff739a05053df7e6489b63fb97df", 476),
}


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def valid(path, expected):
    if not path.exists():
        return False
    data = path.read_bytes()
    return (blob_sha(data), len(data)) == expected


def fetch(name, expected):
    req = urllib.request.Request(RAW + name, headers={"User-Agent": "prereq-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    got = (blob_sha(data), len(data))
    if got != expected:
        sys.exit(f"{name}: blob {got} does not match pinned {expected}")
    (OUT / name).write_bytes(data)
    return data


def write_source(today):
    rows = "\n".join(f"| `{name}` | {size:,} | `{sha}` |" for name, (sha, size) in FILES.items())
    (OUT / "SOURCE.md").write_text(f"""# Polyratings data dump (not committed)

Written by `scripts/fetch_polyratings.py`. Only this file is tracked; the dump itself is gitignored.

- Source: https://github.com/{REPO}, branch `{BRANCH}`
- Pinned commit: `{SHA}` (head of `{BRANCH}` on 2026-12-10)
- Download URL pattern: `{RAW}<file>`
- Downloaded: {today}
- Licence: GNU Affero General Public License v3.0 (AGPL-3.0), the `LICENSE` file at the pinned commit
- Data: a daily dump of the Polyratings site (https://polyratings.dev): professors and their reviews

| File | Bytes | Git blob SHA-1 at the pinned commit |
|---|---|---|
{rows}

`professor-list.json` (1,215,718 bytes, the list without reviews) is not downloaded; nothing reads it.

Derived per-course output: `data/processed/polyratings/` (AGPL-3.0, see its `LICENSE` and `NOTICE`).
""", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="download even if a valid copy is present")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        if not args.force and valid(OUT / name, expected):
            print(f"{name}: present, matches the pinned commit")
            continue
        data = fetch(name, expected)
        print(f"{name}: downloaded {len(data):,} bytes")
    write_source(datetime.date.today().isoformat())
    print(f"wrote {OUT / 'SOURCE.md'}")


if __name__ == "__main__":
    main()
