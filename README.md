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
