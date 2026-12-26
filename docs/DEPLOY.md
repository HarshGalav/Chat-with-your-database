# Deployment guide

The app is three containers (Postgres, the FastAPI API, the Next.js web app) plus an LLM. Locally the LLM is Ollama on the host. For a hosted demo, use `LLM_PROVIDER=api` with any OpenAI-compatible endpoint, because a small VM cannot run a model quickly.

There are three ways to deploy it:
- **Free deployment:** free tiers of Vercel, Render, Neon and Groq, with no credit card needed. It has real limits, listed below.
- **Option A:** one server running Docker Compose.
- **Option B:** managed services.

## Free deployment: Vercel + Render + Neon + Groq

| Piece | Service (free tier) | What you give up |
|---|---|---|
| Web app | Vercel Hobby | Non-commercial use only. Fine for a portfolio. |
| API | Render free web service (Docker) | It sleeps after 15 minutes without traffic, and the first request then takes about a minute. |
| Postgres | Neon Free (1 GB per project; the data uses about 130 MB) | Compute pauses after 5 idle minutes, and waking it takes about a second. Two hardening steps need superuser (see step 3). |
| LLM | Groq free API | The free plan has daily request and token caps, about 40–100 questions a day. After that, visitors see "rate limit reached, try again later". |

All four sign-ups need no card, and the free tiers pause rather than bill when you reach a limit. Free-tier terms change often, so check each service's pricing page when you sign up.

### 1. Groq: get an API key
Sign up at console.groq.com and create an API key. Check the model's limits under **Settings → Limits**. `render.yaml` uses `openai/gpt-oss-120b`. Any Groq chat model that supports JSON mode works.

### 2. Neon: create the database
Create a project with **Postgres 16** in the same region as the Render service (`render.yaml` uses Singapore; pick **AWS Asia Pacific (Singapore)**). Open **Connect**, turn **Connection pooling off**, and copy the connection string. The setup and the app are tested on the direct connection, and a transaction-mode pooler doesn't support session-level settings.

### 3. Set up, migrate and seed the database from your machine
```bash
cp .env.deploy.example .env.deploy    # gitignored; fill in the Neon URL, host and 3 new passwords
make deploy-db
```
This needs Docker running locally. `make deploy-db` does four things:
1. Creates the three roles and two databases, using the same SQL as `db/init`.
2. Migrates `app_db`.
3. Seeds `demo_db` from this machine, because seeding needs more memory than Render's free instance has.
4. Runs the database safety tests against Neon.

**Expect 4 of the 53 tests to fail.** Neon's admin isn't a superuser, so it can't do these:
- Revoke `EXECUTE` on `pg_sleep`, `set_config` and `pg_terminate_backend`. The validator still rejects all three. The 5 s statement timeout still caps `pg_sleep`. And `pg_terminate_backend` can only reach the reader's own connections.
- Set `temp_file_limit`. Runaway disk use is then bounded only by the 5 s timeout, plus Neon's own limits.

Everything else holds on Neon: SELECT-only privileges, read-only transactions, the 5 s timeout, no temp tables, no access to `public` or `app_db`. The tests prove it. This was tested before release against a Postgres 16 whose admin can only create roles and databases, which is how Neon's admin works.

### 4. Render: deploy the API
On dashboard.render.com, choose **New → Blueprint** and pick this repository. Render reads [`render.yaml`](../render.yaml) and asks for the secret values:
- `DB_HOST` and the three role passwords, from `.env.deploy`.
- `LLM_API_KEY`: the Groq key.
- `RESEND_API_KEY` (optional): turns on email verification and password reset. Create a free key at resend.com. Without a verified sending domain, Resend only delivers to your own address, so set `EMAIL_FROM` to an address on a domain you verified there before inviting others.
- `CONNECTION_ENCRYPTION_KEY`: encrypts the passwords of databases that users connect. Generate it once on your machine with `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (run it in `backend/` with `uv run`). Keep a copy somewhere safe and never change it: stored connections can only be decrypted with the same key. Leave it empty to turn the feature off.
- `ALLOWED_ORIGINS`: your Vercel URL, `https://<project>.vercel.app`. You choose the project name in step 5. If you don't know it yet, set it after step 5 and redeploy.

