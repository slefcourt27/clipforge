"use client";
import { useState } from "react";

/** POSTs to a billing endpoint and follows the returned Stripe URL. */
export function BillingButton({ endpoint, body, children, primary }: { endpoint: string; body?: object; children: React.ReactNode; primary?: boolean }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <span className="inline-flex flex-col gap-1">
      <button className={primary ? "btn-primary" : "btn"} disabled={busy} onClick={async () => {
        setBusy(true);
        const r = await fetch(endpoint, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
        const d = await r.json().catch(() => ({}));
        setBusy(false);
        if (d.url) window.location.href = d.url;
        else setErr(d.error ?? "Something went wrong.");
      }}>{children}</button>
      {err && <span role="alert" className="text-xs text-red-400">{err}</span>}
    </span>
  );
}
