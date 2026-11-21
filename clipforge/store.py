"""SQLite storage for jobs, clips and ratings."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, video TEXT NOT NULL, n_clips INTEGER, clip_len REAL,
    status TEXT, error TEXT, created REAL, info TEXT
);
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY, job_id TEXT NOT NULL, rank INTEGER, start REAL, end REAL,
    features TEXT, transcript TEXT, title TEXT, reason TEXT, layout TEXT,
    path TEXT, thumb TEXT, predicted REAL, rating INTEGER, rated_at REAL
);
"""


class Store:
    """One SQLite connection per thread, so the web server's threads don't collide."""

    def __init__(self, path: Path):
        self.path = str(path)
        self._local = threading.local()
        self.db.executescript(SCHEMA)

    @property
    def db(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn = conn
        return conn

    def new_job(self, video: str, n_clips: int, clip_len: float) -> str:
        job_id = uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?)",
                        (job_id, video, n_clips, clip_len, "queued", None, time.time(), "{}"))
        self.db.commit()
        return job_id

    def update_job(self, job_id: str, status: str, error: str | None = None, info: dict | None = None) -> None:
        self.db.execute("UPDATE jobs SET status=?, error=?, info=COALESCE(?, info) WHERE id=?",
                        (status, error, json.dumps(info) if info is not None else None, job_id))
        self.db.commit()

    def job(self, job_id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return _row(row)

    def add_clip(self, job_id: str, rank: int, c, layout: dict, path: str, thumb: str, predicted: float) -> str:
        clip_id = uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO clips VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (clip_id, job_id, rank, c.start, c.end, json.dumps(c.features), c.transcript, c.title,
             c.reason, json.dumps(layout), path, thumb, predicted, None, None))
        self.db.commit()
        return clip_id

    def clips(self, job_id: str) -> list[dict]:
        rows = self.db.execute("SELECT * FROM clips WHERE job_id=? ORDER BY rank", (job_id,)).fetchall()
        return [_row(r) for r in rows]

    def clip(self, clip_id: str) -> dict | None:
        return _row(self.db.execute("SELECT * FROM clips WHERE id=?", (clip_id,)).fetchone())

    def update_clip(self, clip_id: str, **fields) -> None:
        for k in ("layout", "features"):
            if k in fields:
                fields[k] = json.dumps(fields[k])
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE clips SET {sets} WHERE id=?", (*fields.values(), clip_id))
        self.db.commit()

    def rate(self, clip_id: str, rating: int) -> None:
        self.update_clip(clip_id, rating=1 if rating > 0 else 0, rated_at=time.time())

    def rated(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM clips WHERE rating IS NOT NULL ORDER BY rated_at").fetchall()
        return [_row(r) for r in rows]


def _row(row) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k in ("features", "layout", "info"):
        if k in d and isinstance(d[k], str):
            d[k] = json.loads(d[k])
    return d
