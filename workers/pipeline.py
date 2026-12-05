"""Job handlers: ingest -> analyze -> (user edits) -> render. Each is idempotent so retries are safe."""
import gzip
import io
import json
import logging
import math
import os
import subprocess
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from workers import db, games, storage
from workers.env import FFMPEG, FONTS_DIR, WATERMARK
from workers.fusion import rank as rank_mod
from workers.fusion.score import fuse
from workers.fusion.windows import windows as build_windows
from workers.ingest import kick, media, twitch
from workers import llm
from workers.llm import Cost, CreditExhausted
from workers.render import captions_ass, compose, deadair, detect
from workers.render.edl import validate
from workers.render.timeline import segments, to_output
from workers.render.voicefx import presets
from workers.signals import audio, chat, gameplay, speech

log = logging.getLogger("clipforge")
MODAL_USD_PER_CPU_S = 0.0000131 * 8 + 0.00000222 * 16   # 8 vCPU + 16 GiB, Modal list prices; tune to bill
# Seconds of VOD around each candidate kept for the editor timeline, so users can extend a clip by this much.
CONTEXT_S = 60


# ---------------------------------------------------------------- dispatch

def run(job_id: str, gpu=None):
    """Entry point for Modal and the local runner. gpu: optional object with audio_events/hud_events callables."""
    job = db.claim_job(job_id)
    if not job:
        return
    handler = HANDLERS[job["type"]]
    llm.JOB_SPEND["usd"] = 0.0
    try:
        result, cost = handler(job, gpu)
        result = {**(result or {}), "llm_usd": round(llm.JOB_SPEND["usd"], 5)}
        db.finish_job(job_id, result, cost)
    except Exception as e:
        log.exception("job %s failed", job_id)
        credit = isinstance(e, CreditExhausted)
        db.fail_job(job_id, f"{e}\n{traceback.format_exc()[-1500:]}", llm_usd=round(llm.JOB_SPEND["usd"], 5),
                    error_kind="anthropic_credit" if credit else None)
        if credit:  # retrying can't help until credit is added, and would re-spend download/transcription costs
            db.run("update jobs set attempts=greatest(attempts,3) where id=%s", job_id)
        if job.get("vod_id") and (credit or job["attempts"] >= 3):
            db.set_vod(str(job["vod_id"]), status="failed", error=friendly_error(e))
        if job["type"] == "render" and job["attempts"] >= 3:
            db.run("update clips set status='failed' where id=%s", job["payload"]["clip_id"])
        raise


def friendly_error(e: Exception) -> str:
    s = str(e)
    if isinstance(e, CreditExhausted):
        return "Clip finding is paused for a moment on our side. Retry this VOD a little later."
    if "not found or not public" in s:
        return "We couldn't find that VOD. It may be private, deleted or still processing on Twitch/Kick."
    if "original" in s and ("404" in s or "Not Found" in s or "NoSuchKey" in s):
        return "The uploaded video has been deleted (we keep originals for 7 days). Upload it again to render."
    if "longer than its file reported" in s:
        return s
    if "yt-dlp" in s:
        return "Downloading the VOD failed. If it was just published, wait a few minutes and retry."
    if "DEEPGRAM" in s or "deepgram" in s:
        return "Transcription failed. Retry in a few minutes."
    return "Something went wrong while processing this VOD. Retry, and contact support if it keeps failing."


def hello(job, gpu):
    return {"pong": db.now().isoformat(), "echo": job["payload"]}, 0.0


# ---------------------------------------------------------------- ingest

