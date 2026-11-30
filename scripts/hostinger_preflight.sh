#!/usr/bin/env sh
set -eu
COMPOSE="docker compose --env-file .env -f docker-compose.hostinger.yml"
test -f .env || { echo "ERROR: .env missing; copy/configure .env.hostinger.example"; exit 1; }
test -f deploy/Caddyfile || { echo "ERROR: deploy/Caddyfile missing"; exit 1; }
for key in SECRET_KEY ALATHUB_DOMAIN PUBLIC_BASE_URL ACME_EMAIL POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD DATABASE_URL REDIS_PASSWORD OBJECT_STORAGE_BUCKET OBJECT_STORAGE_ACCESS_KEY OBJECT_STORAGE_SECRET_KEY; do
  grep -Eq "^[[:space:]]*$key=.+" .env || { echo "ERROR: $key missing/empty"; exit 1; }
done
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
echo "Preflight passed for syntax/config only; it does not validate credentials, DNS, TLS, migrations, backups or acceptance."
