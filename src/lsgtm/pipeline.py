from __future__ import annotations

from lsgtm.controls import get_controls
from lsgtm.db import DatabaseTarget
from lsgtm.enrichment import enrich_lead
from lsgtm.inbox import poll_inbox
from lsgtm.outreach import process_send_queue
from lsgtm.repository import search_leads
from lsgtm.safeguards import check_cost_circuit_breaker, run_domain_deliverability_checks
from lsgtm.secrets import get_json_secret
from lsgtm.signals import fetch_hn_algolia_signals, list_buying_signals, list_niche_keywords
from lsgtm.sources import fetch_reddit_signals, import_upwork_jobs_as_signals
from lsgtm.upwork import get_upwork_status, sync_marketplace_jobs


def run_hourly_discovery(db_target: DatabaseTarget, *, owner_id: str = "local") -> dict[str, object]:
    """Agent 1 + Agent 2: discover and audit buying signals."""
    controls = get_controls(db_target)
    budget = check_cost_circuit_breaker(db_target)
    if not controls["discovery_enabled"] or budget.get("tripped"):
        return {
            "ran": False,
            "reason": "discovery_disabled" if not controls["discovery_enabled"] else "budget_tripped",
            "budget": budget,
        }
    keywords = [str(item["keyword"]) for item in list_niche_keywords(db_target, active_only=True)]
    queries = keywords[:5] or ["looking for voice ai", "need sms ai", "crm automation"]
    hn_results = []
    reddit_results = []
    for query in queries:
        hn_results.append(
            fetch_hn_algolia_signals(db_target, query, limit=10, owner_id=owner_id, use_llm_audit=True)
        )
        reddit_results.append(fetch_reddit_signals(db_target, query, limit=8, owner_id=owner_id))
    upwork = {"stored": 0}
    status = get_upwork_status(db_target, owner_id)
    if status.get("has_access_token"):
        profile_ref = f"lsgtm/upwork/{owner_id}/tokens"
        tokens = get_json_secret(profile_ref)
        access = str(tokens.get("access_token") or "")
        if access:
            try:
                sync_marketplace_jobs(db_target, owner_id, access, query="voice ai OR sms ai")
                upwork = import_upwork_jobs_as_signals(db_target, owner_id)
            except Exception as error:
                upwork = {"stored": 0, "error": str(error)}
    qualified = list_buying_signals(db_target, qualified_only=True, owner_id=owner_id)
    return {
        "ran": True,
        "agent": "discovery_audit",
        "hn": hn_results,
        "reddit": reddit_results,
        "upwork": upwork,
        "qualified_signals": len(qualified),
        "budget": budget,
    }


def run_enrichment_batch(db_target: DatabaseTarget, *, owner_id: str = "local") -> dict[str, object]:
    """Agent 3: enrich leads that still need a domain or verified email."""
    leads = search_leads(db_target, page=1, page_size=25, owner_id=owner_id)["leads"]
    results = []
    for lead in leads:
        if lead.get("do_not_contact"):
            continue
        if lead.get("email") and lead.get("company_domain"):
            continue
        results.append(enrich_lead(db_target, int(lead["id"]), owner_id=owner_id, fetch_website=False))
    return {"agent": "enrichment", "enriched": len(results), "results": results}


def run_outreach_cycle(db_target: DatabaseTarget, *, owner_id: str = "local") -> dict[str, object]:
    """Agent 4: send approved queue items and ingest replies."""
    send_report = process_send_queue(db_target, owner_id=owner_id)
    replies = poll_inbox(db_target)
    return {"agent": "outreach", "send": send_report, "replies": replies}


def run_daily_health(db_target: DatabaseTarget) -> dict[str, object]:
    """Agent 5: domain health, bounce, and budget brakes."""
    domains = run_domain_deliverability_checks(db_target)
    budget = check_cost_circuit_breaker(db_target)
    return {"agent": "health", "domains": domains, "budget": budget}


def run_scheduler_tick(
    db_target: DatabaseTarget, *, job: str = "hourly", owner_id: str = "local"
) -> dict[str, object]:
    if job == "hourly":
        from lsgtm.hunt import run_hunt_chunk

        hunt = run_hunt_chunk(db_target, max_steps=3)
        discovery = run_hourly_discovery(db_target, owner_id=owner_id)
        enrichment = run_enrichment_batch(db_target, owner_id=owner_id)
        outreach = run_outreach_cycle(db_target, owner_id=owner_id)
        return {"job": job, "hunt": hunt, "discovery": discovery, "enrichment": enrichment, "outreach": outreach}
    if job == "daily":
        from lsgtm.hunt import hunt_status, run_hunt_chunk, start_hunt

        status = hunt_status(db_target)
        run = status.get("run") or {}
        if not run or str(run.get("status")) == "complete":
            start_hunt(db_target, {"live": True})
        hunt = run_hunt_chunk(db_target, max_steps=8, live=True)
        return {"job": job, "hunt": hunt, "health": run_daily_health(db_target)}
    if job == "send":
        return {"job": job, "outreach": run_outreach_cycle(db_target, owner_id=owner_id)}
    if job == "replies":
        return {"job": job, "replies": poll_inbox(db_target)}
    raise ValueError("job must be hourly, daily, send, or replies.")
