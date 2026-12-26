from __future__ import annotations

import os
from urllib.error import URLError
from urllib.request import urlopen

AI_ENV_KEYS = (
    "OLLAMA_MODEL",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
)


def configured_providers() -> list[str]:
    providers: list[str] = []
    if os.environ.get("OLLAMA_MODEL", "").strip():
        providers.append("ollama")
    for name, key, model in (
        ("gemini", "GEMINI_API_KEY", "GEMINI_MODEL"),
        ("groq", "GROQ_API_KEY", "GROQ_MODEL"),
        ("openrouter", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"),
    ):
        if os.environ.get(key, "").strip() and os.environ.get(model, "").strip():
            providers.append(name)
    return providers


def ollama_reachable(timeout: float = 0.4) -> bool:
    if not os.environ.get("OLLAMA_MODEL", "").strip():
        return False
    try:
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=timeout) as response:
            return 200 <= int(response.status) < 300
    except (URLError, TimeoutError, OSError, ValueError):
        return False


def ai_status() -> dict[str, object]:
    providers = configured_providers()
    ollama_ok = ollama_reachable() if "ollama" in providers else False
    cloud = [name for name in providers if name != "ollama"]
    available = bool(cloud) or ollama_ok
    return {
        "available": available,
        "providers": providers,
        "ollama_reachable": ollama_ok,
        "label": "AI: on" if available else "AI: off, using rules & templates",
        "note": (
            "Configured providers can enhance scoring and drafts."
            if available
            else "No AI provider is available. Scoring uses keyword rules, drafts use templates, and replies use the built-in classifier."
        ),
    }
