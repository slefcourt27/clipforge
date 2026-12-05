"use client";
import { BUBBLE_DEFAULT, BUBBLE_SIZE, bubblePx, captionCss, captionLines, LAYOUTS, outputDuration, VOICE_PRESETS } from "@clipforge/shared";
import type { BubblePlacement, Box, CaptionStyle, EDL, LayoutType, Word } from "@clipforge/shared";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { trimEdl } from "@/lib/trim";

type Style = CaptionStyle & { trend: boolean };
type Timeline = { raw: number[]; chat: number[]; audio: number[]; t0: number; words?: Word[] };
/** The VOD around the clip (absolute seconds) the trim timeline shows, the detected bounds, and its transcript words. */
type Context = { start: number; end: number; vodEnd: number | null; detected: { start: number; end: number }; words: Word[] };
type Props = {
  clipId: string;
  initial: { edl: EDL; title: string; postCaption: string; hashtags: string[]; status: string; reason: string };
  proxyUrl: string | null;
  timeline: Timeline | null;
  context: Context;
  peak: number | null;
  styles: Style[];
  game: { name: string; defaultLayout: string } | null;
  trend: { styleId: string | null; voiceFx: string | null; hook: { value: string; examples?: { title: string }[] } | null } | null;
};

const PW = 270, PH = 480;          // preview canvas (1080x1920 / 4)
const K = PW / 1080;
const DEFAULT_CAM: Box = [0.7, 0.0, 0.3, 0.3];

// ---------------------------------------------------------------- drawing (mirrors workers/render/layout.py)

function cover(ctx: CanvasRenderingContext2D, v: HTMLVideoElement, [sx, sy, sw, sh]: number[], dx: number, dy: number, dw: number, dh: number) {
  const ta = dw / dh;
  if (sw / sh > ta) { const w2 = sh * ta; sx += (sw - w2) / 2; sw = w2; } else { const h2 = sw / ta; sy += (sh - h2) / 2; sh = h2; }
  ctx.drawImage(v, sx, sy, sw, sh, dx, dy, dw, dh);
}

function drawLayout(ctx: CanvasRenderingContext2D, v: HTMLVideoElement, edl: EDL, t: number) {
  const vw = v.videoWidth, vh = v.videoHeight;
  if (!vw) return;
  const px = (b: Box) => [b[0] * vw, b[1] * vh, b[2] * vw, b[3] * vh];
  const cam = px(edl.layout.cam_box ?? DEFAULT_CAM), game = px(edl.layout.game_box ?? [0, 0, 1, 1]);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, PW, PH);
  const z = edl.zooms.reduce((m, zm) => (t >= zm.at && t <= zm.at + zm.dur + 1.2 ? Math.max(m, 1 + (zm.scale - 1) * Math.min((t - zm.at) / zm.dur, 1)) : m), 1);
  ctx.setTransform(z, 0, 0, z, (PW / 2) * (1 - z), (PH / 2) * (1 - z));

  switch (edl.layout.type) {
    case "split": {
      const camH = (PH * 730) / 1920;
      cover(ctx, v, cam, 0, 0, PW, camH);
      cover(ctx, v, game, 0, camH, PW, PH - camH);
      break;
    }
    case "bubble": {
      const [gx, gy, gw, gh] = game;
      const cropW = (PW * gh) / PH;
      const sx = gx + Math.max(0, Math.min(gw - cropW, gw * (edl.layout.focus_x ?? 0.5) - cropW / 2));
      ctx.drawImage(v, sx, gy, cropW, gh, 0, 0, PW, PH);
      const bp = bubblePx(edl.layout.bubble), d = bp.d * K, x = bp.x * K, y = bp.y * K;
      ctx.save();
      ctx.beginPath();
      ctx.arc(x + d / 2, y + d / 2, d / 2, 0, Math.PI * 2);
      ctx.clip();
      cover(ctx, v, cam, x, y, d, d);
      ctx.restore();
      break;
    }
    case "cam_only":
      cover(ctx, v, cam, 0, 0, PW, PH);
      break;
    case "blur_fill": {
      ctx.filter = "blur(8px)";
      cover(ctx, v, [0, 0, vw, vh], 0, 0, PW, PH);
      ctx.filter = "none";
      const dh = (PW * vh) / vw;
      ctx.drawImage(v, 0, (PH - dh) / 2, PW, dh);
    }
  }
}

// ---------------------------------------------------------------- overlays

