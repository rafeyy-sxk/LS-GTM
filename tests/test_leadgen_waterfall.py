from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lsgtm.adapters.email_sleuth_adapter import verify_batch_with_email_sleuth
from lsgtm.adapters.gmaps_kit_adapter import parse_gmaps_csv, run_gmaps_scrape
from lsgtm.db import database, initialize_database
from lsgtm.email_waterfall import CreditBudget, generate_email_patterns, resolve_verified_email
from lsgtm.lead_gen import load_icp_config, run_contact_lead_batch
from lsgtm.leadgen_cli import main as cli_main
from lsgtm.serp_provider import CandidateRecord, CsvImportProvider, SerpResult, ZenserpProvider, discover_ats_candidates, resolve_serp_provider


class _FakeSerp:
    name = "serper"

    def __init__(self, results: list[SerpResult]):
        self.results = results
        self.queries: list[str] = []

    def search(self, query: str, *, num_results: int = 10) -> list[SerpResult]:
        self.queries.append(query)
        return self.results[:num_results]


class LeadGenWaterfallTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test.sqlite3"
        initialize_database(self.db_path)
        self.config = load_icp_config(Path(__file__).resolve().parents[1] / "b2b_saas.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_contact_leads_table_is_separate_from_buying_signals(self) -> None:
        with database(self.db_path) as conn:
            tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
        self.assertIn("contact_leads", tables)
        self.assertIn("candidate_companies", tables)
        self.assertIn("buying_signals", tables)

    def test_ats_discovery_parses_greenhouse_lever_and_ashby(self) -> None:
        serp = _FakeSerp(
            [
                SerpResult("SDR - Acme", "https://boards.greenhouse.io/acme-cloud/jobs/123", "B2B SaaS"),
                SerpResult("BDR - Beta", "https://jobs.lever.co/beta-saas/abc", "Software as a Service"),
                SerpResult("SDR - Gamma", "https://jobs.ashbyhq.com/gamma-hq/xyz", "B2B SaaS"),
            ]
        )
        found = discover_ats_candidates(serp, hiring_roles=["SDR", "BDR"], location="United States", limit=10)
        self.assertEqual(len(found), 3)
        self.assertEqual(found[0].company, "Acme Cloud")
        self.assertEqual(found[0].source, "ats_serp:serper")

    def test_batch_enforces_exclusions_dedupe_and_honest_count(self) -> None:
        candidates = [
            CandidateRecord(
                company="Good SaaS",
                domain="goodsaas.io",
                location="United States",
                employee_count=25,
                sales_count=2,
                industry_text="B2B SaaS workflow platform",
                contact_name="Jane Doe",
                title="Founder",
                email="jane@goodsaas.io",
                email_status="verified",
                source="csv_import",
                evidence_url="https://goodsaas.io/careers",
            ),
            CandidateRecord(
                company="Good SaaS Dup",
                domain="goodsaas.io",
                location="United States",
                employee_count=25,
                sales_count=2,
                industry_text="B2B SaaS",
                contact_name="Jane Doe",
                title="Founder",
                email="jane@goodsaas.io",
                email_status="verified",
                source="csv_import",
                evidence_url="https://goodsaas.io/careers",
            ),
            CandidateRecord(
                company="MedStaff Recruiting",
                domain="medstaff.com",
                location="United States",
                employee_count=30,
                sales_count=2,
                industry_text="Healthcare staffing and recruiting agency",
                contact_name="Bob Smith",
                title="CEO",
                email="bob@medstaff.com",
                email_status="verified",
                source="csv_import",
                evidence_url="https://medstaff.com/jobs",
            ),
            CandidateRecord(
                company="Big Sales Org",
                domain="bigsales.io",
                location="United States",
                employee_count=35,
                sales_count=12,
                industry_text="B2B SaaS",
                contact_name="Kim Lee",
                title="VP Sales",
                email="kim@bigsales.io",
                email_status="verified",
                source="csv_import",
                evidence_url="https://bigsales.io/jobs",
            ),
            CandidateRecord(
                company="Unverified Co",
                domain="unver.io",
                location="United States",
                employee_count=18,
                sales_count=1,
                industry_text="B2B SaaS",
                contact_name="Sam Pat",
                title="CEO",
                email="sam@unver.io",
                email_status="unverified",
                source="csv_import",
                evidence_url="https://unver.io/jobs",
            ),
        ]
        summary = run_contact_lead_batch(
            candidates,
            self.config,
            db_target=self.db_path,
            requested_limit=200,
            dry_run=False,
        )
        # Never pads: requested 200, only 1 genuinely passed.
        self.assertEqual(summary["requested"], 200)
        self.assertEqual(summary["valid_count"], 1)
        self.assertEqual(summary["rejected_count"], 4)
        self.assertEqual(summary["drop_reasons"]["duplicate"], 1)
        self.assertEqual(summary["drop_reasons"]["excluded_industry"], 1)
        self.assertEqual(summary["drop_reasons"]["sales_team_too_large"], 1)
        self.assertEqual(summary["drop_reasons"]["email_unverified"], 1)

    def test_email_waterfall_stops_on_hunter_and_respects_credit_cap(self) -> None:
        calls: list[str] = []

        def fake_http(method: str, url: str, headers: dict, body: bytes | None, timeout: int):
            calls.append(url)
            if "hunter.io" in url:
                return 200, {"data": {"email": "alex@acme.io", "score": 95, "verification": {"status": "valid"}}}
            if "apollo.io" in url:
                return 200, {"person": {"email": "wrong@acme.io", "email_status": "verified"}}
            return 404, {}

        budget = CreditBudget(max_credits=1)
        res = resolve_verified_email(
            full_name="Alex Rivera",
            domain="acme.io",
            budget=budget,
            hunter_api_key="h_test",
            apollo_api_key="a_test",
            mx_lookup=lambda d: ["aspmx.l.google.com"],
            transport=fake_http,
        )
        self.assertEqual(res["email_status"], "verified")
        self.assertEqual(res["source"], "hunter")
        self.assertEqual(budget.used_credits, 1)
        self.assertFalse(any("apollo.io" in c for c in calls))

        # Second call hits hard credit cap without calling paid APIs
        blocked = resolve_verified_email(
            full_name="Pat Jones",
            domain="beta.io",
            budget=budget,
            hunter_api_key="h_test",
            apollo_api_key="a_test",
            mx_lookup=lambda d: ["aspmx.l.google.com"],
            transport=fake_http,
        )
        self.assertEqual(blocked["email_status"], "credits_exhausted")
        self.assertEqual(len(calls), 1)

    def test_zenserp_provider_and_resolution(self) -> None:
        calls: list[tuple[str, str, dict[str, str]]] = []

        def fake_http(method: str, url: str, headers: dict[str, str], body, timeout: int):
            calls.append((method, url, headers))
            return 200, {
                "organic": [
                    {
                        "title": "SDR - CloudAcme",
                        "url": "https://boards.greenhouse.io/cloudacme/jobs/42",
                        "description": "B2B SaaS startup hiring SDR in US",
                    }
                ]
            }

        provider = resolve_serp_provider(env={"ZENSERP_API_KEY": "z_test"}, transport=fake_http)
        self.assertIsInstance(provider, ZenserpProvider)
        results = provider.search("site:boards.greenhouse.io SDR", num_results=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].source, "zenserp")
        self.assertEqual(calls[0][2]["apikey"], "z_test")

    def test_email_patterns_generated(self) -> None:
        patterns = generate_email_patterns("Jane Doe", "acme.io")
        self.assertIn("jane@acme.io", patterns)
        self.assertIn("jane.doe@acme.io", patterns)

    def test_email_sleuth_happy_path_and_fallbacks(self) -> None:
        # Missing binary fallback
        missing = verify_batch_with_email_sleuth(
            [{"first_name": "Jane", "last_name": "Doe", "domain": "acme.io"}],
            which_fn=lambda _: None,
        )
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["warning"], "email_sleuth_unavailable")

        # Port 25 timeout fallback
        def timeout_runner(*args, **kwargs):
            raise subprocess.TimeoutExpired(cmd=args[0], timeout=1)

        timed_out = verify_batch_with_email_sleuth(
            [{"first_name": "Jane", "last_name": "Doe", "domain": "acme.io"}],
            which_fn=lambda name: "/usr/local/bin/es" if name == "es" else None,
            runner=timeout_runner,
        )
        self.assertFalse(timed_out["ok"])
        self.assertEqual(timed_out["warning"], "smtp_port_25_blocked")

        # Happy path
        def ok_runner(cmd, **kwargs):
            out_path = Path(cmd[cmd.index("-o") + 1])
            out_path.write_text(
                json.dumps([{"first_name": "Jane", "last_name": "Doe", "domain": "acme.io", "email": "jane@acme.io", "status": "valid"}]),
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        ok = verify_batch_with_email_sleuth(
            [{"first_name": "Jane", "last_name": "Doe", "domain": "acme.io"}],
            mode="enhanced",
            which_fn=lambda name: "/usr/local/bin/es" if name == "es" else None,
            runner=ok_runner,
        )
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["results"][0]["email_status"], "verified")
        self.assertEqual(ok["results"][0]["verified_by"], "email_sleuth:enhanced")

    def test_gmaps_kit_csv_parsing_and_cli_routing(self) -> None:
        csv_file = Path(self.tmp.name) / "gmaps.csv"
        csv_file.write_text(
            "name,phone,email,website,category,address,rating,review_count,linkedin\n"
            "Austin SaaS Studio,512-555-0199,hi@austinsaas.io,https://austinsaas.io,Software,\"Austin, TX\",4.9,42,https://linkedin.com/company/austinsaas\n",
            encoding="utf-8",
        )
        parsed = parse_gmaps_csv(csv_file)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].source, "google_maps_kit")
        self.assertEqual(parsed[0].domain, "austinsaas.io")
        self.assertEqual(parsed[0].extra["socials"]["linkedin"], "https://linkedin.com/company/austinsaas")

        def fake_gmaps(query, *, city, depth=5, auto_start=False):
            return {"ok": True, "warning": "", "candidates": parsed}

        with patch("builtins.print") as mock_print:
            rc = cli_main(
                ["--config", str(Path(__file__).resolve().parents[1] / "b2b_saas.json"), "--provider", "gmaps", "--city", "Austin", "--limit", "5", "--dry-run"],
                gmaps_runner=fake_gmaps,
            )
        self.assertEqual(rc, 0)
        payload = json.loads(mock_print.call_args[0][0])
        self.assertEqual(payload["provider"], "gmaps")
        self.assertTrue(payload["dry_run"])

    def test_csv_import_provider_and_cli(self) -> None:
        csv_in = Path(self.tmp.name) / "apollo.csv"
        csv_out = Path(self.tmp.name) / "out.csv"
        csv_in.write_text(
            "Company,Website,First Name,Last Name,Title,Email,Email Status,Location,# Employees,Sales Team Size,Industry,Evidence URL\n"
            "Acme SaaS,https://acmesaas.io,Alice,Chen,CEO,alice@acmesaas.io,verified,United States,22,2,B2B SaaS,https://acmesaas.io/jobs/sdr\n",
            encoding="utf-8",
        )
        rows = CsvImportProvider().load_file(csv_in)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].contact_name, "Alice Chen")

        rc = cli_main(
            [
                "--config",
                str(Path(__file__).resolve().parents[1] / "b2b_saas.json"),
                "--provider",
                "csv",
                "--csv",
                str(csv_in),
                "--limit",
                "25",
                "--dry-run",
                "--out",
                str(csv_out),
            ]
        )
        self.assertEqual(rc, 0)
        self.assertTrue(csv_out.exists())
        self.assertIn("alice@acmesaas.io", csv_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
