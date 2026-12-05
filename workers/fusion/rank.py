"""Final ranking with Claude (spec 5.3) plus a deterministic 'why we picked this'."""
import json

from workers.env import MODEL_FINAL
from workers.llm import Cost, CreditExhausted, json_call

RANK_SYSTEM = """You are a short-form video editor for gaming streamers. You receive candidate moments from one
VOD with transcript, chat summary, signal breakdown and a vision description. Pick the best ones for TikTok,
Reels and Shorts this week. Reply with JSON only: {"clips":[{"id":int,"score":0-100,"reason":"one plain sentence a
streamer understands","hook_text":"<=7 words, on-screen hook","title":"...","post_caption":"...","hashtags":["#..."],
"suggested_voice_fx":{"preset":"<preset id>","from":seconds_from_window_start,"to":seconds} or null,
"suggested_caption_style_id":"<style id>"}]}. Order by score, best first. Never invent events that the inputs do
not support. Do not name real people in hooks other than the streamer."""


def reason_from_signals(c: dict) -> str:
    """Plain-English summary of the strongest signals, e.g. 'chat spiked 6x, laughter, kill banner detected'."""
    bits = []
    sig = c.get("signals", {})
    if (r := sig.get("chat_rate_x")) and r >= 2:
        bits.append(f"chat spiked {r:.0f}x")
    bits += sig.get("audio_events", [])[:2]
    if sig.get("hud"):
        bits.append(f"{sig['hud'][0].lower()} banner detected")
    if n := sig.get("native_clips"):
        bits.append(f"{n} viewer clip{'s' if n > 1 else ''}")
    if sig.get("clip_requests"):
        bits.append("chat asked to clip it")
    if q := sig.get("quote"):
        bits.append(f'"{q[:60]}"')
    return ", ".join(bits[:4]) or "strong reaction across chat and gameplay"


def rank(cands: list[dict], game: dict, n: int, style_ids: list[str], voice_ids: list[str],
         trend_hashtags: list[str], cost: Cost) -> list[dict]:
    """cands: [{id, start, end, peak, raw_score, transcript, chat, signals, vision}]. Returns ranked dicts."""
    payload = [{k: c.get(k) for k in ("id", "start", "end", "transcript", "chat", "signals", "vision")} for c in cands]
    user = (f"Game: {game['name']}\nTrending hashtags this week: {trend_hashtags or game.get('hashtags')}\n"
            f"Caption style ids (trending first): {style_ids}\nVoice preset ids: {voice_ids}\n"
            f"Return the best {n}.\nCandidates:\n{json.dumps(payload, default=str)[:180000]}")
    try:
        out = json_call(MODEL_FINAL, RANK_SYSTEM, user, max_tokens=8000, cost=cost)["clips"]
    except CreditExhausted:
        raise
    except Exception:
        out = []
    by_id = {c["id"]: c for c in cands}
    ranked = [o for o in out if o.get("id") in by_id]
    if len(ranked) < min(n, len(cands)):  # LLM failed or returned too few: fill by raw score
        have = {o["id"] for o in ranked}
        for c in sorted(cands, key=lambda c: -c["raw_score"]):
            if c["id"] not in have and len(ranked) < n:
                ranked.append({"id": c["id"], "score": round(c["raw_score"] * 100), "hook_text": "",
                               "title": "", "post_caption": "", "hashtags": game.get("hashtags", [])})
    for o in ranked:
        if not o.get("reason"):
            o["reason"] = reason_from_signals(by_id[o["id"]])
        o["hook_text"] = " ".join(str(o.get("hook_text") or "").split()[:7])
        if o.get("suggested_caption_style_id") not in style_ids:
            o["suggested_caption_style_id"] = style_ids[0] if style_ids else "bold_pop_yellow"
        fx = o.get("suggested_voice_fx")
        if not (isinstance(fx, dict) and fx.get("preset") in voice_ids):
            o["suggested_voice_fx"] = None
    return ranked[:n]
