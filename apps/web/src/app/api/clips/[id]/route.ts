import { eq } from "drizzle-orm";
import { z } from "zod";
import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
import { edlSchema } from "@/lib/edl";
import { apiUser } from "@/lib/session";

const patchSchema = z.object({
  edl: edlSchema.optional(),
  hook_text: z.string().max(80).optional(),
  title: z.string().max(200).optional(),
  post_caption: z.string().max(2200).optional(),
  hashtags: z.array(z.string().max(60)).max(30).optional(),
  saved: z.boolean().optional(),
  remember_cam_box: z.boolean().optional(),
});

export async function PATCH(req: Request, ctx: RouteContext<"/api/clips/[id]">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const owned = await ownedClip(user.id, (await ctx.params).id);
  if (!owned) return Response.json({ error: "Not found" }, { status: 404 });
  const parsed = patchSchema.safeParse(await req.json().catch(() => null));
  if (!parsed.success) return Response.json({ error: "Invalid edit", issues: parsed.error.issues }, { status: 400 });
  const p = parsed.data;
  if (p.edl && p.edl.source.vod_id !== owned.vod.id) return Response.json({ error: "Invalid edit" }, { status: 400 });

  await db.update(schema.clips).set({
    ...(p.edl && { edl: p.edl, hookText: p.edl.hook?.text ?? "" }),
    ...(p.hook_text !== undefined && { hookText: p.hook_text }),
    ...(p.title !== undefined && { title: p.title }),
    ...(p.post_caption !== undefined && { postCaption: p.post_caption }),
    ...(p.hashtags && { hashtags: p.hashtags }),
    ...(p.saved !== undefined && { saved: p.saved }),
  }).where(eq(schema.clips.id, owned.clip.id));

  // Remember the user's cam-box correction for this channel (spec 6.1).
  if (p.remember_cam_box && p.edl?.layout.cam_box) {
    await db.update(schema.channels).set({ camBoxDefault: p.edl.layout.cam_box })
      .where(eq(schema.channels.id, owned.vod.channelId));
  }
  // Learning-loop log (spec 5.4).
  const old = owned.clip.edl as { source: { start: number; end: number }; captions: { style_id: string } };
  if (p.edl && (p.edl.source.start !== old.source.start || p.edl.source.end !== old.source.end)) {
    await db.insert(schema.clipEvents).values({ clipId: owned.clip.id, userId: user.id, type: "trimmed",
      data: { from: old.source, to: p.edl.source } });
  }
  if (p.edl && p.edl.captions.style_id !== old.captions.style_id) {
    await db.insert(schema.clipEvents).values({ clipId: owned.clip.id, userId: user.id, type: "style_changed",
      data: { style_id: p.edl.captions.style_id } });
  }
  return Response.json({ ok: true });
}
