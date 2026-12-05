"""Weekly per-game trend run (spec 9.3): collect -> features -> aggregate -> styles -> brief -> draft report."""
import json
import logging
from datetime import date

import numpy as np

from workers import db, games
from workers.env import MODEL_FINAL
from workers.llm import Cost, CreditExhausted, json_call
from workers.trends import analyze, collect

log = logging.getLogger("clipforge.trends")


def iso_week(d: date | None = None) -> str:
    y, w, _ = (d or date.today()).isocalendar()
    return f"{y}w{w:02d}"


def run_game(slug: str, cost: Cost) -> dict:
    g = games.by_slug(slug)
    week = iso_week()
    row = db.one("select id from games where slug=%s", slug)
    if not row:
        return {"skipped": slug}
    game_id = row["id"]
    examples = []
    for src in (lambda: collect.youtube_shorts(g["name"]), lambda: collect.twitch_clips(g)):
        try:
            examples += src()
        except Exception as e:
            log.warning("%s source failed: %s", slug, e)

    for e in examples:
        text = f"{e['title']} {e['description']}"
        e["features"] = {"duration_s": e["duration_s"], "hook_pattern": analyze.hook_pattern(e["title"]),
                         "moment_type": analyze.moment_type(text), "hashtags": analyze.hashtags(text),
                         "voice_fx": analyze.voice_fx_from_text(text)}
    # Vision only on the top 30 by performance (cost bound).
    styles = []
    for e in sorted(examples, key=lambda e: -e["metrics"].get("views_per_hour", 0))[:30]:
        if e.get("thumb") and (s := analyze.caption_style_from_image(e["thumb"], cost)):
            e["features"]["caption_style"] = s
            styles.append((analyze.to_style(s, "x", "x"), e["metrics"].get("views_per_hour", 1)))

    db.run("delete from trend_examples where game_id=%s and week=%s", game_id, week)
    for e in examples:
        db.run("insert into trend_examples (game_id, week, source, url, metrics, features) values (%s,%s,%s,%s,%s,%s)",
               game_id, week, e["source"], e["url"], db.j(e["metrics"]), db.j(e["features"]))

    agg = analyze.aggregate(examples)
    style_ids = []
    db.run("delete from caption_styles where game_id=%s and week=%s and source='trend'", game_id, week)
    if styles:
        X = np.array([analyze.style_vector(s) for s, _ in styles])
        wts = np.array([w for _, w in styles], dtype=float)
        labels, _ = analyze.kmeans(X, 3, wts)
        clusters = sorted(set(labels), key=lambda j: -wts[labels == j].sum())[:3]
        for rank_i, j in enumerate(clusters, 1):
            best = max((i for i in range(len(styles)) if labels[i] == j), key=lambda i: wts[i])  # top performer
            sid = f"trend_{slug.replace('-', '_')}_{week}_{'abc'[rank_i - 1]}"
            spec = {**styles[best][0], "id": sid, "name": f"Trending in {g['name']} #{rank_i}"}
            db.run("insert into caption_styles (id, name, spec, source, game_id, week, rank) values (%s,%s,%s,'trend',%s,%s,%s)",
                   sid, spec["name"], db.j(spec), game_id, week, rank_i)
            style_ids.append(sid)

    brief = ""
    if agg:
        try:
            r = json_call(MODEL_FINAL, 'You write a 5-bullet brief for streamers. Reply with JSON only: {"bullets":["..."]}',
                          f"What's working in {g['name']} short-form clips this week? Data: {json.dumps(agg)[:20000]}",
                          max_tokens=800, cost=cost)
            brief = "\n".join(f"- {b}" for b in r.get("bullets", [])[:5])
        except CreditExhausted:
            raise
        except Exception as e:
            log.warning("brief failed: %s", e)

    prev = db.one("select aggregates from trend_reports where game_id=%s and week<%s order by week desc limit 1", game_id, week)
    if prev and prev["aggregates"] and agg:
        agg["rising_hashtags"] = [h for h in agg["hashtags"] if h not in set(prev["aggregates"].get("hashtags", []))]
        prev_hooks = {h["value"] for h in prev["aggregates"].get("hook_patterns", [])[:3]}
        agg["rising_hooks"] = [h["value"] for h in agg["hook_patterns"][:3] if h["value"] not in prev_hooks]

    db.run("delete from trend_reports where game_id=%s and week=%s", game_id, week)
    db.run("insert into trend_reports (game_id, week, status, brief, aggregates, style_ids) values (%s,%s,'draft',%s,%s,%s)",
           game_id, week, brief, db.j(agg), style_ids)
    if agg.get("ideal_length"):  # feeds clip length targets for this game
        db.run("update games set config = jsonb_set(coalesce(config,'{}'), '{trend_length}', %s) where id=%s",
               db.j(agg["ideal_length"]), game_id)
    return {"game": slug, "examples": len(examples), "styles": len(style_ids)}


def run_weekly(slugs: list[str] | None = None) -> dict:
    cost = Cost()
    results = []
    for s in slugs or [r["slug"] for r in db.all_("select slug from games where tracked")]:
        try:
            results.append(run_game(s, cost))
        except CreditExhausted:
            raise
        except Exception as e:
            log.exception("trend run failed for %s", s)
            results.append({"game": s, "error": str(e)})
    return {"results": results, "llm_usd": round(cost.usd, 3)}
