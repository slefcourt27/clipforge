"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

export function SubmitVod() {
  const router = useRouter();
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ error: string; upgrade?: boolean } | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    const r = await fetch("/api/vods", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ url }) });
    const d = await r.json().catch(() => ({ error: "Something went wrong." }));
    setBusy(false);
    if (r.ok) router.push(`/vods/${d.id}`);
    else setErr(d);
  }

  return (
    <form onSubmit={submit} className="card space-y-3">
      <label htmlFor="vod" className="label">Paste a VOD link</label>
      <div className="flex gap-2">
        <input id="vod" className="input" placeholder="https://www.twitch.tv/videos/… or https://kick.com/you/videos/…"
          value={url} onChange={(e) => setUrl(e.target.value)} required />
        <button className="btn-primary shrink-0" disabled={busy}>{busy ? "Checking…" : "Find clips"}</button>
      </div>
      {err && (
        <p role="alert" className="text-sm text-red-400">
          {err.error} {err.upgrade && <Link href="/pricing" className="underline">Upgrade or add hours</Link>}
        </p>
      )}
    </form>
  );
}
