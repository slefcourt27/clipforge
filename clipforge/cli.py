"""Command line: python -m clipforge clip VIDEO --clips 5 --length 45"""

from __future__ import annotations

import argparse
import logging

from .config import get_settings
from .pipeline import learn, run
from .store import Store


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="clipforge", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("clip", help="cut a VOD into vertical clips")
    c.add_argument("video")
    c.add_argument("--clips", type=int, default=5, help="how many clips (1-20)")
    c.add_argument("--length", type=float, default=45, help="seconds per clip (5-180)")

    r = sub.add_parser("rate", help="thumbs up or down on a clip")
    r.add_argument("clip_id")
    r.add_argument("vote", choices=["up", "down"])

    sub.add_parser("weights", help="show what the ranker has learned")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = get_settings()
    store = Store(settings.db_path)

    if args.cmd == "clip":
        job_id = run(args.video, args.clips, args.length, store, settings, progress=print)
        job = store.job(job_id)
        print(f"\nJob {job_id}: {job['info']}")
        for clip in store.clips(job_id):
            print(f"  [{clip['id']}] #{clip['rank']} {clip['start']:.0f}s-{clip['end']:.0f}s "
                  f"p(up)={clip['predicted']:.2f}  {clip['title']}\n      {clip['path']}")
        print("\nRate a clip: python -m clipforge rate <clip_id> up|down")
    elif args.cmd == "rate":
        if store.clip(args.clip_id) is None:
            raise SystemExit(f"no clip {args.clip_id}")
        store.rate(args.clip_id, 1 if args.vote == "up" else -1)
        ranker = learn(store, settings)
        print(f"Saved. The ranker has learned from {ranker.n_ratings} ratings.")
    elif args.cmd == "weights":
        ranker = learn(store, settings)
        print(f"Ratings: {ranker.n_ratings}")
        for name, w in ranker.weights().items():
            print(f"  {name:12s} {w:+.2f}")
