"""Per-game config (YAML): keywords, HUD regions, OCR terms, weights. Data, not code."""
from functools import cache
from pathlib import Path

import yaml

DIR = Path(__file__).parent


@cache
def default() -> dict:
    return yaml.safe_load((DIR / "_default.yaml").read_text())


@cache
def all_games() -> dict[str, dict]:
    out = {}
    for p in sorted(DIR.glob("[!_]*.yaml")):
        g = yaml.safe_load(p.read_text())
        out[g["slug"]] = {**default(), **g, "weights": {**default()["weights"], **g.get("weights", {})}}
    return out


def by_slug(slug: str | None) -> dict:
    return all_games().get(slug or "", {**default(), "slug": "other", "name": "Other"})


def by_twitch_id(game_id: str | None) -> dict:
    for g in all_games().values():
        if str(game_id) in g.get("twitch_game_ids", []):
            return g
    return by_slug(None)


def by_name(name: str | None) -> dict:
    n = (name or "").lower()
    for g in all_games().values():
        if g["name"].lower() == n or g["slug"] == n:
            return g
    return by_slug(None)
