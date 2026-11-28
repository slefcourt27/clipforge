import { desc } from "drizzle-orm";
import { AdminButton } from "@/components/AdminButton";
import { db, schema } from "@/db";

export default async function Jobs() {
  const jobs = await db.select().from(schema.jobs).orderBy(desc(schema.jobs.createdAt)).limit(100);
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-xl font-bold">Jobs</h1>
        <AdminButton endpoint="/api/admin/test-job">Run test job</AdminButton>
        <span className="text-xs text-muted">Refresh the page to see it finish.</span>
      </div>
      <table className="w-full text-left text-sm">
        <thead className="text-muted"><tr><th>Created</th><th>Type</th><th>Status</th><th>Tries</th><th>Cost</th><th>Result / error</th></tr></thead>
        <tbody>
          {jobs.map((j) => (
            <tr key={j.id} className="border-t border-line align-top">
              <td className="whitespace-nowrap py-1 pr-3">{j.createdAt.toISOString().slice(5, 19).replace("T", " ")}</td>
              <td className="pr-3">{j.type}</td>
              <td className={`pr-3 ${j.status === "failed" ? "text-red-400" : j.status === "done" ? "text-accent" : ""}`}>{j.status}</td>
              <td className="pr-3">{j.attempts}</td>
              <td className="pr-3">${Number(j.costUsd ?? 0).toFixed(3)}</td>
              <td className="max-w-md truncate font-mono text-xs text-muted" title={JSON.stringify(j.result)}>{JSON.stringify(j.result)?.slice(0, 200)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
