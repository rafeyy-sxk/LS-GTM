from __future__ import annotations

import json
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database
from lsgtm.dossier import get_dossier

DEFAULT_PRICING = {
    "voice_ai": ("Voice AI / receptionist", 4000, 12000, "Answer rate and missed-call recovery"),
    "sms_automation": ("Missed-call and SMS automation", 2500, 8000, "Missed-call recovery %"),
    "agentic_workflows": ("Agentic workflow automation", 6000, 18000, "Manual steps removed per workflow"),
    "fullstack_rescue": ("Full-stack build or rescue", 5000, 20000, "Uptime and release recovery"),
    "crm_integrations": ("CRM / n8n integrations", 3000, 10000, "Lead follow-up time"),
    "llm_evals": ("Fine-tuning and evals", 5000, 15000, "Eval pass rate"),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_pricing(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        count = connection.execute("SELECT COUNT(*) FROM pricing_table").fetchone()
        if int(count[0]) == 0:
            for service_id, (label, low, high, benchmark) in DEFAULT_PRICING.items():
                connection.execute(
                    """INSERT INTO pricing_table (service_id, label, price_low, price_high, benchmark, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (service_id, label, low, high, benchmark, _now()),
                )
        rows = connection.execute("SELECT * FROM pricing_table ORDER BY label").fetchall()
    return [dict(row) for row in rows]


def save_pricing(db_target: DatabaseTarget, service_id: str, updates: dict[str, object]) -> dict[str, object]:
    ensure_pricing(db_target)
    with database(db_target) as connection:
        current = connection.execute("SELECT * FROM pricing_table WHERE service_id = ?", (service_id,)).fetchone()
        if current is None:
            raise ValueError("Pricing row was not found.")
        connection.execute(
            """UPDATE pricing_table
               SET label = ?, price_low = ?, price_high = ?, benchmark = ?, updated_at = ?
               WHERE service_id = ?""",
            (
                str(updates.get("label") or current["label"]),
                int(updates.get("price_low") or current["price_low"]),
                int(updates.get("price_high") or current["price_high"]),
                str(updates.get("benchmark") or current["benchmark"]),
                _now(),
                service_id,
            ),
        )
        row = connection.execute("SELECT * FROM pricing_table WHERE service_id = ?", (service_id,)).fetchone()
    return dict(row)


def build_offer(db_target: DatabaseTarget, lead_id: int) -> dict[str, object]:
    dossier = get_dossier(db_target, lead_id)
    lead = dossier["lead"]
    signal = dossier.get("signal") or {}
    service_id = str(signal.get("service_id") or "voice_ai")
    pricing = {row["service_id"]: row for row in ensure_pricing(db_target)}
    price = pricing.get(service_id) or next(iter(pricing.values()))
    proof = [
        {"claim": item["claim"], "source_url": item["source_url"], "snippet": item["snippet"]}
        for item in dossier["evidence"][:6]
    ]
    issue = (
        f"{lead.get('company_name')} is hiring for {signal.get('role_title') or lead.get('role')}. "
        f"The core problem is the {str(service_id).replace('_', ' ')} work behind that role, not a cosmetic site fix."
    )
    payload = {
        "issue": issue,
        "proof": proof,
        "plan": [
            "Confirm the hiring need and current call/workflow path",
            "Ship a narrow production slice against the benchmark",
            "Measure the benchmark and hand over the runbook",
        ],
        "benchmark": price["benchmark"],
        "price_low": price["price_low"],
        "price_high": price["price_high"],
        "guarantee": "If we don't hit the benchmark, the work is free.",
        "email": (
            f"Hi, I saw {lead.get('company_name')} is hiring for {signal.get('role_title')}. "
            f"{issue} I can take a first slice for ${price['price_low']}-${price['price_high']}. "
            "If we don't hit the benchmark, the work is free."
        ),
        "linkedin_note": f"Saw the {signal.get('role_title') or 'hiring'} post. I help teams close that infrastructure gap.",
        "linkedin_dm": f"The public post points to {service_id.replace('_', ' ')}. Happy to share a short proof-backed plan.",
        "call_script": (
            f"I read the public hiring post for {signal.get('role_title')}. "
            "What is the core system failing today, and what benchmark would make a contractor useful?"
        ),
    }
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO offers (lead_id, payload_json, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET payload_json = excluded.payload_json, updated_at = excluded.updated_at""",
            (lead_id, json.dumps(payload), _now()),
        )
    return payload


def call_brief(db_target: DatabaseTarget, lead_id: int) -> dict[str, object]:
    dossier = get_dossier(db_target, lead_id)
    offer = dossier.get("offer") or build_offer(db_target, lead_id)
    return {
        "company": dossier["lead"].get("company_name"),
        "people": dossier["people"],
        "hiring_need": (dossier.get("signal") or {}).get("role_title"),
        "issues": dossier["evidence"],
        "questions": [
            "What broke or slowed down that made this hire necessary?",
            "Which system owns the failure today?",
            "What number would prove the fix worked?",
        ],
        "objections": [
            "We can hire instead: a contractor can ship the first slice while hiring continues.",
            "We already have a vendor: the proof list shows the remaining gap.",
        ],
        "offer": offer,
    }
