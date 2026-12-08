#!/usr/bin/env python3
"""Check live GitHub origins against Software Heritage, then anonymously
submit Save Code Now requests for those with no snapshot.

Uses only the public API. No account and no email are required.

    GET  /api/1/origin/<url>/visit/latest/?require_snapshot=true
    POST /api/1/origin/save/git/url/<url>/

Respects rate-limit headers. On a 429 during the save phase, remaining
unsubmitted repositories are recorded and the script stops submitting.
Already-submitted rows are left untouched, so a later run can resume.

Usage (from the repository root):

    python3 scripts/swh_save.py
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.request
from collections import OrderedDict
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
FIELDS = [
    "origin_url", "owner", "repo", "paper_ids", "years", "cats",
    "github_archived", "fork", "has_snapshot", "last_snapshot_date", "snapshot_id",
    "check_http_status", "save_action", "save_http_status", "save_request_status",
    "save_task_status", "save_request_id", "save_request_date", "note", "updated_at_mt",
    "final_task_status", "final_status_source",
    "resubmit_request_id", "resubmit_request_date", "resubmit_task_status",
    "post_rescue_snapshot_id", "post_rescue_snapshot_date",
]


def now_mt() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S MT")


def log(message: str) -> None:
    print(f"{now_mt()} {message}", flush=True)


def request(method: str, url: str, timeout: int = 60) -> tuple[int, dict, object]:
    req = urllib.request.Request(url, method=method, headers=USER_AGENT)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            data = json.loads(body) if body else {}
            return resp.status, data, resp.headers
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {"raw": raw[:500].decode("utf-8", "replace")}
        return exc.code, data, exc.headers
    except Exception as exc:  # noqa: BLE001
        return 0, {"error": str(exc)}, {}


def header_int(headers, *names, default=0) -> int:
    if not headers:
        return default
    for name in names:
        value = headers.get(name)
        if value:
            try:
                return int(value)
            except ValueError:
                pass
    return default


def remaining(headers) -> int:
    return header_int(headers, "X-Ratelimit-Remaining", "X-RateLimit-Remaining", default=999)


def reset_epoch(headers) -> int:
    return header_int(headers, "X-Ratelimit-Reset", "X-RateLimit-Reset", default=0)


def wait_for_reset(headers, why: str) -> None:
    reset_at = reset_epoch(headers)
    wait = max(1, reset_at - time.time()) + 1 if reset_at else 60
    wait = min(wait, 70 * 60)
    log(f"rate limit hit during {why}; sleeping {wait:.0f}s until reset")
    time.sleep(wait)


def normalize_url(url: str) -> str:
    url = (url or "").rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    return url


def load_live_unique(live_path: Path) -> list[dict]:
    rows = list(csv.DictReader(live_path.open()))
    by: OrderedDict[str, dict] = OrderedDict()
    for row in rows:
        url = normalize_url(row.get("final") or "")
        if not url.startswith("https://github.com/"):
            continue
        if row.get("empty") == "True" or row.get("bytes") == "0":
            continue
        rec = by.setdefault(
            url,
            {
                "origin_url": url,
                "owner": row["owner"],
                "repo": row["repo"],
                "paper_ids": [],
                "years": [],
                "cats": [],
                "github_archived": row.get("archived", ""),
                "fork": row.get("fork", ""),
                "has_snapshot": "",
                "last_snapshot_date": "",
                "snapshot_id": "",
                "check_http_status": "",
                "save_action": "",
                "save_http_status": "",
                "save_request_status": "",
                "save_task_status": "",
                "save_request_id": "",
                "save_request_date": "",
                "note": "",
                "updated_at_mt": "",
                "final_task_status": "",
                "final_status_source": "",
                "resubmit_request_id": "",
                "resubmit_request_date": "",
                "resubmit_task_status": "",
                "post_rescue_snapshot_id": "",
                "post_rescue_snapshot_date": "",
            },
        )
        rec["paper_ids"].append(row["id"])
        rec["years"].append(row["year"])
        rec["cats"].append(row["cat"])
        parts = url[len("https://github.com/"):].split("/")
        if len(parts) >= 2:
            rec["owner"], rec["repo"] = parts[0], parts[1]
        if row.get("archived") == "True":
            rec["github_archived"] = "True"
        if row.get("fork") == "True":
            rec["fork"] = "True"
    out = []
    for rec in by.values():
        rec["paper_ids"] = "|".join(rec["paper_ids"])
        rec["years"] = "|".join(rec["years"])
        rec["cats"] = "|".join(rec["cats"])
        out.append(rec)
    return out


def flatten(rec: dict) -> dict:
    return {k: rec.get(k, "") for k in FIELDS}


def write_all(path: Path, recs: list[dict]) -> None:
    tmp = Path(str(path) + ".tmp")
    with tmp.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(flatten(r) for r in recs)
    os.replace(tmp, path)


def load_progress(path: Path) -> dict:
    if not path.exists():
        return {}
    return {r["origin_url"]: r for r in csv.DictReader(path.open())}


def visit_url(origin: str) -> str:
    return f"{API}/origin/{origin}/visit/latest/?require_snapshot=true"


def save_url(origin: str) -> str:
    return f"{API}/origin/save/git/url/{origin}/"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, default=DATA_DIR / "live_repos.csv")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "save_requests.csv")
    args = parser.parse_args()

    recs = load_live_unique(args.live)
    prev = load_progress(args.out)
    for rec in recs:
        if rec["origin_url"] in prev:
            rec.update(prev[rec["origin_url"]])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_all(args.out, recs)
    already_checked = sum(1 for r in recs if r["check_http_status"])
    log(f"loaded {len(recs)} unique live public GitHub repos; {already_checked} already checked")

    for i, rec in enumerate(recs, 1):
        if rec.get("check_http_status") in ("200", "404"):
            continue
        while True:
            status, data, headers = request("GET", visit_url(rec["origin_url"]))
            if status == 429:
                wait_for_reset(headers, "visit check")
                continue
            rec["check_http_status"] = str(status)
            if status == 200:
                rec["has_snapshot"] = "True"
                rec["snapshot_id"] = data.get("snapshot") or ""
                rec["last_snapshot_date"] = (data.get("date") or "")[:10]
                rec["save_action"] = "already_archived"
                rec["note"] = f"visit {data.get('visit', '')} status {data.get('status', '')}"
            elif status == 404:
                rec["has_snapshot"] = "False"
                rec["save_action"] = "to_submit"
            else:
                rec["has_snapshot"] = ""
                rec["save_action"] = "check_error"
                rec["note"] = (
                    data.get("reason") or data.get("error") or data.get("detail") or json.dumps(data)
                )[:300]
            rec["updated_at_mt"] = now_mt()
            if i % 25 == 0 or status not in (200, 404):
                write_all(args.out, recs)
                log(
                    f"check {i}/{len(recs)} {rec['origin_url']} -> {status} "
                    f"has_snapshot={rec['has_snapshot']} rem={remaining(headers)}"
                )
            if remaining(headers) <= 5:
                wait_for_reset(headers, "visit check (low remaining)")
            else:
                time.sleep(0.15)
            break
    write_all(args.out, recs)
    n_arch = sum(1 for r in recs if r["has_snapshot"] == "True")
    n_miss = sum(1 for r in recs if r["has_snapshot"] == "False")
    n_err = sum(1 for r in recs if r["save_action"] == "check_error")
    log(f"check done: archived={n_arch} unarchived={n_miss} errors={n_err}")

    todo = [
        r for r in recs
        if r["has_snapshot"] == "False"
        and r["save_action"] in ("to_submit", "not_submitted_rate_limit", "")
    ]
    already = [r for r in recs if r["save_action"] in ("submitted", "accepted", "rejected", "existing_request")]
    log(f"save phase: {len(todo)} to submit, {len(already)} already submitted")

    stopped = False
    for i, rec in enumerate(todo, 1):
        if stopped:
            rec["save_action"] = "not_submitted_rate_limit"
            rec["note"] = "not submitted; anonymous save rate limit reached earlier in this run"
            rec["updated_at_mt"] = now_mt()
            continue
        while True:
            status, data, headers = request("POST", save_url(rec["origin_url"]))
            rec["save_http_status"] = str(status)
            rec["updated_at_mt"] = now_mt()
            if status == 429:
                rec["save_action"] = "not_submitted_rate_limit"
                rec["note"] = (data.get("detail") or data.get("reason") or "HTTP 429")[:300]
                log(f"429 on save {rec['origin_url']} rem={remaining(headers)}; stopping")
                stopped = True
                break
            rec["save_request_status"] = data.get("save_request_status") or ""
            rec["save_task_status"] = data.get("save_task_status") or ""
            rec["save_request_id"] = str(
                data.get("id") or data.get("save_request_id") or data.get("loading_task_id") or ""
            )
            rec["save_request_date"] = data.get("save_request_date") or data.get("from_date") or ""
            rec["note"] = (data.get("note") or data.get("reason") or data.get("detail") or "")[:300]
            if status in (200, 201):
                rec["save_action"] = "submitted"
            else:
                rec["save_action"] = "save_error"
            log(
                f"save {i}/{len(todo)} {rec['origin_url']} -> HTTP {status} "
                f"req={rec['save_request_status']} task={rec['save_task_status']} rem={remaining(headers)}"
            )
            write_all(args.out, recs)
            if remaining(headers) <= 2:
                log(f"save remaining={remaining(headers)}; stopping to respect anonymous limit")
                stopped = True
            else:
                time.sleep(1.0)
            break

    if stopped:
        for rec in recs:
            if rec["has_snapshot"] == "False" and rec["save_action"] in ("to_submit", ""):
                rec["save_action"] = "not_submitted_rate_limit"
                rec["note"] = rec["note"] or (
                    "not submitted; anonymous save rate limit reached earlier in this run"
                )
                rec["updated_at_mt"] = now_mt()
    write_all(args.out, recs)

    counts: dict[str, int] = {}
    for rec in recs:
        key = rec["save_action"] or "unset"
        counts[key] = counts.get(key, 0) + 1
    log(f"DONE actions={counts} written {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
