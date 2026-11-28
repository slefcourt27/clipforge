"""Modal deployment: `modal deploy workers/modal_app.py` from the repo root."""
import os
import time

import modal

app = modal.App("clipforge")
secrets = [modal.Secret.from_name("clipforge-env")]

base = (
    modal.Image.debian_slim(python_version="3.11")
    # Debian's ffmpeg is built with libass and librubberband.
    .apt_install("ffmpeg", "curl", "fontconfig", "libgl1", "libglib2.0-0")
    # uv resolves this set quickly; plain fastapi is enough for the asgi endpoint (the [standard] extra
    # drags in CLI tooling that made pip's resolver give up). mediapipe 0.10.14 needs numpy < 2,
    # and pyarrow 18+ needs numpy 2.
    .uv_pip_install("numpy<2", "pyyaml", "httpx", "psycopg[binary]", "boto3", "anthropic", "pyarrow<18", "yt-dlp",
                    "mediapipe==0.10.14", "fastapi")
    .add_local_file("infra/fonts.sh", "/root/fonts.sh", copy=True)
    .run_commands("bash /root/fonts.sh /fonts")
    .env({"FONTS_DIR": "/fonts", "PYTHONPATH": "/root"})
)
gpu_image = (
    base.uv_pip_install("torch", "torchaudio", "librosa", "panns-inference", "paddlepaddle-gpu", "paddleocr<3")
    # panns_inference fetches these with wget on first import (not installed); bake them in instead.
    .run_commands(
        "mkdir -p /root/panns_data",
        "curl -fsSL -o /root/panns_data/class_labels_indices.csv "
        "https://storage.googleapis.com/us_audioset/youtube_corpus/v1/csv/class_labels_indices.csv",
        "curl -fsSL -o /root/panns_data/Cnn14_DecisionLevelMax.pth "
        "'https://zenodo.org/record/3987831/files/Cnn14_DecisionLevelMax_mAP%3D0.385.pth?download=1'",
    )
)


def _src(img):
    return img.add_local_dir("workers", "/root/workers").add_local_dir("packages/shared/presets", "/root/packages/shared/presets")


cpu, gpu = _src(base), _src(gpu_image)


@app.cls(image=gpu, gpu="T4", secrets=secrets, timeout=3 * 3600, scaledown_window=60)
class GPU:
    @modal.method()
    def audio_events(self, r2_audio_key: str, n: int) -> dict:
        import subprocess
        import tempfile
        from workers import storage
        from workers.signals import audio
        with tempfile.TemporaryDirectory() as d:
            storage.download(r2_audio_key, f"{d}/a.opus")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f"{d}/a.opus", "-ac", "1", "-ar", "32000", f"{d}/a.wav"], check=True)
            return {k: v.tolist() for k, v in audio.audio_events(f"{d}/a.wav", n, device="cuda").items()}

    @modal.method()
    def hud_events(self, r2_proxy_key: str, seconds: list[int], regions: list, terms: list, n: int):
        import tempfile
        from workers import storage
        from workers.signals import gameplay
        with tempfile.TemporaryDirectory() as d:
            storage.download(r2_proxy_key, f"{d}/p.mp4")
            arr, hits = gameplay.hud_events(f"{d}/p.mp4", seconds, regions, terms, n)
            return arr.tolist(), hits


class _RemoteGPU:
    def audio_events(self, key, n):
        return GPU().audio_events.remote(key, n)

    def hud_events(self, key, secs, regions, terms, n):
        return GPU().hud_events.remote(key, secs, regions, terms, n) if secs and regions else None


@app.function(image=cpu, cpu=8, memory=16384, secrets=secrets, timeout=3 * 3600,
              retries=modal.Retries(max_retries=3, backoff_coefficient=2.0, initial_delay=10.0))
def run_job(job_id: str):
    from workers import db, pipeline
    t0 = time.time()
    pipeline.run(job_id, gpu=_RemoteGPU())
    db.run("update jobs set cost_usd = coalesce(cost_usd,0) + %s where id=%s",
           (time.time() - t0) * pipeline.MODAL_USD_PER_CPU_S, job_id)


@app.function(image=cpu, secrets=secrets)
@modal.asgi_app()
def web():
    """POST /enqueue {job_id} with `Authorization: Bearer $WORKER_SHARED_SECRET`. The web app is the only caller."""
    from fastapi import FastAPI, Header, HTTPException
    api = FastAPI()

    @api.post("/enqueue")
    def _enqueue(body: dict, authorization: str = Header("")):
        if authorization != f"Bearer {os.environ['WORKER_SHARED_SECRET']}":
            raise HTTPException(401)
        run_job.spawn(str(body["job_id"]))
        return {"ok": True}

    return api


# Weekly trends (workers/trends) are post-MVP: add back a Cron("0 6 * * 1") function that enqueues "trends".


@app.function(image=cpu, secrets=secrets, schedule=modal.Cron("0 3 * * *"), timeout=3600)
def daily_cleanup():
    from workers import db, pipeline
    pipeline.run(db.enqueue("cleanup", {}))
