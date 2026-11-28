import { eq } from "drizzle-orm";
import { db, schema } from "@/db";
import { captionStylesFor } from "@/lib/trends";

export async function GET(req: Request) {
  const slug = new URL(req.url).searchParams.get("game");
  const game = slug ? await db.query.games.findFirst({ where: eq(schema.games.slug, slug) }) : null;
  return Response.json(await captionStylesFor(game?.id ?? null));
}
