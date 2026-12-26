# Chat with your database

Ask a question in plain English and get the answer as a table, a chart and the exact SQL that produced it. It runs on a free 3B model on an 8 GB laptop, and it treats everything the model writes as untrusted.

**Live demo: https://chat-with-your-database-bay.vercel.app** ("Try the sample database" needs no sign-up; a free account can connect your own Postgres)

> The demo runs entirely on free tiers (Vercel, Render, Neon, Groq's `openai/gpt-oss-120b`). The first request after 15 idle minutes takes about a minute while the API wakes up. The free LLM quota allows only a few dozen questions a day, so you may see a "rate limit" message. The eval numbers below are for the local 3B model, not the hosted one.

![Answer card for "Total loan principal disbursed per month": a one-line summary, a line chart from Jan 2021 to Jun 2025, and the generated SQL](docs/screenshot.png)

*A real, unedited answer from the local 3B model. The chart and SQL are right. The one-line summary is not: ₹1,263,941,000 is January 2025 alone, not the 2021–2025 total (₹37,313,897,000). That is why the table and SQL are always shown next to it.*

**What makes it interesting:**
- **Four independent safety layers.** 78 attack tests were written before the validator. A separate test runs writes and DDL straight through the database role with the validator bypassed, and Postgres refuses them.
- **Measured accuracy.** 80 questions with gold SQL, compared by result set rather than SQL text, plus an ablation of what each part of the prompt adds. Every number below comes from a saved run file.
- **No frameworks around the LLM.** No LangChain or LlamaIndex. The pipeline is one file, [backend/app/pipeline.py](backend/app/pipeline.py).
- **Connect your own Postgres, safely.** Logins that can write are refused. Internal network addresses are blocked. Credentials are encrypted. The schema is read from the catalog and `pg_stats`, never by scanning tables. You can describe tables in your own words, hide them, choose what reaches the LLM, and turn 👍 answers into examples.
- **Built to be run.** Email verification and password reset, data export and account deletion, a daily quota, your own LLM key, scrubbed error tracking, an admin page, and a tested restore from backup ([docs/OPERATIONS.md](docs/OPERATIONS.md)).

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/), Node 24, and [Ollama](https://ollama.com) running natively with `ollama pull qwen2.5-coder:3b`.

```bash
make up        # creates .env from .env.example; starts Postgres, API and web; migrates and seeds
open http://localhost:3000
```

```bash
cd frontend && npm ci && cd ..   # once, for the frontend checks
make check     # ruff, mypy --strict, pytest, eslint, tsc, Playwright
make eval SPLIT=test CONFIG="a b c d" && make report
cd backend && uv run ask "How many loans are 90+ days overdue?"
```

- Ollama runs on the host because Docker on a Mac has no GPU access. The API reaches it at `host.docker.internal:11434`.
- With `LLM_PROVIDER=fake` the app runs without any model. Tests, Playwright and CI all use this mode.
- With `LLM_PROVIDER=api` it uses any OpenAI-compatible endpoint.
- **Free hosting:** [docs/DEPLOY.md](docs/DEPLOY.md) walks through deploying on the free tiers of Vercel, Render, Neon and Groq, and lists what each one limits.

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|/api/* rewrite| W[Next.js web]
    W --> A[FastAPI]
    A -->|users, chats, query log| APP[(app_db<br/>app_user)]
    A -->|question + chosen tables| L{{LLM<br/>Ollama or OpenAI-compatible}}
    L -->|JSON: answerable, sql,<br/>assumptions, clarifying_question| A
    A --> V[sqlglot validator]
    V -->|one checked SELECT| R[runner<br/>READ ONLY, 5 s timeout,<br/>1,000 rows, 1 MB]
    R -->|demo_reader:<br/>SELECT only| DEMO[(demo_db<br/>lending + store)]
```

**How a question is answered** ([pipeline.py](backend/app/pipeline.py)):
1. **Choose tables.** A lexical score of the question against table names, column names, comments and sample values, with IDF weighting. It has no embeddings, so it's cheap, explainable and light on RAM.
2. **Prompt.** The model gets the question, the chosen tables' columns and comments, sample values, foreign keys, the last few turns of the chat, and three worked examples. Its JSON output is enforced through Ollama's `format` schema or OpenAI's `response_format`, then parsed with Pydantic.
3. **Validate** with sqlglot, then **run** as the read-only role. A database error or a validator rejection goes back to the model, at most 2 times, and each retry is fully re-validated.
4. **Pick a chart** in plain code from the column types: date + number → line, category + number → bar, a single value → stat tile, otherwise a table.
5. **Summarize** from the returned rows only.

Ambiguous questions get one clarifying question back, and questions the data can't answer get "can't answer" instead of a guess. How often the small model actually manages this is measured below.

Progress streams to the browser as server-sent events (choosing tables → writing SQL → running → summarizing). Every attempt is written to `query_runs` with its SQL, validation result, error, retries and duration, and the History screen shows that log.

## Results

From [eval/RESULTS.md](eval/RESULTS.md), which is generated from the JSON files in [eval/runs/](eval/runs/). The 50 test questions were used only for reporting. Prompt tuning used the 30 dev questions.

| `qwen2.5-coder:3b`, test split (50) | Exec. accuracy | Valid SQL | Unanswerable detection | False refusals | Retry rate | Median latency |
|---|---|---|---|---|---|---|
| a: schema only | 54.8% | 88.1% | 0.0% | 0.0% | 0.0% | 6.0 s |
| b: + comments | 66.7% | 85.7% | 12.5% | 0.0% | 0.0% | 6.4 s |
| c: + sample values | 71.4% | 88.1% | 25.0% | 0.0% | 0.0% | 7.9 s |
| d: + error retry | 71.4% | 85.7% | 50.0% | 14.3% | 16.0% | 11.3 s |
| e: d without database comments | 73.8% | 88.1% | 62.5% | 11.9% | 16.0% | 10.1 s |
| f: e + short owner descriptions | 66.7% | 88.1% | 62.5% | 11.9% | 18.0% | 10.3 s |

a–c ran on the v1 code. d–f ran on today's code, which has the multi-database prompt (RESULTS.md lists each run's commit). Test split, config d, by category (correct / questions): simple 9/9, join 4/8, aggregate 6/8, date 7/9, multi-step 4/8, ambiguous 0/4, unanswerable 4/4.

**What the numbers say:**
- **Comments helped only when sample values were missing.** Going from a to b, comments added 12 points. But once sample values and the retry step are in the prompt, removing every comment (e) didn't hurt: 73.8% against 71.4%, one question. Most of what the comments said is also visible in the values, such as status names and date ranges.
- **Short owner descriptions didn't help this model** (f, 66.7%). The difference from e is 3 of 42 answerable questions, which is within the noise of a test this size. So the "describe your data" feature has no measured accuracy gain with a 3B model. Whether it helps a larger model, or a schema with cryptic column names, isn't measured yet.
- **Sample values help with filters on categorical columns** (+5 points from b to c).
- **The retry step trades false refusals for unanswerable detection.** Its prompt lets the model give up when an error can't be fixed. That doubled unanswerable detection (25% → 50%) but cost 14.3% false refusals.
- **The 3B model almost never asks a clarifying question** (0–1 of the 4 ambiguous test questions). It picks an interpretation and states it under assumptions instead.
- **Most remaining errors are joins and multi-step questions**: a wrong join path, an invented status value, or SQL put in the wrong JSON field.

**How it's scored:**
- **Execution accuracy** compares result sets. Extra columns in the prediction are allowed. Floats are rounded to 2 decimals. Row order counts only when the question asks for an order.
- **Unanswerable detection** counts ambiguous and unanswerable questions where the model declined or asked.

**Not run yet:** the full setup (d) on an OpenAI-compatible API model. The harness supports it (`--provider api`), but no API model has been chosen. This table will only show that run once its file is in `eval/runs/`.

## Safety design

The model's output is treated like input from an anonymous user. No single layer is trusted, and each one is tested on its own.

| Layer | What it does | Proof |
|---|---|---|
| **1. sqlglot validator** ([safety.py](backend/app/safety.py)) | Exactly one statement, and its root must be `SELECT`, `UNION` or `WITH`. It walks the whole tree and rejects writes and DDL at any depth (including inside CTEs), `SELECT INTO`, `FOR UPDATE`/`SHARE`, and `COPY`, `SET` or `DO`. Tables must be on an allowlist parsed from the schema file, so system catalogs and `information_schema` are out. Functions must be on an allowlist, so `pg_sleep`, `pg_read_file`, `dblink`, `set_config`, schema-qualified calls, `reg*`/`xml` casts and bare `current_user`-style value functions are out. Table names without a schema are pinned to their schema, so `search_path` never matters. | [test_attacks.py](backend/tests/test_attacks.py): 78 attacks rejected for the expected reason, 16 legitimate queries allowed. Written and committed, failing, before the validator. |
| **2. Re-serialized SQL** | The SQL that runs is regenerated from the parsed tree that was checked, with comments stripped and `LIMIT 1001` set. Differences between how sqlglot and Postgres read the raw text can't get through. | Normalization tests in the same file. |
| **3. Runner** ([runner.py](backend/app/runner.py)) | A `READ ONLY` transaction with `SET LOCAL statement_timeout = 5s`, always rolled back. Returns at most 1,000 rows (the extra row flags truncation), cuts cells at 500 characters and caps the response at 1 MB. | [test_runner.py](backend/tests/test_runner.py) |
| **4. Database role** ([01_roles_and_databases.sh](db/init/01_roles_and_databases.sh)) | `demo_reader` has only `SELECT` on `lending` and `store`. Its role defaults are `default_transaction_read_only`, `statement_timeout = 5s`, `temp_file_limit`, `work_mem` and a connection limit. It has no `TEMPORARY`, no access to `public`, can't connect to `app_db`, and has lost `EXECUTE` on `pg_sleep`, `set_config`, `current_setting`, `pg_terminate_backend` and `lo_import`/`lo_export`. | [test_role.py](backend/tests/test_role.py) connects directly as `demo_reader`, **bypassing the validator**, and shows that `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, DDL, `GRANT` and `SET ROLE` all fail, even after `SET TRANSACTION READ WRITE`. |

**Prompt injection:**
- **In the question:** whatever the model is talked into writing still has to pass layers 1–4.
- **In stored data:** some seeded product descriptions and customer notes contain injection text on purpose. Rows never go back into SQL generation. Free-text columns are never sampled into the prompt. The summary step sees rows as JSON inside a `<data>` block, with `<` and `>` escaped and an instruction that the block is untrusted data. The worst a poisoned row can do is distort a one-line summary, and the table and SQL are shown right beside it. [test_pipeline.py](backend/tests/test_pipeline.py) checks each of these points.

**Edited SQL** from the "Edit SQL" box goes through the same validator, runner and role as model SQL.

**Connecting your own database** (Databases page). Layers 1–3 apply unchanged, with the allowlist built from the tables the login can read in the schemas you chose. Layer 4 is your role, so the app checks it:
- **Read-only login required.** A login that is a superuser, can create roles, belongs to `pg_write_server_files`, `pg_execute_server_program`, `pg_signal_backend` or similar, or can `INSERT`, `UPDATE`, `DELETE` or `TRUNCATE` any table is refused, with SQL to create a read-only user.
- **No access to internal networks.** The host is resolved and loopback, private, link-local and cloud-metadata addresses are refused, as is the app's own database host. The connection is made to the address that was checked (`hostaddr`), so a DNS change can't redirect it.
- **TLS is required** for outside databases.
- **Encrypted credentials.** Credentials are encrypted at rest with Fernet and never returned to the browser or written to logs.
- **Light load on your database.** The schema and sample values are read from the catalog and `pg_stats`, never by scanning tables. At most 2 queries run at a time per database.
- **Isolation.** Other users get 404 for your connections. Disconnecting deletes the credentials and every conversation and log about that database.
- **Tests:** [test_connections.py](backend/tests/test_connections.py) covers each point, using real read-only, owner and superuser roles.

**Accounts:**
- Passwords are hashed with argon2id.
- Sessions are random tokens in an `httpOnly`, `SameSite=Lax` cookie. Only their SHA-256 hash is stored, so logout really revokes them.
- An `Origin` check backs up SameSite against CSRF.
- Each "Try the demo" visitor gets their own guest account, which is deleted after 24 hours.
- Rate limits are per user and stricter for guests.
- Other users' conversations, messages and history return 404. [test_api.py](backend/tests/test_api.py) checks this.
- Email verification and password reset links are random, single-use, stored only as hashes, and expire (24 hours and 1 hour). A reset signs you out everywhere. "Forgot password" answers the same whether or not the account exists. Connecting a database needs a confirmed email when email is set up.
- A daily question quota (50 per user, 15 per guest) is counted in its own table, so deleting conversations doesn't reset it. Your own LLM key lifts it. Keys are encrypted like database passwords and only work with a fixed list of providers, so the server never calls an address a user chose.
- **Your data:** the Account page downloads everything stored about you as JSON, and deletes the account with everything in it. [Privacy](frontend/src/app/privacy/page.tsx) lists exactly what goes to the language model. [test_account.py](backend/tests/test_account.py) covers each point.

## Data

`demo_db` is synthetic, generated with a fixed seed (`make seed` rebuilds it identically). It's a snapshot as of 2025-06-30, so "last month" always means the same thing.

- **`lending`** (Indian retail lending, INR): 60 branches, 36k borrowers, 50k loans (gold, two-wheeler, personal, MSME, home), ~636k repayments, collateral. Days overdue are derived from the repayment schedule, so loans and repayments always agree. About 6.4% of loans are 90+ days overdue.
- **`store`**: 5k customers, 300 products, 30k orders, ~60k order items, refunds.

Every table and column has a comment, and the comments go into the prompt.

## Trade-offs

- **A small local model by default.** It's free and private, and it runs on 8 GB of RAM, but answers take 6–10 s and accuracy is lower than a large hosted model. The provider is one environment variable.
- **Lexical table selection instead of embeddings.** It's easy to explain and debug and needs no extra model or vector store, but it can miss tables whose names and comments don't share words with the question.
- **The validator is an allowlist.** Some valid SQL is refused, for example `generate_series` and unrecognized functions. That costs a little coverage in exchange for a much smaller attack surface.
- **Charts are chosen by rules, not by the LLM.** The result is predictable and testable. It won't suggest a scatter plot or a pie chart.
- **A new database connection per query, no pool.** It's simple, and the role defaults apply on every connection. It costs a few milliseconds per query.
- **SSE over a POST** read with `fetch` instead of WebSockets. It's one-directional, which is all this needs, and works through ordinary proxies.

## Limitations

- **The eval questions are drafts.** The gold SQL was written and checked against the data, but it hasn't had an independent human review yet. That is marked in `eval/questions.yaml` and `RESULTS.md`.
- **Small samples.** 42 answerable and 8 ambiguous or unanswerable test questions. A single question moves execution accuracy by about 2.4 points and unanswerable detection by 12.5 points.
- **Latency is indicative.** It was measured on an 8 GB M1 with other work running, so it isn't a controlled benchmark.
- **The 3B model doesn't ask clarifying questions in practice** (0/4 on test), and the retry prompt causes some false refusals.
- **The model sometimes writes another dialect.** For example, MySQL's `YEAR(d)`: the validator refuses it, the retry gets the error, and the model sometimes gives up instead of rewriting it as `extract(year FROM d)`.
- **Summaries from the 3B model can be imprecise** (see the screenshot). They are built from at most 20 rows (the first 10 and last 10) and are never used for anything else. The table, chart and SQL are the answer.
- **Strict scoring.** A correct answer in a different shape, for example a year as a timestamp instead of an integer, counts as wrong.
- **The rate limiter is in memory**, so it only works with a single API process.
- **No API-model comparison yet** (see Results).
- **Connected databases: Postgres only.** The app checks the login's privileges when you connect; if you grant it more later, only the read-only transaction, the validator and the 5 s timeout stand in the way. Use a dedicated read-only user.
- **Hidden columns are only left out of the prompt.** The validator works per table, so `SELECT *` or a column typed into Edit SQL can still read them. To make a column unreadable, don't grant it to the read-only user. Hidden tables are enforced.
- **Not built yet:** CSV upload, teams, billing, MySQL.

## Repo layout

```
backend/app/    main.py (routes) · auth.py · account.py · admin.py · connections.py · pipeline.py · llm.py
                safety.py · runner.py · chart.py · email.py · evaluate.py · seed.py · cli.py · sql/demo_schema.sql
backend/tests/  test_attacks · test_role · test_runner · test_pipeline · test_api · test_connections
                test_account · test_ops · test_evaluate · test_setup
frontend/src/   app/ (landing, login, chat, schema, history, databases, account, admin, privacy, terms)
                components/ (answer card, chart, table, shell, database picker)
frontend/e2e/   Playwright tests (fake LLM)
eval/           questions.yaml · descriptions.yaml · runs/*.json · RESULTS.md
db/             init/ and sql/: roles and databases
docs/           DEPLOY.md · OPERATIONS.md · LAUNCH.md · DEMO_SCRIPT.md
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the backend checks, the frontend checks and Playwright against a real Postgres with `LLM_PROVIDER=fake`, so it needs no API key.

## License

[MIT](LICENSE)
