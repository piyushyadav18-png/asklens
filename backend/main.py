"""AskLens backend: auth, private files, RAG question answering with citations."""
import os
import re
import sqlite3
import threading
import uuid
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

import llm
import rag
import youtube

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("asklens")

BASE_DIR = Path(__file__).parent
DATA_DIR = Path(os.getenv("ASKLENS_DATA_DIR", BASE_DIR))  # tests point this at a temp folder
DB_PATH = DATA_DIR / "asklens.db"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
rag.configure(DATA_DIR / "chroma_db")

# Never use a predictable signing key in production. Local development gets an ephemeral key.
_ENV = os.getenv("APP_ENV", "development").lower()
SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    if _ENV == "production":
        raise RuntimeError("SECRET_KEY must be set when APP_ENV=production")
    SECRET_KEY = uuid.uuid4().hex + uuid.uuid4().hex
    logger.warning("SECRET_KEY is not set; using an ephemeral development key. Existing sessions will expire on restart.")
ALGORITHM = "HS256"
TOKEN_HOURS = 12
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB
ALLOWED_EXTENSIONS = {".pdf", ".txt"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOP_K = 5
NOT_FOUND_MESSAGE = "I could not find this in your files."


@asynccontextmanager
async def lifespan(app: FastAPI):
    # load the embedding model in the background so the first upload is fast
    threading.Thread(target=rag.warm_up, daemon=True).start()
    yield


app = FastAPI(title="AskLens API", version="1.0.0", lifespan=lifespan)

_cors_origins = [origin.strip() for origin in os.getenv(
    "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
).split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

bearer = HTTPBearer(auto_error=False)


# ---------- database ----------
def get_db():
    # check_same_thread=False: FastAPI may run the dependency and the async route in different threads
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES users(id),
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            size INTEGER NOT NULL,
            content_type TEXT,
            uploaded_at TEXT NOT NULL
        );
        """
    )
    # add the new columns if this database was created by Step 1
    existing = {r[1] for r in conn.execute("PRAGMA table_info(files)")}
    first_upgrade = "status" not in existing
    for column, ddl in [
        ("kind", "TEXT NOT NULL DEFAULT 'pdf'"),            # pdf | txt | youtube
        ("status", "TEXT NOT NULL DEFAULT 'ready'"),         # processing | ready | failed
        ("error", "TEXT"),
        ("video_id", "TEXT"),
        ("source_url", "TEXT"),
    ]:
        if column not in existing:
            conn.execute(f"ALTER TABLE files ADD COLUMN {column} {ddl}")
    if first_upgrade:
        # files from Step 1 were never read into the vector database, so they cannot answer questions
        conn.execute(
            "UPDATE files SET status='failed',"
            " error='Uploaded before questions were supported. Delete it and upload it again.'"
        )
    # anything still "processing" was interrupted by a restart
    conn.execute(
        "UPDATE files SET status='failed', error='Interrupted by a server restart. Delete it and add it again.'"
        " WHERE status='processing'"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_owner_status ON files(owner_id, status)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_owner_uploaded ON files(owner_id, id DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_files_owner_video ON files(owner_id, video_id)")
    conn.commit()
    conn.close()


init_db()


# ---------- schemas ----------
class RegisterIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class VideoIn(BaseModel):
    url: str


class AskIn(BaseModel):
    question: str
    file_ids: list[int] | None = None


# ---------- auth helpers ----------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def create_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: sqlite3.Connection = Depends(get_db),
) -> sqlite3.Row:
    if creds is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# ---------- auth routes ----------
@app.post("/auth/register", status_code=201)
def register(data: RegisterIn, db: sqlite3.Connection = Depends(get_db)):
    name = data.name.strip()
    email = data.email.strip().lower()
    if not name:
        raise HTTPException(400, "Name is required")
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address")
    if len(data.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise HTTPException(409, "This email is already registered")
    db.execute(
        "INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
        (name, email, hash_password(data.password), datetime.now(timezone.utc).isoformat()),
    )
    db.commit()
    return {"message": "Registered successfully"}


@app.post("/auth/login")
def login(data: LoginIn, db: sqlite3.Connection = Depends(get_db)):
    email = data.email.strip().lower()
    user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if user is None or not verify_password(data.password, user["password_hash"]):
        raise HTTPException(401, "Incorrect email or password")
    return {
        "access_token": create_token(user["id"]),
        "token_type": "bearer",
        "user": {"id": user["id"], "name": user["name"], "email": user["email"]},
    }


@app.get("/auth/me")
def me(user: sqlite3.Row = Depends(current_user)):
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


# ---------- background processing ----------
def process_file(file_id: int) -> None:
    """Runs after the response is sent: extract text, chunk, embed, store in ChromaDB."""
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        if row is None:
            return
        try:
            if row["kind"] == "youtube":
                segments = youtube.fetch_segments(row["video_id"])
                title = youtube.fetch_title(row["video_id"])
                conn.execute("UPDATE files SET original_name = ? WHERE id = ?", (title, file_id))
                conn.commit()
                records = rag.chunk_segments(segments)
            else:
                path = UPLOAD_DIR / str(row["owner_id"]) / row["stored_name"]
                if row["kind"] == "pdf":
                    records = rag.records_from_pdf(path)
                else:
                    records = rag.records_from_txt(path)
            if not records:
                raise ValueError("No readable text was found")
            rag.add_records(row["owner_id"], file_id, row["kind"], records)
            if conn.execute("SELECT 1 FROM files WHERE id = ?", (file_id,)).fetchone() is None:
                rag.delete_file(row["owner_id"], file_id)  # user deleted it while it was processing
                return
            conn.execute("UPDATE files SET status='ready', error=NULL WHERE id = ?", (file_id,))
        except (ValueError, youtube.YouTubeError) as e:
            conn.execute(
                "UPDATE files SET status='failed', error=? WHERE id = ?", (str(e)[:300], file_id)
            )
        except Exception as e:  # unexpected problem: keep the message so it can be debugged
            logger.exception("Processing failed for file_id=%s", file_id)
            conn.execute(
                "UPDATE files SET status='failed', error=? WHERE id = ?",
                (f"Processing failed: {e}"[:300], file_id),
            )
        conn.commit()
    finally:
        conn.close()


# ---------- file routes (all private to the owner) ----------
def file_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["original_name"],
        "size": row["size"],
        "uploaded_at": row["uploaded_at"],
        "kind": row["kind"],
        "status": row["status"],
        "error": row["error"],
        "video_id": row["video_id"],
        "source_url": row["source_url"],
    }


def get_own_file(file_id: int, user: sqlite3.Row, db: sqlite3.Connection) -> sqlite3.Row:
    """Return the file only if it belongs to the user. Otherwise 404 (no hint it exists)."""
    row = db.execute(
        "SELECT * FROM files WHERE id = ? AND owner_id = ?", (file_id, user["id"])
    ).fetchone()
    if row is None:
        raise HTTPException(404, "File not found")
    return row


@app.post("/files/upload", status_code=201)
async def upload_file(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    original = Path(file.filename or "").name
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only PDF and TXT files are allowed")

    data = await file.read(MAX_FILE_SIZE + 1)
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(413, "File is too large (max 20 MB)")
    if len(data) == 0:
        raise HTTPException(400, "File is empty")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "This does not look like a valid PDF")

    user_dir = UPLOAD_DIR / str(user["id"])
    user_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    (user_dir / stored_name).write_bytes(data)

    kind = "pdf" if ext == ".pdf" else "txt"
    content_type = "application/pdf" if kind == "pdf" else "text/plain"
    cur = db.execute(
        "INSERT INTO files (owner_id, original_name, stored_name, size, content_type, uploaded_at, kind, status)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'processing')",
        (user["id"], original, stored_name, len(data), content_type,
         datetime.now(timezone.utc).isoformat(), kind),
    )
    db.commit()
    row = db.execute("SELECT * FROM files WHERE id = ?", (cur.lastrowid,)).fetchone()
    background.add_task(process_file, row["id"])
    return file_to_dict(row)


@app.post("/videos", status_code=201)
def add_video(
    data: VideoIn,
    background: BackgroundTasks,
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    video_id = youtube.extract_video_id(data.url)
    if video_id is None:
        raise HTTPException(400, "That does not look like a YouTube link")
    if db.execute(
        "SELECT 1 FROM files WHERE owner_id = ? AND video_id = ?", (user["id"], video_id)
    ).fetchone():
        raise HTTPException(409, "You already added this video")
    cur = db.execute(
        "INSERT INTO files (owner_id, original_name, stored_name, size, content_type, uploaded_at,"
        " kind, status, video_id, source_url) VALUES (?, ?, '', 0, 'video/youtube', ?, 'youtube', 'processing', ?, ?)",
        (user["id"], f"YouTube video {video_id}", datetime.now(timezone.utc).isoformat(),
         video_id, f"https://www.youtube.com/watch?v={video_id}"),
    )
    db.commit()
    row = db.execute("SELECT * FROM files WHERE id = ?", (cur.lastrowid,)).fetchone()
    background.add_task(process_file, row["id"])
    return file_to_dict(row)


@app.get("/files")
def list_files(
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT * FROM files WHERE owner_id = ? ORDER BY id DESC", (user["id"],)
    ).fetchall()
    return [file_to_dict(r) for r in rows]


@app.get("/files/{file_id}/download")
def download_file(
    file_id: int,
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = get_own_file(file_id, user, db)
    if row["kind"] == "youtube":
        raise HTTPException(400, "Videos are opened on YouTube, not downloaded")
    path = UPLOAD_DIR / str(user["id"]) / row["stored_name"]
    if not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type=row["content_type"], filename=row["original_name"])


@app.delete("/files/{file_id}")
def delete_file(
    file_id: int,
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = get_own_file(file_id, user, db)
    if row["stored_name"]:
        path = UPLOAD_DIR / str(user["id"]) / row["stored_name"]
        if path.exists():
            path.unlink()
    try:
        rag.delete_file(user["id"], file_id)  # remove its chunks from the vector database
    except Exception as e:
        logger.exception("Could not remove vectors for file_id=%s", file_id)
    db.execute("DELETE FROM files WHERE id = ?", (file_id,))
    db.commit()
    return {"message": "Deleted"}


# ---------- ask ----------
def fmt_time(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


@app.post("/ask")
def ask(
    data: AskIn,
    user: sqlite3.Row = Depends(current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    question = data.question.strip()
    if not question:
        raise HTTPException(400, "Type a question first")
    if len(question) > 1000:
        raise HTTPException(400, "Question is too long (max 1000 characters)")

    ready = db.execute(
        "SELECT id, original_name, kind, video_id FROM files WHERE owner_id = ? AND status = 'ready'",
        (user["id"],),
    ).fetchall()
    if not ready:
        raise HTTPException(
            400, "Add a file or YouTube link first, and wait until it shows 'Ready'."
        )
    by_id = {r["id"]: r for r in ready}

    file_ids = None
    if data.file_ids:
        file_ids = [i for i in data.file_ids if i in by_id]
        if not file_ids:
            raise HTTPException(400, "None of the selected files are ready")

    try:
        hits = rag.query(user["id"], question, k=TOP_K, file_ids=file_ids)
    except Exception as e:
        logger.exception("Search failed for user_id=%s", user["id"])
        raise HTTPException(500, "Search failed. Check the backend terminal for details.")
    hits = [h for h in hits if h["meta"]["file_id"] in by_id]
    if not hits:
        return {"answer": NOT_FOUND_MESSAGE, "sources": []}

    candidates, contexts = [], []
    for n, h in enumerate(hits, start=1):
        f = by_id[h["meta"]["file_id"]]
        if f["kind"] == "youtube":
            label = f"{f['original_name']}, {fmt_time(h['meta']['start'])}"
        elif f["kind"] == "pdf":
            label = f"{f['original_name']}, p. {h['meta']['page']}"
        else:
            label = f"{f['original_name']}, part {h['meta']['page']}"
        contexts.append(f"[{n}] ({label})\n{h['text']}")
        candidates.append(
            {
                "n": n,
                "file_id": f["id"],
                "name": f["original_name"],
                "kind": f["kind"],
                "page": h["meta"]["page"] if f["kind"] != "youtube" else None,
                "start_seconds": h["meta"]["start"] if f["kind"] == "youtube" else None,
                "video_id": f["video_id"],
                "label": label,
                "snippet": h["text"][:220],
            }
        )

    try:
        raw = llm.answer(question, contexts)
    except llm.LLMError as e:
        raise HTTPException(e.status, str(e))

    if raw.strip().upper().startswith("NOT_FOUND"):
        return {"answer": NOT_FOUND_MESSAGE, "sources": []}

    cited = {int(m) for m in re.findall(r"\[(\d+)\]", raw)}
    sources = [c for c in candidates if c["n"] in cited] or candidates[:3]
    return {"answer": raw, "sources": sources}


@app.get("/")
def root():
    return {"status": "AskLens API running", "docs": "/docs"}


@app.get("/health")
def health():
    """Lightweight liveness check; does not expose secrets or database contents."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=2)
        conn.execute("SELECT 1")
        conn.close()
        return {"status": "healthy"}
    except sqlite3.Error:
        logger.exception("Health check failed")
        raise HTTPException(status_code=503, detail="Database unavailable")
