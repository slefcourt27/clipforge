import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
import { enqueue } from "@/lib/jobs";
import { apiUser } from "@/lib/session";

export async function POST(_: Request, ctx: RouteContext<"/api/clips/[id]/render">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const owned = await ownedClip(user.id, (await ctx.params).id);
  if (!owned) return Response.json({ error: "Not found" }, { status: 404 });
  if (owned.clip.status === "rendering") return Response.json({ error: "Already rendering." }, { status: 409 });
  await db.update(schema.clips).set({ status: "rendering" }).where(eq(schema.clips.id, owned.clip.id));
  await enqueue("render", { clip_id: owned.clip.id }, owned.vod.id);
  return Response.json({ ok: true });
}

export async function GET(_: Request, ctx: RouteContext<"/api/clips/[id]/render">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const owned = await ownedClip(user.id, (await ctx.params).id);
  if (!owned) return Response.json({ error: "Not found" }, { status: 404 });
  return Response.json({ status: owned.clip.status });
}
