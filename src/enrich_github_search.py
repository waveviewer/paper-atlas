#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GITHUB_API_SEARCH_URL = "https://api.github.com/search/repositories"


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Discover GitHub repo candidates by paper title.")
    parser.add_argument("--input-json", default="tmp/iclr2026test/03_translated.json")
    parser.add_argument("--output-json", default="tmp/iclr2026test/04_github_candidates.json")
    parser.add_argument("--cache-json", default="tmp/iclr2026test/github_title_cache.json")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--topk", type=int, default=3)
    parser.add_argument("--token", default=None)
    parser.add_argument("--overwrite-existing", action="store_true")
    return parser.parse_args()


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "conference-paper-enricher/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def search_repo_candidates(title: str, *, token: str | None, topk: int, retries: int = 5) -> list[str]:
    query = f'"{title}"'
    params = urllib.parse.urlencode(
        {
            "q": query,
            "per_page": min(max(topk, 1) + 2, 10),
            "sort": "stars",
            "order": "desc",
        }
    )
    url = f"{GITHUB_API_SEARCH_URL}?{params}"

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers=_headers(token))
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.load(resp)
            repos: list[str] = []
            for item in payload.get("items", []):
                html_url = str(item.get("html_url", "") or "").strip()
                if not html_url:
                    continue
                if html_url not in repos:
                    repos.append(html_url)
                if len(repos) >= topk:
                    break
            return repos
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                retry_after = exc.headers.get("retry-after") if exc.headers else None
                if retry_after is not None:
                    wait_s = float(retry_after) + random.uniform(0.5, 2.0)
                else:
                    wait_s = min(10.0 * attempt, 60.0)
                time.sleep(wait_s)
                continue
            return []
        except Exception:
            time.sleep(min(4.0 * attempt, 20.0))

    return []


def main() -> int:
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    output_json = Path(args.output_json).expanduser().resolve()
    cache_json = Path(args.cache_json).expanduser().resolve()

    token = args.token or os.environ.get("GITHUB_TOKEN") or None

    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    cache = load_json(cache_json, {})
    if not isinstance(cache, dict):
        cache = {}

    searched = 0
    found_by_search = 0

    for rec in records:
        if not isinstance(rec, dict):
            continue

        title = str(rec.get("title", "") or "").strip()
        existing = rec.get("github_repo_candidates", [])
        if not isinstance(existing, list):
            existing = []

        if existing and not args.overwrite_existing:
            rec["github_repo_candidates"] = [str(u) for u in existing if str(u).strip()]
            rec["repo_found_by_title_search"] = bool(rec.get("repo_found_by_title_search", False))
            continue

        if not title:
            rec["github_repo_candidates"] = []
            rec["repo_found_by_title_search"] = False
            continue

        cache_key = title.lower().strip()
        repos: list[str]
        if cache_key in cache and not args.overwrite_existing:
            cached = cache.get(cache_key, [])
            repos = [str(u) for u in cached if str(u).strip()] if isinstance(cached, list) else []
        else:
            repos = search_repo_candidates(title, token=token, topk=max(1, int(args.topk)))
            cache[cache_key] = repos
            searched += 1
            time.sleep(max(0.0, float(args.interval)))

        rec["github_repo_candidates"] = repos
        rec["repo_found_by_title_search"] = bool(repos)
        if repos:
            found_by_search += 1

    save_json(output_json, records)
    save_json(cache_json, cache)

    print("=" * 72)
    print("enrich_github_search finished")
    print(f"input  : {input_json}")
    print(f"output : {output_json}")
    print(f"cache  : {cache_json}")
    print(f"records: {len(records)}")
    print(f"searched this run: {searched}")
    with_candidates = sum(1 for r in records if isinstance(r, dict) and r.get("github_repo_candidates"))
    print(f"records with candidates: {with_candidates}")
    print(f"repo_found_by_title_search=true: {found_by_search}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
