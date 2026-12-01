"""RAG helpers: text extraction, chunking, embeddings (bge-small) and ChromaDB (one collection per user)."""
import re
import threading
from pathlib import Path

import chromadb
import fitz  # PyMuPDF

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_SIZE = 800          # characters per text chunk
CHUNK_OVERLAP = 150
VIDEO_CHUNK_SECONDS = 30  # video chunks cover ~30-36 s, so a cited timestamp is close to the spoken words

_lock = threading.Lock()
_embedder = None
_client = None
_chroma_dir: Path | None = None


# ---------- setup ----------
def configure(chroma_dir: Path) -> None:
    global _chroma_dir, _client
    _chroma_dir = Path(chroma_dir)
    _client = None


def set_embedder(embedder) -> None:
    """Used by tests to plug in a fake embedder."""
    global _embedder
    _embedder = embedder


class FastEmbedder:
    """bge-small-en-v1.5 through fastembed (ONNX, no PyTorch needed)."""

    def __init__(self):
        from fastembed import TextEmbedding

        self.model = TextEmbedding(model_name=EMBED_MODEL)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self.model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self.model.query_embed(text))).tolist()


def get_embedder():
    global _embedder
    with _lock:
        if _embedder is None:
            _embedder = FastEmbedder()
        return _embedder


def warm_up() -> None:
    """Load the embedding model at startup so the first upload is not slow."""
    try:
        get_embedder()
        print("[asklens] embedding model ready")
    except Exception as e:  # e.g. no internet on the very first run
        print(f"[asklens] WARNING: could not load embedding model yet: {e}")


def get_client():
    global _client
    with _lock:
        if _client is None:
            if _chroma_dir is None:
                raise RuntimeError("rag.configure() was not called")
            _chroma_dir.mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(path=str(_chroma_dir))
        return _client


def collection(user_id: int):
    """Every user gets their own collection, so searches can never cross users."""
    return get_client().get_or_create_collection(
        f"user_{user_id}", metadata={"hnsw:space": "cosine"}
    )


# ---------- chunking ----------
def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    chunks, start, n = [], 0, len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            # try to cut at a paragraph / sentence / word boundary near the end of the window
            window_start = start + int(size * 0.75)
            best = max(
                text.rfind("\n\n", window_start, end),
                text.rfind(". ", window_start, end),
                text.rfind("\n", window_start, end),
                text.rfind(" ", window_start, end),
            )
            if best >= window_start:
                end = best + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def records_from_pdf(path: Path) -> list[dict]:
    """One record per chunk, remembering the page number."""
    records = []
    try:
        doc = fitz.open(path)
    except Exception as e:
        raise ValueError(f"Could not open the PDF: {e}")
    try:
        if doc.needs_pass:
            raise ValueError("This PDF is password protected")
        for i, page in enumerate(doc):
            for piece in chunk_text(page.get_text()):
                records.append({"text": piece, "page": i + 1, "start": 0})
    finally:
        doc.close()
    if not records:
        raise ValueError("No text found. This looks like a scanned PDF (images only).")
    return records


def records_from_txt(path: Path) -> list[dict]:
    text = path.read_bytes().decode("utf-8", errors="replace")
    pieces = chunk_text(text)
    if not pieces:
        raise ValueError("The text file is empty")
    # for TXT files the "page" is the part number
    return [{"text": p, "page": i + 1, "start": 0} for i, p in enumerate(pieces)]


def chunk_segments(segments, target: int = VIDEO_CHUNK_SECONDS) -> list[dict]:
    """segments: iterable of (start_seconds, duration_seconds, text) -> ~45 second chunks."""
    records, cur, cur_start = [], [], None

    def flush():
        nonlocal cur, cur_start
        if cur:
            records.append({"text": " ".join(cur).strip(), "page": 0, "start": int(cur_start)})
        cur, cur_start = [], None

    for start, dur, text in segments:
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text:
            continue
        if cur_start is None:
            cur_start = start
        cur.append(text)
        if start + dur - cur_start >= target:
            flush()
    flush()
    return records


# ---------- vector store ----------
def add_records(user_id: int, file_id: int, kind: str, records: list[dict]) -> None:
    embedder = get_embedder()
    col = collection(user_id)
    batch = 64
    for i in range(0, len(records), batch):
        part = records[i : i + batch]
        embeddings = embedder.embed_documents([r["text"] for r in part])
        col.add(
            ids=[f"{file_id}-{i + j}" for j in range(len(part))],
            documents=[r["text"] for r in part],
            embeddings=embeddings,
            metadatas=[
                {"file_id": file_id, "kind": kind, "page": r["page"], "start": r["start"]}
                for r in part
            ],
        )


def delete_file(user_id: int, file_id: int) -> None:
    collection(user_id).delete(where={"file_id": file_id})


def query(user_id: int, question: str, k: int = 5, file_ids: list[int] | None = None) -> list[dict]:
    col = collection(user_id)
    total = col.count()
    if total == 0:
        return []
    emb = get_embedder().embed_query(question)
    kwargs = {}
    if file_ids:
        kwargs["where"] = {"file_id": {"$in": list(file_ids)}}
    res = col.query(query_embeddings=[emb], n_results=min(k, total), **kwargs)
    hits = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"text": text, "meta": meta, "distance": dist})
    return hits
