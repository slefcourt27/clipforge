"""Per-example features and per-game aggregation (spec 9.3). Pure parts are unit-tested."""
import re
from collections import Counter

import httpx
import numpy as np

from workers.env import MODEL_FINAL
from workers.llm import Cost, CreditExhausted, json_call

HOOK_PATTERNS = [
    ("pov", re.compile(r"^\s*pov\b", re.I)),
    ("when_you", re.compile(r"^\s*when (you|u|your)\b", re.I)),
    ("he_really_thought", re.compile(r"\b(he|she|they|bro) (really )?thought\b", re.I)),
    ("low_hp", re.compile(r"\b1 ?hp\b|\bone hp\b", re.I)),
    ("question", re.compile(r"\?\s*$")),
    ("number_stat", re.compile(r"\b\d+(\.\d+)?\s?(k|kills?|iq|%|x)\b|\b1v\d\b", re.I)),
    ("caps_exclaim", re.compile(r"^[^a-z]*[A-Z]{3,}[^a-z]*!?$")),
]
MOMENT_WORDS = {
    "clutch": ["clutch", "1v", "ace", "comeback"], "fail": ["fail", "throw", "worst", "died", "lost"],
    "funny": ["funny", "lol", "lmao", "hilarious", "😂", "💀"], "rage": ["rage", "tilt", "angry", "mad"],
    "police_chase": ["cops", "chase", "police", "pit"], "steal": ["steal", "stole", "smite"],
    "troll": ["troll", "trolling", "prank"], "wholesome": ["wholesome", "sweet", "cute"],
    "story": ["story", "storytime", "told"],
}
VOICE_WORDS = {"slow_deep": ["slowed", "deep voice", "dramatic"], "chipmunk": ["chipmunk", "high pitch", "sped up"],
               "echo_dramatic": ["echo", "reverb"], "bass_boost": ["bass boosted", "earrape"]}
HASHTAG_RE = re.compile(r"#\w+")
BUNDLED_FONTS = {"sans_heavy": "Montserrat", "condensed": "Bebas Neue", "condensed_heavy": "Anton",
                 "rounded": "Poppins", "comic": "Bangers", "playful": "Luckiest Guy", "handwritten": "Permanent Marker"}
ANIMATIONS = {"none", "pop", "bounce", "karaoke", "typewriter", "slide_up", "shake_on_emphasis"}


def hook_pattern(title: str) -> str:
    return next((name for name, rx in HOOK_PATTERNS if rx.search(title)), "other")


