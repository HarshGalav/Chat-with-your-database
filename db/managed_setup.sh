#!/bin/sh
# Sets up a managed Postgres (such as Neon) where the admin is not a superuser.
# Runs inside the postgres:16 image (see `make deploy-db`). Unlike db/init it does not stop on errors:
# a few hardening statements need superuser, and psql prints each one that is refused.
set -u
# PG16: give the admin SET and INHERIT on the roles it creates, so it can make them database owners.
export PGOPTIONS="-c createrole_self_grant=set,inherit"
psql "$ADMIN_DATABASE_URL" -v app_pw="$APP_DB_PASSWORD" -v owner_pw="$DEMO_OWNER_PASSWORD" \
  -v reader_pw="$DEMO_READER_PASSWORD" -f /sql/roles.sql
psql "$ADMIN_DATABASE_URL" -c '\connect demo_db' -f /sql/demo_db.sql
