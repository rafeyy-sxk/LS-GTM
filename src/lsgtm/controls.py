from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from lsgtm.db import DatabaseTarget, database

OUTREACH_MODES = ("DRAFT_ONLY", "AUTO_SEND", "PAUSED")
ALERT_SEVERITIES = ("info", "warning", "critical")
DEFAULT_DISCOVERY_DAILY_TARGET = 1000
DEFAULT_SENDS_PER_INBOX_MIN = 25
DEFAULT_SENDS_PER_INBOX_MAX = 30
DEFAULT_REAUDIT_COOLDOWN_DAYS = 75
DEFAULT_DAILY_API_BUDGET_USD = Decimal("5.00")
DEFAULT_MAX_BOUNCE_RATE = Decimal("0.03")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_decimal(value: object, name: str, *, min_value: Decimal = Decimal(0)) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{name} must be a valid number.") from error
    if not parsed.is_finite() or parsed < min_value:
        raise ValueError(f"{name} must be at least {min_value}.")
    return parsed


def _env_decimal(name: str, default: Decimal) -> Decimal:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return _parse_decimal(raw, name)


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a whole number.") from error
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return value


def _serialize_controls(row: Any) -> dict[str, object]:
    return {
        "discovery_enabled": bool(row["discovery_enabled"]),
        "discovery_daily_target": int(row["discovery_daily_target"]),
        "outreach_mode": str(row["outreach_mode"]),
        "sends_per_inbox_min": int(row["sends_per_inbox_min"]),
        "sends_per_inbox_max": int(row["sends_per_inbox_max"]),
        "reaudit_cooldown_days": int(row["reaudit_cooldown_days"]),
        "daily_api_budget_usd": float(Decimal(str(row["daily_api_budget_usd"]))),
        "max_bounce_rate": float(Decimal(str(row["max_bounce_rate"]))),
        "pause_reason": str(row["pause_reason"] or ""),
        "updated_at": str(row["updated_at"]),
    }


def _ensure_controls_row(connection: Any) -> None:
    existing = connection.execute("SELECT id FROM system_controls WHERE id = 1").fetchone()
    if existing is not None:
        return
    cooldown_days = _env_int("REAUDIT_COOLDOWN_DAYS", DEFAULT_REAUDIT_COOLDOWN_DAYS, minimum=1)
    budget_usd = _env_decimal("DAILY_API_BUDGET_USD", DEFAULT_DAILY_API_BUDGET_USD)
    max_bounce_rate = _env_decimal("MAX_BOUNCE_RATE", DEFAULT_MAX_BOUNCE_RATE)
    connection.execute(
        """INSERT INTO system_controls (
               id, discovery_enabled, discovery_daily_target, outreach_mode,
               sends_per_inbox_min, sends_per_inbox_max, reaudit_cooldown_days,
               daily_api_budget_usd, max_bounce_rate, pause_reason, updated_at
           ) VALUES (1, ?, ?, 'DRAFT_ONLY', ?, ?, ?, ?, ?, '', ?)""",
        (
            True,
            DEFAULT_DISCOVERY_DAILY_TARGET,
            DEFAULT_SENDS_PER_INBOX_MIN,
            DEFAULT_SENDS_PER_INBOX_MAX,
            cooldown_days,
            str(budget_usd),
            str(max_bounce_rate),
            _now_iso(),
        ),
    )


def get_controls(db_target: DatabaseTarget) -> dict[str, object]:
    with database(db_target) as connection:
        _ensure_controls_row(connection)
        row = connection.execute("SELECT * FROM system_controls WHERE id = 1").fetchone()
        return _serialize_controls(row)


