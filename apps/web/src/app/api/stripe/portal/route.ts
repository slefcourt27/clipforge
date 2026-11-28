import { apiUser } from "@/lib/session";
import { stripe } from "@/lib/stripe";

/** Stripe customer portal: change plan, update card, plain cancel button. */
export async function POST(req: Request) {
  const { user, error } = await apiUser();
  if (!user) return error;
  if (!user.stripeCustomerId) return Response.json({ error: "No billing account yet." }, { status: 400 });
  const s = await stripe().billingPortal.sessions.create({ customer: user.stripeCustomerId, return_url: `${new URL(req.url).origin}/settings` });
  return Response.json({ url: s.url });
}
