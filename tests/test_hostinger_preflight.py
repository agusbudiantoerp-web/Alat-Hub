"""Regression tests for Hostinger deployment preflight validation."""
import os
import subprocess
import shutil
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "scripts" / "hostinger_preflight.sh"

pytestmark = pytest.mark.skipif(
    os.name == "nt" and shutil.which("sh") is None,
    reason="Hostinger preflight is a POSIX shell script; run this test on Linux/macOS or with sh installed.",
)


def _run_preflight(tmp_path, redis_password):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "Caddyfile").write_text(":80 { respond \"ok\" }\n")
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "hostinger_preflight.sh"
    script.write_text(PREFLIGHT.read_text())

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker = fake_bin / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n")
    docker.chmod(0o755)

    values = {
        "SECRET_KEY": "a-long-test-secret-key",
        "ALATHUB_DOMAIN": "market.alathub.id",
        "PUBLIC_BASE_URL": "https://market.alathub.id",
        "ACME_EMAIL": "ops@alathub.id",
        "POSTGRES_DB": "alathub",
        "POSTGRES_USER": "alathub_app",
        "POSTGRES_PASSWORD": "test-db-password",
        "DATABASE_URL": "postgresql+psycopg://alathub_app:test-db-password@postgres:5432/alathub",
        "REDIS_PASSWORD": redis_password,
        "OBJECT_STORAGE_BUCKET": "alathub-private",
        "OBJECT_STORAGE_ACCESS_KEY": "test-access-key",
        "OBJECT_STORAGE_SECRET_KEY": "test-secret-key",
        "OBJECT_STORAGE_ENDPOINT_URL": "https://s3.ap-southeast-1.amazonaws.com",
        "SMTP_HOST": "smtp.alathub.test",
        "SMTP_PORT": "587",
        "SMTP_FROM": "noreply@alathub.test",
    }
    (tmp_path / ".env").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items())
    )
    env = os.environ.copy()
    env["PATH"] = str(fake_bin) + os.pathsep + env.get("PATH", "")
    return subprocess.run(
        ["sh", str(script)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_hostinger_preflight_accepts_url_safe_redis_password(tmp_path):
    result = _run_preflight(tmp_path, "a1b2c3d4_Ef-5678")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Preflight passed" in result.stdout


def test_hostinger_preflight_rejects_redis_password_with_url_delimiters(tmp_path):
    result = _run_preflight(tmp_path, "unsafe@redis:password")
    assert result.returncode != 0
    assert "REDIS_PASSWORD must contain only URL-safe" in result.stdout
