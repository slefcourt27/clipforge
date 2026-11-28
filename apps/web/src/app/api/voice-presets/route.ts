import { db, schema } from "@/db";

export async function GET() {
  return Response.json(await db.select().from(schema.voicePresets));
}
