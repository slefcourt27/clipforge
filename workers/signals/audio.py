"""Audio-family features (spec 5.2 B). Loudness is weak on its own; fusion enforces that."""
import re
import subprocess
import wave

import numpy as np

from workers.env import FFMPEG
from workers.signals.chat import rolling_z

EBUR_RE = re.compile(r"t:\s*([\d.]+).*?S:\s*(-?[\d.]+|-inf)")

# AudioSet class names (PANNs CNN14 label set) -> our event classes.
EVENT_CLASSES = {
    "laughter": ["Laughter", "Giggle", "Belly laugh", "Chuckle, chortle", "Baby laughter"],
    "scream": ["Screaming", "Shout", "Yell", "Battle cry"],
    "cheer": ["Cheering", "Applause", "Crowd", "Hubbub, speech noise, speech babble"],
    "gasp": ["Gasp"],
    "gunshot": ["Gunshot, gunfire", "Machine gun", "Fusillade"],
    "explosion": ["Explosion", "Boom", "Burst, pop"],
    "siren": ["Siren", "Police car (siren)"],
}


def parse_ebur128(stderr: str, n: int) -> np.ndarray:
    """Short-term loudness (LUFS) per second from ffmpeg ebur128 framelog output."""
    out = np.full(n, -70.0)
    for m in EBUR_RE.finditer(stderr):
        i, s = int(float(m.group(1))), m.group(2)
        if i < n and s != "-inf":
            out[i] = max(out[i], float(s))
    return out


def loudness(wav_path: str, n: int) -> np.ndarray:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", wav_path, "-af", "ebur128=framelog=verbose",
                        "-f", "null", "-"], capture_output=True, text=True)
    return rolling_z(parse_ebur128(r.stderr, n))


def rms_db_per_second(wav_path: str) -> np.ndarray:
    """Streams a 16-bit mono WAV in 1 s blocks (a 12 h VOD never sits in memory)."""
    out = []
    with wave.open(wav_path) as w:
        sr = w.getframerate()
        while b := w.readframes(sr):
            x = np.frombuffer(b, dtype=np.int16).astype(np.float32) / 32768
            out.append(20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-6))
    return np.array(out)


def voice_energy_delta(rms_db: np.ndarray) -> np.ndarray:
    # shortcut: energy jump vs the streamer's own rolling baseline, no pitch tracking;
    # upgrade to VAD + librosa.pyin pitch delta if eval shows false hits from game sound.
    base = np.convolve(rms_db, np.ones(10) / 10, mode="full")[:len(rms_db)]
    return rolling_z(np.maximum(0, rms_db - np.roll(base, 1)))


def audio_events(wav_path: str, n: int, device: str = "cuda") -> dict[str, np.ndarray]:
    """PANNs CNN14 sound-event detection, per-second class probabilities. GPU worker only."""
    import librosa
    from panns_inference import SoundEventDetection, labels

    sed = SoundEventDetection(checkpoint_path=None, device=device)
    idx = {cls: [labels.index(l) for l in names if l in labels] for cls, names in EVENT_CLASSES.items()}
    out = {cls: np.zeros(n) for cls in EVENT_CLASSES}
    chunk_s = 600
    for off in range(0, n, chunk_s):
        y, _ = librosa.load(wav_path, sr=32000, mono=True, offset=off, duration=chunk_s)
        if len(y) == 0:
            break
        frames = sed.inference(y[None, :])[0]          # (frames, 527), 100 frames per second
        per_s = frames[: len(frames) // 100 * 100].reshape(-1, 100, frames.shape[1]).max(axis=1)
        for cls, ids in idx.items():
            vals = per_s[:, ids].max(axis=1)[: max(0, n - off)]
            out[cls][off:off + len(vals)] = vals
    return out
