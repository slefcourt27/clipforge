"""Parse VOD links. Mirrored in apps/web/src/lib/vod-url.ts (the web side validates first)."""
import re

TWITCH = re.compile(r"^(?:https?://)?(?:www\.|m\.)?twitch\.tv/videos/(\d+)(?:[/?#].*)?$", re.I)
KICK = re.compile(r"^(?:https?://)?(?:www\.)?kick\.com/([\w-]+)/videos/([0-9a-f-]{36})(?:[/?#].*)?$", re.I)


def parse(url: str) -> tuple[str, str, str | None] | None:
    """-> (platform, video_id, kick_channel) or None."""
    url = url.strip()
    if m := TWITCH.match(url):
        return "twitch", m.group(1), None
    if m := KICK.match(url):
        return "kick", m.group(2).lower(), m.group(1).lower()
    return None
