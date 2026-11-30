"""Private file storage for order evidence.

Uses an S3-compatible private bucket when configured; otherwise uses a local
private directory for development only. No public object URLs are generated.
"""
from __future__ import annotations

import os
import re
import stat
import errno
from pathlib import Path


def _validate_storage_name(storage_name: str) -> str:
    if not isinstance(storage_name, str) or not re.fullmatch(r"[a-f0-9]{48}\.(?:pdf|jpg|jpeg|png)", storage_name):
        raise ValueError("Nama objek penyimpanan tidak valid.")
    return storage_name

def _s3_config(config):
    keys = ("OBJECT_STORAGE_BUCKET", "OBJECT_STORAGE_ACCESS_KEY", "OBJECT_STORAGE_SECRET_KEY")
    present = [bool(config.get(key)) for key in keys]
    if any(present) and not all(present):
        raise RuntimeError("Konfigurasi object storage tidak lengkap; bucket dan kedua credential wajib diisi.")
    if all(present):
        return {
            "bucket": config["OBJECT_STORAGE_BUCKET"],
            "access_key": config["OBJECT_STORAGE_ACCESS_KEY"],
            "secret_key": config["OBJECT_STORAGE_SECRET_KEY"],
            "endpoint_url": config.get("OBJECT_STORAGE_ENDPOINT_URL") or None,
            "region": config.get("OBJECT_STORAGE_REGION") or "us-east-1",
        }
    return None



def _local_private_directory(config, *, create=True) -> Path:
    """Resolve a local private directory without following a configured symlink."""
    directory = Path(config["PRIVATE_UPLOAD_DIR"])
    if create:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if directory.is_symlink() or not directory.is_dir():
        raise RuntimeError("Direktori penyimpanan privat tidak aman.")
    # Keep permissions restrictive even when the directory already existed.
    os.chmod(directory, 0o700)
    return directory


def save_private_file(storage_name: str, content: bytes, config) -> None:
    storage_name = _validate_storage_name(storage_name)
    settings = _s3_config(config)
    if settings:
        import boto3
        client = boto3.client(
            "s3", endpoint_url=settings["endpoint_url"],
            region_name=settings["region"], aws_access_key_id=settings["access_key"],
            aws_secret_access_key=settings["secret_key"],
        )
        client.put_object(
            Bucket=settings["bucket"], Key=storage_name, Body=content,
            ContentType="application/octet-stream", ServerSideEncryption="AES256",
        )
        return

    directory = _local_private_directory(config)
    if os.name == "nt":  # Windows development fallback; production VPS is Linux.
        destination = directory / storage_name
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as target:
            target.write(content)
        return
    # Anchor file operations to an opened directory descriptor. O_NOFOLLOW
    # closes the check/use gap for the final directory and object components.
    dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    try:
        descriptor = os.open(storage_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
            getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=dir_fd)
        with os.fdopen(descriptor, "wb") as target:
            target.write(content)
    finally:
        os.close(dir_fd)


def delete_private_file(storage_name: str, config) -> None:
    """Delete a previously stored private object after a failed database commit."""
    storage_name = _validate_storage_name(storage_name)
    settings = _s3_config(config)
    if settings:
        import boto3
        client = boto3.client(
            "s3", endpoint_url=settings["endpoint_url"],
            region_name=settings["region"], aws_access_key_id=settings["access_key"],
            aws_secret_access_key=settings["secret_key"],
        )
        client.delete_object(Bucket=settings["bucket"], Key=storage_name)
        return

    directory = _local_private_directory(config, create=False)
    if os.name == "nt":
        path = directory / storage_name
        if path.is_symlink():
            raise RuntimeError("Objek penyimpanan privat tidak boleh berupa symbolic link.")
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    try:
        try:
            info = os.stat(storage_name, dir_fd=dir_fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode):
                raise RuntimeError("Objek penyimpanan privat tidak boleh berupa symbolic link.")
            if not stat.S_ISREG(info.st_mode):
                raise RuntimeError("Objek penyimpanan privat bukan file reguler.")
            os.unlink(storage_name, dir_fd=dir_fd)
        except FileNotFoundError:
            pass
    finally:
        os.close(dir_fd)


def read_private_file(storage_name: str, config) -> bytes:
    storage_name = _validate_storage_name(storage_name)
    settings = _s3_config(config)
    if settings:
        import boto3
        client = boto3.client(
            "s3", endpoint_url=settings["endpoint_url"],
            region_name=settings["region"], aws_access_key_id=settings["access_key"],
            aws_secret_access_key=settings["secret_key"],
        )
        response = client.get_object(Bucket=settings["bucket"], Key=storage_name)
        body = response["Body"]
        try:
            return body.read()
        finally:
            # boto3 StreamingBody owns an HTTP connection; always release it.
            body.close()

    directory = _local_private_directory(config, create=False)
    if os.name == "nt":
        path = directory / storage_name
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(storage_name)
        return path.read_bytes()
    dir_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
    try:
        try:
            descriptor = os.open(storage_name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=dir_fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise FileNotFoundError(storage_name) from exc
            raise
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode):
                raise FileNotFoundError(storage_name)
            with os.fdopen(descriptor, "rb") as source:
                descriptor = None
                return source.read()
        finally:
            if descriptor is not None:
                os.close(descriptor)
    finally:
        os.close(dir_fd)
