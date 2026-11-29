#!/bin/sh
set -eu
echo 'Applying reviewed Alembic migrations...'
flask --app wsgi db upgrade
echo 'Starting AlatHub WSGI server...'
exec gunicorn wsgi:app --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:8000
