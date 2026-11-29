#!/bin/sh
set -eu
alembic upgrade head
python -m distribuidora.seed
exec uvicorn distribuidora.main:app --host 0.0.0.0 --port 8000
