from __future__ import annotations

from datetime import datetime, timedelta, timezone

from lsgtm.db import DatabaseTarget, database
from lsgtm.outreach import create_followup_sequence
from lsgtm.repository import add_evidence, add_lead_with_company
from lsgtm.safeguards import add_suppression, handle_reply_event, upsert_sending_domain
from lsgtm.signals import add_niche_keyword, convert_signal_to_lead, record_buying_signal
from lsgtm.workflow import create_outreach_draft, qualify_lead, review_draft, transition_lead

COMPANIES = [
    ("Northside Family Clinic", "northsideclinic.example", "Maya Chen", "Practice Manager", "Voice AI"),
    ("Harbor Dental Group", "harbordental.example", "Priya Shah", "Office Lead", "SMS AI"),
    ("BrightPath Tutoring", "brightpath.example", "Owen Blake", "Founder", "SMS AI"),
    ("Lumen Legal", "lumenlegal.example", "Sofia Alvarez", "Operations", "Voice AI"),
    ("Cedar Home Services", "cedarhome.example", "Jonah Reed", "Owner", "Voice AI"),
    ("Atlas Freight", "atlasfreight.example", "Nina Cho", "Dispatch Lead", "SMS AI"),
    ("Willow Pediatrics", "willowpeds.example", "Hannah Cole", "Administrator", "Voice AI"),
    ("Peak Fitness Co", "peakfitness.example", "Marcus Hill", "GM", "CRM automation"),
    ("Orbit Bookkeeping", "orbitbooks.example", "Leah Grant", "Founder", "CRM automation"),
    ("Nimbus Realty", "nimbusrealty.example", "Chris Adeyemi", "Broker", "Voice AI"),
    ("Sable Insurance", "sableinsure.example", "Amira Sol", "Ops Director", "SMS AI"),
    ("Fieldnote HVAC", "fieldnotehvac.example", "Ben Carter", "Owner", "Voice AI"),
    ("Kite Analytics", "kiteanalytics.example", "Rita Sen", "Head of CS", "CRM automation"),
    ("Maple Street Bakery", "maplebakery.example", "Eli Navarro", "Owner", "SMS AI"),
    ("Quarry Logistics", "quarrylogistics.example", "Dana Wu", "COO", "Voice AI"),
]

SIGNAL_TITLES = [
    ("reddit", "Looking for voice ai receptionist, budget $2000", True),
    ("hackernews", "Ask HN: Who can automate missed calls and SMS follow-up?", True),
    ("upwork", "Need SMS AI agent for appointment reminders — $1500", True),
    ("csv", "RFP: after-hours voice AI for a 4-clinic group", True),
    ("reddit", "Looking for CRM automation, budget $3000", True),
    ("hackernews", "Launch HN: VoiceAI receptionist – we built an AI that answers your calls", False),
    ("web", "Need help with missed calls this quarter, willing to pay", True),
    ("reddit", "Anyone recommend an AI receptionist for a dental office?", True),
    ("upwork", "Build a voice AI agent for inbound calls — $2500", True),
    ("csv", "Hiring: SMS follow-up automation, budget $1800", True),
    ("hackernews", "Show HN: our new SMS AI platform is live", False),
    ("reddit", "Losing leads from missed calls, looking for a vendor", True),
    ("web", "Seeking CRM automation consultant, budget $4k", True),
    ("upwork", "Voice AI receptionist for law firm intake", True),
    ("reddit", "Need SMS AI for appointment reminders ASAP", True),
    ("csv", "Looking for lead automation, budget $2200", True),
    ("hackernews", "Ask HN: recommendations for missed-call recovery?", True),
    ("web", "Introducing our AI receptionist product", False),
    ("reddit", "Who do you use for after-hours call answering?", True),
    ("upwork", "CRM automation + SMS sequences for tutoring studio", True),
    ("csv", "Need a voice AI agent, budget $3500", True),
    ("hackernews", "We are funded and looking for voice AI help", True),
    ("reddit", "Manual follow-up is a bottleneck, need help", True),
    ("web", "Looking for SMS AI, budget $1200", True),
    ("upwork", "Missed calls costing us jobs — need automation", True),
]


