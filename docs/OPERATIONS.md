# Operations

Running the hosted app day to day: monitoring, errors, usage, staging, backups, and helping users connect their databases. The setup itself is in [DEPLOY.md](DEPLOY.md).

## Uptime monitoring (free)

1. Create a free account at uptimerobot.com.
2. Add a monitor: type **HTTP(s)**, URL `https://<your-api>.onrender.com/health`, interval 5 minutes.
3. Add a second one for the web app's `/login` page.

`/health` returns `{"app_db":"ok","demo_db":"ok"}`, or 503 when a database is unreachable. The 5-minute checks have a side effect on Render's free plan: the API never idles long enough to sleep, so visitors skip the one-minute cold start. It then runs all month, up to 744 of the 750 free instance hours, so keep only one free service running.

## Error tracking (Sentry, optional)

Set `SENTRY_DSN` on Render to a DSN from a free Sentry project. Without it, nothing is sent.

What reaches Sentry is limited on purpose (see `scrub` in [main.py](../backend/app/main.py), tested in [test_ops.py](../backend/tests/test_ops.py)):
- **Sent:** the error type, its message and the stack trace.
- **Removed:** request data (URL, headers, cookies, body), user info, local variables in stack frames, and log breadcrumbs, which could hold SQL.
- Error messages are kept, and a database error message can quote a value. Treat the Sentry project as sensitive.

Only the API reports to Sentry. The web app has little logic of its own, and failed API calls show up on the API side.

## Admin page

Set `ADMIN_EMAILS` on Render to your account's email (comma-separated for several), then sign in and open **Admin** in the header (the page is `/admin`; the data comes from `/api/admin/stats`). For anyone else both return 404 or "Not available". It shows:
- questions and sign-ups per day for the last 14 days;
- query outcomes for the last 7 days (ran, refused, database error, timeout), split by model-written and user-edited SQL;
- thumbs up and down for the last 30 days;
- the 10 slowest queries on the sample database.

It never shows SQL or questions about users' own databases, because those would reveal their schemas.

## Staging

A staging copy costs nothing and catches migration problems before production:
1. **Neon:** create a branch of production, for example `neon branches create --name staging`. It starts as an exact copy, with the same roles and data.
2. **Render:** create a second web service from the same repo (New → Web Service, Docker, root `backend`). Give it the staging branch's host as `DB_HOST`, the same passwords, its own `CONNECTION_ENCRYPTION_KEY`, and `SENTRY_ENVIRONMENT=staging`. Turn off auto-deploy, and deploy branches by hand.
3. **Vercel:** set `API_URL` to the staging API for **Preview** deployments only, and add the preview domain to the staging API's `ALLOWED_ORIGINS`.

Two free Render services share the 750 free hours, so suspend staging when you aren't using it. To refresh it, reset the Neon branch from its parent.

## Backups and restore

Neon keeps the database's change history, so you can restore to any point within the history window. On this project that window is **6 hours** (`history_retention_seconds = 21600`, the free plan's setting). Older mistakes can't be undone, so take a dump before risky changes:

```bash
pg_dump "$ADMIN_DATABASE_URL_FOR_APP_DB" --format=custom --file=app_db-$(date +%F).dump
```

**Restore drill, 26 December 2026.** A branch was created from production as it was one hour earlier, using `neon branches create --parent <timestamp>`. Then the branch and production were compared:

| | Migration | Users | Query runs | Loans | 90+ days overdue |
|---|---|---|---|---|---|
| Production | `9e4f5a6b7c8d` | 6 | 7 | 50,000 | 3,215 |
| Restored (1 hour earlier) | `0189dea18dc6` | 4 | 6 | 50,000 | 3,215 |

The branch had the older schema version and fewer accounts and queries, as expected for that time, and identical demo data. The branch was then deleted.

To restore for real, use the Neon console's **Restore** on the main branch, or point `DB_HOST` at a restored branch.

## Helping users connect their database

Every connection needs:
- a **read-only user**. The Databases page shows the SQL to create one. A user that can write is refused.
- **TLS**. `require` works everywhere. `verify-full` needs the provider's certificate to be publicly trusted.
- the database to **accept connections from the API**. If it has an IP allowlist, add the API's outbound addresses: in the Render dashboard, open the service and look for its outbound IP addresses (under **Connect**).

**Neon.** Create the role in the SQL editor with the snippet from the Databases page. Use the host from **Connect**: pooled (`-pooler`) and direct both work, because each query is a single read-only transaction.

**Supabase.** On the free plan the direct host (`db.<ref>.supabase.co`) only has an IPv6 address, and Render connects over IPv4. Use the **session pooler** from **Connect** instead: host `aws-0-<region>.pooler.supabase.com`, port 5432, user `chat_reader.<project-ref>`. Create the role in the SQL editor first.

**Amazon RDS.** The instance must be *publicly accessible*. Its security group needs inbound TCP 5432 from the API's outbound addresses. Use SSL mode `require`.

**Your own server.** Allow the API's outbound addresses in `pg_hba.conf` and the firewall, and turn on TLS (`ssl = on`).

If a connection fails, the Databases page gives the reason in plain words: wrong password, unreachable host, a user that can write, or an SSL mismatch.
