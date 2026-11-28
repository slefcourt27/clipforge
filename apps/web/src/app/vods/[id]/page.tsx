import { notFound } from "next/navigation";
import { VodView } from "@/components/VodView";
import { ownedVod } from "@/lib/access";
import { requireUser } from "@/lib/session";

export default async function VodPage({ params }: PageProps<"/vods/[id]">) {
  const user = await requireUser();
  const vod = await ownedVod(user.id, (await params).id);
  if (!vod) notFound();
  return <VodView id={vod.id} initialTitle={vod.title ?? vod.sourceUrl} />;
}
