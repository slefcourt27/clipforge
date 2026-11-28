"""Twitch: Helix (official) for metadata/clips, GQL (unofficial, swappable) for chat and chapters."""
import time
from datetime import datetime, timedelta, timezone
from typing import Iterator, Protocol

import httpx

from workers.env import need

HELIX = "https://api.twitch.tv/helix"
GQL = "https://gql.twitch.tv/gql"
# Public web client id used by twitch.tv itself and by TwitchDownloader for GQL reads.
GQL_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"
COMMENTS_HASH = "b70a3591ff0f4e0313d126c6a1502d79a1c02baebb288227c582044aa76adf6a"

_app_token: tuple[str, float] | None = None


def app_token() -> str:
    global _app_token
    if _app_token and _app_token[1] > time.time() + 60:
        return _app_token[0]
    r = httpx.post("https://id.twitch.tv/oauth2/token", data={
        "client_id": need("TWITCH_CLIENT_ID"), "client_secret": need("TWITCH_CLIENT_SECRET"),
        "grant_type": "client_credentials"}, timeout=20)
    r.raise_for_status()
    d = r.json()
    _app_token = (d["access_token"], time.time() + d["expires_in"])
    return _app_token[0]


def helix(path: str, **params) -> dict:
    r = httpx.get(f"{HELIX}/{path}", params=params, timeout=30, headers={
        "Client-Id": need("TWITCH_CLIENT_ID"), "Authorization": f"Bearer {app_token()}"})
    r.raise_for_status()
    return r.json()


def parse_duration(s: str) -> int:
    """Helix '3h2m10s' -> seconds."""
    total, num = 0, ""
    for ch in s:
        if ch.isdigit():
            num += ch
        else:
            total += int(num or 0) * {"h": 3600, "m": 60, "s": 1}[ch]
            num = ""
    return total


def video(video_id: str) -> dict:
    data = helix("videos", id=video_id)["data"]
    if not data:
        raise LookupError("VOD not found or not public")
    v = data[0]
    return {"title": v["title"], "duration_s": parse_duration(v["duration"]), "user_id": v["user_id"],
            "user_login": v["user_login"], "created_at": v["created_at"]}


def native_clips(broadcaster_id: str, started_at: str, duration_s: int, video_id: str) -> list[dict]:
    """Viewer-made clips in the VOD's time range, with their offset inside the VOD."""
    start = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    end = start + timedelta(seconds=duration_s)
    out, cursor = [], None
    while True:
        params = dict(broadcaster_id=broadcaster_id, started_at=start.isoformat(), ended_at=end.isoformat(), first=100)
        if cursor:
            params["after"] = cursor
        page = helix("clips", **params)
        for c in page["data"]:
            if c.get("video_id") == video_id and c.get("vod_offset") is not None:
                out.append({"start": c["vod_offset"], "end": c["vod_offset"] + c["duration"],
                            "views": c["view_count"], "title": c["title"], "url": c["url"]})
        cursor = page.get("pagination", {}).get("cursor")
        if not cursor or len(out) > 2000:
            return out


def top_clips_by_game(game_id: str, days: int = 7, limit: int = 50) -> list[dict]:
    started = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = helix("clips", game_id=game_id, started_at=started, first=min(100, limit))["data"]
    return sorted(data, key=lambda c: -c["view_count"])[:limit]


def channel_category(broadcaster_id: str) -> dict:
    d = helix("channels", broadcaster_id=broadcaster_id)["data"]
    return {"game_id": d[0]["game_id"], "game_name": d[0]["game_name"]} if d else {}


class ChatSource(Protocol):
    def comments(self, video_id: str) -> Iterator[dict]: ...


class GqlChat:
    """VideoCommentsByOffsetOrCursor (unofficial). Swap this class if Twitch changes it."""

    def comments(self, video_id: str) -> Iterator[dict]:
        cursor, first = None, True
        with httpx.Client(headers={"Client-Id": GQL_CLIENT_ID}, timeout=30) as c:
            while first or cursor:
                variables = {"videoID": video_id, **({"cursor": cursor} if cursor else {"contentOffsetSeconds": 0})}
                body = [{"operationName": "VideoCommentsByOffsetOrCursor", "variables": variables,
                         "extensions": {"persistedQuery": {"version": 1, "sha256Hash": COMMENTS_HASH}}}]
                for attempt in range(5):
                    r = c.post(GQL, json=body)
                    if r.status_code == 200:
                        break
                    time.sleep(2 ** attempt)
                r.raise_for_status()
                comments = ((r.json()[0].get("data") or {}).get("video") or {}).get("comments")
                if not comments:
                    return
                for edge in comments["edges"]:
                    n = edge["node"]
                    msg = n.get("message") or {}
                    frags, badges = msg.get("fragments") or [], msg.get("userBadges") or []
                    yield {
                        "t_offset_sec": n["contentOffsetSeconds"],
                        "user_id": (n.get("commenter") or {}).get("id"),
                        "text": "".join(f.get("text", "") for f in frags),
                        "emotes": [f["text"] for f in frags if f.get("emote")],
                        "badges": [b.get("setID") for b in badges],
                        "is_sub": any(b.get("setID") in ("subscriber", "founder") for b in badges),
                    }
                first = False
                cursor = comments["edges"][-1]["cursor"] if comments["pageInfo"]["hasNextPage"] else None


def chapters(video_id: str) -> list[dict]:
    """Game changes within the VOD via GQL 'video moments'. Empty list if unavailable."""
    query = """query($id: ID!) { video(id: $id) { moments(momentRequestType: VIDEO_CHAPTER_MARKERS) {
      edges { node { positionMilliseconds durationMilliseconds details { ... on GameChangeMomentDetails {
      game { id displayName } } } } } } } }"""
    try:
        r = httpx.post(GQL, json={"query": query, "variables": {"id": video_id}},
                       headers={"Client-Id": GQL_CLIENT_ID}, timeout=30)
        edges = r.json()["data"]["video"]["moments"]["edges"]
    except Exception:
        return []
    out = []
    for e in edges:
        n = e["node"]
        game = (n.get("details") or {}).get("game") or {}
        start = n["positionMilliseconds"] / 1000
        out.append({"start": start, "end": start + n["durationMilliseconds"] / 1000,
                    "twitch_game_id": game.get("id"), "game_name": game.get("displayName")})
    return out
