# AlatHub — Deployment Hostinger VPS (staging-first)

This scaffold is not proof that a VPS has been provisioned or production deployed. Use a Linux Hostinger VPS with Docker Engine and Compose; ordinary shared hosting is unsuitable for this Flask app and its persistent PostgreSQL, Redis and ClamAV services.

## Prerequisites
- Linux VPS, Docker Engine/Compose, domain DNS pointing to VPS, inbound TCP 80/443.
- Private S3-compatible bucket and least-privilege credentials. A custom endpoint is optional for providers with a standard SDK endpoint; if configured, it must use HTTPS.
- Operator-managed .env; never commit populated secrets.
- Backup plan for PostgreSQL and object storage, with tested restore. PostgreSQL dumps must be encrypted and copied off the VPS (for example, streamed over SSH to an age-encrypted backup target); a dump stored only on the VPS is not an adequate backup.

## Staging
1. Clone repository and checkout the reviewed release commit.
2. Copy .env.hostinger.example to .env; replace all placeholders. Generate a long random SECRET_KEY and strong DB/Redis passwords. Generate REDIS_PASSWORD with URL-safe characters only (A-Z, a-z, 0-9, underscore, hyphen), for example `openssl rand -hex 32`, because Compose inserts it into a Redis URL. URL-encode the database password in DATABASE_URL; protect .env (e.g. chmod 600).
3. Configure domain and ACME email. Ensure S3 bucket is private. Set OBJECT_STORAGE_ENDPOINT_URL only when required by the provider; any custom endpoint must use HTTPS. OBJECT_STORAGE_REGION defaults to us-east-1 if omitted.
4. Validate the Compose configuration. The dedicated one-shot `migrate` service waits for PostgreSQL health and completes Alembic upgrade before `web` or `mail-worker` starts. The web entrypoint starts Gunicorn only; it does not run migrations. Back up and review an existing database schema before first deployment; do not run migrations against the only copy of live data or run a competing manual migration during Compose startup. Validate and start:
   ```bash
   docker compose --env-file .env -f docker-compose.hostinger.yml config --quiet
   docker compose --env-file .env -f docker-compose.hostinger.yml up -d --build
   docker compose --env-file .env -f docker-compose.hostinger.yml ps
   docker compose --env-file .env -f docker-compose.hostinger.yml logs --tail=200 migrate web mail-worker caddy
   ```
5. Inspect:
   ```bash
   docker compose --env-file .env -f docker-compose.hostinger.yml ps
   docker compose --env-file .env -f docker-compose.hostinger.yml logs --tail=200 web caddy
   ```
6. Verify HTTPS, /health/live, /health and scripts/smoke_test.py. Perform authenticated staging acceptance using synthetic buyer/supplier/admin accounts.
7. Create first admin interactively: `docker compose --env-file .env -f docker-compose.hostinger.yml exec web flask --app wsgi create-admin`. Never seed demo accounts into production; never reset or delete an existing database.
8. Before production, test backup/restore, private uploads and malware scanning, manual bank-transfer and Midtrans sandbox payment workflows and rollback.

## Application notes
- Compose supplies PostgreSQL, Redis and ClamAV. External S3-compatible private storage is required by the production guard.
- The app is not directly published; Caddy is the public HTTP(S) entry point and obtains TLS. App ProxyFix trusts one proxy hop.
- ClamAV first-run signature updates may take time. Confirm daemon readiness before file acceptance; uploads must fail closed if scanner is unavailable.
- Do not expose PostgreSQL, Redis or ClamAV ports. Restrict SSH and use firewall.
- Midtrans Snap checkout/webhook are integrated in source but must remain disabled until merchant approval, credentials and sandbox acceptance are complete. Manual bank verification remains available. No escrow, automatic refund transfer or supplier payout is provided.
- CI must execute and pass on an allocated runner before release. Compose does not replace staging acceptance.

## Scheduled application jobs

The default Hostinger Compose stack includes a dedicated `mail-worker` service, started by `scripts/mail_worker.sh`. It runs the stock-reservation and email-outbox jobs every 60 seconds, and runs Midtrans reconciliation every five cycles by default (once every five minutes). The worker writes a heartbeat only after a successful cycle; Docker marks it unhealthy if no successful heartbeat is seen for three minutes. A failed job is logged and deliberately leaves the heartbeat stale, while the loop continues so transient database, SMTP, or provider problems can recover:

- `expire-part-stock-reservations --limit 100`: releases spare-part stock and cancels unpaid awarded orders after the 24-hour reservation window. Orders with a submitted or verified payment are deliberately skipped.
- `process-mail-outbox --limit 50`: delivers due transactional email and applies retry/backoff behavior. SMTP configuration is required for a healthy worker cycle; if it is missing, queued messages remain pending and the worker is marked unhealthy.
- `reconcile-midtrans --older-than-minutes 10 --limit 25`: when `MIDTRANS_SERVER_KEY` is configured, queries the canonical Midtrans API for stale submitted/rejected attempts. The default cadence is every five worker cycles; tune it with `MIDTRANS_RECONCILE_EVERY_CYCLES` (minimum 1). Provider/API errors fail the cycle and prevent a healthy heartbeat, so operators can detect stalled reconciliation.

**Do not add cron entries for these jobs while `mail-worker` is running.** That would create a second scheduler and duplicate work unnecessarily. Monitor the worker with:

```bash
docker compose --env-file .env -f docker-compose.hostinger.yml ps mail-worker
docker inspect --format '{{.State.Health.Status}}' "$(docker compose --env-file .env -f docker-compose.hostinger.yml ps -q mail-worker)"
docker compose --env-file .env -f docker-compose.hostinger.yml logs --since=1h mail-worker
```

If the operator intentionally disables `mail-worker`, configure exactly one external scheduler for each command instead. Example cron entries (adjust the absolute project directory):

```cron
*/5 * * * * cd /opt/alathub && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T web flask --app wsgi expire-part-stock-reservations --limit 100
* * * * * cd /opt/alathub && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T web flask --app wsgi process-mail-outbox --limit 50
*/5 * * * * cd /opt/alathub && docker compose --env-file .env -f docker-compose.hostinger.yml exec -T web flask --app wsgi reconcile-midtrans --older-than-minutes 10 --limit 25
```

Use a single scheduler/worker instance for each job unless PostgreSQL concurrency behavior has been explicitly load-tested. Monitor cron output and the admin email outbox; do not silently discard failures. The Compose worker healthcheck applies only while the built-in worker is enabled; an external scheduler must provide its own alerting. These jobs are not proof of deployment and must be exercised in staging before production.
