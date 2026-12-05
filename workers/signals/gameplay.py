"""Gameplay-family features (spec 5.2 D) from the 360p proxy."""
import subprocess

import numpy as np

from workers.env import FFMPEG, MODEL_FINAL
from workers.llm import Cost, CreditExhausted, json_call
from workers.signals.chat import rolling_z

FW, FH = 160, 90


def iter_frames(proxy: str, fps: float = 2, w: int = FW, h: int = FH, gray: bool = True, ss: float = 0, t: float | None = None):
    """Yields (time_s, frame ndarray) decoded by ffmpeg, streamed."""
    fmt, ch = ("gray", 1) if gray else ("rgb24", 3)
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", str(ss), "-i", proxy]
    if t:
        cmd += ["-t", str(t)]
    cmd += ["-vf", f"fps={fps},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", fmt, "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size, i = w * h * ch, 0
    while len(b := p.stdout.read(size)) == size:
        f = np.frombuffer(b, np.uint8)
        yield ss + i / fps, f.reshape(h, w, ch) if ch == 3 else f.reshape(h, w)
        i += 1
    p.wait()


def motion_and_cuts(proxy: str, n: int, fps: float = 2) -> dict[str, np.ndarray]:
    # shortcut: frame-difference energy and diff-spike cuts instead of optical flow + PySceneDetect;
    # upgrade if eval shows motion misses (e.g. HUD-heavy games).
    energy, cuts, diffs, prev = np.zeros(n), np.zeros(n), [], None
    for t, f in iter_frames(proxy, fps):
        f = f.astype(np.int16)
        if prev is not None and int(t) < n:
            d = float(np.mean(np.abs(f - prev)))
            energy[int(t)] = max(energy[int(t)], d)
            diffs.append((int(t), d))
        prev = f
    if diffs:
        med = np.median([d for _, d in diffs]) or 1
        for s, d in diffs:
            if d > 4 * med and d > 25:
                cuts[s] = 1
    cut_rate = np.convolve(cuts, np.ones(10), mode="same")
    return {"motion_energy": rolling_z(energy), "scene_cut_rate": rolling_z(cut_rate), "_cuts": cuts}


def hud_events(proxy: str, seconds: list[int], regions: list[dict], terms: list[str], n: int) -> tuple[np.ndarray, dict]:
    """OCR configured HUD regions at the given seconds only (pre-filtered to bound cost). GPU worker."""
    out, hits = np.zeros(n), {}
    if not regions or not terms or not seconds:
        return out, hits
    from paddleocr import PaddleOCR
    ocr = PaddleOCR(lang="en", show_log=False, use_angle_cls=False)
    want = [t.upper() for t in terms]
    for s in sorted(set(seconds)):
        for _, frame in iter_frames(proxy, fps=1, w=1280, h=720, gray=False, ss=s, t=1):
            H, W = frame.shape[:2]
            for reg in regions:
                x, y, w, h = reg["box"]
                crop = frame[int(y * H):int((y + h) * H), int(x * W):int((x + w) * W)]
                res = ocr.ocr(crop, cls=False) or []
                text = " ".join(line[1][0] for page in res if page for line in page).upper()
                found = [t for t in want if t in text]
                if found:
                    out[max(0, s - 1):min(n, s + 2)] = 1.0
                    hits.setdefault(s, []).extend(found)
    return out, hits


def face_reaction(proxy: str, cam_box: list[float] | None, n: int, fps: float = 1) -> np.ndarray:
    """Mouth-open ratio + head-motion spikes on the facecam crop (MediaPipe face mesh)."""
    import mediapipe as mp
    mesh = mp.solutions.face_mesh.FaceMesh(static_image_mode=False, max_num_faces=1)
    mouth, head, prev_nose = np.zeros(n), np.zeros(n), None
    for t, f in iter_frames(proxy, fps, w=640, h=360, gray=False):
        if cam_box:
            x, y, w, h = cam_box
            f = f[int(y * 360):int((y + h) * 360), int(x * 640):int((x + w) * 640)]
        res = mesh.process(np.ascontiguousarray(f))
        s = int(t)
        if s >= n or not res.multi_face_landmarks:
            continue
        lm = res.multi_face_landmarks[0].landmark
        mouth[s] = abs(lm[13].y - lm[14].y) / (abs(lm[10].y - lm[152].y) or 1)
        nose = np.array([lm[1].x, lm[1].y])
        if prev_nose is not None:
            head[s] = float(np.linalg.norm(nose - prev_nose))
        prev_nose = nose
    return np.maximum(rolling_z(mouth), rolling_z(head))


VISION_SYSTEM = """You look at frames from a livestream moment (in order) and judge short-form clip potential.
Reply with JSON only: {"what":"one sentence","exciting":0-1,"funny":0-1,"clutch":0-1,"game_event":"string or null"}"""


def grab_frames(proxy: str, start: float, end: float, k: int = 5) -> list[bytes]:
    out = []
    for t in np.linspace(start, end, k + 2)[1:-1]:
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", proxy,
                            "-frames:v", "1", "-vf", "scale=640:-2", "-f", "image2", "-c:v", "mjpeg", "-"],
                           capture_output=True)
        if r.stdout:
            out.append(r.stdout)
    return out


def vision_check(proxy: str, start: float, end: float, game: str, cost: Cost) -> dict:
    frames = grab_frames(proxy, start, end)
    if not frames:
        return {}
    try:
        return json_call(MODEL_FINAL, VISION_SYSTEM, f"Game: {game}. What is happening?", images=frames,
                         max_tokens=300, cost=cost)
    except CreditExhausted:
        raise
    except Exception as e:
        return {"error": str(e)}
