import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import rag
import youtube
import main


def test_chunk_text_preserves_content():
    text = "This is a sentence. " * 120
    chunks = rag.chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)
    assert "This is a sentence." in " ".join(chunks)


def test_extract_youtube_video_id_variants():
    video_id = "dQw4w9WgXcQ"
    assert youtube.extract_video_id(video_id) == video_id
    assert youtube.extract_video_id(f"https://youtu.be/{video_id}") == video_id
    assert youtube.extract_video_id(f"https://www.youtube.com/watch?v={video_id}") == video_id
    assert youtube.extract_video_id("https://example.com/not-youtube") is None


def test_format_video_timestamps():
    assert main.fmt_time(65) == "1:05"
    assert main.fmt_time(3661) == "1:01:01"


def test_health_endpoint():
    from fastapi.testclient import TestClient
    client = TestClient(main.app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
