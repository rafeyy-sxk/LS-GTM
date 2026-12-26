#!/usr/bin/env python3
"""Write hosted dashboard config from Amplify environment variables."""

from __future__ import annotations

import json
import os
from pathlib import Path


def main() -> None:
    outputs_path = Path("amplify_outputs.json")
    api_base = os.environ.get("LSGTM_API_URL", "").rstrip("/")
    region = os.environ.get("AWS_REGION") or os.environ.get("COGNITO_REGION") or ""
    client_id = os.environ.get("COGNITO_APP_CLIENT_ID", "")
    pool_id = os.environ.get("COGNITO_USER_POOL_ID", "")
    if outputs_path.exists():
        payload = json.loads(outputs_path.read_text(encoding="utf-8"))
        custom = payload.get("custom") or {}
        api_base = str(custom.get("apiUrl") or api_base).rstrip("/")
        client_id = str(custom.get("userPoolClientId") or client_id)
        pool_id = str(custom.get("userPoolId") or pool_id)
        auth = payload.get("auth") or {}
        region = str(auth.get("aws_region") or region)
    config = {
        "apiBase": api_base,
        "authMode": "cognito" if client_id else "local",
        "cognitoRegion": region,
        "cognitoClientId": client_id,
        "cognitoUserPoolId": pool_id,
    }
    target = Path("src/lsgtm/static/config.js")
    target.write_text(
        "window.LSGTM_CONFIG = " + json.dumps(config, indent=2) + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
