"""Cloudflare R2 via the S3 API."""
from functools import cache

from workers.env import need


@cache
def client():
    import boto3
    return boto3.client(
        "s3", endpoint_url=f"https://{need('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com",
        aws_access_key_id=need("R2_ACCESS_KEY_ID"), aws_secret_access_key=need("R2_SECRET_ACCESS_KEY"),
        region_name="auto")


def bucket() -> str:
    return need("R2_BUCKET")


def upload(path: str, key: str, content_type: str | None = None) -> str:
    client().upload_file(path, bucket(), key, ExtraArgs={"ContentType": content_type} if content_type else None)
    return key


def download(key: str, path: str) -> str:
    client().download_file(bucket(), key, path)
    return path


def put_bytes(key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    client().put_object(Bucket=bucket(), Key=key, Body=data, ContentType=content_type)
    return key


def get_bytes(key: str) -> bytes:
    return client().get_object(Bucket=bucket(), Key=key)["Body"].read()


def signed_url(key: str, expires: int = 900) -> str:
    return client().generate_presigned_url("get_object", Params={"Bucket": bucket(), "Key": key}, ExpiresIn=expires)


def delete_prefix(prefix: str):
    for page in client().get_paginator("list_objects_v2").paginate(Bucket=bucket(), Prefix=prefix):
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objs:
            client().delete_objects(Bucket=bucket(), Delete={"Objects": objs})
