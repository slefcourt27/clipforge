import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from workers.render import captions_ass, compose, edl as edl_mod
from workers.render.timeline import output_duration, segments, to_output

SNAP = Path(__file__).parent / "snapshots"
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg")


def base_edl(**over):
    e = {
        "source": {"vod_id": "v1", "start": 100.0, "end": 130.0},
        "layout": {"type": "split", "cam_box": [0.0, 0.0, 0.3, 0.3], "game_box": [0.0, 0.0, 1.0, 1.0]},
        "cuts": [{"from": 10.0, "to": 11.0}],
        "zooms": [{"at": 15.0, "scale": 1.15, "dur": 0.3}],
        "hook": {"text": "HE STOLE BARON WITH 1 HP", "style_id": "bold_pop_yellow", "until": 2.5},
        "captions": {"style_id": "bold_pop_yellow", "words": [
            {"w": "no", "s": 0.1, "e": 0.3}, {"w": "way", "s": 0.3, "e": 0.6, "emph": True},
            {"w": "he", "s": 9.5, "e": 9.8}, {"w": "cut", "s": 10.2, "e": 10.5},
            {"w": "after", "s": 11.2, "e": 11.5}, {"w": "slow", "s": 20.0, "e": 21.0}]},
        "voice_fx": [{"preset": "slow_deep", "from": 20.0, "to": 24.0}],
        "audio": {"target_lufs": -14},
    }
    e.update(over)
    return edl_mod.validate(e)


def test_timeline_cuts_and_tempo():
    e = base_edl()
    segs = segments(e)
    assert to_output(segs, 10.5) is None                  # inside the cut
    assert to_output(segs, 12.0) == pytest.approx(11.0)   # 1 s removed
    # slow_deep tempo 0.625: 1 s of source becomes 1.6 s of output
    assert to_output(segs, 21.0) - to_output(segs, 20.0) == pytest.approx(1.6)
    assert to_output(segs, 25.0) == pytest.approx(24.0 - 1 + 4 / 0.625 - 4 + 1)
    assert output_duration(segs) == pytest.approx(30 - 1 + 4 * (1.6 - 1))


def test_captions_retimed_through_tempo_and_never_cross_cut():
    e = base_edl()
    segs = segments(e)
    lines = captions_ass.chunk_lines(e["captions"]["words"], segs, per_line=3)
    texts = [[w["w"] for w in ln] for ln in lines]
    assert ["cut"] not in texts and all("cut" not in t for t in texts)  # word inside cut dropped
    assert all(not ({"he", "after"} <= set(t)) for t in texts)          # never joined across the cut
    slow = next(w for ln in lines for w in ln if w["w"] == "slow")
    assert slow["e"] - slow["s"] == pytest.approx(1.6)


def test_ass_escapes_user_text():
    e = base_edl(hook={"text": "{\\pos(0,0)}hi\nthere", "style_id": "clean_white", "until": 2})
    ass = captions_ass.build(e, segments(e), captions_ass.styles()["clean_white"])
    hook_line = next(l for l in ass.splitlines() if ",Hook," in l)
    assert "{\\pos(0,0)}" not in hook_line and "\n" not in hook_line


@pytest.mark.parametrize("style_id", sorted(captions_ass.styles()))
def test_every_base_style_builds(style_id):
    e = base_edl()
    ass = captions_ass.build(e, segments(e), captions_ass.styles()[style_id], watermark="ClipForge")
    assert ass.count("Dialogue:") >= 3


def test_ass_color():
    assert captions_ass.ass_color("#FFE600") == "&H0000E6FF"
    assert captions_ass.ass_color("#00000099") == "&H66000000"


def test_validate_rejects_bad_input():
    with pytest.raises(edl_mod.EDLError):
        base_edl(layout={"type": "nope"})
    with pytest.raises(edl_mod.EDLError):
        base_edl(voice_fx=[{"preset": "rm -rf", "from": 1, "to": 2}])
    with pytest.raises(edl_mod.EDLError):
        base_edl(source={"start": 0, "end": 100})  # output > 60 s
    with pytest.raises(edl_mod.EDLError):
        base_edl(cuts=[{"from": 1, "to": 5}, {"from": 4, "to": 6}])


@pytest.mark.parametrize("layout", ["split", "bubble", "cam_only", "blur_fill"])
def test_command_snapshot(layout):
    lay = {"type": layout, "cam_box": [0.7, 0.0, 0.3, 0.3], "game_box": [0.0, 0.0, 1.0, 1.0]}
    e = base_edl(layout=lay)
    cmd = compose.command(e, segments(e), src="in.mp4", src_offset=-5.0, out="out.mp4", fps=60,
                          ass_path="caps.ass", fonts_dir="/fonts")
    snap = SNAP / f"command_{layout}.json"
    if not snap.exists() or os.environ.get("UPDATE_SNAPSHOTS"):
        SNAP.mkdir(exist_ok=True)
        snap.write_text(json.dumps(cmd, indent=1))
    assert cmd == json.loads(snap.read_text())


def _has_filters(*names):
    if not FFMPEG:
        return False
    out = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return all(f" {n} " in out for n in names)


