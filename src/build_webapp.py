#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from topic_analysis import analyze_papers, classify_domain, classify_topics, normalize_text
from webapp_template import HTML_TEMPLATE


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build conference web app from persisted papers dataset.")
    parser.add_argument("--input-json", default="data/iclr2026test/papers.json")
    parser.add_argument("--stats-json", default="", help="Optional stats json from persist_dataset")
    parser.add_argument("--output-dir", default="", help="Default: webapp/<conference>")
    parser.add_argument("--conference-name", default="", help="Display name, default from first record conference")
    parser.add_argument("--creator-name", default="David Zhong")
    parser.add_argument("--creator-email", default="zhonghouqiang@sjtu.edu.cn")
    parser.add_argument("--copyright-license", default="CC BY 4.0")
    return parser.parse_args()


def _source_specific(rec: dict[str, Any]) -> dict[str, Any]:
    src = rec.get("source_specific", {})
    return src if isinstance(src, dict) else {}


def _paper_id(rec: dict[str, Any]) -> str:
    src = _source_specific(rec)
    for key in ("forum_id", "note_id", "paper_id", "doi"):
        value = str(src.get(key, "") or "").strip()
        if value:
            return value
    title = str(rec.get("title", "") or "").strip()
    return title or f"paper-{abs(hash(json.dumps(rec, sort_keys=True, ensure_ascii=False)))}"


def to_web_papers(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    papers: list[dict[str, Any]] = []
    for rec in records:
        if not isinstance(rec, dict):
            continue

        title = str(rec.get("title", "") or "").strip()
        keywords = [str(k).strip() for k in rec.get("keywords", []) if str(k).strip()]
        abstract_en = str(rec.get("abstract_en", "") or "").strip()
        text = normalize_text(" ".join([title, " ".join(keywords), abstract_en]))

        # Prefer taxonomy fields, fallback to legacy classify
        if rec.get("taxonomy_domain"):
            domain = rec["taxonomy_domain"]
            topics = rec.get("taxonomy_path", [])  # Full path as topics
            taxonomy_keywords = rec.get("taxonomy_keywords", [])
        else:
            # Legacy classification
            domain = classify_domain(text)
            topics = classify_topics(domain, text, keywords)
            taxonomy_keywords = []

        src = _source_specific(rec)
        forum_url = str(src.get("forum_url", "") or "").strip()
        paper_url = str(src.get("paper_url", "") or "").strip()
        pdf_url = str(src.get("pdf_url", "") or "").strip()
        forum_id = _paper_id(rec)

        repo_candidates = [str(u).strip() for u in rec.get("github_repo_candidates", []) if str(u).strip()]

        papers.append(
            {
                "forum_id": forum_id,
                "note_id": str(src.get("note_id", "") or forum_id),
                "title": title,
                "authors": [str(a).strip() for a in rec.get("authors", []) if str(a).strip()],
                "keywords": keywords,
                "category": str(rec.get("category", "") or "").strip(),
                "venue": str(rec.get("venue", "") or "").strip(),
                "forum_url": forum_url,
                "paper_url": paper_url,
                "pdf_url": pdf_url,
                "abstract_en": abstract_en,
                "abstract_zh": str(rec.get("abstract_zh", "") or "").strip(),
                "domain": domain,
                "topics": topics,
                "taxonomy_path": rec.get("taxonomy_path", []),
                "taxonomy_domain": rec.get("taxonomy_domain", ""),
                "taxonomy_keywords": taxonomy_keywords,
                "github_repo_candidates": repo_candidates,
                "repo_found_by_title_search": bool(rec.get("repo_found_by_title_search", False)),
                "has_open_source_repo": bool(repo_candidates),
                "full_code": bool(rec.get("full_code", False)),
                "only_readme": bool(rec.get("only_readme", False)),
                "only_project": bool(rec.get("only_project", False)),
                "only_checkpoint": bool(rec.get("only_checkpoint", False)),
                "abstract_github_urls": [str(u).strip() for u in rec.get("abstract_github_urls", []) if str(u).strip()],
                "repo_is_verified_by_readme": bool(rec.get("repo_is_verified_by_readme", False)),
                "repo_is_fake_open_source": bool(rec.get("repo_is_fake_open_source", False)),
                "repo_fake_reason": str(rec.get("repo_fake_reason", "") or "").strip(),
            }
        )

    return papers


def generate_app_data_js(app_data: dict[str, Any]) -> str:
    payload = json.dumps(app_data, ensure_ascii=False).replace("</", "<\\/")
    return f"window.__ICLR_APP_DATA__ = {payload};\n"


def main() -> int:
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    first_conference = ""
    if records and isinstance(records[0], dict):
        first_conference = str(records[0].get("conference", "") or "").strip()
    conference_name = str(args.conference_name).strip() or first_conference or input_json.parent.name

    output_dir = (
        Path(args.output_dir).expanduser().resolve() if args.output_dir else (REPO_ROOT / "webapp" / conference_name)
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    papers = to_web_papers(records)
    stats = analyze_papers(papers)
    stats["summary"]["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if args.stats_json:
        persisted_stats = load_json(Path(args.stats_json).expanduser().resolve(), {})
        if isinstance(persisted_stats, dict):
            stats["persisted_stats"] = persisted_stats

    summary = dict(stats["summary"])
    summary["conference_name"] = conference_name
    summary["source_json"] = str(input_json)
    summary["creator_name"] = str(args.creator_name).strip() or "Unknown Creator"
    summary["creator_email"] = str(args.creator_email).strip()
    summary["copyright_license"] = str(args.copyright_license).strip() or "All rights reserved"
    summary["copyright_notice"] = (
        f"Copyright {datetime.now().year} {summary['creator_name']}. Licensed under {summary['copyright_license']}."
    )

    app_data = {
        "summary": summary,
        "domain_stats": stats["domain_stats"],
        "top_keywords": stats["top_keywords"],
        "category_distribution": stats["category_distribution"],
        "coverage": stats["coverage"],
        "papers": papers,
    }

    app_data_json = output_dir / "keyword_app_data.json"
    app_data_js = output_dir / "keyword_app_data.js"
    html_output = output_dir / "keyword_analysis.html"
    stats_output = output_dir / "keyword_stats.json"

    save_json(app_data_json, app_data)
    app_data_js.write_text(generate_app_data_js(app_data), encoding="utf-8")
    html_output.write_text(HTML_TEMPLATE, encoding="utf-8")
    save_json(stats_output, stats)

    print("=" * 72)
    print("build_webapp finished")
    print(f"input : {input_json}")
    print(f"output: {output_dir}")
    print(f"papers: {len(papers)}")
    print(f"domains: {summary['domain_count']}")
    print(f"open source papers: {summary['open_source_papers']}")
    print(f"html: {html_output}")
    print(f"app_data_json: {app_data_json}")
    print(f"app_data_js: {app_data_js}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
