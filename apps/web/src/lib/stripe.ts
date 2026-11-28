import Stripe from "stripe";

let s: Stripe | null = null;

/** Real checkout only with a live key in production; test keys work in local dev. A test key in
 *  production would let anyone "buy" Pro with Stripe's 4242 test card. */
export const billingLive = () => {
  const k = process.env.STRIPE_SECRET_KEY ?? "";
  return k.startsWith("sk_live_") || (!!k && process.env.NODE_ENV !== "production");
};
export const stripe = () => (s ??= new Stripe(process.env.STRIPE_SECRET_KEY!));

export const PRICE_TO_PLAN = () => ({
  [process.env.STRIPE_PRICE_CREATOR ?? "-"]: "creator",
  [process.env.STRIPE_PRICE_PRO ?? "-"]: "pro",
}) as Record<string, "creator" | "pro">;
