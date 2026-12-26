from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from lsgtm.communities import ensure_communities, run_one_community
from lsgtm.db import DatabaseTarget, _is_postgres, database, lock_schema, retry_on_deadlock
from lsgtm.dossier import build_dossier, convert_kept_signal
from lsgtm.fetch_budget import FetchBudget
from lsgtm.intent_discovery import (
    DEFAULT_ASHBY,
    DEFAULT_GREENHOUSE,
    DEFAULT_LEVER,
    ensure_service_profile,
    ingest_ashby,
    ingest_greenhouse,
    ingest_hn_hiring,
    ingest_lever,
    ingest_reddit,
    ingest_remoteok,
    ingest_upwork_rss,
    ingest_wwr,
    ingest_yc_jobs,
    list_intent_signals,
    record_intent_signal,
)
from lsgtm.offer_builder import build_offer
from lsgtm.win_score import list_qualified_leads, score_lead

INTENT_SOURCES = (
    ("intent:greenhouse", "Greenhouse boards"),
    ("intent:lever", "Lever boards"),
    ("intent:ashby", "Ashby boards"),
    ("intent:hn_hiring", "HN Who is hiring"),
    ("intent:remoteok", "RemoteOK"),
    ("intent:wwr", "We Work Remotely"),
    ("intent:reddit", "Reddit public JSON"),
    ("intent:upwork", "Upwork RSS"),
    ("intent:yc", "YC jobs"),
)

