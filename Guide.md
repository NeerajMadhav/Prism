# PRISM setup and run guide

**Only want to run PRISM?** The [quick start with Docker](#quick-start-with-docker) needs just Git and Docker Desktop.

**Want to change the code?** Do [part 1](#1-install-these-first) and [part 2](#2-first-time-setup) once. After that you only need [part 3](#3-run-prism-every-day).

Commands are for **Windows PowerShell**. For macOS and Linux see [the note below](#macos-and-linux).

| What | Address |
|---|---|
| The app | http://localhost:3000 |
| API | http://127.0.0.1:8000 |
| API health check | http://127.0.0.1:8000/health |

---

## Quick start with Docker

Everything runs in containers: database, Redis, backend and frontend.

1. Install [Git](https://git-scm.com/downloads) and [Docker Desktop](https://www.docker.com/products/docker-desktop/), and start Docker Desktop.
2. Get the code and create the settings file:

```powershell
git clone https://github.com/NeerajMadhav/Prism.git Prism
cd Prism
copy prism-backend\.env.example prism-backend\.env
```

3. Create four secret values:

```powershell
docker run --rm python:3.13-slim python -c "import secrets; [print(n + '=' + secrets.token_hex(32)) for n in ('JWT_ACCESS_SECRET','JWT_REFRESH_SECRET','PRISM_INTERNAL_SECRET','ENCRYPTION_KEY')]"
```

4. Open the file with `notepad prism-backend\.env`, replace the four lines with the same names, and save. Leave the database and Redis lines alone; Docker sets its own.
5. Start PRISM. The first time takes several minutes:

```powershell
docker compose up -d --build --wait
```

6. Open http://localhost:3000 and choose **Create a workspace**.

| To do this | Run in the `Prism` folder |
|---|---|
| Stop | `docker compose stop` |
| Start again | `docker compose up -d --wait` |
| Update after new code or a changed `.env` | `docker compose up -d --build --wait` |
| See what the backend is doing | `docker compose logs -f backend` |
| Back up the database | `docker compose exec postgres pg_dump -U prism -Fc -f /tmp/prism.dump prism` and then `docker compose cp postgres:/tmp/prism.dump prism.dump` |

Your data stays when you stop or update. `docker compose down -v` deletes it for good.

This uses its own database, separate from the one in part 2. Do not run it together with part 3: both use ports 3000 and 8000.

**Port already in use?** Create a file named `.env` in the `Prism` folder with other ports, for example:

```env
APP_PORT=3005
API_PORT=8005
```

Then repeat step 5 and open http://localhost:3005.

---

## 1. Install these first

| Download | Version | Why |
|---|---|---|
| [Git](https://git-scm.com/downloads) | any | Gets the code |
| [Python](https://www.python.org/downloads/) | 3.12 or 3.13 | Runs the backend |
| [Node.js](https://nodejs.org/) | 24 LTS (24.15 or newer) | Runs the frontend |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) **or** [PostgreSQL](https://www.postgresql.org/download/) | PostgreSQL 16 or newer | The database |

Docker is the easier choice: it also brings Redis. With PostgreSQL alone PRISM works too, only without Redis.

Check that they are installed (open a new PowerShell window first):

```powershell
git --version
py -3 --version
node --version
```

---

## 2. First-time setup

### Step 1: Get the code

```powershell
git clone https://github.com/NeerajMadhav/Prism.git Prism
cd Prism
```

Every command block below starts from this `Prism` folder.

### Step 2: Create the database

Choose **one** option.

**Option A: Docker.** Start Docker Desktop and wait until it says it is running. Then:

```powershell
cd prism-backend
docker compose -f docker-compose.test.yml up -d --wait
docker compose -f docker-compose.test.yml exec postgres createdb -U prism prism
```

**Option B: PostgreSQL installed on this computer.** Change `18` to your version. Each command asks for the `postgres` password you chose during installation.

```powershell
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -c "CREATE ROLE prism LOGIN PASSWORD 'prism'"
& "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -c "CREATE DATABASE prism OWNER prism"
```

You do not create tables. The API does that when it starts.

> Never use the database `prism_test` for your own data. The automated tests erase it.

### Step 3: Set up the backend

```powershell
cd prism-backend
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
copy .env.example .env
```

The install takes a few minutes. Now create four secret values:

```powershell
.\.venv\Scripts\python -c "import secrets; [print(n + '=' + secrets.token_hex(32)) for n in ('JWT_ACCESS_SECRET','JWT_REFRESH_SECRET','PRISM_INTERNAL_SECRET','ENCRYPTION_KEY')]"
```

Open the settings file:

```powershell
notepad .env
```

1. Replace the four lines with the same names by the four lines you just created.
2. Set the database and Redis lines for the option you chose in step 2:

**Option A: Docker**

```env
DATABASE_URL=postgresql://prism:prism@127.0.0.1:55432/prism
REDIS_URL=redis://127.0.0.1:6380/0
CELERY_BROKER_URL=
CELERY_RESULT_BACKEND=
```

**Option B: PostgreSQL**

```env
DATABASE_URL=postgresql://prism:prism@127.0.0.1:5432/prism
REDIS_URL=
CELERY_BROKER_URL=
CELERY_RESULT_BACKEND=
```

Save and close. Everything else can stay as it is.

> Keep `ENCRYPTION_KEY` safe and do not change it later. It protects the saved cloud credentials; with another key they cannot be read and must be entered again.
>
> `.env` holds secrets. Git ignores it; never share or commit it.

### Step 4: Set up the frontend

```powershell
cd prism-frontend
npm ci
copy .env.example .env.local
```

`.env.local` needs no changes. Setup is done.

---

## 3. Run PRISM every day

**1. Database.** Docker: start Docker Desktop, then run the command below. An installed PostgreSQL already runs by itself.

```powershell
cd prism-backend
docker compose -f docker-compose.test.yml up -d --wait
```

**2. Backend.** Open a PowerShell window in the `Prism` folder and leave it open:

```powershell
cd prism-backend
.\.venv\Scripts\python -m uvicorn src.main:app --reload --port 8000
```

It is ready when it prints `Application startup complete`.

**3. Frontend.** Open a second PowerShell window in the `Prism` folder and leave it open:

```powershell
cd prism-frontend
npm run dev
```

**4. Open http://localhost:3000**

To check the backend, open http://127.0.0.1:8000/health. `"status":"ok"` is right. Without Redis it says `"degraded"`, which is fine on your own computer.

**To stop:** press `Ctrl+C` in both windows. For Docker, also run:

```powershell
cd prism-backend
docker compose -f docker-compose.test.yml stop
```

> Use `stop`, not `down`. `down` removes the database container, and your data with it.

### First time in the app

1. Choose **Create a workspace** and fill in the form. You become its admin and can sign in at once.
2. Open **Connections > Add connection**, choose a provider and follow the form. It shows the permissions to copy, and tests the connection before saving.
3. Costs appear after the first sync. Then set a budget, and invite people under **Settings > Team**.

What each screen does: [PRODUCT.md](./PRODUCT.md).

### After getting new code

```powershell
git pull
cd prism-backend
.\.venv\Scripts\python -m pip install -e ".[dev]"
cd ..\prism-frontend
npm ci
```

Tables are updated when the API starts.

---

## 4. Settings (env variables)

Restart the backend or frontend after changing its file.

### Backend: `prism-backend/.env`

**Required**

| Name | What to enter |
|---|---|
| `DATABASE_URL` | `postgresql://user:password@host:port/database` |
| `JWT_ACCESS_SECRET`, `JWT_REFRESH_SECRET` | Two different random values of at least 32 characters |
| `ENCRYPTION_KEY` | 64 characters, 0-9 and a-f |
| `FRONTEND_URL` | The exact address you open in the browser, `http://localhost:3000` |

**Optional: add these when you need the feature**

| Feature | Names |
|---|---|
| Faster pages, limits shared by several API processes | `REDIS_URL` |
| Email through Microsoft 365 (alerts, reports, invitations) | `MS_GRAPH_TENANT_ID`, `MS_GRAPH_CLIENT_ID`, `MS_GRAPH_CLIENT_SECRET`, `MS_GRAPH_SENDER` |
| Email through Amazon SES instead | `AWS_SES_REGION`, `AWS_SES_FROM`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| Connecting AWS accounts | `PRISM_AWS_ACCOUNT_ID` (the 12-digit account PRISM runs as), `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` |
| Sign in with Microsoft | `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_TENANT_ID` |
| Sign in with Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Sign in with Okta, Auth0 and others | `OIDC_NAME`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` |
| How often costs are synced | `SYNC_INTERVAL_HOURS` (default 6) |

Credentials of the clouds you monitor do **not** go here. Enter them in the app under **Connections**.

Every setting is explained in [`.env.example`](./prism-backend/.env.example).

### Frontend: `prism-frontend/.env.local`

| Name | Value on your computer |
|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` |
| `NEXT_PUBLIC_WS_URL` | `ws://localhost:8000` |
| `NEXT_PUBLIC_APP_URL` | `http://localhost:3000` |
| `NEXT_PUBLIC_LLM_STREAMING` | `false` |

These values are visible in the browser. Never put a secret here.

### Single sign-on

1. Register an application with the provider. For Microsoft: Entra admin center > App registrations > New registration, platform **Web**.
2. Add the redirect address shown in PRISM under **Settings > Sign-in**.
3. Put the client id and secret into `.env` and restart the backend. The button appears on the sign-in page.
4. To allow only your company, also set `SSO_ALLOWED_DOMAINS`, and your tenant id in `MICROSOFT_TENANT_ID`.

---

## 5. If something goes wrong

| You see | Do this |
|---|---|
| `Field required` or `should have at least 32 characters` when the backend starts | A required line in `.env` is missing or too short. Check that you are in the `prism-backend` folder |
| `connection refused` or `password authentication failed` | The database is not running, or `DATABASE_URL` has the wrong port or password. Docker uses 55432, an installed PostgreSQL 5432 |
| `database "prism" does not exist` | Repeat step 2 of the setup |
| `No module named uvicorn` | Use `.\.venv\Scripts\python`, not `python` or `py` |
| Port 8000 is in use | Another backend is still running. Close its window, or run `docker compose stop` in the `Prism` folder |
| Port 3000 is in use | Run `npm run dev -- -p 3001`, and set `FRONTEND_URL` in `.env` and `NEXT_PUBLIC_APP_URL` in `.env.local` to `http://localhost:3001`. Restart both |
| The page opens but sign-in fails with a network error | The backend is not running, or `FRONTEND_URL` is not the exact address in your browser. `localhost` and `127.0.0.1` count as different |
| No email arrives | Mail settings are empty. Everything else works; reports can be downloaded |

---

## 6. For developers

### Checks

The backend tests need the Docker database and Redis from step 2. They erase the database `prism_test`, never `prism`.

```powershell
cd prism-backend
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check src tests
```

```powershell
cd prism-frontend
npm run test
npm run typecheck
npm run lint
npm run build
```

### Background jobs

Syncs, alerts, forecasts and monthly reports run inside the API; there is nothing else to start. For many accounts, a separate Celery worker can take over the syncs. It needs Redis: fill in `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND`, then use `make worker` (and `make beat` with `SCHEDULER_ENABLED=false`).

### Production

- Set `ENVIRONMENT=production`. The API then refuses to start with example secrets or a `FRONTEND_URL` without `https://`.
- Tables are not updated by themselves. Before starting a new version run `python -m src.db.migrate` in `prism-backend`.
- Frontend: set the public addresses, then `npm run build` and `npm run start`.
- Docker images: `docker build -t prism-backend prism-backend`, and for the frontend, with your own addresses:

  ```powershell
  docker build -t prism-frontend --build-arg NEXT_PUBLIC_API_URL=https://api.example.com --build-arg NEXT_PUBLIC_WS_URL=wss://api.example.com --build-arg NEXT_PUBLIC_APP_URL=https://prism.example.com prism-frontend
  ```

  These addresses become part of the frontend image; to change them, build it again. `docker-compose.yml` is for one computer: it has a simple database password and no `https`.
- Behind a proxy, set `FORWARDED_ALLOW_IPS` to its address, as a system environment variable and not in `.env`. Otherwise all visitors look like one to the rate limits and the activity log.
- Set `SIGNUP_ENABLED=false` once your workspace exists, unless strangers may create their own.
- Sign-up needs working mail settings, because addresses are verified by email.

### macOS and Linux

Use `python3` for `py -3`, `.venv/bin/python` for `.\.venv\Scripts\python`, and `cp` for `copy`.
