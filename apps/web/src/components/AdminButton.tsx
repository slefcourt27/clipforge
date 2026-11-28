"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";

export function AdminButton({ endpoint, body, children }: { endpoint: string; body?: object; children: React.ReactNode }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  return (
    <button className="btn" disabled={busy} onClick={async () => {
      setBusy(true);
      await fetch(endpoint, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) });
      setBusy(false);
      router.refresh();
    }}>{children}</button>
  );
}
