import os
import shutil
import sys
from pathlib import Path

MODEL_BULK = os.environ.get("CLAUDE_MODEL_BULK", "claude-haiku-5-5")
MODEL_FINAL = os.environ.get("CLAUDE_MODEL_FINAL", "claude-sonnet-5-5")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
# ffprobe sits next to ffmpeg (replace only the file name: the folder may be "ffmpeg-full").
FFPROBE = str(Path(FFMPEG).with_name("ffprobe")) if os.sep in FFMPEG else "ffprobe"
# yt-dlp lives next to the interpreter when installed in a venv that isn't on PATH.
YTDLP = os.environ.get("YTDLP") or shutil.which("yt-dlp") or str(Path(sys.executable).parent / "yt-dlp")
FONTS_DIR = os.environ.get("FONTS_DIR", "/fonts")
WATERMARK = "Made with ClipForge"


def need(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"missing env var {name}")
    return v
