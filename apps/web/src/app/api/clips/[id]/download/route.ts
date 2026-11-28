import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
import { signedUrl } from "@/lib/r2";
import { apiUser } from "@/lib/session";

export async function GET(_: Request, ctx: RouteContext<"/api/clips/[id]/download">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const owned = await ownedClip(user.id, (await ctx.params).id);
  if (!owned?.clip.r2Mp4Key) return Response.json({ error: "Render the clip first." }, { status: 404 });
  const name = `${(owned.clip.title || "clip").replace(/[^\w-]+/g, "_").slice(0, 60)}.mp4`;
  const url = await signedUrl(owned.clip.r2Mp4Key, name);
  if (!url) return Response.json({ error: "Storage is not configured." }, { status: 503 });
  await db.insert(schema.clipEvents).values({ clipId: owned.clip.id, userId: user.id, type: "downloaded" });
  return Response.redirect(url, 302);
}
