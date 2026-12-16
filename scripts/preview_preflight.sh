#!/usr/bin/env sh
set -eu

BRANCH_EXPECTED="integration/alathub-v1"
BRANCH_ACTUAL="$(git branch --show-current)"
[ "$BRANCH_ACTUAL" = "$BRANCH_EXPECTED" ] || {
  echo "ERROR: preview deployment must run from $BRANCH_EXPECTED (current: $BRANCH_ACTUAL)"
  exit 1
}
test -f .env.preview || {
  echo "ERROR: .env.preview missing; copy .env.preview.example and configure preview-only credentials"
  exit 1
}
for key in SECRET_KEY PUBLIC_BASE_URL POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD DATABASE_URL REDIS_PASSWORD OBJECT_STORAGE_BUCKET OBJECT_STORAGE_ACCESS_KEY OBJECT_STORAGE_SECRET_KEY OBJECT_STORAGE_ENDPOINT_URL OBJECT_STORAGE_REGION; do
  grep -Eq "^[[:space:]]*$key=.+[^[:space:]]" .env.preview || {
    echo "ERROR: $key missing/empty in .env.preview"
    exit 1
  }
done

value() { sed -n "s/^[[:space:]]*$1=//p" .env.preview | tail -n 1; }
public_base_url="$(value PUBLIC_BASE_URL)"
case "$public_base_url" in
  https://*) ;;
  *) echo "ERROR: PUBLIC_BASE_URL must be an HTTPS preview URL"; exit 1 ;;
esac
case "$public_base_url" in
  *localhost*|*127.0.0.1*|*example.com*|*your-domain*)
    echo "ERROR: replace the preview URL placeholder with the actual preview domain"
    exit 1
    ;;
esac
[ "$(value POSTGRES_DB)" = "alathub_preview" ] || {
  echo "ERROR: POSTGRES_DB must be alathub_preview; never point preview at production"
  exit 1
}
case "$(value DATABASE_URL)" in
  *"@postgres:5432/alathub_preview") ;;
  *) echo "ERROR: DATABASE_URL must target the isolated postgres service/database alathub_preview"; exit 1 ;;
esac
[ "$(value REDIS_PASSWORD)" != "" ] || { echo "ERROR: REDIS_PASSWORD is empty"; exit 1; }
case "$(value REDIS_PASSWORD)" in
  *[!A-Za-z0-9_-]*) echo "ERROR: REDIS_PASSWORD must use URL-safe letters, digits, underscore or hyphen"; exit 1 ;;
esac
if grep -Eq 'REPLACE_WITH|example\.id|example\.com|your-domain' .env.preview; then
  echo "ERROR: placeholder values remain in .env.preview"
  exit 1
fi
chmod 600 .env.preview
docker compose -p alathub-preview --env-file .env.preview -f docker-compose.preview.yml config --quiet
echo "Preview preflight passed: branch=$BRANCH_ACTUAL; compose syntax and isolated DB target verified."
echo "This does not verify DNS, TLS, credentials, migrations, SMTP, Midtrans, backups, or application acceptance."
