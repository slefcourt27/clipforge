"use client";
import { useState } from "react";

export function DeleteAccount({ signOut }: { signOut: () => Promise<void> }) {
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <div className="space-y-2">
      <label htmlFor="del" className="text-sm">Type <b>DELETE</b> to remove your account, VODs, clips and all stored media. This cannot be undone.</label>
      <div className="flex gap-2">
        <input id="del" className="input max-w-40" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        <button className="btn border-red-500 text-red-300" disabled={confirm !== "DELETE" || busy} onClick={async () => {
          setBusy(true);
          const r = await fetch("/api/account/delete", { method: "POST" });
          if (r.ok) await signOut();
          setBusy(false);
        }}>Delete account</button>
      </div>
    </div>
  );
}
