#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REQUIRED_FIELDS: dict[str, type | tuple[type, ...]] = {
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
}

LIST_STRING_FIELDS = {"authors", "keywords", "github_repo_candidates"}
NON_EMPTY_STRING_FIELDS = {"conference", "source", "title"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate conference paper JSON schema.")
    parser.add_argument(
        "--input-json",
        default="tmp/iclr2026test/01_basic.json",
        help="Input JSON file path. Expected top-level array of paper records.",
    )
    parser.add_argument(
        "--max-errors",
        type=int,
        default=200,
        help="Maximum number of validation errors to print.",
    )
    return parser.parse_args()


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Top-level JSON must be an array of paper records.")
    records: list[dict[str, Any]] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"Record at index {index} is not an object.")
        records.append(item)
    return records


def _type_name(expected: type | tuple[type, ...]) -> str:
    if isinstance(expected, tuple):
        return " | ".join(t.__name__ for t in expected)
    return expected.__name__


def validate_record(record: dict[str, Any], index: int) -> list[str]:
    errors: list[str] = []

    for field, expected_type in REQUIRED_FIELDS.items():
        if field not in record:
            errors.append(f"[{index}] missing required field: {field}")
            continue
        value = record[field]
        if not isinstance(value, expected_type):
            expected_name = _type_name(expected_type)
            actual_name = type(value).__name__
            errors.append(f"[{index}] field '{field}' type mismatch: " f"expected {expected_name}, got {actual_name}")
            continue

        if field in NON_EMPTY_STRING_FIELDS and isinstance(value, str) and not value.strip():
            errors.append(f"[{index}] field '{field}' must be non-empty")

        if field in LIST_STRING_FIELDS and isinstance(value, list):
            for item_index, item in enumerate(value):
                if not isinstance(item, str):
                    item_type = type(item).__name__
                    errors.append(
                        f"[{index}] field '{field}[{item_index}]' " f"type mismatch: expected str, got {item_type}"
                    )

    source_specific = record.get("source_specific")
    if isinstance(source_specific, dict):
        for key, value in source_specific.items():
            if not isinstance(key, str):
                errors.append(f"[{index}] source_specific key is not str: {key!r}")
            if not isinstance(value, (str, int, float, bool, dict, list, type(None))):
                errors.append(f"[{index}] source_specific['{key}'] has unsupported type: {type(value).__name__}")

    return errors


def main() -> int:
    args = parse_args()
    input_path = Path(args.input_json).expanduser().resolve()

    try:
        records = load_records(input_path)
    except Exception as error:
        print(f"ERROR: {error}")
        return 2

    all_errors: list[str] = []
    for index, record in enumerate(records):
        all_errors.extend(validate_record(record, index))
        if len(all_errors) >= args.max_errors:
            break

    print("=" * 72)
    print("Schema Validation Report")
    print("=" * 72)
    print(f"Input: {input_path}")
    print(f"Records: {len(records)}")
    print(f"Required fields: {len(REQUIRED_FIELDS)}")

    if all_errors:
        print(f"Status: FAILED ({len(all_errors)} errors shown)")
        for error in all_errors[: args.max_errors]:
            print(f"- {error}")
        return 1

    print("Status: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
