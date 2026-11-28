import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { apiUser } from "@/lib/session";
import { billingLive, stripe } from "@/lib/stripe";

/** body: {plan: "creator"|"pro"} for a subscription, or {topup_hours: n} for extra hours. */
export async function POST(req: Request) {
  const { user, error } = await apiUser();
  if (!user) return error;
  if (!billingLive()) return Response.json({ error: "Paid plans are coming soon." }, { status: 503 });
  const body = await req.json().catch(() => ({}));
  const origin = new URL(req.url).origin;

  let customer = user.stripeCustomerId;
  if (!customer) {
    customer = (await stripe().customers.create({ email: user.email ?? undefined, metadata: { user_id: user.id } })).id;
    await db.update(schema.users).set({ stripeCustomerId: customer }).where(eq(schema.users.id, user.id));
  }

  const hours = Number(body.topup_hours);
  const session = Number.isInteger(hours) && hours > 0 && hours <= 100
    ? await stripe().checkout.sessions.create({
        mode: "payment", customer,
        line_items: [{ price: process.env.STRIPE_PRICE_TOPUP_HOUR!, quantity: hours }],
        metadata: { user_id: user.id, topup_hours: String(hours) },
        success_url: `${origin}/settings?billing=ok`, cancel_url: `${origin}/pricing`,
      })
    : await stripe().checkout.sessions.create({
        mode: "subscription", customer,
        line_items: [{ price: body.plan === "pro" ? process.env.STRIPE_PRICE_PRO! : process.env.STRIPE_PRICE_CREATOR!, quantity: 1 }],
        metadata: { user_id: user.id },
        success_url: `${origin}/dashboard?billing=ok`, cancel_url: `${origin}/pricing`,
      });
  return Response.json({ url: session.url });
}
