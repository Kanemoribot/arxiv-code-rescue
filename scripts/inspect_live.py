#!/usr/bin/env python3
"""Fetch live GitHub pages and record archived / empty / fork markers.

This is the check that produced data/live_repos.csv from the HTTP 200 rows
of the link-check file.

Usage (from the repository root):

    python3 scripts/inspect_live.py
"""
from __future__ import annotations

import argparse
import csv
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
USER_AGENT = "Mozilla/5.0 (research link-rot check)"


def inspect_row(row: dict) -> dict:
    url = row.get("final") or f"https://github.com/{row['owner']}/{row['repo']}"
    html = subprocess.run(
        ["curl", "-s", "-L", "--max-time", "25", "-A", USER_AGENT, url],
        capture_output=True,
        text=True,
        errors="ignore",
        check=False,
    ).stdout
    row["bytes"] = str(len(html))
    row["archived"] = str(
        'Archived":true' in html or "archived by the owner" in html
    )
    row["empty"] = str(
        '"isEmpty":true' in html or "This repository is empty" in html
    )
    row["fork"] = str('"isFork":true' in html)
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checks", type=Path, default=DATA_DIR / "link_checks.csv")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "live_repos.csv")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    live = [r for r in csv.DictReader(args.checks.open()) if r["code"] == "200"]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(inspect_row, live))

    fieldnames = [
        "id", "year", "owner", "repo", "cat", "code", "final", "moved",
        "bytes", "archived", "empty", "fork",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)

    bins = [(2013, 2017), (2018, 2019), (2020, 2021), (2022, 2023), (2024, 2025)]
    all_rows = list(csv.DictReader(args.checks.open()))
    for start, end in bins:
        group = [r for r in all_rows if start <= int(r["year"]) <= end]
        ok = [r for r in results if start <= int(r["year"]) <= end]
        n404 = sum(r["code"] == "404" for r in group)
        renamed = sum(r["moved"] == "True" for r in ok)
        archived = sum(r["archived"] == "True" for r in ok)
        empty = sum(r["empty"] == "True" for r in ok)
        print(
            f"{start}-{end}: n={len(group)} 404={n404} renamed={renamed} "
            f"archived={archived} empty={empty}"
        )
    print(f"wrote {len(results)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
