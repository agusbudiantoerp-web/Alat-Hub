"""Regression tests for the Hostinger background worker heartbeat and schedules."""
import os
import subprocess
import time
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "mail_worker.sh"


def _start_worker(tmp_path, flask_exit, interval="30", *, smtp_configured=True):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    flask = bin_dir / "flask"
    flask.write_text(f"#!/bin/sh\nexit {flask_exit}\n")
    flask.chmod(0o755)
    heartbeat = tmp_path / "heartbeat"
    log = tmp_path / "worker.log"
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["WORKER_HEARTBEAT_FILE"] = str(heartbeat)
    env["WORKER_INTERVAL_SECONDS"] = interval
    env.pop("SMTP_HOST", None)
    env.pop("SMTP_FROM", None)
    env.pop("MIDTRANS_SERVER_KEY", None)
    if smtp_configured:
        env["SMTP_HOST"] = "smtp.alathub.test"
        env["SMTP_FROM"] = "noreply@alathub.test"
    output = log.open("w")
    process = subprocess.Popen(
        ["sh", str(WORKER)], cwd=ROOT, env=env,
        stdout=output, stderr=subprocess.STDOUT,
    )
    return process, heartbeat, log, output


def _start_worker_with_heartbeat_path(tmp_path, flask_exit, heartbeat_path):
    bin_dir = tmp_path / "heartbeat-bin"
    bin_dir.mkdir()
    flask = bin_dir / "flask"
    flask.write_text(f"#!/bin/sh\\nexit {flask_exit}\\n")
    flask.chmod(0o755)
    log = tmp_path / "heartbeat-worker.log"
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["WORKER_HEARTBEAT_FILE"] = str(heartbeat_path)
    env["WORKER_INTERVAL_SECONDS"] = "30"
    env["SMTP_HOST"] = "smtp.alathub.test"
    env["SMTP_FROM"] = "noreply@alathub.test"
    env.pop("MIDTRANS_SERVER_KEY", None)
    output = log.open("w")
    process = subprocess.Popen(
        ["sh", str(WORKER)], cwd=ROOT, env=env,
        stdout=output, stderr=subprocess.STDOUT,
    )
    return process, heartbeat_path, log, output


def _start_reconcile_worker(tmp_path, reconcile_exit=0, *, smtp_configured=True):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "flask-calls.log"
    flask = bin_dir / "flask"
    flask.write_text(
        "#!/bin/sh\n"
        'echo "$*" >> "$FLASK_CALL_LOG"\n'
        'case "$*" in *reconcile-midtrans*) exit "$FAKE_RECONCILE_EXIT" ;; esac\n'
        "exit 0\n"
    )
    flask.chmod(0o755)
    heartbeat = tmp_path / "heartbeat"
    log = tmp_path / "worker.log"
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["WORKER_HEARTBEAT_FILE"] = str(heartbeat)
    env["WORKER_INTERVAL_SECONDS"] = "30"
    env["MIDTRANS_SERVER_KEY"] = "worker-test-server-key"
    env["MIDTRANS_RECONCILE_EVERY_CYCLES"] = "1"
    env["FLASK_CALL_LOG"] = str(calls)
    env["FAKE_RECONCILE_EXIT"] = str(reconcile_exit)
    env.pop("SMTP_HOST", None)
    env.pop("SMTP_FROM", None)
    if smtp_configured:
        env["SMTP_HOST"] = "smtp.alathub.test"
        env["SMTP_FROM"] = "noreply@alathub.test"
    output = log.open("w")
    process = subprocess.Popen(
        ["sh", str(WORKER)], cwd=ROOT, env=env,
        stdout=output, stderr=subprocess.STDOUT,
    )
    return process, heartbeat, log, calls, output


def _wait_for(path, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.05)
    return path.exists()



def test_worker_replaces_invalid_poll_interval_with_safe_default(tmp_path):
    process, heartbeat, log, output = _start_worker(tmp_path, 0, interval="not-a-number")
    try:
        assert _wait_for(heartbeat), log.read_text()
        assert "invalid WORKER_INTERVAL_SECONDS; using 60" in log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()

def test_worker_does_not_report_healthy_when_smtp_is_missing(tmp_path):
    process, heartbeat, log, output = _start_worker(
        tmp_path, 0, smtp_configured=False
    )
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if "SMTP_HOST and SMTP_FROM are required" in log.read_text():
                break
            time.sleep(0.05)
        assert not heartbeat.exists()
        assert "SMTP_HOST and SMTP_FROM are required" in log.read_text()
        assert "cycle failed; heartbeat deliberately not refreshed" in log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


def test_worker_updates_heartbeat_after_successful_cycle(tmp_path):
    process, heartbeat, log, output = _start_worker(tmp_path, 0)
    try:
        assert _wait_for(heartbeat), log.read_text()
        assert "cycle healthy; heartbeat updated" in log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


def test_worker_does_not_report_healthy_when_heartbeat_cannot_be_published(tmp_path):
    process, heartbeat, log, output = _start_worker(tmp_path, 0)
    # Point the heartbeat into a directory that does not exist so the atomic
    # temporary-file write and rename both fail without touching real files.
    process_env_heartbeat = tmp_path / "missing" / "heartbeat"
    process.terminate()
    process.wait(timeout=5)
    output.close()

    process, heartbeat, log, output = _start_worker_with_heartbeat_path(
        tmp_path, 0, process_env_heartbeat
    )
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            content = log.read_text()
            if "cycle failed; heartbeat deliberately not refreshed" in content:
                break
            time.sleep(0.05)
        content = log.read_text()
        assert not heartbeat.exists()
        assert "ERROR unable to update heartbeat" in content
        assert "cycle failed; heartbeat deliberately not refreshed" in content
        assert "cycle healthy; heartbeat updated" not in content
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


