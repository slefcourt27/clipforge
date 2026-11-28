import { latestReport } from "@/lib/trends";

export async function GET(req: Request) {
  const game = new URL(req.url).searchParams.get("game") ?? "";
  const r = await latestReport(game);
  if (!r) return Response.json({ error: "Unknown game" }, { status: 404 });
  return Response.json({ game: { slug: r.game.slug, name: r.game.name }, report: r.report });
}
