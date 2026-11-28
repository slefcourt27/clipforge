"""Layout presets -> ffmpeg filtergraph fragments. Input label [vin] (source res), output [vlay] 1080x1920."""

W, H = 1080, 1920
CAM_H = 730            # split: cam ~38% of height
GAME_H = H - CAM_H
BUBBLE = 400           # bubble diameter


def _crop(box) -> str:
    x, y, w, h = box
    return f"crop=iw*{w:.4f}:ih*{h:.4f}:iw*{x:.4f}:ih*{y:.4f}"


def _fill(w: int, h: int) -> str:
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def filtergraph(layout: dict) -> str:
    t = layout["type"]
    if t == "split":
        return (f"[vin]split=2[c][g];[c]{_crop(layout['cam_box'])},{_fill(W, CAM_H)}[cam];"
                f"[g]{_crop(layout['game_box'])},{_fill(W, GAME_H)}[game];[cam][game]vstack[vlay]")
    if t == "bubble":
        fx = layout.get("focus_x", 0.5)
        r = BUBBLE // 2
        # shortcut: static horizontal focus (focus_x); upgrade to tracked motion center of mass with smoothing.
        game = (f"[g]{_crop(layout['game_box'])},scale=-2:{H},"
                f"crop={W}:{H}:'max(0,min(iw-{W},iw*{fx:.4f}-{W // 2}))':0,setsar=1[game]")
        cam = (f"[c]{_crop(layout['cam_box'])},{_fill(BUBBLE, BUBBLE)},format=yuva420p,"
               f"geq=lum='p(X,Y)':cb='p(X,Y)':cr='p(X,Y)':a='if(lt(hypot(X-{r},Y-{r}),{r}),255,0)'[cam]")
        return f"[vin]split=2[c][g];{game};{cam};[game][cam]overlay=40:160[vlay]"
    if t == "cam_only":
        return f"[vin]{_crop(layout['cam_box'])},{_fill(W, H)}[vlay]"
    if t == "blur_fill":
        return (f"[vin]split=2[b][f];[b]{_fill(W, H)},boxblur=24:2[bg];"
                f"[f]scale={W}:-2,setsar=1[fg];[bg][fg]overlay=0:(H-h)/2[vlay]")
    raise ValueError(f"unknown layout {t}")
