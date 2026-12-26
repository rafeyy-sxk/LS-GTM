from __future__ import annotations

import hmac
import os
from hashlib import sha256


def webhook_secret() -> str:
    return os.environ.get("WEBHOOK_SECRET", "").strip()


def sign_webhook_body(body: bytes, secret: str | None = None) -> str:
    key = (secret if secret is not None else webhook_secret()).encode("utf-8")
    return hmac.new(key, body, sha256).hexdigest()


def webhook_authorized(
    *,
    provided_secret: str = "",
    provided_signature: str = "",
    body: bytes = b"",
    require_configured: bool = False,
) -> bool:
    expected = webhook_secret()
    if not expected:
        return not require_configured
    if provided_secret and hmac.compare_digest(provided_secret, expected):
        return True
    if provided_signature:
        digest = sign_webhook_body(body, expected)
        candidate = provided_signature.strip().lower().removeprefix("sha256=")
        return hmac.compare_digest(candidate, digest)
    return False
