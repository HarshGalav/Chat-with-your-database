#!/bin/bash
# Runs once, as the Postgres superuser, the first time the data volume is created.
# Creates the two databases and three roles. Tables are created later:
# app_db by Alembic, demo_db by the seed script (as demo_owner).
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v app_pw="$APP_DB_PASSWORD" \
  -v owner_pw="$DEMO_OWNER_PASSWORD" \
  -v reader_pw="$DEMO_READER_PASSWORD" <<'SQL'
CREATE ROLE app_user   LOGIN PASSWORD :'app_pw';
CREATE ROLE demo_owner LOGIN PASSWORD :'owner_pw';
-- The role that runs LLM-generated SQL. Settings here apply even if the
-- application forgets to set them: every transaction is read-only and short.
CREATE ROLE demo_reader LOGIN PASSWORD :'reader_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 20;
ALTER ROLE demo_reader SET default_transaction_read_only = on;
ALTER ROLE demo_reader SET statement_timeout = '5s';
ALTER ROLE demo_reader SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE demo_reader SET search_path = lending, store;
ALTER ROLE demo_reader SET temp_buffers = '1MB';
-- Caps disk spill from runaway queries; only a superuser can raise it.
ALTER ROLE demo_reader SET temp_file_limit = '100MB';
-- A default only (any role may SET work_mem); the validator blocks SET statements.
ALTER ROLE demo_reader SET work_mem = '16MB';

CREATE DATABASE app_db  OWNER app_user;
CREATE DATABASE demo_db OWNER demo_owner;

REVOKE ALL ON DATABASE app_db  FROM PUBLIC;
REVOKE ALL ON DATABASE demo_db FROM PUBLIC;
GRANT CONNECT ON DATABASE app_db TO app_user;
GRANT CONNECT ON DATABASE demo_db TO demo_owner, demo_reader;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname demo_db <<'SQL'
-- Nobody but the owner may create objects in public.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO demo_owner;
-- No temp tables for the reader (TEMP is granted to PUBLIC by default).
REVOKE TEMPORARY ON DATABASE demo_db FROM PUBLIC;
-- Functions that are executable by PUBLIC by default and are useful for
-- attacks: sleeping, reading server settings, signalling other backends.
REVOKE EXECUTE ON FUNCTION pg_sleep(double precision) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION pg_sleep_for(interval) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION pg_sleep_until(timestamp with time zone) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION current_setting(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION current_setting(text, boolean) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION set_config(text, text, boolean) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION pg_cancel_backend(integer) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION pg_terminate_backend(integer, bigint) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION lo_import(text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION lo_export(oid, text) FROM PUBLIC;
SQL
