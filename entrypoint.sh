#!/bin/sh
# Container startup: wait for DB -> migrate -> collectstatic -> seed + train -> serve.
set -e

echo "[entrypoint] Waiting for database..."
python manage.py wait_for_db

echo "[entrypoint] Applying migrations..."
python manage.py migrate --noinput

echo "[entrypoint] Collecting static files..."
python manage.py collectstatic --noinput --verbosity 0

if [ "${SEED_DEMO:-1}" = "1" ]; then
  echo "[entrypoint] Seeding demo data (idempotent) and training model if needed..."
  if [ "${FORCE_RETRAIN:-0}" = "1" ]; then
    python manage.py seed_demo --force-retrain
  else
    python manage.py seed_demo
  fi
fi

# Background loop that flips lapsed donations to EXPIRED (they are also hidden at query time).
( while true; do python manage.py expire_donations >/dev/null 2>&1 || true; sleep 60; done ) &

if [ -z "${SECRET_KEY}" ] || [ "${SECRET_KEY}" = "insecure-dev-key-change-me" ]; then
  echo "[entrypoint] WARNING: using the default SECRET_KEY. Set SECRET_KEY in .env for anything beyond a local demo."
fi

echo "[entrypoint] Starting: $*"
exec "$@"
