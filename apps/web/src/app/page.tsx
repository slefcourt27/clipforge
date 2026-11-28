import Link from "next/link";

export default function Home() {
  return (
    <div className="space-y-16 py-10">
      <section className="max-w-3xl space-y-6">
        <h1 className="text-5xl font-black leading-tight">Finds the moments your chat went crazy.</h1>
        <p className="text-lg text-muted">
          Paste your Kick VOD. ClipForge watches chat, gameplay and your reactions together, then hands you
          vertical clips with trending captions, hooks and hashtags, ready for TikTok, Reels and Shorts.
        </p>
        <div className="flex gap-3">
          <Link href="/signin" className="btn-primary">Start free: 8 hours a month</Link>
          <Link href="/pricing" className="btn">Pricing</Link>
        </div>
      </section>
      <section className="grid gap-4 md:grid-cols-3">
        {[
          ["Not just loud moments", "A clip only qualifies when at least two of chat, audio, speech and gameplay fire together."],
          ["Ready to post", "Vertical layout, animated captions, a hook, voice effects, a caption and hashtags for every clip."],
          ["No setup", "Sign in with Twitch or Kick, paste a link, review, download. Nothing to install."],
        ].map(([t, d]) => (
          <div key={t} className="card"><h3 className="mb-2 font-bold">{t}</h3><p className="text-sm text-muted">{d}</p></div>
        ))}
      </section>
    </div>
  );
}
