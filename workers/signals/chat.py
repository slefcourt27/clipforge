"""Chat-family features from the replay JSONL (spec 5.2 A). Pure numpy."""
import re

import numpy as np

CLIP_RE = re.compile(r"\bclip\s*(it|that|this)?\b", re.I)
DEFAULT_EMOTES = {
    "funny": ["KEKW", "LUL", "OMEGALUL", "LMAO", "💀", "ICANT"],
    "hype": ["Pog", "PogChamp", "POGGERS", "W", "HOLY", "CLIP IT"],
    "fail": ["L", "F", "OMEGALUL", "Sadge"],
    "shock": ["monkaS", "WTF", "?????"],
}


def counts(times: list[float], n: int) -> np.ndarray:
    idx = np.clip(np.asarray(times, dtype=int), 0, n - 1) if len(times) else np.array([], int)
    return np.bincount(idx, minlength=n).astype(float)[:n]


def smooth(x: np.ndarray, k: int = 3) -> np.ndarray:
    return np.convolve(x, np.ones(k) / k, mode="same")


def rolling_z(x: np.ndarray, window: int = 300, floor: float = 0.5) -> np.ndarray:
    """z-score against a trailing rolling baseline (default 5 min)."""
    c = np.cumsum(np.insert(x, 0, 0.0))
    c2 = np.cumsum(np.insert(x * x, 0, 0.0))
    i = np.arange(len(x))
    lo = np.maximum(0, i - window)
    cnt = np.maximum(1, i - lo)
    mean = (c[i] - c[lo]) / cnt
    var = np.maximum(0, (c2[i] - c2[lo]) / cnt - mean ** 2)
    return (x - mean) / np.maximum(np.sqrt(var), floor)


def shift_back(x: np.ndarray, lag: int) -> np.ndarray:
    """Chat lags the moment: value at t becomes the chat value at t + lag."""
    return x if lag <= 0 else np.concatenate([x[lag:], np.zeros(lag)])


def estimate_lag(chat_rate: np.ndarray, audio: np.ndarray, max_lag: int = 15, default: int = 5) -> int:
    """Lag (2..max_lag s) maximizing correlation between audio peaks and later chat. Falls back to default."""
    best, best_c = default, 0.0
    a = (audio - audio.mean()) / (audio.std() or 1)
    c = (chat_rate - chat_rate.mean()) / (chat_rate.std() or 1)
    for lag in range(2, max_lag + 1):
        corr = float(np.mean(a[:-lag] * c[lag:])) if len(a) > lag else 0.0
        if corr > best_c:
            best, best_c = lag, corr
    return best if best_c > 0.05 else default


def _hit(words: list[str], toks: list[str], text: str) -> bool:
    # Plain emotes match whole tokens ("L" must not match "LUL"); phrases and symbols match substrings.
    return any((w in text) if (" " in w or not w.isalnum()) else (w in toks) for w in words)


def features(messages: list[dict], native_clips: list[tuple[float, float]], n: int,
             emotes: dict[str, list[str]] | None = None, lag: int = 5) -> dict[str, np.ndarray]:
    emotes = emotes or DEFAULT_EMOTES
    rate = smooth(counts([m["t_offset_sec"] for m in messages], n), 3)

    emote_counts = {k: np.zeros(n) for k in emotes}
    clip_req = np.zeros(n)
    users_by_10s: dict[int, set] = {}
    for m in messages:
        s = min(n - 1, max(0, int(m["t_offset_sec"])))
        text = m.get("text", "")
        toks = text.split() + list(m.get("emotes") or [])
        for cls, words in emotes.items():
            if _hit(words, toks, text):
                emote_counts[cls][s] += 1
        if CLIP_RE.search(text):
            clip_req[s] += 1
        users_by_10s.setdefault(s // 10, set()).add(m.get("user_id"))

    uniq = np.array([len(users_by_10s.get(s // 10, ())) for s in range(n)], dtype=float)
    density = np.zeros(n)
    for a, b in native_clips:
        density[max(0, int(a)):min(n, int(b) + 1)] += 1

    out = {
        "chat_rate": rolling_z(rate),
        "emote_burst": np.max([rolling_z(smooth(v, 3)) for v in emote_counts.values()], axis=0),
        "clip_requests": np.clip(smooth(clip_req, 5) * 2, 0, 1),
        "unique_chatters": rolling_z(uniq),
        "native_clip_density": np.clip(density / 2, 0, 1),  # 2+ overlapping clips = full score
    }
    return {k: v if k == "native_clip_density" else shift_back(v, lag) for k, v in out.items()}


def emote_classes(messages: list[dict], a: float, b: float, emotes: dict | None = None) -> dict[str, int]:
    """Emote class counts in [a, b): used in 'why we picked this' and the rank prompt."""
    emotes = emotes or DEFAULT_EMOTES
    out = {k: 0 for k in emotes}
    for m in messages:
        if a <= m["t_offset_sec"] < b:
            text = m.get("text", "")
            for cls, words in emotes.items():
                if _hit(words, text.split(), text):
                    out[cls] += 1
    return out
