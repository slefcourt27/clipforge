"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { UPLOAD_ACCEPT, UPLOAD_TYPES } from "@/lib/uploads";

/** Video length from the file's metadata, read locally before uploading (the worker re-checks it). */
function readDuration(file: File): Promise<number> {
  return new Promise((resolve, reject) => {
    const v = document.createElement("video");
    v.preload = "metadata";
    v.onloadedmetadata = () => { URL.revokeObjectURL(v.src); resolve(v.duration); };
    v.onerror = () => reject(new Error("We couldn't read that video. Try exporting it as MP4."));
    v.src = URL.createObjectURL(file);
  });
}

/** PUTs one part, reporting bytes sent; resolves with the part's ETag. */
function putPart(url: string, blob: Blob, onBytes: (n: number) => void) {
  return new Promise<string>((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.upload.onprogress = (e) => onBytes(e.loaded);
    x.onload = () => {
      const etag = x.getResponseHeader("etag");
      if (x.status < 300 && etag) resolve(etag);
      else reject(new Error(x.status < 300 ? "Upload blocked: the storage bucket must expose the ETag header (see README)." : `Upload failed (${x.status}).`));
    };
    x.onerror = () => reject(new Error("Upload failed. Check your connection and try again."));
    x.send(blob);
  });
}

/** Multipart upload: 4 parts in flight, each retried up to 3 times. No file size cap. */
async function putMultipart(file: File, partSize: number, urls: string[], onProgress: (pct: number) => void) {
  const sent = new Array<number>(urls.length).fill(0);
  const report = () => onProgress(Math.min(99, Math.floor((sent.reduce((a, b) => a + b, 0) / file.size) * 100)));
  const etags: { partNumber: number; etag: string }[] = [];
  let next = 0;
  async function worker() {
    while (next < urls.length) {
      const i = next++;
      const blob = file.slice(i * partSize, Math.min(file.size, (i + 1) * partSize));
      for (let attempt = 1; ; attempt++) {
        try {
          const etag = await putPart(urls[i], blob, (n) => { sent[i] = n; report(); });
          etags.push({ partNumber: i + 1, etag });
          break;
        } catch (e) {
          sent[i] = 0;
          if (attempt >= 3) throw e;
          await new Promise((r) => setTimeout(r, 2000 * attempt));
        }
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(4, urls.length) }, worker));
  return etags;
}

export function UploadVideo({ games }: { games: { slug: string; name: string }[] }) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [game, setGame] = useState("");
  const [pct, setPct] = useState<number | null>(null);
  const [err, setErr] = useState<{ error: string; upgrade?: boolean } | null>(null);

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setErr(null);
    try {
      if (!UPLOAD_TYPES[file.type]) throw new Error("Upload an MP4, MOV, MKV or WebM video.");
      const durationS = await readDuration(file);
      setPct(0);
      const r = await fetch("/api/uploads", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ filename: file.name, contentType: file.type, size: file.size, durationS, game: game || undefined }),
      });
      const d = await r.json();
      if (!r.ok) { setPct(null); setErr(d); return; }
      const parts = await putMultipart(file, d.partSize, d.partUrls, setPct);
      const c = await fetch(`/api/uploads/${d.id}/complete`, {
        method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ parts }),
      });
      if (!c.ok) throw new Error((await c.json()).error ?? "Upload didn't finish.");
      router.push(`/vods/${d.id}`);
    } catch (e) {
      setPct(null);
      setErr({ error: (e as Error).message });
    }
  }

  return (
    <form onSubmit={upload} className="card space-y-3">
      <label htmlFor="file" className="label">Or upload a video file</label>
      <div className="flex flex-wrap gap-2">
        <input id="file" type="file" accept={UPLOAD_ACCEPT} className="input flex-1 file:mr-3 file:rounded file:border-0 file:bg-line file:px-2 file:text-text"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)} disabled={pct !== null} />
        <select aria-label="Game" className="input w-auto" value={game} onChange={(e) => setGame(e.target.value)} disabled={pct !== null}>
          <option value="">Game: other / not sure</option>
          {games.map((g) => <option key={g.slug} value={g.slug}>{g.name}</option>)}
        </select>
        <button className="btn-primary shrink-0" disabled={!file || pct !== null}>{pct === null ? "Upload & find clips" : `Uploading… ${pct}%`}</button>
      </div>
      {pct !== null && <progress className="h-2 w-full accent-[var(--accent)]" value={pct} max={100} aria-label="Upload progress" />}
      <p className="text-xs text-muted">MP4, MOV, MKV or WebM, any size. Keep this tab open until the upload finishes.</p>
      {err && (
        <p role="alert" className="text-sm text-red-400">
          {err.error} {err.upgrade && <Link href="/pricing" className="underline">Upgrade or add hours</Link>}
        </p>
      )}
    </form>
  );
}
