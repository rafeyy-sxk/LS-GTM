from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from lsgtm.controls import get_controls
from lsgtm.db import DatabaseTarget, database
from lsgtm.repository import dashboard_summary
from lsgtm.safeguards import list_sending_domains


def _day(value: str) -> str:
    return str(value or "")[:10]


def dashboard_analytics(db_target: DatabaseTarget) -> dict[str, object]:
    summary = dashboard_summary(db_target)
    controls = get_controls(db_target)
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=offset)).isoformat() for offset in range(13, -1, -1)]
    with database(db_target) as connection:
        signals = [dict(row) for row in connection.execute("SELECT * FROM buying_signals").fetchall()]
        leads = [dict(row) for row in connection.execute("SELECT * FROM leads").fetchall()]
        replies = [dict(row) for row in connection.execute("SELECT * FROM reply_events").fetchall()]
        sends = [dict(row) for row in connection.execute("SELECT * FROM send_queue").fetchall()]
        activities = [
            dict(row)
            for row in connection.execute(
                """SELECT activities.*, leads.contact_name
                   FROM activities JOIN leads ON leads.id = activities.lead_id
                   ORDER BY activities.id DESC LIMIT 12"""
            ).fetchall()
        ]
        drafts = [dict(row) for row in connection.execute("SELECT * FROM drafts").fetchall()]

    signals_by_day = {day: 0 for day in days}
    signals_by_source: dict[str, dict[str, int]] = defaultdict(lambda: {day: 0 for day in days})
    for signal in signals:
        day = _day(str(signal.get("created_at") or signal.get("published_at") or ""))
        if day in signals_by_day:
            signals_by_day[day] += 1
            signals_by_source[str(signal.get("source") or "web")][day] += 1

    sends_by_day = {day: 0 for day in days}
    for item in sends:
        if item.get("status") == "sent":
            day = _day(str(item.get("sent_at") or item.get("updated_at") or ""))
            if day in sends_by_day:
                sends_by_day[day] += 1

    sentiment = defaultdict(int)
    for reply in replies:
        sentiment[str(reply.get("classification") or "OBJECTION")] += 1

    contacted = sum(1 for lead in leads if str(lead.get("sequence_status") or "") in {"active", "paused", "cancelled"} or lead.get("last_replied_at"))
    replied = sum(1 for lead in leads if lead.get("last_replied_at"))
    meeting = sum(1 for lead in leads if str(lead.get("stage")) in {"proposal", "won"})
    qualified_signals = sum(1 for signal in signals if signal.get("audit_passed"))

    sent_today = sends_by_day.get(today.isoformat(), 0)
    cap = int(controls.get("sends_per_inbox_max") or 30)

    return {
        "kpis": {
            "signals": len(signals),
            "qualified_signals": qualified_signals,
            "leads": summary["lead_count"],
            "pending_drafts": summary["pending_drafts"],
            "replies": len(replies),
            "sent": sum(1 for item in sends if item.get("status") == "sent"),
        },
        "sparklines": {
            "signals": [signals_by_day[day] for day in days],
            "sends": [sends_by_day[day] for day in days],
        },
        "days": days,
        "funnel": [
            {"label": "Signals", "value": len(signals)},
            {"label": "Qualified", "value": qualified_signals},
            {"label": "Leads", "value": len(leads)},
            {"label": "Contacted", "value": contacted},
            {"label": "Replied", "value": replied},
            {"label": "Meeting", "value": meeting},
        ],
        "signals_by_source": {
            source: [series[day] for day in days] for source, series in signals_by_source.items()
        },
        "stages": summary["stage_counts"],
        "sentiment": dict(sentiment),
        "send_gauge": {"sent_today": sent_today, "cap": cap},
        "domains": list_sending_domains(db_target),
        "activity": activities,
        "drafts_pending": sum(1 for draft in drafts if draft.get("status") == "pending_review"),
    }
