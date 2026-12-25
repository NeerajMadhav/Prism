# PRISM

Multi-cloud FinOps platform: connect AWS / Azure / GCP / Snowflake billing, explore day-wise costs, budgets & alerts, forecasts, recommendations, monthly HTML reports, and view-only team access — with realtime sync updates over WebSocket.

## Repository

| Path | Role | Stack |
|------|------|--------|
| [`prism-backend/`](./prism-backend) | API, auth, sync, analytics, WebSocket | FastAPI · asyncpg · TimescaleDB · Redis (optional) · Celery (optional) |
| [`prism-frontend/`](./prism-frontend) | Web app | Next.js · React · TanStack Query · Axios · Tailwind |
| [`Guide.md`](./Guide.md) | First-time setup, how to run, env variables, problems | — |
| [`PRISM_PRODUCT_DOCUMENT.md`](./PRISM_PRODUCT_DOCUMENT.md) | Product / domain reference | — |
| [`prism-backend/backend.md`](./prism-backend/backend.md) | Backend API & inventory | — |

## Local URLs

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://127.0.0.1:8000 |
| Health | http://127.0.0.1:8000/health |
| WebSocket | `ws://127.0.0.1:8000/ws` (auth via `Sec-WebSocket-Protocol`) |

## How to run

**First time here?** Follow **[Guide.md](./Guide.md)**: what to install, the database, the env files, and fixes for common problems.

Only want to run it? With Docker Desktop and `prism-backend/.env` in place ([how](./Guide.md#quick-start-with-docker)):

```powershell
docker compose up -d --build --wait
```

Set up for development? Start the database, then use two terminals:

```powershell
cd prism-backend
.\.venv\Scripts\python -m uvicorn src.main:app --reload --port 8000
```

```powershell
cd prism-frontend
npm run dev
```

Open http://localhost:3000

## What’s included

**Backend**

- Auth (email/password, refresh rotation, Google and Microsoft sign-in, API keys)
- Org / team RBAC (owner, admin, editor, viewer)
- Cloud accounts (AWS, Azure, GCP, Snowflake) + sync → `cost_records` (UTC day grain)
- Copy-ready permissions per provider (`/accounts/setup/{provider}`)
- Built-in scheduler: syncs, alerts, forecasts, monthly reports; no Celery needed
- Eight providers: AWS, Azure, Google Cloud, Oracle Cloud, Snowflake, Databricks, OpenAI, Anthropic; any number of accounts each
- Costs: summary, by-day, by-service, by-account, by-tag, top services, FOCUS CSV export
- Sign-in: password, Microsoft, Google, any OpenID Connect provider; activity log
- Caps, alerts, forecasts, commitments, recommendations, scorecard
- Virtual tags, reports, notifications, LLM assist, business metrics
- Realtime: WebSocket events for syncs, alerts, forecasts, recommendations and reports

**Frontend**

- Auth + session bootstrap, org-scoped app shell
- Dashboard, accounts, costs (day-wise by provider), alerts, caps, forecasts, and related screens
- TanStack Query caching + WS-driven refresh on every backend event
- API adapters aligned to live FastAPI response shapes

## Docs map

- Setup, run, env variables, tests → [`Guide.md`](./Guide.md)
- Product guide → [`PRODUCT.md`](./PRODUCT.md)
- Original specification → [`PRISM_PRODUCT_DOCUMENT.md`](./PRISM_PRODUCT_DOCUMENT.md)
- Backend catalog → [`prism-backend/backend.md`](./prism-backend/backend.md)
- Frontend plan (deep) → [`prism-frontend/docs/frontend-plan.md`](./prism-frontend/docs/frontend-plan.md)
