import { and, eq, sql } from "drizzle-orm";
import { db, schema } from "@/db";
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
