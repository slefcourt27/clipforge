"""Dead-air removal (spec 6.3.1): drop silences > 0.6 s when chat and gameplay are also quiet."""
import re
import subprocess

from workers.env import FFMPEG

SIL_RE = re.compile(r"silence_(start|end): (-?[\d.]+)")


def parse_silencedetect(stderr: str) -> list[tuple[float, float]]:
    out, start = [], None
    for kind, t in SIL_RE.findall(stderr):
        if kind == "start":
            start = float(t)
        elif start is not None:
            out.append((max(0.0, start), float(t)))
            start = None
    return out


def silences(path: str, ss: float, dur: float, min_s: float = 0.6) -> list[tuple[float, float]]:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-ss", str(ss), "-t", str(dur), "-i", path,
                        "-af", f"silencedetect=noise=-38dB:d={min_s}", "-f", "null", "-"], capture_output=True, text=True)
    return parse_silencedetect(r.stderr)


def cuts(sil: list[tuple[float, float]], quiet, peak_local: float, keep: float = 0.15) -> list[dict]:
    """sil: clip-local silences. quiet(t) -> True when chat+gameplay are quiet at clip-local t.
    Keeps a short breath at each edge and never cuts within 2 s of the peak."""
    out = []
    for a, b in sil:
        a2, b2 = a + keep, b - keep
        if b2 - a2 < 0.3 or (a2 - 2 < peak_local < b2 + 2):
            continue
        if all(quiet(t) for t in (a2, (a2 + b2) / 2, b2)):
            out.append({"from": round(a2, 3), "to": round(b2, 3)})
    return out
