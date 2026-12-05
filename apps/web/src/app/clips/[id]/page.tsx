import { eq } from "drizzle-orm";
import { notFound } from "next/navigation";
import type { CaptionStyle, EDL, Word } from "@clipforge/shared";
import { Editor } from "@/components/Editor";
import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
import { CONTEXT_S, contextWords } from "@/lib/context-words";
import { signedUrl } from "@/lib/r2";
import { requireUser } from "@/lib/session";
import { captionStylesFor } from "@/lib/trends";

type Timeline = { raw: number[]; chat: number[]; audio: number[]; t0: number; words?: Word[] };

export default async function ClipPage({ params }: PageProps<"/clips/[id]">) {
  const user = await requireUser();
  const owned = await ownedClip(user.id, (await params).id);
  if (!owned) notFound();
  const { clip, vod } = owned;
  const cand = clip.candidateId ? await db.query.candidates.findFirst({ where: eq(schema.candidates.id, clip.candidateId) }) : null;
  const game = cand?.gameId ? await db.query.games.findFirst({ where: eq(schema.games.id, cand.gameId) }) : null;
  const styles = await captionStylesFor(game?.id ?? null);
  const report = game ? await db.query.trendReports.findFirst({
    where: (r, { and, eq }) => and(eq(r.gameId, game.id), eq(r.status, "published")),
    orderBy: (r, { desc }) => desc(r.week),
  }) : null;
  const fam = (cand?.familyScores ?? {}) as { timeline?: Timeline };
  const edl = clip.edl as EDL;

  // The VOD around the clip that the editor shows and lets the user extend into: CONTEXT_S on each side of
  // the detected bounds (and of the current bounds, if the user already moved past them).
  const detected = cand ? { start: cand.startS, end: cand.endS } : { start: edl.source.start, end: edl.source.end };
  const vodEnd = vod.durationS ?? Infinity;
  const ctxStart = Math.max(0, Math.min(detected.start, edl.source.start) - CONTEXT_S);
  const ctxEnd = Math.min(vodEnd, Math.max(detected.end, edl.source.end) + CONTEXT_S);
  const words = (await contextWords(vod.id, ctxStart, ctxEnd)) ?? fam.timeline?.words ?? [];

  return (
    <Editor
      clipId={clip.id}
      initial={{
        edl, title: clip.title ?? "", postCaption: clip.postCaption ?? "",
        hashtags: clip.hashtags ?? [], status: clip.status, reason: clip.reason ?? "",
      }}
      proxyUrl={await signedUrl(vod.r2ProxyKey)}
      timeline={fam.timeline ?? null}
      context={{ start: ctxStart, end: ctxEnd, vodEnd: Number.isFinite(vodEnd) ? vodEnd : null, detected, words }}
      peak={cand ? cand.peakS : null}
      styles={styles.map((s) => ({ ...(s.spec as CaptionStyle), id: s.id, trend: s.source === "trend" }))}
      game={game ? { name: game.name, defaultLayout: (game.config as { default_layout?: string } | null)?.default_layout ?? "split" } : null}
      trend={report ? {
        styleId: report.styleIds?.[0] ?? null,
        voiceFx: ((report.aggregates as { voice_fx?: { value: string }[] } | null)?.voice_fx?.[0]?.value) ?? null,
        hook: ((report.aggregates as { hook_patterns?: { value: string; examples?: { title: string }[] }[] } | null)?.hook_patterns?.[0]) ?? null,
      } : null}
    />
  );
}
