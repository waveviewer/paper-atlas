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

# Bypass system proxy (localhost:7897) — urllib routes through it and hangs on GitHub.
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))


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
    parser.add_argument("--verify-readme", action="store_true",
                        help="Fetch README of top candidate repo to verify paper title match")
    parser.add_argument("--readme-cache-json", default="")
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


def _extract_acronym(title_raw: str) -> str:
    """Extract a probable model/system acronym from a paper title.

    Looks for patterns like ``AD-GBC``, ``SAM2``, ``PointNet++``, ``3DGS``
    that often appear near the beginning of the title.
    """
    import re as _re
    text = str(title_raw or "").strip()
    # Pattern: 2+ uppercase letters optionally followed by dash-separated groups
    # e.g. AD-GBC, PointNet++, ResNet-50, 3DGS
    match = _re.search(r"\b([A-Z][A-Z0-9]{1,}(?:[+-][A-Z0-9]+)*)\b", text)
    if match:
        acro = match.group(1)
        # Only return if it looks like a genuine acronym (not a one-letter prefix)
        if len(acro) >= 2 and _re.search(r"[A-Z]", acro):
            return acro

    # Fallback: colon-prefix (e.g. "SAM 3: Segment Anything Model 3" -> "SAM 3")
    colon_match = _re.match(r"^([A-Z][A-Za-z0-9]*(?:\s+\d+)?)\s*:", text)
    if colon_match:
        return colon_match.group(1).strip()
    return ""

def _do_github_search(query: str, token: str | None, topk: int, retries: int) -> list[str]:
    """Execute a single GitHub search query and return repo URLs."""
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


def extract_github_urls_from_abstract(abstract: str) -> list[str]:
    """Extract GitHub repo URLs mentioned in the abstract text.

    Returns deduplicated ``https://github.com/owner/repo`` URLs.
    """
    import re as _re
    text = str(abstract or "").strip()
    if not text:
        return []
    # Match github.com/owner/repo patterns, allowing dashes/dots/underscores
    matches = _re.findall(r'github\.com/([a-zA-Z0-9._\-]+/[a-zA-Z0-9._\-]+)', text)
    seen: set[str] = set()
    urls: list[str] = []
    for m in matches:
        # Strip trailing punctuation that isn't part of the repo name
        clean = _re.sub(r'[.,;:)\]\'"]+$', '', m).strip()
        if not clean or '/' not in clean:
            continue
        # Filter obvious false positives (version numbers, file paths)
        parts = clean.split('/')
        if len(parts) != 2 or not parts[0] or not parts[1]:
            continue
        url = f"https://github.com/{clean}"
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def _split_colon_title(title: str) -> list[str]:
    """Handle \"Acronym: Full Title\" format by splitting at colon.

    Returns ``[prefix, suffix]`` if the colon pattern is detected,
    empty list otherwise.
    """
    colon_idx = title.find(":")
    if colon_idx <= 0 or colon_idx >= len(title) - 1:
        return []
    prefix = title[:colon_idx].strip()
    suffix = title[colon_idx + 1:].strip()
    if not prefix or not suffix:
        return []
    # Only split when prefix is short (likely an acronym) and suffix has substance
    if len(prefix) <= 40 and len(suffix) > 20:
        return [prefix, suffix]
    return []


def _build_fallback_queries(title: str) -> list[str]:
    """Build shorter fallback search queries for long titles.

    Fallback tiers (each tried until results found):
    1. Acronym extracted from title (e.g. ``AD-GBC``)
    2. Descriptive suffix after colon (e.g. the full title after \"Method:\")
    3. First 6 words of full title
    """
    parts: list[str] = []
    acronym = _extract_acronym(title)
    if acronym and len(acronym) >= 3:
        parts.append(acronym)

    # Colon-split: add suffix as a search query
    split = _split_colon_title(title)
    if split:
        # suffix is the descriptive part (more distinctive for GitHub search)
        parts.append(split[1])

    # Short-truncated title (first ~6 words)
    words = title.replace(":", " ").split()
    if len(words) > 6:
        short = " ".join(words[:6])
        parts.append(short)

    return parts


def _parse_owner_repo(url: str) -> tuple[str, str] | None:
    """Extract (owner, repo) from a GitHub HTML URL."""
    import re as _re
    m = _re.search(r'github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/.*)?$', str(url or ""))
    if m:
        return m.group(1), m.group(2)
    return None


