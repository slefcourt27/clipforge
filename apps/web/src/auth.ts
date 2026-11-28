import NextAuth from "next-auth";
import type { OAuthConfig } from "next-auth/providers";
import Twitch from "next-auth/providers/twitch";
import { and, eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { encrypt } from "@/lib/crypto";

type KickProfile = { data: { user_id: number; name: string; email?: string; profile_picture?: string }[] };

// Kick OAuth 2.1 (PKCE). https://docs.kick.com — verify scopes/endpoints when the Kick app is registered.
const Kick: OAuthConfig<KickProfile> = {
  id: "kick",
  name: "Kick",
  type: "oauth",
  authorization: { url: "https://id.kick.com/oauth/authorize", params: { scope: "user:read" } },
  token: "https://id.kick.com/oauth/token",
  userinfo: "https://api.kick.com/public/v1/users",
  checks: ["pkce", "state"],
  client: { token_endpoint_auth_method: "client_secret_post" },
  clientId: process.env.KICK_CLIENT_ID,
  clientSecret: process.env.KICK_CLIENT_SECRET,
  profile(p) {
    const u = p.data[0];
    return { id: String(u.user_id), name: u.name, email: u.email ?? null, image: u.profile_picture ?? null };
  },
};

// Only offer providers whose app keys are configured.
export const twitchEnabled = !!process.env.TWITCH_CLIENT_ID;
export const kickEnabled = !!process.env.KICK_CLIENT_ID;

const admins = () => (process.env.ADMIN_EMAILS ?? "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);

/** Find or create the user + channel for this OAuth login. Linking a 2nd platform while signed in attaches it. */
async function upsertChannel(platform: "twitch" | "kick", platformUserId: string, handle: string,
  email: string | null, name: string | null, image: string | null, tokens: unknown, currentUserId?: string) {
  const existing = await db.query.channels.findFirst({
    where: and(eq(schema.channels.platform, platform), eq(schema.channels.platformUserId, platformUserId)),
  });
  const tokensEnc = tokens ? encrypt(JSON.stringify(tokens)) : null;
  if (existing) {
    await db.update(schema.channels).set({ handle, oauthTokensEnc: tokensEnc }).where(eq(schema.channels.id, existing.id));
    return existing.userId;
  }
  let userId = currentUserId;
  if (!userId) {
    const [u] = await db.insert(schema.users).values({ email, name, image }).returning({ id: schema.users.id });
    userId = u.id;
  }
  await db.insert(schema.channels).values({ userId, platform, platformUserId, handle, oauthTokensEnc: tokensEnc });
  return userId;
}

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [...(twitchEnabled ? [Twitch] : []), ...(kickEnabled ? [Kick] : [])],
  session: { strategy: "jwt" },
  pages: { signIn: "/signin" },
  callbacks: {
    async jwt({ token, account, profile, user }) {
      if (account && (account.provider === "twitch" || account.provider === "kick")) {
        const p = (profile ?? {}) as Record<string, unknown>;
        const handle = String(p.preferred_username ?? p.login ?? user?.name ?? account.providerAccountId).toLowerCase();
        token.uid = await upsertChannel(
          account.provider, account.providerAccountId, handle, user?.email ?? null, user?.name ?? null,
          user?.image ?? null,
          { access_token: account.access_token, refresh_token: account.refresh_token, expires_at: account.expires_at },
          token.uid as string | undefined,
        );
      }
      return token;
    },
    async session({ session, token }) {
      if (token.uid) session.user.id = token.uid as string;
      return session;
    },
  },
});

export const isAdminEmail = (email?: string | null) => !!email && admins().includes(email.toLowerCase());
