#!/usr/bin/env python3
"""Consolidate pending_keywords in taxonomy.json into a reviewable structure.

Reduces noise by:
1. Dropping keywords already in taxonomy or blocklist
2. Normalizing (lowercase, dedup) and counting frequency
3. Grouping by suggested L3 domain
4. Tiering by frequency (high >=5, medium 3-4, low/longtail 1-2)

Writes consolidated structure back to taxonomy.json's pending_keywords as a dict,
and produces a flat summary for the visualization HTML.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_existing(tree: dict) -> set[str]:
    """Collect all keywords + aliases already present in the taxonomy tree."""
    existing: set[str] = set()

    def walk(node: dict) -> None:
        if isinstance(node, dict):
            for kw in node.get("keywords", []):
                existing.add(str(kw).lower().strip())
            for alias in node.get("aliases", {}):
                existing.add(str(alias).lower().strip())
            for key, val in node.items():
                if key not in ("keywords", "aliases") and isinstance(val, dict):
                    walk(val)

    walk(tree)
    return existing


def consolidate(taxonomy: dict) -> dict:
    """Build a consolidated, deduplicated, tiered view of pending keywords."""
    pending = taxonomy.get("pending_keywords", [])
    existing = collect_existing(taxonomy.get("tree", {}))
    blocklist = set(str(w).lower().strip() for w in taxonomy.get("blocklist", []))

    # Normalize and aggregate
    kw_count: Counter[str] = Counter()
    kw_domains: dict[str, Counter[str]] = defaultdict(Counter)  # keyword -> domain -> count
    kw_sources: dict[str, list[str]] = defaultdict(list)  # keyword -> sample paper titles

    for item in pending:
        if not isinstance(item, dict):
            continue
        kw = str(item.get("keyword", "")).lower().strip()
        if not kw or kw in existing or kw in blocklist:
            continue
        domain = str(item.get("suggested_domain", "")).strip()
        kw_count[kw] += 1
        if domain:
            kw_domains[kw][domain] += 1
        src = str(item.get("source_paper", "")).strip()
        if src and len(kw_sources[kw]) < 3:
            kw_sources[kw].append(src)

    # Build per-keyword consolidated entries
    def tier(count: int) -> str:
        if count >= 5:
            return "high"
        if count >= 3:
            return "medium"
        return "low"

    consolidated_keywords = []
    for kw, count in kw_count.most_common():
        # Most common suggested domain for this keyword
        top_domain = kw_domains[kw].most_common(1)[0][0] if kw_domains[kw] else ""
        consolidated_keywords.append({
            "keyword": kw,
            "count": count,
            "tier": tier(count),
            "suggested_domain": top_domain,
            "domain_votes": dict(kw_domains[kw]),
            "sample_papers": kw_sources[kw],
        })

    # Group by suggested domain for review
    by_domain: dict[str, list[dict]] = defaultdict(list)
    for entry in consolidated_keywords:
        by_domain[entry["suggested_domain"] or "(未分类)"].append(entry)

    # Sort each domain's keywords by count
    domain_groups = []
    for domain, entries in sorted(by_domain.items(), key=lambda x: -sum(e["count"] for e in x[1])):
        entries_sorted = sorted(entries, key=lambda e: -e["count"])
        domain_groups.append({
            "domain": domain,
            "total_keywords": len(entries_sorted),
            "total_occurrences": sum(e["count"] for e in entries_sorted),
            "high_tier": sum(1 for e in entries_sorted if e["tier"] == "high"),
            "keywords": entries_sorted,
        })

    tier_counts = Counter(e["tier"] for e in consolidated_keywords)

    return {
        "summary": {
            "raw_pending_count": len(pending),
            "unique_keywords": len(consolidated_keywords),
            "high_tier": tier_counts["high"],
            "medium_tier": tier_counts["medium"],
            "low_tier": tier_counts["low"],
            "domain_count": len(domain_groups),
        },
        "by_domain": domain_groups,
        "all_keywords": consolidated_keywords,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taxonomy-json", default="data/taxonomy.json")
    parser.add_argument("--output-json", default="data/pending_consolidated.json")
    parser.add_argument("--write-back", action="store_true",
                        help="Replace taxonomy.json pending_keywords with consolidated dict structure")
    args = parser.parse_args()

    taxonomy_path = Path(args.taxonomy_json).expanduser().resolve()
    taxonomy = load_json(taxonomy_path)

    result = consolidate(taxonomy)

    output_path = Path(args.output_json).expanduser().resolve()
    save_json(output_path, result)

    s = result["summary"]
    print("=" * 60)
    print("Pending keywords consolidation")
    print("=" * 60)
    print(f"Raw pending entries:     {s['raw_pending_count']}")
    print(f"Unique keywords:         {s['unique_keywords']}")
    print(f"  High tier (>=5):       {s['high_tier']}")
    print(f"  Medium tier (3-4):     {s['medium_tier']}")
    print(f"  Low tier (1-2):        {s['low_tier']}")
    print(f"Domain groups:           {s['domain_count']}")
    print(f"Output: {output_path}")

    if args.write_back:
        # Replace flat pending_keywords with consolidated structure
        taxonomy["pending_keywords_consolidated"] = {
            "summary": result["summary"],
            "by_domain": result["by_domain"],
        }
        save_json(taxonomy_path, taxonomy)
        print(f"Wrote consolidated structure back to {taxonomy_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