FIXTURE_SIGNALS = [
    {
        "source": "fixture",
        "external_id": "hunt-fixture-voice",
        "company_name": "Northstar Clinics",
        "company_domain": "northstar.example",
        "role_title": "Need a voice AI receptionist after missed calls",
        "body": "Our clinic missed calls after hours. Looking for someone who can fix Twilio latency and book appointments. Budget $6,000.",
        "location": "Remote",
        "compensation": "$6,000",
        "posted_at": "2026-12-20T12:00:00+00:00",
        "source_url": "https://example.com/signals/northstar-voice",
        "community_id": "fixture",
    },
    {
        "source": "fixture",
        "external_id": "hunt-fixture-n8n",
        "company_name": "Harbor Ops",
        "company_domain": "harbor.example",
        "role_title": "n8n webhook keeps failing without an error",
        "body": "Looking for help: our n8n HubSpot workflow is broken and leads go cold. Need someone to fix the integration. Budget $4,500.",
        "location": "Remote",
        "compensation": "$4,500",
        "posted_at": "2026-12-21T09:00:00+00:00",
        "source_url": "https://example.com/signals/harbor-n8n",
        "community_id": "fixture",
    },
    {
        "source": "fixture",
        "external_id": "hunt-fixture-agent",
        "company_name": "Lattice Agents",
        "company_domain": "lattice.example",
        "role_title": "LangGraph agent fails in production",
        "body": "Need someone who knows LangGraph and evals. Our agent keeps failing and we need guardrails. Budget $9,000.",
        "location": "Remote",
        "compensation": "$9,000",
        "posted_at": "2026-12-22T15:00:00+00:00",
        "source_url": "https://example.com/signals/lattice-agent",
        "community_id": "fixture",
    },
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat()


def hunt_live_default() -> bool:
    raw = os.environ.get("LSGTM_HUNT_LIVE", "1").strip().lower()
    return raw not in {"0", "false", "no"}


def ensure_hunt_tables(db_target: DatabaseTarget) -> None:
    ident = "BIGSERIAL PRIMARY KEY" if _is_postgres(db_target) else "INTEGER PRIMARY KEY"
    statements = [
        """CREATE TABLE IF NOT EXISTS hunt_settings (
            id INTEGER PRIMARY KEY,
            onboarded INTEGER NOT NULL DEFAULT 0,
            niches_json TEXT NOT NULL DEFAULT '[]',
            sources_json TEXT NOT NULL DEFAULT '[]',
            work_modes_json TEXT NOT NULL DEFAULT '[]',
            geography TEXT NOT NULL DEFAULT '',
            preset_id TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )""",
        f"""CREATE TABLE IF NOT EXISTS hunt_runs (
            id {ident},
            status TEXT NOT NULL,
            live INTEGER NOT NULL DEFAULT 1,
            config_json TEXT NOT NULL DEFAULT '{{}}',
            started_at TEXT NOT NULL,
            finished_at TEXT,
            last_error TEXT NOT NULL DEFAULT '',
            qualified_count INTEGER NOT NULL DEFAULT 0
        )""",
        f"""CREATE TABLE IF NOT EXISTS hunt_steps (
            id {ident},
            run_id INTEGER NOT NULL,
            source_id TEXT NOT NULL,
            label TEXT NOT NULL,
            status TEXT NOT NULL,
            signals_found INTEGER NOT NULL DEFAULT 0,
            qualified INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            started_at TEXT,
            finished_at TEXT
        )""",
    ]
    def _ensure() -> None:
        with database(db_target) as connection:
            # CREATE TABLE IF NOT EXISTS is not concurrency-safe on Postgres.
            lock_schema(connection, db_target)
            for statement in statements:
                connection.execute(statement)
            connection.execute(
                """INSERT INTO hunt_settings (
                       id, onboarded, niches_json, sources_json, work_modes_json, geography, preset_id, updated_at
                   ) VALUES (1, 0, '[]', '[]', '[]', '', '', ?)
                   ON CONFLICT(id) DO NOTHING""",
                (_iso(),),
            )

    retry_on_deadlock(_ensure)


def _loads(value: object, fallback):
    try:
        parsed = json.loads(str(value or ""))
    except json.JSONDecodeError:
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def get_hunt_settings(db_target: DatabaseTarget) -> dict[str, object]:
    ensure_hunt_tables(db_target)
    with database(db_target) as connection:
        row = connection.execute("SELECT * FROM hunt_settings WHERE id = 1").fetchone()
    item = dict(row)
    return {
        "onboarded": bool(item["onboarded"]),
        "niches": _loads(item["niches_json"], []),
        "sources": _loads(item["sources_json"], []),
        "work_modes": _loads(item["work_modes_json"], []),
        "geography": str(item["geography"] or ""),
        "preset_id": str(item["preset_id"] or ""),
        "updated_at": item["updated_at"],
    }


def save_hunt_settings(db_target: DatabaseTarget, payload: dict[str, object]) -> dict[str, object]:
    ensure_hunt_tables(db_target)
    current = get_hunt_settings(db_target)
    niches = payload.get("niches", current["niches"])
    sources = payload.get("sources", current["sources"])
    work_modes = payload.get("work_modes", current["work_modes"])
    if not isinstance(niches, list) or not isinstance(sources, list) or not isinstance(work_modes, list):
        raise ValueError("niches, sources, and work_modes must be lists.")
    geography = str(payload.get("geography", current["geography"]) or "")
    preset_id = str(payload.get("preset_id", current["preset_id"]) or "")
    onboarded = payload.get("onboarded", True)
    with database(db_target) as connection:
        connection.execute(
            """UPDATE hunt_settings SET onboarded = ?, niches_json = ?, sources_json = ?, work_modes_json = ?,
                   geography = ?, preset_id = ?, updated_at = ? WHERE id = 1""",
            (
                1 if onboarded else 0,
                json.dumps([str(item) for item in niches]),
                json.dumps([str(item) for item in sources]),
                json.dumps([str(item) for item in work_modes]),
                geography,
                preset_id,
                _iso(),
            ),
        )
    return get_hunt_settings(db_target)


def _source_catalog(db_target: DatabaseTarget, selected: list[str] | None = None) -> list[tuple[str, str]]:
    communities = ensure_communities(db_target)
    catalog = list(INTENT_SOURCES) + [
        (f"community:{item['community_id']}", str(item["name"]))
        for item in communities
        if item.get("enabled")
    ]
    catalog.append(("qualify", "Qualify, dossier, and score"))
    if not hunt_live_default() and not selected:
        catalog = [INTENT_SOURCES[0], ("qualify", "Qualify, dossier, and score")]
    if selected:
        allowed = set(selected)
        catalog = [item for item in catalog if item[0] in allowed or item[0].startswith("intent:") or item[0] == "qualify"]
    return catalog


def _latest_run(db_target: DatabaseTarget) -> dict[str, object] | None:
    with database(db_target) as connection:
        row = connection.execute("SELECT * FROM hunt_runs ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def _steps_for(db_target: DatabaseTarget, run_id: int) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute(
            "SELECT * FROM hunt_steps WHERE run_id = ? ORDER BY id",
            (run_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def hunt_status(db_target: DatabaseTarget) -> dict[str, object]:
    ensure_hunt_tables(db_target)
    settings = get_hunt_settings(db_target)
    run = _latest_run(db_target)
    steps = _steps_for(db_target, int(run["id"])) if run else []
    last_finished = None
    if run and run.get("finished_at"):
        last_finished = str(run["finished_at"])
    elif run and run.get("status") == "complete":
        last_finished = str(run.get("started_at") or "")
    next_run = (_now() + timedelta(days=1)).replace(hour=6, minute=0, second=0, microsecond=0)
    if next_run <= _now():
        next_run += timedelta(days=1)
    return {
        "settings": settings,
        "run": run,
        "steps": steps,
        "last_hunt_at": last_finished,
        "next_hunt_at": next_run.isoformat(),
        "next_hunt_label": "06:00 UTC",
        "qualified": list_qualified_leads(db_target),
        "live_default": hunt_live_default(),
    }


def start_hunt(db_target: DatabaseTarget, payload: dict[str, object] | None = None) -> dict[str, object]:
    ensure_hunt_tables(db_target)
    payload = payload or {}
    if payload:
        save_hunt_settings(db_target, {**payload, "onboarded": True})
    settings = get_hunt_settings(db_target)
    live = payload.get("live")
    if live is None:
        live = hunt_live_default()
    live = bool(live) and hunt_live_default()
    selected = payload.get("sources") if isinstance(payload.get("sources"), list) else settings["sources"]
    catalog = _source_catalog(db_target, [str(item) for item in selected] if selected else None)
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO hunt_runs (status, live, config_json, started_at, last_error, qualified_count)
               VALUES ('running', ?, ?, ?, '', 0)""",
            (1 if live else 0, json.dumps(settings), _iso()),
        )
        run_id = int(connection.execute("SELECT MAX(id) FROM hunt_runs").fetchone()[0])
        for source_id, label in catalog:
            connection.execute(
                """INSERT INTO hunt_steps (run_id, source_id, label, status, signals_found, qualified, error)
                   VALUES (?, ?, ?, 'queued', 0, 0, '')""",
                (run_id, source_id, label),
            )
    return hunt_status(db_target)


def _run_intent_source(db_target: DatabaseTarget, source_id: str, *, live: bool) -> int:
    if not live:
        if source_id != "intent:greenhouse":
            return 0
        stored = 0
        services = ensure_service_profile(db_target)
        for item in FIXTURE_SIGNALS:
            record_intent_signal(db_target, item, services)
            stored += 1
        return stored
    services = ensure_service_profile(db_target)
    budget = FetchBudget(db_target, limit=12)
    if source_id == "intent:greenhouse":
        return sum(ingest_greenhouse(db_target, board, budget, services) for board in DEFAULT_GREENHOUSE)
    if source_id == "intent:lever":
        return sum(ingest_lever(db_target, board, budget, services) for board in DEFAULT_LEVER)
    if source_id == "intent:ashby":
        return sum(ingest_ashby(db_target, board, budget, services) for board in DEFAULT_ASHBY)
    if source_id == "intent:hn_hiring":
        return ingest_hn_hiring(db_target, budget, services)
    if source_id == "intent:remoteok":
        return ingest_remoteok(db_target, budget, services)
    if source_id == "intent:wwr":
        return ingest_wwr(db_target, budget, services)
    if source_id == "intent:reddit":
        return ingest_reddit(db_target, budget, services)
    if source_id == "intent:upwork":
        return ingest_upwork_rss(db_target, budget, services)
    if source_id == "intent:yc":
        return ingest_yc_jobs(db_target, budget, services)
    raise ValueError(f"Unknown intent source {source_id}")


def _passes_filters(signal: dict[str, object], settings: dict[str, object]) -> bool:
    modes = [str(item).lower() for item in settings.get("work_modes") or []]
    if modes:
        mode = str(signal.get("work_mode") or "unknown").lower()
        if mode not in modes and "any" not in modes:
            return False
    geography = str(settings.get("geography") or "").strip().lower()
    if geography and geography not in {"any", "worldwide", "remote"}:
        location = f"{signal.get('location') or ''} {signal.get('body') or ''}".lower()
        if geography not in location and "remote" not in location:
            return False
    return True


def _qualify_run(db_target: DatabaseTarget, *, live: bool) -> tuple[int, int]:
    settings = get_hunt_settings(db_target)
    kept = [item for item in list_intent_signals(db_target, kept_only=True) if _passes_filters(item, settings)]
    converted = 0
    qualified = 0
    for signal in kept[:12]:
        lead = convert_kept_signal(db_target, int(signal["id"]))
        lead_id = int(lead["id"])
        build_dossier(db_target, lead_id, live=live)
        score = score_lead(db_target, lead_id)
        converted += 1
        if score["qualified"]:
            qualified += 1
            build_offer(db_target, lead_id)
    return converted, qualified


def step_hunt(db_target: DatabaseTarget, *, live: bool | None = None) -> dict[str, object]:
    ensure_hunt_tables(db_target)
    run = _latest_run(db_target)
    if run is None:
        raise ValueError("No hunt is running. Start a hunt first.")
    if str(run["status"]) == "complete":
        return hunt_status(db_target)
    run_id = int(run["id"])
    use_live = bool(run["live"]) if live is None else live
    steps = _steps_for(db_target, run_id)
    pending = next((item for item in steps if item["status"] in {"queued", "fetching"}), None)
    if pending is None:
        with database(db_target) as connection:
            qualified = len(list_qualified_leads(db_target))
            connection.execute(
                "UPDATE hunt_runs SET status = 'complete', finished_at = ?, qualified_count = ? WHERE id = ?",
                (_iso(), qualified, run_id),
            )
        return hunt_status(db_target)

    step_id = int(pending["id"])
    source_id = str(pending["source_id"])
    with database(db_target) as connection:
        connection.execute(
            "UPDATE hunt_steps SET status = 'fetching', started_at = ? WHERE id = ?",
            (_iso(), step_id),
        )
    signals = 0
    qualified = 0
    error = ""
    status = "done"
    try:
        if source_id == "qualify":
            signals, qualified = _qualify_run(db_target, live=use_live)
        elif source_id.startswith("community:"):
            report = run_one_community(db_target, source_id.split(":", 1)[1], live=use_live)
            signals = int(report.get("signals") or 0)
            qualified = int(report.get("kept") or 0)
            if report.get("status") == "error":
                status = "error"
                error = str(report.get("error") or "source failed")
        else:
            signals = _run_intent_source(db_target, source_id, live=use_live)
            qualified = len([item for item in list_intent_signals(db_target, kept_only=True)])
    except Exception as exc:
        status = "error"
        error = str(exc)
    with database(db_target) as connection:
        connection.execute(
            """UPDATE hunt_steps SET status = ?, signals_found = ?, qualified = ?, error = ?, finished_at = ?
               WHERE id = ?""",
            (status, signals, qualified, error, _iso(), step_id),
        )
        remaining = connection.execute(
            "SELECT COUNT(*) FROM hunt_steps WHERE run_id = ? AND status IN ('queued', 'fetching')",
            (run_id,),
        ).fetchone()[0]
        if int(remaining) == 0:
            qualified_count = len(list_qualified_leads(db_target))
            connection.execute(
                "UPDATE hunt_runs SET status = 'complete', finished_at = ?, qualified_count = ? WHERE id = ?",
                (_iso(), qualified_count, run_id),
            )
    return hunt_status(db_target)


def run_hunt_chunk(db_target: DatabaseTarget, *, max_steps: int = 3, live: bool | None = None) -> dict[str, object]:
    status = hunt_status(db_target)
    run = status.get("run")
    if not run or str(run.get("status")) != "running":
        start_hunt(db_target, {"live": hunt_live_default() if live is None else live})
    for _ in range(max_steps):
        status = step_hunt(db_target, live=live)
        run = status.get("run") or {}
        if str(run.get("status")) == "complete":
            break
    return status


def run_hunt_until_done(db_target: DatabaseTarget, *, live: bool | None = None, max_steps: int = 40) -> dict[str, object]:
    start_hunt(db_target, {"live": hunt_live_default() if live is None else live})
    status = hunt_status(db_target)
    for _ in range(max_steps):
        status = step_hunt(db_target, live=live)
        run = status.get("run") or {}
        if str(run.get("status")) == "complete":
            break
    return status
