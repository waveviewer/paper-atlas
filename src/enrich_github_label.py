#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GITHUB_API_REPO_URL = "https://api.github.com/repos"

# Bypass system proxy (localhost:7897) — urllib routes through it and hangs on GitHub.
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

CODE_FILE_EXTENSIONS = {
    ".py",
    ".ipynb",
    ".cpp",
    ".cc",
    ".c",
    ".h",
    ".hpp",
    ".cu",
    ".java",
    ".js",
    ".ts",
    ".rs",
    ".go",
    ".m",
    ".mm",
    ".swift",
    ".jl",
    ".r",
    ".sh",
}

CHECKPOINT_EXTENSIONS = {
    ".ckpt",
    ".pt",
    ".pth",
    ".bin",
    ".safetensors",
    ".onnx",
    ".pdparams",
    ".h5",
    ".pb",
}

CODE_DIR_HINTS = {
    "src",
    "code",
    "codes",
    "model",
    "models",
    "trainer",
    "training",
    "scripts",
    "notebooks",
}

PROJECT_FILE_HINTS = {
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "environment.yml",
    "package.json",
    "cargo.toml",
    "makefile",
    "dockerfile",
}

READMELIKE_HINTS = {"readme.md", "readme", "readme.txt", "license", "license.md", ".gitignore"}

PLACEHOLDER_PHRASES = [
    "coming soon",
    "will be released",
    "under construction",
    "placeholder",
    "to be added",
    "work in progress",
    "code release",
    "code will be",
    "releasing soon",
    "stay tuned",
    "in progress",
    "currently working on",
    "not yet available",
    "soon to be",
    "tba",
]


