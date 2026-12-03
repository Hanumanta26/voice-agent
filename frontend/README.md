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

## Data fetching

Pages never call `useQuery` or `api.GET` themselves. Reads go through one hook per thing, grouped by area:

```
src/lib/queries/
  keys.ts            every cache key (qk.*): hooks read with them, mutations invalidate with them
  use-app-query.ts   useQuery wrapper: no data while React hydrates, so server and browser render the same
  org.ts agents.ts calls.ts campaigns.ts knowledge.ts numbers.ts developers.ts admin.ts
```

```tsx
const { data: calls } = useCalls(orgId);                      // read
qc.invalidateQueries({ queryKey: qk.calls.all(orgId) });      // after a write: refresh everything about calls
```

- **How often data reloads** lives in `src/lib/refresh.ts` (`REFRESH.LIVE` 5 s, `ACTIVE` 15 s, `LIST` 60 s;
  `liveWhile(...)` = fast while something is running). Queries also reload when the tab becomes visible again.
- **Relative times**: render `<TimeAgo date={...} />` (`components/ui/time-ago.tsx`), never `timeAgo()` in render;
  it follows one shared clock (`lib/clock.ts`) so "4 min ago" keeps itself current.
- **New endpoint**: add its key to `keys.ts`, a hook to the area file, then use the hook in the page.
