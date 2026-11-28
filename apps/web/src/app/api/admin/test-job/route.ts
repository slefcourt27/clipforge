import { isAdminEmail } from "@/auth";
import { enqueue } from "@/lib/jobs";
import { apiUser } from "@/lib/session";

/** M0 check: a hello job round-trips UI -> worker -> DB. */
export async function POST() {
  const { user, error } = await apiUser();
  if (!user) return error;
  if (!user.isAdmin && !isAdminEmail(user.email)) return Response.json({ error: "Forbidden" }, { status: 403 });
  return Response.json({ id: await enqueue("hello", { from: "admin page", at: new Date().toISOString() }) });
}
