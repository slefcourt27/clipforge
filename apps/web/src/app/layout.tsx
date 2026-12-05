import type { Metadata } from "next";
import Link from "next/link";
import { auth, isAdminEmail } from "@/auth";
import { CreditAlert } from "@/components/CreditAlert";
import "./globals.css";

export const metadata: Metadata = {
  title: "ClipForge: stream VODs to viral clips",
  description: "Paste your Twitch or Kick VOD and get post-ready vertical clips picked from chat, gameplay and audio.",
};

// Caption fonts (open-licensed, same set the renderer bundles) for the editor preview.
const FONTS =
  "https://fonts.googleapis.com/css2?family=Anton&family=Bangers&family=Bebas+Neue&family=Luckiest+Guy&family=Montserrat:wght@700;800;900&family=Permanent+Marker&family=Poppins:wght@700;800;900&display=swap";

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const session = await auth();
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link rel="stylesheet" href={FONTS} />
      </head>
      <body className="min-h-screen">
        {isAdminEmail(session?.user?.email) && <CreditAlert />}
        <header className="border-b border-line">
          <nav className="mx-auto flex max-w-6xl items-center gap-5 px-4 py-3 text-sm">
            <Link href="/" className="text-base font-black tracking-tight">Clip<span className="text-accent">Forge</span></Link>
            {session && <Link href="/dashboard" className="text-muted hover:text-text">My VODs</Link>}
            <Link href="/pricing" className="text-muted hover:text-text">Pricing</Link>
            <span className="ml-auto" />
            {session ? <Link href="/settings" className="text-muted hover:text-text">{session.user?.name ?? "Account"}</Link>
              : <Link href="/signin" className="btn-primary">Sign in</Link>}
          </nav>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
        <footer className="mx-auto max-w-6xl px-4 py-8 text-xs text-muted">
          <Link href="/privacy">Privacy</Link> · <Link href="/terms">Terms</Link> · Music is never added to clips; add trending sounds in TikTok or Reels when you post.
        </footer>
      </body>
    </html>
  );
}
