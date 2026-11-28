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
    """Full quality for just one clip window, with a pad on both sides."""
    a, b = max(0.0, start - PAD_S), end + PAD_S
    return [YTDLP, "-q", "-f", f"bv*[height<={max_height}]+ba/b[height<={max_height}]",
            "--download-sections", f"*{a:.2f}-{b:.2f}", "--force-keyframes-at-cuts",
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
