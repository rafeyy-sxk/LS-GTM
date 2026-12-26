from __future__ import annotations

import json
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database

DEFAULT_MOTIONS = [
    {
        "motion_id": "pain-helpful",
        "name": "Pain post to call",
        "signal_type": "pain",
        "steps": [
            "Draft a public helpful reply using the proof list",
            "Draft a DM",
            "Draft an email",
            "Prepare a call brief",
        ],
    },
    {
        "motion_id": "hiring-pitch",
        "name": "Hiring post pitch",
        "signal_type": "hiring",
        "steps": [
            "Draft an application-style pitch with proof and the guarantee",
            "Prepare a call brief",
        ],
    },
    {
        "motion_id": "rfp-proposal",
        "name": "RFP proposal",
        "signal_type": "rfp",
        "steps": ["Draft a proposal outline with proof, benchmark, price, and guarantee"],
    },
    {
        "motion_id": "relationship",
        "name": "Relationship connect",
        "signal_type": "relationship",
        "steps": [
            "Draft a helpful public comment",
            "Draft a value-first note",
        ],
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_motions(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        count = connection.execute("SELECT COUNT(*) FROM motions").fetchone()
        if int(count[0]) == 0:
            for motion in DEFAULT_MOTIONS:
                connection.execute(
                    "INSERT INTO motions (motion_id, name, signal_type, steps_json, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (motion["motion_id"], motion["name"], motion["signal_type"], json.dumps(motion["steps"]), _now()),
                )
        rows = connection.execute("SELECT * FROM motions ORDER BY name").fetchall()
    results = []
    for row in rows:
        item = dict(row)
        try:
            item["steps"] = json.loads(str(item.pop("steps_json", "[]")))
        except json.JSONDecodeError:
            item["steps"] = []
        results.append(item)
    return results


def motion_for_signal(db_target: DatabaseTarget, signal_type: str, *, relationship: bool = False) -> dict[str, object]:
    motions = ensure_motions(db_target)
    wanted = "relationship" if relationship else signal_type
    for motion in motions:
        if motion["signal_type"] == wanted:
            return motion
    return motions[0]
