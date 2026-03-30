"""Unit tests for the SJTU translation agent module.

These tests mock HTTP responses and use temporary files so they can run
without real API access.
"""

import argparse
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from apiconfig import translate_agent


class FakeResponse:
    """Minimal fake HTTP response for agent tests."""

    def __init__(
        self,
        status_code: int,
        *,
        payload: dict[str, object] | None = None,
        text: str = "",
    ) -> None:
        """Initialize the fake response.

        Args:
            status_code: HTTP status code to expose.
            payload: JSON payload returned by json().
            text: Raw response text.
        """
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self) -> dict[str, object]:
        """Return the configured JSON payload."""
        return self._payload


class TranslateAgentTests(unittest.TestCase):
    """Tests for translate_agent behavior."""

    def _build_agent(self) -> translate_agent.TranslateAgent:
        """Create an agent with a mocked requests session."""
        fake_requests = types.SimpleNamespace(Session=lambda: mock.Mock())
        with mock.patch.object(translate_agent, "requests", fake_requests):
            return translate_agent.TranslateAgent(
                translate_agent.TranslateConfig(
                    base_url=translate_agent.DEFAULT_BASE_URL,
                    api_key="test-api-key",
                    model=translate_agent.DEFAULT_MODEL,
                    timeout=5.0,
                    max_retries=2,
                    retry_sleep=0.0,
                )
            )

    def test_load_api_config_parses_markdown_fields(self) -> None:
        """Markdown config parsing should detect base URL and model."""
        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "sjtu_model_api.md"
            config_path.write_text(
                "Base URL: https://models.sjtu.edu.cn/api/v1/chat/completions\n"
                "调用 ID: `deepseek-chat`\n",
                encoding="utf-8",
            )

            parsed = translate_agent.load_api_config(config_path)

        print("\n  [input]  markdown content: 'Base URL: ... / 调用 ID: `deepseek-chat`'")
        print(f"  [result] base_url = {parsed['base_url']}")
        print(f"  [result] model    = {parsed['model']}")
        self.assertEqual(parsed["base_url"], translate_agent.DEFAULT_BASE_URL)
        self.assertEqual(parsed["model"], "deepseek-chat")

    def test_resolve_runtime_config_uses_environment_defaults(self) -> None:
        """Runtime config should use env API key and built-in defaults."""
        args = argparse.Namespace(
            config_md=str(Path("missing.md")),
            base_url="",
            api_key="",
            model="",
            timeout=15.0,
            max_retries=1,
            retry_sleep=0.5,
        )

        with mock.patch.dict(os.environ, {"SJTU_LLM_API_KEY": "env-key"}, clear=False):
            config = translate_agent.resolve_runtime_config(args)

        print("\n  [input]  env SJTU_LLM_API_KEY=env-key, all CLI args empty, config file missing")
        print(f"  [result] base_url  = {config.base_url}")
        print(f"  [result] api_key   = ***{config.api_key[-4:]}")
        print(f"  [result] model     = {config.model}")
        self.assertEqual(config.base_url, translate_agent.DEFAULT_BASE_URL)
        self.assertEqual(config.api_key, "env-key")
        self.assertEqual(config.model, "deepseek-chat")

    def test_call_chat_fails_fast_on_fatal_status(self) -> None:
        """Fatal status codes should not be retried."""
        agent = self._build_agent()
        agent.session = mock.Mock()
        agent.session.post.side_effect = [FakeResponse(401, text="unauthorized")]

        with self.assertRaises(RuntimeError) as exc_context:
            agent.translate("hello")

        retry_count = agent.session.post.call_count
        error_msg = str(exc_context.exception)
        print("\n  [input]  HTTP 401 response")
        print(f"  [result] API calls made = {retry_count} (expected: 1, no retry)")
        print(f"  [result] error raised   = {error_msg[:80]}")
        self.assertIn("fatal API error", error_msg)
        self.assertEqual(retry_count, 1)

    def test_call_chat_retries_retryable_status_then_succeeds(self) -> None:
        """Retryable status codes should be retried until success."""
        agent = self._build_agent()
        agent.session = mock.Mock()
        agent.session.post.side_effect = [
            FakeResponse(429, text="too many requests"),
            FakeResponse(
                200,
                payload={
                    "choices": [
                        {
                            "message": {
                                "content": "模拟翻译结果",
                            }
                        }
                    ]
                },
            ),
        ]

        with mock.patch.object(translate_agent.time, "sleep", return_value=None):
            output = agent.translate("hello")

        retry_count = agent.session.post.call_count
        print("\n  [input]  HTTP 429 then HTTP 200")
        print(f"  [result] API calls made     = {retry_count} (attempt 1 failed, attempt 2 succeeded)")
        print(f"  [result] translated output  = {output}")
        self.assertEqual(output, "模拟翻译结果")
        self.assertEqual(retry_count, 2)

    def test_run_json_mode_persists_progress_incrementally(self) -> None:
        """JSON mode should save output after each successful item."""
        agent = self._build_agent()
        translated_inputs: list[str] = []
        records = [
            {"abstract_en": "paper one", "abstract_zh": ""},
            {"abstract_en": "paper two", "abstract_zh": ""},
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "input.json"
            output_path = Path(temp_dir) / "output.json"
            input_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            args = argparse.Namespace(
                input_json=str(input_path),
                output_json=str(output_path),
                source_field="abstract_en",
                target_field="abstract_zh",
                max_items=0,
                interval=0.0,
                source_lang="English",
                target_lang="Chinese",
                verbose=False,
            )

            original_write_records = translate_agent._write_records
            write_call_count = 0

            def fake_translate(text: str, *, source_lang: str, target_lang: str) -> str:
                del source_lang, target_lang
                translated_inputs.append(text)
                return f"ZH:{text}"

            def counting_write_records(
                updated_records: list[dict[str, object]],
                target_path: Path,
            ) -> None:
                nonlocal write_call_count
                write_call_count += 1
                original_write_records(updated_records, target_path)

            with mock.patch.object(agent, "translate", side_effect=fake_translate):
                with mock.patch.object(translate_agent, "_write_records", side_effect=counting_write_records):
                    exit_code = translate_agent.run_json_mode(agent, args)

            saved_records = json.loads(output_path.read_text(encoding="utf-8"))

        print(f"\n  [input]   2 records: {[r['abstract_en'] for r in records]}")
        print(f"  [result] translated inputs  = {translated_inputs}")
        print(f"  [result] abstract_zh[0]     = {saved_records[0]['abstract_zh']}")
        print(f"  [result] abstract_zh[1]     = {saved_records[1]['abstract_zh']}")
        print(f"  [result] _write_records calls = {write_call_count} (2 incremental + 1 final)")
        self.assertEqual(exit_code, 0)
        self.assertEqual(translated_inputs, ["paper one", "paper two"])
        self.assertEqual(saved_records[0]["abstract_zh"], "ZH:paper one")
        self.assertEqual(saved_records[1]["abstract_zh"], "ZH:paper two")
        self.assertEqual(write_call_count, 3)

    def test_resolve_runtime_config_raises_on_missing_api_key(self) -> None:
        """Should raise a clear ValueError when SJTU_LLM_API_KEY is absent."""
        args = argparse.Namespace(
            config_md=str(Path("missing.md")),
            base_url="",
            api_key="",
            model="",
            timeout=15.0,
            max_retries=1,
            retry_sleep=0.5,
        )

        # Remove the key from env entirely for this test.
        cleaned_env = {k: v for k, v in os.environ.items() if k != "SJTU_LLM_API_KEY"}
        with mock.patch.dict(os.environ, cleaned_env, clear=True):
            with self.assertRaises(ValueError) as exc_context:
                translate_agent.resolve_runtime_config(args)

        error_msg = str(exc_context.exception)
        print("\n  [input]  SJTU_LLM_API_KEY unset, --api-key empty")
        print(f"  [result] error raised = {error_msg}")
        self.assertIn("SJTU_LLM_API_KEY", error_msg)


@unittest.skipUnless(
    os.getenv("SJTU_LLM_API_KEY"),
    "SJTU_LLM_API_KEY not set — skipping live API tests",
)
class LiveApiTests(unittest.TestCase):
    """Integration tests that call the real SJTU API.

    These tests are skipped automatically when SJTU_LLM_API_KEY is not set.
    Run them on campus network with the env var configured in ~/.zshrc.
    """

    FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_abstracts.json"

    def _build_live_agent(self) -> translate_agent.TranslateAgent:
        """Build a real TranslateAgent using the environment API key."""
        cfg = translate_agent.TranslateConfig(
            base_url=translate_agent.DEFAULT_BASE_URL,
            api_key=os.environ["SJTU_LLM_API_KEY"],
            model=translate_agent.DEFAULT_MODEL,
            timeout=30.0,
            max_retries=2,
            retry_sleep=3.0,
        )
        return translate_agent.TranslateAgent(cfg, verbose=True)

    def _load_fixture(self) -> list[dict[str, str]]:
        """Load the sample abstracts fixture and reset any prior zh translations."""
        records = json.loads(self.FIXTURE_PATH.read_text(encoding="utf-8"))
        for rec in records:
            rec["abstract_zh"] = ""
        return records

    def test_translate_single_abstract(self) -> None:
        """Translate one abstract and verify Chinese characters appear in the output."""
        records = self._load_fixture()
        source_text = records[0]["abstract_en"]
        agent = self._build_live_agent()

        print(f"\n  [input]  {source_text[:80]}...")
        result = agent.translate(source_text)
        print(f"  [result] {result[:80]}...")

        self.assertTrue(len(result) > 0, "translation output should be non-empty")
        has_chinese = any("\u4e00" <= ch <= "\u9fff" for ch in result)
        self.assertTrue(has_chinese, f"expected Chinese characters in output, got: {result[:80]}")

    def test_run_json_mode_translates_fixture_incrementally(self) -> None:
        """Run full JSON batch mode on the fixture and verify all records are translated."""
        records = self._load_fixture()
        agent = self._build_live_agent()

        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "input.json"
            output_path = Path(temp_dir) / "output.json"
            input_path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")

            args = argparse.Namespace(
                input_json=str(input_path),
                output_json=str(output_path),
                source_field="abstract_en",
                target_field="abstract_zh",
                max_items=0,
                interval=0.5,
                source_lang="English",
                target_lang="Chinese",
                verbose=True,
            )

            exit_code = translate_agent.run_json_mode(agent, args)
            saved_records = json.loads(output_path.read_text(encoding="utf-8"))

        print(f"\n  [result] exit_code = {exit_code}")
        for idx, rec in enumerate(saved_records):
            print(f"  [result] record[{idx}] abstract_en = {rec['abstract_en'][:60]}...")
            print(f"  [result] record[{idx}] abstract_zh = {rec['abstract_zh'][:60]}...")

        self.assertEqual(exit_code, 0)
        for rec in saved_records:
            zh = rec.get("abstract_zh", "")
            self.assertTrue(len(zh) > 0, f"expected non-empty abstract_zh for: {rec['abstract_en'][:40]}")
            has_chinese = any("\u4e00" <= ch <= "\u9fff" for ch in zh)
            self.assertTrue(has_chinese, f"expected Chinese characters, got: {zh[:60]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
