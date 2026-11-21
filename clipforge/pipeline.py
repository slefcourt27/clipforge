"""End to end: VOD in, ranked vertical clips out."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

import numpy as np

from . import llm
from .candidates import FEATURES, build_candidates, non_overlapping, snap_to_speech
from .config import Settings, get_settings
from .layout import default_layout, detect_face_box
from .media import load_audio, probe
from .ranker import Ranker
from .render import render_clip, thumbnail
from .signals import excitement, loudness_db
from .store import Store
from .transcribe import transcribe

log = logging.getLogger(__name__)

MIN_LEN, MAX_LEN = 5.0, 180.0
MAX_CLIPS = 20


def learn(store: Store, settings: Settings) -> Ranker:
    """Refit the ranker from every rating so far and save it."""
    rated = store.rated()
    if rated:
        X = np.array([[r["features"].get(f, 0.0) for f in FEATURES] for r in rated])
        y = np.array([float(r["rating"]) for r in rated])
        ranker = Ranker.prior().fit(X, y)
    else:
        ranker = Ranker.prior()
    ranker.save(settings.ranker_path)
    return ranker


def run(
    video: Path,
    n_clips: int,
    clip_len: float,
    store: Store | None = None,
    settings: Settings | None = None,
    job_id: str | None = None,
    progress: Callable[[str], None] = lambda msg: None,
    seed: int | None = None,
) -> str:
    """Process a VOD and return the job id. Clips are written under data/jobs/<job_id>/."""
    settings = settings or get_settings()
    store = store or Store(settings.db_path)
    if not 1 <= n_clips <= MAX_CLIPS:
        raise ValueError(f"number of clips must be 1 to {MAX_CLIPS}")
    if not MIN_LEN <= clip_len <= MAX_LEN:
        raise ValueError(f"clip length must be {MIN_LEN:.0f} to {MAX_LEN:.0f} seconds")
    video = Path(video).resolve()
    job_id = job_id or store.new_job(str(video), n_clips, clip_len)
    out_dir = settings.data_dir / "jobs" / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        store.update_job(job_id, "analyzing")
        progress("Reading video")
        info = probe(video)
        if info.duration < MIN_LEN:
            raise ValueError("video is too short")

        progress("Measuring audio energy")
        excite = excitement(loudness_db(load_audio(video))) if info.has_audio else np.zeros(0)

        progress("Transcribing speech")
        segments = transcribe(video, info.duration, settings) if info.has_audio else []

        progress("Finding candidate moments")
        cands = build_candidates(excite, segments, info.duration, clip_len)
        ranker = learn(store, settings)
        prelim = ranker.expected(np.array([c.vector() for c in cands]))
        shortlist = non_overlapping(cands, prelim, k=min(len(cands), max(3 * n_clips, 12), 40), max_overlap=0.5)

        progress("Asking Claude to judge the best moments")
        used_llm = llm.judge(shortlist, store.rated(), settings)

        progress("Ranking with your past ratings")
        rng = np.random.default_rng(seed)
        X = np.array([c.vector() for c in shortlist])
        picked = non_overlapping(shortlist, ranker.sample_scores(X, rng), k=n_clips)
        picked = [snap_to_speech(c, segments) for c in picked]
        predicted = ranker.expected(np.array([c.vector() for c in picked]))

        progress("Finding the webcam")
        face = detect_face_box(video, info.duration, info.width, info.height)
        layout = default_layout(face, info.width, info.height)

        store.update_job(job_id, "rendering", info={
            "duration": info.duration, "width": info.width, "height": info.height,
            "has_audio": info.has_audio, "transcribed": bool(segments), "used_llm": used_llm,
            "face_found": face is not None, "ratings_so_far": ranker.n_ratings,
        })
        for rank, (c, p) in enumerate(sorted(zip(picked, predicted), key=lambda t: -t[1]), start=1):
            progress(f"Rendering clip {rank} of {len(picked)}")
            if not c.title:
                c.title = f"Moment at {int(c.start // 60)}:{int(c.start % 60):02d}"
            path = out_dir / f"clip_{rank:02d}.mp4"
            render_clip(video, c.start, c.end, layout, info.width, info.height, path, info.has_audio)
            thumb = thumbnail(path, out_dir / f"clip_{rank:02d}.jpg")
            store.add_clip(job_id, rank, c, layout, str(path), str(thumb), float(p))
        store.update_job(job_id, "done")
        progress("Done")
    except Exception as e:
        store.update_job(job_id, "error", error=str(e))
        raise
    return job_id


def rerender(clip_id: str, layout: dict, store: Store, settings: Settings) -> dict:
    """Re-render one clip with an edited layout (from the web editor)."""
    clip = store.clip(clip_id)
    if clip is None:
        raise KeyError(clip_id)
    job = store.job(clip["job_id"])
    info = job["info"]
    render_clip(Path(job["video"]), clip["start"], clip["end"], layout, info["width"], info["height"],
                Path(clip["path"]), info.get("has_audio", True))
    thumbnail(Path(clip["path"]), Path(clip["thumb"]))
    store.update_clip(clip_id, layout=layout)
    return store.clip(clip_id)
