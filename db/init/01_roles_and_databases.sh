#!/bin/bash
# Runs once, as the Postgres superuser, the first time the data volume is created.
# Creates the two databases and three roles (db/sql/roles.sql), then hardens demo_db
# (db/sql/demo_db.sql). Tables are created later: app_db by Alembic, demo_db by the seed script.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_pw="$APP_DB_PASSWORD" \
  -v owner_pw="$DEMO_OWNER_PASSWORD" \
  -v reader_pw="$DEMO_READER_PASSWORD" \
  -f /sql/roles.sql

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname demo_db -f /sql/demo_db.sql
