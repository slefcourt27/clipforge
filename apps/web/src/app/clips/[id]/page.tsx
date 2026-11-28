import { eq } from "drizzle-orm";
import { notFound } from "next/navigation";
import type { CaptionStyle, EDL, Word } from "@clipforge/shared";
import { Editor } from "@/components/Editor";
import { db, schema } from "@/db";
import { ownedClip } from "@/lib/access";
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

  return (
    <Editor
      clipId={clip.id}
      initial={{
        edl: clip.edl as EDL, title: clip.title ?? "", postCaption: clip.postCaption ?? "",
        hashtags: clip.hashtags ?? [], status: clip.status, reason: clip.reason ?? "",
      }}
      proxyUrl={await signedUrl(vod.r2ProxyKey)}
      timeline={fam.timeline ?? null}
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
