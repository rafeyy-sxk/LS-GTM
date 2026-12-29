from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

VALID_MODES = ("basic", "enhanced", "comprehensive")
SubprocessRunner = Callable[..., subprocess.CompletedProcess[str]]


def find_email_sleuth_binary(which_fn: Callable[[str], str | None] = shutil.which) -> str | None:
    for name in ("es", "email-sleuth"):
        path = which_fn(name)
        if path:
            return path
    return None


def get_email_sleuth_mode(override: str | None = None) -> str:
    raw = (override or os.environ.get("EMAIL_SLEUTH_MODE", "basic")).strip().lower()
    return raw if raw in VALID_MODES else "basic"


def verify_batch_with_email_sleuth(
    contacts: list[dict[str, str]],
    *,
    mode: str | None = None,
    timeout: int = 45,
    which_fn: Callable[[str], str | None] = shutil.which,
    runner: SubprocessRunner = subprocess.run,
) -> dict[str, Any]:
    """Run buyukakyuz/email-sleuth CLI (`es`) on a batch of contacts.

    Each contact dict should contain: first_name, last_name, domain.
    Gracefully falls back with a warning if the binary is absent or SMTP port 25 times out.
    """
    if not contacts:
        return {"ok": True, "warning": "", "results": []}

    binary = find_email_sleuth_binary(which_fn=which_fn)
    if not binary:
        return {
            "ok": False,
            "warning": "email_sleuth_unavailable",
            "results": [],
        }

    selected_mode = get_email_sleuth_mode(mode)
    with tempfile.TemporaryDirectory(prefix="lsgtm_es_") as tmp_dir:
        input_path = Path(tmp_dir) / "contacts.json"
        output_path = Path(tmp_dir) / "results.json"
        input_path.write_text(json.dumps(contacts), encoding="utf-8")
        cmd = [binary, "-m", selected_mode, "-i", str(input_path), "-o", str(output_path)]
        try:
            proc = runner(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "warning": "smtp_port_25_blocked",
                "results": [],
            }
        except OSError:
            return {
                "ok": False,
                "warning": "email_sleuth_unavailable",
                "results": [],
            }

        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}".lower()
        if "port 25" in combined or "connection timed out" in combined or "timeout" in combined:
            if proc.returncode != 0:
                return {
                    "ok": False,
                    "warning": "smtp_port_25_blocked",
                    "results": [],
                }
        if proc.returncode != 0 or not output_path.exists():
            return {
                "ok": False,
                "warning": f"email_sleuth_failed_exit_{proc.returncode}",
                "results": [],
            }
        try:
            raw_results = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {
                "ok": False,
                "warning": "email_sleuth_invalid_output",
                "results": [],
            }

    items = raw_results if isinstance(raw_results, list) else raw_results.get("results", [])
    normalized: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        email = str(item.get("email") or item.get("best_email") or "").strip().lower()
        raw_status = str(item.get("status") or item.get("email_status") or "").strip().lower()
        if raw_status in ("valid", "verified", "deliverable"):
            status = "verified"
        elif raw_status in ("invalid", "undeliverable", "bounced"):
            status = "invalid"
        elif raw_status:
            status = raw_status
        else:
            status = "unknown"
        normalized.append(
            {
                "first_name": str(item.get("first_name") or "").strip(),
                "last_name": str(item.get("last_name") or "").strip(),
                "domain": str(item.get("domain") or "").strip().lower(),
                "email": email,
                "email_status": status,
                "verified_by": f"email_sleuth:{selected_mode}",
                "source": "email_sleuth",
            }
        )
    return {"ok": True, "warning": "", "results": normalized}
