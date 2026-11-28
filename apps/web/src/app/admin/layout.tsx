import Link from "next/link";
import { requireAdmin } from "@/lib/session";

export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  await requireAdmin();
  return (
    <div className="space-y-6">
      <nav className="flex gap-4 text-sm">
        <b>Admin</b>
        <Link href="/admin/jobs" className="underline">Jobs</Link>
        <Link href="/admin/trends" className="underline">Trends</Link>
        <Link href="/admin/costs" className="underline">Costs</Link>
      </nav>
      {children}
    </div>
  );
}
