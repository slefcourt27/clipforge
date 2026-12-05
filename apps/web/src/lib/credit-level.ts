/** Low-credit warning threshold (kept free of db imports so it's unit-testable). */
export function creditLevel(spentUsd: number, budgetUsd: number | null, warnPct: number) {
  return { warn: !!budgetUsd && spentUsd >= (budgetUsd * warnPct) / 100 };
}
