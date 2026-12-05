import { creditStatus } from "@/lib/credit";

const CONSOLE_BILLING = "https://platform.claude.com/settings/billing";

/** Admin-only banner: Anthropic credit used up, or close to it. */
export async function CreditAlert() {
  const c = await creditStatus().catch(() => null);
  if (!c || (!c.exhausted && !c.warn)) return null;
  return (
    <div role="alert" className={`border-b px-4 py-2 text-center text-sm ${c.exhausted ? "border-red-500 bg-red-950 text-red-200" : "border-yellow-500 bg-yellow-950 text-yellow-100"}`}>
      {c.exhausted
        ? <>Anthropic API credit is used up. Clip finding has stopped and new videos are paused. Nothing more is being charged. </>
        : <>Anthropic API credit is running low: about ${c.spentUsd.toFixed(2)} of ${c.budgetUsd!.toFixed(2)} used (estimate). </>}
      <a href={CONSOLE_BILLING} target="_blank" rel="noreferrer" className="underline">Check balance in the Claude Console</a>
    </div>
  );
}
