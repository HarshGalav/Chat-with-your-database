# Deployment guide

The app is three containers (Postgres, the FastAPI API, the Next.js web app) plus an LLM. Locally the LLM is Ollama on the host. For a hosted demo, use `LLM_PROVIDER=api` with any OpenAI-compatible endpoint, because a small VM cannot run a model quickly.

This guide stays provider-neutral. Two shapes work.

## Option A: one VM with Docker Compose (simplest)

A 2 vCPU / 2 GB VM is enough when the LLM is an API.

1. Install Docker, then clone the repo.
2. Create `.env` from `.env.example` and replace **every** `change-me` value:
   ```bash
   for v in POSTGRES_PASSWORD APP_DB_PASSWORD DEMO_OWNER_PASSWORD DEMO_READER_PASSWORD; do
     echo "$v=$(openssl rand -hex 24)"
   done
   ```
   Then set:
   ```
   LLM_PROVIDER=api
   LLM_API_BASE_URL=https://<your provider>/v1
   LLM_API_KEY=<key>
   LLM_API_MODEL=<model>
   COOKIE_SECURE=true
   ALLOWED_ORIGINS=https://your-domain.example
   ```
3. `make up`. Postgres, the API and the web app are bound to `127.0.0.1` only.
4. Put a TLS-terminating reverse proxy in front of the web app only. With Caddy:
   ```
   your-domain.example {
       reverse_proxy 127.0.0.1:3000
   }
   ```
   The browser only talks to the web app. It proxies `/api/*` to the API inside the Compose network, so the API needs no public port and no CORS.
5. Check the safety layers against the deployed database (see "Verify" below).

## Option B: managed services

- **Postgres**: any managed Postgres 16. Run `db/init/01_roles_and_databases.sh` (or its SQL) as the admin user. Some providers do not let you `ALTER ROLE ... SET temp_file_limit` or revoke `EXECUTE` on built-in functions. Note which statements were refused: the validator still blocks those functions, but you lose that layer.
- **API**: build `backend/Dockerfile` and run it on any container host. Its start command migrates `app_db` and seeds `demo_db` on first start. Set the same environment variables as above, plus `DB_HOST` and `DB_PORT`.
- **Web**: build `frontend/Dockerfile` with `--build-arg API_URL=https://<internal API address>` (rewrites are resolved at build time), or deploy `frontend/` to a Node host with `API_URL` set at build.

Run **one API process**. The rate limiter is in memory, so several processes would each keep their own counts. To scale out, move it to Redis first.

## Environment variables

| Variable | Purpose |
|---|---|
| `POSTGRES_PASSWORD` | Postgres superuser; used only by the init script |
| `APP_DB_PASSWORD` | `app_user`, owner of `app_db` (users, conversations, query log) |
| `DEMO_OWNER_PASSWORD` | `demo_owner`, which creates and seeds `demo_db` |
| `DEMO_READER_PASSWORD` | `demo_reader`, the SELECT-only role that runs generated SQL |
| `DB_HOST`, `DB_PORT` | where the API finds Postgres |
| `LLM_PROVIDER` | `ollama`, `api` or `fake` |
| `OLLAMA_URL`, `OLLAMA_MODEL` | local model (default `qwen2.5-coder:3b`) |
| `LLM_API_BASE_URL`, `LLM_API_KEY`, `LLM_API_MODEL` | any OpenAI-compatible chat completions endpoint |
| `COOKIE_SECURE` | `true` behind HTTPS |
| `ALLOWED_ORIGINS` | the site's origin; state-changing requests from other origins are refused |
| `ASKS_PER_MINUTE`, `GUEST_ASKS_PER_MINUTE`, `GUESTS_PER_MINUTE`, `AUTH_PER_MINUTE` | rate limits |

Never commit `.env`. It is gitignored.

## Verify

After deploying, confirm the database role holds even if the application were bypassed:

```bash
psql "postgresql://demo_reader:<password>@<host>/demo_db" -c "DELETE FROM store.refunds"
# ERROR: cannot execute DELETE in a read-only transaction
psql "postgresql://demo_reader:<password>@<host>/demo_db" -c "SET TRANSACTION READ WRITE; DELETE FROM store.refunds"
# ERROR: permission denied for table refunds
psql "postgresql://demo_reader:<password>@<host>/demo_db" -c "SHOW statement_timeout"
# 5s
```

Or point the test suite at it: `DB_HOST=<host> DB_PORT=<port> make test` runs `tests/test_role.py` with every write attempt.

## Operations

- **Logs**: every generated or edited query is in `app_db.query_runs` with its validation result, error, retries and duration.
- **Guests**: guest accounts and their data are deleted 24 hours after creation, the next time someone starts a demo.
- **Reset the demo data**: `make seed` rebuilds `demo_db` identically (fixed seed).
