// Shared types and presets. The Python renderer reads the same JSON files (workers/render/*).
import captionStylesJson from "./presets/caption_styles.json";
import voicePresetsJson from "./presets/voice_presets.json";

export type Box = [number, number, number, number]; // fractions of the source frame [x, y, w, h]

export type CaptionStyle = {
  id: string;
  name: string;
  font_family: string;
  font_weight: number;
  font_size_pct: number; // % of output width
  uppercase: boolean;
  fill: string;
  highlight_fill: string;
  stroke: { color: string; width_px: number };
  shadow: { color: string; x: number; y: number; blur: number };
  position: { anchor: "center"; y_pct: number };
  words_per_line: number;
  animation: "none" | "pop" | "bounce" | "karaoke" | "typewriter" | "slide_up" | "shake_on_emphasis";
  active_word: "highlight" | "box" | "scale" | "none";
  emoji: boolean;
};

export type VoicePreset = { id: string; name: string; tempo: number; audio: string };

export type Word = { w: string; s: number; e: number; emph?: boolean; emoji?: string };
export type LayoutType = "split" | "bubble" | "cam_only" | "blur_fill";
/** Facecam bubble on the 1080x1920 output, as fractions: x, y = top-left (of width, of height), size = diameter (of width). */
export type BubblePlacement = { x: number; y: number; size: number };
export const BUBBLE_DEFAULT: BubblePlacement = { x: 40 / 1080, y: 160 / 1920, size: 400 / 1080 };
export const BUBBLE_SIZE = { min: 0.1, max: 0.8 };

/** Bubble in output pixels, kept inside the frame (mirrors workers/render/layout.py bubble_px). */
export function bubblePx(b: BubblePlacement | undefined): { x: number; y: number; d: number } {
  const p = { ...BUBBLE_DEFAULT, ...b };
  const d = Math.min(Math.max(2, Math.round((1080 * p.size) / 2) * 2), 1080);
  return { d, x: Math.min(Math.max(0, Math.round(1080 * p.x)), 1080 - d), y: Math.min(Math.max(0, Math.round(1920 * p.y)), 1920 - d) };
}

// All times are clip-local source seconds (from source.start), before cuts and tempo changes.
export type EDL = {
  source: { vod_id: string; start: number; end: number };
  layout: { type: LayoutType; cam_box?: Box; game_box?: Box; focus_x?: number; bubble?: BubblePlacement };
  cuts: { from: number; to: number }[];
  zooms: { at: number; scale: number; dur: number }[];
  hook: { text: string; style_id: string; until: number } | null;
  // y_pct: caption line height as % of the frame; when unset the caption style's own position is used.
  captions: { style_id: string; enabled: boolean; words: Word[]; y_pct?: number };
  voice_fx: { preset: string; from: number; to: number }[];
  audio: { target_lufs: number };
};

export const BASE_CAPTION_STYLES = captionStylesJson as CaptionStyle[];
export const VOICE_PRESETS = voicePresetsJson as VoicePreset[];
export const LAYOUTS: { id: LayoutType; name: string }[] = [
  { id: "split", name: "Split (cam top)" },
  { id: "bubble", name: "Gameplay + cam bubble" },
  { id: "cam_only", name: "Cam only" },
  { id: "blur_fill", name: "Blur fill" },
];

/** Output length in seconds after cuts and tempo effects (mirrors workers/render/timeline.py). */
export function outputDuration(edl: EDL): number {
  const dur = edl.source.end - edl.source.start;
  const pts = new Set<number>([0, dur]);
  for (const c of edl.cuts) { pts.add(c.from); pts.add(c.to); }
  for (const f of edl.voice_fx) { pts.add(f.from); pts.add(f.to); }
  const sorted = [...pts].filter((p) => p >= 0 && p <= dur).sort((a, b) => a - b);
  let total = 0;
  for (let i = 0; i + 1 < sorted.length; i++) {
    const a = sorted[i], b = sorted[i + 1], mid = (a + b) / 2;
    if (edl.cuts.some((c) => c.from <= mid && mid < c.to)) continue;
    const fx = edl.voice_fx.find((f) => f.from <= mid && mid < f.to);
    const tempo = fx ? VOICE_PRESETS.find((p) => p.id === fx.preset)?.tempo ?? 1 : 1;
    total += (b - a) / tempo;
  }
  return total;
}

/** CSS for the caption line in a preview `widthPx` wide (mirrors captions_ass.py). */
export function captionCss(style: CaptionStyle, widthPx: number): Record<string, string | number> {
  const k = widthPx / 1080;
  const sh = style.shadow;
  return {
    fontFamily: `"${style.font_family}", sans-serif`,
    fontWeight: style.font_weight,
    fontSize: (widthPx * style.font_size_pct) / 100,
    textTransform: style.uppercase ? "uppercase" : "none",
    color: style.fill,
    WebkitTextStroke: `${style.stroke.width_px * k * 2}px ${style.stroke.color}`,
    paintOrder: "stroke fill",
    textShadow: `${sh.x * k}px ${sh.y * k}px ${sh.blur * k}px ${sh.color}`,
    top: `${style.position.y_pct}%`,
    lineHeight: 1.1,
  };
}

/** Group words into display lines, never across a cut (mirrors chunk_lines). */
export function captionLines(words: Word[], perLine: number, cuts: EDL["cuts"]): Word[][] {
  const segOf = (t: number) => cuts.filter((c) => c.to <= t).length;
  const lines: Word[][] = [];
  let cur: Word[] = [];
  let curSeg = -1;
  for (const w of words) {
    if (cuts.some((c) => c.from <= w.s && w.s < c.to)) continue;
    const seg = segOf(w.s);
    if (cur.length && (cur.length >= perLine || seg !== curSeg)) { lines.push(cur); cur = []; }
    cur.push(w);
    curSeg = seg;
  }
  if (cur.length) lines.push(cur);
  return lines;
}
