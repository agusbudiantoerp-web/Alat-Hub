"""Regression tests for the Hostinger background worker heartbeat."""
import os
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "mail_worker.sh"


def _start_worker(tmp_path, flask_exit):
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
    env["WORKER_INTERVAL_SECONDS"] = "30"
    env.pop("SMTP_HOST", None)
    env.pop("SMTP_FROM", None)
    output = log.open("w")
    process = subprocess.Popen(
        ["sh", str(WORKER)], cwd=ROOT, env=env,
        stdout=output, stderr=subprocess.STDOUT,
    )
    return process, heartbeat, log, output


def _wait_for(path, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        time.sleep(0.05)
    return path.exists()


def test_worker_updates_heartbeat_after_successful_cycle(tmp_path):
    process, heartbeat, log, output = _start_worker(tmp_path, 0)
    try:
        assert _wait_for(heartbeat), log.read_text()
        assert "cycle healthy; heartbeat updated" in log.read_text()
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
