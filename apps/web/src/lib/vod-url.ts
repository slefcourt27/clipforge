// Mirrors workers/ingest/urls.py.
const TWITCH = /^(?:https?:\/\/)?(?:www\.|m\.)?twitch\.tv\/videos\/(\d+)(?:[/?#].*)?$/i;
const KICK = /^(?:https?:\/\/)?(?:www\.)?kick\.com\/([\w-]+)\/videos\/([0-9a-f-]{36})(?:[/?#].*)?$/i;

export type ParsedVod = { platform: "twitch" | "kick"; videoId: string; channel: string | null; url: string };

export function parseVodUrl(raw: string): ParsedVod | null {
  const s = raw.trim();
  let m = TWITCH.exec(s);
  if (m) return { platform: "twitch", videoId: m[1], channel: null, url: `https://www.twitch.tv/videos/${m[1]}` };
  m = KICK.exec(s);
  if (m) {
    const channel = m[1].toLowerCase(), id = m[2].toLowerCase();
    return { platform: "kick", videoId: id, channel, url: `https://kick.com/${channel}/videos/${id}` };
  }
  return null;
}
