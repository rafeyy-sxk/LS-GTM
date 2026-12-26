from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database

DEFAULT_SERVICES = [
    {
        "id": "voice_ai",
        "name": "Voice AI agents / AI receptionists",
        "keywords": ["voice ai", "ai receptionist", "missed calls", "after hours", "phone answering", "twilio", "jambonz", "elevenlabs", "deepgram"],
        "pain_phrases": ["missed calls", "looking for freelancer", "need a developer", "hiring contractor", "need someone to fix"],
        "negative_phrases": ["launch hn", "show hn", "we built", "sign up", "our product"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget"],
    },
    {
        "id": "sms_automation",
        "name": "Missed-call and SMS automation",
        "keywords": ["sms ai", "sms automation", "missed call text", "appointment reminders", "twilio"],
        "pain_phrases": ["missed calls", "manual follow-up", "looking for", "need help"],
        "negative_phrases": ["launch hn", "show hn", "we launched"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget"],
    },
    {
        "id": "agentic_workflows",
        "name": "Multi-agent and agentic workflow automation",
        "keywords": ["langgraph", "mcp", "multi-agent", "agentic", "workflow automation", "claude"],
        "pain_phrases": ["looking for", "need someone to fix", "hiring contractor", "our chatbot broke"],
        "negative_phrases": ["show hn", "i built"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget"],
    },
    {
        "id": "fullstack_rescue",
        "name": "Full-stack AI app builds and rescue",
        "keywords": ["broken site", "website down", "need a developer", "fix my app", "maintenance", "wordpress"],
        "pain_phrases": ["site is down", "need a developer", "need someone to fix", "our chatbot broke", "looking for freelancer"],
        "negative_phrases": ["show hn", "launch hn", "check out my"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget", r"hourly"],
    },
    {
        "id": "crm_integrations",
        "name": "CRM and automation integrations",
        "keywords": ["n8n", "hubspot", "crm automation", "zapier", "integration"],
        "pain_phrases": ["looking for", "need help", "manual", "hiring contractor"],
        "negative_phrases": ["show hn", "we built"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget"],
    },
    {
        "id": "llm_evals",
        "name": "LLM fine-tuning and evals",
        "keywords": ["fine-tuning", "fine tuning", "evals", "evaluation", "llm"],
        "pain_phrases": ["looking for", "need a developer", "hiring contractor"],
        "negative_phrases": ["show hn", "we released"],
        "budget_patterns": [r"\$\s?\d[\d,]*", r"budget"],
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_service_profile(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        row = connection.execute("SELECT COUNT(*) FROM service_profiles").fetchone()
        if int(row[0]) == 0:
            for service in DEFAULT_SERVICES:
                connection.execute(
                    """INSERT INTO service_profiles (
                           service_id, name, keywords_json, pain_json, negative_json, budget_json, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        service["id"],
                        service["name"],
                        json.dumps(service["keywords"]),
                        json.dumps(service["pain_phrases"]),
                        json.dumps(service["negative_phrases"]),
                        json.dumps(service["budget_patterns"]),
                        _now(),
                    ),
                )
    return list_service_profiles(db_target)


def list_service_profiles(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute("SELECT * FROM service_profiles ORDER BY name").fetchall()
    results = []
    for row in rows:
        item = dict(row)
        for key, dest in (
            ("keywords_json", "keywords"),
            ("pain_json", "pain_phrases"),
            ("negative_json", "negative_phrases"),
            ("budget_json", "budget_patterns"),
        ):
            try:
                item[dest] = json.loads(str(item.pop(key, "[]") or "[]"))
            except json.JSONDecodeError:
                item[dest] = []
        results.append(item)
    return results


def save_service_profile(db_target: DatabaseTarget, service_id: str, updates: dict[str, object]) -> dict[str, object]:
    ensure_service_profile(db_target)
    current = next((item for item in list_service_profiles(db_target) if item["service_id"] == service_id), None)
    if current is None:
        raise ValueError(f"Service {service_id} was not found.")
    name = str(updates.get("name") or current["name"])
    keywords = updates.get("keywords", current["keywords"])
    pain = updates.get("pain_phrases", current["pain_phrases"])
    negative = updates.get("negative_phrases", current["negative_phrases"])
    budget = updates.get("budget_patterns", current["budget_patterns"])
    with database(db_target) as connection:
        connection.execute(
            """UPDATE service_profiles
               SET name = ?, keywords_json = ?, pain_json = ?, negative_json = ?, budget_json = ?, updated_at = ?
               WHERE service_id = ?""",
            (name, json.dumps(keywords), json.dumps(pain), json.dumps(negative), json.dumps(budget), _now(), service_id),
        )
    return next(item for item in list_service_profiles(db_target) if item["service_id"] == service_id)


def _hits(text: str, phrases: list[str]) -> list[str]:
    lowered = text.lower()
    return [phrase for phrase in phrases if phrase.lower() in lowered]


def score_against_services(title: str, body: str = "", services: list[dict[str, object]] | None = None) -> dict[str, object]:
    text = f"{title}\n{body}"
    catalog = services or DEFAULT_SERVICES
    best: dict[str, object] | None = None
    for service in catalog:
        keywords = [str(item) for item in service.get("keywords", [])]
        pains = [str(item) for item in service.get("pain_phrases", [])]
        negatives = [str(item) for item in service.get("negative_phrases", [])]
        budgets = [str(item) for item in service.get("budget_patterns", [])]
        matched_keywords = _hits(text, keywords)
        matched_pains = _hits(text, pains)
        matched_negatives = _hits(text, negatives)
        budget_hits = []
        for pattern in budgets:
            budget_hits.extend(re.findall(pattern, text, flags=re.IGNORECASE))
        fit = min(100, len(matched_keywords) * 18 + len(matched_pains) * 16 + (12 if budget_hits else 0))
        if matched_negatives and not matched_pains:
            fit = min(fit, 35)
        candidate = {
            "service_id": service.get("id") or service.get("service_id"),
            "service_name": service.get("name"),
            "fit_score": fit,
            "matched_keywords": matched_keywords,
            "matched_pains": matched_pains,
            "matched_negatives": matched_negatives,
            "budget_hits": budget_hits[:5],
            "explanation": (
                f"Matched {', '.join(matched_keywords + matched_pains) or 'no service phrases'}"
                + (f"; vendor phrases: {', '.join(matched_negatives)}" if matched_negatives else "")
            ),
        }
        if best is None or int(candidate["fit_score"]) > int(best["fit_score"]):
            best = candidate
    return best or {
        "service_id": "",
        "service_name": "",
        "fit_score": 0,
        "matched_keywords": [],
        "matched_pains": [],
        "matched_negatives": [],
        "budget_hits": [],
        "explanation": "No service profile matched.",
    }
