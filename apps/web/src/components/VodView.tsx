"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { STAGES } from "@/lib/stages";

type Status = { status: string; stage: string; error: string | null; title: string | null; stageIndex: number };
type Clip = {
  id: string; rank: number; score: number | null; title: string; hookText: string; reason: string; thumbUrl: string | null;
  status: string; edl: { source: { start: number; end: number } }; hashtags: string[] | null;
};

export function VodView({ id, initialTitle }: { id: string; initialTitle: string }) {
  const [st, setSt] = useState<Status | null>(null);
  const [clips, setClips] = useState<Clip[] | null>(null);

  const poll = useCallback(async () => {
    const r = await fetch(`/api/vods/${id}`);
    if (!r.ok) return;
    const s: Status = await r.json();
    setSt(s);
    if (s.status === "ready") setClips(await (await fetch(`/api/vods/${id}/clips`)).json());
  }, [id]);

  useEffect(() => {
    const first = setTimeout(poll, 0);
    const t = setInterval(() => { if (st?.status !== "ready" && st?.status !== "failed") poll(); }, 3000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [poll, st?.status]);

  async function retry() {
    await fetch(`/api/vods/${id}/retry`, { method: "POST" });
    poll();
  }

  async function event(clipId: string, type: "kept" | "deleted") {
    await fetch(`/api/clips/${clipId}/events`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ type }) });
    if (type === "deleted") setClips((c) => c?.filter((x) => x.id !== clipId) ?? null);
  }

  return (
    <div className="space-y-6">
      <h1 className="truncate text-2xl font-bold">{st?.title || initialTitle}</h1>

      {st?.status === "failed" ? (
        <div className="card space-y-3 border-red-500/40">
          <p role="alert">{st.error ?? "Processing failed."}</p>
          <button className="btn" onClick={retry}>Retry</button>
        </div>
      ) : st && st.status !== "ready" ? (
        <ol className="card space-y-2" aria-live="polite">
          {STAGES.map((s, i) => {
            const idx = st?.stageIndex ?? -1;
            const state = i < idx ? "done" : i === idx ? "now" : "todo";
            return (
              <li key={s.id} className={`flex items-center gap-3 ${state === "todo" ? "text-muted" : ""}`}>
                <span className={`h-2.5 w-2.5 rounded-full ${state === "done" ? "bg-accent" : state === "now" ? "animate-pulse bg-accent" : "bg-line"}`} />
                {s.label}{state === "now" && "…"}
              </li>
            );
          })}
          <li className="pt-2 text-xs text-muted">You can leave this page; we&apos;ll keep working.</li>
        </ol>
      ) : null}

      {clips && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {clips.map((c) => (
            <div key={c.id} className="card flex flex-col gap-2 p-3">
              <Link href={`/clips/${c.id}`} className="relative block aspect-[9/16] overflow-hidden rounded-lg bg-black">
                {/* Signed R2 URLs expire in 15 min, so next/image caching would not help here. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {c.thumbUrl && <img src={c.thumbUrl} alt="" className="h-full w-full object-cover" />}
                <span className="absolute left-2 top-2 rounded bg-black/70 px-2 py-0.5 text-xs">#{c.rank} · {Math.round(c.score ?? 0)}</span>
                <span className="absolute bottom-2 right-2 rounded bg-black/70 px-2 py-0.5 text-xs">
                  {Math.round(c.edl.source.end - c.edl.source.start)}s
                </span>
              </Link>
              <p className="font-semibold leading-snug">{c.hookText || c.title || `Moment ${c.rank}`}</p>
              <p className="text-xs text-muted"><span className="font-semibold text-text">Why: </span>{c.reason}</p>
              <div className="mt-auto flex gap-2">
                <Link href={`/clips/${c.id}`} className="btn-primary flex-1">Edit</Link>
                <button className="btn" onClick={() => event(c.id, "kept")} aria-label="Keep clip">Keep</button>
                <button className="btn" onClick={() => event(c.id, "deleted")} aria-label="Delete clip">✕</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
