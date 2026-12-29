from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

from lsgtm.adapters.gmaps_kit_adapter import run_gmaps_scrape
from lsgtm.db import initialize_database, resolve_database_target
from lsgtm.lead_gen import export_leads_csv, load_icp_config, run_contact_lead_batch
from lsgtm.serp_provider import (
    CsvImportProvider,
    discover_ats_candidates,
    resolve_serp_provider,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LS-GTM deterministic contact-lead waterfall CLI")
    parser.add_argument("--config", default="b2b_saas.json", help="Path to ICP JSON config")
    parser.add_argument(
        "--provider",
        choices=("ats_serp", "gmaps", "csv"),
        default="ats_serp",
        help="Discovery provider to use",
    )
    parser.add_argument("--limit", type=int, default=25, help="Requested passing leads count")
    parser.add_argument("--max-credits", type=int, default=None, help="Hard cap on paid enrichment credits")
    parser.add_argument("--dry-run", action="store_true", help="Do not spend paid credits or write DB rows")
    parser.add_argument("--use-email-sleuth", action="store_true", help="Try local email-sleuth CLI before paid APIs")
    parser.add_argument("--csv", dest="csv_path", default="", help="Input CSV path for --provider csv")
    parser.add_argument("--city", default="", help="City for --provider gmaps")
    parser.add_argument("--query", default="", help="Search query override for --provider gmaps")
    parser.add_argument("--depth", type=int, default=5, help="Scrape depth for --provider gmaps")
    parser.add_argument("--auto-start", action="store_true", help="Auto-start local google-maps-scraper-kit engine")
    parser.add_argument("--out", default="", help="Optional output CSV path for passing leads")
    parser.add_argument("--db", default=None, help="Optional database path override")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    serp_resolver: Callable[..., Any] = resolve_serp_provider,
    gmaps_runner: Callable[..., dict[str, Any]] = run_gmaps_scrape,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_icp_config(args.config)

    db_target = None if args.dry_run else resolve_database_target(args.db)
    if db_target is not None:
        initialize_database(db_target)

    warnings: list[str] = []
    if args.provider == "csv":
        if not args.csv_path:
            print("Error: --csv is required when --provider csv is selected.", file=sys.stderr)
            return 2
        candidates = CsvImportProvider().load_file(args.csv_path)
    elif args.provider == "gmaps":
        if not args.city:
            print("Error: --city is required when --provider gmaps is selected.", file=sys.stderr)
            return 2
        query = args.query or " ".join(config.get("industry_keywords") or ["business"])
        gmaps_res = gmaps_runner(
            query,
            city=args.city,
            depth=args.depth,
            auto_start=args.auto_start,
        )
        if gmaps_res.get("warning"):
            warnings.append(str(gmaps_res["warning"]))
        candidates = list(gmaps_res.get("candidates") or [])
    else:
        serp = serp_resolver()
        if serp is None:
            warnings.append("serp_provider_unconfigured")
            candidates = []
        else:
            candidates = discover_ats_candidates(
                serp,
                hiring_roles=[str(r) for r in (config.get("hiring_roles") or [])],
                location=str(config.get("location") or "United States"),
                limit=args.limit,
            )

    summary = run_contact_lead_batch(
        candidates,
        config,
        db_target=db_target,
        requested_limit=args.limit,
        dry_run=args.dry_run,
        use_email_sleuth=args.use_email_sleuth,
        max_credits=args.max_credits,
    )
    summary["provider"] = args.provider
    summary["dry_run"] = bool(args.dry_run)
    summary["warnings"] = sorted(set(warnings + list(summary.get("warnings") or [])))

    if args.out and summary["valid"]:
        export_leads_csv(summary["valid"], Path(args.out))
        summary["output_csv"] = str(args.out)

    printable = {k: v for k, v in summary.items() if k not in ("valid", "rejected")}
    print(json.dumps(printable, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
