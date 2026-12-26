from __future__ import annotations

import json
from datetime import datetime, timezone

from lsgtm.db import DatabaseTarget, database

DEFAULT_PRESETS = [
    {"preset_id": "voice-only", "name": "Voice AI only", "filters": {"services": ["voice_ai"], "min_score": 80}},
    {"preset_id": "infra-pain-us", "name": "Any infra pain, US", "filters": {"signal_types": ["pain", "help_request"], "geography": "US", "min_score": 80}},
    {"preset_id": "funded-startups", "name": "Funded startups", "filters": {"funding": True, "min_score": 80}},
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_presets(db_target: DatabaseTarget) -> list[dict[str, object]]:
    with database(db_target) as connection:
        count = connection.execute("SELECT COUNT(*) FROM filter_presets").fetchone()
        if int(count[0]) == 0:
            for preset in DEFAULT_PRESETS:
                connection.execute(
                    """INSERT INTO filter_presets (preset_id, name, owner_label, filters_json, updated_at)
                       VALUES (?, ?, 'owner', ?, ?)""",
                    (preset["preset_id"], preset["name"], json.dumps(preset["filters"]), _now()),
                )
        rows = connection.execute("SELECT * FROM filter_presets ORDER BY name").fetchall()
    results = []
    for row in rows:
        item = dict(row)
        try:
            item["filters"] = json.loads(str(item.pop("filters_json", "{}")))
        except json.JSONDecodeError:
            item["filters"] = {}
        results.append(item)
    return results


def save_preset(db_target: DatabaseTarget, payload: dict[str, object]) -> dict[str, object]:
    preset_id = str(payload.get("preset_id") or payload.get("name") or "").strip().lower().replace(" ", "-")
    if not preset_id:
        raise ValueError("Preset name is required.")
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO filter_presets (preset_id, name, owner_label, filters_json, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(preset_id) DO UPDATE SET
                 name = excluded.name,
                 owner_label = excluded.owner_label,
                 filters_json = excluded.filters_json,
                 updated_at = excluded.updated_at""",
            (
                preset_id,
                str(payload.get("name") or preset_id),
                str(payload.get("owner_label") or "owner"),
                json.dumps(payload.get("filters") or {}),
                _now(),
            ),
        )
    return next(item for item in ensure_presets(db_target) if item["preset_id"] == preset_id)
