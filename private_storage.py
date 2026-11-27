"""Private evidence storage with local and S3-compatible backends.

Objects are never exposed through public URLs. Downloads must pass through the
order-authorized Flask route. S3-compatible writes intentionally omit public ACLs.
"""
import os
import re
from pathlib import Path

_KEY_RE = re.compile(r"^[0-9a-f]{32}\.(?:pdf|jpg|jpeg|png)$")
_PREFIXES = {"order-evidence": "private/order-evidence/", "company-documents": "private/company-documents/"}


def _key(filename, namespace):
    if namespace not in _PREFIXES:
        raise ValueError("Invalid private object namespace")
    if not isinstance(filename, str) or not _KEY_RE.fullmatch(filename):
        raise ValueError("Invalid private evidence object key")
    return _PREFIXES[namespace] + filename


def _backend():
    value = os.environ.get("PRIVATE_STORAGE_BACKEND", "local").strip().lower()
    if value not in ("local", "s3"):
        raise RuntimeError("PRIVATE_STORAGE_BACKEND must be 'local' or 's3'")
    return value


def _s3_client():
    try:
        import boto3
    except ImportError as exc:
        raise RuntimeError("Install boto3 to use S3 private storage") from exc
    endpoint = os.environ.get("PRIVATE_STORAGE_ENDPOINT", "").strip() or None
    region = os.environ.get("PRIVATE_STORAGE_REGION", "").strip() or "auto"
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=os.environ.get("PRIVATE_STORAGE_ACCESS_KEY") or None,
        aws_secret_access_key=os.environ.get("PRIVATE_STORAGE_SECRET_KEY") or None,
        aws_session_token=os.environ.get("PRIVATE_STORAGE_SESSION_TOKEN") or None,
    )


def _bucket():
    value = os.environ.get("PRIVATE_STORAGE_BUCKET", "").strip()
    if not value:
        raise RuntimeError("PRIVATE_STORAGE_BUCKET is required for S3 private storage")
    return value


def put_private_object(filename, payload, content_type, root, namespace="order-evidence"):
    key = _key(filename, namespace)
    if not isinstance(payload, bytes) or not payload:
        raise ValueError("Private object payload must be non-empty bytes")
    if content_type not in ("application/pdf", "image/jpeg", "image/png"):
        raise ValueError("Unsupported private object content type")
    if _backend() == "s3":
        _s3_client().put_object(
            Bucket=_bucket(), Key=key, Body=payload, ContentType=content_type,
            CacheControl="private, no-store, max-age=0",
            ServerSideEncryption="AES256",
        )
        return key
    folder = Path(root).resolve() / "private" / namespace
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / filename
    with target.open("xb") as stream:
        stream.write(payload)
    return str(target)


def get_private_object(filename, root, namespace="order-evidence"):
    key = _key(filename, namespace)
    if _backend() == "s3":
        try:
            response = _s3_client().get_object(Bucket=_bucket(), Key=key)
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code in ("NoSuchKey", "404", "NotFound"):
                raise FileNotFoundError(filename) from exc
            raise
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()
    folder = (Path(root).resolve() / "private" / "order-evidence").resolve()
    target = (folder / filename).resolve()
    if target.parent != folder:
        raise ValueError("Private object path escaped storage root")
    try:
        return target.read_bytes()
    except FileNotFoundError:
        raise


def delete_private_object(filename, root, namespace="order-evidence"):
    key = _key(filename, namespace)
    if _backend() == "s3":
        _s3_client().delete_object(Bucket=_bucket(), Key=key)
        return
    folder = (Path(root).resolve() / "private" / "order-evidence").resolve()
    target = (folder / filename).resolve()
    if target.parent != folder:
        raise ValueError("Private object path escaped storage root")
    try:
        target.unlink()
    except FileNotFoundError:
        pass
