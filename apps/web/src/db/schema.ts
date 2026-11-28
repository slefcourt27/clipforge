// Single source of truth for the schema. Python workers use the same tables via SQL (workers/db.py).
import { sql } from "drizzle-orm";
import {
  boolean, doublePrecision, index, integer, jsonb, numeric, pgEnum, pgTable, primaryKey, text, timestamp, uniqueIndex, uuid,
} from "drizzle-orm/pg-core";

export const platform = pgEnum("platform", ["twitch", "kick", "upload"]);
export const plan = pgEnum("plan", ["free", "creator", "pro", "team"]);
export const vodStatus = pgEnum("vod_status", ["queued", "ingesting", "analyzing", "ranking", "ready", "failed"]);
export const clipStatus = pgEnum("clip_status", ["draft", "rendering", "rendered", "failed"]);
export const jobStatus = pgEnum("job_status", ["queued", "running", "done", "failed"]);
export const clipEventType = pgEnum("clip_event_type", [
  "kept", "deleted", "trimmed", "rendered", "downloaded", "style_changed", "fx_added",
]);
export const styleSource = pgEnum("style_source", ["base", "trend"]);
export const reportStatus = pgEnum("report_status", ["draft", "published"]);

const id = () => uuid("id").primaryKey().defaultRandom();
const createdAt = () => timestamp("created_at", { withTimezone: true }).notNull().defaultNow();

export const users = pgTable("users", {
  id: id(),
  email: text("email"),
  name: text("name"),
  image: text("image"),
  plan: plan("plan").notNull().default("free"),
  isAdmin: boolean("is_admin").notNull().default(false),
  stripeCustomerId: text("stripe_customer_id"),
  stripeSubscriptionId: text("stripe_subscription_id"),
  extraHours: numeric("extra_hours").notNull().default("0"),
  createdAt: createdAt(),
});

export const channels = pgTable("channels", {
  id: id(),
  userId: uuid("user_id").notNull().references(() => users.id, { onDelete: "cascade" }),
  platform: platform("platform").notNull(),
  platformUserId: text("platform_user_id").notNull(),
  handle: text("handle").notNull(),
  oauthTokensEnc: text("oauth_tokens_enc"),
  camBoxDefault: jsonb("cam_box_default"),
  createdAt: createdAt(),
}, (t) => [uniqueIndex("channels_platform_user").on(t.platform, t.platformUserId)]);

export const games = pgTable("games", {
  id: id(),
  slug: text("slug").notNull().unique(),
  name: text("name").notNull(),
  platformGameIds: jsonb("platform_game_ids"),
  config: jsonb("config"),
  tracked: boolean("tracked").notNull().default(true),
});

export const vods = pgTable("vods", {
  id: id(),
  channelId: uuid("channel_id").notNull().references(() => channels.id, { onDelete: "cascade" }),
  platform: platform("platform").notNull(),
  platformVideoId: text("platform_video_id").notNull(),
  sourceUrl: text("source_url").notNull(),
  title: text("title"),
  durationS: integer("duration_s"),
  createdAtPlatform: timestamp("created_at_platform", { withTimezone: true }),
  status: vodStatus("status").notNull().default("queued"),
  stage: text("stage").notNull().default("queued"),
  error: text("error"),
  r2AudioKey: text("r2_audio_key"),
  r2ProxyKey: text("r2_proxy_key"),
  r2ChatKey: text("r2_chat_key"),
  gameSegments: jsonb("game_segments"),
  meta: jsonb("meta"),
  hoursBilled: numeric("hours_billed"),
  createdAt: createdAt(),
}, (t) => [index("vods_channel").on(t.channelId)]);

export const jobs = pgTable("jobs", {
  id: id(),
  vodId: uuid("vod_id").references(() => vods.id, { onDelete: "cascade" }),
  type: text("type").notNull(),
  status: jobStatus("status").notNull().default("queued"),
  attempts: integer("attempts").notNull().default(0),
  payload: jsonb("payload"),
  result: jsonb("result"),
  createdAt: createdAt(),
  startedAt: timestamp("started_at", { withTimezone: true }),
  finishedAt: timestamp("finished_at", { withTimezone: true }),
  costUsd: numeric("cost_usd").default("0"),
}, (t) => [index("jobs_status").on(t.status, t.createdAt)]);

