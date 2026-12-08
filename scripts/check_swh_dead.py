#!/usr/bin/env python3
"""Ask Software Heritage whether each dead (HTTP 404) GitHub repo is archived.

Usage (from the repository root):

    python3 scripts/check_swh_dead.py
"""
from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
USER_AGENT = "kaze-research (arxiv-code-rescue)"
API = "https://archive.softwareheritage.org/api/1"


def get(url: str) -> tuple[int, dict | None]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as exc:
        return exc.code, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checks", type=Path, default=DATA_DIR / "link_checks.csv")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "dead_repos_swh.csv")
    parser.add_argument("--sleep", type=float, default=0.5, help="seconds between API calls")
    args = parser.parse_args()

    rows = [r for r in csv.DictReader(args.checks.open()) if r["code"] == "404"]
    out = []
    for row in rows:
        origin = f"https://github.com/{row['owner']}/{row['repo']}"
        status, _ = get(f"{API}/origin/{origin}/get/")
        last_snapshot = ""
        snapshot_id = ""
        has_snapshot = False
        if status == 200:
            status2, visit = get(f"{API}/origin/{origin}/visit/latest/?require_snapshot=true")
            if status2 == 200 and visit:
                last_snapshot = (visit.get("date") or "")[:10]
                snapshot_id = visit.get("snapshot") or ""
                has_snapshot = bool(snapshot_id)
        rec = {
            "owner": row["owner"],
            "repo": row["repo"],
            "year": row["year"],
            "paper_ids": row.get("id", ""),
            "origin_url": origin,
            "in_swh": str(status == 200),
            "has_snapshot": str(has_snapshot),
            "last_snapshot": last_snapshot,
            "parse_artifact": row.get("parse_artifact", ""),
            "parse_artifact_note": row.get("parse_artifact_note", ""),
        }
        # snapshot_id is useful but was not in the original snapshot file;
        # keep the released schema stable and only print it.
        print(rec, "snapshot", snapshot_id or "-", flush=True)
        out.append(rec)
        time.sleep(args.sleep)

    fieldnames = [
        "owner", "repo", "year", "paper_ids", "origin_url",
        "in_swh", "has_snapshot", "last_snapshot",
        "parse_artifact", "parse_artifact_note",
    ]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out)
    print(f"wrote {len(out)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
