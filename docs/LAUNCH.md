# Launch

What's left before inviting people, what to upgrade when, and draft posts. Every number below comes from a saved run in [eval/runs/](../eval/runs/).

## Before you post

1. On Render, set `CONNECTION_ENCRYPTION_KEY`, or "Connect your database" stays off. See [DEPLOY.md](DEPLOY.md).
2. Optional: set `RESEND_API_KEY` for email verification and password reset. Without a verified domain, Resend only delivers to your own address, so verify a domain first.
3. Set `ADMIN_EMAILS` to your email, and add an UptimeRobot monitor on `/health` ([OPERATIONS.md](OPERATIONS.md)).
4. Connect a test database of your own from the live site, ask a few questions, then disconnect it.
5. Choose a license if you want others to reuse the code. The repository has none yet, which means all rights reserved.

## Custom domain (optional, about $10 a year)

1. Buy a domain from any registrar.
2. In Vercel, open the project, go to **Settings → Domains**, add the domain, and set the DNS records it shows.
3. On Render, set `ALLOWED_ORIGINS` to `https://your-domain`. Without this, sign-in breaks: the API refuses requests from origins it doesn't know. To keep the old `*.vercel.app` URL working, list both, separated by a comma. The first one is used for links in emails.

## When to upgrade

| You notice | Upgrade | Cost |
|---|---|---|
| The first visit takes about a minute | Render Starter, which never sleeps (or the UptimeRobot ping in OPERATIONS.md) | $7 a month |
| "Rate limit reached" errors | A paid tier on the LLM provider, or ask heavy users to add their own key (Account page) | pay per use |
| Neon storage passes 0.5 GB, or it runs out of compute hours | Neon Launch plan | pay as you go, from about $5 a month |
| You need email from your own domain | A domain verified in Resend (free tier: 3,000 emails a month) | free |

Prices change, so check each provider's pricing page before upgrading.

## Draft posts

### LinkedIn

> I built **Chat with your database**: ask a Postgres database a question in plain English and get a table, a chart and the exact SQL.
>
> The interesting part wasn't the LLM call. It was making it safe to point a language model at a real database:
> • a SQL parser that allows exactly one SELECT on allowed tables and functions (78 attack tests, written before the validator)
> • every query in a read-only transaction with a 5-second timeout
> • connecting your own database is refused unless the login is read-only, and internal network addresses are blocked
>
> And measuring instead of claiming: on 50 held-out questions, a free 3B model running on my laptop got 71.4% of the answerable ones right. Every run is saved, including the experiment where my own feature didn't help.
>
> Try the sample database without signing up: <link>
> Code: <repo link>

### X / Twitter

> Built a "chat with your database" app where the LLM's SQL is treated as untrusted: parser allowlist, read-only transactions, a read-only DB user, 78 attack tests.
>
> Measured: 71.4% execution accuracy on 50 held-out questions with a 3B local model.
>
> Demo, no signup: <link>

### Reddit (r/PostgreSQL, r/SideProject)

Title: *I made a tool that answers questions about your Postgres database in plain English, and it can't write to it*

> It checks that the login you give it is read-only (no superuser, no INSERT/UPDATE/DELETE/TRUNCATE anywhere, no dangerous built-in roles), runs every query in a READ ONLY transaction with a 5 s timeout, and parses the model's SQL to allow one SELECT on tables you chose. The schema comes from the catalog and `pg_stats`, so it never scans your tables.
>
> Honest numbers and what still goes wrong (joins and multi-step questions) are in the repo. Feedback welcome, especially on the read-only check: <repo link>

### Product Hunt

- **Tagline:** Ask your Postgres database questions in plain English. Read-only by design.
- **First comment:** why it exists, the four safety layers, the measured accuracy and its limits, and that it is free.

## After launch

- Read every 👎 on the Admin page and in the query log, and turn the patterns into eval questions. Keep them in the dev split, and don't tune on test.
- Talk to the first 10 people who connect a database: what did they ask that failed?
- The landing page footer and the Account page link to feedback (GitHub issues).
