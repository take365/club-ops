#!/bin/sh
set -eu

if [ "${DEMO_RESET_DB_ON_START:-1}" = "1" ]; then
  cp /app/src/db.seed.sqlite3 /app/src/db.sqlite3
fi

exec "$@"
