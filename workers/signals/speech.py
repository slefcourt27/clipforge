"""Speech-family features (spec 5.2 C): Deepgram transcript, keyword hits, gated LLM semantics."""
import json

import httpx
import numpy as np

from workers.env import MODEL_BULK, need
from workers.llm import Cost, CreditExhausted, json_call

DEEPGRAM_USD_PER_MIN = 0.0048


def transcribe(audio_url: str, keyterms: list[str]) -> dict:
    params = [("model", "nova-3"), ("smart_format", "true"), ("punctuate", "true"), ("diarize", "true")]
    params += [("keyterm", k) for k in keyterms[:100]]
    r = httpx.post("https://api.deepgram.com/v1/listen", params=params, json={"url": audio_url},
                   headers={"Authorization": f"Token {need('DEEPGRAM_API_KEY')}"}, timeout=1800)
    r.raise_for_status()
    return r.json()


def words_from_deepgram(resp: dict) -> list[dict]:
    alt = resp["results"]["channels"][0]["alternatives"][0]
    return [{"w": w.get("punctuated_word") or w["word"], "s": w["start"], "e": w["end"],
             "speaker": w.get("speaker", 0), "conf": w.get("confidence", 1)} for w in alt.get("words", [])]


def sentence_bounds(words: list[dict]) -> tuple[list[float], list[float]]:
    starts, ends, new = [], [], True
    for w in words:
        if new:
            starts.append(w["s"])
        new = w["w"].rstrip("\"')").endswith((".", "!", "?"))
        if new:
            ends.append(w["e"])
    return starts, ends


def keyword_hits(words: list[dict], keywords: list[str], n: int) -> np.ndarray:
    out = np.zeros(n)
    toks = [(w["w"].lower().strip(".,!?\"'"), w["s"]) for w in words]
    kws = [k.lower().split() for k in keywords]
    for i in range(len(toks)):
        for kw in kws:
            if [t for t, _ in toks[i:i + len(kw)]] == kw:
                s = int(toks[i][1])
                out[max(0, s - 1):min(n, s + 2)] = 1.0
    return out


SEMANTIC_SYSTEM = """You score 60-second chunks of a livestream transcript for short-form clip potential.
Reply with JSON only: {"funny":0-1,"clutch":0-1,"rage":0-1,"story":0-1,"wholesome":0-1,"controversial":0-1,
"best_quote":"...","start_word_idx":int,"end_word_idx":int}. Indices refer to the numbered words given."""


def llm_semantic(words: list[dict], gate: np.ndarray, n: int, game: str, chat_summary,
                 cost: Cost, threshold: float = 0.5, chunk_s: int = 60) -> tuple[np.ndarray, dict]:
    """Only chunks where another family is already above threshold are sent (cost guardrail)."""
    out, notes = np.zeros(n), {}
    for c0 in range(0, n, chunk_s):
        if gate[c0:c0 + chunk_s].max(initial=0) <= threshold:
            continue
        cw = [w for w in words if c0 <= w["s"] < c0 + chunk_s]
        if len(cw) < 8:
            continue
        numbered = " ".join(f"[{i}]{w['w']}" for i, w in enumerate(cw))
        try:
            r = json_call(MODEL_BULK, SEMANTIC_SYSTEM,
                          f"Game: {game}\nChat during this minute: {json.dumps(chat_summary(c0, c0 + chunk_s))}\n"
                          f"Transcript: {numbered}", max_tokens=400, cost=cost)
        except CreditExhausted:
            raise
        except Exception:
            continue
        score = max(float(r.get(k, 0) or 0) for k in ("funny", "clutch", "rage", "story", "wholesome", "controversial"))
        a = cw[min(int(r.get("start_word_idx") or 0), len(cw) - 1)]["s"]
        b = cw[min(int(r.get("end_word_idx") or len(cw) - 1), len(cw) - 1)]["e"]
        out[int(a):int(b) + 1] = np.maximum(out[int(a):int(b) + 1], score)
        notes[c0] = r
    return out, notes
