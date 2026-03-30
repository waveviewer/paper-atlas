#!/usr/bin/env python3

import argparse
from datetime import datetime
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

try:
    from deep_translator import GoogleTranslator
except Exception:  # pragma: no cover
    GoogleTranslator = None


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from apiconfig.translate_agent import (  # type: ignore
        TranslateAgent,
        TranslateConfig,
        load_api_config,
    )
except Exception:  # pragma: no cover
    TranslateAgent = None
    TranslateConfig = None
    load_api_config = None


DEFAULT_BASE_URL = "https://models.sjtu.edu.cn/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek-chat"


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate abstract_en to abstract_zh with cache and rate limit.")
    parser.add_argument("--input-json", default="tmp/iclr2026test/01_basic.json")
    parser.add_argument("--output-json", default="tmp/iclr2026test/03_translated.json")
    parser.add_argument("--cache-json", default="tmp/iclr2026test/translate_cache.json")
    parser.add_argument("--interval", type=float, default=0.4, help="Seconds to sleep between translation calls")
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--max-new", type=int, default=1200)
    parser.add_argument(
        "--request-timeout", type=float, default=20.0, help="Seconds before a single translation call times out"
    )
    parser.add_argument("--translator-backend", choices=["agent", "google"], default="agent")
    parser.add_argument("--agent-config-md", default="apiconfig/sjtu_model_api.md")
    parser.add_argument("--agent-base-url", default="")
    parser.add_argument("--agent-model", default="")
    parser.add_argument("--agent-max-retries", type=int, default=2)
    parser.add_argument("--agent-retry-sleep", type=float, default=2.0)
    parser.add_argument("--verbose", action="store_true", help="Print per-batch and per-item progress logs")
    parser.add_argument("--source-field", default="abstract_en")
    parser.add_argument("--target-field", default="abstract_zh")
    return parser.parse_args()


def log(message: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {message}", flush=True)


def _run_with_timeout(fn: Any, timeout: float) -> Any:
    payload: dict[str, Any] = {"done": False, "result": None, "error": None}

    def runner() -> None:
        try:
            payload["result"] = fn()
        except Exception as exc:
            payload["error"] = exc
        finally:
            payload["done"] = True

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    t.join(timeout=max(0.0, float(timeout)))
    if not payload["done"]:
        raise TimeoutError(f"operation timed out after {timeout:.1f}s")
    if payload["error"] is not None:
        raise payload["error"]
    return payload["result"]


def _translate_batch(
    texts: list[str],
    translator: Any,
    interval: float,
    request_timeout: float,
    verbose: bool,
) -> list[str]:
    if not texts:
        return []

    try:
        if verbose:
            log(f"Attempting batch translation for {len(texts)} items")
        translated = _run_with_timeout(lambda: translator.translate_batch(texts), timeout=request_timeout)
        if isinstance(translated, list) and len(translated) == len(texts):
            time.sleep(interval)
            if verbose:
                log(f"Batch translation succeeded for {len(texts)} items")
            return [str(item or "") for item in translated]
        if verbose:
            log("Batch translation returned unexpected result shape; falling back to item mode")
    except TimeoutError:
        log(f"WARN: batch translation timed out after {request_timeout:.1f}s; " "falling back to item mode")
    except Exception as exc:
        log(f"WARN: batch translation failed ({type(exc).__name__}: {exc}); falling back to item mode")

    outputs: list[str] = []
    for index, text in enumerate(texts, start=1):
        if verbose:
            log(f"Item {index}/{len(texts)} translating...")
        try:
            result = _run_with_timeout(lambda t=text: translator.translate(t), timeout=request_timeout)
            outputs.append(str(result or ""))
            if verbose:
                log(f"Item {index}/{len(texts)} done")
        except TimeoutError:
            outputs.append("")
            log(f"WARN: item {index}/{len(texts)} timed out after {request_timeout:.1f}s")
        except Exception as exc:
            outputs.append("")
            log(f"WARN: item {index}/{len(texts)} failed ({type(exc).__name__}: {exc})")
        time.sleep(interval)
    return outputs


class _AgentTranslatorAdapter:
    def __init__(self, agent: Any) -> None:
        self.agent = agent

    def translate(self, text: str) -> str:
        return str(self.agent.translate(text, source_lang="English", target_lang="Chinese") or "")

    def translate_batch(self, texts: list[str]) -> list[str]:
        return self.agent.translate_batch(
            texts,
            source_lang="English",
            target_lang="Chinese",
            interval=0.0,
        )


def build_translator(args: argparse.Namespace) -> tuple[Any, str]:
    backend = str(args.translator_backend or "").strip().lower()

    if backend == "google":
        if GoogleTranslator is None:
            return None, "google (unavailable: deep_translator not installed)"
        return GoogleTranslator(source="auto", target="zh-CN"), "google"

    if TranslateAgent is None or TranslateConfig is None or load_api_config is None:
        return None, "agent (unavailable: failed to import apiconfig.translate_agent)"

    config_md = Path(args.agent_config_md).expanduser().resolve()
    parsed = load_api_config(config_md) if load_api_config is not None else {}
    base_url = (
        str(args.agent_base_url or "").strip()
        or str(os.environ.get("SJTU_LLM_BASE_URL", "") or "").strip()
        or str(parsed.get("base_url", "") or "").strip()
        or DEFAULT_BASE_URL
    )
    api_key = str(os.environ.get("SJTU_LLM_API_KEY", "") or "").strip()
    model = (
        str(args.agent_model or "").strip()
        or str(os.environ.get("SJTU_LLM_MODEL", "") or "").strip()
        or str(parsed.get("model", "") or "").strip()
        or DEFAULT_MODEL
    )

    if not api_key:
        raise ValueError("missing api_key: set SJTU_LLM_API_KEY environment variable")

    cfg = TranslateConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=max(1.0, float(args.request_timeout)),
        max_retries=max(0, int(args.agent_max_retries)),
        retry_sleep=max(0.0, float(args.agent_retry_sleep)),
    )
    return _AgentTranslatorAdapter(TranslateAgent(cfg, verbose=bool(args.verbose))), f"agent(model={model})"


