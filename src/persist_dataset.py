#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from schema import infer_defaults, normalize_record, validate_record


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize, validate, deduplicate and persist final papers dataset.")
    parser.add_argument("--input-json", default="tmp/iclr2026test/05_github_labeled.json")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--papers-json", default="")
    parser.add_argument("--stats-json", default="")
    parser.add_argument("--conference", default="")
    parser.add_argument("--year", type=int, default=0)
    parser.add_argument("--source", default="")
    parser.add_argument(
        "--strict", action="store_true", help="Fail if any validation error remains after normalization"
    )
    parser.add_argument("--drop-invalid", action="store_true", help="Drop invalid records before persistence")
    parser.add_argument("--max-errors", type=int, default=100)
    return parser.parse_args()


def dedup_key(record: dict[str, Any]) -> str:
    source_specific = record.get("source_specific")
    if isinstance(source_specific, dict):
        for key in ("forum_id", "note_id", "doi", "paper_id"):
            value = str(source_specific.get(key, "") or "").strip().lower()
            if value:
                return f"{key}:{value}"

    title = str(record.get("title", "") or "").strip().lower()
    if title:
        return f"title:{title}"

    return f"fallback:{id(record)}"


def quality_score(record: dict[str, Any]) -> int:
    score = 0
    if str(record.get("abstract_en", "") or "").strip():
        score += 2
    if str(record.get("abstract_zh", "") or "").strip():
        score += 2
    if record.get("github_repo_candidates"):
        score += 2
    if bool(record.get("full_code")):
        score += 3
    if str(record.get("bibtex", "") or "").strip():
        score += 1
    return score


def main() -> int:
    args = parse_args()

    input_json = Path(args.input_json).expanduser().resolve()
    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    base_defaults = infer_defaults([r for r in records if isinstance(r, dict)], input_json)
    if args.conference:
        base_defaults.default_conference = str(args.conference).strip()
    if args.year:
        base_defaults.default_year = int(args.year)
    if args.source:
        base_defaults.default_source = str(args.source).strip()

    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else Path("data") / base_defaults.default_conference
    )
    output_dir = output_dir if output_dir.is_absolute() else output_dir.resolve()

    papers_json = Path(args.papers_json).expanduser().resolve() if args.papers_json else output_dir / "papers.json"
    stats_json = Path(args.stats_json).expanduser().resolve() if args.stats_json else output_dir / "stats.json"

    normalized: list[dict[str, Any]] = []
    validation_errors: list[str] = []

    for index, rec in enumerate(records):
        if not isinstance(rec, dict):
            validation_errors.append(f"[{index}] record is not an object")
            continue

        nr = normalize_record(rec, base_defaults)
        errs = validate_record(nr, index)
        if errs:
            validation_errors.extend(errs)
        normalized.append(nr)

    deduped_map: dict[str, dict[str, Any]] = {}
    deduplicated_count = 0
    for rec in normalized:
        key = dedup_key(rec)
        if key not in deduped_map:
            deduped_map[key] = rec
            continue
        deduplicated_count += 1
        if quality_score(rec) > quality_score(deduped_map[key]):
            deduped_map[key] = rec

    deduped = list(deduped_map.values())

    invalid_keys: set[str] = set()
    if validation_errors:
        for err in validation_errors:
            if err.startswith("[") and "]" in err:
                invalid_keys.add(err.split("]", 1)[0] + "]")

    final_records = deduped
    dropped_invalid = 0

    if args.drop_invalid:
        valid_records: list[dict[str, Any]] = []
        for i, rec in enumerate(deduped):
            errs = validate_record(rec, i)
            if errs:
                dropped_invalid += 1
                continue
            valid_records.append(rec)
        final_records = valid_records

    final_errors: list[str] = []
    for i, rec in enumerate(final_records):
        final_errors.extend(validate_record(rec, i))

    if args.strict and final_errors:
        print("=" * 72)
        print("persist_dataset failed (strict mode)")
        print(f"input : {input_json}")
        print(f"errors: {len(final_errors)}")
        for item in final_errors[: max(1, int(args.max_errors))]:
            print(f"- {item}")
        print("=" * 72)
        return 1

    save_json(papers_json, final_records)

    stats = {
        "conference": base_defaults.default_conference,
        "year": base_defaults.default_year,
        "source": base_defaults.default_source,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_json": str(input_json),
        "papers_json": str(papers_json),
        "records_input": len(records),
        "records_normalized": len(normalized),
        "records_deduplicated": deduplicated_count,
        "records_persisted": len(final_records),
        "validation_errors_before_drop": len(validation_errors),
        "validation_errors_final": len(final_errors),
        "dropped_invalid": dropped_invalid,
        "with_abstract_en": sum(1 for r in final_records if str(r.get("abstract_en", "") or "").strip()),
        "with_abstract_zh": sum(1 for r in final_records if str(r.get("abstract_zh", "") or "").strip()),
        "with_repo_candidates": sum(1 for r in final_records if bool(r.get("github_repo_candidates"))),
        "repo_found_by_title_search": sum(1 for r in final_records if bool(r.get("repo_found_by_title_search"))),
        "full_code": sum(1 for r in final_records if bool(r.get("full_code"))),
        "only_readme": sum(1 for r in final_records if bool(r.get("only_readme"))),
        "only_project": sum(1 for r in final_records if bool(r.get("only_project"))),
        "only_checkpoint": sum(1 for r in final_records if bool(r.get("only_checkpoint"))),
    }
    save_json(stats_json, stats)

    print("=" * 72)
    print("persist_dataset finished")
    print(f"input  : {input_json}")
    print(f"papers : {papers_json}")
    print(f"stats  : {stats_json}")
    print(f"records_input: {len(records)}")
    print(f"records_persisted: {len(final_records)}")
    print(f"deduplicated: {deduplicated_count}")
    print(f"validation_errors_before_drop: {len(validation_errors)}")
    print(f"validation_errors_final: {len(final_errors)}")
    print("=" * 72)

    if final_errors:
        print("WARN: persisted with validation errors (use --strict to fail)")
        for item in final_errors[: max(1, int(args.max_errors))]:
            print(f"- {item}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