def seed_demo_data(db_target: DatabaseTarget) -> dict[str, object]:
    """Insert realistic demo records for dashboard screenshots. Does not send email."""
    with database(db_target) as connection:
        existing = connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    if existing:
        _ensure_proven_demo(db_target)
        return {"seeded": False, "reason": "database_already_has_leads"}

    for keyword, weight in (
        ("voice ai", 18),
        ("sms ai", 16),
        ("ai receptionist", 16),
        ("missed calls", 14),
        ("crm automation", 12),
    ):
        add_niche_keyword(db_target, keyword, weight=weight)

    now = datetime.now(timezone.utc)
    signal_ids: list[int] = []
    for index, (source, title, buyer) in enumerate(SIGNAL_TITLES, start=1):
        company = COMPANIES[(index - 1) % len(COMPANIES)]
        published = (now - timedelta(days=index % 14, hours=index)).isoformat()
        body = (
            "Show HN: introducing our product. Sign up free."
            if not buyer
            else f"{company[0]} is losing leads from missed calls. Looking for help. Budget ${1200 + index * 80}."
        )
        record = record_buying_signal(
            db_target,
            source=source,
            external_id=f"demo-{index}",
            title=title,
            body=body,
            source_url=f"https://example.com/signals/demo-{index}",
            author=company[2],
            company_name=company[0],
            company_domain=company[1],
            contact_email=f"{company[2].split()[0].lower()}@{company[1]}",
            published_at=published,
        )
        signal_ids.append(int(record["id"]))
        with database(db_target) as connection:
            connection.execute(
                "UPDATE buying_signals SET created_at = ? WHERE id = ?",
                (published, record["id"]),
            )

    lead_ids: list[int] = []
    stages_cycle = ["new", "researching", "qualified", "proposal", "won", "lost"]
    for index, company in enumerate(COMPANIES):
        _, lead_id = add_lead_with_company(
            db_target,
            company[0],
            company[1],
            company[2],
            company[3],
            company[4],
            f"{company[2].split()[0].lower()}@{company[1]}",
        )
        lead_ids.append(lead_id)
        add_evidence(
            db_target,
            lead_id,
            f"Public buying signal for {company[4]}",
            f"https://example.com/signals/demo-{index + 1}",
            (now - timedelta(days=index % 10)).date().isoformat(),
            True,
        )
        stage = stages_cycle[index % len(stages_cycle)]
        if stage != "new":
            transition_lead(db_target, lead_id, "researching")
        if stage in {"qualified", "proposal", "won"}:
            qualify_lead(db_target, lead_id, "qualified", "Verified service fit from demo signal")
        if stage in {"proposal", "won"}:
            transition_lead(db_target, lead_id, "proposal")
        if stage == "won":
            transition_lead(db_target, lead_id, "won")
        if stage == "lost":
            transition_lead(db_target, lead_id, "lost")

    first_qualified = next(
        lead_id
        for lead_id in lead_ids
        if True
    )
    # Qualify a few extra leads for drafts/sends if needed.
    qualified_ids = []
    with database(db_target) as connection:
        qualified_ids = [
            int(row["id"])
            for row in connection.execute(
                "SELECT id FROM leads WHERE qualification = 'qualified' AND stage IN ('qualified', 'proposal')"
            ).fetchall()
        ]

    for offset, lead_id in enumerate(qualified_ids[:6]):
        draft = create_outreach_draft(db_target, lead_id, "email")
        if offset < 4:
            review_draft(db_target, int(draft["id"]), "approved", "Demo approval")

    sent_at_base = now - timedelta(days=13)
    with database(db_target) as connection:
        queued = connection.execute("SELECT id, lead_id FROM send_queue ORDER BY id").fetchall()
        for index, row in enumerate(queued):
            stamp = (sent_at_base + timedelta(days=index % 14, hours=3)).isoformat()
            status = "sent" if index < 8 else "queued"
            connection.execute(
                """UPDATE send_queue
                   SET status = ?, send_approved = ?, sent_at = ?, updated_at = ?
                   WHERE id = ?""",
                (status, True, stamp if status == "sent" else None, stamp, row["id"]),
            )

    reply_samples = [
        (lead_ids[1], "INTERESTED", "Sounds good, let's book a call next week."),
        (lead_ids[2], "OBJECTION", "We already have a vendor and budget is tight."),
        (lead_ids[3], "OUT_OF_OFFICE", "I am out of office until Monday."),
        (lead_ids[4], "NOT_INTERESTED", "Not interested, thanks."),
        (lead_ids[5], "UNSUBSCRIBE", "Please unsubscribe me."),
        (lead_ids[6], "INTERESTED", "Tell me more about the voice AI setup."),
    ]
    for lead_id, _klass, body in reply_samples:
        with database(db_target) as connection:
            email = connection.execute("SELECT email FROM leads WHERE id = ?", (lead_id,)).fetchone()["email"]
        handle_reply_event(db_target, sender_email=str(email), subject="Re: intro", body=body, lead_id=lead_id)

    upsert_sending_domain(db_target, "gmail.com", dkim_selector="google", sent_count=42, bounce_count=1)
    add_suppression(db_target, email="unsubscribed@oldlead.example", reason="UNSUBSCRIBE", detail="Demo suppression")
    convert_signal_to_lead(db_target, signal_ids[0])
    _ensure_proven_demo(db_target)
    _ = (first_qualified, create_followup_sequence)
    return {"seeded": True, "signals": len(SIGNAL_TITLES), "leads": len(lead_ids)}


