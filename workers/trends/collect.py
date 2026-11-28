"""Weekly trend sources (spec 9.2). Official APIs only; links + metadata stored, never media."""
from datetime import datetime, timedelta, timezone

import httpx

from workers.env import need
from workers.ingest import twitch

YT = "https://www.googleapis.com/youtube/v3"


def iso_duration(s: str) -> int:
    """PT1M5S -> 65."""
    total, num = 0, ""
    for ch in s.replace("PT", ""):
        if ch.isdigit():
            num += ch
        elif ch in "HMS":
            total += int(num or 0) * {"H": 3600, "M": 60, "S": 1}[ch]
            num = ""
    return total


def youtube_shorts(game_name: str, limit: int = 50) -> list[dict]:
    """search.list costs 100 quota units; one call per game per week keeps us far under 10k/day."""
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    s = httpx.get(f"{YT}/search", timeout=30, params={
        "key": need("YOUTUBE_API_KEY"), "part": "snippet", "q": f"{game_name} shorts", "type": "video",
        "videoDuration": "short", "publishedAfter": since, "order": "viewCount", "maxResults": min(50, limit)})
    s.raise_for_status()
    ids = [i["id"]["videoId"] for i in s.json().get("items", [])]
    if not ids:
        return []
    v = httpx.get(f"{YT}/videos", timeout=30, params={
        "key": need("YOUTUBE_API_KEY"), "part": "snippet,statistics,contentDetails", "id": ",".join(ids)})
    v.raise_for_status()
    out, now = [], datetime.now(timezone.utc)
    for it in v.json().get("items", []):
        pub = datetime.fromisoformat(it["snippet"]["publishedAt"].replace("Z", "+00:00"))
        views = int(it["statistics"].get("viewCount", 0))
        thumbs = it["snippet"].get("thumbnails", {})
        out.append({
            "source": "youtube", "url": f"https://www.youtube.com/shorts/{it['id']}",
            "title": it["snippet"]["title"], "description": it["snippet"].get("description", "")[:2000],
            "duration_s": iso_duration(it["contentDetails"]["duration"]),
            "metrics": {"views": views, "views_per_hour": views / max(1.0, (now - pub).total_seconds() / 3600),
                        "likes": int(it["statistics"].get("likeCount", 0))},
            "thumb": (thumbs.get("maxres") or thumbs.get("high") or thumbs.get("default") or {}).get("url"),
        })
    return out


def twitch_clips(game: dict, limit: int = 50) -> list[dict]:
    out = []
    for gid in game.get("twitch_game_ids", [])[:1]:
        for c in twitch.top_clips_by_game(gid, limit=limit):
            out.append({"source": "twitch", "url": c["url"], "title": c["title"], "description": "",
                        "duration_s": c["duration"], "thumb": c.get("thumbnail_url"),
                        "metrics": {"views": c["view_count"], "views_per_hour": c["view_count"] / 168}})
    return out
