#!/usr/bin/env python3
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_FIELDS: dict[str, type] = {
    "conference": str,
    "year": int,
    "source": str,
    "source_specific": dict,
    "category": str,
    "venue": str,
    "title": str,
    "authors": list,
    "keywords": list,
    "abstract_en": str,
    "abstract_zh": str,
    "github_repo_candidates": list,
    "repo_found_by_title_search": bool,
    "full_code": bool,
    "only_readme": bool,
    "only_project": bool,
    "only_checkpoint": bool,
    "bibtex": str,
    "abstract_github_urls": list,
    "repo_is_verified_by_readme": bool,
    "repo_is_fake_open_source": bool,
    "repo_fake_reason": str,
    "taxonomy_path": list,
    "taxonomy_keywords": list,
    "taxonomy_domain": str,
}

DEFAULTS: dict[str, Any] = {
    "conference": "",
    "year": 0,
    "source": "",
    "source_specific": {},
    "category": "",
    "venue": "",
    "title": "",
    "authors": [],
    "keywords": [],
    "abstract_en": "",
    "abstract_zh": "",
    "github_repo_candidates": [],
    "repo_found_by_title_search": False,
    "full_code": False,
    "only_readme": False,
    "only_project": False,
    "only_checkpoint": False,
    "bibtex": "",
    "abstract_github_urls": [],
    "repo_is_verified_by_readme": False,
    "repo_is_fake_open_source": False,
    "repo_fake_reason": "",
    "taxonomy_path": [],
    "taxonomy_keywords": [],
    "taxonomy_domain": "",
}

LIST_STR_FIELDS = {"authors", "keywords", "github_repo_candidates", "abstract_github_urls", "taxonomy_path", "taxonomy_keywords"}
NON_EMPTY_STRING_FIELDS = {"conference", "source", "title"}


@dataclass
class NormalizeOptions:
    default_conference: str = ""
    default_year: int = 0
    default_source: str = ""


def _coerce_int(value: Any, fallback: int = 0) -> int:
    if isinstance(value, bool):
        return fallback
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    if not text:
        return fallback
    try:
        return int(float(text))
    except Exception:
        return fallback


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        raw = value
    elif isinstance(value, tuple):
        raw = list(value)
    elif value is None:
        raw = []
    else:
        raw = [value]

    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if not text:
            continue
        if text not in out:
            out.append(text)
    return out


def _derive_source_specific(record: dict[str, Any], source_specific: dict[str, Any]) -> dict[str, Any]:
    derived = dict(source_specific)
    for key in ("note_id", "forum_id", "forum_url", "pdf_url", "doi", "proceedings_url"):
        if key in derived:
            continue
        value = record.get(key)
        if isinstance(value, (str, int, float, bool)) and str(value).strip():
            derived[key] = value
    return derived


def normalize_record(record: dict[str, Any], opts: NormalizeOptions | None = None) -> dict[str, Any]:
    opts = opts or NormalizeOptions()
    out: dict[str, Any] = {}

    for field, default in DEFAULTS.items():
        out[field] = record.get(field, default)

    out["conference"] = str(out.get("conference", "") or "").strip() or opts.default_conference
    normalized_year = _coerce_int(out.get("year"), fallback=opts.default_year)
    out["year"] = normalized_year if normalized_year > 0 else opts.default_year
    out["source"] = str(out.get("source", "") or "").strip() or opts.default_source

    source_specific = out.get("source_specific")
    if not isinstance(source_specific, dict):
        source_specific = {}
    out["source_specific"] = _derive_source_specific(record, source_specific)

    for field in ("category", "venue", "title", "abstract_en", "abstract_zh", "bibtex"):
        out[field] = str(out.get(field, "") or "").strip()

    for field in LIST_STR_FIELDS:
        out[field] = _as_str_list(out.get(field, []))

    for field in ("repo_found_by_title_search", "full_code", "only_readme", "only_project", "only_checkpoint",
                  "repo_is_verified_by_readme", "repo_is_fake_open_source"):
        out[field] = bool(out.get(field, False))

    return out


def validate_record(record: dict[str, Any], index: int) -> list[str]:
    errors: list[str] = []
    for field, expected_type in REQUIRED_FIELDS.items():
        if field not in record:
            errors.append(f"[{index}] missing required field: {field}")
            continue

        value = record[field]
        if not isinstance(value, expected_type):
            errors.append(
                f"[{index}] field '{field}' type mismatch: expected {expected_type.__name__}, got {type(value).__name__}"
            )
            continue

        if field in NON_EMPTY_STRING_FIELDS and isinstance(value, str) and not value.strip():
            errors.append(f"[{index}] field '{field}' must be non-empty")

        if field in LIST_STR_FIELDS and isinstance(value, list):
            for i, item in enumerate(value):
                if not isinstance(item, str):
                    errors.append(
                        f"[{index}] field '{field}[{i}]' type mismatch: expected str, got {type(item).__name__}"
                    )

    source_specific = record.get("source_specific")
    if isinstance(source_specific, dict):
        for key in source_specific.keys():
            if not isinstance(key, str):
                errors.append(f"[{index}] source_specific has non-string key: {key!r}")

    return errors


def infer_year_from_conference_name(conference: str) -> int:
    text = str(conference or "")
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 4:
        try:
            return int(digits[:4])
        except Exception:
            return 0
    return 0


def infer_defaults(records: list[dict[str, Any]], input_path: Path) -> NormalizeOptions:
    conference = ""
    year = 0
    source = ""

    for rec in records:
        conference = conference or str(rec.get("conference", "") or "").strip()
        source = source or str(rec.get("source", "") or "").strip()
        if not year:
            year = _coerce_int(rec.get("year"), fallback=0)
        if conference and source and year:
            break

    if not conference:
        conference = input_path.parent.name
    if not year:
        year = infer_year_from_conference_name(conference)
    if not source:
        source = "openreview"

    return NormalizeOptions(default_conference=conference, default_year=year, default_source=source)
