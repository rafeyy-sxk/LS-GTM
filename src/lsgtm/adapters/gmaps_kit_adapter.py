from __future__ import annotations

import csv
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from lsgtm.serp_provider import CandidateRecord, normalize_domain

SubprocessRunner = Callable[..., subprocess.CompletedProcess[str]]


def get_gmaps_kit_path(override: str | Path | None = None) -> Path:
    raw = str(override or os.environ.get("GMAPS_KIT_PATH", "./vendor/google-maps-scraper-kit")).strip()
    return Path(raw)


def check_gmaps_engine_status(
    kit_path: Path,
    *,
    python_bin: str = sys.executable,
    runner: SubprocessRunner = subprocess.run,
) -> bool:
    script = kit_path / "scripts" / "engine.py"
    if not script.exists():
        return False
    proc = runner(
        [python_bin, str(script), "status"],
        cwd=str(kit_path),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return proc.returncode == 0


def start_gmaps_engine(
    kit_path: Path,
    *,
    python_bin: str = sys.executable,
    runner: SubprocessRunner = subprocess.run,
) -> bool:
    script = kit_path / "scripts" / "engine.py"
    if not script.exists():
        return False
    proc = runner(
        [python_bin, str(script), "start"],
        cwd=str(kit_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return proc.returncode == 0


def parse_gmaps_csv(csv_path: Path) -> list[CandidateRecord]:
    if not csv_path.exists():
        return []
    records: list[CandidateRecord] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            lowered = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            name = lowered.get("name") or lowered.get("title") or ""
            website = lowered.get("website") or lowered.get("url") or ""
            domain = normalize_domain(website)
            email = (lowered.get("email") or lowered.get("emails") or "").split(",")[0].strip().lower()
            phone = lowered.get("phone") or ""
            category = lowered.get("category") or lowered.get("categories") or ""
            address = lowered.get("address") or ""
            linkedin = lowered.get("linkedin") or ""
            socials = {
                key: lowered[key]
                for key in ("linkedin", "instagram", "facebook", "tiktok", "youtube", "x", "twitter")
                if lowered.get(key)
            }
            records.append(
                CandidateRecord(
                    company=name or domain or "Unknown",
                    domain=domain,
                    website=website,
                    location=address,
                    industry_text=category,
                    linkedin_url=linkedin,
                    email=email,
                    email_status="unverified" if email else "missing",
                    phone=phone,
                    source="google_maps_kit",
                    evidence_url=website or lowered.get("maps_url") or "",
                    extra={
                        "category": category,
                        "rating": lowered.get("rating", ""),
                        "review_count": lowered.get("review_count") or lowered.get("reviews", ""),
                        "socials": socials,
                    },
                )
            )
    return records


def run_gmaps_scrape(
    query: str,
    *,
    city: str,
    depth: int = 5,
    tech: bool = False,
    no_website: bool = False,
    grid: int | None = None,
    auto_start: bool = False,
    kit_path: Path | None = None,
    python_bin: str = sys.executable,
    runner: SubprocessRunner = subprocess.run,
) -> dict[str, Any]:
    root = kit_path or get_gmaps_kit_path()
    scrape_script = root / "scripts" / "scrape.py"
    if not scrape_script.exists():
        return {"ok": False, "warning": "gmaps_kit_unavailable", "candidates": []}

    running = check_gmaps_engine_status(root, python_bin=python_bin, runner=runner)
    if not running and auto_start:
        running = start_gmaps_engine(root, python_bin=python_bin, runner=runner)
    if not running:
        return {"ok": False, "warning": "gmaps_engine_not_running", "candidates": []}

    cmd = [python_bin, str(scrape_script), query, "--city", city, "--depth", str(depth)]
    if tech:
        cmd.append("--tech")
    if no_website:
        cmd.append("--no-website")
    if grid is not None:
        cmd.extend(["--grid", str(grid)])

    proc = runner(cmd, cwd=str(root), capture_output=True, text=True, timeout=300, check=False)
    if proc.returncode != 0:
        return {"ok": False, "warning": f"gmaps_scrape_failed_exit_{proc.returncode}", "candidates": []}

    output_csv: Path | None = None
    for line in (proc.stdout or "").splitlines():
        candidate = line.strip()
        if candidate.endswith(".csv") and Path(candidate).exists():
            output_csv = Path(candidate)
    if output_csv is None:
        csv_files = sorted(root.glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
        output_csv = csv_files[0] if csv_files else None

    if output_csv is None:
        return {"ok": True, "warning": "gmaps_no_csv_output", "candidates": []}
    return {"ok": True, "warning": "", "csv_path": str(output_csv), "candidates": parse_gmaps_csv(output_csv)}
