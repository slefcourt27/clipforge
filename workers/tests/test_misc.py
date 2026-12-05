import numpy as np

from workers.ingest.urls import parse
from workers.render.deadair import cuts, parse_silencedetect
from workers.render.detect import classify
from workers.trends import analyze


def test_parse_vod_urls():
    assert parse("https://www.twitch.tv/videos/2245123456?t=1h") == ("twitch", "2245123456", None)
    u = "kick.com/SomeOne/videos/0f1e2d3c-4b5a-6978-8091-a2b3c4d5e6f7"
    assert parse(u) == ("kick", "0f1e2d3c-4b5a-6978-8091-a2b3c4d5e6f7", "someone")
    assert parse("https://youtube.com/watch?v=x") is None


def test_layout_classify():
    assert classify([], 10)["type"] == "blur_fill"
    corner = [(0.8, 0.05, 0.06, 0.1)] * 10
    r = classify(corner, 10)
    assert r["type"] == "split" and all(0 <= v <= 1 for v in r["cam_box"])
    assert classify([(0.3, 0.2, 0.4, 0.5)] * 10, 10)["type"] == "cam_only"


def test_deadair():
    sil = parse_silencedetect("silence_start: 3.0\nsilence_end: 5.0 | dur 2\nsilence_start: 9.5\nsilence_end: 10.4")
    assert sil == [(3.0, 5.0), (9.5, 10.4)]
    out = cuts(sil, lambda t: True, peak_local=20)
    assert out == [{"from": 3.15, "to": 4.85}, {"from": 9.65, "to": 10.25}]
    assert cuts(sil, lambda t: True, peak_local=4) == [{"from": 9.65, "to": 10.25}]  # never near the peak
    assert cuts(sil, lambda t: False, peak_local=20) == []                          # chat/gameplay busy


def test_hook_patterns():
    assert analyze.hook_pattern("POV: you steal baron") == "pov"
    assert analyze.hook_pattern("he really thought he could escape") == "he_really_thought"
    assert analyze.hook_pattern("1v5 clutch with 1 HP") == "low_hp"
    assert analyze.hook_pattern("did he just do that?") == "question"
    assert analyze.moment_type("insane cops chase gta rp") == "police_chase"


def test_kmeans_and_aggregate():
    X = np.array([[0, 0], [0, 0.1], [5, 5], [5, 5.1]])
    labels, _ = analyze.kmeans(X, 2)
    assert labels[0] == labels[1] != labels[2] == labels[3]
    ex = [{"title": t, "url": "u", "metrics": {"views_per_hour": v},
           "features": {"duration_s": d, "hook_pattern": h, "moment_type": "funny", "hashtags": ["#gta"], "voice_fx": []}}
          for t, v, d, h in [("a", 100, 20, "pov"), ("b", 10, 40, "question")]]
    agg = analyze.aggregate(ex)
    assert agg["hook_patterns"][0]["value"] == "pov" and agg["hashtags"] == ["#gta"]
    assert 20 <= agg["avg_length_s"] < 30


def test_kick_emote_text():
    from workers.ingest.kick import emote_text
    assert emote_text("[emote:37226:KEKW] no way [emote:1:LUL]") == ("KEKW no way LUL", ["KEKW", "LUL"])


def test_credit_exhausted_is_detected_and_not_swallowed(monkeypatch):
    import pytest
    from workers import llm
    from workers.fusion import rank

    class Fake:
        class beta:
            class messages:
                @staticmethod
                def create(**kw):
                    raise RuntimeError("Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', "
                                       "'message': 'Your credit balance is too low to access the Anthropic API.'}}")
    monkeypatch.setattr(llm, "_client", lambda: Fake)
    assert llm.is_credit_error(RuntimeError("Your credit balance is too low"))
    assert not llm.is_credit_error(RuntimeError("overloaded"))
    with pytest.raises(llm.CreditExhausted):  # rank() swallows other LLM errors; this one must get through
        rank.rank([{"id": 1, "start": 0, "end": 10, "raw_score": 1}], {"name": "GTA V"}, 1, [], [], [], llm.Cost())
