from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for candidate in (HERE / "_lib", HERE.parents[1] / "src"):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from lsgtm.db import initialize_database, resolve_database_target
from lsgtm.web import DashboardHandler

_INITIALIZED_TARGET = None


class handler(DashboardHandler):
    """Stateless Vercel entry. Each invocation opens its own DB connection."""

    def setup(self) -> None:
        super().setup()
        self.server.hosted = True
        self.server.csrf_token = "hosted"
        self.server.server_port = 443
        if not getattr(self.server, "db_path", None):
            self.server.db_path = resolve_database_target()
        global _INITIALIZED_TARGET
        target_key = str(self.server.db_path)
        if _INITIALIZED_TARGET != target_key:
            initialize_database(self.server.db_path)
            _INITIALIZED_TARGET = target_key
