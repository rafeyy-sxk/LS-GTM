from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database
from lsgtm.dossier import list_dossier_evidence
from lsgtm.repository import get_lead


def qualify_threshold() -> int:
    raw = os.environ.get("QUALIFY_SCORE_THRESHOLD", "80").strip()
    try:
        value = int(raw)
    except ValueError:
        return 80
    return min(max(value, 50), 95)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def score_lead(db_target: DatabaseTarget, lead_id: int) -> dict[str, object]:
    lead = get_lead(db_target, lead_id)
    with database(db_target) as connection:
        signal = connection.execute(
            "SELECT * FROM intent_signals WHERE lead_id = ? ORDER BY id DESC",
            (lead_id,),
        ).fetchone()
        people = connection.execute(
            "SELECT COUNT(*) FROM dossier_people WHERE lead_id = ?",
            (lead_id,),
        ).fetchone()
    evidence = list_dossier_evidence(db_target, lead_id)
    signal = dict(signal) if signal else {}
    intent = 0
    if signal:
        intent = 18
        posted = str(signal.get("posted_at") or "")
        if posted:
            intent += 5
        if signal.get("compensation"):
            intent += 2
    fit = min(20, int(signal.get("fit_score") or 0) // 5)
    remote = 8 if signal.get("work_mode") not in {"", None} else 4
    sourced = [item for item in evidence if item.get("source_url")]
    evidence_score = min(24, len(sourced) * 4 + (6 if any(item["category"] not in {"hiring", "relationship"} for item in sourced) else 0))
    pay = 4
    if signal.get("compensation"):
        pay += 4
    if any(item["category"] == "funding" for item in sourced):
        pay += 2
    pay = min(10, pay)
    reach = 0
    if int(people[0]) > 0:
        reach += 6
    if lead.get("email"):
        reach += 4
    reach = min(10, reach)
    recency = 6 if signal.get("posted_at") else 2
    total = min(100, intent + fit + remote + evidence_score + pay + reach + recency)
    proof_strength = min(100, len(sourced) * 15 + (20 if any(int(item.get("confidence") or 0) >= 75 for item in sourced) else 0))
    if total >= 80 and proof_strength >= 60 and reach >= 6:
        close_band = "High"
    elif total >= 60:
        close_band = "Medium"
    else:
        close_band = "Low"
    threshold = qualify_threshold()
    qualified = total >= threshold
    breakdown = {
        "intent": intent,
        "service_fit": fit,
        "work_mode": remote,
        "evidence": evidence_score,
        "ability_to_pay": pay,
        "reachability": reach,
        "recency": recency,
        "proof_strength": proof_strength,
        "close_likelihood": close_band,
        "close_note": "Estimate only. Not a certainty.",
        "total": total,
        "threshold": threshold,
    }
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO win_scores (lead_id, score, qualified, breakdown_json, threshold, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(lead_id) DO UPDATE SET
                 score = excluded.score,
                 qualified = excluded.qualified,
                 breakdown_json = excluded.breakdown_json,
                 threshold = excluded.threshold,
                 updated_at = excluded.updated_at""",
            (lead_id, total, qualified, json.dumps(breakdown), threshold, _now()),
        )
        connection.execute(
            "UPDATE leads SET qualification = ?, qualification_reason = ?, updated_at = ? WHERE id = ?",
            (
                "qualified" if qualified else "pending",
                f"Win score {total}/{threshold}",
                _now(),
                lead_id,
            ),
        )
    return {
        "lead_id": lead_id,
        "score": total,
        "qualified": qualified,
        "proof_strength": proof_strength,
        "close_likelihood": close_band,
        "breakdown": breakdown,
    }


def list_qualified_leads(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        rows = connection.execute(
            """SELECT leads.*, win_scores.score, win_scores.breakdown_json, companies.name AS company_name,
                      companies.domain AS company_domain,
                      (SELECT intent_signals.source FROM intent_signals
                       WHERE intent_signals.lead_id = leads.id
                       ORDER BY intent_signals.id DESC LIMIT 1) AS source,
                      (SELECT intent_signals.source_url FROM intent_signals
                       WHERE intent_signals.lead_id = leads.id
                       ORDER BY intent_signals.id DESC LIMIT 1) AS source_url
               FROM win_scores
               JOIN leads ON leads.id = win_scores.lead_id
               JOIN companies ON companies.id = leads.company_id
               WHERE win_scores.qualified = ?
               ORDER BY win_scores.score DESC""",
            (True,),
        ).fetchall()
    results = []
    for row in rows:
        item = dict(row)
        try:
            item["breakdown"] = json.loads(str(item.pop("breakdown_json", "{}")))
        except json.JSONDecodeError:
            item["breakdown"] = {}
        results.append(item)
    return results
