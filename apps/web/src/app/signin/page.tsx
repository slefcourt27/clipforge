import { redirect } from "next/navigation";
import { kickEnabled, signIn, twitchEnabled } from "@/auth";
import { currentUser } from "@/lib/session";

export default async function SignIn() {
  // currentUser, not auth(): a session for a deleted user must not bounce back to /dashboard forever.
  if (await currentUser()) redirect("/dashboard");
  const provider = (id: "twitch" | "kick") => async () => {
    "use server";
    await signIn(id, { redirectTo: "/dashboard" });
  };
  return (
    <div className="mx-auto max-w-sm space-y-6 py-16 text-center">
      <h1 className="text-2xl font-bold">Sign in with your {twitchEnabled ? "streaming" : "Kick"} account</h1>
      <p className="text-sm text-muted">Signing in proves the channel is yours, so we only ever clip your own VODs.</p>
      {twitchEnabled && <form action={provider("twitch")}><button className="btn w-full border-[#9146ff] bg-[#9146ff] text-white">Continue with Twitch</button></form>}
      {kickEnabled && <form action={provider("kick")}><button className="btn w-full border-[#53fc18] bg-[#53fc18] text-black">Continue with Kick</button></form>}
    </div>
  );
}
