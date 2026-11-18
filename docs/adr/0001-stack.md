# ADR 0001: Phase 0 stack choices

Date: 2026-11-18. Status: accepted.

- **Console:** Next.js 16 (App Router, Cache Components on), TypeScript, Tailwind 4, shadcn/ui (Base UI), TanStack Query.
- **Auth in the browser:** JWTs live in httpOnly cookies set by Next.js route handlers (`/api/auth/*`).
  The browser calls `/api/backend/*`, which attaches the access token and refreshes it once on a 401.
  `src/proxy.ts` only redirects visitors without a session; FastAPI checks every request.
- **Backend:** FastAPI + SQLAlchemy 2 async + Alembic. Passwords hashed with argon2; API keys
  (`vap_<lookup>_<secret>`) stored as SHA-256, looked up by an 8-char prefix, shown once.
- **Tenancy:** every org-scoped route goes through `require_org_role(...)`. Platform admins act as OWNER in every org.
  Outsiders get 404 (not 403) so they cannot probe which orgs exist.
- **npm instead of pnpm:** pnpm is not installed on dev machines yet; switching later is a lockfile swap.
- **Enums stored as strings** (no native Postgres enums) so new roles or statuses need no type migration.