def test_worker_does_not_refresh_heartbeat_after_job_failure(tmp_path):
    process, heartbeat, log, output = _start_worker(tmp_path, 17)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if "cycle failed; heartbeat deliberately not refreshed" in log.read_text():
                break
            time.sleep(0.05)
        assert not heartbeat.exists()
        assert "expire-part-stock-reservations exited with status 17" in log.read_text()
        assert "cycle failed; heartbeat deliberately not refreshed" in log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


def test_worker_runs_midtrans_reconciliation_when_configured(tmp_path):
    process, heartbeat, log, calls, output = _start_reconcile_worker(tmp_path)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if calls.exists() and "reconcile-midtrans" in calls.read_text():
                break
            time.sleep(0.05)
        assert calls.exists(), log.read_text()
        assert "reconcile-midtrans --older-than-minutes 10 --limit 25" in calls.read_text()
        assert _wait_for(heartbeat), log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


def test_worker_marks_cycle_unhealthy_when_midtrans_reconciliation_fails(tmp_path):
    process, heartbeat, log, calls, output = _start_reconcile_worker(tmp_path, reconcile_exit=23)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if "reconcile-midtrans exited with status 23" in log.read_text():
                break
            time.sleep(0.05)
        assert calls.exists()
        assert "reconcile-midtrans" in calls.read_text()
        assert not heartbeat.exists()
        assert "reconcile-midtrans exited with status 23" in log.read_text()
        assert "cycle failed; heartbeat deliberately not refreshed" in log.read_text()
    finally:
        process.terminate()
        process.wait(timeout=5)
        output.close()


PREFLIGHT = ROOT / "scripts" / "hostinger_preflight.sh"


def _run_preflight(tmp_path, *, smtp_host="smtp.alathub.test", smtp_port="587", public_base_url="https://marketplace.alathub.test", alathub_domain="marketplace.alathub.test"):
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "Caddyfile").write_text("{}\n")
    values = {
        "SECRET_KEY": "a-strong-production-secret-value",
        "ALATHUB_DOMAIN": alathub_domain,
        "PUBLIC_BASE_URL": public_base_url,
        "ACME_EMAIL": "ops@alathub.test",
        "POSTGRES_DB": "alathub",
        "POSTGRES_USER": "alathub",
        "POSTGRES_PASSWORD": "strong-db-password",
        "DATABASE_URL": "postgresql+psycopg://alathub:strong-db-password@postgres:5432/alathub",
        "REDIS_PASSWORD": "strong_redis_password_123",
        "OBJECT_STORAGE_BUCKET": "alathub-private",
        "OBJECT_STORAGE_ACCESS_KEY": "storage-access-key",
        "OBJECT_STORAGE_SECRET_KEY": "storage-secret-key",
        "OBJECT_STORAGE_ENDPOINT_URL": "https://storage.alathub.test",
        "SMTP_HOST": smtp_host,
        "SMTP_PORT": smtp_port,
        "SMTP_FROM": "noreply@alathub.test",
    }
    (tmp_path / ".env").write_text("".join(f"{key}={value}\n" for key, value in values.items()))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text("#!/bin/sh\nexit 0\n")
    docker.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    return subprocess.run(
        ["sh", str(PREFLIGHT)], cwd=tmp_path, env=env,
        text=True, capture_output=True, check=False,
    )


def test_hostinger_preflight_requires_smtp_configuration(tmp_path):
    result = _run_preflight(tmp_path, smtp_host="")
    assert result.returncode != 0
    assert "SMTP_HOST missing/empty" in result.stderr + result.stdout


def test_hostinger_preflight_rejects_invalid_smtp_port(tmp_path):
    result = _run_preflight(tmp_path, smtp_port="70000")
    assert result.returncode != 0
    assert "SMTP_PORT must be an integer from 1 to 65535" in result.stderr + result.stdout


def test_hostinger_preflight_accepts_complete_smtp_configuration(tmp_path):
    result = _run_preflight(tmp_path)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "Preflight passed for syntax/config only" in result.stdout


def test_hostinger_preflight_rejects_non_https_public_base_url(tmp_path):
    result = _run_preflight(tmp_path, public_base_url="http://marketplace.alathub.test")
    assert result.returncode != 0
    assert "PUBLIC_BASE_URL must use HTTPS and match ALATHUB_DOMAIN" in result.stderr + result.stdout


def test_hostinger_preflight_rejects_public_domain_mismatch(tmp_path):
    result = _run_preflight(tmp_path, public_base_url="https://wrong.alathub.test")
    assert result.returncode != 0
    assert "PUBLIC_BASE_URL must use HTTPS and match ALATHUB_DOMAIN" in result.stderr + result.stdout

@pytest.mark.parametrize("domain", [
    "https://marketplace.alathub.test",
    "marketplace.alathub.test/path",
    "marketplace..alathub.test",
    "-marketplace.alathub.test",
    "marketplace.alathub.test:443",
    "marketplace.alathub.test.",
])
def test_hostinger_preflight_rejects_invalid_domain_authority(tmp_path, domain):
    result = _run_preflight(tmp_path, alathub_domain=domain)
    assert result.returncode != 0
    assert "ALATHUB_DOMAIN must be a valid DNS hostname" in result.stderr + result.stdout



def test_hostinger_preflight_rejects_public_base_url_path_prefix(tmp_path):
    result = _run_preflight(
        tmp_path, public_base_url="https://marketplace.alathub.test/subpath"
    )
    assert result.returncode != 0
    assert "PUBLIC_BASE_URL must use HTTPS and match ALATHUB_DOMAIN" in result.stderr + result.stdout
