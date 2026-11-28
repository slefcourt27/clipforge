import { enqueue } from "@/lib/jobs";
import { apiUser } from "@/lib/session";

/** Account deletion (spec 15): the worker purges R2 objects, then deletes the user (rows cascade). */
export async function POST() {
  const { user, error } = await apiUser();
  if (!user) return error;
  await enqueue("purge_user", { user_id: user.id });
  return Response.json({ ok: true });
}
