from __future__ import annotations

import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lsgtm.db import DatabaseTarget, database
from lsgtm.secrets import delete_secret, get_json_secret, put_json_secret

UPWORK_AUTHORIZE_URL = "https://www.upwork.com/ab/account-security/oauth2/authorize"
UPWORK_TOKEN_URL = "https://www.upwork.com/api/v3/oauth2/token"
UPWORK_GRAPHQL_URL = "https://api.upwork.com/graphql"

PROFILE_QUERY = """
query CurrentUserProfile {
  user {
    id
    name
    nid
    profile {
      title
      skills { name }
    }
  }
}
"""

JOB_SEARCH_QUERY = """
query MarketplaceJobSearch($query: String, $limit: Int) {
  marketplaceJobPostings(
    marketPlaceJobFilter: { searchExpression_eq: $query }
    searchType: USER_JOBS_SEARCH
    pagination: { first: $limit }
  ) {
    edges {
      node {
        id
        title
        description
        createdDateTime
        client {
          location { country }
        }
        amount { displayValue }
        skills { name }
      }
    }
  }
}
"""

Transport = Callable[[str, str, dict[str, str], Optional[bytes], int], tuple[int, dict[str, object]]]
TokenRefWriter = Callable[[str, dict[str, object]], tuple[str, str]]


@dataclass(frozen=True)
class UpworkConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    timeout_seconds: int = 15

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now().isoformat()


def load_upwork_config() -> UpworkConfig:
    return UpworkConfig(
        client_id=os.environ.get("UPWORK_CLIENT_ID", "").strip(),
        client_secret=os.environ.get("UPWORK_CLIENT_SECRET", "").strip(),
        redirect_uri=os.environ.get("UPWORK_REDIRECT_URI", "").strip(),
    )


def _http_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: int,
) -> tuple[int, dict[str, object]]:
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            parsed = json.loads(raw) if raw else {}
            return int(response.status), parsed if isinstance(parsed, dict) else {}
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"error": "upwork_http_error"}
        return int(error.code), parsed if isinstance(parsed, dict) else {}
    except (URLError, TimeoutError, OSError):
        return 503, {"error": "upwork_network_unavailable"}


def _token_ref(owner_id: str) -> str:
    return f"lsgtm/upwork/{owner_id}/tokens"


def _default_token_ref_writer(owner_id: str, token_payload: dict[str, object]) -> tuple[str, str]:
    # Persist tokens in the secret store only. SQL keeps opaque references.
    ref = _token_ref(owner_id)
    put_json_secret(
        ref,
        {
            "access_token": str(token_payload.get("access_token") or ""),
            "refresh_token": str(token_payload.get("refresh_token") or ""),
        },
    )
    has_access = bool(token_payload.get("access_token"))
    has_refresh = bool(token_payload.get("refresh_token"))
    return (
        f"{ref}#access_token" if has_access else "",
        f"{ref}#refresh_token" if has_refresh else "",
    )


def load_upwork_access_token(owner_id: str) -> str:
    payload = get_json_secret(_token_ref(owner_id))
    return str(payload.get("access_token") or "")


def _validate_owner_id(owner_id: str) -> str:
    clean = owner_id.strip()
    if not clean:
        raise ValueError("owner_id is required.")
    return clean


def _sanitize_profile(row: dict[str, object], *, configured: bool) -> dict[str, object]:
    skills_raw = str(row.get("skills_json") or "[]")
    try:
        skills = json.loads(skills_raw)
    except json.JSONDecodeError:
        skills = []
    return {
        "owner_id": row["owner_id"],
        "status": row["status"],
        "configured": configured,
        "upwork_user_id": row["upwork_user_id"],
        "display_name": row["display_name"],
        "profile_url": row["profile_url"],
        "title": row["title"],
        "skills": skills if isinstance(skills, list) else [],
        "token_expires_at": row["token_expires_at"],
        "has_access_token": bool(row.get("access_token_ref")),
        "last_error": row["last_error"],
        "last_synced_at": row["last_synced_at"],
        "updated_at": row["updated_at"],
    }


def get_upwork_status(
    db_target: DatabaseTarget, owner_id: str, *, config: UpworkConfig | None = None
) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    cfg = config or load_upwork_config()
    with database(db_target) as connection:
        row = connection.execute(
            "SELECT * FROM upwork_profiles WHERE owner_id = ?", (clean_owner,)
        ).fetchone()
    if row is None:
        return {
            "owner_id": clean_owner,
            "status": "disconnected",
            "configured": cfg.is_configured,
            "upwork_user_id": "",
            "display_name": "",
            "profile_url": "",
            "title": "",
            "skills": [],
            "token_expires_at": None,
            "has_access_token": False,
            "last_error": "",
            "last_synced_at": None,
            "updated_at": None,
        }
    return _sanitize_profile(dict(row), configured=cfg.is_configured)