def verify_repo_readme(owner: str, repo: str, paper_title: str,
                       token: str | None, cache: dict[str, bool]) -> bool:
    """Check if a GitHub repo's README mentions the paper title.

    Fetches README via GitHub Contents API, decodes base64, and checks
    for a case-insensitive title match. 404 (no README) -> False.

    Args:
        cache: Dict keyed by ``\"owner/repo\"``, mutated in-place.
    """
    cache_key = f"{owner}/{repo}"
    if cache_key in cache:
        return bool(cache[cache_key])

    url = f"https://api.github.com/repos/{owner}/{repo}/readme"
    req = urllib.request.Request(url, headers=_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        cache[cache_key] = False
        return False
    except Exception:
        cache[cache_key] = False
        return False

    content = data.get("content", "")
    if not content:
        cache[cache_key] = False
        return False

    import base64
    try:
        text = base64.b64decode(content).decode("utf-8", errors="ignore")
    except Exception:
        cache[cache_key] = False
        return False

    # Check if paper title appears in the README (case-insensitive)
    title_lower = str(paper_title or "").lower().strip()
    text_lower = text.lower()
    result = len(title_lower) > 20 and title_lower in text_lower
    cache[cache_key] = result
    return result


def search_repo_candidates(title: str, *, token: str | None, topk: int, retries: int = 5) -> list[str]:
    """Find GitHub repos for a paper title with fallback queries.

    1. Exact title search (double-quoted).
    2. If no results and title is >50 chars: acronym-based fallback.
    3. If still no results: first ~70 chars fallback.
    """
    # 1. Exact title
    repos = _do_github_search(f'"{title}"', token=token, topk=topk, retries=retries)
    if repos:
        return repos

    # 2. Fallback queries for long titles
    fallbacks = _build_fallback_queries(title)
    for fbq in fallbacks:
        repos = _do_github_search(fbq, token=token, topk=topk, retries=retries)
        if repos:
            return repos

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

    # README verification setup
    readme_cache: dict[str, bool] = {}
    readme_cache_json: Path | None = None
    if args.verify_readme and args.readme_cache_json:
        readme_cache_json = Path(args.readme_cache_json).expanduser().resolve()
    elif args.verify_readme:
        readme_cache_json = Path(str(cache_json).replace(".json", "_readme.json"))
    if readme_cache_json:
        loaded = load_json(readme_cache_json, {})
        readme_cache = loaded if isinstance(loaded, dict) else {}

    searched = 0
    found_by_search = 0
    abstract_url_count = 0
    verified_by_readme = 0

    for rec in records:
        if not isinstance(rec, dict):
            continue

        title = str(rec.get("title", "") or "").strip()

        # ---- Extract repo URLs from abstract ----
        abstract_urls: list[str] = []
        abstract_en = str(rec.get("abstract_en", "") or "").strip()
        if abstract_en:
            abstract_urls = extract_github_urls_from_abstract(abstract_en)
            rec["abstract_github_urls"] = abstract_urls

        # ---- Title-based search ----
        existing = rec.get("github_repo_candidates", [])
        if not isinstance(existing, list):
            existing = []

        if existing and not args.overwrite_existing:
            rec["github_repo_candidates"] = [str(u) for u in existing if str(u).strip()]
            rec["repo_found_by_title_search"] = bool(rec.get("repo_found_by_title_search", False))
            # Still merge abstract URLs if not already there
            tail = [u for u in abstract_urls if u not in existing]
            if tail:
                rec["github_repo_candidates"].extend(tail)
                abstract_url_count += 1
            continue

        if not title:
            rec["github_repo_candidates"] = abstract_urls
            rec["repo_found_by_title_search"] = False
            if abstract_urls:
                abstract_url_count += 1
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

        # Merge: title-search first (stars-sorted), then abstract URLs not already present
        tail = [u for u in abstract_urls if u not in repos]
        merged = repos + tail
        if tail:
            abstract_url_count += 1

        rec["github_repo_candidates"] = merged
        rec["repo_found_by_title_search"] = bool(repos)
        if repos:
            found_by_search += 1

        # ---- Optional README verification of top candidate ----
        rec["repo_is_verified_by_readme"] = False
        if args.verify_readme and repos and title:
            top_repo = repos[0]
            parsed = _parse_owner_repo(top_repo)
            if parsed:
                owner, repo_name = parsed
                verified = verify_repo_readme(owner, repo_name, title, token, readme_cache)
                rec["repo_is_verified_by_readme"] = verified
                if verified:
                    verified_by_readme += 1
                time.sleep(max(0.2, float(args.interval) * 0.5))

        # Checkpoint cache every 50 new searches
        if searched and searched % 50 == 0:
            save_json(cache_json, cache)
            if readme_cache_json:
                save_json(readme_cache_json, readme_cache)

    save_json(output_json, records)
    save_json(cache_json, cache)
    if readme_cache_json:
        save_json(readme_cache_json, readme_cache)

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
    print(f"abstract_added_urls: {abstract_url_count}")
    if args.verify_readme:
        print(f"verified_by_readme: {verified_by_readme}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