export const signals = pgTable("signals", {
  vodId: uuid("vod_id").primaryKey().references(() => vods.id, { onDelete: "cascade" }),
  r2KeyParquet: text("r2_key_parquet"),
  chatLagS: doublePrecision("chat_lag_s"),
  summary: jsonb("summary"),
});

export const candidates = pgTable("candidates", {
  id: id(),
  vodId: uuid("vod_id").notNull().references(() => vods.id, { onDelete: "cascade" }),
  startS: doublePrecision("start_s").notNull(),
  endS: doublePrecision("end_s").notNull(),
  peakS: doublePrecision("peak_s").notNull(),
  gameId: uuid("game_id").references(() => games.id),
  rawScore: doublePrecision("raw_score"),
  familyScores: jsonb("family_scores"),
  vision: jsonb("vision"),
  llm: jsonb("llm"),
});

export const clips = pgTable("clips", {
  id: id(),
  vodId: uuid("vod_id").notNull().references(() => vods.id, { onDelete: "cascade" }),
  candidateId: uuid("candidate_id").references(() => candidates.id, { onDelete: "set null" }),
  rank: integer("rank"),
  score: doublePrecision("score"),
  title: text("title"),
  hookText: text("hook_text"),
  postCaption: text("post_caption"),
  hashtags: text("hashtags").array(),
  reason: text("reason"),
  edl: jsonb("edl").notNull(),
  status: clipStatus("status").notNull().default("draft"),
  saved: boolean("saved").notNull().default(false),
  deleted: boolean("deleted").notNull().default(false),
  r2Mp4Key: text("r2_mp4_key"),
  r2ThumbKey: text("r2_thumb_key"),
  renderedAt: timestamp("rendered_at", { withTimezone: true }),
  createdAt: createdAt(),
}, (t) => [index("clips_vod").on(t.vodId)]);

export const clipEvents = pgTable("clip_events", {
  id: id(),
  clipId: uuid("clip_id").notNull().references(() => clips.id, { onDelete: "cascade" }),
  userId: uuid("user_id").notNull().references(() => users.id, { onDelete: "cascade" }),
  type: clipEventType("type").notNull(),
  data: jsonb("data"),
  at: timestamp("at", { withTimezone: true }).notNull().defaultNow(),
});

export const captionStyles = pgTable("caption_styles", {
  id: text("id").primaryKey(),
  name: text("name").notNull(),
  spec: jsonb("spec").notNull(),
  source: styleSource("source").notNull().default("base"),
  gameId: uuid("game_id").references(() => games.id),
  week: text("week"),
  rank: integer("rank"),
});

export const voicePresets = pgTable("voice_presets", {
  id: text("id").primaryKey(),
  name: text("name").notNull(),
  spec: jsonb("spec").notNull(),
  popularity: jsonb("popularity"),
});

export const trendExamples = pgTable("trend_examples", {
  id: id(),
  gameId: uuid("game_id").notNull().references(() => games.id, { onDelete: "cascade" }),
  week: text("week").notNull(),
  source: text("source").notNull(),
  url: text("url").notNull(),
  metrics: jsonb("metrics"),
  features: jsonb("features"),
});

export const trendReports = pgTable("trend_reports", {
  id: id(),
  gameId: uuid("game_id").notNull().references(() => games.id, { onDelete: "cascade" }),
  week: text("week").notNull(),
  status: reportStatus("status").notNull().default("draft"),
  brief: text("brief"),
  aggregates: jsonb("aggregates"),
  styleIds: text("style_ids").array(),
  createdAt: createdAt(),
});

export const usage = pgTable("usage", {
  userId: uuid("user_id").notNull().references(() => users.id, { onDelete: "cascade" }),
  period: text("period").notNull(), // YYYY-MM
  hoursProcessed: numeric("hours_processed").notNull().default("0"),
  renders: integer("renders").notNull().default(0),
}, (t) => [primaryKey({ columns: [t.userId, t.period] })]);

export const currentPeriod = sql`to_char(now(), 'YYYY-MM')`;
