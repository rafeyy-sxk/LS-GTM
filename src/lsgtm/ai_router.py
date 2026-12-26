from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from html.parser import HTMLParser
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from jinja2 import Environment, StrictUndefined

from lsgtm.ai_telemetry import AiTelemetryStore
from lsgtm.repository import normalize_domain


TIER_ZERO = frozenset({"strip_html", "normalize_domain", "render_template"})
TIER_ONE = frozenset(
    {"extract_job_posting", "extract_tech_stack", "service_fit", "reply_triage"}
)
TIER_TWO = frozenset({"root_cause_analysis", "claim_verification"})
PROVIDER_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
PROVIDER_API_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}
PROVIDER_MODELS = {
    "gemini": "GEMINI_MODEL",
    "groq": "GROQ_MODEL",
    "openrouter": "OPENROUTER_MODEL",
}


class TaskDeferred(RuntimeError):
    def __init__(self, message: str, retry_at: str | None = None):
        super().__init__(message)
        self.retry_at = retry_at


@dataclass(frozen=True)
class AIProvider:
    name: str
    base_url: str
    api_key: str
    model: str
    free_tier: bool = False
    input_usd_per_million_tokens: Decimal | None = None
    output_usd_per_million_tokens: Decimal | None = None

    def validate(self) -> None:
        parsed = urlsplit(self.base_url)
        if self.name == "ollama":
            if parsed.scheme != "http" or parsed.hostname not in {
                "127.0.0.1",
                "localhost",
                "::1",
            }:
                raise ValueError("Ollama must use a local HTTP endpoint.")
            return
        allowed_host = {
            "gemini": "generativelanguage.googleapis.com",
            "groq": "api.groq.com",
            "openrouter": "openrouter.ai",
        }.get(self.name)
        if parsed.scheme != "https" or parsed.hostname != allowed_host:
            raise ValueError(f"Untrusted API endpoint configured for {self.name}.")

    def maximum_cost(self, messages: list[dict[str, str]], max_tokens: int) -> Decimal:
        if self.free_tier:
            return Decimal("0")
        if (
            self.input_usd_per_million_tokens is None
            or self.output_usd_per_million_tokens is None
        ):
            raise TaskDeferred(f"{self.name} pricing is not configured.")
        serialized = json.dumps(messages, ensure_ascii=False).encode("utf-8")
        input_bound = len(serialized) + 64 * len(messages)
        maximum = (
            Decimal(input_bound) * self.input_usd_per_million_tokens
            + Decimal(max_tokens) * self.output_usd_per_million_tokens
        ) / Decimal(1_000_000)
        return maximum.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)

    def actual_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        if self.free_tier:
            return Decimal("0")
        if (
            self.input_usd_per_million_tokens is None
            or self.output_usd_per_million_tokens is None
        ):
            raise TaskDeferred(f"{self.name} pricing is not configured.")
        amount = (
            Decimal(input_tokens) * self.input_usd_per_million_tokens
            + Decimal(output_tokens) * self.output_usd_per_million_tokens
        ) / Decimal(1_000_000)
        return amount.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)


@dataclass(frozen=True)
class AIRouterConfig:
    local_provider: AIProvider
    cloud_providers: tuple[AIProvider, ...]
    daily_budget_usd: Decimal = Decimal("0")
    timeout_seconds: int = 30
    cooldown_base_seconds: int = 30
    cooldown_max_seconds: int = 1800

    @classmethod
    def from_env(cls) -> "AIRouterConfig":
        try:
            from dotenv import load_dotenv
        except ImportError as error:
            raise RuntimeError("Install the project dependencies to load .env settings.") from error
        load_dotenv()
        local = AIProvider(
            name="ollama",
            base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"),
            api_key="",
            model=os.getenv("OLLAMA_MODEL", ""),
        )
        cloud = []
        for name in ("gemini", "groq", "openrouter"):
            api_key = os.getenv(PROVIDER_API_KEYS[name], "")
            model = os.getenv(PROVIDER_MODELS[name], "")
            if not api_key or not model:
                continue
            prefix = name.upper()
            cloud.append(
                AIProvider(
                    name=name,
                    base_url=PROVIDER_BASE_URLS[name],
                    api_key=api_key,
                    model=model,
                    free_tier=os.getenv(f"{prefix}_FREE_TIER", "false").lower() == "true",
                    input_usd_per_million_tokens=_optional_decimal(
                        os.getenv(f"{prefix}_INPUT_USD_PER_1M")
                    ),
                    output_usd_per_million_tokens=_optional_decimal(
                        os.getenv(f"{prefix}_OUTPUT_USD_PER_1M")
                    ),
                )
            )
        return cls(
            local_provider=local,
            cloud_providers=tuple(cloud),
            daily_budget_usd=Decimal(os.getenv("DAILY_API_BUDGET_USD", "0.00")),
        )


