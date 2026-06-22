#!/usr/bin/env python3
"""Clean, deduplicate, and enrich basic paper records.

This stage is conference-agnostic and does not crawl conference websites.
It performs:
- field cleanup and normalization
- record-level deduplication
- missing keyword generation from abstract via DeepSeek-chat
- strict preservation of unified schema fields
"""

import argparse
import hashlib
import importlib
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

schema_module = importlib.import_module("schema")
infer_defaults = schema_module.infer_defaults
normalize_record = schema_module.normalize_record

try:
    translate_agent_module = importlib.import_module("apiconfig.translate_agent")
    load_api_config = translate_agent_module.load_api_config
except Exception:  # pragma: no cover
    load_api_config = None

FATAL_STATUS_CODES = {400, 401, 403, 404}
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_BASE_URL = "https://models.sjtu.edu.cn/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek-chat"


@dataclass
class KeywordLlmConfig:
    """Runtime configuration for DeepSeek-chat keyword extraction."""

    base_url: str
    api_key: str
    model: str
    timeout: float = 25.0
    max_retries: int = 2
    retry_sleep: float = 2.0
    interval: float = 0.2


@dataclass
class KeywordLlmResult:
    """Keyword extraction output wrapper."""

    keywords: list[str]
    raw_content: str


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(description="Clean and enrich 01_basic records into 02_basic_enriched records.")
    parser.add_argument("--input-json", default="tmp/ICCV2025/01_basic.json")
    parser.add_argument("--output-json", default="tmp/ICCV2025/02_basic_enriched.json")
    parser.add_argument("--cache-json", default="tmp/ICCV2025/keyword_extract_cache.json")

    parser.add_argument("--disable-llm-keywords", action="store_true")
    parser.add_argument("--force-regenerate-keywords", action="store_true")
    parser.add_argument("--retry-empty-cache", action="store_true", default=True)
    parser.add_argument("--no-retry-empty-cache", dest="retry_empty_cache", action="store_false")
    parser.add_argument("--max-new-keywords", type=int, default=2000)

    parser.add_argument("--agent-api-key", default="")
    parser.add_argument("--agent-base-url", default="")
    parser.add_argument("--agent-config-md", default="apiconfig/sjtu_model_api.md")
    parser.add_argument("--agent-model", default="")
    parser.add_argument("--request-timeout", type=float, default=25.0)
    parser.add_argument("--agent-max-retries", type=int, default=2)
    parser.add_argument("--agent-retry-sleep", type=float, default=2.0)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--checkpoint-every", type=int, default=20)
    parser.add_argument("--allow-inplace", action="store_true")
    parser.add_argument("--require-all-keywords", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def log(message: str) -> None:
    """Print timestamped logs."""
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


def load_json(path: Path, default: Any) -> Any:
    """Load JSON payload from disk."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, payload: Any) -> None:
    """Save JSON payload to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def collapse_space(text: str) -> str:
    """Collapse repeated whitespaces."""
    return " ".join(str(text or "").split()).strip()


def normalize_category(text: str) -> str:
    """Normalize category formatting into snake_case style."""
    normalized = collapse_space(text).lower()
    normalized = normalized.replace("-", "_")
    normalized = re.sub(r"\s+", "_", normalized)
    normalized = re.sub(r"__+", "_", normalized)
    return normalized


def normalize_authors(raw_authors: Any) -> list[str]:
    """Normalize author list."""
    if isinstance(raw_authors, list):
        source = raw_authors
    else:
        source = [raw_authors]

    output: list[str] = []
    for value in source:
        name = collapse_space(str(value or ""))
        if not name:
            continue
        if name not in output:
            output.append(name)
    return output


def split_keyword_fragments(text: str) -> list[str]:
    """Split a text chunk into candidate keywords."""
    fragments = re.split(r"[,;|/]+", text)
    return [collapse_space(item) for item in fragments if collapse_space(item)]


def normalize_keywords(raw_keywords: Any) -> list[str]:
    """Normalize keyword list while preserving order."""
    if isinstance(raw_keywords, list):
        source = raw_keywords
    else:
        source = [raw_keywords]

    output: list[str] = []
    seen_lower: set[str] = set()

    for value in source:
        text = collapse_space(str(value or ""))
        if not text:
            continue

        for item in split_keyword_fragments(text):
            if not item:
                continue
            if len(item) > 80:
                continue
            lower = item.lower()
            if lower in seen_lower:
                continue
            seen_lower.add(lower)
            output.append(item)

    return output


def title_fallback_keywords(title: str, limit: int = 6) -> list[str]:
    """Generate deterministic fallback keywords from title tokens."""
    stopwords = {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "is",
        "of",
        "on",
        "or",
        "the",
        "to",
        "towards",
        "via",
        "with",
        "without",
    }
    candidates = re.findall(r"[A-Za-z0-9\-\+]+", str(title or ""))
    output: list[str] = []
    seen: set[str] = set()
    for token in candidates:
        item = token.strip()
        if not item:
            continue
        low = item.lower()
        if low in stopwords:
            continue
        if len(item) < 3 and not re.fullmatch(r"[A-Z0-9]{2,}", item):
            continue
        if low in seen:
            continue
        seen.add(low)
        output.append(item)
        if len(output) >= max(1, int(limit)):
            break
    return normalize_keywords(output)


def canonical_title(title: str) -> str:
    """Build canonical title key for deduplication."""
    text = collapse_space(title).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return collapse_space(text)


def dedup_key(record: dict[str, Any]) -> str:
    """Build a deterministic deduplication key."""
    source_specific = record.get("source_specific", {})
    if isinstance(source_specific, dict):
        for key in ("paper_url", "forum_id", "note_id", "doi"):
            value = collapse_space(str(source_specific.get(key, "") or "")).lower()
            if value:
                return f"{key}:{value}"

    title_key = canonical_title(str(record.get("title", "") or ""))
    if title_key:
        return f"title:{title_key}"
    return f"fallback:{id(record)}"


def record_quality_score(record: dict[str, Any]) -> int:
    """Compute quality score for dedup conflict resolution."""
    score = 0
    if collapse_space(str(record.get("abstract_en", "") or "")):
        score += 3
    if bool(record.get("keywords")):
        score += 3
    if collapse_space(str(record.get("bibtex", "") or "")):
        score += 2
    source_specific = record.get("source_specific", {})
    if isinstance(source_specific, dict):
        if collapse_space(str(source_specific.get("paper_url", "") or "")):
            score += 1
        if collapse_space(str(source_specific.get("pdf_url", "") or "")):
            score += 1
    return score


def ensure_3dgs_keyword(record: dict[str, Any]) -> None:
    """Ensure 3DGS appears as a standalone keyword when referenced in content."""
    title = str(record.get("title", "") or "")
    abstract = str(record.get("abstract_en", "") or "")
    joined_keywords = " ".join(str(item) for item in record.get("keywords", []))
    haystack = f"{title} {abstract} {joined_keywords}"

    if not re.search(r"\b3dgs\b", haystack, flags=re.IGNORECASE):
        return

    keywords = normalize_keywords(record.get("keywords", []))
    if not any(item.lower() == "3dgs" for item in keywords):
        keywords.append("3DGS")
    record["keywords"] = keywords


def keyword_cache_key(title: str, abstract: str) -> str:
    """Build cache key for abstract keyword extraction."""
    payload = f"{collapse_space(title)}\n{collapse_space(abstract)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def parse_keyword_json(content: str) -> list[str]:
    """Parse keyword JSON output from model content."""
    stripped = content.strip()
    if not stripped:
        return []

    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, list):
            return normalize_keywords(parsed)
        if isinstance(parsed, dict):
            value = parsed.get("keywords", [])
            return normalize_keywords(value)
    except Exception:
        pass

    match = re.search(r"\[[\s\S]*\]", stripped)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, list):
                return normalize_keywords(parsed)
        except Exception:
            pass

    lines = [line.strip(" -\t") for line in stripped.splitlines() if line.strip()]
    return normalize_keywords(lines)


