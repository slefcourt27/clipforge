"""Map clip-local source time to output time, through cuts and tempo-changing voice FX.

Every time in an EDL (cuts, zooms, voice_fx, caption words) is clip-local *source* time:
seconds from edl.source.start, before cuts and tempo changes. The renderer and the ASS
generator both go through this map, so captions stay in sync with tempo effects.
"""
from dataclasses import dataclass

from workers.render.voicefx import preset


@dataclass(frozen=True)
class Segment:
    a: float          # source-local start
    b: float          # source-local end
    tempo: float      # output speed factor (0.625 = slower, longer)
    fx: str | None    # voice preset id applied on this segment
    out0: float       # output time where this segment starts

    @property
    def out_dur(self) -> float:
        return (self.b - self.a) / self.tempo


def segments(edl: dict) -> list[Segment]:
    dur = edl["source"]["end"] - edl["source"]["start"]
    cuts = sorted((c["from"], c["to"]) for c in edl.get("cuts", []))
    fxs = sorted((f["from"], f["to"], f["preset"]) for f in edl.get("voice_fx", []))

    points = {0.0, dur}
    for a, b in cuts:
        points |= {a, b}
    for a, b, _ in fxs:
        points |= {a, b}
    points = sorted(p for p in points if 0.0 <= p <= dur)

    out, t_out = [], 0.0
    for a, b in zip(points, points[1:]):
        if b - a < 1e-6:
            continue
        mid = (a + b) / 2
        if any(ca <= mid < cb for ca, cb in cuts):
            continue
        fx = next((p for fa, fb, p in fxs if fa <= mid < fb), None)
        seg = Segment(a, b, preset(fx)["tempo"] if fx else 1.0, fx, t_out)
        out.append(seg)
        t_out += seg.out_dur
    return out


def to_output(segs: list[Segment], t: float) -> float | None:
    """Output time for a source-local time, or None if t falls in a cut."""
    for s in segs:
        if s.a <= t <= s.b:
            return s.out0 + (t - s.a) / s.tempo
    return None


def segment_index(segs: list[Segment], t: float) -> int | None:
    for i, s in enumerate(segs):
        if s.a <= t <= s.b:
            return i
    return None


def output_duration(segs: list[Segment]) -> float:
    return sum(s.out_dur for s in segs)
