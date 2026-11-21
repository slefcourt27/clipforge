"""Slide a fixed-length window over the VOD and describe each window with features."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .signals import HOP_SECONDS
from .transcribe import Segment

HYPE_WORDS = re.compile(
    r"\b(no way|oh my god|omg|let'?s go+|what+|holy|insane|clutch|lol|lmao|haha+|wtf|bro|dude|"
    r"yes+|no+|crazy|unbelievable|wow|gg|dead|help)\b",
    re.IGNORECASE,
)

FEATURES = [
    "loud_mean",      # average excitement z-score
    "loud_peak",      # loudest moment
    "loud_bursts",    # share of frames well above baseline
    "loud_rise",      # second half louder than first: builds to a payoff
    "speech_rate",    # words per second
    "hype_words",     # hype words per 10 words
    "punctuation",    # ! and ? per sentence
    "position",       # 0 at stream start, 1 at the end
    "llm_score",      # Claude's 0-1 virality judgment (0.5 when unavailable)
]

# Hand-set starting weights: the ranker begins here and learns from ratings.
PRIOR_WEIGHTS = {
    "loud_mean": 0.8, "loud_peak": 0.6, "loud_bursts": 0.8, "loud_rise": 0.3,
    "speech_rate": 0.2, "hype_words": 0.5, "punctuation": 0.2, "position": 0.0,
    "llm_score": 1.5,
}


@dataclass
class Candidate:
    start: float
    end: float
    features: dict[str, float]
    transcript: str = ""
    title: str = ""
    reason: str = ""
    extra: dict = field(default_factory=dict)

    def vector(self) -> np.ndarray:
        return np.array([self.features.get(f, 0.0) for f in FEATURES], dtype=np.float64)


def build_candidates(
    excite: np.ndarray,
    segments: list[Segment],
    duration: float,
    clip_len: float,
) -> list[Candidate]:
    if duration < clip_len:
        clip_len = duration
    step = max(1.0, clip_len / 4)
    starts = np.arange(0.0, max(duration - clip_len, 0.0) + 1e-6, step)
    out = []
    for s in starts:
        e = s + clip_len
        a, b = int(s / HOP_SECONDS), max(int(e / HOP_SECONDS), int(s / HOP_SECONDS) + 1)
        win = excite[a:b] if excite.size else np.zeros(1)
        if win.size == 0:
            win = np.zeros(1)
        half = max(win.size // 2, 1)
        text = " ".join(seg.text for seg in segments if seg.end > s and seg.start < e).strip()
        words = text.split()
        sentences = max(len(re.findall(r"[.!?]", text)), 1)
        feats = {
            "loud_mean": float(np.clip(np.mean(win) / 3, -2, 2)),
            "loud_peak": float(np.clip(np.max(win) / 6, -2, 2)),
            "loud_bursts": float(np.mean(win > 2.0)),
            "loud_rise": float(np.clip((np.mean(win[half:]) - np.mean(win[:half])) / 3, -2, 2)),
            "speech_rate": float(min(len(words) / clip_len / 3.0, 2.0)),
            "hype_words": float(min(len(HYPE_WORDS.findall(text)) / max(len(words), 1) * 10, 2.0)),
            "punctuation": float(min(len(re.findall(r"[!?]", text)) / sentences, 2.0)),
            "position": float(s / duration) if duration else 0.0,
            "llm_score": 0.5,
        }
        out.append(Candidate(float(s), float(e), feats, transcript=text))
    return out


def snap_to_speech(c: Candidate, segments: list[Segment], max_shift: float = 3.0) -> Candidate:
    """Start the clip at the beginning of a sentence if one starts just before it."""
    best = None
    for seg in segments:
        if c.start - max_shift <= seg.start <= c.start + 0.5:
            best = seg.start if best is None else max(best, seg.start)
    if best is not None and best >= 0:
        length = c.end - c.start
        c.start, c.end = float(best), float(best) + length
    return c


def non_overlapping(cands: list[Candidate], scores: np.ndarray, k: int, max_overlap: float = 0.25) -> list[Candidate]:
    """Pick the top-k by score, skipping windows that overlap an already-chosen one too much."""
    chosen: list[Candidate] = []
    for i in np.argsort(-scores):
        c = cands[int(i)]
        length = c.end - c.start
        if all(max(0.0, min(c.end, o.end) - max(c.start, o.start)) <= max_overlap * length for o in chosen):
            chosen.append(c)
            if len(chosen) == k:
                break
    return chosen
