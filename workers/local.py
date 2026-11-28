"""Local dev runner: polls the jobs table and runs handlers in-process (no Modal needed).
    python -m workers.local"""
import logging
import time

from workers import db, pipeline

logging.basicConfig(level=logging.INFO)


def main():
    print("ClipForge local worker: polling jobs every 2 s")
    while True:
        # Failed jobs retry up to 3 attempts with growing backoff, like the Modal retries policy.
        job = db.one("select id from jobs where status='queued' or (status='failed' and attempts < 3 "
                     "and finished_at < now() - attempts * interval '10 seconds') order by created_at limit 1")
        if not job:
            time.sleep(2)
            continue
        try:
            pipeline.run(str(job["id"]))
        except Exception as e:
            print("job failed:", e)


if __name__ == "__main__":
    main()
