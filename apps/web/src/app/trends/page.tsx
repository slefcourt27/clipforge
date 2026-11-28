import { asc, eq } from "drizzle-orm";
import Link from "next/link";
import type { CaptionStyle } from "@clipforge/shared";
import { captionCss } from "@clipforge/shared";
import { db, schema } from "@/db";
import { latestReport } from "@/lib/trends";

type Agg = {
  avg_length_s?: number; ideal_length?: [number, number]; hashtags?: string[]; rising_hashtags?: string[]; rising_hooks?: string[];
  hook_patterns?: { value: string; weight: number; examples?: { title: string; url: string }[] }[];
  moment_types?: { value: string; weight: number }[]; voice_fx?: { value: string; weight: number }[];
  examples?: { title: string; url: string; views?: number }[];
};

export default async function Trends({ searchParams }: PageProps<"/trends">) {
  const games = await db.select().from(schema.games).where(eq(schema.games.tracked, true)).orderBy(asc(schema.games.name));
  const slug = String((await searchParams).game ?? games[0]?.slug ?? "");
  const r = slug ? await latestReport(slug) : null;
  const agg = (r?.report?.aggregates ?? {}) as Agg;
  const styles = r?.report?.styleIds?.length
    ? (await db.select().from(schema.captionStyles).where(eq(schema.captionStyles.gameId, r.game.id)))
        .filter((s) => r.report!.styleIds!.includes(s.id))
    : [];
  const pct = (w: number) => `${Math.round(w * 100)}%`;

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">What&apos;s working this week</h1>
      <nav className="flex flex-wrap gap-2" aria-label="Games">
        {games.map((g) => (
          <Link key={g.slug} href={`/trends?game=${g.slug}`} aria-current={g.slug === slug ? "page" : undefined}
            className={g.slug === slug ? "btn-primary" : "btn"}>{g.name}</Link>
        ))}
      </nav>

      {!r?.report ? (
        <p className="card text-muted">No trend report for {r?.game.name ?? "this game"} yet. Reports refresh every Monday.</p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <section className="card md:col-span-2">
            <h2 className="mb-2 font-bold">{r.game.name} · week {r.report.week}</h2>
            <div className="whitespace-pre-line text-sm">{r.report.brief || "Brief pending."}</div>
          </section>

          {styles.length > 0 && (
            <section className="card md:col-span-2">
              <h2 className="mb-3 font-bold">Top caption styles</h2>
              <div className="flex flex-wrap gap-3">
                {styles.map((s) => {
                  const spec = s.spec as CaptionStyle;
                  return (
                    <div key={s.id} className="relative h-40 w-24 overflow-hidden rounded-lg bg-gradient-to-b from-slate-700 to-slate-900">
                      <span className="absolute inset-x-0 -translate-y-1/2 px-1 text-center" style={captionCss(spec, 96)}>
                        no <span style={{ color: spec.highlight_fill }}>way</span> bro
                      </span>
                      <span className="absolute bottom-1 left-1 text-[10px]">#{s.rank}</span>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          <section className="card">
            <h2 className="mb-2 font-bold">Hook patterns</h2>
            <ul className="space-y-2 text-sm">
              {agg.hook_patterns?.map((h) => (
                <li key={h.value}>
                  <b>{h.value.replaceAll("_", " ")}</b> <span className="text-muted">{pct(h.weight)}</span>
                  {agg.rising_hooks?.includes(h.value) && <span className="ml-2 rounded bg-accent px-1.5 text-xs text-black">rising</span>}
                  {h.examples?.map((e) => <a key={e.url} href={e.url} target="_blank" rel="noreferrer" className="block truncate text-xs text-muted underline">{e.title}</a>)}
                </li>
              ))}
            </ul>
          </section>

          <section className="card space-y-3 text-sm">
            <h2 className="font-bold">Format</h2>
            <p>Ideal length: <b>{agg.ideal_length ? `${agg.ideal_length[0]}–${agg.ideal_length[1]}s` : "?"}</b> (avg {agg.avg_length_s ?? "?"}s)</p>
            <p>Moments: {agg.moment_types?.map((m) => `${m.value.replaceAll("_", " ")} ${pct(m.weight)}`).join(" · ") || "?"}</p>
            <p>Voice effects: {agg.voice_fx?.length ? agg.voice_fx.map((v) => v.value).join(", ") : "none trending"}</p>
            <p>Hashtags: {agg.hashtags?.map((h) => (
              <span key={h} className="mr-2">{h}{agg.rising_hashtags?.includes(h) && <span className="ml-1 text-accent">↑</span>}</span>
            ))}</p>
          </section>

          <section className="card md:col-span-2">
            <h2 className="mb-2 font-bold">Top examples</h2>
            <ul className="space-y-1 text-sm">
              {agg.examples?.map((e) => (
                <li key={e.url}><a href={e.url} target="_blank" rel="noreferrer" className="underline">{e.title}</a> <span className="text-muted">{e.views?.toLocaleString()} views</span></li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}
