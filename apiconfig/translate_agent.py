#!/usr/bin/env python3
"""Translate text with the SJTU campus LLM API.

This module provides a small translation-oriented wrapper around the SJTU
chat completions endpoint. It supports one-off translation requests and
incremental JSON batch processing.
"""

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from json import JSONDecodeError
from pathlib import Path

try:
    import requests
    from requests import RequestException
except Exception:  # pragma: no cover
    requests = None
    RequestException = Exception


DEFAULT_BASE_URL = "https://models.sjtu.edu.cn/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_CONFIG_MD = Path(__file__).resolve().parent / "sjtu_model_api.md"
FATAL_STATUS_CODES = {400, 401, 403, 404}
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def load_api_config(config_path: Path | str | None = None) -> dict[str, str]:
    """Parse optional markdown API config into a dict.

    Looks for simple ``key: value`` or ``key = value`` lines (and markdown
    table rows / bullet lines) carrying ``base_url``, ``api_key`` or ``model``.
    Returns an empty dict when the file is absent or unreadable, so callers can
    safely fall back to CLI args and environment variables.
    """
    path = Path(config_path).expanduser() if config_path else DEFAULT_CONFIG_MD
    try:
        if not path.exists():
            return {}
        text = path.read_text(encoding="utf-8")
    except Exception:
        return {}

    config: dict[str, str] = {}
    key_aliases = {
        "base_url": "base_url",
        "base url": "base_url",
        "api_base_url": "base_url",
        "url": "base_url",
        "endpoint": "base_url",
        "api_key": "api_key",
        "api key": "api_key",
        "key": "api_key",
        "token": "api_key",
        "model": "model",
        "model_name": "model",
    }

    import re as _re

    for raw_line in text.splitlines():
        line = raw_line.strip().strip("|").strip("-").strip("*").strip()
        if not line:
            continue
        match = _re.match(r"`?([A-Za-z_ ]+?)`?\s*[:=|]\s*`?([^`|]+?)`?\s*$", line)
        if not match:
            continue
        raw_key = match.group(1).strip().lower()
        value = match.group(2).strip()
        canonical = key_aliases.get(raw_key)
        if canonical and value and canonical not in config:
            config[canonical] = value

    return config


def _ts() -> str:
    """Return the current local timestamp for log messages."""
    return time.strftime("%H:%M:%S")


def log(message: str, *, verbose: bool = True) -> None:
    """Print a timestamped log line when verbose output is enabled."""
    if verbose:
        print(f"[{_ts()}] {message}", flush=True)


def _is_retryable_status(status_code: int) -> bool:
    """Return whether an HTTP status code should be retried."""
    return status_code in RETRYABLE_STATUS_CODES


def _is_fatal_status(status_code: int) -> bool:
    """Return whether an HTTP status code should fail fast."""
    return status_code in FATAL_STATUS_CODES


def _build_status_error(status_code: int, body: str) -> RuntimeError:
    """Build a descriptive error for a non-200 API response."""
    body_preview = body[:500].strip()
    message = f"HTTP {status_code}: {body_preview}"

    if _is_fatal_status(status_code):
        message = (
            f"fatal API error {message}. Check API key, request payload, model id, "
            "and campus-network access."
        )
    elif _is_retryable_status(status_code):
        message = f"retryable API error {message}"
    else:
        message = f"fatal API error unexpected status {message}"

    return RuntimeError(message)


