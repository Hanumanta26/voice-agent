# web — Next.js console

```bash
cp .env.example .env.local   # API_URL=http://localhost:8100
npm install
npm run dev                  # http://localhost:3000
```

- `npm run gen:api` — regenerate `src/lib/api/schema.d.ts` after the API changes
  (first run `uv run python -m app.cli export-openapi > ../../frontend/src/lib/api/openapi.json` in `backend/api`).
- `npm run lint`, `npm run typecheck`, `npm run build`.

Next.js 16 differs from older versions (Cache Components, `proxy.ts` instead of middleware).
Read `node_modules/next/dist/docs/` before changing routing or data loading; see `AGENTS.md`.