def _ensure_proven_demo(db_target: DatabaseTarget) -> None:
    from lsgtm.dossier import add_dossier_evidence, convert_kept_signal
    from lsgtm.intent_discovery import record_intent_signal
    from lsgtm.offer_builder import build_offer, ensure_pricing
    from lsgtm.service_profile import ensure_service_profile
    from lsgtm.win_score import list_qualified_leads, score_lead

    ensure_service_profile(db_target)
    ensure_pricing(db_target)
    if list_qualified_leads(db_target):
        return
    proven = record_intent_signal(
        db_target,
        {
            "source": "remoteok",
            "external_id": "demo-voice-1",
            "company_name": "Northwind Voice",
            "company_domain": "northwind.example",
            "role_title": "Hiring remote Twilio voice AI engineer",
            "location": "Remote",
            "compensation": "$9000",
            "posted_at": datetime.now(timezone.utc).isoformat(),
            "source_url": "https://remoteok.com/remote-jobs/demo-voice-1",
            "body": "Remote hiring for Twilio voice AI receptionist and missed calls. Budget $9000.",
            "snippet": "Remote hiring for Twilio voice AI receptionist.",
        },
    )
    if proven.get("status") == "kept":
        lead = convert_kept_signal(db_target, int(proven["id"]))
        lead_id = int(lead["id"])
        add_dossier_evidence(
            db_target,
            lead_id=lead_id,
            signal_id=int(proven["id"]),
            claim="Public GitHub issue reports inbound call latency.",
            category="github_issues",
            source_url="https://github.com/northwind/voice-gateway/issues/9",
            snippet="Call latency spike",
            method="demo",
            confidence=80,
        )
        add_dossier_evidence(
            db_target,
            lead_id=lead_id,
            signal_id=int(proven["id"]),
            claim="Status page lists an inbound voice outage.",
            category="status",
            source_url="https://status.northwind.example/",
            snippet="Inbound voice outage",
            method="demo",
            confidence=82,
        )
        with database(db_target) as connection:
            connection.execute(
                """INSERT INTO dossier_people (
                       lead_id, name, role, linkedin_url, x_url, github_url, source_url, fetched_at
                   ) VALUES (?, 'Jane Founder', 'CEO', 'https://www.linkedin.com/in/example', '', '', 'https://northwind.example/about', ?)""",
                (lead_id, datetime.now(timezone.utc).isoformat()),
            )
            connection.execute("UPDATE leads SET email = ? WHERE id = ?", ("hiring@northwind.example", lead_id))
        score_lead(db_target, lead_id)
        build_offer(db_target, lead_id)
