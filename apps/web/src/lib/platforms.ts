// Ownership checks before anything is downloaded (spec 2.3). The worker re-checks at ingest.
let appToken: { token: string; exp: number } | null = null;

async function twitchToken() {
  if (appToken && appToken.exp > Date.now() + 60_000) return appToken.token;
  const r = await fetch("https://id.twitch.tv/oauth2/token", {
    method: "POST",
    body: new URLSearchParams({
      client_id: process.env.TWITCH_CLIENT_ID!, client_secret: process.env.TWITCH_CLIENT_SECRET!,
      grant_type: "client_credentials",
    }),
  });
  if (!r.ok) throw new Error("twitch token failed");
  const d = await r.json();
  appToken = { token: d.access_token, exp: Date.now() + d.expires_in * 1000 };
  return appToken.token;
}

export function parseTwitchDuration(s: string): number {
  let total = 0;
  for (const [, n, u] of s.matchAll(/(\d+)([hms])/g)) total += Number(n) * { h: 3600, m: 60, s: 1 }[u as "h" | "m" | "s"];
  return total;
}

export type VodMeta = { ownerId: string; title: string; durationS: number } | null;

export async function twitchVideo(id: string): Promise<VodMeta> {
  const r = await fetch(`https://api.twitch.tv/helix/videos?id=${encodeURIComponent(id)}`, {
    headers: { "Client-Id": process.env.TWITCH_CLIENT_ID!, Authorization: `Bearer ${await twitchToken()}` },
  });
  if (!r.ok) return null;
  const v = (await r.json()).data?.[0];
  return v ? { ownerId: v.user_id, title: v.title, durationS: parseTwitchDuration(v.duration) } : null;
}

/** Kick's VOD endpoint is unofficial and sometimes blocked; null means "couldn't check here". */
export async function kickVideo(uuid: string): Promise<VodMeta> {
  try {
    const r = await fetch(`https://kick.com/api/v1/video/${uuid}`, { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const ls = (await r.json()).livestream ?? {};
    return { ownerId: String(ls.channel?.user_id ?? ""), title: ls.session_title ?? "", durationS: Math.round((ls.duration ?? 0) / 1000) };
  } catch {
    return null;
  }
}
