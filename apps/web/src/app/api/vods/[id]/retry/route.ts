import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { ownedVod } from "@/lib/access";
import { enqueue } from "@/lib/jobs";
import { apiUser } from "@/lib/session";

/** "Retry" button on a failed VOD: restart from ingest if nothing was stored yet, else from analysis. */
export async function POST(_: Request, ctx: RouteContext<"/api/vods/[id]/retry">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const vod = await ownedVod(user.id, (await ctx.params).id);
  if (!vod) return Response.json({ error: "Not found" }, { status: 404 });
  if (vod.status !== "failed") return Response.json({ error: "Only failed VODs can be retried." }, { status: 409 });
  const type = vod.r2ProxyKey ? "analyze" : "ingest";
  await db.update(schema.vods).set({ status: "queued", stage: "queued", error: null }).where(eq(schema.vods.id, vod.id));
  await enqueue(type, { vod_id: vod.id }, vod.id);
  return Response.json({ ok: true });
}
