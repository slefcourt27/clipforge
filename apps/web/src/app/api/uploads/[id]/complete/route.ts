import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { ownedVod } from "@/lib/access";
import { enqueue } from "@/lib/jobs";
import { abortMultipartUpload, completeMultipartUpload, objectSize } from "@/lib/r2";
import { apiUser } from "@/lib/session";

/** Step 2: the browser finished uploading; check the file landed, then start processing. */
export async function POST(req: Request, ctx: RouteContext<"/api/uploads/[id]/complete">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const vod = await ownedVod(user.id, (await ctx.params).id);
  if (!vod || vod.platform !== "upload") return Response.json({ error: "Not found" }, { status: 404 });
  if (vod.stage !== "uploading") return Response.json({ id: vod.id }); // already started: idempotent

  const meta = vod.meta as { upload_key: string; upload_size: number; upload_id?: string };
  if (meta.upload_id) {
    const body = await req.json().catch(() => ({}));
    const parts = Array.isArray(body.parts) ? body.parts
      .filter((p: unknown): p is { partNumber: number; etag: string } =>
        !!p && Number.isInteger((p as { partNumber: unknown }).partNumber) && typeof (p as { etag: unknown }).etag === "string")
      .map((p: { partNumber: number; etag: string }) => ({ PartNumber: p.partNumber, ETag: p.etag }))
      .sort((a: { PartNumber: number }, b: { PartNumber: number }) => a.PartNumber - b.PartNumber) : [];
    try {
      await completeMultipartUpload(meta.upload_key, meta.upload_id, parts);
    } catch {
      // Already completed by an earlier call (the size check below decides), or parts are missing.
      if ((await objectSize(meta.upload_key)) !== meta.upload_size) {
        await abortMultipartUpload(meta.upload_key, meta.upload_id);
        return Response.json({ error: "The upload didn't finish. Try again." }, { status: 409 });
      }
    }
  }
  const size = await objectSize(meta.upload_key);
  if (size !== meta.upload_size) return Response.json({ error: "The upload didn't finish. Try again." }, { status: 409 });

  await db.update(schema.vods).set({ stage: "queued" }).where(eq(schema.vods.id, vod.id));
  await enqueue("ingest", { vod_id: vod.id }, vod.id);
  return Response.json({ id: vod.id });
}
