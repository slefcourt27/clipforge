export default function Privacy() {
  return (
    <article className="max-w-2xl space-y-4 text-sm leading-relaxed">
      <h1 className="text-2xl font-bold">Privacy</h1>
      <p>We only process VODs from channels you sign in with. Signing in with Twitch or Kick proves the channel is yours.</p>
      <p>We store: your account and channel name, OAuth tokens (encrypted), the VOD&apos;s audio, a low-resolution copy and its chat replay
        for analysis, the clips you render, and how you use the editor (to improve which moments we pick).</p>
      <p>Retention: source audio, low-res copies and chat are deleted after 7 days. Rendered clips are deleted after 30 days unless you keep them.</p>
      <p>Processors: Cloudflare (storage), Deepgram (speech-to-text), Anthropic (AI ranking and captions), Modal (processing), Stripe (payments).</p>
      <p>Trend research stores links and statistics about public clips from other creators. We never re-host their videos.</p>
      <p>You can delete your account and everything stored for it from the Account page at any time.</p>
    </article>
  );
}
