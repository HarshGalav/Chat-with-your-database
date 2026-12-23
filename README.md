# Chat with your database

Ask a question in plain English and get the answer as a table, a chart and the exact SQL that produced it.

> Work in progress. A full README with architecture, safety design and eval results comes at the end of the build.

## Run it

Requirements: Docker, [uv](https://docs.astral.sh/uv/), and [Ollama](https://ollama.com) running natively with `ollama pull qwen2.5-coder:3b`.

```bash
make up      # creates .env from .env.example, starts Postgres + API, migrates and seeds
make check   # lint, type-check, tests
```

- API: http://localhost:8000/health
- Postgres: `localhost:5433` (`app_db` for the app, `demo_db` for the queryable data)

## Data

`demo_db` contains synthetic data only, generated with a fixed seed (`make seed` rebuilds it identically). It is a snapshot as of 2025-06-30.

- `lending`: 60 branches, 36k borrowers, 50k loans (gold, two-wheeler, personal, MSME, home; amounts in INR), ~636k repayments, collateral
- `store`: 5k customers, 300 products, 30k orders, ~60k order items, refunds

Every table and column has a comment; these comments go into the LLM prompt. A few free-text fields deliberately contain prompt-injection text to test that stored data is treated as data.
