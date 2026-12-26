from __future__ import annotations

from typing import Any

from lsgtm.db import initialize_database, resolve_database_target
from lsgtm.pipeline import run_scheduler_tick


def handler(event: dict[str, Any], context: Any = None, *, db_target: object | None = None) -> dict[str, object]:
    resolved = resolve_database_target(db_target)  # type: ignore[arg-type]
    initialize_database(resolved)
    job = "hourly"
    if isinstance(event, dict):
        job = str(event.get("job") or event.get("detail", {}).get("job") or "hourly")
        resources = event.get("resources")
        if isinstance(resources, list) and resources:
            joined = " ".join(str(item) for item in resources).lower()
            if "daily" in joined:
                job = "daily"
            elif "send" in joined:
                job = "send"
    result = run_scheduler_tick(resolved, job=job, owner_id="local")
    return {"ok": True, "result": result}
