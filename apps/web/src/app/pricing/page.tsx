import Link from "next/link";
import { auth } from "@/auth";
import { BillingButton } from "@/components/BillingButton";
import { PLANS } from "@/lib/plans";
import { billingLive } from "@/lib/stripe";

const FEATURES: Record<string, string[]> = {
  free: ["8 stream hours / month", "720p", "Watermark", "7-day storage"],
  creator: ["20 stream hours / month", "1080p, no watermark", "Trend styles", "Voice effects"],
  pro: ["60 stream hours / month", "Priority queue", "60 fps", "Everything in Creator"],
};

export default async function Pricing() {
  const signedIn = !!(await auth());
  const live = billingLive();
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">Priced per stream hour. Cancel any time.</h1>
      <div className="grid gap-4 md:grid-cols-3">
        {(["free", "creator", "pro"] as const).map((id) => (
          <div key={id} className="card space-y-3">
            <h2 className="text-lg font-bold">{PLANS[id].name}</h2>
            <p className="text-3xl font-black">${PLANS[id].price}<span className="text-sm font-normal text-muted">/mo</span></p>
            <ul className="space-y-1 text-sm text-muted">{FEATURES[id].map((f) => <li key={f}>✓ {f}</li>)}</ul>
            {id === "free" ? <Link href={signedIn ? "/dashboard" : "/signin"} className="btn">Start free</Link>
              : !live ? <span className="btn opacity-60">Coming soon</span>
              : signedIn ? <BillingButton endpoint="/api/stripe/checkout" body={{ plan: id }} primary>Choose {PLANS[id].name}</BillingButton>
              : <Link href="/signin" className="btn-primary">Sign in to subscribe</Link>}
          </div>
        ))}
      </div>
      {live && <p className="text-sm text-muted">Need more hours this month? {signedIn
        ? <BillingButton endpoint="/api/stripe/checkout" body={{ topup_hours: 10 }}>Add 10 hours</BillingButton>
        : "Sign in to buy a top-up."} Teams and agencies: contact us.</p>}
    </div>
  );
}
