import { db, schema } from "@/db";

/** Insert a job and hand it to Modal. Without MODAL_ENQUEUE_URL the local runner (`npm run worker`) picks it up. */
export async function enqueue(type: string, payload: Record<string, unknown>, vodId?: string) {
  const [job] = await db.insert(schema.jobs).values({ type, payload, vodId }).returning({ id: schema.jobs.id });
  const url = process.env.MODAL_ENQUEUE_URL;
  if (url) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${process.env.WORKER_SHARED_SECRET}` },
      body: JSON.stringify({ job_id: job.id }),
    });
    if (!r.ok) throw new Error(`worker enqueue failed: ${r.status}`);
  }
  return job.id;
}
