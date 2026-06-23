#!/usr/bin/env python3
"""Merge high/medium-tier pending keywords into taxonomy.json L3 domains.

Backs up the original taxonomy.json to data/<timestamp>-taxonomy.json first,
then adds qualifying keywords to their suggested L3 domain's keyword list
(deduplicated, skipping existing keywords/aliases/blocklist).

The consumed pending keywords are removed from pending_keywords.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_existing(tree: dict) -> set[str]:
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


def get_l3_node(tree: dict, path: str) -> dict | None:
    """Resolve 'L1 > L2 > L3' to the L3 node dict."""
    parts = [p.strip() for p in path.split(">")]
    if len(parts) != 3:
        return None
    node = tree
    for part in parts:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) and "keywords" in node else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taxonomy-json", default="data/taxonomy.json")
    parser.add_argument("--consolidated-json", default="data/pending_consolidated.json")
    parser.add_argument("--tiers", default="high,medium", help="Comma-separated tiers to merge")
    parser.add_argument("--timestamp", default="", help="Backup timestamp (passed in; scripts cannot call time)")
    args = parser.parse_args()

    taxonomy_path = Path(args.taxonomy_json).expanduser().resolve()
    consolidated_path = Path(args.consolidated_json).expanduser().resolve()
    tiers = set(t.strip() for t in args.tiers.split(",") if t.strip())

    taxonomy = load_json(taxonomy_path)
    consolidated = load_json(consolidated_path)

    # Backup original with timestamp
    ts = args.timestamp.strip() or "backup"
    backup_path = taxonomy_path.parent / f"{ts}-taxonomy.json"
    shutil.copy2(taxonomy_path, backup_path)
    print(f"Backed up original to: {backup_path}")

    tree = taxonomy["tree"]
    existing = collect_existing(tree)
    blocklist = set(str(w).lower().strip() for w in taxonomy.get("blocklist", []))

    # Select keywords to merge
    to_merge = [k for k in consolidated["all_keywords"] if k["tier"] in tiers]
    print(f"Candidates ({'+'.join(sorted(tiers))}): {len(to_merge)}")

    merged_count = 0
    skipped_existing = 0
    skipped_no_domain = 0
    merged_keywords: set[str] = set()
    per_domain_added: dict[str, int] = {}

    for entry in to_merge:
        kw = entry["keyword"].lower().strip()
        domain = entry["suggested_domain"]

        if kw in existing or kw in blocklist:
            skipped_existing += 1
            continue

        l3_node = get_l3_node(tree, domain)
        if l3_node is None:
            skipped_no_domain += 1
            continue

        # Add to L3 keywords (avoid duplicates within the node)
        node_kws = l3_node.setdefault("keywords", [])
        node_kws_lower = {str(k).lower().strip() for k in node_kws}
        if kw not in node_kws_lower:
            node_kws.append(kw)
            existing.add(kw)  # prevent re-adding the same kw to another domain
            merged_keywords.add(kw)
            merged_count += 1
            per_domain_added[domain] = per_domain_added.get(domain, 0) + 1

    # Remove merged keywords from flat pending_keywords
    original_pending = taxonomy.get("pending_keywords", [])
    remaining_pending = [
        p for p in original_pending
        if isinstance(p, dict) and str(p.get("keyword", "")).lower().strip() not in merged_keywords
    ]
    removed_pending = len(original_pending) - len(remaining_pending)
    taxonomy["pending_keywords"] = remaining_pending

    save_json(taxonomy_path, taxonomy)

    print("=" * 60)
    print("Merge complete")
    print("=" * 60)
    print(f"Keywords merged into taxonomy:  {merged_count}")
    print(f"Skipped (already existing):     {skipped_existing}")
    print(f"Skipped (no matching domain):   {skipped_no_domain}")
    print(f"Pending entries removed:        {removed_pending}")
    print(f"Pending entries remaining:      {len(remaining_pending)}")
    print(f"\nTop 10 domains by keywords added:")
    for domain, cnt in sorted(per_domain_added.items(), key=lambda x: -x[1])[:10]:
        print(f"  {cnt:3} {domain}")
    print(f"\nBackup: {backup_path}")
    print(f"Updated: {taxonomy_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