def resolve_keyword_llm_config(args: argparse.Namespace) -> tuple[KeywordLlmConfig | None, str]:
    """Resolve DeepSeek-chat runtime config from args/env/config file."""
    parsed_config: dict[str, str] = {}
    if load_api_config is not None:
        config_path = Path(args.agent_config_md).expanduser().resolve()
        parsed_config = load_api_config(config_path)

    base_url = (
        collapse_space(args.agent_base_url)
        or collapse_space(os.environ.get("SJTU_LLM_BASE_URL", ""))
        or collapse_space(parsed_config.get("base_url", ""))
        or DEFAULT_BASE_URL
    )
    api_key = collapse_space(args.agent_api_key) or collapse_space(os.environ.get("SJTU_LLM_API_KEY", ""))
    model = (
        collapse_space(args.agent_model)
        or collapse_space(os.environ.get("SJTU_LLM_MODEL", ""))
        or collapse_space(parsed_config.get("model", ""))
        or DEFAULT_MODEL
    )

    if not api_key:
        return None, "missing api_key (set SJTU_LLM_API_KEY or pass --agent-api-key)"

    return KeywordLlmConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=max(1.0, float(args.request_timeout)),
        max_retries=max(0, int(args.agent_max_retries)),
        retry_sleep=max(0.0, float(args.agent_retry_sleep)),
        interval=max(0.0, float(args.interval)),
    ), f"enabled(model={model})"


