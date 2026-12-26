from __future__ import annotations

import json
import os
import stat
from pathlib import Path


def _secret_dir() -> Path:
    override = os.environ.get("LSGTM_SECRET_DIR", "").strip()
    if override:
        path = Path(override).expanduser()
    else:
        path = Path(__file__).resolve().parents[2] / "data" / "secrets"
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, stat.S_IRWXU)
    except OSError:
        pass
    return path


def _use_db() -> bool:
    backend = os.environ.get("LSGTM_SECRET_BACKEND", "").strip().lower()
    if backend == "db":
        return True
    return bool(os.environ.get("VERCEL") and os.environ.get("DATABASE_URL"))


def _use_aws() -> bool:
    backend = os.environ.get("LSGTM_SECRET_BACKEND", "").strip().lower()
    if backend == "local":
        return False
    if backend in {"aws", "secretsmanager", "ssm"}:
        return True
    return bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


def _aws_name(ref: str) -> str:
    return ref.replace("secretsmanager://", "").replace("ssm://", "")


def put_secret(ref: str, value: str) -> str:
    clean_ref = ref.strip()
    if not clean_ref:
        raise ValueError("Secret reference is required.")
    if _use_aws():
        _put_aws_secret(clean_ref, value)
        return clean_ref
    if _use_db():
        _put_db_secret(clean_ref, value)
        return clean_ref
    path = _secret_dir() / _local_filename(clean_ref)
    path.write_text(value, encoding="utf-8")
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    return clean_ref


def get_secret(ref: str) -> str:
    clean_ref = ref.strip()
    if not clean_ref:
        return ""
    if _use_aws():
        return _get_aws_secret(clean_ref)
    if _use_db():
        return _get_db_secret(clean_ref)
    path = _secret_dir() / _local_filename(clean_ref)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def delete_secret(ref: str) -> None:
    clean_ref = ref.strip()
    if not clean_ref:
        return
    if _use_aws():
        _delete_aws_secret(clean_ref)
        return
    if _use_db():
        _delete_db_secret(clean_ref)
        return
    path = _secret_dir() / _local_filename(clean_ref)
    if path.exists():
        path.unlink()


def put_json_secret(ref: str, payload: dict[str, object]) -> str:
    return put_secret(ref, json.dumps(payload, ensure_ascii=True))


def get_json_secret(ref: str) -> dict[str, object]:
    raw = get_secret(ref)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _put_db_secret(ref: str, value: str) -> None:
    from datetime import datetime, timezone

    from lsgtm.db import database, resolve_database_target

    with database(resolve_database_target()) as connection:
        connection.execute(
            """INSERT INTO secret_store (ref, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(ref) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (ref, value, datetime.now(timezone.utc).isoformat()),
        )


def _get_db_secret(ref: str) -> str:
    from lsgtm.db import database, resolve_database_target

    with database(resolve_database_target()) as connection:
        row = connection.execute("SELECT value FROM secret_store WHERE ref = ?", (ref,)).fetchone()
    return str(row["value"]) if row is not None else ""


def _delete_db_secret(ref: str) -> None:
    from lsgtm.db import database, resolve_database_target

    with database(resolve_database_target()) as connection:
        connection.execute("DELETE FROM secret_store WHERE ref = ?", (ref,))


def _local_filename(ref: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in ref)
    return f"{safe}.secret"


def _put_aws_secret(ref: str, value: str) -> None:
    name = _aws_name(ref)
    try:
        import boto3
    except ImportError as error:
        raise RuntimeError("boto3 is required to store secrets in AWS.") from error
    client = boto3.client("secretsmanager")
    try:
        client.put_secret_value(SecretId=name, SecretString=value)
    except client.exceptions.ResourceNotFoundException:
        client.create_secret(Name=name, SecretString=value)


def _get_aws_secret(ref: str) -> str:
    name = _aws_name(ref)
    try:
        import boto3
    except ImportError:
        return ""
    client = boto3.client("secretsmanager")
    try:
        response = client.get_secret_value(SecretId=name)
    except Exception:
        ssm = boto3.client("ssm")
        try:
            response = ssm.get_parameter(Name=name, WithDecryption=True)
        except Exception:
            return ""
        parameter = response.get("Parameter") or {}
        return str(parameter.get("Value") or "")
    return str(response.get("SecretString") or "")


def _delete_aws_secret(ref: str) -> None:
    name = _aws_name(ref)
    try:
        import boto3
    except ImportError:
        return
    client = boto3.client("secretsmanager")
    try:
        client.delete_secret(SecretId=name, ForceDeleteWithoutRecovery=True)
    except Exception:
        return
