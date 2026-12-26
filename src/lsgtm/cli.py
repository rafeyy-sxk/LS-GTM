from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from lsgtm.db import DatabaseError, initialize_database, resolve_database_target
from lsgtm.repository import (
    add_activity,
    add_company,
    add_evidence,
    add_lead,
    get_lead,
    list_companies,
    list_drafts,
    list_leads,
    set_do_not_contact,
)
from lsgtm.web import create_dashboard_server
from lsgtm.workflow import (
    ALLOWED_STAGES,
    CHANNELS,
    create_outreach_draft,
    qualify_lead,
    review_draft,
    transition_lead,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lsgtm",
        description="LS-GTM lead research, CRM, and approval-gated outreach.",
    )
    parser.add_argument(
        "--db",
        default=None,
        help="Database path or PostgreSQL URL (defaults to DATABASE_URL, then SQLite)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Create the local CRM database")
    serve = commands.add_parser("serve", help="Run the local CRM dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--seed-demo", action="store_true")
    commands.add_parser("seed-demo", help="Load realistic local demo records")
    worker = commands.add_parser("worker", help="Run discovery, send queue, replies, or daily health")
    worker.add_argument("--job", choices=["hourly", "daily", "send", "replies"], default="hourly")

    company = commands.add_parser("company", help="Manage companies")
    company_commands = company.add_subparsers(dest="company_command", required=True)
    company_add = company_commands.add_parser("add")
    company_add.add_argument("--name", required=True)
    company_add.add_argument("--domain", default="")
    company_commands.add_parser("list")

    lead = commands.add_parser("lead", help="Manage leads and evidence")
    lead_commands = lead.add_subparsers(dest="lead_command", required=True)
    lead_add = lead_commands.add_parser("add")
    lead_add.add_argument("--company-id", type=int, required=True)
    lead_add.add_argument("--contact-name", required=True)
    lead_add.add_argument("--role", default="")
    lead_add.add_argument("--service", required=True)
    lead_add.add_argument("--email", default="")
    lead_commands.add_parser("list")
    lead_show = lead_commands.add_parser("show")
    lead_show.add_argument("--id", type=int, required=True)
    lead_evidence = lead_commands.add_parser("evidence")
    lead_evidence.add_argument("--id", type=int, required=True)
    lead_evidence.add_argument("--claim", required=True)
    lead_evidence.add_argument("--source-url", required=True)
    lead_evidence.add_argument("--observed-at", required=True)
    lead_evidence.add_argument("--verified", action="store_true")
    lead_qualify = lead_commands.add_parser("qualify")
    lead_qualify.add_argument("--id", type=int, required=True)
    lead_qualify.add_argument("--result", choices=["qualified", "not_fit"], required=True)
    lead_qualify.add_argument("--reason", required=True)
    lead_stage = lead_commands.add_parser("stage")
    lead_stage.add_argument("--id", type=int, required=True)
    lead_stage.add_argument("--stage", choices=sorted(ALLOWED_STAGES), required=True)
    lead_suppress = lead_commands.add_parser("suppress")
    lead_suppress.add_argument("--id", type=int, required=True)
    lead_suppress.add_argument("--do-not-contact", action="store_true", required=True)

    activity = commands.add_parser("activity", help="Record a local CRM activity")
    activity_add = activity.add_subparsers(dest="activity_command", required=True)
    activity_create = activity_add.add_parser("add")
    activity_create.add_argument("--lead-id", type=int, required=True)
    activity_create.add_argument("--type", required=True)
    activity_create.add_argument("--note", required=True)

    draft = commands.add_parser("draft", help="Create and review outreach drafts")
    draft_commands = draft.add_subparsers(dest="draft_command", required=True)
    draft_create = draft_commands.add_parser("create")
    draft_create.add_argument("--lead-id", type=int, required=True)
    draft_create.add_argument(
        "--channel",
        choices=sorted(CHANNELS),
        required=True,
    )
    draft_create.add_argument(
        "--ollama-model",
        default="",
        help="Optional local Ollama model; draft still requires human review",
    )
    draft_commands.add_parser("list")
    draft_review = draft_commands.add_parser("review")
    draft_review.add_argument("--id", type=int, required=True)
    draft_review.add_argument("--decision", choices=["approved", "rejected"], required=True)
    draft_review.add_argument("--note", default="")
    return parser


def run_command(args: argparse.Namespace) -> object:
    db_path = resolve_database_target(args.db)
    initialize_database(db_path)

    if args.command == "init":
        return {"database": str(db_path), "initialized": True}
    if args.command == "seed-demo":
        from lsgtm.demo import seed_demo_data

        return seed_demo_data(db_path)
    if args.command == "worker":
        from lsgtm.pipeline import run_scheduler_tick

        return run_scheduler_tick(db_path, job=args.job)
    if args.command == "company":
        if args.company_command == "add":
            company_id = add_company(db_path, args.name, args.domain)
            return {"company_id": company_id}
        return list_companies(db_path)
    if args.command == "lead":
        if args.lead_command == "add":
            lead_id = add_lead(
                db_path,
                args.company_id,
                args.contact_name,
                args.role,
                args.service,
                args.email,
            )
            return {"lead_id": lead_id}
        if args.lead_command == "list":
            return list_leads(db_path)
        if args.lead_command == "show":
            return get_lead(db_path, args.id)
        if args.lead_command == "evidence":
            evidence_id = add_evidence(
                db_path,
                args.id,
                args.claim,
                args.source_url,
                args.observed_at,
                args.verified,
            )
            return {"evidence_id": evidence_id, "verified": args.verified}
        if args.lead_command == "qualify":
            qualify_lead(db_path, args.id, args.result, args.reason)
            return {"lead_id": args.id, "qualification": args.result}
        if args.lead_command == "stage":
            transition_lead(db_path, args.id, args.stage)
            return {"lead_id": args.id, "stage": args.stage}
        if args.lead_command == "suppress":
            set_do_not_contact(db_path, args.id, True)
            return {"lead_id": args.id, "do_not_contact": True}
    if args.command == "activity":
        activity_id = add_activity(db_path, args.lead_id, args.type, args.note)
        return {"activity_id": activity_id}
    if args.command == "draft":
        if args.draft_command == "create":
            return create_outreach_draft(
                db_path, args.lead_id, args.channel, args.ollama_model
            )
        if args.draft_command == "list":
            return list_drafts(db_path)
        return review_draft(db_path, args.id, args.decision, args.note)
    raise ValueError(f"Unsupported command: {args.command}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "serve":
        try:
            if getattr(args, "seed_demo", False):
                import os

                os.environ["LSGTM_SEED_DEMO"] = "1"
            server = create_dashboard_server(args.db, args.host, args.port)
        except (ValueError, DatabaseError, sqlite3.Error, OSError) as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
        print(
            f"Local dashboard running at http://127.0.0.1:{server.server_port}",
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    try:
        result = run_command(args)
    except (ValueError, DatabaseError, sqlite3.Error, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 0
