from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any
from urllib.request import Request, urlopen


class AuthError(ValueError):
    pass


def auth_provider() -> str:
    return os.environ.get("AUTH_PROVIDER", "").strip().lower()


def is_hosted() -> bool:
    if os.environ.get("LSGTM_HOSTED", "").strip().lower() in {"1", "true", "yes"}:
        return True
    return bool(os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _b64url_encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def encode_hs256(payload: dict[str, object], secret: str) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}".encode()
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url_encode(signature)}"


def _decode_unverified(token: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Token is malformed.")
    try:
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
    except (ValueError, json.JSONDecodeError) as error:
        raise AuthError("Token is malformed.") from error
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise AuthError("Token is malformed.")
    return header, payload, f"{parts[0]}.{parts[1]}"


def _check_registered_claims(payload: dict[str, Any], *, audience: str = "") -> str:
    now = int(time.time())
    exp = payload.get("exp")
    if isinstance(exp, (int, float)) and int(exp) < now:
        raise AuthError("Token has expired.")
    if audience:
        aud = payload.get("aud")
        allowed = {audience, "authenticated"}
        if isinstance(aud, str) and aud not in allowed:
            raise AuthError("Token audience is invalid.")
        if isinstance(aud, list) and not allowed.intersection(str(item) for item in aud):
            raise AuthError("Token audience is invalid.")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise AuthError("Token is missing a subject.")
    return sub.strip()


def verify_hs256(token: str, secret: str, *, audience: str = "") -> str:
    header, payload, signing_input = _decode_unverified(token)
    if header.get("alg") != "HS256":
        raise AuthError("Token algorithm is not allowed.")
    expected = hmac.new(secret.encode("utf-8"), signing_input.encode(), hashlib.sha256).digest()
    actual = _b64url_decode(token.split(".")[2])
    if not hmac.compare_digest(expected, actual):
        raise AuthError("Token signature is invalid.")
    return _check_registered_claims(payload, audience=audience)


def _fetch_jwks(url: str) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json"})
    with urlopen(request, timeout=8) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise AuthError("JWKS response is invalid.")
    return payload


def verify_jwks(token: str, jwks_url: str, *, audience: str = "") -> str:
    try:
        import jwt
        from jwt import PyJWKClient
    except ImportError as error:
        raise AuthError("PyJWT is required to verify JWKS tokens.") from error
    try:
        client = PyJWKClient(jwks_url)
        signing_key = client.get_signing_key_from_jwt(token)
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=audience or None,
            options={"verify_aud": bool(audience)},
        )
    except Exception as error:
        raise AuthError("Token could not be verified.") from error
    if not isinstance(payload, dict):
        raise AuthError("Token payload is invalid.")
    return _check_registered_claims(payload, audience=audience)


def verify_supabase_token(token: str) -> str:
    secret = os.environ.get("SUPABASE_JWT_SECRET", "").strip()
    supabase_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
    if secret:
        return verify_hs256(token, secret, audience="authenticated")
    if supabase_url:
        return verify_jwks(
            token,
            f"{supabase_url}/auth/v1/.well-known/jwks.json",
            audience="authenticated",
        )
    raise AuthError("Supabase auth is not configured.")


def verify_cognito_token(token: str) -> str:
    region = os.environ.get("AWS_REGION") or os.environ.get("COGNITO_REGION") or ""
    pool = os.environ.get("COGNITO_USER_POOL_ID", "").strip()
    client_id = os.environ.get("COGNITO_APP_CLIENT_ID", "").strip()
    if not region or not pool:
        raise AuthError("Cognito auth is not configured.")
    jwks_url = f"https://cognito-idp.{region}.amazonaws.com/{pool}/.well-known/jwks.json"
    return verify_jwks(token, jwks_url, audience=client_id)


def owner_id_from_authorization(header: str) -> str:
    provider = auth_provider()
    if not provider:
        if is_hosted():
            raise AuthError("AUTH_PROVIDER must be set when hosted.")
        return "local"
    if provider == "local":
        if is_hosted():
            raise AuthError("Local auth is not allowed when hosted.")
        return "local"
    if not header.lower().startswith("bearer "):
        raise AuthError("Authentication required.")
    token = header.split(" ", 1)[1].strip()
    if not token:
        raise AuthError("Authentication required.")
    if provider == "supabase":
        return verify_supabase_token(token)
    if provider == "cognito":
        return verify_cognito_token(token)
    raise AuthError("Unsupported AUTH_PROVIDER.")


def cron_authorized(header: str) -> bool:
    secret = os.environ.get("CRON_SECRET", "").strip()
    if not secret:
        return False
    if not header.lower().startswith("bearer "):
        return False
    provided = header.split(" ", 1)[1].strip()
    return hmac.compare_digest(provided, secret)