def moment_type(text: str) -> str:
    t = text.lower()
    scores = {k: sum(t.count(w) for w in ws) for k, ws in MOMENT_WORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "other"


def hashtags(text: str) -> list[str]:
    return [h.lower() for h in HASHTAG_RE.findall(text)]


def voice_fx_from_text(text: str) -> list[str]:
    """Voice FX inferred from title/description (we do not pull audio from sources whose terms forbid it)."""
    t = text.lower()
    return [k for k, ws in VOICE_WORDS.items() if any(w in t for w in ws)]


def style_vector(s: dict) -> np.ndarray:
    return np.array([s["font_weight"] / 900, s["font_size_pct"] / 10, float(s["uppercase"]),
                     s["position"]["y_pct"] / 100, s["words_per_line"] / 4, s["stroke"]["width_px"] / 10])


def kmeans(X: np.ndarray, k: int, weights: np.ndarray | None = None, iters: int = 50, seed: int = 0):
    """Small weighted k-means (no sklearn dependency for ~100 points)."""
    rng = np.random.default_rng(seed)
    k = min(k, len(X))
    w = np.ones(len(X)) if weights is None else weights
    centers = X[rng.choice(len(X), k, replace=False)]
    for _ in range(iters):
        labels = np.argmin(((X[:, None] - centers[None]) ** 2).sum(-1), axis=1)
        new = np.array([np.average(X[labels == j], axis=0, weights=w[labels == j]) if (labels == j).any() else centers[j]
                        for j in range(k)])
        if np.allclose(new, centers):
            break
        centers = new
    return labels, centers


STYLE_SYSTEM = """You look at a short-form gaming video thumbnail and describe its burned-in caption style.
Reply with JSON only: {"has_captions":bool,"font_category":"sans_heavy|condensed|condensed_heavy|rounded|comic|playful|handwritten",
"font_weight":100-900,"uppercase":bool,"fill":"#RRGGBB","highlight_fill":"#RRGGBB","stroke":{"color":"#RRGGBB","width_px":0-12},
"position":{"y_pct":0-100},"words_per_line":1-5,"animation_guess":"none|pop|bounce|karaoke|typewriter|slide_up|shake_on_emphasis",
"emoji":bool,"hook_text":"text overlay in the top area or null"}"""


def caption_style_from_image(url: str, cost: Cost) -> dict | None:
    # shortcut: reads the public thumbnail, not video frames (keeps us inside YouTube/Twitch ToS);
    # upgrade to transient frame sampling only where a source's terms allow it.
    try:
        img = httpx.get(url, timeout=20).content
        r = json_call(MODEL_FINAL, STYLE_SYSTEM, "Describe the caption style.", images=[img], max_tokens=400, cost=cost)
    except CreditExhausted:
        raise
    except Exception:
        return None
    return r if r.get("has_captions") else None


def to_style(spec: dict, style_id: str, name: str) -> dict:
    """Vision output -> a caption_styles spec, with the font snapped to a bundled open font."""
    stroke = spec.get("stroke") or {}
    return {
        "id": style_id, "name": name,
        "font_family": BUNDLED_FONTS.get(spec.get("font_category"), "Montserrat"),
        "font_weight": int(spec.get("font_weight", 900)), "font_size_pct": float(spec.get("font_size_pct", 7.2)),
        "uppercase": bool(spec.get("uppercase", True)), "fill": spec.get("fill", "#FFFFFF"),
        "highlight_fill": spec.get("highlight_fill", "#FFE600"),
        "stroke": {"color": stroke.get("color", "#000000"), "width_px": int(stroke.get("width_px", 8))},
        "shadow": {"color": "#00000099", "x": 0, "y": 6, "blur": 0},
        "position": {"anchor": "center", "y_pct": float((spec.get("position") or {}).get("y_pct", 68))},
        "words_per_line": int(spec.get("words_per_line", 3)),
        "animation": spec.get("animation_guess") if spec.get("animation_guess") in ANIMATIONS else "pop",
        "active_word": "highlight", "emoji": bool(spec.get("emoji", False)),
    }


def aggregate(examples: list[dict]) -> dict:
    """Performance-weighted distributions per game."""
    if not examples:
        return {}
    w = np.array([max(1.0, e["metrics"].get("views_per_hour", 1)) for e in examples])
    w = w / w.sum()
    best_first = sorted(examples, key=lambda e: -e["metrics"].get("views_per_hour", 0))

    def weighted_top(key, k=5):
        c = Counter()
        for e, wi in zip(examples, w):
            vals = e["features"].get(key)
            for v in (vals if isinstance(vals, list) else [vals]):
                if v:
                    c[v] += wi
        return [{"value": v, "weight": round(float(s), 3)} for v, s in c.most_common(k)]

    durs = np.array([e["features"]["duration_s"] for e in examples], dtype=float)
    order = np.argsort(durs)
    cum = np.cumsum(w[order])
    q = lambda p: float(durs[order][min(len(durs) - 1, int(np.searchsorted(cum, p)))])
    hooks: dict[str, list] = {}
    for e in best_first:
        hooks.setdefault(e["features"]["hook_pattern"], []).append({"title": e["title"], "url": e["url"]})
    return {
        "avg_length_s": round(float(np.average(durs, weights=w)), 1),
        "ideal_length": [round(q(0.25)), round(q(0.75))],
        "hook_patterns": [{**h, "examples": hooks.get(h["value"], [])[:3]} for h in weighted_top("hook_pattern")],
        "moment_types": weighted_top("moment_type"),
        "hashtags": [h["value"] for h in weighted_top("hashtags", 5)],
        "voice_fx": weighted_top("voice_fx"),
        "examples": [{"title": e["title"], "url": e["url"], "views": e["metrics"].get("views")} for e in best_first[:10]],
    }
