#!/usr/bin/env sh
# Run the AlatHub background jobs and publish a heartbeat only after a healthy cycle.
# Docker's healthcheck marks this container unhealthy if either job repeatedly fails.
set -u

HEARTBEAT_FILE="${WORKER_HEARTBEAT_FILE:-/tmp/alathub-worker-heartbeat}"
HEARTBEAT_TMP="${HEARTBEAT_FILE}.tmp"
INTERVAL_SECONDS="${WORKER_INTERVAL_SECONDS:-60}"

while true; do
  cycle_ok=1

  if flask --app wsgi expire-part-stock-reservations --limit 100; then
    :
  else
    status=$?
    echo "[mail-worker] ERROR expire-part-stock-reservations exited with status ${status}" >&2
    cycle_ok=0
  fi

  if [ -n "${SMTP_HOST:-}" ] && [ -n "${SMTP_FROM:-}" ]; then
    if flask --app wsgi process-mail-outbox --limit 50; then
      :
    else
      status=$?
      echo "[mail-worker] ERROR process-mail-outbox exited with status ${status}" >&2
      cycle_ok=0
    fi
  fi

  if [ "${cycle_ok}" -eq 1 ]; then
    if date +%s > "${HEARTBEAT_TMP}" && mv "${HEARTBEAT_TMP}" "${HEARTBEAT_FILE}"; then
      echo "[mail-worker] cycle healthy; heartbeat updated"
    else
      echo "[mail-worker] ERROR unable to update heartbeat" >&2
    fi
  else
    echo "[mail-worker] cycle failed; heartbeat deliberately not refreshed" >&2
  fi

  sleep "${INTERVAL_SECONDS}"
done