def call_chat_completion(messages: list[dict[str, str]], cfg: KeywordLlmConfig) -> str:
    """Call DeepSeek chat completions endpoint with retry policy."""
    payload = {
        "model": cfg.model,
        "messages": messages,
        "stream": False,
        "temperature": 0.1,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg.api_key}",
    }

    last_error = ""
    for attempt in range(cfg.max_retries + 1):
        req = urllib.request.Request(cfg.base_url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=cfg.timeout) as response:
                response_data = json.loads(response.read().decode("utf-8", errors="ignore"))
            message = response_data.get("choices", [{}])[0].get("message", {})
            content = collapse_space(str(message.get("content", "") or ""))
            if not content:
                raise RuntimeError("empty content from keyword model response")
            time.sleep(cfg.interval)
            return content
        except urllib.error.HTTPError as exc:
            response_text = ""
            try:
                response_text = exc.read().decode("utf-8", errors="ignore")
            except Exception:
                response_text = str(exc)
            last_error = f"HTTP {exc.code}: {response_text[:300]}"
            if exc.code in FATAL_STATUS_CODES:
                raise RuntimeError(f"fatal API error {last_error}")
            if exc.code in RETRYABLE_STATUS_CODES and attempt < cfg.max_retries:
                time.sleep(cfg.retry_sleep)
                continue
            raise RuntimeError(f"keyword request failed: {last_error}")
        except urllib.error.URLError as exc:
            last_error = f"URLError: {exc.reason}"
            if attempt < cfg.max_retries:
                time.sleep(cfg.retry_sleep)
                continue
            raise RuntimeError(f"keyword request failed: {last_error}")
        except socket.timeout:
            last_error = f"socket.timeout after {cfg.timeout:.1f}s"
            if attempt < cfg.max_retries:
                time.sleep(cfg.retry_sleep)
                continue
            raise RuntimeError(f"keyword request failed: {last_error}")
        except Exception as exc:
            last_error = str(exc)
            if attempt < cfg.max_retries:
                time.sleep(cfg.retry_sleep)
                continue
            raise RuntimeError(f"keyword request failed: {last_error}")

    raise RuntimeError(f"keyword request failed: {last_error}")