def ingest(job, gpu):
    vod_id = str(job["vod_id"])
    vod = db.one("select v.*, c.platform_user_id, c.handle from vods v join channels c on c.id=v.channel_id where v.id=%s", vod_id)
    db.set_vod(vod_id, status="ingesting", stage="fetching", error=None)
    platform, vid = vod["platform"], vod["platform_video_id"]
    url = vod["source_url"]
    # Local-dev admin test on someone else's public VOD (set by the web app; ignored on Modal).
    admin_test = bool((vod.get("meta") or {}).get("admin_test")) and os.environ.get("ALLOW_ANY_VOD_FOR_ADMINS") == "1" \
        and not os.environ.get("MODAL_TASK_ID")
    meta: dict = {"admin_test": True} if admin_test else {}

    if platform == "upload":
        return ingest_upload(vod, meta)
    if platform == "twitch":
        v = twitch.video(vid)
        if v["user_id"] != vod["platform_user_id"] and not admin_test:
            raise PermissionError("VOD does not belong to this channel")
        segs = twitch.chapters(vid)
        if not segs:
            cat = twitch.channel_category(v["user_id"])
            segs = [{"start": 0, "end": v["duration_s"], "twitch_game_id": cat.get("game_id"), "game_name": cat.get("game_name")}]
        for s in segs:
            s["game_slug"] = games.by_twitch_id(s.get("twitch_game_id"))["slug"]
        meta["native_clips"] = twitch.native_clips(v["user_id"], v["created_at"], v["duration_s"], vid)
        comments = lambda: twitch.GqlChat().comments(vid)
    else:
        v = kick.video(vid)
        if v["user_id"] != vod["platform_user_id"] and not admin_test:
            raise PermissionError("VOD does not belong to this channel")
        segs = [{"start": 0, "end": v["duration_s"], "game_name": v.get("category"),
                 "game_slug": games.by_name(v.get("category"))["slug"]}]
        meta["native_clips"] = []
        # yt-dlp's Kick page extractor is unreliable; the API's direct playlist URL works for every download.
        if v.get("source"):
            url = meta["media_url"] = v["source"]
        comments = lambda: kick.KickChat().comments(v["channel_id"], v["created_at"], v["duration_s"])

    with tempfile.TemporaryDirectory() as d:
        wav, opus, proxy, chat_path = (f"{d}/a.wav", f"{d}/a.opus", f"{d}/p.mp4", f"{d}/chat.jsonl.gz")

        def do_chat():
            with gzip.open(chat_path, "wt") as f:
                for m in comments():
                    f.write(json.dumps(m) + "\n")

        def do_audio():
            media.download_audio(url, wav)
            # Opus for storage and Deepgram (a 12 h VOD is ~170 MB instead of 1.4 GB of WAV).
            subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", wav, "-c:a", "libopus",
                            "-b:a", "32k", opus], check=True)

        with ThreadPoolExecutor(3) as ex:
            futs = [ex.submit(do_chat), ex.submit(do_audio), ex.submit(media.download_proxy, url, proxy)]
            for f in futs:
                f.result()

        prefix = f"vods/{vod_id}"
        storage.upload(opus, f"{prefix}/audio.opus", "audio/ogg")
        storage.upload(proxy, f"{prefix}/proxy.mp4", "video/mp4")
        storage.upload(chat_path, f"{prefix}/chat.jsonl.gz", "application/gzip")
        meta["proxy_fps"] = media.probe_fps(proxy)

    db.set_vod(vod_id, title=v["title"], duration_s=v["duration_s"], created_at_platform=v["created_at"],
               game_segments=segs, meta=meta, r2_audio_key=f"{prefix}/audio.opus", r2_proxy_key=f"{prefix}/proxy.mp4",
               r2_chat_key=f"{prefix}/chat.jsonl.gz", hours_billed=round(v["duration_s"] / 3600, 3), status="analyzing",
               stage="chat")
    db.run("insert into usage (user_id, period, hours_processed, renders) "
           "select c.user_id, to_char(now(),'YYYY-MM'), %s, 0 from vods v join channels c on c.id=v.channel_id where v.id=%s "
           "on conflict (user_id, period) do update set hours_processed = usage.hours_processed + excluded.hours_processed",
           round(v["duration_s"] / 3600, 3), vod_id)
    next_id = db.enqueue("analyze", {"vod_id": vod_id}, vod_id)
    _dispatch(next_id)
    return {"next": next_id, "game_segments": segs}, 0.0


