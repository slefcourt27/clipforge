"""Caption style JSON -> ASS subtitles for libass. The browser preview renders the same JSON as CSS."""
import json
from functools import cache
from pathlib import Path

from workers.render.timeline import Segment, segment_index, to_output

STYLES_PATH = Path(__file__).resolve().parents[2] / "packages/shared/presets/caption_styles.json"
W, H = 1080, 1920


@cache
def styles() -> dict[str, dict]:
    """Base styles. Trend styles come from the DB and are passed to build() directly."""
    return {s["id"]: s for s in json.loads(STYLES_PATH.read_text())}


def ass_color(hex_color: str) -> str:
    """#RRGGBB or #RRGGBBAA -> &HAABBGGRR (ASS alpha is inverted: 00 = opaque)."""
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    a = 255 - int(h[6:8], 16) if len(h) == 8 else 0
    return f"&H{a:02X}{b}{g}{r}".upper()


def ts(t: float) -> str:
    cs = max(0, round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape(text: str) -> str:
    # User text must not open override blocks or inject line breaks/tags.
    return text.replace("\\", "⧵").replace("{", "(").replace("}", ")").replace("\n", " ")


def font_px(style: dict, scale: float = 1.0) -> int:
    return round(W * style["font_size_pct"] / 100 * scale)  # font_size_pct is % of output width


def _style_line(name: str, style: dict, scale: float = 1.0) -> str:
    bold = -1 if style["font_weight"] >= 600 else 0
    karaoke = style["animation"] == "karaoke"
    primary = style["highlight_fill"] if karaoke else style["fill"]
    secondary = style["fill"] if karaoke else style["highlight_fill"]
    sh = style["shadow"]
    return (
        f"Style: {name},{style['font_family']},{font_px(style, scale)},{ass_color(primary)},"
        f"{ass_color(secondary)},{ass_color(style['stroke']['color'])},{ass_color(sh['color'])},"
        f"{bold},0,0,0,100,100,0,0,1,{style['stroke']['width_px']},{max(sh['x'], sh['y'])},5,60,60,0,1"
    )


def chunk_lines(words: list[dict], segs: list[Segment], per_line: int) -> list[list[dict]]:
    """Words already in source-local time -> lines of output-timed words. Never splits across a cut."""
    lines, cur, cur_seg = [], [], None
    for w in words:
        s, e = to_output(segs, w["s"]), to_output(segs, w["e"])
        if s is None:
            continue  # word was cut out
        seg = segment_index(segs, w["s"])
        if e is None:  # word ends inside a cut: clip it to its segment's end
            sg = segs[seg]
            e = sg.out0 + sg.out_dur
        ow = {**w, "s": s, "e": e}
        if cur and (len(cur) >= per_line or seg != cur_seg):
            lines.append(cur)
            cur = []
        cur.append(ow)
        cur_seg = seg
    if cur:
        lines.append(cur)
    return lines


def _word_text(w: dict, style: dict) -> str:
    t = escape(w["w"].upper() if style["uppercase"] else w["w"])
    if style.get("emoji") and w.get("emoji"):
        t += " " + escape(w["emoji"])
    return t


def _line_events(line: list[dict], style: dict, y: int) -> list[str]:
    anim, active = style["animation"], style["active_word"]
    hi = ass_color(style["highlight_fill"])
    pos = f"\\an5\\pos({W // 2},{y})"
    shad = f"\\xshad{style['shadow']['x']}\\yshad{style['shadow']['y']}"
    start, end = line[0]["s"], line[-1]["e"]
    texts = [_word_text(w, style) for w in line]

    if anim == "karaoke":
        parts = [f"{{\\k{max(1, round((w['e'] - w['s']) * 100))}}}{t}" for w, t in zip(line, texts)]
        return [f"Dialogue: 0,{ts(start)},{ts(end)},Cap,,0,0,0,,{{{pos}{shad}}}" + " ".join(parts)]

    line_fx = ""
    if anim == "slide_up":
        line_fx = f"\\move({W // 2},{y + 40},{W // 2},{y},0,150)"
    elif anim == "bounce":
        line_fx = f"\\move({W // 2},{y + 30},{W // 2},{y},0,120)"

    events = []
    for i, w in enumerate(line):
        # Each event shows the whole line with word i active, from word i's start to the next word's start.
        ev_s = start if i == 0 else w["s"]
        ev_e = line[i + 1]["s"] if i + 1 < len(line) else end
        if ev_e <= ev_s:
            continue
        rel = round((w["s"] - ev_s) * 1000)
        parts = []
        for j, (wj, t) in enumerate(zip(line, texts)):
            tag = ""
            if wj.get("emph"):
                tag += f"\\c{hi}"
            if j == i:
                if active == "highlight":
                    tag += f"\\c{hi}"
                elif active == "scale":
                    tag += "\\fscx115\\fscy115"
                elif active == "box":
                    # shortcut: thick colored outline approximates a box; real box needs a drawing layer per word.
                    tag += f"\\3c{hi}\\bord{style['stroke']['width_px'] + 10}"
                if anim == "pop":
                    tag += f"\\fscx80\\fscy80\\t({rel},{rel + 100},\\fscx100\\fscy100)"
                if anim == "shake_on_emphasis" and wj.get("emph"):
                    tag += f"\\t({rel},{rel + 60},\\frz5)\\t({rel + 60},{rel + 120},\\frz-5)\\t({rel + 120},{rel + 180},\\frz0)"
            if anim == "typewriter" and j > i:
                tag += "\\alpha&HFF&"
            parts.append(f"{{{tag}}}{t}{{\\r}}" if tag else t)  # reset so tags don't bleed into the next word
        head = f"\\an5{line_fx}" if (i == 0 and line_fx) else pos
        events.append(f"Dialogue: 0,{ts(ev_s)},{ts(ev_e)},Cap,,0,0,0,,{{{head}{shad}}}" + " ".join(parts))
    return events


def build(edl: dict, segs: list[Segment], style: dict, hook_style: dict | None = None,
          watermark: str | None = None) -> str:
    """Full ASS document: captions, hook overlay and optional watermark."""
    hook_style = hook_style or style
    header = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        _style_line("Cap", style),
        _style_line("Hook", {**hook_style, "animation": "none"}, scale=1.25),
        "Style: Mark,Montserrat,34,&H66FFFFFF,&H66FFFFFF,&H99000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,2,40,40,60,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events = []
    caps = edl["captions"]
    if caps.get("enabled", True):
        # The editor can move captions; otherwise the style's own height is used.
        y = round(H * caps.get("y_pct", style["position"]["y_pct"]) / 100)
        for line in chunk_lines(caps["words"], segs, style["words_per_line"]):
            events += _line_events(line, style, y)

    hook = edl.get("hook")
    if hook and hook["text"].strip():
        text = escape(hook["text"].upper() if hook_style["uppercase"] else hook["text"])
        events.append(
            f"Dialogue: 1,{ts(0)},{ts(hook['until'])},Hook,,0,0,0,,"
            f"{{\\an5\\pos({W // 2},{round(H * 0.2)})\\fscx70\\fscy70\\t(0,120,\\fscx100\\fscy100)}}{text}"
        )

    if watermark:
        total = segs[-1].out0 + segs[-1].out_dur if segs else 0
        events.append(f"Dialogue: 2,{ts(0)},{ts(total)},Mark,,0,0,0,,{escape(watermark)}")

    return "\n".join(header + events) + "\n"
