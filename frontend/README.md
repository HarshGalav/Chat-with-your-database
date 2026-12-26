# Frontend

Next.js (App Router) client for the API in `../backend`. It talks to the API through the `/api/*` rewrite in `next.config.ts`, which points at `API_URL` (read at build time).

```bash
npm ci
API_URL=http://localhost:8000 npm run dev   # http://localhost:3000
npm run lint && npm run typecheck           # eslint, next typegen + tsc
npm run e2e                                 # Playwright; starts its own API (fake LLM) and web server
```

See the root README for the whole stack.
