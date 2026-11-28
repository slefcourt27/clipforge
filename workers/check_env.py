"""Check every service key in .env against the real service, without printing secrets.
    npm run check-keys"""
import os
import sys

import httpx

OK, MISSING, FAIL = "✅", "⬜", "❌"


def need(*names):
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise LookupError(", ".join(missing))
    return [os.environ[n] for n in names]


def database():
    import psycopg
    (url,) = need("DATABASE_URL")
    with psycopg.connect(url, connect_timeout=5) as c:
        n = c.execute("select count(*) from games").fetchone()[0]
    return f"connected, {n} games seeded" + ("" if n else " (run npm run seed)")


def auth_secret():
    (s,) = need("AUTH_SECRET")
    return "set" if len(s) >= 32 else "too short: use openssl rand -base64 32"


def twitch():
    cid, sec = need("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET")
    r = httpx.post("https://id.twitch.tv/oauth2/token", timeout=15,
                   data={"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"})
    r.raise_for_status()
    return "app token issued"


def kick():
    cid, sec = need("KICK_CLIENT_ID", "KICK_CLIENT_SECRET")
    r = httpx.post("https://id.kick.com/oauth/token", timeout=15,
                   data={"client_id": cid, "client_secret": sec, "grant_type": "client_credentials"})
    r.raise_for_status()
    return "app token issued"


def r2():
    import boto3
    acct, key, sec, bucket = need("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    s3 = boto3.client("s3", endpoint_url=f"https://{acct}.r2.cloudflarestorage.com", aws_access_key_id=key,
                      aws_secret_access_key=sec, region_name="auto")
    s3.put_object(Bucket=bucket, Key="healthcheck.txt", Body=b"ok")
    s3.delete_object(Bucket=bucket, Key="healthcheck.txt")
    cors = "CORS set" if _has_cors(s3, bucket) else "CORS missing: allow GET from your site (editor preview)"
    return f"write+delete ok, {cors}"


def _has_cors(s3, bucket):
    try:
        return bool(s3.get_bucket_cors(Bucket=bucket).get("CORSRules"))
    except Exception:
        return False


def deepgram():
    (k,) = need("DEEPGRAM_API_KEY")
    r = httpx.get("https://api.deepgram.com/v1/projects", headers={"Authorization": f"Token {k}"}, timeout=15)
    r.raise_for_status()
    return f"{len(r.json().get('projects', []))} project(s)"


def anthropic():
    import anthropic as a
    (k,) = need("ANTHROPIC_API_KEY")
    ids = {m.id for m in a.Anthropic(api_key=k).models.list()}
    want = {"claude-haiku-5-5", "claude-sonnet-5-5"}
    return "models available" if want <= ids else f"missing models: {sorted(want - ids)}"


def youtube():
    (k,) = need("YOUTUBE_API_KEY")
    r = httpx.get("https://www.googleapis.com/youtube/v3/videos", timeout=15,
                  params={"part": "id", "id": "jNQXAC9IVRw", "key": k})
    r.raise_for_status()
    return "Data API v3 enabled"


def stripe():
    (k,) = need("STRIPE_SECRET_KEY")
    r = httpx.get("https://api.stripe.com/v1/balance", auth=(k, ""), timeout=15)
    r.raise_for_status()
    mode = "TEST mode" if k.startswith("sk_test") else "LIVE mode"
    prices = [p for p in ("STRIPE_PRICE_CREATOR", "STRIPE_PRICE_PRO", "STRIPE_PRICE_TOPUP_HOUR") if not os.environ.get(p)]
    hook = "" if os.environ.get("STRIPE_WEBHOOK_SECRET") else ", webhook secret missing"
    return f"{mode}" + (f", missing {', '.join(prices)}" if prices else ", prices set") + hook


def modal():
    tid, sec = need("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")
    if not (tid.startswith("ak-") and sec.startswith("as-")):
        raise ValueError("token ID should start with ak- and secret with as- (Modal → Settings → API Tokens)")
    url = os.environ.get("MODAL_ENQUEUE_URL")
    if not url:
        return "tokens set; deploy then set MODAL_ENQUEUE_URL (until then the local worker runs jobs)"
    r = httpx.post(url, json={"job_id": "00000000-0000-0000-0000-000000000000"}, timeout=15)
    return "endpoint reachable, rejects unsigned calls" if r.status_code == 401 else f"endpoint answered {r.status_code}"


CHECKS = [("Database", database), ("Auth secret", auth_secret), ("Twitch", twitch), ("Kick", kick),
          ("Cloudflare R2", r2), ("Deepgram", deepgram), ("Anthropic", anthropic), ("YouTube", youtube),
          ("Stripe", stripe), ("Modal", modal)]


def main() -> int:
    bad = 0
    for name, fn in CHECKS:
        try:
            print(f"{OK} {name:<14} {fn()}")
        except LookupError as e:
            print(f"{MISSING} {name:<14} not set: {e}")
        except httpx.HTTPStatusError as e:
            bad += 1
            print(f"{FAIL} {name:<14} rejected ({e.response.status_code}): check the key")
        except Exception as e:
            bad += 1
            print(f"{FAIL} {name:<14} {type(e).__name__}: {str(e)[:120]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
