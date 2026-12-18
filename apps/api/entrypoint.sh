#!/bin/sh
set -eu
alembic upgrade head
if [ "${SEED_DEMO:-false}" = "true" ]; then python -m app.seed; fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --no-access-log --limit-concurrency 100 --timeout-keep-alive 5
