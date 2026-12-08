#!/usr/bin/env python3
"""Fetch arXiv abstracts that mention GitHub, and parse the first owner/repo.

This writes a *new* sample. It will not reproduce the 1,162-paper snapshot
in data/papers.csv, which was collected on 15 November 2026.

Usage (from the repository root):

    python3 scripts/fetch_arxiv.py
"""
from __future__ import annotations

import argparse
import csv
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
ATOM = {"a": "http://www.w3.org/2005/Atom"}
ARXIV = "{http://arxiv.org/schemas/atom}"
GITHUB_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/\s?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
)
USER_AGENT = "kaze-research (arxiv-code-rescue)"


def fetch_xml(url: str, timeout: int = 90, retries: int = 3) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001 — retry any network failure
            last_err = exc
            time.sleep(10)
    raise RuntimeError(f"failed to fetch {url}") from last_err


def parse_entries(xml_bytes: bytes) -> tuple[list[dict], int]:
    root = ET.fromstring(xml_bytes)
    entries = root.findall("a:entry", ATOM)
    rows = []
    for entry in entries:
        summary_el = entry.find("a:summary", ATOM)
        summary = (summary_el.text or "").replace("\n", " ")
        match = GITHUB_RE.findall(summary)
        if not match:
            continue
        owner, repo = match[0]
        repo = re.sub(r"(\.git)?[.,;)]*$", "", repo)
        cat_el = entry.find(f"{ARXIV}primary_category")
        rows.append(
            {
                "id": entry.find("a:id", ATOM).text,
                "owner": owner,
                "repo": repo,
                "cat": cat_el.get("term") if cat_el is not None else "",
            }
        )
    return rows, len(entries)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=DATA_DIR / "papers.csv",
        help="output CSV path (default: data/papers.csv)",
    )
    parser.add_argument("--year-start", type=int, default=2013)
    parser.add_argument("--year-end", type=int, default=2025)
    parser.add_argument("--page-size", type=int, default=300)
    args = parser.parse_args()

    all_rows: list[dict] = []
    for year in range(args.year_start, args.year_end + 1):
        year_rows: list[dict] = []
        for start in (0, args.page_size):
            url = (
                "https://export.arxiv.org/api/query"
                f"?search_query=abs:github+AND+submittedDate:[{year}0101+TO+{year}1231]"
                f"&start={start}&max_results={args.page_size}"
            )
            xml_bytes = fetch_xml(url)
            rows, n_entries = parse_entries(xml_bytes)
            for row in rows:
                row["year"] = str(year)
                year_rows.append(row)
            time.sleep(3.5)
            if n_entries < args.page_size:
                break
        print(year, len(year_rows), flush=True)
        all_rows.extend(year_rows)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["id", "year", "owner", "repo", "cat"]
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)
    print(f"wrote {len(all_rows)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
