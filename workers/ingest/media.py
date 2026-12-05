"""yt-dlp + ffmpeg downloads. Never pull the full VOD at full quality (spec 4)."""
import subprocess

from workers.env import FFMPEG, FFPROBE, YTDLP

PAD_S = 5.0


def _run(cmd: list[str]):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {r.stderr[-1500:]}")
    return r


def download_audio(url: str, out_wav: str):
    """bestaudio -> 16 kHz mono WAV for analysis."""
    tmp = out_wav + ".src"
    _run([YTDLP, "-q", "-f", "bestaudio/worst", "-o", tmp, url])
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", tmp, "-vn", "-ac", "1", "-ar", "16000", out_wav])


def download_proxy(url: str, out_mp4: str):
    """~360p proxy for gameplay/face analysis and browser preview."""
    _run([YTDLP, "-q", "-f", "worstvideo[height>=360]+worstaudio/worst[height>=360]/worst",
          "--merge-output-format", "mp4", "-o", out_mp4, url])


def section_cmd(url: str, start: float, end: float, out_mp4: str, max_height: int = 1080) -> list[str]:
    """Full quality for just one clip window, with a pad on both sides.

    Stream copy, no re-encode: `--force-keyframes-at-cuts` made yt-dlp re-encode the whole window with
    x264's slow default preset before the real render even started. The renderer trims frame-accurately
    itself, and ffmpeg's stream copy keeps the seek point at t=0 (MP4 edit list), so src_offset still holds."""
    a, b = max(0.0, start - PAD_S), end + PAD_S
    return [YTDLP, "-q", "-f", f"bv*[height<={max_height}]+ba/b[height<={max_height}]",
            "--download-sections", f"*{a:.2f}-{b:.2f}",
            "--merge-output-format", "mp4", "-o", out_mp4, url]


def download_section(url: str, start: float, end: float, out_mp4: str, max_height: int = 1080) -> float:
    """Returns src_offset: source-local time (relative to `start`) where the file begins."""
    _run(section_cmd(url, start, end, out_mp4, max_height))
    return -min(PAD_S, start)


def probe_fps(path: str) -> float:
    r = _run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
              "-of", "csv=p=0", path])
    n, d = r.stdout.strip().split("/")
    return float(n) / float(d or 1)


# ---- Uploaded files (already in R2): ffmpeg instead of yt-dlp. `src` may be a local path or a signed URL.

def probe_duration(src: str) -> float:
    r = _run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src])
    return float(r.stdout.strip())


def upload_audio(src: str, out_wav: str):
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", out_wav])


def upload_proxy(src: str, out_mp4: str):
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-vf", "scale=-2:360", "-c:v", "libx264",
          "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", out_mp4])


def cut_section(src: str, start: float, end: float, out_mp4: str, max_height: int = 1080) -> float:
    """Exact (re-encoded) cut of one clip window plus pad; returns src_offset like download_section.
    It is only an intermediate for the render, so encode it fast at high quality (ultrafast, crf 14)."""
    a = max(0.0, start - PAD_S)
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{a:.3f}", "-i", src, "-t", f"{end + PAD_S - a:.3f}",
          "-vf", f"scale=-2:'min({max_height},ih)'", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "14",
          "-c:a", "aac", "-b:a", "192k", out_mp4])
    return -(start - a)
