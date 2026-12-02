# AskLens: Step 1 (Login, Register, Private File Upload)

Next.js (React + TypeScript + Tailwind) frontend, FastAPI backend, SQLite, JWT login.

```
asklens/
  backend/    FastAPI (main.py, requirements.txt)
  frontend/   Next.js app (app/login, app/register, app/dashboard, lib/api.ts)
```

## Run it (needs Python 3.10+ and Node 18.18+; open TWO terminals in Zed)

### Terminal 1: backend

Windows (PowerShell):
```
cd asklens\backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Mac/Linux:
```
cd asklens/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Check: open http://localhost:8000/docs (interactive API page).

### Terminal 2: frontend
```
cd asklens/frontend
npm install
npm run dev
```
Open http://localhost:3000

## What to test
1. Register, then log in. You land on the dashboard.
2. Upload a PDF and a TXT. They appear in the list.
3. Click Open (file opens in a new tab). Click Delete.
4. Log out, register a second account, and confirm it sees an empty library (privacy).
5. Try opening http://localhost:3000/dashboard while logged out: it sends you to login.

## How privacy works
- Every file row stores `owner_id`. Every file endpoint requires a valid JWT.
- Listing returns only your files. Another user's file ID returns 404.
- Files are saved as `backend/uploads/<user_id>/<random>.pdf` and are never served as public URLs.
- Passwords are hashed with bcrypt.

## API summary
| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | /auth/register | no | Create account |
| POST | /auth/login | no | Returns JWT |
| GET | /auth/me | yes | Current user |
| POST | /files/upload | yes | Upload PDF/TXT (max 20 MB) |
| GET | /files | yes | List my files |
| GET | /files/{id}/download | yes | Download my file |
| DELETE | /files/{id} | yes | Delete my file |

## Before deploying
Set a strong `SECRET_KEY` environment variable for the backend, and add your deployed frontend URL to `allow_origins` in `backend/main.py`.


## Production-readiness additions

This repository includes a starter Docker setup, a GitHub Actions CI workflow,
backend smoke/unit tests, a `/health` endpoint, structured Python logging,
SQLite WAL mode and indexes for common file lookups.

### Run locally

Backend (PowerShell):
```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and set LLM_API_KEY
uvicorn main:app --reload
```

Frontend (second terminal):
```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:3000`. API docs: `http://localhost:8000/docs`.

### Run with Docker Compose

1. Copy `backend/.env.example` to `backend/.env`.
2. Set a strong random `SECRET_KEY` and your `LLM_API_KEY`.
3. Update `CORS_ORIGINS` to the exact frontend origin.
4. Run from the repository root:
```bash
docker compose up --build
```
Frontend: `http://localhost:3000`; API health: `http://localhost:8000/health`.

The Compose volume persists SQLite, uploads and ChromaDB data under `/data`.
Back up this volume before upgrades. The frontend API URL is a build-time
`NEXT_PUBLIC_API_URL`; set it to the public backend URL when building for a
remote deployment.

### Tests and checks

```bash
cd backend
pytest -q
```

```bash
cd frontend
npm ci
npm run lint
npm run build
```

### Before a public production launch

- Configure HTTPS and exact `CORS_ORIGINS`.
- Set a unique random `SECRET_KEY`; never commit `.env`.
- Configure `LLM_API_KEY` and monitor provider usage/cost.
- Use managed PostgreSQL, object storage and a durable job queue before
  running multiple backend replicas. Current SQLite, local file storage,
  local ChromaDB and FastAPI background tasks are single-instance oriented.
- Add a distributed rate limiter and move browser authentication from
  `localStorage` to secure, HttpOnly, SameSite cookies before handling
  sensitive production accounts.
- Configure backups, retention/deletion policies and centralized monitoring.

Do not describe the current deployment as horizontally scalable yet.
