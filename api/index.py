from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from lsgtm.db import initialize_database, resolve_database_target
from lsgtm.web import DashboardHandler


class handler(DashboardHandler):
    """Stateless Vercel entry. Each invocation opens its own DB connection."""

    def setup(self) -> None:
        super().setup()
        self.server.hosted = True
        self.server.csrf_token = "hosted"
        self.server.server_port = 443
        if not getattr(self.server, "db_path", None):
            self.server.db_path = resolve_database_target()
            initialize_database(self.server.db_path)
