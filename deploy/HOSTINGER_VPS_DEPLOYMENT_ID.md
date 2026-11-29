# AlatHub — Deployment Hostinger VPS (staging-first)

This scaffold is not proof that a VPS has been provisioned or production deployed. Use a Linux Hostinger VPS with Docker Engine and Compose; ordinary shared hosting is unsuitable for this Flask app and its persistent PostgreSQL, Redis and ClamAV services.

## Prerequisites
- Linux VPS, Docker Engine/Compose, domain DNS pointing to VPS, inbound TCP 80/443.
- Private S3-compatible bucket with HTTPS endpoint and least-privilege credentials.
- Operator-managed .env; never commit populated secrets.
- Backup plan for PostgreSQL and object storage, with tested restore.

## Staging
1. Clone repository and checkout the reviewed release commit.
2. Copy .env.hostinger.example to .env; replace all placeholders. Generate a long random SECRET_KEY and strong DB/Redis passwords. URL-encode the database password in DATABASE_URL; protect .env (e.g. chmod 600).
3. Configure domain and ACME email. Ensure S3 bucket is private and endpoint uses HTTPS.
4. Validate the Compose configuration. The web entrypoint runs the repository's Alembic upgrade before Gunicorn starts. Back up and review an existing database schema before first deployment; do not run migrations against the only copy of live data. Keep a single web instance during startup migrations. Validate and start:
   ```bash
   docker compose --env-file .env -f docker-compose.hostinger.yml config --quiet
   docker compose --env-file .env -f docker-compose.hostinger.yml up -d --build
   ```
5. Inspect:
   ```bash
   docker compose --env-file .env -f docker-compose.hostinger.yml ps
   docker compose --env-file .env -f docker-compose.hostinger.yml logs --tail=200 web caddy
   ```
6. Verify HTTPS, /health/live, /health and scripts/smoke_test.py. Perform authenticated staging acceptance using synthetic buyer/supplier/admin accounts.
7. Create first admin interactively: `docker compose --env-file .env -f docker-compose.hostinger.yml exec web flask --app wsgi create-admin`. Never seed demo accounts into production; never reset or delete an existing database.
8. Before production, test backup/restore, private uploads and malware scanning, payment manual-review workflow and rollback.

## Application notes
- Compose supplies PostgreSQL, Redis and ClamAV. External S3-compatible private storage is required by the production guard.
- The app is not directly published; Caddy is the public HTTP(S) entry point and obtains TLS. App ProxyFix trusts one proxy hop.
- ClamAV first-run signature updates may take time. Confirm daemon readiness before file acceptance; uploads must fail closed if scanner is unavailable.
- Do not expose PostgreSQL, Redis or ClamAV ports. Restrict SSH and use firewall.
- Payment is currently manual bank verification; this deployment does not add gateway, escrow or automatic payout.
- CI must execute and pass on an allocated runner before release. Compose does not replace staging acceptance.