@dataclass(frozen=True)
class AIResult:
    content: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    daily_spend_usd: Decimal
    fallback_reason: str = ""


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self.hidden_depth += 1
        elif tag in {"br", "p", "div", "li", "h1", "h2", "h3"} and not self.hidden_depth:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag in {"p", "div", "li", "h1", "h2", "h3"} and not self.hidden_depth:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def _optional_decimal(value: str | None) -> Decimal | None:
    if value is None or not value.strip():
        return None
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as error:
        raise ValueError("AI token price must be a non-negative decimal.") from error
    if not result.is_finite() or result < 0:
        raise ValueError("AI token price must be a non-negative decimal.")
    return result


def run_python_task(task: str, payload: dict[str, object]) -> str:
    if task not in TIER_ZERO:
        raise ValueError(f"{task} is not a supported deterministic task.")
    if task == "strip_html":
        html = payload.get("html")
        if not isinstance(html, str):
            raise ValueError("strip_html requires an html string.")
        parser = _TextParser()
        parser.feed(html)
        return " ".join("".join(parser.parts).split())
    if task == "normalize_domain":
        domain = payload.get("domain")
        if not isinstance(domain, str):
            raise ValueError("normalize_domain requires a domain string.")
        return normalize_domain(domain)
    template = payload.get("template")
    variables = payload.get("variables")
    if not isinstance(template, str) or not isinstance(variables, dict):
        raise ValueError("render_template requires template text and a variables object.")
    environment = Environment(undefined=StrictUndefined, autoescape=False)
    return environment.from_string(template).render(variables)


Transport = Callable[[AIProvider, dict[str, object], int], tuple[int, dict[str, str], object]]


