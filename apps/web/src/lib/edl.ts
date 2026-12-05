import { z } from "zod";

// Shape check at the API boundary. The worker re-validates everything (ranges, presets, styles) before rendering.
const num = z.number().finite();
const box = z.tuple([num, num, num, num]);
const range = z.object({ from: num.min(0), to: num.min(0) });

export const edlSchema = z.object({
  source: z.object({ vod_id: z.string(), start: num.min(0), end: num.min(0) }).refine((s) => s.end > s.start && s.end - s.start <= 120),
  layout: z.object({ type: z.enum(["split", "bubble", "cam_only", "blur_fill"]), cam_box: box.optional(), game_box: box.optional(), focus_x: num.optional(),
    bubble: z.object({ x: num.min(0).max(1), y: num.min(0).max(1), size: num.min(0.1).max(0.8) }).optional() }),
  cuts: z.array(range).max(200),
  zooms: z.array(z.object({ at: num, scale: num.min(1).max(1.6), dur: num })).max(50),
  hook: z.object({ text: z.string().max(80), style_id: z.string().max(80), until: num.min(0).max(10) }).nullable(),
  captions: z.object({
    style_id: z.string().max(80), enabled: z.boolean(), y_pct: num.min(5).max(95).optional(),
    words: z.array(z.object({ w: z.string().max(40), s: num, e: num, emph: z.boolean().optional(), emoji: z.string().max(8).optional() })).max(2000),
  }),
  voice_fx: z.array(range.extend({ preset: z.string().max(40) })).max(20),
  audio: z.object({ target_lufs: num.min(-30).max(-6) }),
});
