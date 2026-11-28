"""Find the facecam overlay (spec 6.1). Boxes are fractions of the frame [x, y, w, h]."""
import numpy as np

from workers.signals.gameplay import iter_frames


def classify(faces: list[tuple[float, float, float, float]], n_frames: int) -> dict:
    """faces: one (x, y, w, h) per frame where a face was found (fractions). Pure, tested."""
    if n_frames == 0 or len(faces) < 0.3 * n_frames:
        return {"type": "blur_fill"}
    arr = np.array(faces)
    med = np.median(arr, axis=0)
    spread = np.median(np.abs(arr[:, :2] - med[:2]), axis=0)
    if med[3] > 0.35:                    # face fills the frame: a full-cam stream
        return {"type": "cam_only", "cam_box": _expand(med, 2.2, 2.6)}
    if spread.max() > 0.08:              # face wanders: no fixed overlay we can trust
        return {"type": "blur_fill"}
    # shortcut: cam box = face box scaled to a typical webcam overlay; upgrade to edge-detected overlay rectangle.
    return {"type": "split", "cam_box": _expand(med, 3.2, 2.8), "game_box": [0.0, 0.0, 1.0, 1.0]}


def _expand(box, sx: float, sy: float) -> list[float]:
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    nw, nh = min(1.0, w * sx), min(1.0, h * sy)
    nx = min(max(0.0, cx - nw / 2), 1 - nw)
    ny = min(max(0.0, cy - nh / 2), 1 - nh)
    return [round(float(v), 4) for v in (nx, ny, nw, nh)]


def detect(proxy: str, start: float = 0, duration: float = 600) -> dict:
    """Sample one frame per 2 s over a stretch of the proxy and classify the layout."""
    import mediapipe as mp
    det = mp.solutions.face_detection.FaceDetection(model_selection=1, min_detection_confidence=0.6)
    faces, n = [], 0
    for _, f in iter_frames(proxy, fps=0.5, w=640, h=360, gray=False, ss=start, t=duration):
        n += 1
        r = det.process(np.ascontiguousarray(f))
        if r.detections:
            b = max(r.detections, key=lambda d: d.score[0]).location_data.relative_bounding_box
            faces.append((b.xmin, b.ymin, b.width, b.height))
    return classify(faces, n)
