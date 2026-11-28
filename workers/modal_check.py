"""Import every worker module inside the real Modal image (catches version clashes before a job does).
    npm run modal:check"""
import modal
from workers.modal_app import app, cpu

@app.function(image=cpu)
def import_all():
    import importlib, numpy, pyarrow, mediapipe  # noqa: F401
    mods = ["workers.pipeline", "workers.signals.audio", "workers.signals.gameplay", "workers.signals.speech",
            "workers.render.detect", "workers.render.compose", "workers.ingest.media", "workers.ingest.kick"]
    for m in mods:
        importlib.import_module(m)
    import io, pyarrow as pa, pyarrow.parquet as pq
    pq.write_table(pa.table({"x": numpy.zeros(3, dtype=numpy.float32)}), io.BytesIO())
    import subprocess
    filters = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return {"numpy": numpy.__version__, "pyarrow": pyarrow.__version__, "mediapipe": mediapipe.__version__,
            "rubberband": " rubberband " in filters, "subtitles": " subtitles " in filters}

@app.local_entrypoint()
def main():
    print("cpu image:", import_all.remote())