def _http_transport(
    provider: AIProvider, payload: dict[str, object], timeout: int
) -> tuple[int, dict[str, str], object]:
    url = f"{provider.base_url.rstrip('/')}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    request = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
            return response.status, dict(response.headers.items()), body
    except HTTPError as error:
        try:
            body = json.loads(error.read().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = {}
        return error.code, dict(error.headers.items()), body


class AIRouter:
    def __init__(
        self,
        config: AIRouterConfig,
        store: AiTelemetryStore,
        transport: Transport = _http_transport,
    ):
        self.config = config
        self.store = store
        self.transport = transport

    def run(
        self,
        task: str,
        messages: list[dict[str, str]],
        *,
        run_id: str,
        max_tokens: int = 1024,
    ) -> AIResult:
        if task in TIER_ZERO:
            raise ValueError(f"{task} must run through run_python_task, not an AI provider.")
        if task not in TIER_ONE | TIER_TWO:
            raise ValueError(f"Unsupported AI task: {task}.")
        clean_messages = self._validate_messages(messages)
        if not run_id.strip() or max_tokens < 1 or max_tokens > 8192:
            raise ValueError("A run ID and max_tokens between 1 and 8192 are required.")
        providers = (
            (self.config.local_provider,)
            if task in TIER_ONE
            else self.config.cloud_providers
        )
        failures: list[str] = []
        earliest_retry: str | None = None
        for provider in providers:
            provider.validate()
            if not provider.model or (provider.name != "ollama" and not provider.api_key):
                failures.append(f"{provider.name}:not_configured")
                continue
            if task in TIER_TWO and self.store.provider_in_cooldown(provider.name):
                failures.append(f"{provider.name}:cooldown")
                continue
            reserved_usd = provider.maximum_cost(clean_messages, max_tokens)
            attempt_id = self.store.reserve_attempt(
                run_id,
                task,
                provider.name,
                provider.model,
                reserved_usd,
                self.config.daily_budget_usd,
            )
            if attempt_id is None:
                raise TaskDeferred("Daily AI budget reached; the task was not sent.")
            payload: dict[str, object] = {
                "model": provider.model,
                "messages": clean_messages,
                "max_tokens": max_tokens,
                "temperature": 0,
            }
            if provider.name == "ollama":
                payload["reasoning_effort"] = "none"
            try:
                status, headers, body = self.transport(
                    provider, payload, self.config.timeout_seconds
                )
            except (URLError, TimeoutError, OSError, socket.timeout):
                self.store.finish_attempt(
                    attempt_id,
                    "failed",
                    error_code="transport_error",
                    fallback_reason="; ".join(failures),
                    release_reservation=False,
                )
                retry_at = self._cooldown(provider.name, "transport_error")
                earliest_retry = earliest_retry or retry_at
                failures.append(f"{provider.name}:transport_error")
                if task in TIER_ONE:
                    break
                continue

            if 200 <= status < 300:
                try:
                    content, input_tokens, output_tokens = self._parse_response(body)
                except ValueError:
                    self.store.finish_attempt(
                        attempt_id,
                        "failed",
                        error_code="invalid_response",
                        fallback_reason="; ".join(failures),
                        release_reservation=False,
                    )
                    retry_at = self._cooldown(provider.name, "invalid_response")
                    earliest_retry = earliest_retry or retry_at
                    failures.append(f"{provider.name}:invalid_response")
                    if task in TIER_ONE:
                        break
                    continue
                spend = provider.actual_cost(input_tokens, output_tokens)
                self.store.finish_attempt(
                    attempt_id,
                    "success",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    daily_spend_usd=spend,
                    fallback_reason="; ".join(failures),
                )
                self.store.clear_provider_failure(provider.name)
                return AIResult(
                    content=content,
                    provider=provider.name,
                    model=provider.model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    daily_spend_usd=spend,
                    fallback_reason="; ".join(failures),
                )

            error_code = "rate_limited" if status == 429 else f"http_{status}"
            release_reservation = 400 <= status < 500
            self.store.finish_attempt(
                attempt_id,
                "failed",
                error_code=error_code,
                fallback_reason="; ".join(failures),
                release_reservation=release_reservation,
            )
            retry_at = (
                self._cooldown(provider.name, error_code)
                if status == 429 or status >= 500
                else None
            )
            earliest_retry = earliest_retry or retry_at
            failures.append(f"{provider.name}:{error_code}")
            if task in TIER_ONE:
                break
            if status < 500 and status != 429:
                continue

        raise TaskDeferred(
            "AI task deferred because no configured provider completed it.",
            retry_at=earliest_retry,
        )

    @staticmethod
    def _validate_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
        if not isinstance(messages, list) or not messages:
            raise ValueError("At least one AI message is required.")
        result = []
        for message in messages:
            if (
                not isinstance(message, dict)
                or message.get("role") not in {"system", "user", "assistant"}
                or not isinstance(message.get("content"), str)
            ):
                raise ValueError("AI messages must contain a supported role and text content.")
            result.append({"role": message["role"], "content": message["content"]})
        if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > 64_000:
            raise ValueError("AI task input exceeds the 64 KB limit.")
        return result

    @staticmethod
    def _parse_response(body: object) -> tuple[str, int, int]:
        if not isinstance(body, dict):
            raise ValueError("AI provider response must be an object.")
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ValueError("AI provider response has no choices.")
        message = choices[0].get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ValueError("AI provider response has no text content.")
        content = message["content"].strip()
        if not content:
            raise ValueError("AI provider returned empty text.")
        usage = body.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)
        if not isinstance(input_tokens, int) or not isinstance(output_tokens, int):
            raise ValueError("AI provider token usage is invalid.")
        return content, max(0, input_tokens), max(0, output_tokens)

    def _cooldown(self, provider: str, error_code: str) -> str:
        failures = self.store.record_provider_failure(provider, error_code, None)
        delay = min(
            self.config.cooldown_base_seconds * (2 ** max(0, failures - 1)),
            self.config.cooldown_max_seconds,
        )
        retry_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat()
        self.store.set_provider_cooldown(provider, retry_at)
        return retry_at
