"""YouTube helpers: parse links, get the title, fetch captions with timestamps."""
import json
import re
import urllib.parse
import urllib.request

ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


class YouTubeError(Exception):
    pass


def extract_video_id(url: str) -> str | None:
    url = (url or "").strip()
    if ID_RE.match(url):
        return url
    try:
        parsed = urllib.parse.urlparse(url if "://" in url else "https://" + url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com"):
        if parsed.path == "/watch":
            candidate = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
        else:
            m = re.match(r"^/(?:embed|shorts|live|v)/([^/?]+)", parsed.path)
            if m:
                candidate = m.group(1)
    if candidate and ID_RE.match(candidate):
        return candidate
    return None


def fetch_title(video_id: str) -> str:
    """Video title via YouTube's public oEmbed endpoint. Falls back to the id."""
    fallback = f"YouTube video {video_id}"
    try:
        watch = urllib.parse.quote(f"https://www.youtube.com/watch?v={video_id}", safe="")
        req = urllib.request.Request(
            f"https://www.youtube.com/oembed?url={watch}&format=json",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            title = json.loads(r.read().decode("utf-8")).get("title", "").strip()
        return title[:150] or fallback
    except Exception:
        return fallback


def fetch_segments(video_id: str) -> list[tuple[float, float, str]]:
    """Returns [(start_seconds, duration_seconds, text), ...] from the video's captions."""
    from youtube_transcript_api import (
        IpBlocked,
        NoTranscriptFound,
        RequestBlocked,
        TranscriptsDisabled,
        VideoUnavailable,
        YouTubeTranscriptApi,
    )

    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB", "hi"])
    except TranscriptsDisabled:
        raise YouTubeError("This video has captions turned off, so it cannot be read.")
    except NoTranscriptFound:
        raise YouTubeError("No English or Hindi captions were found for this video.")
    except VideoUnavailable:
        raise YouTubeError("This video is unavailable (private, removed or region locked).")
    except (IpBlocked, RequestBlocked):
        raise YouTubeError(
            "YouTube blocked the caption request from this network. "
            "Try again later or from a different network (mobile hotspot)."
        )
    except Exception as e:
        raise YouTubeError(f"Could not fetch captions: {e}")
    segments = [(s.start, s.duration, s.text) for s in fetched]
    if not segments:
        raise YouTubeError("The captions for this video are empty.")
    return segments
