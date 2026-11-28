"""Kick. The public API (api.kick.com) has no VOD/chat-history endpoints yet, so this uses the
website's JSON endpoints, which are unofficial and Cloudflare-fronted: verify before launch."""
import re
from datetime import datetime, timedelta, timezone
from typing import Iterator

import httpx

EMOTE_RE = re.compile(r"\[emote:\d+:([^\]]+)\]")
UA = {"User-Agent": "Mozilla/5.0 (compatible; ClipForge/0.1)", "Accept": "application/json"}


def video(uuid: str) -> dict:
    r = httpx.get(f"https://kick.com/api/v1/video/{uuid}", headers=UA, timeout=30)
    r.raise_for_status()
    v = r.json()
    ls = v.get("livestream") or {}
    ch = ls.get("channel") or {}
    cats = ls.get("categories") or []
    return {"title": ls.get("session_title") or "", "duration_s": int((ls.get("duration") or 0) / 1000),
            "user_id": str(ch.get("user_id") or ""), "channel_id": ch.get("id"), "user_login": ch.get("slug"),
            "created_at": ls.get("start_time") or ls.get("created_at"),
            "category": cats[0]["name"] if cats else None, "source": v.get("source")}


def emote_text(raw: str) -> tuple[str, list[str]]:
    """'[emote:123:KEKW] lol' -> ('KEKW lol', ['KEKW']) so emote signals match by name."""
    return EMOTE_RE.sub(r"\1", raw), EMOTE_RE.findall(raw)


def _parse_ts(s: str) -> datetime:
    t = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


class KickChat:
    """Chat history replay by time window (unofficial)."""

    def comments(self, channel_id: int, started_at: str, duration_s: int) -> Iterator[dict]:
        t0 = _parse_ts(started_at)
        t, seen = t0, set()
        with httpx.Client(headers=UA, timeout=30) as c:
            while (t - t0).total_seconds() < duration_s:
                r = c.get(f"https://kick.com/api/v2/channels/{channel_id}/messages",
                          params={"start_time": t.isoformat().replace("+00:00", "Z")})
                t += timedelta(seconds=5)
                if r.status_code != 200:
                    continue
                for m in (r.json().get("data") or {}).get("messages") or []:
                    if m["id"] in seen:
                        continue
                    seen.add(m["id"])
                    badges = [b.get("type") for b in (m.get("sender") or {}).get("identity", {}).get("badges", [])]
                    text, emotes = emote_text(m.get("content", ""))
                    yield {"t_offset_sec": (_parse_ts(m["created_at"]) - t0).total_seconds(),
                           "user_id": str(m.get("user_id")), "text": text, "emotes": emotes,
                           "badges": badges, "is_sub": "subscriber" in badges}
