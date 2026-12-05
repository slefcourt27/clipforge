import { sql } from "drizzle-orm";
import { db } from "@/db";
import { creditLevel } from "@/lib/credit-level";

/** Anthropic prepaid credit, as far as this app can tell.
 *  - exhausted: the API last answered "credit balance is too low" and nothing has succeeded since.
 *  - spentUsd: estimated Claude spend (from token counts) since ANTHROPIC_CREDIT_SINCE. An estimate: the
 *    Console's Billing page is the real balance. Warns at ANTHROPIC_CREDIT_WARN_PCT (default 80%) of
 *    ANTHROPIC_CREDIT_USD. */
export type CreditStatus = { exhausted: boolean; spentUsd: number; budgetUsd: number | null; warn: boolean; since: string | null };


export async function creditStatus(): Promise<CreditStatus> {
  const budget = Number(process.env.ANTHROPIC_CREDIT_USD) || null;
  const since = /^\d{4}-\d{2}-\d{2}/.test(process.env.ANTHROPIC_CREDIT_SINCE ?? "") ? process.env.ANTHROPIC_CREDIT_SINCE! : null;
  const warnPct = Number(process.env.ANTHROPIC_CREDIT_WARN_PCT) || 80;
  const [row] = (await db.execute(sql`
    select
      coalesce(sum((result->>'llm_usd')::numeric) filter (where ${since}::timestamptz is null or created_at >= ${since}::timestamptz), 0)::float as spent,
      max(finished_at) filter (where result->>'error_kind' = 'anthropic_credit') as last_credit_fail,
      max(finished_at) filter (where status = 'done' and (result->>'llm_usd')::numeric > 0) as last_llm_ok
    from jobs`)) as unknown as { spent: number; last_credit_fail: string | null; last_llm_ok: string | null }[];
  const exhausted = !!row.last_credit_fail && (!row.last_llm_ok || new Date(row.last_credit_fail) > new Date(row.last_llm_ok));
  return { exhausted, spentUsd: row.spent, budgetUsd: budget, since, ...creditLevel(row.spent, budget, warnPct) };
}
