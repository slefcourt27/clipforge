"""Audio loudness signal: where the stream gets loud relative to its own baseline."""

from __future__ import annotations

import numpy as np

from .media import SAMPLE_RATE

HOP_SECONDS = 0.5


def loudness_db(audio: np.ndarray, hop: float = HOP_SECONDS) -> np.ndarray:
    """RMS loudness in dBFS for each hop-length frame."""
    n = int(SAMPLE_RATE * hop)
    frames = len(audio) // n
    if frames == 0:
        return np.zeros(0, dtype=np.float32)
    x = audio[: frames * n].reshape(frames, n)
    rms = np.sqrt(np.mean(x * x, axis=1) + 1e-10)
    return (20 * np.log10(rms)).astype(np.float32)


def excitement(db: np.ndarray) -> np.ndarray:
    """Robust z-score of loudness: how far each frame sits above the stream's typical level."""
    if db.size == 0:
        return db
    med = float(np.median(db))
    mad = float(np.median(np.abs(db - med))) * 1.4826 + 1e-3
    return (db - med) / mad
