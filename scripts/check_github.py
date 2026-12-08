#!/usr/bin/env python3
"""HTTP-check each parsed GitHub URL, following redirects.

Usage (from the repository root):

    python3 scripts/check_github.py
"""
from __future__ import annotations

import argparse
import csv
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
USER_AGENT = "Mozilla/5.0 (research link-rot check)"


def check_row(row: dict) -> dict:
    url = f"https://github.com/{row['owner']}/{row['repo']}"
    proc = subprocess.run(
        [
            "curl", "-s", "-o", "/dev/null",
            "-w", "%{http_code} %{url_effective}",
            "-L", "--max-time", "25",
            "-A", USER_AGENT,
            url,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    parts = proc.stdout.split(" ", 1)
    row["code"] = parts[0]
    row["final"] = parts[1] if len(parts) > 1 else ""
    row["moved"] = str(row["final"].lower().rstrip("/") != url.lower())
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--papers", type=Path, default=DATA_DIR / "papers.csv")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "link_checks.csv")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.papers.open()))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(check_row, rows))

    # Preserve any existing parse-artifact flags if we are refreshing a file
    # that already has them; otherwise leave the columns blank.
    for row in results:
        row.setdefault("parse_artifact", "")
        row.setdefault("parse_artifact_note", "")

    fieldnames = [
        "id", "year", "owner", "repo", "cat", "code", "final", "moved",
        "parse_artifact", "parse_artifact_note",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    for year in sorted({int(r["year"]) for r in results}):
        group = [r for r in results if int(r["year"]) == year]
        codes = Counter(r["code"] for r in group)
        moved = sum(r["moved"] == "True" and r["code"] == "200" for r in group)
        print(year, len(group), dict(codes), "moved", moved)
    print(Counter(r["code"] for r in results))
    print(f"wrote {len(results)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