def main() -> int:
    args = parse_args()
    input_json = Path(args.input_json).expanduser().resolve()
    output_json = Path(args.output_json).expanduser().resolve()
    cache_json = Path(args.cache_json).expanduser().resolve()

    records = load_json(input_json, [])
    if not isinstance(records, list):
        print(f"ERROR: input must be a JSON list: {input_json}")
        return 1

    cache = load_json(cache_json, {})
    if not isinstance(cache, dict):
        cache = {}

    try:
        translator, translator_desc = build_translator(args)
    except ValueError as exc:
        log(f"ERROR: {exc}")
        return 1

    log(f"translator backend: {translator_desc}")
    if translator is None:
        log("WARN: translator unavailable, keeping existing abstract_zh values only")

    pending: list[tuple[int, str]] = []
    loaded_from_cache = 0
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            continue
        source_text = str(rec.get(args.source_field, "") or "").strip()
        target_text = str(rec.get(args.target_field, "") or "").strip()
        if target_text or not source_text:
            continue
        cached = str(cache.get(source_text, "") or "").strip()
        if cached:
            rec[args.target_field] = cached
            loaded_from_cache += 1
            continue
        pending.append((idx, source_text))

    log("=" * 72)
    log("enrich_translate started")
    log(f"input  : {input_json}")
    log(f"output : {output_json}")
    log(f"cache  : {cache_json}")
    log(f"records total: {len(records)}")
    log(f"pending new translations: {len(pending)}")
    log(f"loaded from cache: {loaded_from_cache}")
    log(
        "timeout semantics: --request-timeout applies to each translation call; "
        "total runtime can be longer due to multiple items, retries/fallback, and --interval sleep"
    )

    translated_now = 0
    if translator is not None:
        limit = min(len(pending), max(0, int(args.max_new)))
        batch_size = max(1, int(args.batch_size))
        if limit < len(pending):
            log(f"max-new active: will translate {limit}/{len(pending)} pending records this run")
        if limit == 0:
            log("No new records need translation in this run")
        for start in range(0, limit, batch_size):
            batch_end = min(start + batch_size, limit)
            batch = pending[start:batch_end]
            log(f"Processing batch {start // batch_size + 1}: " f"records {start + 1}-{batch_end} / {limit}")
            translated = _translate_batch(
                [text for _, text in batch],
                translator,
                float(args.interval),
                float(args.request_timeout),
                bool(args.verbose),
            )
            for (idx, source_text), target_text in zip(batch, translated):
                target_text = str(target_text or "").strip()
                if not target_text:
                    if args.verbose:
                        log(f"Record index {idx} translation empty; left unchanged")
                    continue
                records[idx][args.target_field] = target_text
                cache[source_text] = target_text
                translated_now += 1
            save_json(cache_json, cache)
            log(f"Batch done. translated_now={translated_now}")

    # Ensure target field exists for all records
    for rec in records:
        if isinstance(rec, dict):
            rec[args.target_field] = str(rec.get(args.target_field, "") or "")

    save_json(output_json, records)
    save_json(cache_json, cache)

    total = len(records)
    with_source = sum(1 for r in records if isinstance(r, dict) and str(r.get(args.source_field, "") or "").strip())
    with_target = sum(1 for r in records if isinstance(r, dict) and str(r.get(args.target_field, "") or "").strip())

    log("enrich_translate finished")
    log(f"records: {total}")
    log(f"with {args.source_field}: {with_source}")
    log(f"with {args.target_field}: {with_target}")
    log(f"new translated this run: {translated_now}")
    log("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
