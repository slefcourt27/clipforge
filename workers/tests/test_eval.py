from eval.score import audio_only, overlap_ratio, precision_at_10


def test_precision_at_10():
    human = [(100, 130), (500, 530)]
    det = [(105, 135), (300, 330), (510, 525), (900, 930)]
    assert overlap_ratio((105, 135), (100, 130)) > 0.5
    assert precision_at_10(det, human) == 0.5


def test_audio_only_flag():
    assert audio_only({"audio": 0.9, "chat": 0.2})
    assert not audio_only({"audio": 0.9, "chat": 0.7})