@pytest.mark.skipif(not _has_filters("rubberband", "subtitles"), reason="needs ffmpeg with librubberband + libass")
@pytest.mark.parametrize("layout", ["split", "bubble", "cam_only", "blur_fill"])
def test_real_render(tmp_path, layout):
    src = tmp_path / "src.mp4"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=36",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=36", "-shortest", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
    lay = {"type": layout, "cam_box": [0.7, 0.0, 0.3, 0.3], "game_box": [0.0, 0.0, 1.0, 1.0]}
    e = base_edl(layout=lay, source={"vod_id": "v", "start": 1000.0, "end": 1030.0})
    segs = segments(e)
    ass = tmp_path / "c.ass"
    ass.write_text(captions_ass.build(e, segs, captions_ass.styles()["bold_pop_yellow"], watermark="ClipForge"))
    # The downloaded file starts 5 s before the clip (pad), so source-local 0 is 5 s into the file.
    m = subprocess.run(compose.loudnorm_measure_command(e, segs, src=str(src), src_offset=-5.0, ffmpeg=FFMPEG),
                       capture_output=True, text=True, check=True)
    measured = compose.parse_loudnorm(m.stderr)
    out = tmp_path / "out.mp4"
    r = subprocess.run(compose.command(e, segs, src=str(src), src_offset=-5.0, out=str(out), fps=30,
                                       ass_path=str(ass), loudnorm_measured=measured, ffmpeg=FFMPEG),
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    probe = subprocess.run([shutil.which("ffprobe") or FFMPEG.replace("ffmpeg", "ffprobe"), "-v", "error",
                            "-show_entries", "stream=width,height:format=duration", "-of", "json", str(out)],
                           capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)
    v = next(s for s in info["streams"] if "width" in s)
    assert (v["width"], v["height"]) == (1080, 1920)
    assert float(info["format"]["duration"]) == pytest.approx(output_duration(segs), abs=0.3)


@pytest.mark.skipif(not _has_filters("rubberband", "subtitles"), reason="needs ffmpeg-full")
def test_upload_media_steps(tmp_path, monkeypatch):
    from workers.ingest import media
    monkeypatch.setattr(media, "FFMPEG", FFMPEG)
    monkeypatch.setattr(media, "FFPROBE", str(Path(FFMPEG).with_name("ffprobe")))
    src = tmp_path / "up.mov"
    subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=40",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=40", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(src)], check=True)
    assert media.probe_duration(str(src)) == pytest.approx(40, abs=0.2)
    media.upload_audio(str(src), str(tmp_path / "a.wav"))
    media.upload_proxy(str(src), str(tmp_path / "p.mp4"))
    assert media.probe_fps(str(tmp_path / "p.mp4")) == pytest.approx(30)
    off = media.cut_section(str(src), 20.0, 30.0, str(tmp_path / "cut.mp4"), max_height=720)
    assert off == -5.0                                           # file starts 5 s (the pad) before the clip
    assert media.probe_duration(str(tmp_path / "cut.mp4")) == pytest.approx(20, abs=0.2)
    assert media.cut_section(str(src), 2.0, 12.0, str(tmp_path / "early.mp4")) == -2.0  # pad clipped at 0


def test_bubble_position_and_size_reach_the_render():
    from workers.render.layout import bubble_px, filtergraph
    lay = {"type": "bubble", "cam_box": [0.7, 0.0, 0.3, 0.3], "game_box": [0.0, 0.0, 1.0, 1.0],
           "bubble": {"x": 0.5, "y": 0.6, "size": 0.3}}
    e = base_edl(layout=lay)
    assert e["layout"]["bubble"] == {"x": 0.5, "y": 0.6, "size": 0.3}
    x, y, d = bubble_px(e["layout"]["bubble"])
    assert (x, y, d) == (540, 1152, 324)
    assert f"overlay={x}:{y}" in filtergraph(e["layout"])
    assert bubble_px({"x": 0.95, "y": 0.99, "size": 0.5})[:2] == (1080 - 540, 1920 - 540)  # kept on screen
    with pytest.raises(edl_mod.EDLError):
        base_edl(layout={**lay, "bubble": {"x": 0.1, "y": 0.1, "size": 2}})


def test_caption_position_override_and_inserted_words():
    words = [{"w": "late", "s": 5.0, "e": 5.3}, {"w": "early", "s": 1.0, "e": 1.2}, {"w": "  ", "s": 2, "e": 2.1}]
    e = base_edl(captions={"style_id": "bold_pop_yellow", "y_pct": 30, "words": words})
    assert [w["w"] for w in e["captions"]["words"]] == ["early", "late"]  # sorted, blanks dropped
    ass = captions_ass.build(e, segments(e), captions_ass.styles()["bold_pop_yellow"])
    assert f"\\pos(540,{round(1920 * 0.3)})" in ass
    with pytest.raises(edl_mod.EDLError):
        base_edl(captions={"style_id": "bold_pop_yellow", "y_pct": 120, "words": []})


def test_section_download_is_stream_copy():
    from workers.ingest import media
    assert "--force-keyframes-at-cuts" not in media.section_cmd("https://x", 100, 130, "o.mp4")
