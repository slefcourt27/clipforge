"""EDL -> ffmpeg argv. Pure: no I/O, so it is snapshot-tested."""
import json

from workers.render.layout import filtergraph
from workers.render.timeline import Segment, to_output
from workers.render.voicefx import preset

ZOOM_HOLD_S = 1.2


def _f(x: float) -> str:
    return f"{x:.3f}"


def zoom_expr(zooms: list[dict], segs: list[Segment]) -> str | None:
    """Per-frame scale factor: ramp 1.0 -> scale over dur, hold, snap back. Times mapped to output."""
    parts = []
    for z in zooms:
        at = to_output(segs, z["at"])
        if at is None:
            continue
        s, d = z["scale"], z["dur"]
        parts.append(f"if(between(t,{_f(at)},{_f(at + d + ZOOM_HOLD_S)}),1+{s - 1:.3f}*min((t-{_f(at)})/{_f(d)},1),1)")
    if not parts:
        return None
    expr = parts[0]
    for p in parts[1:]:
        expr = f"max({expr},{p})"
    return expr


def _segment_chains(segs: list[Segment], src_offset: float, video: bool) -> list[str]:
    chains = []
    for i, s in enumerate(segs):
        a, b = s.a - src_offset, s.b - src_offset
        p = preset(s.fx) if s.fx else None
        if video:
            v = f"[0:v]trim=start={_f(a)}:end={_f(b)},setpts=PTS-STARTPTS"
            if p and p["tempo"] != 1.0:
                v += f",setpts={1 / p['tempo']:.4f}*PTS"
            chains.append(f"{v}[v{i}]")
        au = f"[0:a]atrim=start={_f(a)}:end={_f(b)},asetpts=PTS-STARTPTS"
        if p:
            au += f",{p['audio']}"
        chains.append(f"{au},aresample=48000[a{i}]")
    n = len(segs)
    if video:
        chains.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vin][acat]")
    else:
        chains.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[acat]")
    return chains


def _loudnorm(lufs: float, measured: dict | None, measure: bool = False) -> str:
    ln = f"loudnorm=I={lufs}:TP=-1:LRA=11"
    if measure:
        return ln + ":print_format=json"
    if measured:  # second pass of two-pass loudnorm
        m = measured
        ln += (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
               f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    return ln


def filter_complex(edl: dict, segs: list[Segment], src_offset: float, ass_path: str | None,
                   fonts_dir: str | None, loudnorm_measured: dict | None = None) -> str:
    """src_offset: source-local time where the input file starts (the downloaded segment has a pad)."""
    chains = _segment_chains(segs, src_offset, video=True)
    chains.append(filtergraph(edl["layout"]))
    last = "vlay"

    z = zoom_expr(edl.get("zooms", []), segs)
    if z:
        chains.append(f"[{last}]scale=w='1080*({z})':h='1920*({z})':eval=frame,crop=1080:1920,setsar=1[vzoom]")
        last = "vzoom"

    if ass_path:
        sub = f"subtitles=filename='{ass_path}'"
        if fonts_dir:
            sub += f":fontsdir='{fonts_dir}'"
        chains.append(f"[{last}]{sub}[vsub]")
        last = "vsub"
    chains.append(f"[{last}]format=yuv420p[vout]")
    chains.append(f"[acat]{_loudnorm(edl['audio']['target_lufs'], loudnorm_measured)},"
                  "alimiter=limit=0.89,aresample=48000[aout]")
    return ";".join(chains)


def command(edl: dict, segs: list[Segment], *, src: str, src_offset: float, out: str, fps: int,
            ass_path: str | None = None, fonts_dir: str | None = None,
            loudnorm_measured: dict | None = None, ffmpeg: str = "ffmpeg") -> list[str]:
    return [
        ffmpeg, "-hide_banner", "-y", "-i", src,
        "-filter_complex", filter_complex(edl, segs, src_offset, ass_path, fonts_dir, loudnorm_measured),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "20",
        "-r", str(60 if fps >= 50 else 30), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", out,
    ]


def loudnorm_measure_command(edl: dict, segs: list[Segment], *, src: str, src_offset: float,
                             ffmpeg: str = "ffmpeg") -> list[str]:
    """First loudnorm pass over the same (post-FX) audio; parse stderr with parse_loudnorm()."""
    chains = _segment_chains(segs, src_offset, video=False)
    chains.append(f"[acat]{_loudnorm(edl['audio']['target_lufs'], None, measure=True)}[aout]")
    return [ffmpeg, "-hide_banner", "-i", src, "-filter_complex", ";".join(chains),
            "-map", "[aout]", "-f", "null", "-"]


def parse_loudnorm(stderr: str) -> dict:
    start = stderr.rindex("{")
    return json.loads(stderr[start:stderr.index("}", start) + 1])


def thumbnail_command(src: str, at: float, out: str, ffmpeg: str = "ffmpeg") -> list[str]:
    return [ffmpeg, "-hide_banner", "-y", "-ss", _f(at), "-i", src, "-frames:v", "1", "-q:v", "3", out]
