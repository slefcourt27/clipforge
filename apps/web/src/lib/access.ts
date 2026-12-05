import { and, eq, gt, sql } from "drizzle-orm";
import { db, schema } from "@/db";
import { creditStatus } from "@/lib/credit";
import { PLANS, type PlanId } from "@/lib/plans";

const { vods, channels, clips } = schema;

/** A VOD the user owns, or null. Every per-VOD route goes through this (per-user isolation, spec 15). */
export async function ownedVod(userId: string, vodId: string) {
  if (!/^[0-9a-f-]{36}$/i.test(vodId)) return null;
  const [row] = await db.select({ vod: vods }).from(vods).innerJoin(channels, eq(channels.id, vods.channelId))
    .where(and(eq(vods.id, vodId), eq(channels.userId, userId)));
  return row?.vod ?? null;
}

export async function ownedClip(userId: string, clipId: string) {
  if (!/^[0-9a-f-]{36}$/i.test(clipId)) return null;
  const [row] = await db.select({ clip: clips, vod: vods }).from(clips)
    .innerJoin(vods, eq(vods.id, clips.vodId)).innerJoin(channels, eq(channels.id, vods.channelId))
    .where(and(eq(clips.id, clipId), eq(channels.userId, userId)));
  return row ?? null;
}

/** Hours left this month: plan allowance + bought top-ups - processed. */
export async function hoursLeft(user: { id: string; plan: PlanId; extraHours: string }) {
  const [u] = await db.select({ used: schema.usage.hoursProcessed }).from(schema.usage)
    .where(and(eq(schema.usage.userId, user.id), eq(schema.usage.period, sql`to_char(now(), 'YYYY-MM')`)));
  return PLANS[user.plan].hours + Number(user.extraHours) - Number(u?.used ?? 0);
}

const MAX_PER_HOUR = 5;

/** Shared guardrails for new VODs and uploads: hourly rate limit (spec 15) and plan hour cap (spec 12).
 *  Returns an error Response, or null when the user may proceed. */
export async function quotaError(user: { id: string; plan: PlanId; extraHours: string }, durationS: number) {
  const [{ n }] = await db.select({ n: sql<number>`count(*)::int` }).from(vods)
    .innerJoin(channels, eq(channels.id, vods.channelId))
    .where(and(eq(channels.userId, user.id), gt(vods.createdAt, sql`now() - interval '1 hour'`)));
  if (n >= MAX_PER_HOUR) return Response.json({ error: "Too many videos this hour. Try again later." }, { status: 429 });
  // Out of Anthropic credit: don't take (and bill hours for) videos we can't analyze.
  if ((await creditStatus()).exhausted) {
    return Response.json({ error: "Clip finding is paused for a moment. Try again a little later." }, { status: 503 });
  }
  const left = await hoursLeft(user);
  const hours = durationS / 3600;
  if (left <= 0 || hours > left) {
    return Response.json({ error: `This video is ${hours.toFixed(1)} h and you have ${Math.max(0, left).toFixed(1)} h left this month.`, upgrade: true }, { status: 402 });
  }
  return null;
}
