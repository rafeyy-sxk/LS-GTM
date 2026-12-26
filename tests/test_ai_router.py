import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from lsgtm.ai_router import (
    AIProvider,
    AIRouter,
    AIRouterConfig,
    TaskDeferred,
    run_python_task,
)
from lsgtm.ai_telemetry import AiTelemetryStore
from lsgtm.db import initialize_database


class AIRouterTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temporary_directory.name) / "crm.sqlite3"
        initialize_database(self.db_path)
        self.store = AiTelemetryStore(self.db_path)

    def tearDown(self):
        self.temporary_directory.cleanup()

    @staticmethod
    def provider(name, *, free_tier=False, input_rate="0", output_rate="0"):
        bases = {
            "ollama": "http://127.0.0.1:11434/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
            "groq": "https://api.groq.com/openai/v1",
            "openrouter": "https://openrouter.ai/api/v1",
        }
        return AIProvider(
            name=name,
            base_url=bases[name],
            api_key="test-key" if name != "ollama" else "",
            model=f"{name}-test-model",
            free_tier=free_tier,
            input_usd_per_million_tokens=Decimal(input_rate),
            output_usd_per_million_tokens=Decimal(output_rate),
        )

    def test_tier_zero_html_cleanup_runs_without_an_ai_provider(self):
        result = run_python_task(
            "strip_html",
            {"html": "<p>Hello <b>world</b></p><script>ignore()</script>"},
        )

        self.assertEqual(result, "Hello world")

    def test_tier_one_uses_local_ollama_and_disables_reasoning(self):
        calls = []

        def transport(provider, payload, timeout):
            calls.append((provider.name, payload))
            return 200, {}, {
                "choices": [{"message": {"content": "Extracted facts"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            }

        router = AIRouter(
            AIRouterConfig(
                local_provider=self.provider("ollama"),
                cloud_providers=(),
                daily_budget_usd=Decimal("0"),
            ),
            self.store,
            transport=transport,
        )

        result = router.run(
            "extract_job_posting",
            [{"role": "user", "content": "Extract the role from this page."}],
            run_id="run-local",
        )

        self.assertEqual(result.content, "Extracted facts")
        self.assertEqual(calls[0][0], "ollama")
        self.assertEqual(calls[0][1]["reasoning_effort"], "none")
        self.assertEqual(result.daily_spend_usd, Decimal("0"))

    def test_tier_two_fails_over_and_records_actual_usage(self):
        calls = []
        providers = (
            self.provider("gemini", free_tier=True),
            self.provider("groq", free_tier=True),
            self.provider("openrouter", free_tier=True),
        )

        def transport(provider, payload, timeout):
            calls.append(provider.name)
            if provider.name != "openrouter":
                return 429, {"Retry-After": "30"}, {"error": "rate limited"}
            return 200, {}, {
                "choices": [{"message": {"content": "Verified evidence"}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 8},
            }

        router = AIRouter(
            AIRouterConfig(
                local_provider=self.provider("ollama"),
                cloud_providers=providers,
                daily_budget_usd=Decimal("0"),
            ),
            self.store,
            transport=transport,
        )

        result = router.run(
            "claim_verification",
            [{"role": "user", "content": "Verify this claim."}],
            run_id="run-verification",
        )

        self.assertEqual(calls, ["gemini", "groq", "openrouter"])
        self.assertEqual(result.provider, "openrouter")
        self.assertEqual(result.input_tokens, 20)
        self.assertEqual(result.output_tokens, 8)
        self.assertEqual(result.fallback_reason, "gemini:rate_limited; groq:rate_limited")
        summary = self.store.usage_summary()
        self.assertEqual(summary["input_tokens"], 20)
        self.assertEqual(summary["output_tokens"], 8)
        self.assertEqual(summary["daily_spend_usd"], "0.000000")

    def test_zero_budget_blocks_paid_cloud_before_transport(self):
        calls = []

        def transport(provider, payload, timeout):
            calls.append(provider.name)
            return 200, {}, {"choices": [{"message": {"content": "should not run"}}]}

        router = AIRouter(
            AIRouterConfig(
                local_provider=self.provider("ollama"),
                cloud_providers=(
                    self.provider(
                        "gemini", input_rate="1.00", output_rate="2.00"
                    ),
                ),
                daily_budget_usd=Decimal("0"),
            ),
            self.store,
            transport=transport,
        )

        with self.assertRaises(TaskDeferred):
            router.run(
                "root_cause_analysis",
                [{"role": "user", "content": "Analyze the evidence."}],
                run_id="run-budget",
            )

        self.assertEqual(calls, [])

    def test_all_claim_verification_providers_unavailable_defers(self):
        def transport(provider, payload, timeout):
            return 503, {}, {"error": "unavailable"}

        router = AIRouter(
            AIRouterConfig(
                local_provider=self.provider("ollama"),
                cloud_providers=(
                    self.provider("gemini", free_tier=True),
                    self.provider("groq", free_tier=True),
                    self.provider("openrouter", free_tier=True),
                ),
                daily_budget_usd=Decimal("0"),
            ),
            self.store,
            transport=transport,
        )

        with self.assertRaises(TaskDeferred):
            router.run(
                "claim_verification",
                [{"role": "user", "content": "Verify this claim."}],
                run_id="run-deferred",
            )

        summary = self.store.usage_summary()
        self.assertEqual(summary["successful_runs"], 0)
        self.assertEqual(summary["failed_attempts"], 3)


if __name__ == "__main__":
    unittest.main()
