import { gunzipSync } from "node:zlib";
import type { Word } from "@clipforge/shared";
import { objectBytes } from "@/lib/r2";

/** Seconds of VOD the editor shows (and lets users extend into) on each side of the detected clip. */
export const CONTEXT_S = 60;

/** Pure part of contextWords, for tests: absolute-time words with a start inside [a, b). */
export function wordsInRange(all: unknown, a: number, b: number): Word[] {
  if (!Array.isArray(all)) return [];
  return all
    .filter((w): w is Word => !!w && typeof w.w === "string" && Number.isFinite(w.s) && Number.isFinite(w.e))
    .filter((w) => w.s >= a && w.s < b)
    .map((w) => ({ w: w.w, s: w.s, e: w.e }));
}

/** Transcript words for [a, b) from the VOD's full transcript in R2 (written by the analyze job).
 *  Older clips only stored 15 s of context words, so the editor reads the full file to extend further. */
export async function contextWords(vodId: string, a: number, b: number): Promise<Word[] | null> {
  const gz = await objectBytes(`vods/${vodId}/words.json.gz`);
  if (!gz) return null;
  try {
    return wordsInRange(JSON.parse(gunzipSync(gz).toString("utf8")), a, b);
  } catch {
    return null;
  }
}
