"""Speech to text with segment timestamps via an OpenAI-compatible Whisper endpoint."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from .config import Settings
from .media import extract_audio_mp3

CHUNK_SECONDS = 20 * 60  # keeps each upload well under the 25 MB API limit


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


def transcribe(video: Path, duration: float, settings: Settings) -> list[Segment]:
    """Return timestamped segments, or [] when no transcription key is configured."""
    if not settings.whisper_key:
        return []
    segments: list[Segment] = []
    with tempfile.TemporaryDirectory() as tmp:
        offset = 0.0
        while offset < duration:
            chunk = Path(tmp) / f"chunk_{int(offset)}.mp3"
            extract_audio_mp3(video, chunk, start=offset, duration=CHUNK_SECONDS)
            for seg in _transcribe_file(chunk, settings):
                segments.append(Segment(seg.start + offset, seg.end + offset, seg.text))
            offset += CHUNK_SECONDS
    return segments


def _transcribe_file(audio: Path, settings: Settings) -> list[Segment]:
    with audio.open("rb") as fh:
        resp = httpx.post(
            f"{settings.whisper_base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.whisper_key}"},
            data={"model": settings.whisper_model, "response_format": "verbose_json",
                  "timestamp_granularities[]": "segment"},
            files={"file": (audio.name, fh, "audio/mpeg")},
            timeout=600,
        )
    resp.raise_for_status()
    return [Segment(float(s["start"]), float(s["end"]), s["text"].strip())
            for s in resp.json().get("segments", [])]


def text_between(segments: list[Segment], start: float, end: float) -> str:
    return " ".join(s.text for s in segments if s.end > start and s.start < end).strip()
