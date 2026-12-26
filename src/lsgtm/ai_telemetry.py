from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from lsgtm.db import DatabaseTarget, database


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _decimal(value: object) -> Decimal:
    return Decimal(str(value or "0")).quantize(Decimal("0.000001"))


class AiTelemetryStore:
    def __init__(self, db_target: DatabaseTarget):
        self.db_target = db_target

    def reserve_attempt(
        self,
        run_id: str,
        task: str,
        provider: str,
        model: str,
        reserved_usd: Decimal,
        daily_budget_usd: Decimal,
    ) -> int | None:
        now = _now()
        utc_day = now.date().isoformat()
        reservation = _decimal(reserved_usd)
        budget = _decimal(daily_budget_usd)
        with database(self.db_target) as connection:
            connection.execute(
                """INSERT INTO ai_daily_spend (utc_day, spent_usd, reserved_usd)
                   VALUES (?, 0, 0) ON CONFLICT(utc_day) DO NOTHING""",
                (utc_day,),
            )
            updated = connection.execute(
                """UPDATE ai_daily_spend
                   SET reserved_usd = reserved_usd + CAST(? AS NUMERIC)
                   WHERE utc_day = ? AND spent_usd + reserved_usd + CAST(? AS NUMERIC) <= CAST(? AS NUMERIC)""",
                (str(reservation), utc_day, str(reservation), str(budget)),
            )
            if updated.rowcount != 1:
                return None
            cursor = connection.execute(
                """INSERT INTO ai_provider_attempts
                   (run_id, task, provider, model, utc_day, status, reserved_usd, created_at)
                   VALUES (?, ?, ?, ?, ?, 'reserved', ?, ?)""",
                (
                    run_id,
                    task,
                    provider,
                    model,
                    utc_day,
                    str(reservation),
                    _timestamp(now),
                ),
            )
            return int(cursor.lastrowid)

    def finish_attempt(
        self,
        attempt_id: int,
        status: str,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        daily_spend_usd: Decimal = Decimal("0"),
        error_code: str = "",
        fallback_reason: str = "",
        retry_at: str | None = None,
        release_reservation: bool = True,
    ) -> None:
        spend = _decimal(daily_spend_usd)
        with database(self.db_target) as connection:
            attempt = connection.execute(
                "SELECT utc_day, reserved_usd FROM ai_provider_attempts WHERE id = ?",
                (attempt_id,),
            ).fetchone()
            if attempt is None:
                raise ValueError(f"AI provider attempt {attempt_id} was not found.")
            connection.execute(
                """UPDATE ai_provider_attempts
                   SET status = ?, input_tokens = ?, output_tokens = ?,
                       daily_spend_usd = ?, error_code = ?, fallback_reason = ?,
                       retry_at = ?, completed_at = ?
                   WHERE id = ?""",
                (
                    status,
                    input_tokens,
                    output_tokens,
                    str(spend),
                    error_code,
                    fallback_reason,
                    retry_at,
                    _timestamp(_now()),
                    attempt_id,
                ),
            )
            reserved = _decimal(attempt["reserved_usd"])
            if release_reservation:
                connection.execute(
                    """UPDATE ai_daily_spend
                       SET reserved_usd = CASE WHEN reserved_usd >= ? THEN reserved_usd - ? ELSE 0 END,
                           spent_usd = spent_usd + ?
                       WHERE utc_day = ?""",
                    (
                        str(reserved),
                        str(reserved),
                        str(spend),
                        attempt["utc_day"],
                    ),
                )

    def provider_in_cooldown(self, provider: str) -> bool:
        with database(self.db_target) as connection:
            row = connection.execute(
                "SELECT cooldown_until FROM ai_provider_state WHERE provider = ?",
                (provider,),
            ).fetchone()
        if row is None or not row["cooldown_until"]:
            return False
        return datetime.fromisoformat(row["cooldown_until"]) > _now()

    def record_provider_failure(
        self, provider: str, error_code: str, cooldown_until: str | None
    ) -> int:
        timestamp = _timestamp(_now())
        with database(self.db_target) as connection:
            connection.execute(
                """INSERT INTO ai_provider_state
                   (provider, consecutive_failures, cooldown_until, last_error_code, updated_at)
                   VALUES (?, 1, ?, ?, ?)
                   ON CONFLICT(provider) DO UPDATE SET
                     consecutive_failures = ai_provider_state.consecutive_failures + 1,
                     cooldown_until = excluded.cooldown_until,
                     last_error_code = excluded.last_error_code,
                     updated_at = excluded.updated_at""",
                (provider, cooldown_until, error_code, timestamp),
            )
            row = connection.execute(
                     "SELECT consecutive_failures FROM ai_provider_state WHERE provider = ?",
                     (provider,),
            ).fetchone()
            return int(row["consecutive_failures"])

    def set_provider_cooldown(self, provider: str, cooldown_until: str) -> None:
        with database(self.db_target) as connection:
            connection.execute(
                     """UPDATE ai_provider_state
                        SET cooldown_until = ?, updated_at = ? WHERE provider = ?""",
                     (cooldown_until, _timestamp(_now()), provider),
            )

    def clear_provider_failure(self, provider: str) -> None:
        with database(self.db_target) as connection:
            connection.execute(
                """INSERT INTO ai_provider_state
                   (provider, consecutive_failures, cooldown_until, last_error_code, updated_at)
                   VALUES (?, 0, NULL, '', ?)
                   ON CONFLICT(provider) DO UPDATE SET
                     consecutive_failures = 0,
                     cooldown_until = NULL,
                     last_error_code = '',
                     updated_at = excluded.updated_at""",
                (provider, _timestamp(_now())),
            )

    def usage_summary(self) -> dict[str, Any]:
        utc_day = _now().date().isoformat()
        with database(self.db_target) as connection:
            totals = connection.execute(
                """SELECT COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COUNT(DISTINCT CASE WHEN status = 'success' THEN run_id END)
                            AS successful_runs,
                          SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END)
                            AS failed_attempts
                   FROM ai_provider_attempts WHERE utc_day = ?""",
                (utc_day,),
            ).fetchone()
            daily_spend = connection.execute(
                "SELECT spent_usd, reserved_usd FROM ai_daily_spend WHERE utc_day = ?",
                (utc_day,),
            ).fetchone()
            providers = connection.execute(
                """SELECT provider, COUNT(*) AS attempts,
                          SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS successes,
                          SUM(input_tokens) AS input_tokens,
                          SUM(output_tokens) AS output_tokens
                   FROM ai_provider_attempts WHERE utc_day = ?
                   GROUP BY provider ORDER BY provider""",
                (utc_day,),
            ).fetchall()
        return {
            "utc_day": utc_day,
            "input_tokens": int(totals["input_tokens"]),
            "output_tokens": int(totals["output_tokens"]),
            "successful_runs": int(totals["successful_runs"]),
            "failed_attempts": int(totals["failed_attempts"] or 0),
            "daily_spend_usd": format(_decimal(daily_spend["spent_usd"] if daily_spend else 0), "f"),
            "reserved_usd": format(_decimal(daily_spend["reserved_usd"] if daily_spend else 0), "f"),
            "providers": [dict(row) for row in providers],
        }
