"""Claude judges which candidate moments would make a good short clip.

Your past ratings ride along in the prompt as liked and disliked examples
("prompt memory"), so the judgment adapts from the very first thumbs up or down.
"""

from __future__ import annotations

import json
import logging

import anthropic

from .candidates import Candidate
from .config import Settings

log = logging.getLogger(__name__)

SYSTEM = """You are a short-form video editor for livestreamers. You pick moments from a \
stream recording that would work as a standalone vertical clip on TikTok, YouTube Shorts \
or Instagram Reels. Good clips have a clear hook in the first seconds, a reaction or \
payoff, and make sense without the rest of the stream. Score each candidate from 0 to 10, \
give it a short punchy title (under 60 characters), and a one-sentence reason. Use the \
streamer's own liked and disliked examples, when given, as the strongest signal of taste."""

SCHEMA = {
    "type": "object",
    "properties": {
        "clips": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "score": {"type": "number"},
                    "title": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "score", "title", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["clips"],
    "additionalProperties": False,
}


def _examples(rated: list[dict], limit: int = 5) -> str:
    liked = [r for r in reversed(rated) if r["rating"] == 1 and r.get("transcript")][:limit]
    disliked = [r for r in reversed(rated) if r["rating"] == 0 and r.get("transcript")][:limit]
    if not liked and not disliked:
        return ""
    parts = ["<taste_examples>"]
    for r in liked:
        parts.append(f'<liked title="{r.get("title", "")}">{r["transcript"][:600]}</liked>')
    for r in disliked:
        parts.append(f'<disliked title="{r.get("title", "")}">{r["transcript"][:600]}</disliked>')
    parts.append("</taste_examples>")
    return "\n".join(parts)


def judge(cands: list[Candidate], rated: list[dict], settings: Settings) -> bool:
    """Fill llm_score (0-1), title and reason on each candidate. Returns False if skipped."""
    if not settings.anthropic_key or not cands or not any(c.transcript for c in cands):
        return False
    lines = []
    for i, c in enumerate(cands):
        lines.append(
            f'<candidate id="{i}" start="{c.start:.0f}s" loudness="{c.features["loud_mean"]:+.2f}" '
            f'peak="{c.features["loud_peak"]:+.2f}">{c.transcript[:1200] or "(no speech)"}</candidate>'
        )
    prompt = "\n\n".join(filter(None, [
        _examples(rated),
        "<candidates>\n" + "\n".join(lines) + "\n</candidates>",
        f"Score all {len(cands)} candidates.",
    ]))
    client = anthropic.Anthropic(api_key=settings.anthropic_key)
    try:
        resp = client.beta.messages.create(
            model=settings.model,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIError as e:
        log.warning("Claude scoring failed, using heuristics only: %s", e)
        return False
    if resp.stop_reason == "refusal":
        log.warning("Claude declined to score this batch; using heuristics only")
        return False
    text = "".join(b.text for b in resp.content if b.type == "text")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        log.warning("Could not parse Claude's scores; using heuristics only")
        return False
    for item in data.get("clips", []):
        i = item.get("id")
        if isinstance(i, int) and 0 <= i < len(cands):
            c = cands[i]
            c.features["llm_score"] = max(0.0, min(float(item["score"]) / 10.0, 1.0))
            c.title = item.get("title", "")[:80]
            c.reason = item.get("reason", "")
    return True