def check_readme_for_placeholder(owner: str, repo: str, token: str | None) -> tuple[bool, str]:
    """Check a repo's README for placeholder/fake-open-source signals.

    Fetches README via GitHub Contents API, decodes base64, scans for
    phrases like "coming soon", "will be released", etc.

    Returns ``(is_placeholder, reason_string)``.
    """
    url = f"{GITHUB_API_REPO_URL}/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/readme"
    req = urllib.request.Request(url, headers=_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return True, "no README"
        return False, ""
    except Exception:
        return False, ""

    content = data.get("content", "")
    if not content:
        return True, "empty README"

    import base64
    try:
        text = base64.b64decode(content).decode("utf-8", errors="ignore").lower()
    except Exception:
        return False, ""

    if len(text) < 100:
        return True, "README too short (possible placeholder)"

    for phrase in PLACEHOLDER_PHRASES:
        if phrase in text:
            return True, f'README mentions "{phrase}"'

    return False, ""


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Label repository candidate quality into four boolean fields.")
    parser.add_argument("--input-json", default="tmp/iclr2026test/04_github_candidates.json")
    parser.add_argument("--output-json", default="tmp/iclr2026test/05_github_labeled.json")
    parser.add_argument("--cache-json", default="tmp/iclr2026test/github_repo_label_cache.json")
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--top-repos", type=int, default=1)
    parser.add_argument("--token", default=None)
    parser.add_argument(
        "--skip-api-fetch",
        action="store_true",
        help="Do not call GitHub API. Useful for offline/legacy runs; labels fall back to heuristic or cache.",
    )
    parser.add_argument(
        "--fallback-label",
        choices=["only_project", "only_readme", "only_checkpoint", "none"],
        default="only_project",
        help="Label to use when --skip-api-fetch is enabled and no cache is available.",
    )
    parser.add_argument(
        "--detect-fake",
        action="store_true",
        help="Fetch README for non-full-code repos to detect placeholder/fake-open-source repos.",
    )
    return parser.parse_args()


def fallback_label(mode: str) -> dict[str, bool]:
    label = {
        "full_code": False,
        "only_readme": False,
        "only_project": False,
        "only_checkpoint": False,
    }
    if mode in label:
        label[mode] = True
    return label


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "conference-paper-enricher/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def parse_owner_repo(repo_url: str) -> tuple[str, str] | None:
    text = repo_url.strip().rstrip("/")
    if not text.startswith("https://github.com/"):
        return None
    parts = text.split("/")
    if len(parts) < 5:
        return None
    owner, repo = parts[3], parts[4]
    if not owner or not repo:
        return None
    return owner, repo


def fetch_repo_root_entries(owner: str, repo: str, token: str | None) -> list[dict[str, Any]]:
    url = f"{GITHUB_API_REPO_URL}/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}/contents"
    req = urllib.request.Request(url, headers=_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
        return payload if isinstance(payload, list) else []
    except urllib.error.HTTPError:
        return []
    except Exception:
        return []


def classify_repo(entries: list[dict[str, Any]]) -> dict[str, bool]:
    file_names: set[str] = set()
    dir_names: set[str] = set()

    has_code_file = False
    has_checkpoint_file = False

    for item in entries:
        name = str(item.get("name", "") or "").strip()
        item_type = str(item.get("type", "") or "").strip().lower()
        if not name:
            continue

        lowered = name.lower()
        if item_type == "dir":
            dir_names.add(lowered)
        else:
            file_names.add(lowered)
            suffix = Path(lowered).suffix
            if suffix in CODE_FILE_EXTENSIONS:
                has_code_file = True
            if suffix in CHECKPOINT_EXTENSIONS:
                has_checkpoint_file = True

    has_code_dir = any(d in CODE_DIR_HINTS for d in dir_names)
    has_code = has_code_file or has_code_dir
    has_checkpoint = has_checkpoint_file
    has_project = bool(dir_names) or any(f in PROJECT_FILE_HINTS for f in file_names)

    only_readme = bool(file_names) and not dir_names and all(name in READMELIKE_HINTS for name in file_names)

    result = {
        "full_code": False,
        "only_readme": False,
        "only_project": False,
        "only_checkpoint": False,
        "is_fake_open_source": False,
        "fake_reason": "",
    }

    if has_code:
        result["full_code"] = True
        return result

    if has_checkpoint:
        result["only_checkpoint"] = True
        result["is_fake_open_source"] = True
        result["fake_reason"] = "checkpoint-only repository (no source code)"
        return result

    if only_readme:
        result["only_readme"] = True
        # Flagged as potentially fake; README content check in main() refines this
        result["is_fake_open_source"] = True
        result["fake_reason"] = "readme-only repository (no code files)"
        return result

    if has_project:
        result["only_project"] = True
        # Project files but no code — weak signal, not automatically fake
        # README check may override this
        return result

    # Fallback: non-empty but weak evidence still treated as project skeleton.
    if file_names or dir_names:
        result["only_project"] = True

    return result


def main() -> int:
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    output_json = Path(args.output_json).expanduser().resolve()
    cache_json = Path(args.cache_json).expanduser().resolve()

    token = args.token or os.environ.get("GITHUB_TOKEN") or None

    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    repo_cache = load_json(cache_json, {})
    if not isinstance(repo_cache, dict):
        repo_cache = {}

    inspected = 0

    for rec in records:
        if not isinstance(rec, dict):
            continue

        repo_candidates = rec.get("github_repo_candidates", [])
        if not isinstance(repo_candidates, list):
            repo_candidates = []
        repo_candidates = [str(u).strip() for u in repo_candidates if str(u).strip()]

        # Reset label fields every run so output is deterministic.
        rec["full_code"] = False
        rec["only_readme"] = False
        rec["only_project"] = False
        rec["only_checkpoint"] = False
        rec["repo_is_fake_open_source"] = False
        rec["repo_fake_reason"] = ""

        if not repo_candidates:
            continue

        merged = {
            "full_code": False,
            "only_readme": False,
            "only_project": False,
            "only_checkpoint": False,
            "is_fake_open_source": False,
            "fake_reason": "",
        }

        for repo_url in repo_candidates[: max(1, int(args.top_repos))]:
            if repo_url in repo_cache:
                label = repo_cache[repo_url]
            else:
                if args.skip_api_fetch:
                    label = fallback_label(str(args.fallback_label))
                else:
                    parsed = parse_owner_repo(repo_url)
                    if parsed is None:
                        label = merged
                    else:
                        owner, repo = parsed
                        entries = fetch_repo_root_entries(owner, repo, token)
                        label = classify_repo(entries)
                        inspected += 1
                        time.sleep(max(0.0, float(args.interval)))
                        # Checkpoint cache every 50 inspects
                        if inspected % 50 == 0:
                            save_json(cache_json, repo_cache)
                repo_cache[repo_url] = label

            # Priority: full_code > only_checkpoint > only_project > only_readme
            if label.get("full_code"):
                merged = {
                    "full_code": True,
                    "only_readme": False,
                    "only_project": False,
                    "only_checkpoint": False,
                }
                break
            if label.get("only_checkpoint") and not merged["full_code"]:
                merged = {
                    "full_code": False,
                    "only_readme": False,
                    "only_project": False,
                    "only_checkpoint": True,
                }
            elif label.get("only_project") and not merged["only_checkpoint"] and not merged["full_code"]:
                merged = {
                    "full_code": False,
                    "only_readme": False,
                    "only_project": True,
                    "only_checkpoint": False,
                }
            elif label.get("only_readme") and not any(merged.values()):
                merged = {
                    "full_code": False,
                    "only_readme": True,
                    "only_project": False,
                    "only_checkpoint": False,
                }

        rec.update(merged)

        # ---- Optional placeholder README check ----
        if args.detect_fake and not merged["full_code"] and repo_candidates:
            top_url = repo_candidates[0]
            parsed = parse_owner_repo(top_url)
            if parsed:
                owner, repo_name = parsed
                is_placeholder, reason = check_readme_for_placeholder(owner, repo_name, token)
                if is_placeholder:
                    rec["repo_is_fake_open_source"] = True
                    rec["repo_fake_reason"] = reason or "placeholder"
                elif merged.get("is_fake_open_source"):
                    # Structural signal (readme-only etc.) but README didn't confirm placeholder
                    rec["repo_is_fake_open_source"] = merged["is_fake_open_source"]
                    rec["repo_fake_reason"] = merged.get("fake_reason", "")
                time.sleep(max(0.2, float(args.interval) * 0.5))
            elif merged.get("is_fake_open_source"):
                rec["repo_is_fake_open_source"] = merged["is_fake_open_source"]
                rec["repo_fake_reason"] = merged.get("fake_reason", "")

    save_json(output_json, records)
    save_json(cache_json, repo_cache)

    print("=" * 72)
    print("enrich_github_label finished")
    print(f"input  : {input_json}")
    print(f"output : {output_json}")
    print(f"cache  : {cache_json}")
    print(f"records: {len(records)}")
    print(f"inspected repos this run: {inspected}")
    print(f"full_code: {sum(1 for r in records if isinstance(r, dict) and r.get('full_code'))}")
    print(f"only_readme: {sum(1 for r in records if isinstance(r, dict) and r.get('only_readme'))}")
    print(f"only_project: {sum(1 for r in records if isinstance(r, dict) and r.get('only_project'))}")
    print(f"only_checkpoint: {sum(1 for r in records if isinstance(r, dict) and r.get('only_checkpoint'))}")
    if args.detect_fake:
        print(f"repo_is_fake_open_source: {sum(1 for r in records if isinstance(r, dict) and r.get('repo_is_fake_open_source'))}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
