"""Peak picking and clip-window building (spec 5.3)."""
from dataclasses import dataclass

import numpy as np


@dataclass
class Window:
    start: float
    end: float
    peak: float
    score: float


def peak_pick(raw: np.ndarray, min_sep: int = 45, top: int = 60, min_score: float = 1e-6) -> list[int]:
    """Greedy: take the highest second, suppress +-min_sep around it, repeat."""
    r = np.asarray(raw, dtype=float).copy()
    peaks = []
    while len(peaks) < top:
        i = int(np.argmax(r))
        if r[i] <= min_score:
            break
        peaks.append(i)
        r[max(0, i - min_sep):i + min_sep + 1] = -np.inf
    return peaks


def reaction_end(raw: np.ndarray, peak: int, max_after: int = 20) -> int:
    """First second after the peak where the score drops below half the peak."""
    thresh = raw[peak] * 0.5
    for t in range(peak + 1, min(len(raw), peak + max_after)):
        if raw[t] < thresh:
            return t
    return min(len(raw) - 1, peak + max_after)


def _latest_in(points, lo, hi):
    c = [p for p in points if lo <= p <= hi]
    return max(c) if c else None


def _earliest_in(points, lo, hi):
    c = [p for p in points if lo <= p <= hi]
    return min(c) if c else None


def build_window(raw: np.ndarray, peak: int, *, sentence_starts=(), sentence_ends=(), scene_cuts=(),
                 min_len: float = 15, max_len: float = 60, target: tuple[float, float] = (25, 40)) -> Window:
    dur = len(raw)
    # Start 8-20 s before the peak, snapped to a sentence start (preferred) or a scene cut.
    lo, hi = peak - 20, peak - 8
    start = _latest_in(sentence_starts, lo, hi)
    if start is None:
        start = _latest_in(scene_cuts, lo, hi)
    if start is None:
        start = peak - 12
    # End 2-6 s after the reaction ends, snapped to a sentence end.
    rend = reaction_end(raw, peak)
    end = _earliest_in(sentence_ends, rend + 2, rend + 6)
    if end is None:
        end = rend + 4

    # Stretch toward the target length by moving the start earlier (the setup matters).
    if end - start < target[0]:
        start = _latest_in(sentence_starts, end - target[1], end - target[0]) or end - target[0]
    start, end = max(0.0, float(start)), min(float(dur), float(end))
    if end - start < min_len:
        end = min(float(dur), start + min_len)
        start = max(0.0, end - min_len)
    if end - start > max_len:
        start = end - max_len
    return Window(start, end, float(peak), float(raw[peak]))


def windows(raw: np.ndarray, **kw) -> list[Window]:
    top = kw.pop("top", 60)
    return [build_window(raw, p, **kw) for p in peak_pick(raw, top=top)]
