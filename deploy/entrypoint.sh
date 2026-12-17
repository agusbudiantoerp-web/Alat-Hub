#!/bin/sh
set -eu
echo 'Starting AlatHub WSGI server (database migrations run by the Compose migrate service)...'
exec gunicorn wsgi:app --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:8000
