import { captionLines, outputDuration, type EDL } from "@clipforge/shared";
import { describe, expect, it } from "vitest";
import { decrypt, encrypt } from "./crypto";
import { edlSchema } from "./edl";
import { parseTwitchDuration } from "./platforms";
import { parseVodUrl } from "./vod-url";

const edl: EDL = {
  source: { vod_id: "v", start: 100, end: 130 },
  layout: { type: "split", cam_box: [0, 0, 0.3, 0.3], game_box: [0, 0, 1, 1] },
  cuts: [{ from: 10, to: 11 }],
  zooms: [],
  hook: null,
  captions: { style_id: "bold_pop_yellow", enabled: true, words: [
    { w: "he", s: 9.5, e: 9.8 }, { w: "cut", s: 10.2, e: 10.5 }, { w: "after", s: 11.2, e: 11.5 }] },
  voice_fx: [{ preset: "slow_deep", from: 20, to: 24 }],
  audio: { target_lufs: -14 },
};

describe("shared timing (must match workers/render/timeline.py)", () => {
  it("output duration accounts for cuts and tempo", () => {
    expect(outputDuration(edl)).toBeCloseTo(30 - 1 + 4 * (1.6 - 1), 5);
  });
  it("caption lines drop cut words and never span a cut", () => {
    expect(captionLines(edl.captions.words, 3, edl.cuts).map((l) => l.map((w) => w.w))).toEqual([["he"], ["after"]]);
  });
});

describe("vod urls", () => {
  it("parses twitch and kick, rejects others", () => {
    expect(parseVodUrl("twitch.tv/videos/123?t=5")).toMatchObject({ platform: "twitch", videoId: "123" });
    expect(parseVodUrl("https://kick.com/Bob/videos/0f1e2d3c-4b5a-6978-8091-a2b3c4d5e6f7")).toMatchObject({ platform: "kick", channel: "bob" });
    expect(parseVodUrl("https://youtube.com/watch?v=1")).toBeNull();
  });
  it("twitch duration", () => expect(parseTwitchDuration("3h2m10s")).toBe(10930));
});

describe("token encryption", () => {
  it("round-trips and detects tampering", () => {
    process.env.AUTH_SECRET = "test-secret";
    const c = encrypt('{"access_token":"x"}');
    expect(decrypt(c)).toBe('{"access_token":"x"}');
    const [iv, tag, data] = c.split(".");
    expect(() => decrypt([iv, tag, data.slice(0, -2) + "AA"].join("."))).toThrow();
  });
});

describe("edl schema", () => {
  it("accepts a valid EDL and rejects oversized windows", () => {
    expect(edlSchema.safeParse(edl).success).toBe(true);
    expect(edlSchema.safeParse({ ...edl, source: { vod_id: "v", start: 0, end: 500 } }).success).toBe(false);
  });
});

import { checkUpload } from "./uploads";
describe("upload validation", () => {
  const ok = { filename: "clip.mp4", contentType: "video/mp4", size: 1000, durationS: 120 };
  it("accepts a normal mp4 and maps the extension", () => expect(checkUpload(ok)).toEqual({ ext: "mp4" }));
  it("rejects other types and missing length", () => {
    expect(checkUpload({ ...ok, contentType: "application/zip" })).toHaveProperty("error");
    expect(checkUpload({ ...ok, durationS: Number.NaN })).toHaveProperty("error");
  });
});

describe("uploads (no size cap)", () => {
  it("accepts files over 4 GB and splits into ≤1000 equal parts", async () => {
    const { checkUpload, partSize } = await import("./uploads");
    const big = 200 * 1024 ** 3;
    expect(checkUpload({ filename: "a.mp4", contentType: "video/mp4", size: big, durationS: 3600 })).toEqual({ ext: "mp4" });
    expect(Math.ceil(big / partSize(big))).toBeLessThanOrEqual(1000);
    expect(partSize(10 * 1024 ** 2)).toBe(64 * 1024 ** 2);
  });
});

describe("anthropic credit warning", () => {
  it("warns at the threshold, never without a budget", async () => {
    const { creditLevel } = await import("./credit-level");
    expect(creditLevel(3.99, 5, 80).warn).toBe(false);
    expect(creditLevel(4, 5, 80).warn).toBe(true);
    expect(creditLevel(100, null, 80).warn).toBe(false);
  });
});

describe("bubble placement (must match workers/render/layout.py bubble_px)", () => {
  it("converts fractions to even pixels and keeps the bubble on screen", async () => {
    const { bubblePx } = await import("@clipforge/shared");
    expect(bubblePx({ x: 0.5, y: 0.6, size: 0.3 })).toEqual({ x: 540, y: 1152, d: 324 });
    expect(bubblePx(undefined)).toEqual({ x: 40, y: 160, d: 400 });
    const p = bubblePx({ x: 0.95, y: 0.99, size: 0.5 });
    expect([p.x, p.y]).toEqual([540, 1380]);
  });
  it("schema accepts bubble and caption position", () => {
    const ok = edlSchema.safeParse({ ...edl, layout: { ...edl.layout, type: "bubble", bubble: { x: 0.1, y: 0.1, size: 0.3 } },
      captions: { ...edl.captions, y_pct: 40 } });
    expect(ok.success).toBe(true);
    expect(edlSchema.safeParse({ ...edl, captions: { ...edl.captions, y_pct: 200 } }).success).toBe(false);
  });
});
