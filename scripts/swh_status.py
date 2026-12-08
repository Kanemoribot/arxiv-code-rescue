#!/usr/bin/env python3
"""Refresh Software Heritage save-task statuses in data/save_requests.csv.

For each row with a save_request_id, query the public save API and write the
latest task status into final_task_status. Rows that already have a terminal
succeeded status are skipped unless --all is passed.

Usage (from the repository root):

    python3 scripts/swh_status.py
    python3 scripts/swh_status.py --all
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
API = "https://archive.softwareheritage.org/api/1"
USER_AGENT = {
    "User-Agent": "kaze-research (arxiv-code-rescue)",
    "Accept": "application/json",
}
TZ = ZoneInfo("America/Denver")
TERMINAL_OK = {"succeeded"}


def now_mt() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S MT")


def latest_task_status(origin: str) -> tuple[str, dict | None]:
    url = f"{API}/origin/save/git/url/{origin}/"
    req = urllib.request.Request(url, headers=USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.load(resp)
    except Exception as exc:  # noqa: BLE001
        return f"err:{exc}"[:80], None
    if isinstance(data, list) and data:
        rec = data[0]
        # The API returns newest first (observed 2026-11-18). Fall back to last.
        # Prefer the record matching our known request id if the caller passes it
        # via the row; here we take the newest record.
        status = rec.get("save_task_status") or ""
        return status, rec
    if isinstance(data, dict):
        return data.get("save_task_status") or "", data
    return "", None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=Path, default=DATA_DIR / "save_requests.csv")
    parser.add_argument(
        "--all",
        action="store_true",
        help="recheck every submitted origin, not only those still pending or failed",
    )
    parser.add_argument("--sleep", type=float, default=1.0)
    args = parser.parse_args()

    rows = list(csv.DictReader(args.requests.open()))
    fieldnames = list(rows[0].keys()) if rows else []
    counts: Counter[str] = Counter()
    checked = 0
    for row in rows:
        if not row.get("save_request_id"):
            continue
        current = row.get("final_task_status") or row.get("save_task_status") or ""
        if current in TERMINAL_OK and not args.all:
            counts[current] += 1
            continue
        status, rec = latest_task_status(row["origin_url"])
        row["final_task_status"] = status
        row["final_status_source"] = f"Software Heritage API, {now_mt()}"
        if rec:
            rec_id = str(rec.get("id") or "")
            if rec_id and rec_id != row.get("save_request_id"):
                row["resubmit_request_id"] = rec_id
                row["resubmit_request_date"] = rec.get("save_request_date") or ""
                row["resubmit_task_status"] = rec.get("save_task_status") or ""
            snap = rec.get("snapshot_swhid") or rec.get("snapshot") or ""
            if snap:
                row["post_rescue_snapshot_id"] = snap
            visit_date = rec.get("visit_date") or ""
            if visit_date:
                row["post_rescue_snapshot_date"] = visit_date[:10]
        counts[status] += 1
        checked += 1
        print(row["origin_url"], status, flush=True)
        time.sleep(args.sleep)

    tmp = Path(str(args.requests) + ".tmp")
    with tmp.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, args.requests)
    print(f"checked {checked} origins; statuses={dict(counts)}; wrote {args.requests}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
