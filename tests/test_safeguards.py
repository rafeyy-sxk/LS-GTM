from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lsgtm.controls import (
    get_controls,
    is_inbox_send_allowed,
    list_alerts,
    update_controls,
)
from lsgtm.db import database, initialize_database
from lsgtm.repository import add_evidence, add_lead_with_company, get_lead
from lsgtm.safeguards import (
    add_suppression,
    apply_reaudit_cooldown,
    check_cost_circuit_breaker,
    check_discovery_eligibility,
    check_outreach_eligibility,
    classify_reply,
    handle_reply_event,
    is_suppressed,
    run_domain_deliverability_checks,
    upsert_sending_domain,
)
from lsgtm.web import create_dashboard_server
from lsgtm.workflow import create_outreach_draft, qualify_lead, transition_lead


class SafeguardsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "lsgtm.sqlite3"
        initialize_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _create_qualified_lead(self, email: str = "alex@acme.example", domain: str = "acme.example") -> tuple[int, int]:
        company_id, lead_id = add_lead_with_company(
            self.db_path,
            "Acme Co",
            domain,
            "Alex Example",
            "Founder",
            "Voice AI",
            email,
        )
        add_evidence(
            self.db_path,
            lead_id,
            "Hiring ops manager",
            f"https://{domain}/careers",
            "2026-12-20",
            verified=True,
        )
        transition_lead(self.db_path, lead_id, "researching")
        qualify_lead(self.db_path, lead_id, "qualified", "Strong fit")
        return company_id, lead_id

    def _add_pending_steps(self, lead_id: int, count: int = 3) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        with database(self.db_path) as conn:
            for step in range(1, count + 1):
                conn.execute(
                    """INSERT INTO sequence_steps (lead_id, step_number, channel, status, created_at, updated_at)
                       VALUES (?, ?, 'email', 'pending', ?, ?)""",
                    (lead_id, step, ts, ts),
                )

    def test_reply_classification_covers_all_six_categories(self) -> None:
        self.assertEqual(classify_reply("Yes", "Sounds good, let's book a call!"), "INTERESTED")
        self.assertEqual(classify_reply("Budget", "We already have a tool and budget is tight."), "OBJECTION")
        self.assertEqual(classify_reply("Out of office", "Automatic reply: I am on vacation."), "OUT_OF_OFFICE")
        self.assertEqual(classify_reply("No", "Not interested, thanks."), "NOT_INTERESTED")
        self.assertEqual(classify_reply("Stop", "Please unsubscribe me immediately."), "UNSUBSCRIBE")
        self.assertEqual(classify_reply("Delivery Status Notification", "550 5.1.1 user unknown"), "BOUNCE")

    def test_unsubscribe_cancels_sequence_and_blocks_agent1_and_agent4(self) -> None:
        _, lead_id = self._create_qualified_lead("optout@acme.example", "acme.example")
        self._add_pending_steps(lead_id, count=3)

        result = handle_reply_event(
            self.db_path,
            sender_email="optout@acme.example",
            subject="Remove me",
            body="Please unsubscribe me from this list.",
        )

        self.assertEqual(result["classification"], "UNSUBSCRIBE")
        self.assertEqual(result["sequence_status"], "cancelled")
        self.assertEqual(result["steps_affected"], 3)
        self.assertTrue(result["suppressed"])
        self.assertTrue(is_suppressed(self.db_path, email="optout@acme.example"))

        lead = get_lead(self.db_path, lead_id)
        self.assertTrue(lead["do_not_contact"])
        self.assertEqual(lead["last_reply_class"], "UNSUBSCRIBE")

        discovery = check_discovery_eligibility(self.db_path, email="optout@acme.example")
        self.assertFalse(discovery["eligible"])
        self.assertEqual(discovery["reason"], "suppressed_dnc")

        outreach = check_outreach_eligibility(self.db_path, lead_id)
        self.assertFalse(outreach["eligible"])

        with self.assertRaises(ValueError):
            create_outreach_draft(self.db_path, lead_id, "email")

    def test_hard_bounce_adds_global_suppression_and_cancels_steps(self) -> None:
        _, lead_id = self._create_qualified_lead("bad@bounce.example", "bounce.example")
        self._add_pending_steps(lead_id, count=2)

        result = handle_reply_event(
            self.db_path,
            sender_email="bad@bounce.example",
            subject="Undeliverable",
            body="550 5.1.1 address not found",
            event_type="hard_bounce",
            is_hard_bounce=True,
        )

        self.assertEqual(result["classification"], "BOUNCE")
        self.assertTrue(result["is_hard_bounce"])
        self.assertTrue(result["suppressed"])
        self.assertEqual(result["steps_affected"], 2)
        self.assertTrue(is_suppressed(self.db_path, email="bad@bounce.example"))

    def test_interested_reply_pauses_sequence_without_dnc(self) -> None:
        _, lead_id = self._create_qualified_lead("buyer@warm.example", "warm.example")
        self._add_pending_steps(lead_id, count=2)

        result = handle_reply_event(
            self.db_path,
            sender_email="buyer@warm.example",
            subject="Re: Voice AI",
            body="Interested! Let's talk next Tuesday.",
        )

        self.assertEqual(result["classification"], "INTERESTED")
        self.assertEqual(result["sequence_status"], "paused")
        self.assertEqual(result["steps_affected"], 2)
        self.assertFalse(result["suppressed"])
        self.assertFalse(is_suppressed(self.db_path, email="buyer@warm.example"))

    def test_domain_level_suppression_blocks_new_contacts(self) -> None:
        add_suppression(self.db_path, domain="blocked.example", reason="MANUAL", detail="Legal DNC")
        self.assertTrue(is_suppressed(self.db_path, email="anyone@blocked.example"))
        self.assertFalse(check_discovery_eligibility(self.db_path, domain="blocked.example")["eligible"])

    def test_reaudit_cooldown_locks_company_and_lead(self) -> None:
        company_id, lead_id = self._create_qualified_lead("ops@cool.example", "cool.example")

        next_eligible_at = apply_reaudit_cooldown(
            self.db_path, lead_id=lead_id, days=75, reason="Rejected by Agent 3"
        )
        self.assertTrue(next_eligible_at)

        check = check_discovery_eligibility(self.db_path, domain="cool.example")
        self.assertFalse(check["eligible"])
        self.assertEqual(check["reason"], "cooldown_active")
        self.assertEqual(check["next_eligible_at"], next_eligible_at)

        with database(self.db_path) as conn:
            company = conn.execute("SELECT next_eligible_at FROM companies WHERE id = ?", (company_id,)).fetchone()
            self.assertEqual(company["next_eligible_at"], next_eligible_at)

    def test_cost_circuit_breaker_disables_discovery_and_logs_alert(self) -> None:
        controls = get_controls(self.db_path)
        self.assertTrue(controls["discovery_enabled"])
        self.assertEqual(controls["outreach_mode"], "DRAFT_ONLY")

        utc_day = datetime.now(timezone.utc).date().isoformat()
        with database(self.db_path) as conn:
            conn.execute(
                "INSERT INTO ai_daily_spend (utc_day, spent_usd, reserved_usd) VALUES (?, 5.05, 0)",
                (utc_day,),
            )

        status = check_cost_circuit_breaker(self.db_path, budget_usd=Decimal("5.00"))
        self.assertTrue(status["tripped"])
        self.assertFalse(status["discovery_enabled"])
        self.assertFalse(get_controls(self.db_path)["discovery_enabled"])

        alerts = list_alerts(self.db_path, unacknowledged_only=True)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["source"], "cost_circuit_breaker")
        self.assertEqual(alerts[0]["severity"], "critical")

    def test_domain_deliverability_pass_and_fail_pauses_outreach(self) -> None:
        update_controls(self.db_path, {"outreach_mode": "AUTO_SEND"})
        upsert_sending_domain(
            self.db_path, "good.example", dkim_selector="s1", sent_count=100, bounce_count=1
        )

        def healthy_dns(name: str) -> list[str]:
            if name == "good.example":
                return ["v=spf1 include:_spf.google.com ~all"]
            if name == "s1._domainkey.good.example":
                return ["v=DKIM1; k=rsa; p=MIIBIjAN"]
            if name == "_dmarc.good.example":
                return ["v=DMARC1; p=quarantine; rua=mailto:dmarc@good.example"]
            return []

        def clean_blacklist(domain: str) -> dict[str, object]:
            return {"domain": domain, "listed": False, "status": "clean", "lists": []}

        ok_report = run_domain_deliverability_checks(
            self.db_path, dns_lookup=healthy_dns, blacklist_check=clean_blacklist
        )
        self.assertTrue(ok_report["all_passed"])
        self.assertFalse(ok_report["outreach_paused"])
        self.assertEqual(get_controls(self.db_path)["outreach_mode"], "AUTO_SEND")

        # Now add a failing domain (missing DMARC + high bounce rate)
        upsert_sending_domain(
            self.db_path, "bad.example", dkim_selector="s1", sent_count=100, bounce_count=8
        )

        def mixed_dns(name: str) -> list[str]:
            if name == "bad.example":
                return ["v=spf1 -all"]
            if name == "s1._domainkey.bad.example":
                return ["v=DKIM1; k=rsa; p=KEY"]
            if name == "_dmarc.bad.example":
                return []
            return healthy_dns(name)

        fail_report = run_domain_deliverability_checks(
            self.db_path, dns_lookup=mixed_dns, blacklist_check=clean_blacklist
        )
        self.assertFalse(fail_report["all_passed"])
        self.assertTrue(fail_report["outreach_paused"])

        controls = get_controls(self.db_path)
        self.assertEqual(controls["outreach_mode"], "PAUSED")
        self.assertIn("missing_or_invalid_dmarc", controls["pause_reason"])
        self.assertIn("bounce_rate_exceeded", controls["pause_reason"])

        alerts = list_alerts(self.db_path, unacknowledged_only=True)
        self.assertEqual(alerts[0]["source"], "domain_health")

    def test_inbox_rotation_cap_enforced_when_live(self) -> None:
        controls = get_controls(self.db_path)
        self.assertFalse(is_inbox_send_allowed(0, controls=controls))  # DRAFT_ONLY
        live_controls = update_controls(self.db_path, {"outreach_mode": "AUTO_SEND"})
        self.assertTrue(is_inbox_send_allowed(24, controls=live_controls, inbox_daily_cap=25))
        self.assertFalse(is_inbox_send_allowed(25, controls=live_controls, inbox_daily_cap=25))
        with self.assertRaises(ValueError):
            is_inbox_send_allowed(0, controls=live_controls, inbox_daily_cap=50)

    def test_legacy_sqlite_migration_adds_safeguard_columns(self) -> None:
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        conn = sqlite3.connect(legacy_path)
        conn.executescript(
            """
            CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL, domain TEXT UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE leads (id INTEGER PRIMARY KEY, company_id INTEGER NOT NULL, contact_name TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', service_interest TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT 'new', qualification TEXT NOT NULL DEFAULT 'pending', qualification_reason TEXT NOT NULL DEFAULT '', do_not_contact INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE evidence (id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, claim TEXT NOT NULL, source_url TEXT NOT NULL, observed_at TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            CREATE TABLE activities (id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, activity_type TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE drafts (id INTEGER PRIMARY KEY, lead_id INTEGER NOT NULL, channel TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending_review', review_note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, reviewed_at TEXT);
            """
        )
        conn.commit()
        conn.close()

        initialize_database(legacy_path)
        with database(legacy_path) as migrated:
            company_cols = {r["name"] for r in migrated.execute("PRAGMA table_info(companies)")}
            lead_cols = {r["name"] for r in migrated.execute("PRAGMA table_info(leads)")}
        self.assertIn("next_eligible_at", company_cols)
        self.assertIn("owner_id", company_cols)
        self.assertIn("next_eligible_at", lead_cols)
        self.assertIn("sequence_status", lead_cols)
        self.assertIn("last_reply_class", lead_cols)

    def test_controls_and_webhook_http_endpoints(self) -> None:
        server = create_dashboard_server(self.db_path, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        headers = {
            "Host": f"127.0.0.1:{server.server_port}",
            "Origin": base,
            "X-LSGTM-CSRF": server.csrf_token,
            "Content-Type": "application/json",
        }
        try:
            with urlopen(f"{base}/api/controls") as resp:
                initial = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(initial["discovery_enabled"])
            self.assertEqual(initial["outreach_mode"], "DRAFT_ONLY")

            req = Request(
                f"{base}/api/controls",
                data=json.dumps({"outreach_mode": "AUTO_SEND", "discovery_enabled": False}).encode("utf-8"),
                headers=headers,
                method="PATCH",
            )
            with urlopen(req) as resp:
                updated = json.loads(resp.read().decode("utf-8"))
            self.assertFalse(updated["discovery_enabled"])
            self.assertEqual(updated["outreach_mode"], "AUTO_SEND")

            bad_req = Request(
                f"{base}/api/controls",
                data=json.dumps({"outreach_mode": "YOLO"}).encode("utf-8"),
                headers=headers,
                method="PATCH",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(bad_req)
            self.assertEqual(ctx.exception.code, 400)

            reply_req = Request(
                f"{base}/api/webhooks/reply",
                data=json.dumps(
                    {
                        "sender_email": "stop@api.example",
                        "subject": "Stop",
                        "body": "Please unsubscribe me",
                    }
                ).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urlopen(reply_req) as resp:
                triage = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(triage["classification"], "UNSUBSCRIBE")
            self.assertTrue(triage["suppressed"])

            with urlopen(f"{base}/api/summary") as resp:
                summary = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(summary["suppressed_count"], 1)
            self.assertIn("controls", summary)
            self.assertIn("budget", summary)
            self.assertIn("alerts", summary)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
