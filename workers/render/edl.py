"""EDL validation. The EDL is written by the browser editor, so this is a trust boundary:
everything that reaches the ffmpeg command or the ASS file goes through here first."""
import math

from workers.render.captions_ass import styles
from workers.render.voicefx import presets

LAYOUTS = {"split", "bubble", "cam_only", "blur_fill"}
MAX_OUTPUT_S = 60.5
MAX_SOURCE_S = 120.0


class EDLError(ValueError):
    pass


def _num(v, name, lo=-math.inf, hi=math.inf) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise EDLError(f"{name} must be a number")
    if not lo <= v <= hi:
        raise EDLError(f"{name} out of range [{lo}, {hi}]: {v}")
    return float(v)


def _box(v, name) -> list[float]:
    """Boxes are fractions of the source frame [x, y, w, h], so they work at any resolution."""
    if not isinstance(v, list) or len(v) != 4:
        raise EDLError(f"{name} must be [x, y, w, h]")
    x, y, w, h = (_num(n, name, 0, 1) for n in v)
    if w < 0.02 or h < 0.02 or x + w > 1.0001 or y + h > 1.0001:
        raise EDLError(f"{name} must lie inside the frame")
    return [x, y, w, h]


def _ranges(items, name, dur, extra=()):
    out = []
    for i, r in enumerate(items or []):
        a = _num(r.get("from"), f"{name}[{i}].from", 0, dur)
        b = _num(r.get("to"), f"{name}[{i}].to", 0, dur)
        if b <= a:
            raise EDLError(f"{name}[{i}] must have from < to")
        out.append({"from": a, "to": b, **{k: r[k] for k in extra}})
    out.sort(key=lambda r: r["from"])
    for x, y in zip(out, out[1:]):
        if y["from"] < x["to"]:
            raise EDLError(f"{name} ranges overlap")
    return out


def _text(v, max_len) -> str:
    if not isinstance(v, str):
        raise EDLError("text must be a string")
    return v[:max_len]


def validate(edl: dict, style_ids: set[str] | None = None) -> dict:
    """Return a cleaned copy of the EDL or raise EDLError. style_ids: known caption styles (base + trend)."""
    from workers.render.timeline import output_duration, segments

    known = style_ids or set(styles())

    def _style(style_id) -> str:
        if style_id not in known:
            raise EDLError(f"unknown caption style: {style_id!r}")
        return style_id

    src = edl.get("source") or {}
    start = _num(src.get("start"), "source.start", 0)
    end = _num(src.get("end"), "source.end", 0)
    if not 0 < end - start <= MAX_SOURCE_S:
        raise EDLError(f"source length must be 0-{MAX_SOURCE_S}s")
    dur = end - start

    lay = edl.get("layout") or {}
    if lay.get("type") not in LAYOUTS:
        raise EDLError(f"layout.type must be one of {sorted(LAYOUTS)}")
    layout = {"type": lay["type"]}
    if lay["type"] in ("split", "bubble", "cam_only"):
        layout["cam_box"] = _box(lay.get("cam_box"), "layout.cam_box")
    if lay["type"] in ("split", "bubble"):
        layout["game_box"] = _box(lay.get("game_box"), "layout.game_box")
    if lay["type"] == "bubble":
        layout["focus_x"] = _num(lay.get("focus_x", 0.5), "layout.focus_x", 0, 1)
        b = lay.get("bubble")
        if b is not None:
            if not isinstance(b, dict):
                raise EDLError("layout.bubble must be {x, y, size}")
            size = _num(b.get("size"), "layout.bubble.size", 0.1, 0.8)
            layout["bubble"] = {"x": _num(b.get("x"), "layout.bubble.x", 0, 1),
                                "y": _num(b.get("y"), "layout.bubble.y", 0, 1), "size": size}

    for f in edl.get("voice_fx") or []:
        if f.get("preset") not in presets():
            raise EDLError(f"unknown voice preset: {f.get('preset')!r}")

    zooms = [
        {"at": _num(z.get("at"), "zoom.at", 0, dur),
         "scale": _num(z.get("scale", 1.15), "zoom.scale", 1, 1.6),
         "dur": _num(z.get("dur", 0.3), "zoom.dur", 0.05, 3)}
        for z in edl.get("zooms") or []
    ]

    hook = edl.get("hook")
    if hook:
        hook = {"text": _text(hook.get("text"), 80), "style_id": _style(hook.get("style_id")),
                "until": _num(hook.get("until", 2.5), "hook.until", 0, 10)}

    caps = edl.get("captions") or {}
    words = []
    for i, w in enumerate(caps.get("words") or []):
        s = _num(w.get("s"), f"word[{i}].s", 0, dur)
        e = _num(w.get("e"), f"word[{i}].e", 0, dur)
        text = _text(w.get("w"), 40).strip()
        if not text:
            continue
        words.append({"w": text, "s": s, "e": max(e, s + 0.01),
                      "emph": bool(w.get("emph")), "emoji": _text(w.get("emoji") or "", 8)})
    words.sort(key=lambda w: w["s"])  # words the user inserted can arrive out of order

    clean = {
        "source": {"vod_id": str(src.get("vod_id", "")), "start": start, "end": end},
        "layout": layout,
        "cuts": _ranges(edl.get("cuts"), "cuts", dur),
        "zooms": zooms,
        "hook": hook,
        "captions": {"style_id": _style(caps.get("style_id", "bold_pop_yellow")),
                     "enabled": caps.get("enabled", True) is not False, "words": words,
                     **({"y_pct": _num(caps["y_pct"], "captions.y_pct", 5, 95)} if caps.get("y_pct") is not None else {})},
        "voice_fx": _ranges(edl.get("voice_fx"), "voice_fx", dur, extra=("preset",)),
        "audio": {"target_lufs": _num((edl.get("audio") or {}).get("target_lufs", -14), "audio.target_lufs", -30, -6)},
    }
    out_dur = output_duration(segments(clean))
    if not 1 <= out_dur <= MAX_OUTPUT_S:
        raise EDLError(f"output length {out_dur:.1f}s must be 1-60s")
    return clean
