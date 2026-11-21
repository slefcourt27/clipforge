import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def sample_vod(tmp_path_factory) -> Path:
    """2-minute 1280x720 test video: quiet tone with loud bursts at 40-46s and 90-96s."""
    out = tmp_path_factory.mktemp("vod") / "vod.mp4"
    loud = "if(between(t,40,46)+between(t,90,96),0.9,0.03)"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=120",
        "-f", "lavfi", "-i", f"aevalsrc='{loud}*sin(2*PI*440*t)':s=16000:d=120",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(out),
    ], check=True)
    return out


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("WHISPER_API_KEY", "")
    monkeypatch.chdir(tmp_path)  # ignore any developer .env
    from clipforge.config import get_settings
    return get_settings()