def build_authorization_url(
    db_target: DatabaseTarget,
    owner_id: str,
    *,
    config: UpworkConfig | None = None,
) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    cfg = config or load_upwork_config()
    if not cfg.is_configured:
        raise ValueError(
            "Upwork OAuth is not configured. Set UPWORK_CLIENT_ID, UPWORK_CLIENT_SECRET, and UPWORK_REDIRECT_URI."
        )
    state = secrets.token_urlsafe(32)
    timestamp = _now_iso()
    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO upwork_profiles (owner_id, oauth_state, status, last_error, created_at, updated_at)
               VALUES (?, ?, 'pending_oauth', '', ?, ?)
               ON CONFLICT(owner_id) DO UPDATE SET
                   oauth_state = excluded.oauth_state,
                   status = 'pending_oauth',
                   last_error = '',
                   updated_at = excluded.updated_at""",
            (clean_owner, state, timestamp, timestamp),
        )
    query = urlencode(
        {
            "response_type": "code",
            "client_id": cfg.client_id,
            "redirect_uri": cfg.redirect_uri,
            "state": state,
        }
    )
    return {
        "owner_id": clean_owner,
        "authorization_url": f"{UPWORK_AUTHORIZE_URL}?{query}",
        "state": state,
    }


def complete_oauth_callback(
    db_target: DatabaseTarget,
    owner_id: str,
    *,
    code: str,
    state: str,
    config: UpworkConfig | None = None,
    transport: Transport | None = None,
    token_ref_writer: TokenRefWriter | None = None,
) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    if not code.strip() or not state.strip():
        raise ValueError("Authorization code and state are required.")
    cfg = config or load_upwork_config()
    if not cfg.is_configured:
        raise ValueError("Upwork OAuth is not configured.")

    with database(db_target) as connection:
        row = connection.execute(
            "SELECT oauth_state FROM upwork_profiles WHERE owner_id = ?",
            (clean_owner,),
        ).fetchone()
    if row is None or not row["oauth_state"]:
        raise ValueError("No pending Upwork OAuth session was found for this user.")
    if not hmac.compare_digest(str(row["oauth_state"]), state.strip()):
        raise ValueError("Invalid Upwork OAuth state token.")

    tx = transport or _http_transport
    form = urlencode(
        {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": cfg.redirect_uri,
            "client_id": cfg.client_id,
            "client_secret": cfg.client_secret,
        }
    ).encode("utf-8")
    status_code, payload = tx(
        "POST",
        UPWORK_TOKEN_URL,
        {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        form,
        cfg.timeout_seconds,
    )
    timestamp = _now_iso()
    if status_code < 200 or status_code >= 300 or not payload.get("access_token"):
        error_msg = f"Upwork token exchange failed (HTTP {status_code})."
        with database(db_target) as connection:
            connection.execute(
                """UPDATE upwork_profiles
                   SET status = 'error', oauth_state = '', last_error = ?, updated_at = ?
                   WHERE owner_id = ?""",
                (error_msg, timestamp, clean_owner),
            )
        raise RuntimeError(error_msg)

    expires_in = payload.get("expires_in", 86400)
    try:
        expires_seconds = int(expires_in)
    except (TypeError, ValueError):
        expires_seconds = 86400
    expires_at = (_now() + timedelta(seconds=max(expires_seconds, 60))).isoformat()

    writer = token_ref_writer or _default_token_ref_writer
    access_ref, refresh_ref = writer(clean_owner, payload)
    with database(db_target) as connection:
        connection.execute(
            """UPDATE upwork_profiles
               SET oauth_state = '',
                   access_token_ref = ?,
                   refresh_token_ref = ?,
                   token_expires_at = ?,
                   status = 'connected',
                   last_error = '',
                   updated_at = ?
               WHERE owner_id = ?""",
            (access_ref, refresh_ref, expires_at, timestamp, clean_owner),
        )
    return get_upwork_status(db_target, clean_owner, config=cfg)


def _graphql_call(
    access_token: str,
    query: str,
    variables: dict[str, object],
    *,
    transport: Transport | None = None,
    timeout: int = 15,
) -> dict[str, object]:
    if not access_token.strip():
        raise ValueError("A valid Upwork OAuth access token is required.")
    tx = transport or _http_transport
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    status_code, payload = tx(
        "POST",
        UPWORK_GRAPHQL_URL,
        {
            "Authorization": f"Bearer {access_token.strip()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        body,
        timeout,
    )
    if status_code < 200 or status_code >= 300:
        raise RuntimeError(f"Upwork GraphQL request failed (HTTP {status_code}).")
    if payload.get("errors"):
        raise RuntimeError("Upwork GraphQL returned an error response.")
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def sync_upwork_profile(
    db_target: DatabaseTarget,
    owner_id: str,
    access_token: str,
    *,
    transport: Transport | None = None,
) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    data = _graphql_call(access_token, PROFILE_QUERY, {}, transport=transport)
    user = data.get("user") if isinstance(data.get("user"), dict) else {}
    profile = user.get("profile") if isinstance(user.get("profile"), dict) else {}
    upwork_user_id = str(user.get("id") or "")
    display_name = str(user.get("name") or "")
    nid = str(user.get("nid") or "")
    profile_url = f"https://www.upwork.com/freelancers/~{nid}" if nid else ""
    title = str(profile.get("title") or "")
    raw_skills = profile.get("skills") if isinstance(profile.get("skills"), list) else []
    skills = [str(item.get("name")) for item in raw_skills if isinstance(item, dict) and item.get("name")]
    timestamp = _now_iso()

    with database(db_target) as connection:
        connection.execute(
            """INSERT INTO upwork_profiles (
                   owner_id, upwork_user_id, display_name, profile_url, title,
                   skills_json, status, last_error, last_synced_at, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, 'connected', '', ?, ?, ?)
               ON CONFLICT(owner_id) DO UPDATE SET
                   upwork_user_id = excluded.upwork_user_id,
                   display_name = excluded.display_name,
                   profile_url = excluded.profile_url,
                   title = excluded.title,
                   skills_json = excluded.skills_json,
                   status = 'connected',
                   last_error = '',
                   last_synced_at = excluded.last_synced_at,
                   updated_at = excluded.updated_at""",
            (
                clean_owner,
                upwork_user_id,
                display_name,
                profile_url,
                title,
                json.dumps(skills),
                timestamp,
                timestamp,
                timestamp,
            ),
        )
    return get_upwork_status(db_target, clean_owner)


def sync_marketplace_jobs(
    db_target: DatabaseTarget,
    owner_id: str,
    access_token: str,
    *,
    query: str = "",
    limit: int = 20,
    transport: Transport | None = None,
) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    bounded_limit = min(max(limit, 1), 50)
    data = _graphql_call(
        access_token,
        JOB_SEARCH_QUERY,
        {"query": query.strip(), "limit": bounded_limit},
        transport=transport,
    )
    search_root = data.get("marketplaceJobPostings")
    edges = (
        search_root.get("edges", [])
        if isinstance(search_root, dict) and isinstance(search_root.get("edges"), list)
        else []
    )
    inserted = 0
    timestamp = _now_iso()
    with database(db_target) as connection:
        for edge in edges:
            node = edge.get("node") if isinstance(edge, dict) else None
            if not isinstance(node, dict) or not node.get("id") or not node.get("title"):
                continue
            job_id = str(node["id"])
            job_url = f"https://www.upwork.com/jobs/~{job_id}"
            client = node.get("client") if isinstance(node.get("client"), dict) else {}
            location = client.get("location") if isinstance(client.get("location"), dict) else {}
            amount = node.get("amount") if isinstance(node.get("amount"), dict) else {}
            raw_skills = node.get("skills") if isinstance(node.get("skills"), list) else []
            skills = [str(s.get("name")) for s in raw_skills if isinstance(s, dict) and s.get("name")]

            cursor = connection.execute(
                """INSERT INTO upwork_jobs (
                       owner_id, upwork_job_id, title, description, job_url,
                       budget_text, client_country, skills_json, published_at, status, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)
                   ON CONFLICT(owner_id, upwork_job_id) DO NOTHING""",
                (
                    clean_owner,
                    job_id,
                    str(node["title"]).strip(),
                    str(node.get("description") or "").strip(),
                    job_url,
                    str(amount.get("displayValue") or ""),
                    str(location.get("country") or ""),
                    json.dumps(skills),
                    str(node.get("createdDateTime") or "") or None,
                    timestamp,
                ),
            )
            if cursor.rowcount == 1:
                inserted += 1
    return {"owner_id": clean_owner, "fetched": len(edges), "inserted": inserted}


def list_upwork_jobs(
    db_target: DatabaseTarget,
    owner_id: str,
    *,
    status: str = "",
    limit: int = 50,
) -> list[dict[str, object]]:
    clean_owner = _validate_owner_id(owner_id)
    bounded_limit = min(max(limit, 1), 200)
    with database(db_target) as connection:
        if status:
            rows = connection.execute(
                """SELECT * FROM upwork_jobs
                   WHERE owner_id = ? AND status = ?
                   ORDER BY id DESC LIMIT ?""",
                (clean_owner, status, bounded_limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """SELECT * FROM upwork_jobs
                   WHERE owner_id = ?
                   ORDER BY id DESC LIMIT ?""",
                (clean_owner, bounded_limit),
            ).fetchall()
    results: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        try:
            item["skills"] = json.loads(str(item.pop("skills_json", "[]") or "[]"))
        except json.JSONDecodeError:
            item["skills"] = []
        results.append(item)
    return results


def disconnect_upwork(db_target: DatabaseTarget, owner_id: str) -> dict[str, object]:
    clean_owner = _validate_owner_id(owner_id)
    delete_secret(_token_ref(clean_owner))
    timestamp = _now_iso()
    with database(db_target) as connection:
        connection.execute(
            """UPDATE upwork_profiles
               SET oauth_state = '',
                   access_token_ref = '',
                   refresh_token_ref = '',
                   token_expires_at = NULL,
                   status = 'disconnected',
                   last_error = '',
                   updated_at = ?
               WHERE owner_id = ?""",
            (timestamp, clean_owner),
        )
    return get_upwork_status(db_target, clean_owner)
