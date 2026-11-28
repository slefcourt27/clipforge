import { eq } from "drizzle-orm";
import { redirect } from "next/navigation";
import { auth, isAdminEmail } from "@/auth";
import { db, schema } from "@/db";

export async function currentUser() {
  const s = await auth();
  if (!s?.user?.id) return null;
  return (await db.query.users.findFirst({ where: eq(schema.users.id, s.user.id) })) ?? null;
}

/** For pages: redirect to sign-in. */
export async function requireUser() {
  const u = await currentUser();
  if (!u) redirect("/signin");
  return u;
}

export async function requireAdmin() {
  const u = await requireUser();
  if (!u.isAdmin && !isAdminEmail(u.email)) redirect("/dashboard");
  return u;
}

/** For API routes: a 401 response instead of a redirect. */
export async function apiUser() {
  const u = await currentUser();
  return u ? { user: u, error: null } : { user: null, error: Response.json({ error: "Sign in first." }, { status: 401 }) };
}