def ingest_upload(vod: dict, meta: dict):
    vod_id = str(vod["id"])
    up = vod["meta"] or {}
    with tempfile.TemporaryDirectory() as d:
        src, wav, opus, proxy, chat_path = (f"{d}/original", f"{d}/a.wav", f"{d}/a.opus", f"{d}/p.mp4", f"{d}/chat.jsonl.gz")
        storage.download(up["upload_key"], src)
        dur = media.probe_duration(src)
        if dur > up.get("declared_duration_s", 0) + 300:  # browser under-reported the length to dodge the hour cap
            raise ValueError("The video is longer than its file reported. Re-export it and upload again.")
        with ThreadPoolExecutor(2) as ex:
            for f in [ex.submit(media.upload_audio, src, wav), ex.submit(media.upload_proxy, src, proxy)]:
                f.result()
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", wav, "-c:a", "libopus", "-b:a", "32k", opus], check=True)
        with gzip.open(chat_path, "wt"):
            pass  # uploads have no chat replay; analysis treats the chat family as silent
        prefix = f"vods/{vod_id}"
        storage.upload(opus, f"{prefix}/audio.opus", "audio/ogg")
        storage.upload(proxy, f"{prefix}/proxy.mp4", "video/mp4")
        storage.upload(chat_path, f"{prefix}/chat.jsonl.gz", "application/gzip")
        fps = media.probe_fps(proxy)

    n = int(dur)
    segs = [{"start": 0, "end": n, "game_slug": up.get("game_slug") or None}]
    hours = round(dur / 3600, 3)
    db.set_vod(vod_id, duration_s=n, game_segments=segs, meta={**up, **meta, "native_clips": [], "proxy_fps": fps},
               r2_audio_key=f"vods/{vod_id}/audio.opus", r2_proxy_key=f"vods/{vod_id}/proxy.mp4",
               r2_chat_key=f"vods/{vod_id}/chat.jsonl.gz", hours_billed=hours, status="analyzing", stage="chat")
    db.run("insert into usage (user_id, period, hours_processed, renders) "
           "select c.user_id, to_char(now(),'YYYY-MM'), %s, 0 from vods v join channels c on c.id=v.channel_id where v.id=%s "
           "on conflict (user_id, period) do update set hours_processed = usage.hours_processed + excluded.hours_processed",
           hours, vod_id)
    next_id = db.enqueue("analyze", {"vod_id": vod_id}, vod_id)
    _dispatch(next_id)
    return {"next": next_id, "duration_s": dur}, 0.0


def _dispatch(job_id: str):
    """Hand the follow-up job to Modal when running there; the local runner polls the table otherwise."""
    if os.environ.get("MODAL_TASK_ID"):
        import modal
        modal.Function.from_name("clipforge", "run_job").spawn(job_id)


# ---------------------------------------------------------------- analyze

def _segment_arrays(segs: list[dict], n: int, key: str, default):
    """Per-second array of a per-game value, e.g. weights, following game_segments."""
    out = [default] * n
    for s in segs:
        g = games.by_slug(s.get("game_slug"))
        for t in range(max(0, int(s["start"])), min(n, int(s["end"]) + 1)):
            out[t] = g[key]
    return out


