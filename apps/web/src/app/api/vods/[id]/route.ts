import { ownedVod } from "@/lib/access";
import { apiUser } from "@/lib/session";
import { stageIndex } from "@/lib/stages";

export async function GET(_: Request, ctx: RouteContext<"/api/vods/[id]">) {
  const { user, error } = await apiUser();
  if (!user) return error;
  const vod = await ownedVod(user.id, (await ctx.params).id);
  if (!vod) return Response.json({ error: "Not found" }, { status: 404 });
  return Response.json({ id: vod.id, title: vod.title, status: vod.status, stage: vod.stage, error: vod.error,
    durationS: vod.durationS, stageIndex: stageIndex(vod.stage) });
}
