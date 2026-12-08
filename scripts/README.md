# Scripts

These scripts reproduce the method behind the November 2026 snapshot. They read and write CSV files in `data/` and should be run from the repository root. They use only the Python standard library. `check_github.py` and `inspect_live.py` also need `curl`.

Re-running `fetch_arxiv.py` will **not** recreate `data/papers.csv`. That file is a snapshot of the arXiv API on 15 November 2026. Use the released CSVs as the sample, and use the scripts to repeat a check, inspect live pages, or resume a Software Heritage save run.

| script | reads | writes | what it does |
|---|---|---|---|
| `fetch_arxiv.py` | arXiv API | `data/papers.csv` | search `abs:github` by submission year and parse the first GitHub URL in each abstract |
| `check_github.py` | `data/papers.csv` | `data/link_checks.csv` | HTTP-check each `github.com/owner/repo`, following redirects |
| `inspect_live.py` | `data/link_checks.csv` | `data/live_repos.csv` | fetch live pages and record archived / empty / fork markers |
| `check_swh_dead.py` | `data/link_checks.csv` | `data/dead_repos_swh.csv` | ask Software Heritage whether each HTTP 404 origin has a snapshot |
| `swh_save.py` | `data/live_repos.csv` | `data/save_requests.csv` | check live origins, then anonymously submit Save Code Now for those with no snapshot |
| `swh_status.py` | `data/save_requests.csv` | `data/save_requests.csv` | refresh `final_task_status` for submitted requests |

## Rate limits

The Software Heritage public API is rate-limited, especially for anonymous Save Code Now requests (in this run, about 50 accepted requests per session, then HTTP 429). `swh_save.py` stops at the first 429, records the rest as `not_submitted_rate_limit`, and can be rerun later without resubmitting accepted requests. Space out `check_swh_dead.py` and `swh_status.py` as well (`--sleep`).

Please send a descriptive User-Agent. The scripts identify themselves as `kaze-research (arxiv-code-rescue)`.

## Typical workflow

```bash
# Against a fresh arXiv pull (new sample, not this snapshot):
python3 scripts/fetch_arxiv.py
python3 scripts/check_github.py
python3 scripts/inspect_live.py
python3 scripts/check_swh_dead.py
python3 scripts/swh_save.py          # stop/resume as the anonymous limit requires
python3 scripts/swh_status.py        # once requests have had time to ingest
```

To only refresh statuses on the released save log:

```bash
python3 scripts/swh_status.py        # pending or failed rows
python3 scripts/swh_status.py --all  # every submitted origin
```