def analyze(job, gpu):
    vod_id = str(job["vod_id"])
    vod = db.one("select * from vods where id=%s", vod_id)
    n = int(vod["duration_s"]) + 1
    segs = vod["game_segments"] or [{"start": 0, "end": n, "game_slug": None}]
    main_game = games.by_slug(max(segs, key=lambda s: s["end"] - s["start"]).get("game_slug"))
    meta = vod.get("meta") or {}
    cost = Cost()
    stt_usd = 0.0

    with tempfile.TemporaryDirectory() as d:
        opus, wav, proxy = f"{d}/a.opus", f"{d}/a.wav", f"{d}/p.mp4"
        storage.download(vod["r2_audio_key"], opus)
        storage.download(vod["r2_proxy_key"], proxy)
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", opus, "-ac", "1", "-ar", "16000", wav], check=True)
        messages = [json.loads(l) for l in gzip.decompress(storage.get_bytes(vod["r2_chat_key"])).decode().splitlines() if l]
        native = [(c["start"], c["end"]) for c in meta.get("native_clips", [])]

        # Chat (lag estimated against voice energy).
        db.set_stage(vod_id, "chat")
        rms = audio.rms_db_per_second(wav)
        rms = np.pad(rms, (0, max(0, n - len(rms))))[:n]
        emotes = {**chat.DEFAULT_EMOTES, **(main_game.get("emotes") or {})}
        raw_rate = chat.smooth(chat.counts([m["t_offset_sec"] for m in messages], n))
        lag = chat.estimate_lag(raw_rate, np.maximum(0, rms - np.median(rms)))
        chat_f = chat.features(messages, native, n, emotes, lag)

        # Audio.
        db.set_stage(vod_id, "audio")
        audio_f = {"loudness": audio.loudness(wav, n), "voice_energy_delta": audio.voice_energy_delta(rms)}
        # GPU signals are extras: a failure there drops them instead of failing the whole video.
        events = _try(gpu.audio_events, vod["r2_audio_key"], n) if gpu else _try(audio.audio_events, wav, n, device="cpu")
        if events:
            audio_f["audio_events"] = np.max([np.asarray(v) for v in events.values()], axis=0)

        # Speech.
        keyterms = list(dict.fromkeys(sum((games.by_slug(s.get("game_slug")).get("vocab", []) +
                                          games.by_slug(s.get("game_slug"))["keywords"] for s in segs), [])))
        dg = speech.transcribe(storage.signed_url(vod["r2_audio_key"], 3600), keyterms)
        stt_usd = n / 60 * speech.DEEPGRAM_USD_PER_MIN
        words = speech.words_from_deepgram(dg)
        storage.put_bytes(f"vods/{vod_id}/words.json.gz", gzip.compress(json.dumps(words).encode()), "application/gzip")
        sent_starts, sent_ends = speech.sentence_bounds(words)
        kw = np.zeros(n)
        for s in segs:
            g = games.by_slug(s.get("game_slug"))
            kw = np.maximum(kw, speech.keyword_hits([w for w in words if s["start"] <= w["s"] < s["end"]], g["keywords"], n))
        speech_f = {"keyword_hits": kw}

        # Gameplay.
        db.set_stage(vod_id, "gameplay")
        mc = gameplay.motion_and_cuts(proxy, n)
        scene_cuts = [float(t) for t in np.nonzero(mc.pop("_cuts"))[0]]
        game_f = dict(mc)
        layouts = {}
        for s in segs:
            mid = (s["start"] + s["end"]) / 2
            layouts[s.get("game_slug")] = _try(detect.detect, proxy, max(0, mid - 300), 600) or {"type": "blur_fill"}
        saved = db.one("select c.cam_box_default from channels c join vods v on v.channel_id=c.id where v.id=%s", vod_id)
        if saved and saved["cam_box_default"]:  # the streamer corrected the cam box before: trust that over detection
            for slug, l in layouts.items():
                if l.get("type") == "blur_fill" and games.by_slug(slug)["default_layout"] != "cam_only":
                    l.update(type="split", game_box=[0.0, 0.0, 1.0, 1.0])
                if l.get("type") != "blur_fill":
                    l["cam_box"] = saved["cam_box_default"]
        cam = next((l.get("cam_box") for l in layouts.values() if l.get("cam_box")), None)
        if cam:
            fr = _try(gameplay.face_reaction, proxy, cam, n)
            if fr is not None:
                game_f["face_reaction"] = fr

        # Pre-filter: seconds where chat or audio already fire get OCR + LLM (cost guardrail).
        pre, _, _ = fuse({"chat": chat_f, "audio": audio_f, "speech": speech_f, "gameplay": game_f}, n)
        hot = [int(t) for t in np.argsort(pre)[-1500:] if pre[t] > 0.05]
        hud_hits = {}
        for s in segs:
            g = games.by_slug(s.get("game_slug"))
            secs = [t for t in hot if s["start"] <= t < s["end"]]
            res = _try(gpu.hud_events, vod["r2_proxy_key"], secs, g["hud"]["regions"], g["hud"]["terms"], n) if gpu \
                else _try(gameplay.hud_events, proxy, secs, g["hud"]["regions"], g["hud"]["terms"], n)
            if res:
                arr, hits = res
                game_f["hud_events"] = np.maximum(game_f.get("hud_events", np.zeros(n)), np.asarray(arr))
                hud_hits.update({int(k): v for k, v in hits.items()})

        def chat_summary(a, b):
            return {"messages": sum(1 for m in messages if a <= m["t_offset_sec"] < b),
                    **chat.emote_classes(messages, a, b, emotes)}

        gate = np.maximum.reduce([np.clip(np.nan_to_num(v) / 3, 0, 1) for v in [*chat_f.values(), *audio_f.values()]])
        sem, sem_notes = speech.llm_semantic(words, gate, n, main_game["name"], chat_summary, cost)
        speech_f["llm_semantic"] = sem

        # Fuse with per-game weights (a VOD can switch games mid-stream).
        db.set_stage(vod_id, "picking")
        feats = {"chat": chat_f, "audio": audio_f, "speech": speech_f, "gameplay": game_f}
        raw = np.zeros(n)
        fams_all = {}
        for s in segs:
            a, b = max(0, int(s["start"])), min(n, int(s["end"]) + 1)
            sub = {f: {k: np.asarray(v)[a:b] for k, v in fd.items()} for f, fd in feats.items()}
            r, fams, _ = fuse(sub, b - a, games.by_slug(s.get("game_slug"))["weights"])
            raw[a:b] = r
            for f, arr in fams.items():
                fams_all.setdefault(f, np.zeros(n))[a:b] = arr
        _try(_save_parquet, vod_id, feats, raw, lag)  # tuning data only; never worth failing a video over

        length = main_game["length"]
        wins = build_windows(raw, sentence_starts=sent_starts, sentence_ends=sent_ends, scene_cuts=scene_cuts,
                             min_len=length["min"], max_len=length["max"], target=tuple(length["target"]), top=60)

        baseline_rate = float(np.median(raw_rate[raw_rate > 0])) if (raw_rate > 0).any() else 1.0
        cands = []
        for i, w in enumerate(wins):
            a, b, p = int(w.start), int(w.end), int(w.peak)
            ev_names = []
            if events:
                ev_names = [k for k, v in events.items() if np.asarray(v)[a:b].max(initial=0) > 0.5]
            q = next((v.get("best_quote") for k, v in sem_notes.items() if k <= p < k + 60), None)
            game_slug = next((s.get("game_slug") for s in segs if s["start"] <= p <= s["end"]), None)
            cands.append({
                "id": i, "start": w.start, "end": w.end, "peak": w.peak, "raw_score": w.score, "game_slug": game_slug,
                "transcript": " ".join(x["w"] for x in words if w.start <= x["s"] < w.end)[:1500],
                "chat": chat_summary(w.start, w.end),
                "signals": {
                    "families": {f: round(float(fams_all[f][p]), 2) for f in fams_all},
                    "chat_rate_x": round(float(raw_rate[max(0, p - 3):p + lag + 8].max(initial=0)) / max(baseline_rate, 0.1), 1),
                    "audio_events": ev_names, "hud": sum((hud_hits.get(t, []) for t in range(a, b)), [])[:3],
                    "native_clips": sum(1 for c0, c1 in native if c0 < b and c1 > a),
                    "clip_requests": bool(chat_f["clip_requests"][a:b].max(initial=0) > 0), "quote": q,
                },
                "timeline": {"raw": _round(raw[max(0, a - CONTEXT_S):b + CONTEXT_S]),
                             "chat": _round(raw_rate[max(0, a - CONTEXT_S):b + CONTEXT_S]),
                             "audio": _round(rms[max(0, a - CONTEXT_S):b + CONTEXT_S]), "t0": max(0, a - CONTEXT_S),
                             # Absolute-time words around the window, so the editor can extend a trim with captions.
                             "words": [{"w": x["w"], "s": x["s"], "e": x["e"]} for x in words
                                       if a - CONTEXT_S <= x["s"] < b + CONTEXT_S]},
            })

        for c in cands[:40]:
            c["vision"] = gameplay.vision_check(proxy, c["start"], c["end"], main_game["name"], cost)

        n_clips = max(5, min(20, math.ceil(n / 3600 * 4)))
        style_rows = db.all_("select id from caption_styles where game_id is null or game_id=(select id from games where slug=%s) "
                             "order by (source='trend') desc, rank nulls last", main_game["slug"])
        style_ids = [str(r["id"]) for r in style_rows] or list(captions_ass.styles())
        trend = db.one("select aggregates from trend_reports where game_id=(select id from games where slug=%s) "
                       "and status='published' order by week desc limit 1", main_game["slug"])
        trend_tags = ((trend or {}).get("aggregates") or {}).get("hashtags", [])
        ranked = rank_mod.rank(cands[:30], main_game, n_clips, style_ids, list(presets()), trend_tags, cost)

        db.set_stage(vod_id, "rendering")
        db.run("delete from clips where vod_id=%s", vod_id)
        db.run("delete from candidates where vod_id=%s", vod_id)
        by_id = {c["id"]: c for c in cands}
        for c in cands:
            row = db.one("insert into candidates (vod_id, start_s, end_s, peak_s, game_id, raw_score, family_scores, vision, llm) "
                         "values (%s,%s,%s,%s,(select id from games where slug=%s),%s,%s,%s,%s) returning id",
                         vod_id, c["start"], c["end"], c["peak"], c["game_slug"], c["raw_score"],
                         db.j({**c["signals"], "timeline": c["timeline"]}), db.j(c.get("vision")),
                         db.j(next((o for o in ranked if o["id"] == c["id"]), None)))
            c["db_id"] = str(row["id"])

        for rank_i, o in enumerate(ranked, 1):
            c = by_id[o["id"]]
            layout = layouts.get(c["game_slug"]) or {"type": "blur_fill"}
            edl = default_edl(vod_id, c, o, layout, words, proxy, chat_f, game_f)
            thumb_key = f"vods/{vod_id}/thumbs/{c['db_id']}.jpg"
            tpath = f"{d}/{c['db_id']}.jpg"
            subprocess.run(compose.thumbnail_command(proxy, c["peak"], tpath, ffmpeg=FFMPEG), capture_output=True)
            if Path(tpath).exists():
                storage.upload(tpath, thumb_key, "image/jpeg")
            db.run("insert into clips (vod_id, candidate_id, rank, title, hook_text, post_caption, hashtags, reason, edl, "
                   "status, r2_thumb_key, score) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,'draft',%s,%s)",
                   vod_id, c["db_id"], rank_i, o.get("title") or "", o.get("hook_text") or "", o.get("post_caption") or "",
                   o.get("hashtags") or [], o["reason"], db.j(edl), thumb_key, float(o.get("score") or 0))

    modal_usd = 0.0  # added by the Modal wrapper from wall time
    db.set_vod(vod_id, status="ready", stage="done")
    db.run("insert into signals (vod_id, r2_key_parquet, chat_lag_s, summary) values (%s,%s,%s,%s) "
           "on conflict (vod_id) do update set r2_key_parquet=excluded.r2_key_parquet, chat_lag_s=excluded.chat_lag_s, "
           "summary=excluded.summary", vod_id, f"vods/{vod_id}/signals.parquet", lag,
           db.j({"candidates": len(cands), "clips": len(ranked), "llm_usd": round(cost.usd, 4), "stt_usd": round(stt_usd, 4)}))
    return {"clips": len(ranked)}, cost.usd + stt_usd + modal_usd


