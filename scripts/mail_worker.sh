#!/usr/bin/env sh
# Run AlatHub background jobs and publish a heartbeat only after a healthy cycle.
# Docker's healthcheck marks this container unhealthy if a scheduled job repeatedly fails.
set -u

HEARTBEAT_FILE="${WORKER_HEARTBEAT_FILE:-/tmp/alathub-worker-heartbeat}"
HEARTBEAT_TMP="${HEARTBEAT_FILE}.tmp"
INTERVAL_SECONDS="${WORKER_INTERVAL_SECONDS:-60}"
case "${INTERVAL_SECONDS}" in
  ''|*[!0-9]*) echo "[mail-worker] invalid WORKER_INTERVAL_SECONDS; using 60" >&2; INTERVAL_SECONDS=60 ;;
esac
if [ "${INTERVAL_SECONDS}" -lt 1 ]; then
  echo "[mail-worker] WORKER_INTERVAL_SECONDS must be positive; using 60" >&2
  INTERVAL_SECONDS=60
fi
MIDTRANS_RECONCILE_EVERY_CYCLES="${MIDTRANS_RECONCILE_EVERY_CYCLES:-5}"
case "${MIDTRANS_RECONCILE_EVERY_CYCLES}" in
  ''|*[!0-9]*) MIDTRANS_RECONCILE_EVERY_CYCLES=5 ;;
esac
if [ "${MIDTRANS_RECONCILE_EVERY_CYCLES}" -lt 1 ]; then
  MIDTRANS_RECONCILE_EVERY_CYCLES=5
fi
cycle_count=0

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
  else
    echo "[mail-worker] ERROR SMTP_HOST and SMTP_FROM are required; queued email delivery is unavailable" >&2
    cycle_ok=0
  fi

  # Reconcile stale Midtrans attempts periodically, even when a webhook was
  # delayed or lost. Five 60-second cycles is the default cadence; deployments
  # can tune it without changing the application image.
  if [ -n "${MIDTRANS_SERVER_KEY:-}" ]; then
    cycle_count=$((cycle_count + 1))
    if [ "${cycle_count}" -ge "${MIDTRANS_RECONCILE_EVERY_CYCLES}" ]; then
      cycle_count=0
      if flask --app wsgi reconcile-midtrans --older-than-minutes 10 --limit 25; then
        :
      else
        status=$?
        echo "[mail-worker] ERROR reconcile-midtrans exited with status ${status}" >&2
        cycle_ok=0
      fi
    fi
  fi

  if [ "${cycle_ok}" -eq 1 ]; then
    if date +%s > "${HEARTBEAT_TMP}" && mv "${HEARTBEAT_TMP}" "${HEARTBEAT_FILE}"; then
      echo "[mail-worker] cycle healthy; heartbeat updated"
    else
      echo "[mail-worker] ERROR unable to update heartbeat" >&2
      cycle_ok=0
    fi
  fi

  if [ "${cycle_ok}" -ne 1 ]; then
    echo "[mail-worker] cycle failed; heartbeat deliberately not refreshed" >&2
  fi

  sleep "${INTERVAL_SECONDS}"
done