def _write_records(records: list[dict[str, object]], output_path: Path) -> None:
    """Write batch records to disk using stable UTF-8 JSON formatting."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


@dataclass
class TranslateConfig:
    """Runtime configuration for the translation client."""

    base_url: str
    api_key: str
    model: str
    timeout: float = 30.0
    max_retries: int = 2
    retry_sleep: float = 2.0


class TranslateAgent:
    """Thin client for the SJTU chat completions translation workflow."""

    def __init__(self, cfg: TranslateConfig, *, verbose: bool = False) -> None:
        """Initialize the client session.

        Args:
            cfg: Runtime API configuration.
            verbose: Whether to emit progress logs.
        """
        if requests is None:
            raise RuntimeError("requests is required; install with: pip install requests")
        self.cfg = cfg
        self.verbose = verbose
        self.session = requests.Session()

    def _headers(self) -> dict[str, str]:
        """Return the HTTP headers required by the SJTU API."""
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.cfg.api_key}",
        }

    def _build_messages(self, text: str, source_lang: str, target_lang: str) -> list[dict[str, str]]:
        """Build a valid chat-completions message list for translation."""
        system_prompt = (
            "You are a precise academic translator. Translate faithfully and naturally. "
            "Keep equations, symbols, names, and citation markers unchanged. "
            "Output only the translated text without extra commentary."
        )
        user_prompt = (
            f"Translate from {source_lang} to {target_lang}.\\n"
            "If input is already in target language, return it as-is.\\n"
            "Text:\\n"
            f"{text}"
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def _call_chat(self, messages: list[dict[str, str]]) -> str:
        """Send a translation request with fatal and retryable error handling."""
        payload = {
            "model": self.cfg.model,
            "messages": messages,
            "stream": False,
            "temperature": 0.0,
        }

        last_error = ""
        for attempt in range(self.cfg.max_retries + 1):
            try:
                if self.verbose:
                    log(
                        f"API request attempt {attempt + 1}/{self.cfg.max_retries + 1} " f"to {self.cfg.base_url}",
                        verbose=True,
                    )
                resp = self.session.post(
                    self.cfg.base_url,
                    headers=self._headers(),
                    json=payload,
                    timeout=self.cfg.timeout,
                )
                if resp.status_code != 200:
                    raise _build_status_error(resp.status_code, resp.text)

                try:
                    data = resp.json()
                except JSONDecodeError as exc:
                    raise RuntimeError(f"invalid JSON response: {resp.text[:500]}") from exc

                message = data.get("choices", [{}])[0].get("message", {})
                if self.cfg.model == "deepseek-reasoner":
                    reasoning_content = str(message.get("reasoning_content", "") or "").strip()
                    if reasoning_content and self.verbose:
                        log(
                            f"reasoning_content: {reasoning_content[:200]}",
                            verbose=True,
                        )

                content = message.get("content", "")
                content = str(content or "").strip()
                if not content:
                    raise RuntimeError("empty content from model response")
                return content
            except RequestException as exc:
                last_error = str(exc)
                if attempt < self.cfg.max_retries:
                    if self.verbose:
                        log(
                            f"WARN: network request failed ({type(exc).__name__}: {exc}), "
                            f"sleep {self.cfg.retry_sleep:.1f}s before retry",
                            verbose=True,
                        )
                    time.sleep(self.cfg.retry_sleep)
                    continue
                raise RuntimeError(f"translation request failed after retries: {last_error}") from exc
            except RuntimeError as exc:
                last_error = str(exc)
                if attempt < self.cfg.max_retries and not last_error.startswith("fatal API error"):
                    if self.verbose:
                        log(
                            f"WARN: request failed ({type(exc).__name__}: {exc}), "
                            f"sleep {self.cfg.retry_sleep:.1f}s before retry",
                            verbose=True,
                        )
                    time.sleep(self.cfg.retry_sleep)
                    continue
                raise RuntimeError(f"translation request failed: {last_error}") from exc

        raise RuntimeError(f"translation request failed: {last_error}")

    def translate(self, text: str, *, source_lang: str = "English", target_lang: str = "Chinese") -> str:
        """Translate a single text string.

        Args:
            text: Source text to translate.
            source_lang: Human-readable source language name.
            target_lang: Human-readable target language name.

        Returns:
            The translated text, or an empty string for blank input.
        """
        clean = str(text or "").strip()
        if not clean:
            return ""
        messages = self._build_messages(clean, source_lang=source_lang, target_lang=target_lang)
        return self._call_chat(messages)

    def translate_batch(
        self,
        texts: list[str],
        *,
        source_lang: str = "English",
        target_lang: str = "Chinese",
        interval: float = 0.0,
    ) -> list[str]:
        """Translate a list of texts sequentially.

        Args:
            texts: Source texts to translate.
            source_lang: Human-readable source language name.
            target_lang: Human-readable target language name.
            interval: Delay between requests in seconds.

        Returns:
            A list containing translated strings in input order.
        """
        outputs: list[str] = []
        total = len(texts)
        for i, text in enumerate(texts, start=1):
            clean = str(text or "").strip()
            if not clean:
                outputs.append("")
                continue

            if self.verbose:
                log(f"translate item {i}/{total}", verbose=True)
            try:
                outputs.append(self.translate(clean, source_lang=source_lang, target_lang=target_lang))
            except Exception as exc:
                outputs.append("")
                log(
                    f"WARN: item {i}/{total} failed: {type(exc).__name__}: {exc}",
                    verbose=self.verbose,
                )

            if interval > 0:
                time.sleep(interval)

        return outputs


def resolve_runtime_config(args: argparse.Namespace) -> TranslateConfig:
    """Resolve runtime config from CLI arguments, environment, and optional markdown."""
    base_url = (
        args.base_url
        or os.environ.get("SJTU_MODEL_API_BASE_URL", "")
        or DEFAULT_BASE_URL
    )
    api_key = args.api_key or os.environ.get("SJTU_LLM_API_KEY", "")
    model = args.model or os.environ.get("SJTU_MODEL_NAME", "") or DEFAULT_MODEL

    if not base_url:
        raise ValueError("missing base_url: set --base-url or SJTU_MODEL_API_BASE_URL")
    if not api_key:
        raise ValueError("missing api_key: set SJTU_LLM_API_KEY or pass --api-key")
    if not model:
        raise ValueError("missing model: set --model or SJTU_MODEL_NAME")

    return TranslateConfig(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout=max(1.0, float(args.timeout)),
        max_retries=max(0, int(args.max_retries)),
        retry_sleep=max(0.0, float(args.retry_sleep)),
    )


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments for translation and batch modes."""
    parser = argparse.ArgumentParser(
        description="LLM-based translation agent service using API config under apiconfig."
    )
    parser.add_argument("--base-url", default="", help="Override API base URL")
    parser.add_argument("--api-key", default="", help="Override API key from the environment")
    parser.add_argument("--model", default="", help="Override model id")
    parser.add_argument("--timeout", type=float, default=30.0, help="HTTP request timeout in seconds")
    parser.add_argument("--max-retries", type=int, default=2, help="Retries for API call failures")
    parser.add_argument("--retry-sleep", type=float, default=2.0, help="Seconds to sleep between retries")

    parser.add_argument("--text", default="", help="Translate one text and print result")
    parser.add_argument("--input-json", default="", help="Translate a JSON list of records")
    parser.add_argument("--output-json", default="", help="Output path for JSON mode")
    parser.add_argument("--source-field", default="abstract_en")
    parser.add_argument("--target-field", default="abstract_zh")
    parser.add_argument("--max-items", type=int, default=0, help="0 means no limit")
    parser.add_argument("--interval", type=float, default=0.2, help="Sleep between item translations")
    parser.add_argument("--source-lang", default="English")
    parser.add_argument("--target-lang", default="Chinese")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def run_json_mode(agent: TranslateAgent, args: argparse.Namespace) -> int:
    """Translate pending JSON records and persist progress incrementally.

    Args:
        agent: Configured translation client.
        args: Parsed CLI arguments.

    Returns:
        Process exit code.
    """
    in_path = Path(args.input_json).expanduser().resolve()
    out_path = Path(args.output_json).expanduser().resolve() if args.output_json else in_path

    if not in_path.exists():
        print(f"ERROR: input file not found: {in_path}")
        return 1

    try:
        records = json.loads(in_path.read_text(encoding="utf-8"))
    except JSONDecodeError as exc:
        print(f"ERROR: failed to parse JSON: {exc}")
        return 1

    if not isinstance(records, list):
        print("ERROR: input-json must be a JSON list")
        return 1

    pending_indices: list[int] = []
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            continue
        source_text = str(rec.get(args.source_field, "") or "").strip()
        target_text = str(rec.get(args.target_field, "") or "").strip()
        if source_text and not target_text:
            pending_indices.append(i)

    if args.max_items > 0:
        pending_indices = pending_indices[: args.max_items]

    log(f"json mode: records={len(records)}, pending={len(pending_indices)}", verbose=args.verbose)
    done = 0
    for idx in pending_indices:
        source_text = str(records[idx].get(args.source_field, "") or "")
        try:
            zh = agent.translate(source_text, source_lang=args.source_lang, target_lang=args.target_lang)
            records[idx][args.target_field] = zh
            done += 1
            _write_records(records, out_path)
            log(
                f"saved progress after record index {idx}: translated={done}/{len(pending_indices)}",
                verbose=args.verbose,
            )
        except Exception as exc:
            log(
                f"WARN: record index {idx} failed: {type(exc).__name__}: {exc}",
                verbose=args.verbose,
            )
        if args.interval > 0:
            time.sleep(args.interval)

    _write_records(records, out_path)
    log(f"json mode finished: translated={done}, output={out_path}", verbose=args.verbose)
    return 0


def main() -> int:
    """Run the CLI entry point."""
    args = parse_args()
    try:
        cfg = resolve_runtime_config(args)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1

    if args.verbose:
        masked_key = f"***{cfg.api_key[-4:]}" if len(cfg.api_key) >= 4 else "***"
        log(f"config base_url={cfg.base_url}", verbose=True)
        log(f"config model={cfg.model}", verbose=True)
        log(f"config api_key={masked_key}", verbose=True)

    agent = TranslateAgent(cfg, verbose=args.verbose)

    if args.input_json:
        return run_json_mode(agent, args)

    text = str(args.text or "").strip()
    if not text:
        text = sys.stdin.read().strip()
    if not text:
        print("ERROR: provide --text or --input-json or pipe text from stdin")
        return 1

    try:
        output = agent.translate(text, source_lang=args.source_lang, target_lang=args.target_lang)
    except Exception as exc:
        print(f"ERROR: translation failed: {type(exc).__name__}: {exc}")
        return 1

    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
