import {
  AbortMultipartUploadCommand, CompleteMultipartUploadCommand, CreateMultipartUploadCommand, GetObjectCommand,
  HeadObjectCommand, S3Client, UploadPartCommand,
} from "@aws-sdk/client-s3";
import { getSignedUrl } from "@aws-sdk/s3-request-presigner";

let client: S3Client | null = null;
const s3 = () =>
  (client ??= new S3Client({
    region: "auto",
    endpoint: `https://${process.env.R2_ACCOUNT_ID}.r2.cloudflarestorage.com`,
    credentials: { accessKeyId: process.env.R2_ACCESS_KEY_ID!, secretAccessKey: process.env.R2_SECRET_ACCESS_KEY! },
  }));

/** Starts a multipart upload and signs one browser PUT URL per part, each bound to its exact size.
 *  URLs last 24 h so very large files on slow connections can finish. */
export async function signedMultipartUpload(key: string, contentType: string, size: number, partBytes: number) {
  const bucket = process.env.R2_BUCKET!;
  const { UploadId } = await s3().send(new CreateMultipartUploadCommand({ Bucket: bucket, Key: key, ContentType: contentType }));
  const count = Math.ceil(size / partBytes);
  const partUrls = await Promise.all(Array.from({ length: count }, (_, i) => {
    const len = Math.min(partBytes, size - i * partBytes);
    return getSignedUrl(s3(), new UploadPartCommand({ Bucket: bucket, Key: key, UploadId, PartNumber: i + 1, ContentLength: len }),
      { expiresIn: 24 * 3600, signableHeaders: new Set(["content-length"]) });
  }));
  return { uploadId: UploadId!, partUrls };
}

export async function completeMultipartUpload(key: string, uploadId: string, parts: { PartNumber: number; ETag: string }[]) {
  await s3().send(new CompleteMultipartUploadCommand({
    Bucket: process.env.R2_BUCKET!, Key: key, UploadId: uploadId, MultipartUpload: { Parts: parts },
  }));
}

export async function abortMultipartUpload(key: string, uploadId: string) {
  await s3().send(new AbortMultipartUploadCommand({ Bucket: process.env.R2_BUCKET!, Key: key, UploadId: uploadId })).catch(() => {});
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

/** Whole object as bytes, or null when R2 isn't configured or the key is missing. */
export async function objectBytes(key: string): Promise<Uint8Array | null> {
  if (!process.env.R2_ACCOUNT_ID) return null;
  try {
    const r = await s3().send(new GetObjectCommand({ Bucket: process.env.R2_BUCKET!, Key: key }));
    return (await r.Body?.transformToByteArray()) ?? null;
  } catch {
    return null;
  }
}