def default_edl(vod_id, c, o, layout, words, proxy, chat_f, game_f) -> dict:
    start, end, peak = c["start"], c["end"], c["peak"]
    local = lambda t: round(t - start, 3)
    caps = [{"w": w["w"], "s": local(w["s"]), "e": local(w["e"])} for w in words if start <= w["s"] < end]
    quiet = lambda t: (chat_f["chat_rate"][min(len(chat_f["chat_rate"]) - 1, int(start + t))] < 1.0 and
                       game_f["motion_energy"][min(len(game_f["motion_energy"]) - 1, int(start + t))] < 1.0)
    cuts = deadair.cuts(deadair.silences(proxy, start, end - start), quiet, peak - start)
    fx = o.get("suggested_voice_fx")
    voice_fx = []
    if fx:
        a, b = max(0.0, float(fx.get("from", 0))), min(end - start, float(fx.get("to", 0)))
        if b - a >= 0.3:
            voice_fx = [{"preset": fx["preset"], "from": a, "to": b}]
    edl = {
        "source": {"vod_id": vod_id, "start": start, "end": end},
        "layout": layout,
        "cuts": [x for x in cuts if not any(f["from"] < x["to"] and f["to"] > x["from"] for f in voice_fx)],
        "zooms": [{"at": local(peak), "scale": 1.15, "dur": 0.3}],
        "hook": {"text": o.get("hook_text") or "", "style_id": o["suggested_caption_style_id"], "until": 2.5},
        "captions": {"style_id": o["suggested_caption_style_id"], "enabled": True, "words": caps},
        "voice_fx": voice_fx,
        "audio": {"target_lufs": -14},
    }
    try:
        return validate(edl, style_ids={o["suggested_caption_style_id"], *captions_ass.styles()})
    except Exception:
        edl["cuts"], edl["voice_fx"] = [], []
        return edl


