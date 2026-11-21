import json
import subprocess
from pathlib import Path

import numpy as np

from clipforge.candidates import FEATURES
from clipforge.layout import default_layout
from clipforge.pipeline import learn, rerender, run
from clipforge.ranker import Ranker
from clipforge.store import Store


def _dims(path: Path) -> tuple[int, int, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(path)],
                         check=True, capture_output=True, text=True).stdout
    d = json.loads(out)
    return d["streams"][0]["width"], d["streams"][0]["height"], float(d["format"]["duration"])


def test_pipeline_finds_loud_moments_and_renders_vertical(sample_vod, settings):
    store = Store(settings.db_path)
    job_id = run(sample_vod, n_clips=2, clip_len=10, store=store, settings=settings, seed=0)
    clips = store.clips(job_id)
    assert store.job(job_id)["status"] == "done"
    assert len(clips) == 2
    for c in clips:
        w, h, dur = _dims(Path(c["path"]))
        assert (w, h) == (1080, 1920)
        assert abs(dur - 10) < 0.6
        assert Path(c["thumb"]).exists()
    # Each loud burst should be covered by one of the clips.
    for burst in (40, 90):
        assert any(c["start"] <= burst + 3 and c["end"] >= burst + 3 for c in clips), clips


def test_rating_and_rerender(sample_vod, settings):
    store = Store(settings.db_path)
    job_id = run(sample_vod, n_clips=1, clip_len=8, store=store, settings=settings, seed=1)
    clip = store.clips(job_id)[0]
    store.rate(clip["id"], 1)
    assert learn(store, settings).n_ratings == 1

    split = default_layout((100.0, 80.0, 120.0, 120.0), 1280, 720)
    assert split["mode"] == "split"
    updated = rerender(clip["id"], split, store, settings)
    assert updated["layout"]["mode"] == "split"
    assert _dims(Path(updated["path"]))[:2] == (1080, 1920)


def test_ranker_learns_preference():
    """If the user always likes clips with lots of speech, that weight should rise."""
    rng = np.random.default_rng(0)
    i = FEATURES.index("speech_rate")
    X = rng.uniform(0, 1, size=(80, len(FEATURES)))
    y = (X[:, i] > 0.5).astype(float)
    prior = Ranker.prior()
    fitted = prior.fit(X, y)
    assert fitted.mean[1 + i] > prior.mean[1 + i] + 1.0
    # More data means less uncertainty, so less exploration.
    assert np.trace(fitted.cov) < np.trace(prior.cov)


def test_layout_without_face_is_single_crop():
    lay = default_layout(None, 1920, 1080)
    assert lay["mode"] == "single"
    assert abs(lay["content"]["h"] - 1.0) < 1e-9
