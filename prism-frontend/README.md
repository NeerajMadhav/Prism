# PRISM Frontend

Next.js web app for PRISM FinOps. Talks to [`prism-backend`](../prism-backend) over REST (`/v1/...`) and WebSocket (`/ws`).

## Stack

- Next.js (App Router) · React · TypeScript  
- TanStack Query · Zustand · Axios  
- Tailwind CSS · Vitest  

## Quick start

Setup and env variables: [`../Guide.md`](../Guide.md). With the backend running:

```powershell
npm run dev
```

## Scripts

| Command | Purpose |
|---------|---------|
| `npm run dev` | Dev server |
| `npm run build` | Production build |
| `npm run start` | Serve production build |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run test` | Vitest |
| `npm run lint` | ESLint |

## Notes

- API response adapters live under `src/lib/api/` (normalize backend `{ data, pagination }` / bare arrays / field renames).  
- Auth: access token in memory; refresh in `sessionStorage`; WS auth uses `Sec-WebSocket-Protocol` (not query-string JWT).  
- Request correlation: client sends `X-Request-Id`; backend echoes it on responses.
