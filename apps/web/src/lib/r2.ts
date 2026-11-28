import { GetObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

let client: S3Client | null = null;
const s3 = () =>
  (client ??= new S3Client({
    region: "auto",
    endpoint: `https://${process.env.R2_ACCOUNT_ID}.r2.cloudflarestorage.com`,
    credentials: { accessKeyId: process.env.R2_ACCESS_KEY_ID!, secretAccessKey: process.env.R2_SECRET_ACCESS_KEY! },
  }));

/** 15-minute signed GET URL (spec 15). Returns null when R2 isn't configured or the key is empty. */
export async function signedUrl(key: string | null | undefined, downloadName?: string): Promise<string | null> {
  if (!key || !process.env.R2_ACCOUNT_ID) return null;
  return getSignedUrl(
    s3(),
    new GetObjectCommand({
      Bucket: process.env.R2_BUCKET!, Key: key,
      ResponseContentDisposition: downloadName ? `attachment; filename="${downloadName}"` : undefined,
    }),
    { expiresIn: 900 },
  );
}