def _round(a):
    return [round(float(x), 2) for x in np.nan_to_num(np.asarray(a))]


def _try(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        log.warning("%s skipped: %s", getattr(fn, "__name__", fn), e)
        return None


def _save_parquet(vod_id, feats, raw, lag):
    import pyarrow as pa
    import pyarrow.parquet as pq
    cols = {f"{fam}.{k}": np.asarray(v, dtype=np.float32) for fam, fd in feats.items() for k, v in fd.items()}
    cols["raw"] = np.asarray(raw, dtype=np.float32)
    buf = io.BytesIO()
    pq.write_table(pa.table(cols), buf, compression="zstd")
    storage.put_bytes(f"vods/{vod_id}/signals.parquet", buf.getvalue(), "application/vnd.apache.parquet")


# ---------------------------------------------------------------- render

def render(job, gpu):
    clip_id = job["payload"]["clip_id"]
    clip = db.one("select cl.*, v.source_url, v.meta as vod_meta, u.plan, c.user_id from clips cl "
                  "join vods v on v.id=cl.vod_id join channels c on c.id=v.channel_id join users u on u.id=c.user_id "
                  "where cl.id=%s", clip_id)
    db.run("update clips set status='rendering' where id=%s", clip_id)
    style_rows = {str(r["id"]): r["spec"] for r in db.all_("select id, spec from caption_styles")}
    known = {**captions_ass.styles(), **style_rows}
    edl = validate(clip["edl"], style_ids=set(known))
    segs = segments(edl)
    free = clip["plan"] == "free"
    url = (clip["vod_meta"] or {}).get("media_url") or clip["source_url"]

    # Seconds per step, saved in the job result (visible on /admin/jobs) so slow renders can be traced.
    timings, t0 = {}, time.time()

    def lap(name):
        nonlocal t0
        timings[name] = round(time.time() - t0, 1)
        t0 = time.time()

    with tempfile.TemporaryDirectory() as d:
        src, ass, out, thumb = f"{d}/src.mp4", f"{d}/c.ass", f"{d}/out.mp4", f"{d}/t.jpg"
        vm = clip["vod_meta"] or {}
        if vm.get("upload_key"):
            # Seeks over HTTP range requests, so only the clip's part of the original is read.
            off = media.cut_section(storage.signed_url(vm["upload_key"], 3600), edl["source"]["start"],
                                    edl["source"]["end"], src, 720 if free else 1080)
        else:
            off = media.download_section(url, edl["source"]["start"], edl["source"]["end"], src, 720 if free else 1080)
        lap("download_s")
        fps = media.probe_fps(src)
        style = known[edl["captions"]["style_id"]]
        hook_style = known.get((edl.get("hook") or {}).get("style_id"), style)
        Path(ass).write_text(captions_ass.build(edl, segs, style, hook_style, WATERMARK if free else None))
        m = subprocess.run(compose.loudnorm_measure_command(edl, segs, src=src, src_offset=off, ffmpeg=FFMPEG),
                           capture_output=True, text=True, check=True)
        measured = compose.parse_loudnorm(m.stderr)
        lap("loudness_s")
        cmd = compose.command(edl, segs, src=src, src_offset=off, out=out, fps=30 if free else round(fps),
                              ass_path=ass, fonts_dir=FONTS_DIR, loudnorm_measured=measured, ffmpeg=FFMPEG)
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg render failed: {r.stderr[-1500:]}")
        lap("encode_s")

        # Thumbnail: frame at the peak with the hook text over it.
        peak_out = to_output(segs, (clip["edl"].get("zooms") or [{"at": 0}])[0]["at"]) or 0
        hook_ass = f"{d}/h.ass"
        hook_only = {**edl, "captions": {**edl["captions"], "enabled": False},
                     "hook": {**(edl.get("hook") or {"text": "", "style_id": edl["captions"]["style_id"]}), "until": 5}}
        Path(hook_ass).write_text(captions_ass.build(hook_only, segs, style, hook_style))
        subprocess.run([FFMPEG, "-hide_banner", "-y", "-ss", f"{peak_out:.2f}", "-i", out, "-frames:v", "1",
                        "-vf", f"subtitles=filename='{hook_ass}':fontsdir='{FONTS_DIR}'", "-q:v", "3", thumb],
                       capture_output=True)

        key = f"clips/{clip_id}"
        storage.upload(out, f"{key}/clip.mp4", "video/mp4")
        if Path(thumb).exists():
            storage.upload(thumb, f"{key}/thumb.jpg", "image/jpeg")
        lap("thumb_upload_s")

    db.run("update clips set status='rendered', r2_mp4_key=%s, r2_thumb_key=%s, rendered_at=now() where id=%s",
           f"{key}/clip.mp4", f"{key}/thumb.jpg", clip_id)
    db.run("insert into clip_events (clip_id, user_id, type, data) values (%s,%s,'rendered',%s)",
           clip_id, clip["user_id"], db.j({"duration": sum(s.out_dur for s in segs)}))
    db.run("insert into usage (user_id, period, hours_processed, renders) values (%s, to_char(now(),'YYYY-MM'), 0, 1) "
           "on conflict (user_id, period) do update set renders = usage.renders + 1", clip["user_id"])
    log.info("render %s timings %s", clip_id, timings)
    return {"mp4": f"{key}/clip.mp4", "timings": timings}, 0.0


# ---------------------------------------------------------------- maintenance

def cleanup(job, gpu):
    """Delete source media after 7 days and unsaved renders after 30 (spec 4); auto-publish trend drafts after 24 h."""
    old = db.all_("select id from vods where created_at < now() - interval '7 days' and r2_proxy_key is not null")
    for v in old:
        for k in ("audio.opus", "proxy.mp4", "chat.jsonl.gz", "words.json.gz"):
            storage.client().delete_object(Bucket=storage.bucket(), Key=f"vods/{v['id']}/{k}")
        storage.delete_prefix(f"vods/{v['id']}/original")
        db.set_vod(str(v["id"]), r2_audio_key=None, r2_proxy_key=None)
    stale = db.all_("select id from clips where r2_mp4_key is not null and not saved and rendered_at < now() - interval '30 days'")
    for c in stale:
        storage.delete_prefix(f"clips/{c['id']}/")
        db.run("update clips set r2_mp4_key=null, status='draft' where id=%s", c["id"])
    abandoned = db.all_("select id from vods where stage='uploading' and created_at < now() - interval '1 day'")
    for v in abandoned:  # upload started but never completed
        storage.delete_prefix(f"vods/{v['id']}/")
        db.run("delete from vods where id=%s", v["id"])
    db.run("update trend_reports set status='published' where status='draft' and created_at < now() - interval '24 hours'")
    return {"vods": len(old), "clips": len(stale)}, 0.0


def purge_user(job, gpu):
    """Account deletion: remove every R2 object, then the DB rows cascade."""
    user_id = job["payload"]["user_id"]
    for v in db.all_("select v.id from vods v join channels c on c.id=v.channel_id where c.user_id=%s", user_id):
        storage.delete_prefix(f"vods/{v['id']}/")
        for c in db.all_("select id from clips where vod_id=%s", v["id"]):
            storage.delete_prefix(f"clips/{c['id']}/")
    db.run("delete from users where id=%s", user_id)
    return {"deleted": user_id}, 0.0


def trends_job(job, gpu):
    from workers.trends import publish
    return publish.run_weekly(job["payload"].get("games")), 0.0


HANDLERS = {"hello": hello, "ingest": ingest, "analyze": analyze, "render": render,
            "cleanup": cleanup, "purge_user": purge_user, "trends": trends_job}
