"""Render one vertical 9:16 clip with ffmpeg."""

from __future__ import annotations

import subprocess
from pathlib import Path

from .layout import OUT_H, OUT_W, to_pixels


def _cover(crop: tuple[int, int, int, int], out_w: int, out_h: int) -> str:
    """Crop the box, then scale to fill out_w x out_h, trimming any aspect mismatch."""
    x, y, w, h = crop
    return (f"crop={w}:{h}:{x}:{y},scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
            f"crop={out_w}:{out_h},setsar=1")


def filter_graph(layout: dict, width: int, height: int) -> str:
    content = to_pixels(layout["content"], width, height)
    if layout["mode"] != "split" or not layout.get("webcam"):
        return f"[0:v]{_cover(content, OUT_W, OUT_H)}[v]"
    top_h = int(round(OUT_H * layout["split"])) // 2 * 2
    bot_h = OUT_H - top_h
    webcam = to_pixels(layout["webcam"], width, height)
    return (f"[0:v]split=2[a][b];"
            f"[a]{_cover(webcam, OUT_W, top_h)}[top];"
            f"[b]{_cover(content, OUT_W, bot_h)}[bot];"
            f"[top][bot]vstack=inputs=2[v]")


def render_clip(video: Path, start: float, end: float, layout: dict, width: int, height: int,
                out: Path, has_audio: bool = True) -> Path:
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
           "-i", str(video), "-filter_complex", filter_graph(layout, width, height), "-map", "[v]"]
    if has_audio:
        cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def thumbnail(clip: Path, out: Path) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", str(clip), "-frames:v", "1",
                    "-vf", "scale=270:-2", str(out)], check=True, capture_output=True)
    return out
