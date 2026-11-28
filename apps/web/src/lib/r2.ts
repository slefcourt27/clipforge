import { GetObjectCommand, HeadObjectCommand, PutObjectCommand, S3Client } from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

let client: S3Client | null = null;
const s3 = () =>
  (client ??= new S3Client({
    region: "auto",
    endpoint: `https://${process.env.R2_ACCOUNT_ID}.r2.cloudflarestorage.com`,
    credentials: { accessKeyId: process.env.R2_ACCESS_KEY_ID!, secretAccessKey: process.env.R2_SECRET_ACCESS_KEY! },
  }));

/** One-time browser upload URL, bound to this key, content type and exact size. */
export async function signedPutUrl(key: string, contentType: string, size: number) {
  return getSignedUrl(s3(), new PutObjectCommand({ Bucket: process.env.R2_BUCKET!, Key: key, ContentType: contentType, ContentLength: size }),
    { expiresIn: 3600, signableHeaders: new Set(["content-type", "content-length"]) });
}

/** Size of a stored object, or null if it isn't there. */
export async function objectSize(key: string): Promise<number | null> {
  try {
    return (await s3().send(new HeadObjectCommand({ Bucket: process.env.R2_BUCKET!, Key: key }))).ContentLength ?? null;
  } catch {
    return null;
  }
}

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
