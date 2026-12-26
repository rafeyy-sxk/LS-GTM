from __future__ import annotations

from lsgtm.db import DatabaseTarget, database
from lsgtm.outreach import create_followup_sequence, enqueue_sequence_step
from lsgtm.repository import add_evidence, add_lead_with_company
from lsgtm.safeguards import add_suppression, handle_reply_event, upsert_sending_domain
from lsgtm.signals import add_niche_keyword, convert_signal_to_lead, record_buying_signal
from lsgtm.workflow import create_outreach_draft, qualify_lead, review_draft, transition_lead


def seed_demo_data(db_target: DatabaseTarget) -> dict[str, object]:
    """Insert realistic local demo records for dashboard screenshots. Does not send email."""
    with database(db_target) as connection:
        existing = connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
    if existing:
        return {"seeded": False, "reason": "database_already_has_leads"}

    for keyword, weight in (
        ("voice ai", 18),
        ("sms ai", 16),
        ("ai receptionist", 16),
        ("missed calls", 14),
        ("crm automation", 12),
    ):
        add_niche_keyword(db_target, keyword, weight=weight)

    buyer = record_buying_signal(
        db_target,
        source="reddit",
        external_id="demo-buyer-1",
        title="Looking for voice ai receptionist, budget $2000",
        body="Our clinic is missing after-hours calls. Looking for a voice AI receptionist. Budget $2000.",
        source_url="https://www.reddit.com/r/smallbusiness/comments/demo1",
        author="clinic_ops",
        company_name="Northside Family Clinic",
        company_domain="northsideclinic.example",
        contact_email="maya.chen@northsideclinic.example",
        published_at="2026-12-20T12:00:00+00:00",
    )
    vendor = record_buying_signal(
        db_target,
        source="hackernews",
        external_id="demo-vendor-1",
        title="Launch HN: VoiceAI receptionist – we built an AI that answers your calls",
        body="Show HN: introducing our product. Sign up and try our voice AI receptionist free.",
        source_url="https://news.ycombinator.com/item?id=demo-vendor-1",
        author="voiceai_founder",
        published_at="2026-12-21T12:00:00+00:00",
    )
    record_buying_signal(
        db_target,
        source="hackernews",
        external_id="demo-buyer-2",
        title="Ask HN: Who can automate missed calls and SMS follow-up?",
        body="We are losing leads from missed calls. Looking for CRM automation. Budget $4k.",
        source_url="https://news.ycombinator.com/item?id=demo-buyer-2",
        author="ops_lead",
        company_name="Harbor Dental Group",
        company_domain="harbordental.example",
        published_at="2026-12-22T09:00:00+00:00",
    )
    record_buying_signal(
        db_target,
        source="upwork",
        external_id="demo-upwork-1",
        title="Need SMS AI agent for appointment reminders — $1500",
        body="Hiring a freelancer to build SMS AI reminders. Looking for someone this week.",
        source_url="https://www.upwork.com/jobs/~demo-upwork-1",
        company_name="BrightPath Tutoring",
        company_domain="brightpath.example",
        published_at="2026-12-23T09:00:00+00:00",
    )

    converted = convert_signal_to_lead(db_target, int(buyer["id"]))
    lead_id = int(converted["lead_id"])
    add_evidence(
        db_target,
        lead_id,
        "Clinic publicly asked for a voice AI receptionist with a $2000 budget",
        "https://www.reddit.com/r/smallbusiness/comments/demo1",
        "2026-12-20",
        True,
    )
    transition_lead(db_target, lead_id, "researching")
    qualify_lead(db_target, lead_id, "qualified", "Verified buyer post with budget and missed-call pain")
    draft = create_outreach_draft(db_target, lead_id, "email")
    review_draft(db_target, int(draft["id"]), "approved", "Looks specific and accurate")

    company_id, second_lead = add_lead_with_company(
        db_target,
        "Harbor Dental Group",
        "harbordental.example",
        "Priya Shah",
        "Practice Manager",
        "SMS AI",
        "priya.shah@harbordental.example",
    )
    add_evidence(
        db_target,
        second_lead,
        "Asked who can automate missed calls and SMS follow-up",
        "https://news.ycombinator.com/item?id=demo-buyer-2",
        "2026-12-22",
        True,
    )
    transition_lead(db_target, second_lead, "researching")
    qualify_lead(db_target, second_lead, "qualified", "Clear buying language and budget")
    pending = create_outreach_draft(db_target, second_lead, "email")

    add_lead_with_company(
        db_target,
        "BrightPath Tutoring",
        "brightpath.example",
        "Owen Blake",
        "Founder",
        "SMS AI",
        "owen@brightpath.example",
    )

    upsert_sending_domain(db_target, "gmail.com", dkim_selector="google", sent_count=12, bounce_count=0)
    add_suppression(
        db_target,
        email="unsubscribed@oldlead.example",
        reason="UNSUBSCRIBE",
        detail="Demo suppression from a prior unsubscribe",
    )
    handle_reply_event(
        db_target,
        sender_email="priya.shah@harbordental.example",
        subject="Re: missed calls",
        body="Thanks, but we already have a vendor.",
        lead_id=second_lead,
    )

    with database(db_target) as connection:
        queue_count = connection.execute("SELECT COUNT(*) FROM send_queue").fetchone()[0]
        steps = connection.execute(
            "SELECT COUNT(*) FROM sequence_steps WHERE lead_id = ?", (lead_id,)
        ).fetchone()[0]
    if steps == 0:
        create_followup_sequence(
            db_target,
            lead_id,
            int(draft["id"]),
            subject="After-hours calls at Northside Family Clinic",
            body=str(draft["body"]),
        )
    _ = (company_id, pending, vendor, queue_count, enqueue_sequence_step)
    return {
        "seeded": True,
        "converted_lead_id": lead_id,
        "pending_draft_id": int(pending["id"]),
        "vendor_signal_passed": bool(vendor["audit_passed"]),
        "buyer_signal_passed": bool(buyer["audit_passed"]),
    }
