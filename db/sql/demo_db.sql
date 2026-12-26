-- Hardening inside demo_db. Run as an admin, connected to demo_db.
-- On managed Postgres some of these need superuser and fail; `make deploy-db` reports which.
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
