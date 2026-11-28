import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { ownedVod } from "@/lib/access";
import { enqueue } from "@/lib/jobs";
import { objectSize } from "@/lib/r2";
import { apiUser } from "@/lib/session";

/** Step 2: the browser finished uploading; check the file landed, then start processing. */
export async function POST(_: Request, ctx: RouteContext<"/api/uploads/[id]/complete">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const vod = await ownedVod(user.id, (await ctx.params).id);
  if (!vod || vod.platform !== "upload") return Response.json({ error: "Not found" }, { status: 404 });
  if (vod.stage !== "uploading") return Response.json({ id: vod.id }); // already started: idempotent

  const meta = vod.meta as { upload_key: string; upload_size: number };
  const size = await objectSize(meta.upload_key);
  if (size !== meta.upload_size) return Response.json({ error: "The upload didn't finish. Try again." }, { status: 409 });

  await db.update(schema.vods).set({ stage: "queued" }).where(eq(schema.vods.id, vod.id));
  await enqueue("ingest", { vod_id: vod.id }, vod.id);
  return Response.json({ id: vod.id });
}
