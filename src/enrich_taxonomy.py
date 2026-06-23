#!/usr/bin/env python3
"""LLM-based taxonomy classifier for paper domain and keyword assignment.

Each paper is sent to deepseek-chat to:
1. Select domain_path from the managed taxonomy tree (L1>L2>L3)
2. Choose canonical keywords from taxonomy L4
3. Judge keyword adequacy and suggest supplementary keywords
4. Write supplementary keywords to taxonomy.json pending area

Supports --max-items for 50-paper validation mode, caching, checkpoint every 50.
"""
from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from utils import load_json, save_json


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-json", default="data/CVPR2026/papers.json")
    parser.add_argument("--output-json", default="")
    parser.add_argument("--taxonomy-json", default="data/taxonomy.json")
    parser.add_argument("--cache-json", default="tmp/CVPR2026/taxonomy_cache.json")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--api-url", default="https://models.sjtu.edu.cn/api/v1/chat/completions")
    parser.add_argument("--interval", type=float, default=6.5, help="Seconds between API calls (10 req/min limit)")
    parser.add_argument("--max-items", type=int, default=0, help="Limit to N papers (0=all, for 50-paper validation)")
    parser.add_argument("--overwrite", action="store_true", help="Re-classify papers even if cached")
    return parser.parse_args()


def build_taxonomy_context(taxonomy: dict) -> str:
    """Build a compact text representation of the taxonomy tree for LLM prompt."""
    lines = ["# Taxonomy Hierarchy (L1>L2>L3 domain)"]
    tree = taxonomy.get("tree", {})

    def walk(node: dict, path: list[str], depth: int) -> None:
        if isinstance(node, dict):
            for key, val in node.items():
                if key in ("keywords", "aliases"):
                    continue
                new_path = path + [key]
                indent = "  " * depth
                # Check if this is a leaf domain (has keywords)
                if isinstance(val, dict) and "keywords" in val:
                    kw_sample = val["keywords"][:5]
                    lines.append(f"{indent}- {' > '.join(new_path)} (keywords: {', '.join(kw_sample)}...)")
                else:
                    lines.append(f"{indent}- {' > '.join(new_path)}")
                    walk(val, new_path, depth + 1)

    walk(tree, [], 0)
    return "\n".join(lines)


def call_llm(
    title: str,
    abstract: str,
    existing_keywords: list[str],
    taxonomy_context: str,
    api_key: str,
    api_url: str,
) -> dict[str, Any] | None:
    """Call SJTU deepseek-chat to classify paper into taxonomy.

    Returns parsed JSON: {domain_path, keywords, keywords_adequate, supplementary_keywords}
    or None on error.
    """
    system_prompt = """You are a research paper taxonomy classifier. Given a taxonomy tree and a paper, you must:
1. Select the most appropriate domain_path (a list of 3 strings: [L1, L2, L3]) from the taxonomy
2. Choose canonical keywords from the taxonomy's L4 keywords that apply to this paper (max 8)
3. Judge if the keywords are adequate to describe the paper
4. If inadequate, suggest supplementary keywords (max 5) that should be added to the taxonomy

Output ONLY valid JSON in this exact format:
{
  "domain_path": ["Level1", "Level2", "Level3Domain"],
  "keywords": ["keyword1", "keyword2", ...],
  "keywords_adequate": true,
  "supplementary_keywords": ["newkw1", "newkw2"]
}

Rules:
- domain_path MUST be exactly 3 levels and exist in the provided taxonomy tree
- keywords must come from the taxonomy's predefined keyword lists
- supplementary_keywords are NEW keywords not in taxonomy, should be specific/technical
- If keywords are adequate, set supplementary_keywords to []
- Choose the MOST SPECIFIC domain that fits the paper's PRIMARY contribution
- DISAMBIGUATION for 3D/4D vision: if the paper models TIME/MOTION/DYNAMICS (dynamic scenes,
  moving objects, video-to-4D, deformation, temporal evolution, 4D Gaussian Splatting/4DGS,
  volumetric/free-viewpoint video), classify as "4D Reconstruction" — NOT "Gaussian Splatting"
  or "3D Reconstruction". Reserve "Gaussian Splatting" for STATIC 3DGS scene representation,
  and "3D Reconstruction" for STATIC geometry/NeRF/multi-view reconstruction.
"""

    user_prompt = f"""# Taxonomy
{taxonomy_context}

# Paper to Classify
Title: {title}
Abstract: {abstract[:1000]}
Existing keywords (from extraction): {', '.join(existing_keywords[:15])}

Classify this paper. Return JSON only."""

    payload = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "temperature": 0.1,
    }

    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, timeout=60, context=ctx) as resp:
            result = json.load(resp)
        content = result["choices"][0]["message"]["content"].strip()

        # Parse JSON from response (may have markdown wrapper)
        if content.startswith("```"):
            # Strip markdown code fences
            content = "\n".join(content.split("\n")[1:-1])

        parsed = json.loads(content)
        return parsed
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {e.reason}")
        return None
    except json.JSONDecodeError as e:
        print(f"  JSON parse error: {e}")
        return None
    except Exception as e:
        print(f"  API error: {e}")
        return None