When the deploy finishes, `https://<service>.onrender.com/health` should return `{"app_db":"ok","demo_db":"ok"}`.

### 5. Vercel: deploy the web app
On vercel.com, choose **Add New → Project** and import the repository. Then:
1. Set **Root Directory** to `frontend`.
2. Add the environment variable `API_URL=https://<service>.onrender.com`. It is read at build time, and the build fails without it.
3. Deploy.

The browser only ever talks to Vercel, which proxies `/api/*` to Render. That keeps the session cookie first-party and means no CORS setup is needed. Vercel waits up to 120 s for a proxied response, which covers Render waking up.

### 6. Check it
- Open the Vercel URL, click **Try the demo**, and ask "How many loans are 90+ days overdue?". The answer should be 3,215.
- In **History**, the query should show as a validated, successful run.
- Run the `psql` checks under [Verify](#verify) against the Neon host.

**Behaviour specific to this setup:**
- Render sees every visitor as coming from its proxy's address. The per-IP limit on new guest accounts (`GUESTS_PER_MINUTE`, default 10) therefore works as one limit shared by all visitors. With a capped free LLM quota, that is useful.
- Preview deployments have different URLs, which aren't in `ALLOWED_ORIGINS`, so sign-in and asking are refused there. Use the production URL.
- To switch to Google Gemini's free tier, change three variables on Render. No code changes are needed:
  - `LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`
  - `LLM_API_MODEL`: for example, a Gemini Flash model
  - `LLM_API_KEY`: an AI Studio key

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
| `DB_SSLMODE` | `require` for a managed Postgres such as Neon (default `prefer`) |
| `PORT` | port the API listens on (default 8000; Render sets it) |
| `LLM_PROVIDER` | `ollama`, `api` or `fake` |
| `OLLAMA_URL`, `OLLAMA_MODEL` | local model (default `qwen2.5-coder:3b`) |
| `LLM_API_BASE_URL`, `LLM_API_KEY`, `LLM_API_MODEL` | any OpenAI-compatible chat completions endpoint |
| `COOKIE_SECURE` | `true` behind HTTPS |
| `ALLOWED_ORIGINS` | the site's origin; state-changing requests from other origins are refused |
| `ASKS_PER_MINUTE`, `GUEST_ASKS_PER_MINUTE`, `GUESTS_PER_MINUTE`, `AUTH_PER_MINUTE` | rate limits |
| `CONNECTION_ENCRYPTION_KEY` | Fernet key for the credentials of user-connected databases; empty turns the feature off |
| `ALLOW_PRIVATE_DB_HOSTS` | `true` only for local development: allows connecting to localhost and private networks, and without TLS. Never in production. |
| `MAX_CONNECTIONS_PER_USER`, `CONNECTS_PER_MINUTE` | limits on connected databases (default 5) and connection attempts (default 5/min) |
| `RESEND_API_KEY`, `EMAIL_FROM` | email verification and password reset through Resend; without a key these are off |
| `EMAIL_LOG` | `true` only for local development: prints email links in the API log instead of sending them |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT` | error tracking (optional); see [OPERATIONS.md](OPERATIONS.md) for what is sent |
| `ADMIN_EMAILS` | comma-separated emails of signed-up users who can open the Admin page |
| `DAILY_QUESTIONS`, `GUEST_DAILY_QUESTIONS` | questions per user per UTC day (default 50 and 15); a user's own LLM key lifts it |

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

Monitoring, error tracking, the admin page, staging, backups and the restore drill, and how users connect Neon, Supabase or RDS: see [OPERATIONS.md](OPERATIONS.md).

- **Logs**: every generated or edited query is in `app_db.query_runs` with its validation result, error, retries and duration.
- **Guests**: guest accounts and their data are deleted 24 hours after creation, the next time someone starts a demo.
- **Reset the demo data**: `make seed` rebuilds `demo_db` identically (fixed seed).
