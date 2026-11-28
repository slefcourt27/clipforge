import { eq } from "drizzle-orm";
import { isAdminEmail } from "@/auth";
import { db, schema } from "@/db";
import { apiUser } from "@/lib/session";

/** Publish (or unpublish) a weekly trend report. */
export async function POST(req: Request, ctx: RouteContext<"/api/admin/trends/[id]">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  if (!user.isAdmin && !isAdminEmail(user.email)) return Response.json({ error: "Forbidden" }, { status: 403 });
  const { status } = await req.json().catch(() => ({}));
  await db.update(schema.trendReports).set({ status: status === "draft" ? "draft" : "published" })
    .where(eq(schema.trendReports.id, (await ctx.params).id));
  return Response.json({ ok: true });
}
