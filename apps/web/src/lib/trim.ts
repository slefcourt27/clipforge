import type { EDL, Word } from "@clipforge/shared";

export const MIN_CLIP_S = 5;
export const MAX_SOURCE_S = 120; // matches edlSchema and workers/render/edl.py

/** Move a clip's source window to absolute VOD seconds [s, e], clamped to [lo, hi].
 *  Every clip-local time (cuts, zooms, voice FX, caption words) is shifted so it stays on the same moment,
 *  things that fall outside the new window are dropped, and transcript words from `context` (absolute times)
 *  fill in the newly uncovered range so captions cover the extension. */
export function trimEdl(edl: EDL, s: number, e: number, context: Word[], lo = 0, hi = Infinity): EDL {
  s = Math.max(lo, Math.min(s, e - MIN_CLIP_S));
  e = Math.min(hi, Math.max(s + MIN_CLIP_S, Math.min(e, s + MAX_SOURCE_S)));
  s = Math.max(lo, Math.min(s, e - MIN_CLIP_S));
  s = Math.round(s * 1000) / 1000;
  e = Math.round(e * 1000) / 1000;
  const old = edl.source, d = s - old.start, nd = e - s;
  if (s === old.start && e === old.end) return edl;
  const r = (x: number) => Math.round(x * 1000) / 1000; // keep stored times free of float drift
  const shift = <T extends { from: number; to: number }>(x: T): T => ({ ...x, from: r(Math.max(0, x.from - d)), to: r(Math.min(nd, x.to - d)) });
  const kept = edl.captions.words.map((w) => ({ ...w, s: r(w.s - d), e: r(Math.min(nd, w.e - d)) })).filter((w) => w.s >= 0 && w.s < nd);
  const extra = context.filter((w) => w.s >= s && w.s < e && (w.s < old.start || w.s >= old.end))
    .map((w) => ({ w: w.w, s: r(w.s - s), e: r(Math.min(nd, w.e - s)) }));
  return {
    ...edl,
    source: { ...old, start: s, end: e },
    captions: { ...edl.captions, words: [...kept, ...extra].sort((a, b) => a.s - b.s) },
    cuts: edl.cuts.map(shift).filter((r) => r.to > r.from),
    voice_fx: edl.voice_fx.map(shift).filter((r) => r.to > r.from),
    zooms: edl.zooms.map((z) => ({ ...z, at: r(z.at - d) })).filter((z) => z.at >= 0 && z.at < nd),
  };
}
