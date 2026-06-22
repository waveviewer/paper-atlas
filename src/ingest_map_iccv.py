#!/usr/bin/env python3
"""Ingest and map ICCV 2025 accepted papers into the unified schema.

This script starts from a local ICCV accepted-papers HTML file, then performs
network enrichment to recover paper URLs, PDF URLs, abstracts, and keywords as
completely as possible.

Outputs:
- tmp/<conference>/01_basic.json
- tmp/<conference>/ingest_map_iccv_cache.json
"""

import argparse
import importlib
import json
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from html import unescape
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

schema_module = importlib.import_module("schema")
NormalizeOptions = schema_module.NormalizeOptions
normalize_record = schema_module.normalize_record

DEFAULT_ACCEPTED_URL = "https://iccv.thecvf.com/Conferences/2025/AcceptedPapers"
DEFAULT_PROCEEDINGS_URL = "https://openaccess.thecvf.com/ICCV2025"
DEFAULT_PROCEEDINGS_DAY_ALL_URL = "https://openaccess.thecvf.com/ICCV2025?day=all"
OPENALEX_API = "https://api.openalex.org/works"
SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1/paper/search"

HTTP_TIMEOUT = 30


@dataclass
class HttpConfig:
    """HTTP behavior configuration.

    Attributes:
        timeout: Timeout in seconds for each request.
        retries: Retry count for transient failures.
        interval: Base sleep interval between calls.
        user_agent: User-Agent header.
    """

    timeout: int = HTTP_TIMEOUT
    retries: int = 5
    interval: float = 0.25
    user_agent: str = "conference-paper-enricher/1.0"


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Parse ICCV accepted list and enrich proceedings metadata online."
    )
    parser.add_argument(
        "--input-html",
        default="ICCV 2025 Accepted Papers.html",
        help="Path to locally saved ICCV accepted papers HTML.",
    )
    parser.add_argument("--conference", default="ICCV2025")
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--source", default="cvf")
    parser.add_argument("--output-json", default="")
    parser.add_argument("--cache-json", default="")

    parser.add_argument("--accepted-url", default=DEFAULT_ACCEPTED_URL)
    parser.add_argument("--proceedings-url", default=DEFAULT_PROCEEDINGS_URL)
    parser.add_argument("--proceedings-day-all-url", default=DEFAULT_PROCEEDINGS_DAY_ALL_URL)

    parser.add_argument("--enable-online", action="store_true", default=True)
    parser.add_argument("--disable-online", dest="enable_online", action="store_false")
    parser.add_argument("--enable-openalex", action="store_true", default=True)
    parser.add_argument("--disable-openalex", dest="enable_openalex", action="store_false")
    parser.add_argument(
        "--enable-semantic-scholar",
        action="store_true",
        default=False,
        help="Enable Semantic Scholar fallback lookup (disabled by default).",
    )
    parser.add_argument("--disable-semantic-scholar", dest="enable_semantic_scholar", action="store_false")
    parser.add_argument("--openalex-mailto", default="")

    parser.add_argument("--http-timeout", type=int, default=30)
    parser.add_argument("--http-retries", type=int, default=5)
    parser.add_argument("--http-interval", type=float, default=0.25)
    parser.add_argument("--max-papers", type=int, default=0)
    parser.add_argument("--checkpoint-every", type=int, default=25)
    parser.add_argument("--refresh-cvf-index", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def log(message: str) -> None:
    """Print timestamped logs."""
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


def load_json(path: Path, default: Any) -> Any:
    """Load JSON from disk, or return default when file is absent/invalid."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, payload: Any) -> None:
    """Save JSON to disk with UTF-8 formatting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def strip_tags(raw_html: str) -> str:
    """Remove HTML tags and normalize whitespace."""
    text = re.sub(r"<[^>]+>", " ", raw_html or "", flags=re.IGNORECASE)
    text = unescape(text)
    return " ".join(text.split())


def canonical_title(title: str) -> str:
    """Canonicalize paper titles for matching across sources."""
    text = (title or "").lower().strip()
    text = unescape(text)
    text = text.replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def split_keywords(raw_keywords: str) -> list[str]:
    """Split keyword text into a normalized keyword list."""
    if not raw_keywords:
        return []
    parts = re.split(r"[,;|/]+", raw_keywords)
    output: list[str] = []
    for item in parts:
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        if cleaned not in output:
            output.append(cleaned)
    return output


def parse_author_list(raw_text: str) -> list[str]:
    """Parse author list from table cell text."""
    text = strip_tags(raw_text)
    if not text:
        return []
    candidates = re.split(r"\s*·\s*|\s*;\s*|\s*,\s*", text)
    output: list[str] = []
    for item in candidates:
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        if cleaned not in output:
            output.append(cleaned)
    return output


def _extract_venue_from_html(raw_html: str) -> str:
    """Extract conference display name from HTML <title> tag.

    E.g. "CVPR 2026 Open Access Repository" → "CVPR 2026"
         "ICCV 2025 Open Access Repository" → "ICCV 2025"
    """
    title_match = re.search(r"<title>([^<]+)</title>", raw_html, flags=re.IGNORECASE)
    if title_match:
        title_text = unescape(title_match.group(1)).strip()
        # Strip trailing "Open Access Repository" or similar suffixes
        title_text = re.sub(r"\s*Open\s*Access\s*Repository\s*$", "", title_text, flags=re.IGNORECASE).strip()
        if title_text:
            return title_text
    return ""


def parse_openaccess_repository_html(raw_html: str, accepted_url: str, venue: str = "") -> list[dict[str, Any]]:
    """Parse CVF OpenAccess listing pages that use dt/dd paper blocks.

    Args:
        raw_html: Full HTML content of the CVF proceedings page.
        accepted_url: Base URL of the proceedings listing.
        venue: Conference display name (e.g. "CVPR 2026"). Auto-detected
               from <title> when empty.
    """
    if not venue:
        venue = _extract_venue_from_html(raw_html)
    if not venue:
        venue = "CVF Conference"

    blocks = re.findall(
        r"<dt[^>]*class=\"ptitle\"[^>]*>(.*?)</dt>\s*<dd>(.*?)</dd>\s*<dd>(.*?)</dd>",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )

    output: list[dict[str, Any]] = []
    for dt_html, author_dd_html, meta_dd_html in blocks:
        title_anchor = re.search(
            r"<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>",
            dt_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not title_anchor:
            continue

        paper_url = resolve_url(accepted_url, title_anchor.group(1))
        title = strip_tags(title_anchor.group(2))
        if not title:
            continue

        authors: list[str] = []
        for match in re.findall(r'name=\"query_author\"\s+value=\"([^\"]+)\"', author_dd_html, flags=re.IGNORECASE):
            cleaned = " ".join(unescape(str(match or "")).split()).strip()
            if cleaned and cleaned not in authors:
                authors.append(cleaned)

        if not authors:
            authors = parse_author_list(author_dd_html)

        pdf_url = ""
        pdf_match = re.search(
            r"\[\s*<a[^>]*href=\"([^\"]+)\"[^>]*>\s*pdf\s*</a>\s*\]",
            meta_dd_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if pdf_match:
            pdf_url = resolve_url(accepted_url, pdf_match.group(1))

        arxiv_url = ""
        arxiv_match = re.search(
            r"\[\s*<a[^>]*href=\"([^\"]+)\"[^>]*>\s*arXiv\s*</a>\s*\]",
            meta_dd_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if arxiv_match:
            arxiv_url = resolve_url(accepted_url, arxiv_match.group(1))

        bibtex = ""
        bib_match = re.search(
            r"<div[^>]*class=\"[^\"]*bibref[^\"]*\"[^>]*>(.*?)</div>",
            meta_dd_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if bib_match:
            bibtex = unescape(bib_match.group(1)).strip()

        source_specific: dict[str, Any] = {
            "accepted_list_url": accepted_url,
            "paper_url": paper_url,
        }
        if pdf_url:
            source_specific["pdf_url"] = pdf_url
        if arxiv_url:
            source_specific["arxiv_url"] = arxiv_url

        output.append(
            {
                "category": "accept_poster",
                "venue": venue,
                "title": title,
                "authors": authors,
                "keywords": [],
                "abstract_en": "",
                "abstract_zh": "",
                "github_repo_candidates": [],
                "repo_found_by_title_search": False,
                "full_code": False,
                "only_readme": False,
                "only_project": False,
                "only_checkpoint": False,
                "bibtex": bibtex,
                "source_specific": source_specific,
            }
        )

    return output


def title_similarity(left: str, right: str) -> float:
    """Compute title similarity score in [0, 1]."""
    if not left or not right:
        return 0.0
    left_c = canonical_title(left)
    right_c = canonical_title(right)
    if not left_c or not right_c:
        return 0.0
    if left_c == right_c:
        return 1.0

    seq_ratio = SequenceMatcher(None, left_c, right_c).ratio()
    left_tokens = set(left_c.split())
    right_tokens = set(right_c.split())
    if not left_tokens or not right_tokens:
        return seq_ratio
    jaccard = len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
    return 0.65 * seq_ratio + 0.35 * jaccard


def resolve_url(base_url: str, maybe_relative: str) -> str:
    """Resolve relative URLs against a base URL."""
    text = str(maybe_relative or "").strip()
    if not text:
        return ""
    if text.startswith("http://") or text.startswith("https://"):
        return text
    if text.startswith("//"):
        return "https:" + text
    return urllib.parse.urljoin(base_url, text)


def http_get_text(url: str, http_cfg: HttpConfig, *, headers: dict[str, str] | None = None) -> str:
    """Fetch text with retries and backoff."""
    merged_headers = {
        "User-Agent": http_cfg.user_agent,
        "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
    }
    if headers:
        merged_headers.update(headers)

    for attempt in range(1, http_cfg.retries + 1):
        req = urllib.request.Request(url, headers=merged_headers)
        try:
            with urllib.request.urlopen(req, timeout=http_cfg.timeout) as response:
                payload = response.read()
            time.sleep(max(0.0, http_cfg.interval))
            return payload.decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504):
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                if retry_after:
                    sleep_seconds = float(retry_after) + random.uniform(0.2, 1.0)
                else:
                    sleep_seconds = min(2.0 * attempt, 30.0)
                time.sleep(sleep_seconds)
                continue
            raise
        except Exception:
            if attempt == http_cfg.retries:
                raise
            time.sleep(min(1.5 * attempt, 10.0))

    raise RuntimeError(f"failed to fetch text: {url}")


def http_get_json(url: str, http_cfg: HttpConfig, *, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Fetch JSON payload with retries and backoff."""
    merged_headers = {
        "User-Agent": http_cfg.user_agent,
        "Accept": "application/json",
    }
    if headers:
        merged_headers.update(headers)

    text = http_get_text(url, http_cfg, headers=merged_headers)
    parsed = json.loads(text)
    return parsed if isinstance(parsed, dict) else {}


def parse_iccv_accepted_html(input_html: Path, accepted_url: str) -> list[dict[str, Any]]:
    """Parse accepted-list rows from the locally saved ICCV HTML.

    Args:
        input_html: Local HTML file path.
        accepted_url: Public accepted-list URL for source metadata.

    Returns:
        Parsed raw records before online enrichment.
    """
    raw_html = input_html.read_text(encoding="utf-8", errors="ignore")
    openaccess_parsed = parse_openaccess_repository_html(raw_html, accepted_url)
    if openaccess_parsed:
        return openaccess_parsed

    table_match = re.search(r"<table>(.*?)</table>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    table_html = table_match.group(1) if table_match else raw_html

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.IGNORECASE | re.DOTALL)

    parsed: list[dict[str, Any]] = []
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.IGNORECASE | re.DOTALL)
        if not cells:
            continue

        first_cell = cells[0]
        title_url = ""
        title = ""

        title_anchor = re.search(
            r"<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>",
            first_cell,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if title_anchor:
            title_url = resolve_url(accepted_url, title_anchor.group(1))
            title = strip_tags(title_anchor.group(2))

        if not title:
            strong_title = re.search(r"<strong[^>]*>(.*?)</strong>", first_cell, flags=re.IGNORECASE | re.DOTALL)
            if strong_title:
                title = strip_tags(strong_title.group(1))

        if not title:
            continue

        authors_html_match = re.search(
            r"<div[^>]*class=\"indented\"[^>]*>\s*<i[^>]*>(.*?)</i>",
            first_cell,
            flags=re.IGNORECASE | re.DOTALL,
        )
        authors = parse_author_list(authors_html_match.group(1) if authors_html_match else "")

        venue_line_match = re.search(
            r"</(?:a|strong)>\s*(.*?)<br",
            first_cell,
            flags=re.IGNORECASE | re.DOTALL,
        )
        venue = strip_tags(venue_line_match.group(1) if venue_line_match else "")

        category = "accept_poster"
        if re.search(r"title=\"Highlight\"", first_cell, flags=re.IGNORECASE):
            category = "accept_highlight"

        source_specific: dict[str, Any] = {
            "accepted_list_url": accepted_url,
        }
        if title_url:
            source_specific["input_row_url"] = title_url

        github_candidates: list[str] = []
        if title_url.startswith("https://github.com/"):
            github_candidates.append(title_url)

        parsed.append(
            {
                "category": category,
                "venue": venue,
                "title": title,
                "authors": authors,
                "keywords": [],
                "abstract_en": "",
                "abstract_zh": "",
                "github_repo_candidates": github_candidates,
                "repo_found_by_title_search": False,
                "full_code": False,
                "only_readme": False,
                "only_project": False,
                "only_checkpoint": False,
                "bibtex": "",
                "source_specific": source_specific,
            }
        )

    return parsed


def parse_cvf_paper_links(page_html: str, base_url: str) -> list[dict[str, str]]:
    """Extract CVF paper and PDF links from a proceedings page."""
    matches = re.findall(
        r"<a[^>]*href=\"([^\"]*?/content/[A-Z]+[0-9]+/html/[^\"]+\.html)\"[^>]*>(.*?)</a>",
        page_html,
        flags=re.IGNORECASE | re.DOTALL,
    )

    output: list[dict[str, str]] = []
    for href, title_html in matches:
        title = strip_tags(title_html)
        if not title:
            continue
        paper_url = resolve_url(base_url, href)
        pdf_url = paper_url.replace("/html/", "/papers/").replace(".html", ".pdf")
        output.append(
            {
                "title": title,
                "canonical_title": canonical_title(title),
                "paper_url": paper_url,
                "pdf_url": pdf_url,
            }
        )
    return output


def build_cvf_title_index(
    cache: dict[str, Any],
    http_cfg: HttpConfig,
    proceedings_url: str,
    proceedings_day_all_url: str,
    refresh: bool,
    verbose: bool,
) -> list[dict[str, str]]:
    """Build or load a CVF title index for ICCV 2025."""
    cache_entry = cache.get("cvf_title_index")
    if isinstance(cache_entry, dict) and not refresh:
        items = cache_entry.get("items", [])
        if isinstance(items, list) and items:
            if verbose:
                log(f"Loaded CVF index from cache: {len(items)} entries")
            return [item for item in items if isinstance(item, dict)]

    links: list[dict[str, str]] = []
    for url in (proceedings_url, proceedings_day_all_url):
        try:
            html_text = http_get_text(url, http_cfg)
            links.extend(parse_cvf_paper_links(html_text, url))
            if verbose:
                log(f"Fetched CVF listing: {url}, links={len(links)}")
        except Exception as exc:
            log(f"WARN CVF listing fetch failed: {url} ({type(exc).__name__}: {exc})")

    dedup: dict[str, dict[str, str]] = {}
    for item in links:
        key = item.get("canonical_title", "")
        if not key:
            continue
        if key not in dedup:
            dedup[key] = item

    items = list(dedup.values())
    cache["cvf_title_index"] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "items": items,
    }
    if verbose:
        log(f"Built CVF index: {len(items)} unique titles")
    return items


def find_best_cvf_match(title: str, cvf_index: list[dict[str, str]]) -> dict[str, str] | None:
    """Find the best CVF entry for a title."""
    title_c = canonical_title(title)
    if not title_c:
        return None

    exact = next((item for item in cvf_index if item.get("canonical_title") == title_c), None)
    if exact:
        return exact

    best_item: dict[str, str] | None = None
    best_score = 0.0
    for item in cvf_index:
        score = title_similarity(title, item.get("title", ""))
        if score > best_score:
            best_score = score
            best_item = item

    if best_item and best_score >= 0.86:
        return best_item
    return None


def parse_cvf_paper_detail(page_html: str) -> tuple[str, list[str], str]:
    """Extract abstract, keywords, and bibtex from a CVF paper detail page."""
    abstract_candidates = [
        r"<meta[^>]*name=\"citation_abstract\"[^>]*content=\"([^\"]+)\"",
        r"<div[^>]*id=\"abstract\"[^>]*>(.*?)</div>",
        r"<div[^>]*class=\"[^\"]*abstract[^\"]*\"[^>]*>(.*?)</div>",
        r"<p[^>]*>\s*<strong>\s*Abstract\s*</strong>\s*:?(.*?)</p>",
    ]

    abstract_en = ""
    for pattern in abstract_candidates:
        match = re.search(pattern, page_html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            abstract_en = strip_tags(match.group(1))
            if abstract_en:
                break

    keyword_patterns = [
        r"<meta[^>]*name=\"citation_keywords\"[^>]*content=\"([^\"]+)\"",
        r"<meta[^>]*name=\"keywords\"[^>]*content=\"([^\"]+)\"",
        r"<strong>\s*Keywords\s*</strong>\s*:?(.*?)</p>",
        r">\s*Keywords\s*</[^>]+>\s*<[^>]+>(.*?)</[^>]+>",
    ]

    raw_keyword_text = ""
    for pattern in keyword_patterns:
        match = re.search(pattern, page_html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            raw_keyword_text = strip_tags(match.group(1))
            if raw_keyword_text:
                break

    bibtex = ""
    bibtex_patterns = [
        r"<div[^>]*id=\"bibtex\"[^>]*>(.*?)</div>",
        r"<div[^>]*class=\"[^\"]*bibref[^\"]*\"[^>]*>(.*?)</div>",
        r"(@InProceedings\{.*?\})",
    ]
    for pattern in bibtex_patterns:
        match = re.search(pattern, page_html, flags=re.IGNORECASE | re.DOTALL)
        if match:
            bibtex = unescape(match.group(1)).strip()
            if bibtex:
                break

    return abstract_en, split_keywords(raw_keyword_text), bibtex


def reconstruct_openalex_abstract(inverted_index: dict[str, Any]) -> str:
    """Reconstruct abstract text from OpenAlex inverted index format."""
    if not isinstance(inverted_index, dict):
        return ""

    words_by_pos: dict[int, str] = {}
    for token, positions in inverted_index.items():
        if not isinstance(token, str) or not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int) and pos >= 0:
                words_by_pos[pos] = token

    if not words_by_pos:
        return ""

    max_pos = max(words_by_pos.keys())
    sequence = [words_by_pos.get(index, "") for index in range(max_pos + 1)]
    return " ".join(word for word in sequence if word)


def query_openalex(
    title: str,
    http_cfg: HttpConfig,
    mailto: str,
    cache: dict[str, Any],
    verbose: bool,
) -> dict[str, Any]:
    """Query OpenAlex by title and return best-matched metadata."""
    key = canonical_title(title)
    openalex_cache = cache.setdefault("openalex", {})
    if key in openalex_cache:
        return openalex_cache[key]

    params = {
        "search": title,
        "per-page": 5,
    }
    if mailto:
        params["mailto"] = mailto
    url = f"{OPENALEX_API}?{urllib.parse.urlencode(params)}"

    result_payload = {
        "abstract_en": "",
        "keywords": [],
        "paper_url": "",
        "pdf_url": "",
        "doi": "",
        "matched_title": "",
        "score": 0.0,
    }

    try:
        payload = http_get_json(url, http_cfg)
    except Exception as exc:
        if verbose:
            log(f"WARN OpenAlex query failed: {type(exc).__name__}: {exc}")
        openalex_cache[key] = result_payload
        return result_payload

    candidates = payload.get("results", [])
    if not isinstance(candidates, list):
        candidates = []

    best_item: dict[str, Any] | None = None
    best_score = 0.0
    for item in candidates:
        if not isinstance(item, dict):
            continue
        candidate_title = str(item.get("display_name", "") or "")
        score = title_similarity(title, candidate_title)

        venue_name = ""
        primary_location = item.get("primary_location", {})
        if isinstance(primary_location, dict):
            source = primary_location.get("source", {})
            if isinstance(source, dict):
                venue_name = str(source.get("display_name", "") or "")
        if "iccv" in venue_name.lower():
            score += 0.08

        if score > best_score:
            best_score = score
            best_item = item

    if best_item and best_score >= 0.74:
        keywords: list[str] = []

        kw_items = best_item.get("keywords", [])
        if isinstance(kw_items, list):
            for kw_item in kw_items:
                if isinstance(kw_item, dict):
                    name = str(kw_item.get("display_name", "") or "").strip()
                    if name and name not in keywords:
                        keywords.append(name)

        if not keywords:
            concepts = best_item.get("concepts", [])
            if isinstance(concepts, list):
                for concept in concepts[:8]:
                    if isinstance(concept, dict):
                        name = str(concept.get("display_name", "") or "").strip()
                        if name and name not in keywords:
                            keywords.append(name)

        abstract_en = reconstruct_openalex_abstract(best_item.get("abstract_inverted_index", {}))
        primary_location = best_item.get("primary_location", {})
        paper_url = ""
        pdf_url = ""
        if isinstance(primary_location, dict):
            paper_url = str(primary_location.get("landing_page_url", "") or "").strip()
            pdf_url = str(primary_location.get("pdf_url", "") or "").strip()

        result_payload = {
            "abstract_en": abstract_en,
            "keywords": keywords,
            "paper_url": paper_url,
            "pdf_url": pdf_url,
            "doi": str(best_item.get("doi", "") or "").strip(),
            "matched_title": str(best_item.get("display_name", "") or "").strip(),
            "score": round(best_score, 4),
        }

    openalex_cache[key] = result_payload
    return result_payload


def query_semantic_scholar(
    title: str,
    http_cfg: HttpConfig,
    cache: dict[str, Any],
    verbose: bool,
) -> dict[str, Any]:
    """Query Semantic Scholar by title and return best-matched metadata."""
    key = canonical_title(title)
    ss_cache = cache.setdefault("semantic_scholar", {})
    if key in ss_cache:
        return ss_cache[key]

    params = {
        "query": title,
        "limit": 5,
        "fields": "title,abstract,venue,year,url,openAccessPdf,fieldsOfStudy,externalIds",
    }
    url = f"{SEMANTIC_SCHOLAR_API}?{urllib.parse.urlencode(params)}"

    result_payload = {
        "abstract_en": "",
        "keywords": [],
        "paper_url": "",
        "pdf_url": "",
        "doi": "",
        "matched_title": "",
        "score": 0.0,
    }

    try:
        payload = http_get_json(url, http_cfg)
    except Exception as exc:
        if verbose:
            log(f"WARN Semantic Scholar query failed: {type(exc).__name__}: {exc}")
        ss_cache[key] = result_payload
        return result_payload

    candidates = payload.get("data", [])
    if not isinstance(candidates, list):
        candidates = []

    best_item: dict[str, Any] | None = None
    best_score = 0.0
    for item in candidates:
        if not isinstance(item, dict):
            continue
        candidate_title = str(item.get("title", "") or "")
        score = title_similarity(title, candidate_title)
        venue = str(item.get("venue", "") or "")
        if "iccv" in venue.lower():
            score += 0.08
        if score > best_score:
            best_score = score
            best_item = item

    if best_item and best_score >= 0.74:
        open_access_pdf = best_item.get("openAccessPdf", {})
        pdf_url = ""
        if isinstance(open_access_pdf, dict):
            pdf_url = str(open_access_pdf.get("url", "") or "").strip()

        external_ids = best_item.get("externalIds", {})
        doi = ""
        if isinstance(external_ids, dict):
            doi = str(external_ids.get("DOI", "") or "").strip()

        fields = best_item.get("fieldsOfStudy", [])
        keywords = [str(item).strip() for item in fields if str(item).strip()] if isinstance(fields, list) else []

        result_payload = {
            "abstract_en": str(best_item.get("abstract", "") or "").strip(),
            "keywords": keywords,
            "paper_url": str(best_item.get("url", "") or "").strip(),
            "pdf_url": pdf_url,
            "doi": doi,
            "matched_title": str(best_item.get("title", "") or "").strip(),
            "score": round(best_score, 4),
        }

    ss_cache[key] = result_payload
    return result_payload


def enrich_record_online(
    record: dict[str, Any],
    cache: dict[str, Any],
    cvf_index: list[dict[str, str]],
    http_cfg: HttpConfig,
    args: argparse.Namespace,
) -> dict[str, Any]:
    """Hydrate a parsed record with online sources."""
    title = str(record.get("title", "") or "").strip()
    if not title:
        return record

    source_specific = record.get("source_specific", {})
    if not isinstance(source_specific, dict):
        source_specific = {}

    source_specific["proceedings_url"] = args.proceedings_url

    cvf_match = find_best_cvf_match(title, cvf_index)
    if cvf_match:
        if cvf_match.get("paper_url"):
            source_specific["paper_url"] = cvf_match["paper_url"]
        if cvf_match.get("pdf_url"):
            source_specific["pdf_url"] = cvf_match["pdf_url"]
        source_specific["cvf_matched_title"] = cvf_match.get("title", "")

    paper_url = str(source_specific.get("paper_url", "") or "").strip()
    detail_cache = cache.setdefault("cvf_detail", {})
    if paper_url:
        detail_payload = detail_cache.get(paper_url)
        if detail_payload is None:
            detail_payload = {"abstract_en": "", "keywords": [], "bibtex": ""}
            try:
                page_html = http_get_text(paper_url, http_cfg)
                abstract_en, keywords, bibtex = parse_cvf_paper_detail(page_html)
                detail_payload = {
                    "abstract_en": abstract_en,
                    "keywords": keywords,
                    "bibtex": bibtex,
                }
            except Exception as exc:
                if args.verbose:
                    log(f"WARN CVF detail fetch failed: {paper_url} ({type(exc).__name__}: {exc})")
            detail_cache[paper_url] = detail_payload

        if not str(record.get("abstract_en", "") or "").strip():
            extracted_abstract = str(detail_payload.get("abstract_en", "") or "").strip()
            if extracted_abstract:
                record["abstract_en"] = extracted_abstract
                source_specific["abstract_source"] = "cvf_paper_url"
        if not record.get("keywords"):
            extracted_keywords = [
                kw for kw in detail_payload.get("keywords", []) if isinstance(kw, str) and kw.strip()
            ]
            if extracted_keywords:
                record["keywords"] = extracted_keywords
                source_specific["keywords_source"] = "cvf_paper_url"
        if not str(record.get("bibtex", "") or "").strip():
            extracted_bibtex = str(detail_payload.get("bibtex", "") or "").strip()
            if extracted_bibtex:
                record["bibtex"] = extracted_bibtex
                source_specific["bibtex_source"] = "cvf_paper_url"

    if args.enable_openalex and (
        not str(record.get("abstract_en", "") or "").strip() or not record.get("keywords")
    ):
        openalex = query_openalex(title, http_cfg, args.openalex_mailto, cache, args.verbose)
        if not str(record.get("abstract_en", "") or "").strip() and openalex.get("abstract_en"):
            record["abstract_en"] = str(openalex["abstract_en"])
            source_specific["abstract_source"] = "openalex"
        if not record.get("keywords") and openalex.get("keywords"):
            record["keywords"] = [str(kw).strip() for kw in openalex["keywords"] if str(kw).strip()]
            source_specific["keywords_source"] = "openalex"
        if not source_specific.get("paper_url") and openalex.get("paper_url"):
            source_specific["paper_url"] = str(openalex["paper_url"])
        if not source_specific.get("pdf_url") and openalex.get("pdf_url"):
            source_specific["pdf_url"] = str(openalex["pdf_url"])
        if openalex.get("doi") and not source_specific.get("doi"):
            source_specific["doi"] = str(openalex["doi"])

    if args.enable_semantic_scholar and (
        not str(record.get("abstract_en", "") or "").strip() or not record.get("keywords")
    ):
        ss = query_semantic_scholar(title, http_cfg, cache, args.verbose)
        if not str(record.get("abstract_en", "") or "").strip() and ss.get("abstract_en"):
            record["abstract_en"] = str(ss["abstract_en"])
            source_specific["abstract_source"] = "semantic_scholar"
        if not record.get("keywords") and ss.get("keywords"):
            record["keywords"] = [str(kw).strip() for kw in ss["keywords"] if str(kw).strip()]
            source_specific["keywords_source"] = "semantic_scholar"
        if not source_specific.get("paper_url") and ss.get("paper_url"):
            source_specific["paper_url"] = str(ss["paper_url"])
        if not source_specific.get("pdf_url") and ss.get("pdf_url"):
            source_specific["pdf_url"] = str(ss["pdf_url"])
        if ss.get("doi") and not source_specific.get("doi"):
            source_specific["doi"] = str(ss["doi"])

    record["keywords"] = [str(kw).strip() for kw in record.get("keywords", []) if str(kw).strip()]
    record["source_specific"] = source_specific
    return record


def main() -> int:
    """Program entrypoint."""
    args = parse_args()

    input_html = Path(args.input_html).expanduser().resolve()
    if not input_html.exists():
        print(f"ERROR: input html not found: {input_html}")
        return 1

    conference = str(args.conference or "").strip() or "ICCV2025"
    year = int(args.year)
    source = str(args.source or "").strip() or "cvf"

    default_output = Path("tmp") / conference / "01_basic.json"
    default_cache = Path("tmp") / conference / "ingest_map_iccv_cache.json"

    output_json = Path(args.output_json).expanduser().resolve() if args.output_json else default_output.resolve()
    cache_json = Path(args.cache_json).expanduser().resolve() if args.cache_json else default_cache.resolve()

    http_cfg = HttpConfig(
        timeout=max(5, int(args.http_timeout)),
        retries=max(1, int(args.http_retries)),
        interval=max(0.0, float(args.http_interval)),
    )

    log("=" * 72)
    log("ingest_map_iccv started")
    log(f"input_html : {input_html}")
    log(f"output_json: {output_json}")
    log(f"cache_json : {cache_json}")
    log(f"online     : {args.enable_online}")
    log(f"openalex   : {args.enable_openalex}")
    log(f"semantic scholar: {args.enable_semantic_scholar}")

    cache = load_json(cache_json, {})
    if not isinstance(cache, dict):
        cache = {}

    records = parse_iccv_accepted_html(input_html, args.accepted_url)
    if args.max_papers and args.max_papers > 0:
        records = records[: int(args.max_papers)]

    log(f"parsed rows: {len(records)}")

    cvf_index: list[dict[str, str]] = []
    if args.enable_online:
        cvf_index = build_cvf_title_index(
            cache=cache,
            http_cfg=http_cfg,
            proceedings_url=args.proceedings_url,
            proceedings_day_all_url=args.proceedings_day_all_url,
            refresh=bool(args.refresh_cvf_index),
            verbose=bool(args.verbose),
        )

    normalized_records: list[dict[str, Any]] = []
    opts = NormalizeOptions(
        default_conference=conference,
        default_year=year,
        default_source=source,
    )

    total = len(records)
    checkpoint_every = max(1, int(args.checkpoint_every))

    for idx, record in enumerate(records, start=1):
        current = dict(record)
        if args.enable_online:
            current = enrich_record_online(
                record=current,
                cache=cache,
                cvf_index=cvf_index,
                http_cfg=http_cfg,
                args=args,
            )

        normalized = normalize_record(current, opts)
        normalized_records.append(normalized)

        if idx % checkpoint_every == 0 or idx == total:
            save_json(output_json, normalized_records)
            save_json(cache_json, cache)
            with_abstract = sum(1 for item in normalized_records if str(item.get("abstract_en", "") or "").strip())
            with_keywords = sum(1 for item in normalized_records if bool(item.get("keywords")))
            with_pdf = sum(
                1
                for item in normalized_records
                if isinstance(item.get("source_specific"), dict)
                and str(item.get("source_specific", {}).get("pdf_url", "") or "").strip()
            )
            log(
                f"progress {idx}/{total}: abstract={with_abstract}, "
                f"keywords={with_keywords}, pdf={with_pdf}"
            )

    save_json(output_json, normalized_records)
    save_json(cache_json, cache)

    with_abstract = sum(1 for item in normalized_records if str(item.get("abstract_en", "") or "").strip())
    with_keywords = sum(1 for item in normalized_records if bool(item.get("keywords")))
    with_paper_url = sum(
        1
        for item in normalized_records
        if isinstance(item.get("source_specific"), dict)
        and str(item.get("source_specific", {}).get("paper_url", "") or "").strip()
    )
    with_pdf = sum(
        1
        for item in normalized_records
        if isinstance(item.get("source_specific"), dict)
        and str(item.get("source_specific", {}).get("pdf_url", "") or "").strip()
    )

    log("ingest_map_iccv finished")
    log(f"records        : {len(normalized_records)}")
    log(f"with abstract  : {with_abstract}")
    log(f"with keywords  : {with_keywords}")
    log(f"with paper_url : {with_paper_url}")
    log(f"with pdf_url   : {with_pdf}")
    log("=" * 72)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
