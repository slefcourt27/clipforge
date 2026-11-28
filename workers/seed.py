"""Upsert config data (games, base caption styles, voice presets) into the DB. Safe to re-run.
    python -m workers.seed"""
from workers import db, games
from workers.render.captions_ass import styles
from workers.render.voicefx import presets


def main():
    for g in games.all_games().values():
        db.run("insert into games (slug, name, platform_game_ids, config, tracked) values (%s,%s,%s,%s,true) "
               "on conflict (slug) do update set name=excluded.name, platform_game_ids=excluded.platform_game_ids, "
               "config=excluded.config", g["slug"], g["name"], db.j({"twitch": g.get("twitch_game_ids", [])}), db.j(g))
    for s in styles().values():
        db.run("insert into caption_styles (id, name, spec, source) values (%s,%s,%s,'base') "
               "on conflict (id) do update set name=excluded.name, spec=excluded.spec", s["id"], s["name"], db.j(s))
    for p in presets().values():
        db.run("insert into voice_presets (id, name, spec) values (%s,%s,%s) "
               "on conflict (id) do update set name=excluded.name, spec=excluded.spec", p["id"], p["name"], db.j(p))
    print(f"seeded {len(games.all_games())} games, {len(styles())} styles, {len(presets())} voice presets")


if __name__ == "__main__":
    main()
