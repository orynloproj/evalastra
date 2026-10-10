#!/bin/sh
set -eu
python -m alembic upgrade head
if [ "${SEED_DEMO:-true}" = "true" ]; then
  python -m app.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
