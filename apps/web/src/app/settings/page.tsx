import { eq } from "drizzle-orm";
import { signOut } from "@/auth";
import { BillingButton } from "@/components/BillingButton";
import { DeleteAccount } from "@/components/DeleteAccount";
import { db, schema } from "@/db";
import { hoursLeft } from "@/lib/access";
import { PLANS } from "@/lib/plans";
import { requireUser } from "@/lib/session";

export default async function Settings() {
  const user = await requireUser();
  const channels = await db.select().from(schema.channels).where(eq(schema.channels.userId, user.id));
  const left = await hoursLeft(user);
  async function doSignOut() {
    "use server";
    await signOut({ redirectTo: "/" });
  }
  return (
    <div className="max-w-2xl space-y-6">
      <h1 className="text-2xl font-bold">Account</h1>
      <section className="card space-y-2">
        <h2 className="font-bold">Channels</h2>
        {channels.map((c) => <p key={c.id} className="text-sm">{c.platform === "twitch" ? "Twitch" : "Kick"}: <b>{c.handle}</b></p>)}
      </section>
      <section className="card space-y-3">
        <h2 className="font-bold">Plan</h2>
        <p className="text-sm">{PLANS[user.plan].name} · {Math.max(0, left).toFixed(1)} stream hours left this month</p>
        {user.stripeCustomerId && <BillingButton endpoint="/api/stripe/portal">Manage billing or cancel</BillingButton>}
      </section>
      <form action={doSignOut}><button className="btn">Sign out</button></form>
      <section className="card border-red-500/30"><DeleteAccount signOut={doSignOut} /></section>
    </div>
  );
}
