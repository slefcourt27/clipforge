import { desc, eq } from "drizzle-orm";
import { AdminButton } from "@/components/AdminButton";
import { db, schema } from "@/db";

export default async function AdminTrends() {
  const rows = await db.select({ r: schema.trendReports, game: schema.games.name }).from(schema.trendReports)
    .innerJoin(schema.games, eq(schema.games.id, schema.trendReports.gameId)).orderBy(desc(schema.trendReports.week)).limit(60);
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Trend reports</h1>
      <p className="text-sm text-muted">Drafts auto-publish 24 h after the Monday run unless you unpublish them.</p>
      {rows.length === 0 && <p className="text-muted">No reports yet. The weekly job runs Mondays 06:00 UTC.</p>}
      {rows.map(({ r, game }) => (
        <div key={r.id} className="card space-y-2">
          <div className="flex items-center gap-3">
            <b>{game}</b><span className="text-muted">{r.week}</span>
            <span className={`rounded px-2 text-xs ${r.status === "published" ? "bg-accent text-black" : "bg-line"}`}>{r.status}</span>
            <span className="ml-auto" />
            <AdminButton endpoint={`/api/admin/trends/${r.id}`} body={{ status: r.status === "published" ? "draft" : "published" }}>
              {r.status === "published" ? "Unpublish" : "Publish"}
            </AdminButton>
          </div>
          <p className="whitespace-pre-line text-sm">{r.brief}</p>
          <details className="text-xs"><summary className="cursor-pointer text-muted">Aggregates</summary>
            <pre className="overflow-x-auto">{JSON.stringify(r.aggregates, null, 2)}</pre></details>
        </div>
      ))}
    </div>
  );
}
