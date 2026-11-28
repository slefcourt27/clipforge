import { and, asc, desc, eq, isNull, or, sql } from "drizzle-orm";
import { db, schema } from "@/db";

export async function latestReport(gameSlug: string, includeDrafts = false) {
  const game = await db.query.games.findFirst({ where: eq(schema.games.slug, gameSlug) });
  if (!game) return null;
  const report = await db.query.trendReports.findFirst({
    where: and(eq(schema.trendReports.gameId, game.id), includeDrafts ? undefined : eq(schema.trendReports.status, "published")),
    orderBy: desc(schema.trendReports.week),
  });
  return { game, report: report ?? null };
}

/** Caption styles with this game's trend styles first (spec 9.4), then base styles. */
export async function captionStylesFor(gameId: string | null) {
  return db.select().from(schema.captionStyles)
    .where(gameId ? or(isNull(schema.captionStyles.gameId), eq(schema.captionStyles.gameId, gameId)) : isNull(schema.captionStyles.gameId))
    .orderBy(sql`(${schema.captionStyles.source} = 'trend') desc`, desc(schema.captionStyles.week), asc(schema.captionStyles.rank), asc(schema.captionStyles.name));
}