def build_keyword_messages(title: str, abstract: str) -> list[dict[str, str]]:
    """Build LLM prompt messages for keyword extraction."""
    system_prompt = (
        "You extract concise paper keywords for machine learning papers. "
        "Return only valid JSON array of 5-10 English keyword strings. "
        "No markdown, no explanation."
    )
    user_prompt = (
        "Extract keywords from the following paper title and abstract.\n"
        "Rules:\n"
        "1) Prefer technical terms and task names.\n"
        "2) Keep keyword granularity useful for search.\n"
        "3) If '3DGS' appears in title or abstract, include exact keyword '3DGS'.\n"
        "4) Output JSON array only.\n\n"
        f"Title: {title}\n"
        f"Abstract: {abstract}"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def extract_keywords_from_abstract(
    title: str,
    abstract: str,
    llm_cfg: KeywordLlmConfig,
) -> KeywordLlmResult:
    """Extract keywords from title and abstract via DeepSeek-chat."""
    messages = build_keyword_messages(title, abstract)
    content = call_chat_completion(messages, llm_cfg)
    keywords = parse_keyword_json(content)
    return KeywordLlmResult(keywords=keywords, raw_content=content)


def main() -> int:
    """Program entrypoint."""
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    output_json = Path(args.output_json).expanduser().resolve()
    cache_json = Path(args.cache_json).expanduser().resolve()

    if input_json == output_json and not args.allow_inplace:
        print(
            "ERROR: input and output paths are identical. "
            "Use different output path, or pass --allow-inplace if you really want in-place overwrite."
        )
        return 1

    if not input_json.exists():
        print(f"ERROR: input file not found: {input_json}")
        return 1

    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    if len(records) == 0:
        log(f"WARN: input contains 0 records: {input_json}")
        log("WARN: check --input-json path and file content")

    cache = load_json(cache_json, {})
    if not isinstance(cache, dict):
        cache = {}

    llm_cfg: KeywordLlmConfig | None = None
    llm_desc = "disabled via --disable-llm-keywords"
    if not args.disable_llm_keywords:
        llm_cfg, llm_desc = resolve_keyword_llm_config(args)

    log("=" * 72)
    log("enrich_basic started")
    log(f"input  : {input_json}")
    log(f"output : {output_json}")
    log(f"cache  : {cache_json}")
    log(f"records: {len(records)}")
    log(f"llm keyword extraction enabled: {llm_cfg is not None}")
    log(f"llm details: {llm_desc}")

    defaults = infer_defaults([item for item in records if isinstance(item, dict)], input_json)

    cleaned: list[dict[str, Any]] = []
    keyword_generated = 0
    keyword_cache_hit = 0
    keyword_attempted = 0
    keyword_retry_empty_cache = 0
    fallback_filled = 0
    interrupted = False
    checkpoint_every = max(1, int(args.checkpoint_every))

    for index, item in enumerate(records):
        try:
            if not isinstance(item, dict):
                continue

            record = normalize_record(item, defaults)
            record["title"] = collapse_space(str(record.get("title", "") or ""))
            record["venue"] = collapse_space(str(record.get("venue", "") or ""))
            record["category"] = normalize_category(str(record.get("category", "") or ""))
            record["authors"] = normalize_authors(record.get("authors", []))
            record["keywords"] = normalize_keywords(record.get("keywords", []))
            record["abstract_en"] = collapse_space(str(record.get("abstract_en", "") or ""))
            record["abstract_zh"] = collapse_space(str(record.get("abstract_zh", "") or ""))
            record["bibtex"] = str(record.get("bibtex", "") or "").strip()

            source_specific = record.get("source_specific", {})
            if not isinstance(source_specific, dict):
                source_specific = {}

            need_keyword_generation = not record["keywords"] and bool(record["abstract_en"])
            if need_keyword_generation and llm_cfg is not None:
                cache_key = keyword_cache_key(record["title"], record["abstract_en"])
                cached_value = cache.get(cache_key)
                keyword_attempted += 1

                if isinstance(cached_value, dict) and not args.force_regenerate_keywords:
                    cached_keywords = normalize_keywords(cached_value.get("keywords", []))
                    if cached_keywords:
                        record["keywords"] = cached_keywords
                        source_specific["keywords_source"] = str(cached_value.get("source", "deepseek_chat") or "")
                        keyword_cache_hit += 1
                    else:
                        if args.retry_empty_cache and keyword_generated < max(0, int(args.max_new_keywords)):
                            keyword_retry_empty_cache += 1
                            try:
                                result = extract_keywords_from_abstract(record["title"], record["abstract_en"], llm_cfg)
                                extracted = normalize_keywords(result.keywords)
                                if extracted:
                                    record["keywords"] = extracted
                                    source_specific["keywords_source"] = "deepseek_chat"
                                    keyword_generated += 1
                                else:
                                    source_specific["keywords_source"] = "deepseek_chat"
                                cache[cache_key] = {
                                    "title": record["title"],
                                    "keywords": extracted,
                                    "source": "deepseek_chat",
                                    "raw": result.raw_content,
                                }
                            except Exception as exc:
                                if args.verbose:
                                    log(f"WARN retry-empty-cache failed at record {index}: {type(exc).__name__}: {exc}")
                                cache[cache_key] = {
                                    "title": record["title"],
                                    "keywords": [],
                                    "source": "deepseek_chat",
                                    "error": f"{type(exc).__name__}: {exc}",
                                }
                        else:
                            source_specific["keywords_source"] = "deepseek_chat"
                elif keyword_generated < max(0, int(args.max_new_keywords)):
                    try:
                        result = extract_keywords_from_abstract(record["title"], record["abstract_en"], llm_cfg)
                        extracted = normalize_keywords(result.keywords)
                        if extracted:
                            record["keywords"] = extracted
                            source_specific["keywords_source"] = "deepseek_chat"
                            keyword_generated += 1
                        cache[cache_key] = {
                            "title": record["title"],
                            "keywords": extracted,
                            "source": "deepseek_chat",
                            "raw": result.raw_content,
                        }
                    except Exception as exc:
                        if args.verbose:
                            log(f"WARN keyword extraction failed at record {index}: {type(exc).__name__}: {exc}")
                        cache[cache_key] = {
                            "title": record["title"],
                            "keywords": [],
                            "source": "deepseek_chat",
                            "error": f"{type(exc).__name__}: {exc}",
                        }

            ensure_3dgs_keyword(record)

            if args.require_all_keywords and not record["keywords"]:
                fallback = title_fallback_keywords(record.get("title", ""), limit=6)
                if fallback:
                    record["keywords"] = fallback
                    source_specific["keywords_source"] = source_specific.get("keywords_source", "title_fallback")
                    fallback_filled += 1
                    ensure_3dgs_keyword(record)

            record["keywords"] = normalize_keywords(record.get("keywords", []))
            record["source_specific"] = source_specific
            cleaned.append(record)

            if (index + 1) % checkpoint_every == 0:
                save_json(cache_json, cache)
                if args.verbose:
                    log(
                        f"progress {index + 1}/{len(records)} | "
                        f"keyword_attempted={keyword_attempted}, cache_hit={keyword_cache_hit}, generated={keyword_generated}"
                    )
        except KeyboardInterrupt:
            interrupted = True
            log("KeyboardInterrupt received: saving partial cache/output before exit...")
            break

    # Deduplicate with quality-aware conflict resolution.
    dedup_map: dict[str, dict[str, Any]] = {}
    duplicates = 0
    for record in cleaned:
        key = dedup_key(record)
        if key not in dedup_map:
            dedup_map[key] = record
            continue
        duplicates += 1
        if record_quality_score(record) > record_quality_score(dedup_map[key]):
            dedup_map[key] = record

    final_records = list(dedup_map.values())

    save_json(output_json, final_records)
    save_json(cache_json, cache)

    with_keywords = sum(1 for record in final_records if bool(record.get("keywords")))
    with_abstract = sum(1 for record in final_records if bool(collapse_space(str(record.get("abstract_en", "") or ""))))

    log("enrich_basic finished")
    log(f"records_cleaned   : {len(cleaned)}")
    log(f"records_deduped   : {len(final_records)}")
    log(f"duplicates_removed: {duplicates}")
    log(f"with_abstract_en  : {with_abstract}")
    log(f"with_keywords     : {with_keywords}")
    log(f"keyword_attempted : {keyword_attempted}")
    log(f"keyword_cache_hit : {keyword_cache_hit}")
    log(f"keyword_retry_empty_cache: {keyword_retry_empty_cache}")
    log(f"keyword_generated : {keyword_generated}")
    if args.require_all_keywords:
        log(f"fallback_filled  : {fallback_filled}")
    if interrupted:
        log("status           : interrupted (partial results saved)")
    log("=" * 72)

    return 130 if interrupted else 0


if __name__ == "__main__":
    raise SystemExit(main())
