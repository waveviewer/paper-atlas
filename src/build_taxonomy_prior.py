#!/usr/bin/env python3
"""Build taxonomy keyword prior from CVPR2026 keyword frequency analysis.

Reads existing data/taxonomy.json, analyzes keyword frequencies from papers.json,
suggests additional keywords for each domain, and reports potential aliases/blocklist additions.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def normalize_keyword(kw: str) -> str:
    """Basic normalization: lowercase, strip, collapse whitespace."""
    return re.sub(r'\s+', ' ', kw.lower().strip())


def suggest_aliases(keywords: list[str], threshold: int = 3) -> dict[str, str]:
    """Suggest alias mappings based on edit distance and common patterns.

    Looks for:
    - singular/plural (model/models)
    - with/without hyphens (text-to-image vs text to image)
    - shortened forms
    """
    aliases = {}
    norm_map = {}
    for kw in keywords:
        norm = normalize_keyword(kw)
        if norm not in norm_map:
            norm_map[norm] = kw

    # Plural -> singular
    for kw in keywords:
        norm = normalize_keyword(kw)
        if norm.endswith('s') and len(norm) > 3:
            singular = norm[:-1]
            if singular in norm_map and singular != norm:
                aliases[kw] = norm_map[singular]

    # Hyphen variants
    for kw in keywords:
        norm = normalize_keyword(kw)
        if '-' in norm:
            no_hyphen = norm.replace('-', ' ')
            if no_hyphen in norm_map and no_hyphen != norm:
                aliases[kw] = norm_map[no_hyphen]
        elif ' ' in norm:
            with_hyphen = norm.replace(' ', '-')
            if with_hyphen in norm_map and with_hyphen != norm:
                aliases[kw] = norm_map[with_hyphen]

    return aliases


def analyze_frequency(papers_json: Path, taxonomy_json: Path) -> None:
    """Analyze keyword frequency and suggest taxonomy additions."""
    papers = load_json(papers_json)
    taxonomy = load_json(taxonomy_json)

    # Collect all keywords from papers
    all_keywords = Counter()
    for paper in papers:
        for kw in paper.get("keywords", []):
            norm = normalize_keyword(kw)
            if norm:
                all_keywords[norm] += 1

    print(f"Total papers: {len(papers)}")
    print(f"Unique keywords (normalized): {len(all_keywords)}")
    print(f"Keywords appearing >= 10 times: {sum(1 for c in all_keywords.values() if c >= 10)}")
    print()

    # Build set of all keywords already in taxonomy
    taxonomy_keywords = set()
    blocklist = set(normalize_keyword(w) for w in taxonomy.get("blocklist", []))

    def collect_from_tree(node: dict) -> None:
        if isinstance(node, dict):
            if "keywords" in node:
                for kw in node["keywords"]:
                    taxonomy_keywords.add(normalize_keyword(kw))
                for alias in node.get("aliases", {}).keys():
                    taxonomy_keywords.add(normalize_keyword(alias))
            for child in node.values():
                if isinstance(child, dict):
                    collect_from_tree(child)

    collect_from_tree(taxonomy.get("tree", {}))

    print(f"Keywords in taxonomy: {len(taxonomy_keywords)}")
    print(f"Blocklist size: {len(blocklist)}")
    print()

    # Find high-frequency keywords not in taxonomy or blocklist
    missing = []
    for kw, count in all_keywords.most_common(200):
        if kw not in taxonomy_keywords and kw not in blocklist:
            missing.append((kw, count))

    print("=== Top 50 high-frequency keywords MISSING from taxonomy (>= 10 occurrences) ===")
    for kw, count in missing[:50]:
        if count >= 10:
            print(f"  {count:4} {kw}")
    print()

    # Suggest potential blocklist additions (very broad keywords)
    broad_patterns = ["learning", "model", "method", "approach", "framework", "network", "system"]
    potential_blocklist = []
    for kw, count in all_keywords.most_common(100):
        if count > 50 and kw not in blocklist and kw not in taxonomy_keywords:
            if any(pattern in kw for pattern in broad_patterns) or len(kw.split()) == 1:
                potential_blocklist.append((kw, count))

    if potential_blocklist:
        print("=== Potential blocklist additions (broad/generic, >50 occurrences) ===")
        for kw, count in potential_blocklist[:20]:
            print(f"  {count:4} {kw}")
        print()

    # Suggest aliases for existing taxonomy keywords
    print("=== Suggested aliases for existing taxonomy keywords ===")
    # For each taxonomy keyword, find similar variants in corpus
    for tax_kw in sorted(taxonomy_keywords)[:30]:  # Sample first 30
        variants = []
        # Look for keywords containing this one or vice versa
        for corpus_kw, count in all_keywords.items():
            if corpus_kw == tax_kw:
                continue
            if tax_kw in corpus_kw or corpus_kw in tax_kw:
                if count >= 5:
                    variants.append((corpus_kw, count))
        if variants:
            print(f"  {tax_kw}:")
            for var, count in sorted(variants, key=lambda x: -x[1])[:3]:
                print(f"    -> {var} ({count})")
    print()

    # Domain-level keyword suggestions
    print("=== High-frequency keywords by rough topic (for manual domain assignment) ===")
    topics = {
        "3D/Reconstruction": ["3d", "reconstruction", "nerf", "mesh", "point cloud", "depth"],
        "Diffusion/Generation": ["diffusion", "generation", "synthesis", "image generation", "video generation"],
        "Vision-Language": ["vision-language", "multimodal", "clip", "vqa", "captioning"],
        "LLM": ["llm", "large language", "reasoning", "agent", "instruction"],
        "Detection/Segmentation": ["detection", "segmentation", "object", "instance"],
        "Video": ["video", "motion", "temporal", "tracking", "action"],
    }
    for topic, hints in topics.items():
        print(f"\n  {topic}:")
        related = []
        for kw, count in all_keywords.most_common(300):
            if any(h in kw for h in hints) and kw not in taxonomy_keywords and kw not in blocklist:
                related.append((kw, count))
        for kw, count in related[:10]:
            print(f"    {count:4} {kw}")

    print("\n" + "=" * 72)
    print("Review suggestions above and manually edit data/taxonomy.json to incorporate.")
    print("Then proceed to Step 3 (enrich_taxonomy.py).")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--papers-json", default="data/CVPR2026/papers.json")
    parser.add_argument("--taxonomy-json", default="data/taxonomy.json")
    args = parser.parse_args()

    papers_path = Path(args.papers_json).expanduser().resolve()
    taxonomy_path = Path(args.taxonomy_json).expanduser().resolve()

    if not papers_path.exists():
        print(f"ERROR: {papers_path} not found")
        return 1
    if not taxonomy_path.exists():
        print(f"ERROR: {taxonomy_path} not found")
        return 1

    analyze_frequency(papers_path, taxonomy_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
