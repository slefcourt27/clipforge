"""Per-second fusion of the four signal families (spec 5.3). A moment needs >= 2 families."""
import numpy as np

FAMILIES = ("chat", "audio", "speech", "gameplay")
DEFAULT_WEIGHTS = {"chat": 0.35, "gameplay": 0.25, "audio": 0.2, "speech": 0.2}
ACTIVE_THRESHOLD = 0.5
SINGLE_FAMILY_PENALTY = 0.3

# Features that are already 0..1 probabilities. Everything else is a z-score.
PROBABILITY_FEATURES = {"audio_events", "llm_semantic", "hud_events", "vision_check", "keyword_hits",
                        "native_clip_density", "clip_requests"}


def normalize(name: str, x: np.ndarray) -> np.ndarray:
    x = np.nan_to_num(np.asarray(x, dtype=float))
    if name in PROBABILITY_FEATURES:
        return np.clip(x, 0, 1)
    return np.clip(x / 3.0, 0, 1)  # z = 3 maps to 1.0, z = 1.5 to the 0.5 "active" threshold


def family_scores(features: dict[str, dict[str, np.ndarray]], n: int) -> dict[str, np.ndarray]:
    out = {}
    for fam in FAMILIES:
        arrs = [normalize(k, v[:n]) for k, v in (features.get(fam) or {}).items()]
        arrs = [np.pad(a, (0, n - len(a))) for a in arrs]
        out[fam] = np.max(arrs, axis=0) if arrs else np.zeros(n)
    # Loudness is weak on its own: it can only lift the audio family to half credit.
    if "audio" in features and set(features["audio"]) == {"loudness"}:
        out["audio"] = out["audio"] * 0.5
    return out


def fuse(features: dict[str, dict[str, np.ndarray]], n: int, weights: dict[str, float] | None = None):
    """Returns (raw, family_scores, active_count), each a length-n array (dict of arrays for families)."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    fams = family_scores(features, n)
    active = sum((fams[f] > ACTIVE_THRESHOLD).astype(int) for f in FAMILIES)
    raw = sum(w[f] * fams[f] for f in FAMILIES)
    raw = np.where(active < 2, raw * SINGLE_FAMILY_PENALTY, raw)
    return raw, fams, active
