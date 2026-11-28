import { asc, desc, eq } from "drizzle-orm";
import Link from "next/link";
import { SubmitVod } from "@/components/SubmitVod";
import { UploadVideo } from "@/components/UploadVideo";
import { db, schema } from "@/db";
import { hoursLeft } from "@/lib/access";
import { PLANS } from "@/lib/plans";
import { requireUser } from "@/lib/session";

export default async function Dashboard() {
  const user = await requireUser();
  const [vods, left] = await Promise.all([
    db.select({ vod: schema.vods }).from(schema.vods).innerJoin(schema.channels, eq(schema.channels.id, schema.vods.channelId))
      .where(eq(schema.channels.userId, user.id)).orderBy(desc(schema.vods.createdAt)).limit(50),
    hoursLeft(user),
  ]);
  const games = await db.select({ slug: schema.games.slug, name: schema.games.name }).from(schema.games).orderBy(asc(schema.games.name));
  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <h1 className="text-2xl font-bold">My VODs</h1>
        <p className="text-sm text-muted">{PLANS[user.plan].name} plan · {Math.max(0, left).toFixed(1)} stream hours left this month</p>
      </div>
      <SubmitVod />
      <UploadVideo games={games} />
      {vods.length === 0 ? (
        <p className="text-muted">No VODs yet. Paste one above; a 4-hour stream takes about 10–20 minutes.</p>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line">
          {vods.map(({ vod }) => (
            <li key={vod.id}>
              <Link href={`/vods/${vod.id}`} className="flex items-center gap-4 px-4 py-3 hover:bg-panel">
                <span className="flex-1 truncate">{vod.platform === "upload" && "⬆ "}{vod.title || vod.sourceUrl}</span>
                <span className="text-xs text-muted">{vod.durationS ? `${(vod.durationS / 3600).toFixed(1)} h` : ""}</span>
                <span className={`rounded px-2 py-0.5 text-xs ${vod.status === "ready" ? "bg-accent text-black" : vod.status === "failed" ? "bg-red-500/20 text-red-300" : "bg-line"}`}>
                  {vod.stage === "uploading" ? "upload incomplete" : vod.status}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