def update_controls(db_target: DatabaseTarget, updates: dict[str, object]) -> dict[str, object]:
    allowed_fields = {
        "discovery_enabled",
        "discovery_daily_target",
        "outreach_mode",
        "sends_per_inbox_min",
        "sends_per_inbox_max",
        "reaudit_cooldown_days",
        "daily_api_budget_usd",
        "max_bounce_rate",
        "pause_reason",
    }
    unknown = set(updates.keys()) - allowed_fields
    if unknown:
        raise ValueError(f"Unknown control field(s): {', '.join(sorted(unknown))}.")

    with database(db_target) as connection:
        _ensure_controls_row(connection)
        current = _serialize_controls(
            connection.execute("SELECT * FROM system_controls WHERE id = 1").fetchone()
        )

        discovery_enabled = current["discovery_enabled"]
        if "discovery_enabled" in updates:
            value = updates["discovery_enabled"]
            if not isinstance(value, bool):
                raise ValueError("discovery_enabled must be true or false.")
            discovery_enabled = value

        discovery_daily_target = int(current["discovery_daily_target"])
        if "discovery_daily_target" in updates:
            value = updates["discovery_daily_target"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("discovery_daily_target must be a positive whole number.")
            discovery_daily_target = value

        outreach_mode = str(current["outreach_mode"])
        if "outreach_mode" in updates:
            value = updates["outreach_mode"]
            if not isinstance(value, str) or value not in OUTREACH_MODES:
                raise ValueError(
                    f"outreach_mode must be one of: {', '.join(OUTREACH_MODES)}."
                )
            outreach_mode = value

        sends_min = int(current["sends_per_inbox_min"])
        sends_max = int(current["sends_per_inbox_max"])
        if "sends_per_inbox_min" in updates:
            value = updates["sends_per_inbox_min"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("sends_per_inbox_min must be a positive whole number.")
            sends_min = value
        if "sends_per_inbox_max" in updates:
            value = updates["sends_per_inbox_max"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("sends_per_inbox_max must be a positive whole number.")
            sends_max = value
        if sends_min > sends_max:
            raise ValueError("sends_per_inbox_min cannot exceed sends_per_inbox_max.")

        cooldown_days = int(current["reaudit_cooldown_days"])
        if "reaudit_cooldown_days" in updates:
            value = updates["reaudit_cooldown_days"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("reaudit_cooldown_days must be a positive whole number.")
            cooldown_days = value

        budget_usd = Decimal(str(current["daily_api_budget_usd"]))
        if "daily_api_budget_usd" in updates:
            budget_usd = _parse_decimal(updates["daily_api_budget_usd"], "daily_api_budget_usd")

        max_bounce_rate = Decimal(str(current["max_bounce_rate"]))
        if "max_bounce_rate" in updates:
            max_bounce_rate = _parse_decimal(updates["max_bounce_rate"], "max_bounce_rate")
            if max_bounce_rate > Decimal(1):
                raise ValueError("max_bounce_rate must be between 0 and 1.")

        pause_reason = str(current["pause_reason"])
        if "pause_reason" in updates:
            value = updates["pause_reason"]
            if not isinstance(value, str):
                raise ValueError("pause_reason must be text.")
            pause_reason = value.strip()
        elif "outreach_mode" in updates and outreach_mode != "PAUSED":
            pause_reason = ""

        connection.execute(
            """UPDATE system_controls
               SET discovery_enabled = ?,
                   discovery_daily_target = ?,
                   outreach_mode = ?,
                   sends_per_inbox_min = ?,
                   sends_per_inbox_max = ?,
                   reaudit_cooldown_days = ?,
                   daily_api_budget_usd = ?,
                   max_bounce_rate = ?,
                   pause_reason = ?,
                   updated_at = ?
               WHERE id = 1""",
            (
                discovery_enabled,
                discovery_daily_target,
                outreach_mode,
                sends_min,
                sends_max,
                cooldown_days,
                str(budget_usd),
                str(max_bounce_rate),
                pause_reason,
                _now_iso(),
            ),
        )
        row = connection.execute("SELECT * FROM system_controls WHERE id = 1").fetchone()
        return _serialize_controls(row)


def log_alert(
    db_target: DatabaseTarget,
    source: str,
    message: str,
    *,
    severity: str = "warning",
    details: dict[str, object] | None = None,
) -> int:
    if severity not in ALERT_SEVERITIES:
        raise ValueError(f"Alert severity must be one of: {', '.join(ALERT_SEVERITIES)}.")
    if not source.strip() or not message.strip():
        raise ValueError("Alert source and message are required.")
    with database(db_target) as connection:
        cursor = connection.execute(
            """INSERT INTO system_alerts (severity, source, message, details_json, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                severity,
                source.strip(),
                message.strip(),
                json.dumps(details or {}, ensure_ascii=True),
                _now_iso(),
            ),
        )
        return int(cursor.lastrowid)


def list_alerts(
    db_target: DatabaseTarget,
    *,
    unacknowledged_only: bool = False,
    limit: int = 50,
) -> list[dict[str, object]]:
    bounded_limit = min(max(limit, 1), 200)
    with database(db_target) as connection:
        if unacknowledged_only:
            rows = connection.execute(
                """SELECT * FROM system_alerts
                   WHERE acknowledged = ?
                   ORDER BY id DESC LIMIT ?""",
                (False, bounded_limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM system_alerts ORDER BY id DESC LIMIT ?",
                (bounded_limit,),
            ).fetchall()
    results: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        item["acknowledged"] = bool(item["acknowledged"])
        try:
            item["details"] = json.loads(str(item.pop("details_json", "{}") or "{}"))
        except json.JSONDecodeError:
            item["details"] = {}
        results.append(item)
    return results


def is_inbox_send_allowed(
    sent_today: int,
    *,
    controls: dict[str, object],
    inbox_daily_cap: int | None = None,
) -> bool:
    if controls.get("outreach_mode") != "AUTO_SEND":
        return False
    cap_min = int(controls.get("sends_per_inbox_min", DEFAULT_SENDS_PER_INBOX_MIN))
    cap_max = int(controls.get("sends_per_inbox_max", DEFAULT_SENDS_PER_INBOX_MAX))
    effective_cap = cap_max if inbox_daily_cap is None else inbox_daily_cap
    if effective_cap < cap_min or effective_cap > cap_max:
        raise ValueError(
            f"Inbox daily cap must stay within {cap_min}-{cap_max} sends/inbox/day."
        )
    return sent_today < effective_cap
