-- Roles and databases. Run as an admin with psql variables app_pw, owner_pw and reader_pw set.
-- Used by db/init (Docker, as superuser) and by `make deploy-db` (a managed Postgres such as Neon).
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
