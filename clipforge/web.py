"""Web app: upload a VOD, watch clips, rate them, drag the layout and re-render.

Run:  uvicorn clipforge.web:app --reload   then open http://localhost:8000
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel

from .config import get_settings
from .pipeline import MAX_CLIPS, MAX_LEN, MIN_LEN, learn, rerender, run
from .store import Store

STATIC = Path(__file__).parent / "static"
settings = get_settings()
store = Store(settings.db_path)
progress: dict[str, str] = {}
_lock = threading.Lock()  # one rerender or rating write at a time on the shared SQLite connection

app = FastAPI(title="ClipForge")


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    html = (STATIC / "index.html").read_text()
    client = os.environ.get("ADSENSE_CLIENT", "")
    ads = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={client}" '
           f'crossorigin="anonymous"></script>') if client else ""
    return html.replace("<!--ADSENSE-->", ads).replace("__ADSENSE_CLIENT__", client)


@app.post("/api/jobs")
def create_job(file: UploadFile = File(...), n_clips: int = Form(5), clip_len: float = Form(45)) -> dict:
    if not 1 <= n_clips <= MAX_CLIPS:
        raise HTTPException(400, f"Number of clips must be 1 to {MAX_CLIPS}.")
    if not MIN_LEN <= clip_len <= MAX_LEN:
        raise HTTPException(400, f"Clip length must be {MIN_LEN:.0f} to {MAX_LEN:.0f} seconds.")
    uploads = settings.data_dir / "uploads"
    uploads.mkdir(exist_ok=True)
    suffix = Path(file.filename or "video.mp4").suffix.lower() or ".mp4"
    dest = uploads / f"{uuid.uuid4().hex[:12]}{suffix}"
    with dest.open("wb") as fh:
        shutil.copyfileobj(file.file, fh, length=16 * 1024 * 1024)
    job_id = store.new_job(str(dest), n_clips, clip_len)
    progress[job_id] = "Queued"

    def work() -> None:
        try:
            run(dest, n_clips, clip_len, Store(settings.db_path), settings, job_id=job_id,
                progress=lambda m: progress.__setitem__(job_id, m))
        except Exception as e:  # stored on the job by run()
            progress[job_id] = f"Failed: {e}"

    threading.Thread(target=work, daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = store.job(job_id)
    if job is None:
        raise HTTPException(404, "No such job.")
    clips = [_public(c) for c in store.clips(job_id)]
    return {"id": job_id, "status": job["status"], "error": job["error"], "info": job["info"],
            "progress": progress.get(job_id, job["status"]), "clips": clips}


@app.get("/api/jobs/{job_id}/frame")
def job_frame(job_id: str, t: float = 0) -> Response:
    """A full-size still from the source video, for the layout editor."""
    job = store.job(job_id)
    if job is None:
        raise HTTPException(404, "No such job.")
    jpg = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t, 0):.2f}", "-i", job["video"],
                          "-frames:v", "1", "-f", "image2", "-vcodec", "mjpeg", "-q:v", "4", "-"],
                         capture_output=True).stdout
    if not jpg:
        raise HTTPException(500, "Could not read a frame.")
    return Response(jpg, media_type="image/jpeg")


@app.get("/api/clips/{clip_id}/video")
def clip_video(clip_id: str) -> FileResponse:
    return FileResponse(_clip(clip_id)["path"], media_type="video/mp4")


@app.get("/api/clips/{clip_id}/thumb")
def clip_thumb(clip_id: str) -> FileResponse:
    return FileResponse(_clip(clip_id)["thumb"], media_type="image/jpeg")


class Vote(BaseModel):
    vote: str  # "up" or "down"


@app.post("/api/clips/{clip_id}/rate")
def rate(clip_id: str, body: Vote) -> dict:
    _clip(clip_id)
    if body.vote not in ("up", "down"):
        raise HTTPException(400, "Vote must be up or down.")
    with _lock:
        store.rate(clip_id, 1 if body.vote == "up" else -1)
        ranker = learn(store, settings)
    return {"ok": True, "ratings": ranker.n_ratings, "weights": ranker.weights()}


class Box(BaseModel):
    x: float
    y: float
    w: float
    h: float


class Layout(BaseModel):
    mode: str
    split: float
    webcam: Box | None = None
    content: Box


@app.post("/api/clips/{clip_id}/layout")
def set_layout(clip_id: str, layout: Layout) -> dict:
    _clip(clip_id)
    lay = layout.model_dump()
    if lay["mode"] not in ("split", "single") or not 0.15 <= lay["split"] <= 0.6:
        raise HTTPException(400, "Bad layout.")
    if lay["mode"] == "split" and lay["webcam"] is None:
        raise HTTPException(400, "Split layout needs a webcam box.")
    for box in filter(None, (lay["webcam"], lay["content"])):
        if box["w"] <= 0.01 or box["h"] <= 0.01:
            raise HTTPException(400, "Box is too small.")
        box["x"], box["y"] = min(max(box["x"], 0), 1 - box["w"]), min(max(box["y"], 0), 1 - box["h"])
    with _lock:
        clip = rerender(clip_id, lay, store, settings)
    return _public(clip)


@app.get("/api/ranker")
def ranker_state() -> dict:
    ranker = learn(store, settings)
    return {"ratings": ranker.n_ratings, "weights": ranker.weights()}


def _clip(clip_id: str) -> dict:
    clip = store.clip(clip_id)
    if clip is None:
        raise HTTPException(404, "No such clip.")
    return clip


def _public(c: dict) -> dict:
    return {k: c[k] for k in ("id", "rank", "start", "end", "title", "reason", "layout",
                              "predicted", "rating", "transcript")} | {
        "video": f"/api/clips/{c['id']}/video", "thumb": f"/api/clips/{c['id']}/thumb"}
