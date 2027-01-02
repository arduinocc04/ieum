from __future__ import annotations

from __future__ import annotations

import re
from typing import Iterator
from urllib.parse import parse_qs, urlsplit


_YOUTUBE_URL_PATTERN = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/"
    r"[^\s<>\"')\]]+",
    re.IGNORECASE,
)
_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
_DURATION_PATTERN = re.compile(
    r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$"
)


def _parse_start(value: str) -> int:
    if not value:
        return 0
    if value.isdigit():
        return int(value)
    match = _DURATION_PATTERN.fullmatch(value)
    if match is None or not any(match.groups()):
        return 0
    hours, minutes, seconds = (
        int(part) if part else 0 for part in match.groups()
    )
    return hours * 3600 + minutes * 60 + seconds


def parse_youtube_url(url: str) -> tuple[str, int] | None:
    cleaned = url.rstrip(".,;:!?")
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return None

    host = (parts.hostname or "").lower()
    path = parts.path.strip("/")
    segments = [segment for segment in path.split("/") if segment]
    query = parse_qs(parts.query)

    video_id = ""
    if host in {"youtu.be", "www.youtu.be"}:
        if segments:
            video_id = segments[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if segments == ["watch"]:
            values = query.get("v", [])
            video_id = values[0] if values else ""
        elif len(segments) >= 2 and segments[0] in {"shorts", "embed"}:
            video_id = segments[1]

    if not _VIDEO_ID_PATTERN.fullmatch(video_id):
        return None

    start_value = ""
    for key in ("start", "t"):
        values = query.get(key)
        if values:
            start_value = values[0]
            break
    return video_id, _parse_start(start_value)


def iter_youtube_urls(
    text: str,
) -> Iterator[tuple[int, int, str, int]]:
    for match in _YOUTUBE_URL_PATTERN.finditer(text):
        raw_url = match.group(0)
        cleaned = raw_url.rstrip(".,;:!?")
        parsed = parse_youtube_url(cleaned)
        if parsed is None:
            continue
        video_id, start = parsed
        end = match.start() + len(cleaned)
        yield match.start(), end, video_id, start


def render_youtube_embed(video_id: str, start: int = 0) -> str:
    source = f"https://www.youtube.com/embed/{video_id}"
    if start > 0:
        source += f"?start={start}"
    return (
        '<span class="youtube-embed" style="display:block;position:relative;'
        'width:100%;aspect-ratio:16/9;margin:1rem 0;">'
        f'<iframe src="{source}" title="YouTube video player" '
        'loading="lazy" '
        'style="position:absolute;inset:0;width:100%;height:100%;'
        'border:0;" '
        'allow="accelerometer; autoplay; clipboard-write; '
        'encrypted-media; gyroscope; picture-in-picture; web-share" '
        "allowfullscreen></iframe></span>"
    )
