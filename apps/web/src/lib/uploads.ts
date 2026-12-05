// Direct video uploads (in addition to Kick/Twitch VOD links).
// No size cap: files go to R2 as a multipart upload, so the 5 GB single-PUT limit doesn't apply.
const MiB = 1024 ** 2;
const MIN_PART = 64 * MiB;
const MAX_PARTS = 1000; // keeps the list of signed part URLs small; R2 allows 10,000

/** Part size for a multipart upload: every part this size except the last (R2 requires equal parts). */
export function partSize(size: number) {
  return Math.max(MIN_PART, Math.ceil(size / MAX_PARTS / MiB) * MiB);
}
export const UPLOAD_TYPES: Record<string, string> = {
  "video/mp4": "mp4", "video/quicktime": "mov", "video/x-matroska": "mkv", "video/webm": "webm",
};
export const UPLOAD_ACCEPT = ".mp4,.mov,.mkv,.webm,video/mp4,video/quicktime,video/x-matroska,video/webm";

export type UploadRequest = { filename: string; contentType: string; size: number; durationS: number; game?: string };

/** Validates an upload request; returns an error message or the file extension to store it under. */
export function checkUpload(r: Partial<UploadRequest>): { error: string } | { ext: string } {
  const ext = UPLOAD_TYPES[String(r.contentType)];
  if (!ext) return { error: "Upload an MP4, MOV, MKV or WebM video." };
  if (!Number.isInteger(r.size) || (r.size as number) <= 0) return { error: "That file looks empty." };
  if (!(typeof r.durationS === "number" && r.durationS > 0 && r.durationS < 24 * 3600)) return { error: "We couldn't read the video's length." };
  if (typeof r.filename !== "string" || !r.filename.trim()) return { error: "Missing file name." };
  return { ext };
}
