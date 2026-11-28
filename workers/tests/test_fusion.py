import numpy as np
import pytest

from workers.fusion.score import fuse
from workers.fusion.windows import build_window, peak_pick
from workers.signals import chat


def test_audio_only_is_demoted():
    n = 100
    audio_only = {"audio": {"audio_events": np.r_[np.zeros(50), 1.0, np.zeros(49)]}}
    raw, fams, active = fuse(audio_only, n)
    assert active[50] == 1
    assert raw[50] == pytest.approx(0.2 * 1.0 * 0.3)


def test_two_families_win_over_one():
    n = 200
    spike = np.zeros(n)
    spike[150] = 1.0
    feats = {
        "audio": {"audio_events": spike.copy()},
        "chat": {"native_clip_density": np.roll(spike, -100)},          # chat-only at 50
        "gameplay": {"hud_events": spike.copy()},                       # gameplay + audio at 150
    }
    raw, _, active = fuse(feats, n)
    assert active[150] == 2 and active[50] == 1
    assert peak_pick(raw, top=1) == [150]


def test_loudness_alone_never_activates_audio():
    n = 10
    raw, fams, active = fuse({"audio": {"loudness": np.full(n, 9.0)}}, n)
    assert (fams["audio"] <= 0.5).all() and (active == 0).all()


def test_peak_pick_min_separation():
    raw = np.zeros(300)
    raw[[100, 120, 200]] = [1.0, 0.9, 0.8]
    assert peak_pick(raw, min_sep=45) == [100, 200]


def test_window_snaps_to_sentence_and_respects_bounds():
    raw = np.zeros(600)
    raw[300:305] = 1.0
    w = build_window(raw, 300, sentence_starts=[270, 285, 295], sentence_ends=[311, 330])
    assert w.start == 285                     # latest sentence start 8-20 s before the peak
    assert w.end == 311                       # first sentence end 2-6 s after the reaction
    assert 15 <= w.end - w.start <= 60


def test_window_length_clamped():
    raw = np.zeros(100)
    raw[5] = 1
    w = build_window(raw, 5)
    assert w.start == 0 and w.end - w.start >= 15


def test_rolling_z_spike():
    x = np.ones(400)
    x[350] = 20
    z = chat.rolling_z(x)
    assert z[350] > 10 and abs(z[200]) < 1


def test_chat_features_and_lag():
    msgs = [{"t_offset_sec": 105 + i * 0.1, "user_id": f"u{i}", "text": "KEKW clip it"} for i in range(40)]
    msgs += [{"t_offset_sec": float(t), "user_id": "x", "text": "hi"} for t in range(0, 400, 7)]
    f = chat.features(msgs, [(98, 110)], 400, lag=5)
    peak = int(np.argmax(f["chat_rate"]))
    assert 98 <= peak <= 104          # shifted back ~5 s from 105-109
    assert f["clip_requests"].max() > 0
    assert f["native_clip_density"][100] == 0.5
    # emote token matching: "L" must not fire on "LUL"
    assert chat.emote_classes([{"t_offset_sec": 1, "text": "LUL"}], 0, 2)["fail"] == 0


def test_estimate_lag():
    rng = np.random.default_rng(0)
    audio = rng.random(2000)
    chat_rate = np.roll(audio, 7) + rng.random(2000) * 0.1
    assert chat.estimate_lag(chat_rate, audio) == 7
