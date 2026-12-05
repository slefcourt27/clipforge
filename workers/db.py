"""Thin Postgres access for workers. The schema is owned by Drizzle (apps/web/src/db/schema.ts)."""
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from workers.env import need


@contextmanager
def conn():
    with psycopg.connect(need("DATABASE_URL"), row_factory=dict_row, autocommit=True) as c:
        yield c


def one(sql: str, *args):
    with conn() as c:
        return c.execute(sql, args).fetchone()


def all_(sql: str, *args):
    with conn() as c:
        return c.execute(sql, args).fetchall()


def run(sql: str, *args):
    with conn() as c:
        c.execute(sql, args)


def j(v):
    return Jsonb(v)


def now():
    return datetime.now(timezone.utc)


def claim_job(job_id: str):
    """Mark a job running and bump attempts. Returns the job row, or None if it is already done."""
    return one(
        "update jobs set status='running', attempts=attempts+1, started_at=now() "
        "where id=%s and status in ('queued','failed','running') returning *", job_id)


def finish_job(job_id: str, result=None, cost_usd: float = 0.0):
    run("update jobs set status='done', result=%s, finished_at=now(), cost_usd=coalesce(cost_usd,0)+%s where id=%s",
        j(result), cost_usd, job_id)


def fail_job(job_id: str, error: str, llm_usd: float = 0.0, error_kind: str | None = None):
    result = {"error": error, "llm_usd": llm_usd, **({"error_kind": error_kind} if error_kind else {})}
    run("update jobs set status='failed', result=%s, finished_at=now() where id=%s", j(result), job_id)


def enqueue(type_: str, payload: dict, vod_id: str | None = None) -> str:
    row = one("insert into jobs (type, status, payload, vod_id) values (%s,'queued',%s,%s) returning id",
              type_, j(payload), vod_id)
    return str(row["id"])


def set_vod(vod_id: str, **cols):
    vals = [j(v) if isinstance(v, (dict, list)) else v for v in cols.values()]
    run(f"update vods set {', '.join(f'{k}=%s' for k in cols)} where id=%s", *vals, vod_id)


def set_stage(vod_id: str, stage: str):
    """The progress page reads vods.stage."""
    set_vod(vod_id, stage=stage)
