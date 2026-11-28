import { asc, eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { quotaError } from "@/lib/access";
import { signedPutUrl } from "@/lib/r2";
import { apiUser } from "@/lib/session";
import { checkUpload } from "@/lib/uploads";

/** Step 1: create the VOD row and return a one-time R2 upload URL. The browser PUTs the file directly. */
export async function POST(req: Request) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const body = await req.json().catch(() => ({}));
  const checked = checkUpload(body);
  if ("error" in checked) return Response.json(checked, { status: 400 });

  const channel = await db.query.channels.findFirst({ where: eq(schema.channels.userId, user.id), orderBy: asc(schema.channels.createdAt) });
  if (!channel) return Response.json({ error: "Sign in with Kick first." }, { status: 403 });

  // durationS comes from the browser; the worker re-reads the real length and bills that.
  const blocked = await quotaError(user, body.durationS);
  if (blocked) return blocked;

  const game = typeof body.game === "string" && /^[a-z0-9-]{1,40}$/.test(body.game) ? body.game : null;
  const title = String(body.filename).replace(/\.[^.]+$/, "").slice(0, 200);
  const id = crypto.randomUUID();
  const key = `vods/${id}/original.${checked.ext}`;
  await db.insert(schema.vods).values({
    id, channelId: channel.id, platform: "upload", platformVideoId: id, sourceUrl: `r2://${key}`,
    title, durationS: Math.round(body.durationS), stage: "uploading",
    meta: { upload_key: key, upload_size: body.size, game_slug: game, declared_duration_s: body.durationS },
  });
  return Response.json({ id, putUrl: await signedPutUrl(key, body.contentType, body.size) });
}