function useClipTime(videoRef: React.RefObject<HTMLVideoElement | null>, start: number) {
  const [t, setT] = useState(0);
  useEffect(() => {
    let raf = 0;
    const tick = () => { if (videoRef.current) setT(videoRef.current.currentTime - start); raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [videoRef, start]);
  return t;
}

function CaptionOverlay({ videoRef, edl, style, hookStyle }: { videoRef: React.RefObject<HTMLVideoElement | null>; edl: EDL; style: CaptionStyle; hookStyle: CaptionStyle }) {
  const t = useClipTime(videoRef, edl.source.start);
  const lines = useMemo(() => captionLines(edl.captions.words, style.words_per_line, edl.cuts), [edl.captions.words, edl.cuts, style.words_per_line]);
  const line = edl.captions.enabled ? lines.find((l) => t >= l[0].s && t <= l[l.length - 1].e + 0.15) : undefined;
  const active = line ? line.reduce((a, w, i) => (w.s <= t ? i : a), 0) : -1;
  const hi = style.highlight_fill;
  const hookCss = captionCss(hookStyle, PW);

  return (
    <>
      {edl.hook?.text && t < edl.hook.until && (
        <div className="pointer-events-none absolute inset-x-0 px-[6%] text-center"
          style={{ ...hookCss, fontSize: Number(hookCss.fontSize) * 1.25, top: "20%", transform: "translateY(-50%)" }}>
          {edl.hook.text}
        </div>
      )}
      {line && (
        <div key={line[0].s} className={`pointer-events-none absolute inset-x-0 px-[6%] text-center ${style.animation === "bounce" || style.animation === "slide_up" ? "anim-bounce" : ""}`}
          style={{ ...captionCss(style, PW), top: `${edl.captions.y_pct ?? style.position.y_pct}%`, transform: "translateY(-50%)" }}>
          {line.map((w, i) => {
            const isActive = i === active;
            const css: React.CSSProperties = {};
            if (w.emph) css.color = hi;
            if (isActive && style.active_word === "highlight") css.color = hi;
            if (isActive && style.active_word === "scale") { css.display = "inline-block"; css.transform = "scale(1.15)"; }
            if (isActive && style.active_word === "box") { css.background = hi; css.borderRadius = 4; css.padding = "0 4px"; }
            if (style.animation === "karaoke" && i <= active) css.color = hi;
            if (style.animation === "typewriter" && i > active) css.visibility = "hidden";
            return (
              <span key={`${i}-${isActive}`} className={isActive && style.animation === "pop" ? "anim-pop" : undefined} style={css}>
                {w.w}{style.emoji && w.emoji ? ` ${w.emoji}` : ""}{" "}
              </span>
            );
          })}
        </div>
      )}
    </>
  );
}

const fmtTime = (abs: number) => {
  const t = Math.max(0, abs), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = (t % 60).toFixed(1).padStart(4, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
};
const fmtDelta = (d: number, earlier: string, later: string) =>
  Math.abs(d) < 0.05 ? "as detected" : `${Math.abs(d).toFixed(1)}s ${d < 0 ? earlier : later} than detected`;

/** Trim timeline over the VOD around the clip: drag the start or end handle to extend or shorten the clip,
 *  drag the clip itself to slide it, click elsewhere to seek. Signal curves (score, chat, audio) are drawn
 *  where the analysis stored them; the dashed lines are the detected bounds. */
function TrimTimeline({ videoRef, timeline, edl, context, onTrim, onSeek }: {
  videoRef: React.RefObject<HTMLVideoElement | null>; timeline: Timeline | null; edl: EDL; context: Context;
  onTrim: (s: number, e: number) => void; onSeek: (abs: number) => void;
}) {
  const t = useClipTime(videoRef, 0);
  const s = edl.source.start, e = edl.source.end;
  // The view always includes the current bounds (the ±5s buttons can go past the stored context).
  const v0 = Math.max(0, Math.min(context.start, s - 5));
  const v1 = Math.max(Math.max(context.end, e + 5), v0 + 1);
  const span = v1 - v0, W = 1000, H = 80;
  const pct = (abs: number) => `${((abs - v0) / span) * 100}%`;
  const vx = (abs: number) => ((abs - v0) / span) * W;
  const drag = useRef<{ mode: "start" | "end" | "move"; x: number; s: number; e: number } | null>(null);

  const path = (arr: number[]) => {
    if (!timeline || !arr.length) return "";
    const max = Math.max(...arr.map(Math.abs), 1e-6), min = Math.min(...arr, 0);
    return arr.map((y, i) => `${i ? "L" : "M"}${vx(timeline.t0 + i).toFixed(1)},${(H - ((y - min) / (max - min || 1)) * (H - 4)).toFixed(1)}`).join("");
  };
  const curves = useMemo(() => timeline && { audio: path(timeline.audio), chat: path(timeline.chat), raw: path(timeline.raw) },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [timeline, v0, v1]);

  const timeAt = (clientX: number, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    return v0 + ((clientX - r.left) / r.width) * span;
  };
  const begin = (mode: "start" | "end" | "move", ev: React.PointerEvent) => {
    ev.stopPropagation();
    (ev.currentTarget.closest("[data-track]") as HTMLElement).setPointerCapture(ev.pointerId);
    drag.current = { mode, x: ev.clientX, s, e };
    videoRef.current?.pause();
  };
  const onMove = (ev: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const r = ev.currentTarget.getBoundingClientRect();
    const dt = Math.round((((ev.clientX - d.x) / r.width) * span) * 10) / 10;
    if (d.mode === "start") { onTrim(d.s + dt, d.e); onSeek(d.s + dt); }
    else if (d.mode === "end") { onTrim(d.s, d.e + dt); onSeek(Math.max(d.s, d.e + dt - 0.1)); }
    else {
      const lo = Math.max(0, context.start) - d.s, hi = context.end - d.e;
      const k = Math.min(hi, Math.max(lo, dt));
      onTrim(d.s + k, d.e + k);
      onSeek(d.s + k);
    }
  };
  const keys = (which: "start" | "end") => (ev: React.KeyboardEvent) => {
    const step = ev.shiftKey ? 5 : ev.altKey ? 0.1 : 1;
    const dir = ev.key === "ArrowLeft" ? -1 : ev.key === "ArrowRight" ? 1 : 0;
    if (!dir) return;
    ev.preventDefault();
    if (which === "start") { onTrim(s + dir * step, e); onSeek(s + dir * step); }
    else { onTrim(s, e + dir * step); onSeek(Math.max(s, e + dir * step - 0.1)); }
  };
  const handle = "absolute inset-y-0 z-10 w-3 -translate-x-1/2 cursor-ew-resize rounded bg-accent outline-none focus-visible:ring-2 focus-visible:ring-white";

  return (
    <div className="space-y-1">
      <div data-track className="relative h-24 touch-none select-none overflow-hidden rounded bg-bg"
        onPointerDown={(ev) => onSeek(timeAt(ev.clientX, ev.currentTarget))}
        onPointerMove={onMove} onPointerUp={() => (drag.current = null)} onPointerCancel={() => (drag.current = null)}>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
          {edl.cuts.map((c, i) => <rect key={i} x={vx(s + c.from)} y={0} width={vx(s + c.to) - vx(s + c.from)} height={H} fill="#ff000044" />)}
          {edl.voice_fx.map((f, i) => <rect key={i} x={vx(s + f.from)} y={H - 8} width={vx(s + f.to) - vx(s + f.from)} height={8} fill="#b266ff" />)}
          {curves && <>
            <path d={curves.audio} fill="none" stroke="#6b6b7b" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
            <path d={curves.chat} fill="none" stroke="#38bdf8" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
            <path d={curves.raw} fill="none" stroke="#a3ff12" strokeWidth={2} vectorEffect="non-scaling-stroke" />
          </>}
          {[context.detected.start, context.detected.end].map((d, i) => (
            <line key={i} x1={vx(d)} x2={vx(d)} y1={0} y2={H} stroke="#ffffff88" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
        {/* Dim the VOD outside the clip. */}
        <div className="pointer-events-none absolute inset-y-0 left-0 bg-black/55" style={{ width: pct(s) }} />
        <div className="pointer-events-none absolute inset-y-0 right-0 bg-black/55" style={{ left: pct(e) }} />
        <div role="button" tabIndex={-1} aria-label="Clip: drag to slide it along the VOD"
          onPointerDown={(ev) => begin("move", ev)}
          className="absolute inset-y-0 cursor-grab border-y-2 border-accent bg-accent/10 active:cursor-grabbing"
          style={{ left: pct(s), width: `${((e - s) / span) * 100}%` }} />
        <div role="slider" tabIndex={0} aria-label="Clip start. Drag, or use left and right arrows (shift for 5s)."
          aria-valuemin={0} aria-valuemax={e} aria-valuenow={Math.round(s * 10) / 10} aria-valuetext={fmtTime(s)}
          onPointerDown={(ev) => begin("start", ev)} onKeyDown={keys("start")} className={handle} style={{ left: pct(s) }} />
        <div role="slider" tabIndex={0} aria-label="Clip end. Drag, or use left and right arrows (shift for 5s)."
          aria-valuemin={s} aria-valuemax={context.vodEnd ?? undefined} aria-valuenow={Math.round(e * 10) / 10} aria-valuetext={fmtTime(e)}
          onPointerDown={(ev) => begin("end", ev)} onKeyDown={keys("end")} className={handle} style={{ left: pct(e) }} />
        <div className="pointer-events-none absolute inset-y-0 z-20 w-0.5 bg-white" style={{ left: pct(t) }} />
      </div>
      <div className="flex justify-between text-[11px] text-muted">
        <span>{fmtTime(v0)}</span>
        <span>{fmtTime(v1)}</span>
      </div>
    </div>
  );
}

function CamBoxEditor({ videoRef, box, onChange }: { videoRef: React.RefObject<HTMLVideoElement | null>; box: Box; onChange: (b: Box) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drag = useRef<{ mode: "move" | "resize"; x: number; y: number; box: Box } | null>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const v = videoRef.current, c = canvas.current?.getContext("2d");
      if (v?.videoWidth && c) c.drawImage(v, 0, 0, 320, 180);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [videoRef]);

  const clamp = (b: Box): Box => {
    const w = Math.min(1, Math.max(0.05, b[2])), h = Math.min(1, Math.max(0.05, b[3]));
    return [Math.min(1 - w, Math.max(0, b[0])), Math.min(1 - h, Math.max(0, b[1])), w, h];
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const r = e.currentTarget.getBoundingClientRect();
    const dx = (e.clientX - d.x) / r.width, dy = (e.clientY - d.y) / r.height;
    onChange(clamp(d.mode === "move" ? [d.box[0] + dx, d.box[1] + dy, d.box[2], d.box[3]] : [d.box[0], d.box[1], d.box[2] + dx, d.box[3] + dy]));
  };
  const begin = (mode: "move" | "resize", e: React.PointerEvent) => {
    e.stopPropagation();
    (e.currentTarget.parentElement as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { mode, x: e.clientX, y: e.clientY, box };
  };
  const nudge = (e: React.KeyboardEvent) => {
    const step = 0.01, [x, y, w, h] = box;
    const map: Record<string, Box> = { ArrowLeft: [x - step, y, w, h], ArrowRight: [x + step, y, w, h], ArrowUp: [x, y - step, w, h], ArrowDown: [x, y + step, w, h] };
    if (map[e.key]) { e.preventDefault(); onChange(clamp(map[e.key])); }
  };
  return (
    <div className="relative h-[180px] w-[320px] touch-none select-none" onPointerMove={onMove} onPointerUp={() => (drag.current = null)}>
      <canvas ref={canvas} width={320} height={180} className="rounded" />
      <div tabIndex={0} role="button" aria-label="Facecam box. Drag or use arrow keys to move." onKeyDown={nudge}
        onPointerDown={(e) => begin("move", e)} className="absolute cursor-move border-2 border-accent bg-accent/10"
        style={{ left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${box[2] * 100}%`, height: `${box[3] * 100}%` }}>
        <span onPointerDown={(e) => begin("resize", e)} className="absolute -bottom-1.5 -right-1.5 h-3 w-3 cursor-nwse-resize rounded-sm bg-accent" />
      </div>
    </div>
  );
}

/** Drag handles drawn over the preview: the facecam bubble (move + resize) and the caption line (up/down).
 *  Positions are output fractions, so the render (workers/render/layout.py) places them identically. */
function LayoutHandles({ edl, captionY, onBubble, onCaptionY }: {
  edl: EDL; captionY: number; onBubble: (b: BubblePlacement) => void; onCaptionY: (y: number) => void;
}) {
  const drag = useRef<{ mode: "move" | "resize" | "caption"; x: number; y: number; b: BubblePlacement; cy: number } | null>(null);
  const bubble = edl.layout.type === "bubble" ? { ...BUBBLE_DEFAULT, ...edl.layout.bubble } : null;
  const px = bubble ? bubblePx(bubble) : null;
  const clampB = (b: BubblePlacement): BubblePlacement => {
    const size = Math.min(BUBBLE_SIZE.max, Math.max(BUBBLE_SIZE.min, b.size));
    const dH = (size * 1080) / 1920; // diameter as a fraction of height
    return { size, x: Math.min(1 - size, Math.max(0, b.x)), y: Math.min(1 - dH, Math.max(0, b.y)) };
  };
  const begin = (mode: "move" | "resize" | "caption", e: React.PointerEvent) => {
    e.stopPropagation();
    (e.currentTarget.closest("[data-handles]") as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { mode, x: e.clientX, y: e.clientY, b: bubble ?? BUBBLE_DEFAULT, cy: captionY };
  };
  const onMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = (e.clientX - d.x) / PW, dy = (e.clientY - d.y) / PH;
    if (d.mode === "caption") onCaptionY(Math.round(Math.min(95, Math.max(5, d.cy + dy * 100))));
    else if (d.mode === "move") onBubble(clampB({ ...d.b, x: d.b.x + dx, y: d.b.y + dy }));
    else onBubble(clampB({ ...d.b, size: d.b.size + Math.max(dx, (dy * 1920) / 1080) }));
  };
  const keys = (e: React.KeyboardEvent, f: (step: number, key: string) => void) => {
    if (!["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    f(e.shiftKey ? 0.05 : 0.01, e.key);
  };
  return (
    <div data-handles className="absolute inset-0 touch-none select-none" onPointerMove={onMove} onPointerUp={() => (drag.current = null)}>
      <div tabIndex={0} role="slider" aria-label="Caption position. Drag or use up and down arrows." aria-valuenow={captionY} aria-valuemin={5} aria-valuemax={95}
        onPointerDown={(e) => begin("caption", e)}
        onKeyDown={(e) => keys(e, (st, k) => { if (k === "ArrowUp") onCaptionY(Math.max(5, captionY - st * 100)); if (k === "ArrowDown") onCaptionY(Math.min(95, captionY + st * 100)); })}
        className="absolute inset-x-2 h-8 -translate-y-1/2 cursor-ns-resize rounded border-2 border-dashed border-sky-400 bg-sky-400/10"
        style={{ top: `${captionY}%` }}>
        <span className="absolute -top-4 left-0 text-[10px] text-sky-300">captions</span>
      </div>
      {bubble && px && (
        <div tabIndex={0} role="button" aria-label="Facecam bubble. Drag to move, corner to resize, or use arrow keys."
          onPointerDown={(e) => begin("move", e)}
          onKeyDown={(e) => keys(e, (st, k) => onBubble(clampB({ ...bubble,
            x: bubble.x + (k === "ArrowLeft" ? -st : k === "ArrowRight" ? st : 0),
            y: bubble.y + (k === "ArrowUp" ? -st : k === "ArrowDown" ? st : 0) })))}
          className="absolute cursor-move rounded-full border-2 border-accent bg-accent/10"
          style={{ left: px.x * K, top: px.y * K, width: px.d * K, height: px.d * K }}>
          <span onPointerDown={(e) => begin("resize", e)} aria-hidden
            className="absolute bottom-[8%] right-[8%] h-3.5 w-3.5 cursor-nwse-resize rounded-sm bg-accent" />
        </div>
      )}
    </div>
  );
}

/** Insert a word in time order; returns its index. */
function insertWord(words: Word[], w: Word): number {
  const i = words.findIndex((x) => x.s > w.s);
  const at = i === -1 ? words.length : i;
  words.splice(at, 0, w);
  return at;
}

// ---------------------------------------------------------------- editor

export function Editor({ clipId, initial, proxyUrl, timeline, context, peak, styles, game, trend }: Props) {
  const [edl, setEdl] = useState<EDL>(initial.edl);
  const [title, setTitle] = useState(initial.title);
  const [postCaption, setPostCaption] = useState(initial.postCaption);
  const [hashtags, setHashtags] = useState(initial.hashtags.join(" "));
  const [status, setStatus] = useState(initial.status);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "error">("saved");
  const [rememberCam, setRememberCam] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [fxPreset, setFxPreset] = useState(VOICE_PRESETS[0].id);
  const [fxIn, setFxIn] = useState<number | null>(null);
  const [copied, setCopied] = useState("");
  const [editLayout, setEditLayout] = useState(false);
  const [newWord, setNewWord] = useState("");
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const edlRef = useRef(edl);
  useEffect(() => { edlRef.current = edl; }, [edl]);

  const style = styles.find((s) => s.id === edl.captions.style_id) ?? styles[0];
  const hookStyle = styles.find((s) => s.id === edl.hook?.style_id) ?? style;
  const outDur = outputDuration(edl);
  const dur = edl.source.end - edl.source.start;
  const update = (f: (e: EDL) => EDL) => setEdl((e) => f(structuredClone(e)));
  const localNow = () => (videoRef.current?.currentTime ?? edl.source.start) - edl.source.start;

  // Playback loop: keep inside the window, skip cuts, apply voice FX speed, draw the layout.
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const v = videoRef.current, ctx = canvasRef.current?.getContext("2d"), e = edlRef.current;
      if (v && ctx) {
        const t = v.currentTime - e.source.start;
        if (t < -0.05 || t > e.source.end - e.source.start) { v.currentTime = e.source.start; if (t > 0) v.pause(); }
        const cut = e.cuts.find((c) => t >= c.from && t < c.to);
        if (cut) v.currentTime = e.source.start + cut.to;
        // shortcut: playbackRate changes tempo and pitch together; the render uses rubberband, so the preview is approximate.
        const fx = e.voice_fx.find((f) => t >= f.from && t < f.to);
        const tempo = fx ? VOICE_PRESETS.find((p) => p.id === fx.preset)?.tempo ?? 1 : 1;
        const pitchy = fx && fx.preset !== "echo_dramatic" && fx.preset !== "radio" && fx.preset !== "bass_boost";
        if (v.playbackRate !== tempo) v.playbackRate = tempo;
        v.preservesPitch = !pitchy;
        drawLayout(ctx, v, e, t);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);

  // Space toggles play when not typing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== "Space" || (e.target as HTMLElement).closest("input,textarea,select,button,[role=button]")) return;
      e.preventDefault();
      const v = videoRef.current;
      if (v) void (v.paused ? v.play() : v.pause());
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Autosave (debounced).
  const first = useRef(true);
  const save = useCallback(async () => {
    setSaveState("saving");
    const r = await fetch(`/api/clips/${clipId}`, {
      method: "PATCH", headers: { "content-type": "application/json" },
      body: JSON.stringify({ edl, title, post_caption: postCaption, hashtags: hashtags.split(/\s+/).filter(Boolean), remember_cam_box: rememberCam }),
    });
    setSaveState(r.ok ? "saved" : "error");
    return r.ok;
  }, [clipId, edl, title, postCaption, hashtags, rememberCam]);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    const t = setTimeout(save, 800);
    return () => clearTimeout(t);
  }, [save]);

  // Poll while rendering.
  useEffect(() => {
    if (status !== "rendering") return;
    const t = setInterval(async () => {
      const r = await fetch(`/api/clips/${clipId}/render`);
      if (r.ok) setStatus((await r.json()).status);
    }, 3000);
    return () => clearInterval(t);
  }, [status, clipId]);

  async function render() {
    if (!(await save())) return;
    const r = await fetch(`/api/clips/${clipId}/render`, { method: "POST" });
    if (r.ok) setStatus("rendering");
  }

  /** Trim to absolute VOD seconds [s, e]; shifts every clip-local time and pulls in transcript words for new range. */
  function trim(s: number, e: number) {
    update((x) => trimEdl(x, s, e, context.words, 0, context.vodEnd ?? Infinity));
  }
  const seek = (abs: number) => { if (videoRef.current) videoRef.current.currentTime = abs; };

  function addFx(outT: number) {
    if (fxIn === null) return;
    const a = Math.min(fxIn, outT), b = Math.max(fxIn, outT);
    if (b - a < 0.2) return;
    update((x) => {
      x.voice_fx = [...x.voice_fx.filter((f) => f.to <= a || f.from >= b), { preset: fxPreset, from: a, to: b }].sort((p, q) => p.from - q.from);
      return x;
    });
    setFxIn(null);
    fetch(`/api/clips/${clipId}/events`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ type: "fx_added", data: { preset: fxPreset } }) });
  }

  function applyTrend() {
    update((x) => {
      if (trend?.styleId && styles.some((s) => s.id === trend.styleId)) {
        x.captions.style_id = trend.styleId;
        if (x.hook) x.hook.style_id = trend.styleId;
      }
      if (game && game.defaultLayout !== x.layout.type && (game.defaultLayout === "cam_only" || x.layout.cam_box)) {
        x.layout = { ...x.layout, type: game.defaultLayout as LayoutType, cam_box: x.layout.cam_box ?? DEFAULT_CAM, game_box: x.layout.game_box ?? [0, 0, 1, 1] };
      }
      const pk = peak !== null ? peak - x.source.start : null;
      if (trend?.voiceFx && VOICE_PRESETS.some((p) => p.id === trend.voiceFx) && !x.voice_fx.length && pk !== null && pk > 0) {
        x.voice_fx = [{ preset: trend.voiceFx, from: Math.max(0, pk - 1), to: Math.min(dur, pk + 2) }];
      }
      return x;
    });
  }

  const copy = async (label: string, text: string) => { await navigator.clipboard.writeText(text); setCopied(label); setTimeout(() => setCopied(""), 1500); };
  const trendStyles = styles.filter((s) => s.trend);

  return (
    <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
      {/* Preview */}
      <div className="space-y-3 lg:sticky lg:top-4 lg:self-start">
        <div className="relative overflow-hidden rounded-xl bg-black" style={{ width: PW, height: PH }}>
          <canvas ref={canvasRef} width={PW} height={PH} aria-label="Clip preview" />
          {style && <CaptionOverlay videoRef={videoRef} edl={edl} style={style} hookStyle={hookStyle} />}
          {editLayout && style && (
            <LayoutHandles edl={edl} captionY={edl.captions.y_pct ?? style.position.y_pct}
              onBubble={(b) => update((x) => { x.layout.bubble = b; return x; })}
              onCaptionY={(y) => update((x) => { x.captions.y_pct = y; return x; })} />
          )}
          {!proxyUrl && <p className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-muted">Preview needs storage (R2) to be configured.</p>}
        </div>
        {proxyUrl && (
          <video ref={videoRef} src={proxyUrl} crossOrigin="anonymous" className="hidden" playsInline preload="auto"
            onLoadedMetadata={(e) => { e.currentTarget.currentTime = edl.source.start; }} />
        )}
        <div className="flex gap-2">
          <button className="btn" onClick={() => { const v = videoRef.current; if (v) void (v.paused ? v.play() : v.pause()); }}>Play / pause</button>
          <button className="btn" onClick={() => { if (videoRef.current) videoRef.current.currentTime = edl.source.start; }}>⟲ Start</button>
        </div>
        <p className={`text-xs ${outDur > 60 ? "text-red-400" : "text-muted"}`}>
          Output {outDur.toFixed(1)}s {outDur > 60 && "(max 60s: trim or remove slow effects)"} · {saveState === "saving" ? "Saving…" : saveState === "error" ? "Save failed" : "Saved"}
        </p>
        <div className="card space-y-2">
          {status === "rendered" ? (
            <a className="btn-primary w-full" href={`/api/clips/${clipId}/download`}>Download MP4</a>
          ) : (
            <button className="btn-primary w-full" onClick={render} disabled={status === "rendering" || outDur > 60}>
              {status === "rendering" ? "Rendering… (about a minute)" : status === "failed" ? "Render failed: try again" : "Render"}
            </button>
          )}
          {status === "rendered" && <button className="btn w-full" onClick={render}>Re-render with changes</button>}
        </div>
      </div>

      {/* Controls */}
      <div className="space-y-5">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-bold">{title || "Untitled clip"}</h1>
          {trend && <button className="btn ml-auto" onClick={applyTrend}>✨ Apply {game?.name} trend</button>}
        </div>
        {initial.reason && <p className="text-sm text-muted"><b className="text-text">Why we picked this:</b> {initial.reason}</p>}

        <section className="card space-y-2">
          <span className="label">
            Trim · drag the green handles to start earlier or end later
            {timeline && <> · <span className="text-accent">score</span> · <span className="text-sky-400">chat</span> · audio</>}
          </span>
          <TrimTimeline videoRef={videoRef} timeline={timeline} edl={edl} context={context} onTrim={trim} onSeek={seek} />
          <div className="grid gap-1 text-xs text-muted sm:grid-cols-2">
            <span>Start <b className="text-text">{fmtTime(edl.source.start)}</b> · {fmtDelta(edl.source.start - context.detected.start, "earlier", "later")}</span>
            <span>End <b className="text-text">{fmtTime(edl.source.end)}</b> · {fmtDelta(edl.source.end - context.detected.end, "earlier", "later")}</span>
          </div>
          <div className="flex flex-wrap gap-2 text-sm">
            <button className="btn" onClick={() => trim(edl.source.start - 5, edl.source.end)} aria-label="Start 5 seconds earlier">◀ 5s start</button>
            <button className="btn" onClick={() => trim(edl.source.start + 1, edl.source.end)} aria-label="Start 1 second later">start 1s ▶</button>
            <button className="btn" onClick={() => trim(edl.source.start, edl.source.end - 1)} aria-label="End 1 second earlier">◀ 1s end</button>
            <button className="btn" onClick={() => trim(edl.source.start, edl.source.end + 5)} aria-label="End 5 seconds later">end 5s ▶</button>
            <button className="btn" onClick={() => trim(edl.source.start + localNow(), edl.source.end)}>Start at playhead</button>
            <button className="btn" onClick={() => trim(edl.source.start, edl.source.start + localNow())}>End at playhead</button>
            {(edl.source.start !== context.detected.start || edl.source.end !== context.detected.end) && (
              <button className="btn" onClick={() => { trim(context.detected.start, context.detected.end); seek(context.detected.start); }}>Reset to detected</button>
            )}
          </div>
          {edl.cuts.length > 0 && (
            <p className="text-xs text-muted">
              {edl.cuts.length} dead-air cut{edl.cuts.length > 1 ? "s" : ""} ·{" "}
              <button className="underline" onClick={() => update((x) => ({ ...x, cuts: [] }))}>keep all pauses</button>
            </p>
          )}
        </section>

        <section className="card grid gap-4 md:grid-cols-[1fr_auto]">
          <div className="space-y-2">
            <label htmlFor="layout" className="label">Layout</label>
            <select id="layout" className="input" value={edl.layout.type}
              onChange={(e) => update((x) => ({ ...x, layout: { ...x.layout, type: e.target.value as LayoutType, cam_box: x.layout.cam_box ?? DEFAULT_CAM, game_box: x.layout.game_box ?? [0, 0, 1, 1] } }))}>
              {LAYOUTS.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={editLayout} onChange={(e) => setEditLayout(e.target.checked)} />
              {edl.layout.type === "bubble" ? "Move the bubble and captions on the preview" : "Move the captions on the preview"}
            </label>
            {edl.layout.type === "bubble" && (
              <label className="block text-sm">Bubble size
                <input type="range" min={BUBBLE_SIZE.min} max={BUBBLE_SIZE.max} step={0.01} className="w-full"
                  value={(edl.layout.bubble ?? BUBBLE_DEFAULT).size}
                  onChange={(e) => update((x) => {
                    const b = { ...BUBBLE_DEFAULT, ...x.layout.bubble }, size = Number(e.target.value);
                    const cx = b.x + b.size / 2, cy = b.y + (b.size * 1080) / 1920 / 2; // grow around the center
                    const dH = (size * 1080) / 1920;
                    x.layout.bubble = { size, x: Math.min(1 - size, Math.max(0, cx - size / 2)), y: Math.min(1 - dH, Math.max(0, cy - dH / 2)) };
                    return x;
                  })} />
              </label>
            )}
            {style && (
              <label className="block text-sm">Caption height
                <input type="range" min={5} max={95} step={1} className="w-full" value={edl.captions.y_pct ?? style.position.y_pct}
                  onChange={(e) => update((x) => { x.captions.y_pct = Number(e.target.value); return x; })} />
              </label>
            )}
            {(edl.layout.bubble || edl.captions.y_pct !== undefined) && (
              <button className="text-xs text-muted underline"
                onClick={() => update((x) => { delete x.layout.bubble; delete x.captions.y_pct; return x; })}>Reset bubble and caption position</button>
            )}
            {edl.layout.type === "bubble" && (
              <label className="block text-sm">Focus
                <input type="range" min={0} max={1} step={0.01} value={edl.layout.focus_x ?? 0.5} className="w-full"
                  onChange={(e) => update((x) => ({ ...x, layout: { ...x.layout, focus_x: Number(e.target.value) } }))} />
              </label>
            )}
            {edl.layout.type !== "blur_fill" && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={rememberCam} onChange={(e) => setRememberCam(e.target.checked)} />
                Remember this facecam position for my channel
              </label>
            )}
          </div>
          {edl.layout.type !== "blur_fill" && proxyUrl && (
            <div>
              <span className="label">Facecam box</span>
              <CamBoxEditor videoRef={videoRef} box={edl.layout.cam_box ?? DEFAULT_CAM}
                onChange={(b) => update((x) => ({ ...x, layout: { ...x.layout, cam_box: b } }))} />
            </div>
          )}
        </section>

        <section className="card space-y-3">
          <div className="flex items-center justify-between">
            <span className="label">Caption style</span>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={edl.captions.enabled} onChange={(e) => update((x) => { x.captions.enabled = e.target.checked; return x; })} />
              Captions on
            </label>
          </div>
          {trendStyles.length > 0 && <p className="text-xs text-accent">Trending in {game?.name} this week</p>}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
            {styles.map((s) => {
              const css = captionCss(s, 160);
              return (
                <button key={s.id} aria-pressed={s.id === edl.captions.style_id}
                  onClick={() => update((x) => { x.captions.style_id = s.id; if (x.hook) x.hook.style_id = s.id; return x; })}
                  className={`relative h-20 overflow-hidden rounded-lg border bg-[#2b2b38] text-center ${s.id === edl.captions.style_id ? "border-accent" : "border-line"}`}>
                  <span className="absolute inset-x-0 top-1/2 -translate-y-1/2" style={{ ...css, top: undefined }}>
                    no <span style={{ color: s.highlight_fill }}>way</span>
                  </span>
                  <span className="absolute bottom-0.5 left-1 text-[10px] text-muted">{s.trend ? "🔥 " : ""}{s.name}</span>
                </button>
              );
            })}
          </div>
        </section>

        <section className="card space-y-2">
          <label htmlFor="hook" className="label">Hook text (first {edl.hook?.until ?? 2.5}s)</label>
          <input id="hook" className="input" maxLength={80} value={edl.hook?.text ?? ""}
            onChange={(e) => update((x) => { x.hook = { text: e.target.value, style_id: x.hook?.style_id ?? x.captions.style_id, until: x.hook?.until ?? 2.5 }; return x; })} />
          {(edl.hook?.text.split(/\s+/).filter(Boolean).length ?? 0) > 7 && <p className="text-xs text-amber-400">Hooks work best at 7 words or fewer.</p>}
          {trend?.hook && <p className="text-xs text-muted">Top hook pattern this week: <b>{trend.hook.value.replaceAll("_", " ")}</b>{trend.hook.examples?.[0] && <> e.g. “{trend.hook.examples[0].title}”</>}</p>}
        </section>

        <section className="card space-y-2">
          <span className="label">Caption words · click to edit or retime, ★ to emphasize, + to add a missing word after</span>
          <div className="flex max-h-48 flex-wrap gap-1 overflow-y-auto text-sm">
            {edl.captions.words.map((w, i) => (
              <span key={i} className={`inline-flex items-center rounded border ${editing === i ? "border-accent" : "border-line"}`}>
                <button className={`px-1.5 py-0.5 ${w.emph ? "text-accent" : ""}`} onClick={() => setEditing(editing === i ? null : i)}
                  onDoubleClick={() => { if (videoRef.current) videoRef.current.currentTime = edl.source.start + w.s; }}>{w.w}</button>
                <button aria-label={`Emphasize ${w.w}`} aria-pressed={!!w.emph} className={`px-1 text-xs ${w.emph ? "text-accent" : "text-muted"}`}
                  onClick={() => update((x) => { x.captions.words[i].emph = !x.captions.words[i].emph; return x; })}>★</button>
                <button aria-label={`Add a word after ${w.w}`} className="px-1 text-xs text-muted hover:text-accent"
                  onClick={() => {
                    const next = edl.captions.words[i + 1];
                    const s0 = Math.min(dur - 0.05, w.e), e0 = Math.min(dur, next && next.s > s0 + 0.05 ? next.s : s0 + 0.3);
                    const words = [...edl.captions.words];
                    const at = insertWord(words, { w: "word", s: s0, e: Math.max(e0, s0 + 0.05) });
                    update((x) => { x.captions.words = words; return x; });
                    setEditing(at);
                  }}>+</button>
              </span>
            ))}
            {edl.captions.words.length === 0 && <span className="text-muted">No speech in this clip.</span>}
          </div>
          <form className="flex flex-wrap items-center gap-2 text-sm" onSubmit={(e) => {
            e.preventDefault();
            const text = newWord.trim();
            if (!text) return;
            const t = Math.min(dur - 0.05, Math.max(0, localNow()));
            const next = edl.captions.words.find((w) => w.s > t);
            const end = Math.min(dur, next && next.s > t + 0.05 ? Math.min(next.s, t + 0.6) : t + 0.4);
            const words = [...edl.captions.words];
            const at = insertWord(words, { w: text, s: t, e: end });
            update((x) => { x.captions.words = words; return x; });
            setEditing(at);
            setNewWord("");
          }}>
            <input className="input w-40" maxLength={40} placeholder="Missing word" aria-label="Missing word" value={newWord} onChange={(e) => setNewWord(e.target.value)} />
            <button className="btn" type="submit">Add at playhead</button>
            <span className="text-xs text-muted">Pause where the word is spoken, type it, then add.</span>
          </form>
          {editing !== null && edl.captions.words[editing] && (() => {
            const w = edl.captions.words[editing], i = editing;
            const setW = (f: (w: Word) => void) => update((x) => { f(x.captions.words[i]); return x; });
            // Retiming can move a word past its neighbours: re-sort and keep it selected.
            const retime = (s0: number, e0: number) => {
              const s1 = Math.min(dur - 0.05, Math.max(0, s0)), e1 = Math.min(dur, Math.max(s1 + 0.05, e0));
              const words = [...edl.captions.words];
              const [cur] = words.splice(i, 1);
              const at = insertWord(words, { ...cur, s: s1, e: e1 });
              update((x) => { x.captions.words = words; return x; });
              setEditing(at);
            };
            return (
              <div className="grid gap-2 rounded border border-line p-2 text-sm sm:grid-cols-[1fr_auto_auto]">
                <input key={`w-${i}`} className="input" maxLength={40} defaultValue={w.w} aria-label="Word text" autoFocus
                  onBlur={(e) => { const v = e.target.value.trim(); if (v) setW((x) => { x.w = v; }); }}
                  onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
                <label className="flex items-center gap-1">Start
                  <input key={`s-${i}-${w.s}`} type="number" step={0.05} min={0} max={dur} className="input w-20" defaultValue={w.s.toFixed(2)}
                    onBlur={(e) => { const v = Number(e.target.value); if (Number.isFinite(v) && v !== w.s) retime(v, w.e + (v - w.s)); }} />
                  <button className="btn px-2" title="Start at playhead" onClick={() => { const t = localNow(); retime(t, Math.max(w.e, t + 0.2)); }}>⏱</button>
                </label>
                <label className="flex items-center gap-1">End
                  <input key={`e-${i}-${w.e}`} type="number" step={0.05} min={0} max={dur} className="input w-20" defaultValue={w.e.toFixed(2)}
                    onBlur={(e) => { const v = Number(e.target.value); if (Number.isFinite(v) && v !== w.e) retime(w.s, v); }} />
                  <button className="btn px-2" title="End at playhead" onClick={() => retime(w.s, localNow())}>⏱</button>
                </label>
                <div className="flex gap-2 sm:col-span-3">
                  <button className="btn" onClick={() => { if (videoRef.current) { videoRef.current.currentTime = edl.source.start + Math.max(0, w.s - 0.5); void videoRef.current.play(); } }}>▶ Hear it</button>
                  <button className="btn" onClick={() => { update((x) => { x.captions.words.splice(i, 1); return x; }); setEditing(null); }}>Remove word</button>
                  <button className="btn ml-auto" onClick={() => setEditing(null)}>Done</button>
                </div>
              </div>
            );
          })()}
        </section>

        <section className="card space-y-2">
          <span className="label">Voice effects</span>
          <div className="flex flex-wrap items-center gap-2">
            <select className="input w-auto" value={fxPreset} onChange={(e) => setFxPreset(e.target.value)} aria-label="Voice effect">
              {VOICE_PRESETS.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            {fxIn === null ? (
              <button className="btn" onClick={() => setFxIn(Math.max(0, localNow()))}>Mark in at playhead</button>
            ) : (
              <>
                <span className="text-sm text-muted">from {fxIn.toFixed(1)}s</span>
                <button className="btn-primary" onClick={() => addFx(Math.min(dur, localNow()))}>Mark out &amp; add</button>
                <button className="btn" onClick={() => setFxIn(null)}>Cancel</button>
              </>
            )}
            <button className="btn" onClick={() => update((x) => { x.voice_fx = [{ preset: fxPreset, from: 0, to: dur }]; return x; })}>Whole clip</button>
          </div>
          <ul className="space-y-1 text-sm">
            {edl.voice_fx.map((f, i) => (
              <li key={i} className="flex items-center gap-2">
                <span className="rounded bg-[#b266ff33] px-2">{VOICE_PRESETS.find((p) => p.id === f.preset)?.name}</span>
                {f.from.toFixed(1)}s – {f.to.toFixed(1)}s
                <button className="text-muted underline" onClick={() => update((x) => { x.voice_fx.splice(i, 1); return x; })}>remove</button>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted">Effects apply to the full audio mix on that range. The preview is approximate; the render is exact.</p>
        </section>

        <section className="card space-y-3">
          <span className="label">Post text</span>
          <input className="input" aria-label="Title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" />
          <textarea className="input h-24" aria-label="Post caption" value={postCaption} onChange={(e) => setPostCaption(e.target.value)} placeholder="Post caption" />
          <input className="input" aria-label="Hashtags" value={hashtags} onChange={(e) => setHashtags(e.target.value)} placeholder="#hashtags" />
          <div className="flex gap-2">
            <button className="btn" onClick={() => copy("caption", `${postCaption}\n\n${hashtags}`.trim())}>{copied === "caption" ? "Copied!" : "Copy caption + hashtags"}</button>
            <button className="btn" onClick={() => copy("tags", hashtags)}>{copied === "tags" ? "Copied!" : "Copy hashtags"}</button>
          </div>
        </section>
      </div>
    </div>
  );
}
