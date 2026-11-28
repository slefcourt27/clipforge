// Direct video uploads (in addition to Kick/Twitch VOD links).
export const MAX_UPLOAD_BYTES = 4 * 1024 ** 3; // 4 GB, under R2's 5 GB single-PUT limit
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
  if ((r.size as number) > MAX_UPLOAD_BYTES) return { error: "Videos can be up to 4 GB." };
  if (!(typeof r.durationS === "number" && r.durationS > 0 && r.durationS < 24 * 3600)) return { error: "We couldn't read the video's length." };
  if (typeof r.filename !== "string" || !r.filename.trim()) return { error: "Missing file name." };
  return { ext };
}
