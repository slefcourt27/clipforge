"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { MAX_UPLOAD_BYTES, UPLOAD_ACCEPT, UPLOAD_TYPES } from "@/lib/uploads";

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

function put(url: string, file: File, onProgress: (pct: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.setRequestHeader("content-type", file.type);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    x.onload = () => (x.status < 300 ? resolve() : reject(new Error(`Upload failed (${x.status}).`)));
    x.onerror = () => reject(new Error("Upload failed. Check your connection and try again."));
    x.send(file);
  });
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
      if (file.size > MAX_UPLOAD_BYTES) throw new Error("Videos can be up to 4 GB.");
      const durationS = await readDuration(file);
      setPct(0);
      const r = await fetch("/api/uploads", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ filename: file.name, contentType: file.type, size: file.size, durationS, game: game || undefined }),
      });
      const d = await r.json();
      if (!r.ok) { setPct(null); setErr(d); return; }
      await put(d.putUrl, file, setPct);
      const c = await fetch(`/api/uploads/${d.id}/complete`, { method: "POST" });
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
      <p className="text-xs text-muted">MP4, MOV, MKV or WebM up to 4 GB. Keep this tab open until the upload finishes.</p>
      {err && (
        <p role="alert" className="text-sm text-red-400">
          {err.error} {err.upgrade && <Link href="/pricing" className="underline">Upgrade or add hours</Link>}
        </p>
      )}
    </form>
  );
}
