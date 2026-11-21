"""Where the webcam and the content sit in the source frame.

A layout is stored in normalized coordinates (0-1 of source width/height) so the
web editor can drag the boxes and re-render:

    {"mode": "split", "split": 0.35,
     "webcam": {"x":..,"y":..,"w":..,"h":..},
     "content": {"x":..,"y":..,"w":..,"h":..}}

mode "single" means one full-height 9:16 crop (no face found).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

OUT_W, OUT_H = 1080, 1920
DEFAULT_SPLIT = 0.35  # share of the output height given to the webcam


def _frame_at(video: Path, t: float, width: int, height: int) -> np.ndarray | None:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True,
    ).stdout
    if len(raw) != width * height * 3:
        return None
    return np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3)


def detect_face_box(video: Path, duration: float, width: int, height: int, samples: int = 24):
    """Median face box (pixels) over frames sampled across the video, or None."""
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    boxes = []
    for t in np.linspace(duration * 0.02, duration * 0.98, samples):
        frame = _frame_at(video, float(t), width, height)
        if frame is None:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6,
                                         minSize=(max(24, width // 40), max(24, width // 40)))
        if len(faces):
            boxes.append(max(faces, key=lambda f: f[2] * f[3]))
    if len(boxes) < max(2, samples // 6):
        return None  # a face in only a frame or two is probably a false hit
    return tuple(float(v) for v in np.median(np.array(boxes), axis=0))


def _fit_box(cx: float, cy: float, w: float, h: float, aspect: float, W: int, H: int):
    """Grow (w,h) to the target aspect around (cx,cy) and clamp inside the frame."""
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    if w > W:
        w, h = W, W / aspect
    if h > H:
        h, w = H, H * aspect
    x = min(max(cx - w / 2, 0), W - w)
    y = min(max(cy - h / 2, 0), H - h)
    return {"x": x / W, "y": y / H, "w": w / W, "h": h / H}


def default_layout(face, width: int, height: int, split: float = DEFAULT_SPLIT) -> dict:
    top_h, bot_h = OUT_H * split, OUT_H * (1 - split)
    if face is None:
        content = _fit_box(width / 2, height / 2, 1, height, OUT_W / OUT_H, width, height)
        return {"mode": "single", "split": split, "webcam": None, "content": content}
    fx, fy, fw, fh = face
    webcam = _fit_box(fx + fw / 2, fy + fh / 2, fw * 2.6, fh * 2.2, OUT_W / top_h, width, height)
    content = _fit_box(width / 2, height / 2, 1, height, OUT_W / bot_h, width, height)
    return {"mode": "split", "split": split, "webcam": webcam, "content": content}


def to_pixels(box: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """Normalized box to even-sized integer pixel crop (x, y, w, h)."""
    w = max(2, int(round(box["w"] * width)) // 2 * 2)
    h = max(2, int(round(box["h"] * height)) // 2 * 2)
    x = min(max(0, int(round(box["x"] * width))), width - w)
    y = min(max(0, int(round(box["y"] * height))), height - h)
    return x, y, w, h
