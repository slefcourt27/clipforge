import { eq } from "drizzle-orm";
import { z } from "zod";
import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
import { apiUser } from "@/lib/session";

const body = z.object({ type: z.enum(["kept", "deleted", "fx_added"]), data: z.record(z.string(), z.unknown()).optional() });

/** Keep / delete buttons on result cards, plus editor events for the learning loop (spec 5.4). */
export async function POST(req: Request, ctx: RouteContext<"/api/clips/[id]/events">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const owned = await ownedClip(user.id, (await ctx.params).id);
  if (!owned) return Response.json({ error: "Not found" }, { status: 404 });
  const p = body.safeParse(await req.json().catch(() => null));
  if (!p.success) return Response.json({ error: "Bad event" }, { status: 400 });
  if (p.data.type === "deleted") await db.update(schema.clips).set({ deleted: true }).where(eq(schema.clips.id, owned.clip.id));
  if (p.data.type === "kept") await db.update(schema.clips).set({ saved: true }).where(eq(schema.clips.id, owned.clip.id));
  await db.insert(schema.clipEvents).values({ clipId: owned.clip.id, userId: user.id, type: p.data.type, data: p.data.data });
  return Response.json({ ok: true });
}