def validate_domain_path(path: list[str], taxonomy: dict) -> list[str]:
    """Validate domain_path exists in taxonomy tree. Return nearest valid path if not."""
    if not isinstance(path, list) or len(path) != 3:
        return []

    tree = taxonomy.get("tree", {})

    # Walk down the path
    current = tree
    valid_path = []
    for level in path:
        if not isinstance(current, dict) or level not in current:
            # Path invalid at this level, return what we have so far
            return valid_path
        valid_path.append(level)
        current = current[level]

    # Check if final level is actually a domain (has keywords)
    if not isinstance(current, dict) or "keywords" not in current:
        return valid_path[:-1]  # Last level wasn't a domain

    return valid_path


def main() -> int:
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    output_json = Path(args.output_json or args.input_json).expanduser().resolve()
    taxonomy_json = Path(args.taxonomy_json).expanduser().resolve()
    cache_json = Path(args.cache_json).expanduser().resolve()

    api_key = args.api_key or os.environ.get("SJTU_LLM_API_KEY") or ""
    if not api_key:
        print("ERROR: --api-key or SJTU_LLM_API_KEY required")
        return 1

    if not input_json.exists():
        print(f"ERROR: {input_json} not found")
        return 1
    if not taxonomy_json.exists():
        print(f"ERROR: {taxonomy_json} not found")
        return 1

    papers = load_json(input_json, [])
    taxonomy = load_json(taxonomy_json, {})
    cache = load_json(cache_json, {})

    if args.max_items > 0:
        papers = papers[:args.max_items]
        print(f"Limiting to first {args.max_items} papers for validation")

    print(f"Papers: {len(papers)}")
    print(f"Taxonomy version: {taxonomy.get('version', 'unknown')}")

    taxonomy_context = build_taxonomy_context(taxonomy)

    classified = 0
    supplementary_added = 0

    for i, paper in enumerate(papers):
        if not isinstance(paper, dict):
            continue

        title = str(paper.get("title", "") or "").strip()
        if not title:
            continue

        # Check cache
        cache_key = title.lower().strip()
        if cache_key in cache and not args.overwrite:
            # Use cached result
            cached = cache[cache_key]
            paper["taxonomy_path"] = cached.get("domain_path", [])
            paper["taxonomy_keywords"] = cached.get("keywords", [])
            paper["taxonomy_domain"] = cached["domain_path"][-1] if cached.get("domain_path") else ""
            continue

        abstract = str(paper.get("abstract_en", "") or "").strip()
        existing_kw = paper.get("keywords", [])

        print(f"[{i+1}/{len(papers)}] {title[:60]}...")

        result = call_llm(title, abstract, existing_kw, taxonomy_context, api_key, args.api_url)

        if result is None:
            print("  -> API call failed, skipping")
            time.sleep(args.interval * 2)  # Back off on error
            continue

        # Validate domain_path
        domain_path = validate_domain_path(result.get("domain_path", []), taxonomy)
        if len(domain_path) != 3:
            print(f"  -> WARNING: Invalid domain_path {result.get('domain_path')}, got {domain_path}")

        keywords = result.get("keywords", [])[:8]  # Cap at 8
        supplementary = result.get("supplementary_keywords", [])[:5]  # Cap at 5

        # Write to paper
        paper["taxonomy_path"] = domain_path
        paper["taxonomy_keywords"] = keywords
        paper["taxonomy_domain"] = domain_path[-1] if domain_path else ""

        # Cache result
        cache[cache_key] = {
            "domain_path": domain_path,
            "keywords": keywords,
            "supplementary": supplementary,
        }

        # Add supplementary keywords to taxonomy pending
        if supplementary:
            for sup_kw in supplementary:
                taxonomy.setdefault("pending_keywords", []).append({
                    "keyword": sup_kw,
                    "source_paper": title,
                    "suggested_domain": " > ".join(domain_path) if domain_path else "unknown",
                })
            supplementary_added += len(supplementary)

        classified += 1
        print(f"  -> {' > '.join(domain_path)}")
        print(f"     keywords: {', '.join(keywords[:5])}")
        if supplementary:
            print(f"     supplementary: {', '.join(supplementary)}")

        # Checkpoint every 50
        if classified > 0 and classified % 50 == 0:
            save_json(output_json, papers)
            save_json(cache_json, cache)
            save_json(taxonomy_json, taxonomy)
            print(f"  -> Checkpoint: {classified} classified")

        time.sleep(args.interval)

    # Final save
    save_json(output_json, papers)
    save_json(cache_json, cache)
    save_json(taxonomy_json, taxonomy)

    print("=" * 72)
    print("enrich_taxonomy finished")
    print(f"input  : {input_json}")
    print(f"output : {output_json}")
    print(f"taxonomy: {taxonomy_json}")
    print(f"cache  : {cache_json}")
    print(f"classified this run: {classified}")
    print(f"supplementary keywords added to pending: {supplementary_added}")
    with_taxonomy = sum(1 for p in papers if isinstance(p, dict) and p.get("taxonomy_path"))
    print(f"papers with taxonomy_path: {with_taxonomy}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
