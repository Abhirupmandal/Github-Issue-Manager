#!/bin/sh
set -e

# Upgrade the database schema before the app starts.
alembic -c /app/alembic.ini upgrade head

exec "$@"
