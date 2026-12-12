#!/usr/bin/env sh
set -eu
COMPOSE="docker compose --env-file .env -f docker-compose.hostinger.yml"
test -f .env || { echo "ERROR: .env missing; copy/configure .env.hostinger.example"; exit 1; }
test -f deploy/Caddyfile || { echo "ERROR: deploy/Caddyfile missing"; exit 1; }
for key in SECRET_KEY ALATHUB_DOMAIN PUBLIC_BASE_URL ACME_EMAIL POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD DATABASE_URL REDIS_PASSWORD OBJECT_STORAGE_BUCKET OBJECT_STORAGE_ACCESS_KEY OBJECT_STORAGE_SECRET_KEY SMTP_HOST SMTP_FROM SMTP_PORT; do
  grep -Eq "^[[:space:]]*$key=.+[^[:space:]]" .env || { echo "ERROR: $key missing/empty; configure SMTP because transactional email delivery is a V1 production requirement"; exit 1; }
done
public_base_url=$(sed -n 's/^[[:space:]]*PUBLIC_BASE_URL=//p' .env | tail -n 1)
alathub_domain=$(sed -n 's/^[[:space:]]*ALATHUB_DOMAIN=//p' .env | tail -n 1)
if [ "${#alathub_domain}" -gt 253 ] || ! printf '%s' "$alathub_domain" | grep -Eq '^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\\.)+[A-Za-z]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?case "$public_base_url" in
  "https://$alathub_domain"|"https://$alathub_domain/"*) ;;
  *) echo "ERROR: PUBLIC_BASE_URL must use HTTPS and match ALATHUB_DOMAIN"; exit 1 ;;
esac
smtp_port=$(sed -n 's/^[[:space:]]*SMTP_PORT=//p' .env | tail -n 1)
case "$smtp_port" in
  *[!0-9]*|"") echo "ERROR: SMTP_PORT must be an integer from 1 to 65535"; exit 1 ;;
esac
if [ "$smtp_port" -lt 1 ] || [ "$smtp_port" -gt 65535 ]; then
  echo "ERROR: SMTP_PORT must be an integer from 1 to 65535"; exit 1
fi
if grep -Eq '^[[:space:]]*OBJECT_STORAGE_ENDPOINT_URL=.+$' .env; then
  endpoint=$(sed -n 's/^[[:space:]]*OBJECT_STORAGE_ENDPOINT_URL=//p' .env | tail -n 1)
  case "$endpoint" in
    https://*) ;;
    *) echo "ERROR: custom OBJECT_STORAGE_ENDPOINT_URL must use HTTPS"; exit 1 ;;
  esac
fi
redis_password=$(sed -n 's/^[[:space:]]*REDIS_PASSWORD=//p' .env | tail -n 1)
case "$redis_password" in
  ""|*[!A-Za-z0-9_-]*)
    echo "ERROR: REDIS_PASSWORD must contain only URL-safe letters, digits, underscore or hyphen; generate with: openssl rand -hex 32"
    exit 1
    ;;
esac
if grep -Eq 'REPLACE_WITH|example\.id|example\.com' .env; then
  echo "ERROR: placeholder values remain in .env"; exit 1
fi
$COMPOSE config --quiet
echo "Preflight passed for syntax/config only; it does not validate credentials, DNS, TLS, SMTP authentication/delivery, migrations, backups or acceptance."
; then
  echo "ERROR: ALATHUB_DOMAIN must be a valid DNS hostname without scheme, port, path or trailing dot"
  exit 1
fi
case "$public_base_url" in
  "https://$alathub_domain"|"https://$alathub_domain/"*) ;;
  *) echo "ERROR: PUBLIC_BASE_URL must use HTTPS and match ALATHUB_DOMAIN"; exit 1 ;;
esac
smtp_port=$(sed -n 's/^[[:space:]]*SMTP_PORT=//p' .env | tail -n 1)
case "$smtp_port" in
  *[!0-9]*|"") echo "ERROR: SMTP_PORT must be an integer from 1 to 65535"; exit 1 ;;
esac
if [ "$smtp_port" -lt 1 ] || [ "$smtp_port" -gt 65535 ]; then
  echo "ERROR: SMTP_PORT must be an integer from 1 to 65535"; exit 1
fi
if grep -Eq '^[[:space:]]*OBJECT_STORAGE_ENDPOINT_URL=.+$' .env; then
  endpoint=$(sed -n 's/^[[:space:]]*OBJECT_STORAGE_ENDPOINT_URL=//p' .env | tail -n 1)
  case "$endpoint" in
    https://*) ;;
    *) echo "ERROR: custom OBJECT_STORAGE_ENDPOINT_URL must use HTTPS"; exit 1 ;;
  esac
fi
redis_password=$(sed -n 's/^[[:space:]]*REDIS_PASSWORD=//p' .env | tail -n 1)
case "$redis_password" in
  ""|*[!A-Za-z0-9_-]*)
    echo "ERROR: REDIS_PASSWORD must contain only URL-safe letters, digits, underscore or hyphen; generate with: openssl rand -hex 32"
    exit 1
    ;;
esac
if grep -Eq 'REPLACE_WITH|example\.id|example\.com' .env; then
  echo "ERROR: placeholder values remain in .env"; exit 1
fi
$COMPOSE config --quiet
echo "Preflight passed for syntax/config only; it does not validate credentials, DNS, TLS, SMTP authentication/delivery, migrations, backups or acceptance."
