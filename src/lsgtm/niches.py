from __future__ import annotations

import json
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database, lock_schema, retry_on_deadlock
from lsgtm.intent_discovery import list_intent_signals

# Seed demand notes come from a 2026-12-26 public sample:
# RemoteOK 100 jobs, WWR 100 items, HN Who is hiring December 2026 (397 comments, 50 sampled),
# n8n Discourse latest.json. Counts below are keyword hits in that sample, not a census.
NICHES = [
    {"id": "voice-receptionist", "name": "AI voice receptionists", "description": "Answer, route, and book calls without adding staff.", "keywords": ["voice ai", "ai receptionist", "call center"], "buyer": "Clinics, home services, and support teams", "pains": ["missed calls", "after hours"], "deliverables": ["voice agent", "CRM handoff"], "benchmarks": ["answer rate", "missed-call recovery %"], "price_low": 4000, "price_high": 12000, "services": ["voice_ai"], "sources": ["HN Who is hiring Dec 2026: voice hit 3/50 sampled comments", "RemoteOK/WWR sample: voice hit 19"]},
    {"id": "voice-latency", "name": "Voice agent latency and reliability", "description": "Cut p95 voice latency and failed call setups.", "keywords": ["latency", "twilio", "vapi", "retell"], "buyer": "Teams already running a voice vendor", "pains": ["Twilio setup keeps failing", "latency"], "deliverables": ["call path audit", "retry and fallback"], "benchmarks": ["p95 voice latency"], "price_low": 3500, "price_high": 10000, "services": ["voice_ai"], "sources": ["HN Who is hiring sample: latency 1, voice 3", "n8n Discourse latest topics include worker failure alerts"]},
    {"id": "missed-call-sms", "name": "Missed-call and SMS follow-up", "description": "Recover local-business leads after a missed call.", "keywords": ["missed call", "sms", "appointment"], "buyer": "Local service businesses", "pains": ["missed calls", "manual follow-up"], "deliverables": ["SMS recovery flow"], "benchmarks": ["missed-call recovery %"], "price_low": 2000, "price_high": 7000, "services": ["sms_automation"], "sources": ["RemoteOK/WWR sample: sms hit 3"]},
    {"id": "agents-production", "name": "AI agents in production", "description": "Reliability, evals, and guardrails for live agents.", "keywords": ["agent", "langgraph", "guardrail", "eval"], "buyer": "SaaS teams shipping agents", "pains": ["agent fails in production"], "deliverables": ["eval harness", "guardrails"], "benchmarks": ["eval pass rate"], "price_low": 6000, "price_high": 18000, "services": ["agentic_workflows", "llm_evals"], "sources": ["HN Who is hiring sample: agent 5, eval 2", "RemoteOK/WWR sample: eval 35, langgraph 1"]},
    {"id": "rag-assistants", "name": "RAG and knowledge assistants", "description": "Ground answers in company documents.", "keywords": ["rag", "knowledge assistant", "retrieval"], "buyer": "Support and ops teams", "pains": ["answers are wrong", "docs are scattered"], "deliverables": ["retrieval pipeline"], "benchmarks": ["grounded answer rate"], "price_low": 5000, "price_high": 15000, "services": ["llm_evals"], "sources": ["RemoteOK/WWR sample: rag hit 64"]},
    {"id": "llm-cost", "name": "LLM cost reduction", "description": "Lower token spend without dropping quality.", "keywords": ["llm cost", "token", "caching"], "buyer": "Teams with a live model bill", "pains": ["model bill is too high"], "deliverables": ["routing and cache plan"], "benchmarks": ["cost per successful task"], "price_low": 3000, "price_high": 9000, "services": ["llm_evals"], "sources": ["RemoteOK/WWR sample: llm hit 12"]},
    {"id": "crm-automation", "name": "CRM and n8n automation", "description": "Replace manual CRM follow-up with reliable workflows.", "keywords": ["n8n", "hubspot", "zapier", "crm"], "buyer": "Ops teams", "pains": ["manual follow-up", "broken integration"], "deliverables": ["n8n or HubSpot workflow"], "benchmarks": ["lead follow-up time"], "price_low": 2500, "price_high": 9000, "services": ["crm_integrations"], "sources": ["n8n Discourse latest.json: 30 public topics", "RemoteOK/WWR sample: n8n 1, hubspot 3"]},
    {"id": "nextjs-mvp", "name": "Next.js and SaaS MVP builds", "description": "Ship a narrow production SaaS slice.", "keywords": ["next.js", "saas", "mvp"], "buyer": "Founders", "pains": ["need a developer"], "deliverables": ["Next.js app"], "benchmarks": ["time to first production deploy"], "price_low": 5000, "price_high": 20000, "services": ["fullstack_rescue"], "sources": ["HN Who is hiring sample: next.js 1"]},
    {"id": "legacy-rescue", "name": "Legacy app rescue and migrations", "description": "Stabilize a broken app and migrate it safely.", "keywords": ["legacy", "migration", "rescue"], "buyer": "Teams with a brittle app", "pains": ["site is down", "need someone to fix"], "deliverables": ["stabilization plan"], "benchmarks": ["uptime"], "price_low": 4000, "price_high": 18000, "services": ["fullstack_rescue"], "sources": ["RemoteOK/WWR sample: migration hit 8"]},
    {"id": "supabase-postgres", "name": "Supabase and Postgres performance", "description": "Fix slow queries, pooler issues, and auth gaps.", "keywords": ["supabase", "postgres", "rls"], "buyer": "SaaS teams on Supabase", "pains": ["slow queries", "timeouts"], "deliverables": ["query and pooler fixes"], "benchmarks": ["p95 query time"], "price_low": 3000, "price_high": 10000, "services": ["fullstack_rescue"], "sources": ["HN Who is hiring sample: postgres 4, supabase 1"]},
    {"id": "devops-cost", "name": "DevOps, CI, and cloud cost", "description": "Make deploys boring and cut wasted cloud spend.", "keywords": ["devops", "ci", "cloud cost"], "buyer": "Engineering leads", "pains": ["deploy keeps failing"], "deliverables": ["CI repair", "cost review"], "benchmarks": ["deploy success rate"], "price_low": 3000, "price_high": 12000, "services": ["fullstack_rescue"], "sources": ["RemoteOK/WWR sample: devops 26"]},
    {"id": "data-pipelines", "name": "Data pipelines", "description": "Reliable ingestion and warehouse jobs.", "keywords": ["pipeline", "etl", "warehouse"], "buyer": "Data teams", "pains": ["pipeline failed"], "deliverables": ["retryable pipeline"], "benchmarks": ["job success rate"], "price_low": 4000, "price_high": 14000, "services": ["fullstack_rescue"], "sources": ["RemoteOK/WWR sample: pipeline 28", "HN sample: pipeline 1"]},
    {"id": "fine-tuning", "name": "Fine-tuning and evals", "description": "Measure and improve a model on the real task.", "keywords": ["fine-tuning", "evals"], "buyer": "ML leads", "pains": ["model quality slipped"], "deliverables": ["eval set", "fine-tune"], "benchmarks": ["eval pass rate"], "price_low": 5000, "price_high": 15000, "services": ["llm_evals"], "sources": ["RemoteOK/WWR sample: fine-tun 1, eval 35"]},
    {"id": "ai-support", "name": "AI customer support", "description": "Deflect repetitive tickets with a grounded assistant.", "keywords": ["customer support", "helpdesk", "ticket"], "buyer": "Support leads", "pains": ["ticket backlog"], "deliverables": ["support assistant"], "benchmarks": ["deflection rate"], "price_low": 4000, "price_high": 12000, "services": ["agentic_workflows"], "sources": ["RemoteOK/WWR sample: llm 12"]},
    {"id": "healthcare-ai", "name": "Healthcare AI workflows", "description": "Intake, reminders, and call handling for clinics.", "keywords": ["clinic", "patient", "healthcare"], "buyer": "Clinic operators", "pains": ["missed calls", "intake backlog"], "deliverables": ["intake voice or SMS flow"], "benchmarks": ["missed-call recovery %"], "price_low": 4000, "price_high": 14000, "services": ["voice_ai", "sms_automation"], "sources": ["Owner service profile plus voice demand sample"]},
    {"id": "legal-ai", "name": "Legal AI workflows", "description": "Intake and document routing for small firms.", "keywords": ["law firm", "legal intake"], "buyer": "Law firm operators", "pains": ["intake calls missed"], "deliverables": ["intake workflow"], "benchmarks": ["intake response time"], "price_low": 4000, "price_high": 14000, "services": ["voice_ai"], "sources": ["Owner service profile"]},
    {"id": "real-estate-ai", "name": "Real-estate AI workflows", "description": "Lead response for brokers and property teams.", "keywords": ["real estate", "broker", "lead response"], "buyer": "Brokerages", "pains": ["slow lead response"], "deliverables": ["lead response agent"], "benchmarks": ["speed to lead"], "price_low": 3000, "price_high": 10000, "services": ["sms_automation", "voice_ai"], "sources": ["Owner service profile"]},
    {"id": "shopify-automation", "name": "Shopify and ecommerce automation", "description": "Order, support, and catalog workflows.", "keywords": ["shopify", "ecommerce"], "buyer": "Store operators", "pains": ["manual order work"], "deliverables": ["Shopify automation"], "benchmarks": ["manual steps removed"], "price_low": 2500, "price_high": 9000, "services": ["crm_integrations"], "sources": ["RemoteOK/WWR sample: shopify 1"]},
    {"id": "telephony-ivr", "name": "Telephony and IVR repair", "description": "Fix brittle phone trees and SIP routing.", "keywords": ["ivr", "sip", "telephony"], "buyer": "Ops teams with a phone system", "pains": ["calls drop"], "deliverables": ["IVR repair"], "benchmarks": ["call completion rate"], "price_low": 3000, "price_high": 10000, "services": ["voice_ai"], "sources": ["HN/RemoteOK voice sample"]},
    {"id": "mcp-integrations", "name": "MCP and tool integrations", "description": "Connect agents to internal tools safely.", "keywords": ["mcp", "tool calling"], "buyer": "Teams adopting agents", "pains": ["agent cannot reach internal tools"], "deliverables": ["MCP server"], "benchmarks": ["tool success rate"], "price_low": 4000, "price_high": 12000, "services": ["agentic_workflows"], "sources": ["Owner service profile"]},
    {"id": "observability", "name": "App observability and incident response", "description": "See failures before customers do.", "keywords": ["observability", "incident", "on-call"], "buyer": "SRE and founders", "pains": ["outage", "no alert"], "deliverables": ["alerts and runbooks"], "benchmarks": ["time to detect"], "price_low": 3000, "price_high": 10000, "services": ["fullstack_rescue"], "sources": ["n8n Discourse topic on worker OOM alerts"]},
    {"id": "auth-hardening", "name": "Auth and tenant isolation", "description": "Close auth and row-level security gaps.", "keywords": ["auth", "rls", "sso"], "buyer": "SaaS teams", "pains": ["auth bug"], "deliverables": ["auth review"], "benchmarks": ["failed auth rate"], "price_low": 3000, "price_high": 9000, "services": ["fullstack_rescue"], "sources": ["Supabase community demand noted as a seeded forum"]},
    {"id": "internal-tools", "name": "Internal tools", "description": "Replace spreadsheet ops with a small internal app.", "keywords": ["internal tool", "admin panel"], "buyer": "Ops leads", "pains": ["spreadsheet process"], "deliverables": ["internal app"], "benchmarks": ["hours saved per week"], "price_low": 3000, "price_high": 12000, "services": ["fullstack_rescue"], "sources": ["Owner full-stack service scope"]},
    {"id": "document-ai", "name": "Document extraction", "description": "Turn PDFs and forms into structured records.", "keywords": ["ocr", "document extraction", "pdf"], "buyer": "Ops and finance teams", "pains": ["manual data entry"], "deliverables": ["extraction pipeline"], "benchmarks": ["field accuracy"], "price_low": 3500, "price_high": 11000, "services": ["llm_evals"], "sources": ["Owner AI service scope"]},
    {"id": "voice-qa", "name": "Call QA and coaching", "description": "Score calls and surface missed opportunities.", "keywords": ["call qa", "transcript"], "buyer": "Support and sales leads", "pains": ["no call review"], "deliverables": ["QA rubric"], "benchmarks": ["reviewed call coverage"], "price_low": 3000, "price_high": 9000, "services": ["voice_ai"], "sources": ["Voice demand sample"]},
    {"id": "webhook-reliability", "name": "Webhook and integration reliability", "description": "Stop silent webhook failures.", "keywords": ["webhook", "retry", "integration failing"], "buyer": "Ops teams", "pains": ["webhook failing"], "deliverables": ["retry queue"], "benchmarks": ["webhook success rate"], "price_low": 2000, "price_high": 8000, "services": ["crm_integrations"], "sources": ["n8n Discourse latest topics"]},
    {"id": "cloud-migration", "name": "Cloud migration", "description": "Move a brittle host without a long outage.", "keywords": ["migrate", "aws", "vercel"], "buyer": "Founders", "pains": ["hosting is unstable"], "deliverables": ["migration plan"], "benchmarks": ["cutover downtime"], "price_low": 4000, "price_high": 15000, "services": ["fullstack_rescue"], "sources": ["RemoteOK/WWR migration sample"]},
    {"id": "eval-harness", "name": "LLM eval harness", "description": "A repeatable test set for model changes.", "keywords": ["eval harness", "regression"], "buyer": "ML and product teams", "pains": ["no evals"], "deliverables": ["eval suite"], "benchmarks": ["eval pass rate"], "price_low": 3000, "price_high": 10000, "services": ["llm_evals"], "sources": ["RemoteOK/WWR eval hit 35"]},
    {"id": "outbound-ops", "name": "Outbound ops automation", "description": "Clean CRM data and follow-up without a new hire.", "keywords": ["outbound", "lead routing"], "buyer": "Revenue ops", "pains": ["leads go cold"], "deliverables": ["routing workflow"], "benchmarks": ["speed to lead"], "price_low": 2500, "price_high": 8000, "services": ["crm_integrations"], "sources": ["Owner CRM automation scope"]},
    {"id": "multilingual-voice", "name": "Multilingual voice agents", "description": "Handle calls in more than one language.", "keywords": ["multilingual", "voice agent"], "buyer": "Support teams", "pains": ["language coverage"], "deliverables": ["multilingual voice agent"], "benchmarks": ["answer rate"], "price_low": 5000, "price_high": 14000, "services": ["voice_ai"], "sources": ["Voice demand sample"]},
    {"id": "postgres-migrations", "name": "Postgres schema migrations", "description": "Ship schema changes without locking production.", "keywords": ["schema migration", "postgres"], "buyer": "Backend teams", "pains": ["migration failed"], "deliverables": ["expand-contract migration"], "benchmarks": ["migration downtime"], "price_low": 2500, "price_high": 8000, "services": ["fullstack_rescue"], "sources": ["HN Who is hiring sample: postgres 4"]},
    {"id": "ai-governance", "name": "AI guardrails and review", "description": "Add human review and refusal paths to a live model.", "keywords": ["guardrails", "human review"], "buyer": "Teams putting models in front of customers", "pains": ["model said the wrong thing"], "deliverables": ["review queue"], "benchmarks": ["unsafe reply rate"], "price_low": 3500, "price_high": 11000, "services": ["llm_evals"], "sources": ["HN agent and eval sample"]},
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_niche_catalog(db_target: DatabaseTarget) -> list[dict[str, object]]:
    def _ensure() -> list[dict[str, object]]:
        with database(db_target) as connection:
            lock_schema(connection, db_target)
            connection.execute(
                """CREATE TABLE IF NOT EXISTS niche_catalog (
                       niche_id TEXT PRIMARY KEY,
                       payload_json TEXT NOT NULL,
                       updated_at TEXT NOT NULL
                   )"""
            )
            count = connection.execute("SELECT COUNT(*) FROM niche_catalog").fetchone()
            if int(count[0]) == 0:
                for niche in NICHES:
                    connection.execute(
                        "INSERT INTO niche_catalog (niche_id, payload_json, updated_at) VALUES (?, ?, ?)",
                        (niche["id"], json.dumps(niche), _now().isoformat()),
                    )
            rows = connection.execute("SELECT payload_json FROM niche_catalog ORDER BY niche_id").fetchall()
        return rows

    rows = retry_on_deadlock(_ensure)
    catalog = []
    for row in rows:
        try:
            catalog.append(json.loads(str(row["payload_json"])))
        except json.JSONDecodeError:
            continue
    return catalog


def save_niche(db_target: DatabaseTarget, niche_id: str, payload: dict[str, object]) -> dict[str, object]:
    ensure_niche_catalog(db_target)
    payload = dict(payload)
    payload["id"] = niche_id
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO niche_catalog (niche_id, payload_json, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(niche_id) DO UPDATE SET payload_json = excluded.payload_json, updated_at = excluded.updated_at""",
            (niche_id, json.dumps(payload), _now().isoformat()),
        )
    return payload


def _parse_time(value: str) -> datetime | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp


def rank_niches(db_target: DatabaseTarget) -> list[dict[str, object]]:
    catalog = ensure_niche_catalog(db_target)
    signals = list_intent_signals(db_target)
    now = _now()
    ranked = []
    for niche in catalog:
        keywords = [str(item).lower() for item in niche.get("keywords") or []]
        matched = []
        for signal in signals:
            blob = f"{signal.get('role_title')} {signal.get('body')} {signal.get('snippet')}".lower()
            if any(keyword in blob for keyword in keywords):
                matched.append(signal)
        recent_7 = 0
        recent_30 = 0
        budgets = []
        examples = []
        for signal in matched:
            stamp = _parse_time(str(signal.get("posted_at") or signal.get("created_at") or ""))
            age = (now - stamp).days if stamp else 30
            if age <= 7:
                recent_7 += 1
            if age <= 30:
                recent_30 += 1
            if signal.get("compensation"):
                budgets.append(str(signal["compensation"]))
            if len(examples) < 3:
                examples.append(
                    {
                        "title": signal.get("role_title"),
                        "source_url": signal.get("source_url"),
                        "snippet": signal.get("snippet"),
                        "posted_at": signal.get("posted_at"),
                    }
                )
        kept = [item for item in matched if item.get("status") in {"kept", "converted"}]
        quality = round((len(kept) / len(matched)) * 100, 1) if matched else 0
        growth = recent_7 - max(recent_30 - recent_7, 0) / 3
        demand = round(len(matched) * 4 + recent_7 * 3 + quality / 5 + max(growth, 0), 2)
        ranked.append(
            {
                **niche,
                "signal_volume": len(matched),
                "growth_7d": recent_7,
                "growth_30d": recent_30,
                "quality": quality,
                "budgets": budgets[:5],
                "competition_hint": "More hiring posts than pain posts" if sum(1 for item in matched if item.get("signal_type") == "hiring") > len(matched) / 2 else "Mixed public demand",
                "demand_score": demand,
                "examples": examples,
                "sparkline": [recent_30 - recent_7, recent_7],
            }
        )
    ranked.sort(key=lambda item: float(item["demand_score"]), reverse=True)
    return ranked
