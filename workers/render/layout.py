"""Layout presets -> ffmpeg filtergraph fragments. Input label [vin] (source res), output [vlay] 1080x1920."""

W, H = 1080, 1920
CAM_H = 730            # split: cam ~38% of height
GAME_H = H - CAM_H
# Bubble placement on the 1080x1920 output, as fractions: x, y = top-left corner (of width, of height),
# size = diameter (of width). The editor drags these; defaults match the old fixed 400 px bubble at (40, 160).
BUBBLE_DEFAULT = {"x": 40 / W, "y": 160 / H, "size": 400 / W}


def _crop(box) -> str:
    x, y, w, h = box
    return f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f}"


def _fill(w: int, h: int) -> str:
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def _even(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def bubble_px(bubble: dict | None) -> tuple[int, int, int]:
    """(x, y, diameter) in output pixels, kept inside the frame. Diameter is even for yuv420."""
    b = {**BUBBLE_DEFAULT, **(bubble or {})}
    d = min(_even(W * b["size"]), W)
    x = min(max(0, round(W * b["x"])), W - d)
    y = min(max(0, round(H * b["y"])), H - d)
    return x, y, d


def filtergraph(layout: dict) -> str:
    t = layout["type"]
    if t == "split":
        return (f"[vin]split=2[c][g];[c]{_crop(layout['cam_box'])},{_fill(W, CAM_H)}[cam];"
                f"[g]{_crop(layout['game_box'])},{_fill(W, GAME_H)}[game];[cam][game]vstack[vlay]")
    if t == "bubble":
        fx = layout.get("focus_x", 0.5)
        x, y, d = bubble_px(layout.get("bubble"))
        r = d / 2
        # shortcut: static horizontal focus (focus_x); upgrade to tracked motion center of mass with smoothing.
        game = (f"[g]{_crop(layout['game_box'])},scale=-2:{H},"
                f"crop={W}:{H}:'max(0,min(iw-{W},iw*{fx:.4f}-{W // 2}))':0,setsar=1[game]")
        # The circle mask is drawn once (one frame, looped) and merged as alpha. Running geq on every
        # video frame was one of the slowest steps of the whole render.
        mask = (f"color=c=black:s={d}x{d}:r=1:d=1,format=gray,"
                f"geq=lum='if(lt(hypot(X+0.5-{r},Y+0.5-{r}),{r}),255,0)',loop=loop=-1:size=1[mask]")
        cam = f"[c]{_crop(layout['cam_box'])},{_fill(d, d)},format=yuva420p[camsq];[camsq][mask]alphamerge[cam]"
        return f"[vin]split=2[c][g];{game};{mask};{cam};[game][cam]overlay={x}:{y}:shortest=1[vlay]"
    if t == "cam_only":
        return f"[vin]{_crop(layout['cam_box'])},{_fill(W, H)}[vlay]"
    if t == "blur_fill":
        return (f"[vin]split=2[b][f];[b]{_fill(W, H)},boxblur=24:2[bg];"
                f"[f]scale={W}:-2,setsar=1[fg];[bg][fg]overlay=0:(H-h)/2[vlay]")
    raise ValueError(f"unknown layout {t}")
