import { and, asc, eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { ownedVod } from "@/lib/access";
import { signedUrl } from "@/lib/r2";
import { apiUser } from "@/lib/session";

export async function GET(_: Request, ctx: RouteContext<"/api/vods/[id]/clips">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const vod = await ownedVod(user.id, (await ctx.params).id);
  if (!vod) return Response.json({ error: "Not found" }, { status: 404 });
  const rows = await db.select().from(schema.clips)
    .where(and(eq(schema.clips.vodId, vod.id), eq(schema.clips.deleted, false))).orderBy(asc(schema.clips.rank));
  return Response.json(await Promise.all(rows.map(async (c) => ({ ...c, thumbUrl: await signedUrl(c.r2ThumbKey) }))));
}
