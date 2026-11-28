import { eq, sql } from "drizzle-orm";
import type Stripe from "stripe";
import { db, schema } from "@/db";
import { PRICE_TO_PLAN, stripe } from "@/lib/stripe";

export async function POST(req: Request) {
  let event: Stripe.Event;
  try {
    event = stripe().webhooks.constructEvent(await req.text(), req.headers.get("stripe-signature") ?? "", process.env.STRIPE_WEBHOOK_SECRET!);
  } catch {
    return Response.json({ error: "bad signature" }, { status: 400 });
  }

  if (event.type === "checkout.session.completed") {
    const s = event.data.object;
    const userId = s.metadata?.user_id;
    if (userId && s.metadata?.topup_hours) {
      await db.update(schema.users).set({ extraHours: sql`${schema.users.extraHours} + ${Number(s.metadata.topup_hours)}` })
        .where(eq(schema.users.id, userId));
    }
  }
  if (event.type === "customer.subscription.created" || event.type === "customer.subscription.updated" ||
      event.type === "customer.subscription.deleted") {
    const sub = event.data.object;
    const active = sub.status === "active" || sub.status === "trialing";
    const plan = active ? PRICE_TO_PLAN()[sub.items.data[0]?.price.id] ?? "free" : "free";
    await db.update(schema.users).set({ plan, stripeSubscriptionId: active ? sub.id : null })
      .where(eq(schema.users.stripeCustomerId, String(sub.customer)));
  }
  return Response.json({ received: true });
}
