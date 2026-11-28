import { sql } from "drizzle-orm";
import { db } from "@/db";

type Row = { day: string; cost: number; hours: number; jobs: number };

export default async function Costs() {
  const rows = (await db.execute(sql`
    select to_char(j.created_at, 'YYYY-MM-DD') as day, sum(coalesce(j.cost_usd,0))::float as cost, count(*)::int as jobs,
      coalesce(sum(v.hours_billed) filter (where j.type = 'analyze'), 0)::float as hours
    from jobs j left join vods v on v.id = j.vod_id
    where j.created_at > now() - interval '30 days'
    group by 1 order by 1 desc`)) as unknown as Row[];
  const last7 = rows.slice(0, 7);
  const cost7 = last7.reduce((a, r) => a + r.cost, 0), hours7 = last7.reduce((a, r) => a + r.hours, 0);
  const perHour = hours7 ? cost7 / hours7 : 0;
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-bold">Costs</h1>
      <div className={`card ${perHour > 1 ? "border-red-500" : ""}`}>
        <p>Last 7 days: <b>${cost7.toFixed(2)}</b> over <b>{hours7.toFixed(1)}</b> stream hours = <b>${perHour.toFixed(2)}</b> / stream hour</p>
        {perHour > 1 && <p role="alert" className="text-red-400">Above the $1.00 per stream hour alert threshold.</p>}
      </div>
      <table className="w-full text-left text-sm">
        <thead className="text-muted"><tr><th>Day</th><th>Jobs</th><th>Stream hours</th><th>Cost</th><th>$/hour</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.day} className="border-t border-line"><td className="py-1">{r.day}</td><td>{r.jobs}</td><td>{r.hours.toFixed(1)}</td>
            <td>${r.cost.toFixed(2)}</td><td>{r.hours ? `$${(r.cost / r.hours).toFixed(2)}` : "-"}</td></tr>
        ))}</tbody>
      </table>
    </div>
  );
}
