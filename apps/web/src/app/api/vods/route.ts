import { and, desc, eq, gt, sql } from "drizzle-orm";
import { isAdminEmail } from "@/auth";
import { db, schema } from "@/db";
import { hoursLeft } from "@/lib/access";
import { enqueue } from "@/lib/jobs";
import { kickVideo, twitchVideo } from "@/lib/platforms";
import { apiUser } from "@/lib/session";
import { parseVodUrl } from "@/lib/vod-url";

const MAX_PER_HOUR = 5;

export async function POST(req: Request) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const body = await req.json().catch(() => ({}));
  const parsed = parseVodUrl(String(body.url ?? ""));
  if (!parsed) {
    return Response.json({ error: "Paste a Twitch VOD (twitch.tv/videos/…) or Kick VOD (kick.com/<channel>/videos/…) link." }, { status: 400 });
  }

  const channel = await db.query.channels.findFirst({
    where: and(eq(schema.channels.userId, user.id), eq(schema.channels.platform, parsed.platform)),
  });
  if (!channel) {
    return Response.json({ error: `Sign in with ${parsed.platform === "twitch" ? "Twitch" : "Kick"} to process this VOD.` }, { status: 403 });
  }

  // Rate limit (spec 15): a few submissions per hour per user.
  const [{ n }] = await db.select({ n: sql<number>`count(*)::int` }).from(schema.vods)
    .innerJoin(schema.channels, eq(schema.channels.id, schema.vods.channelId))
    .where(and(eq(schema.channels.userId, user.id), gt(schema.vods.createdAt, sql`now() - interval '1 hour'`)));
  if (n >= MAX_PER_HOUR) return Response.json({ error: "Too many VODs this hour. Try again later." }, { status: 429 });

  const meta = parsed.platform === "twitch" ? await twitchVideo(parsed.videoId) : await kickVideo(parsed.videoId);
  if (parsed.platform === "twitch" && !meta) {
    return Response.json({ error: "We couldn't find that VOD. Check it's public and still on Twitch." }, { status: 404 });
  }
  // Kick's endpoint can be blocked from servers; then the channel name in the link must match, and ingest re-checks the owner id.
  const owns = meta ? meta.ownerId === channel.platformUserId : parsed.channel === channel.handle;
  // Local development only: admins can test on any public VOD. Never active in production builds.
  const adminTest = process.env.NODE_ENV !== "production" && process.env.ALLOW_ANY_VOD_FOR_ADMINS === "1" &&
    (user.isAdmin || isAdminEmail(user.email));
  if (!owns && !adminTest) {
    return Response.json({ error: "That VOD isn't from your channel. You can only clip your own streams." }, { status: 403 });
  }

  const left = await hoursLeft(user);
  const hours = (meta?.durationS ?? 0) / 3600;
  if (left <= 0 || hours > left) {
    return Response.json({ error: `This VOD is ${hours.toFixed(1)} h and you have ${Math.max(0, left).toFixed(1)} h left this month.`, upgrade: true }, { status: 402 });
  }

  const [vod] = await db.insert(schema.vods).values({
    channelId: channel.id, platform: parsed.platform, platformVideoId: parsed.videoId, sourceUrl: parsed.url,
    title: meta?.title, durationS: meta?.durationS, meta: !owns ? { admin_test: true } : undefined,
  }).returning({ id: schema.vods.id });
  await enqueue("ingest", { vod_id: vod.id }, vod.id);
  return Response.json({ id: vod.id });
}

export async function GET() {
  const { user, error } = await apiUser();
  if (!user) return error;
  const rows = await db.select({ vod: schema.vods }).from(schema.vods)
    .innerJoin(schema.channels, eq(schema.channels.id, schema.vods.channelId))
    .where(eq(schema.channels.userId, user.id)).orderBy(desc(schema.vods.createdAt)).limit(50);
  return Response.json(rows.map((r) => r.vod));
}
