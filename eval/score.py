"""Highlight-detection eval (spec 13).

    python -m eval.score eval/labels           # labels/*.json, one per VOD

Each label file: {"vod_id": "<db vods.id>", "game": "gta-v",
                  "moments": [{"start": 3605.0, "end": 3640.0}, ...]}   # the human's best 10
Prints precision@10 per game, the audio-only check, and exits non-zero if targets are missed.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

TARGET_P10 = 0.6
FAMILIES = ("chat", "audio", "speech", "gameplay")


def overlap_ratio(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Overlap as a fraction of the detected clip's length."""
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    return inter / max(1e-9, a[1] - a[0])


def precision_at_10(detected: list[tuple[float, float]], human: list[tuple[float, float]]) -> float:
    top = detected[:10]
    if not top:
        return 0.0
    hits = sum(any(overlap_ratio(d, h) >= 0.5 for h in human) for d in top)
    return hits / len(top)


def audio_only(families: dict) -> bool:
    active = [f for f in FAMILIES if (families or {}).get(f, 0) > 0.5]
    return active == ["audio"]


def main(label_dir: str) -> int:
    from workers import db
    per_game, audio_only_hits, ok = defaultdict(list), 0, True
    for p in sorted(Path(label_dir).glob("*.json")):
        lab = json.loads(p.read_text())
        rows = db.all_("select c.start_s, c.end_s, c.family_scores from clips cl join candidates c on c.id = cl.candidate_id "
                       "where cl.vod_id=%s order by cl.rank limit 10", lab["vod_id"])
        det = [(r["start_s"], r["end_s"]) for r in rows]
        per_game[lab["game"]].append(precision_at_10(det, [(m["start"], m["end"]) for m in lab["moments"]]))
        audio_only_hits += sum(audio_only((r["family_scores"] or {}).get("families")) for r in rows)
    print(f"{'game':<20}{'vods':>6}{'p@10':>8}")
    allp = []
    for g, ps in sorted(per_game.items()):
        allp += ps
        print(f"{g:<20}{len(ps):>6}{sum(ps) / len(ps):>8.2f}")
    mean = sum(allp) / len(allp) if allp else 0.0
    print(f"{'ALL':<20}{len(allp):>6}{mean:>8.2f}   target >= {TARGET_P10}")
    print(f"audio-only clips in top 10s: {audio_only_hits} (target 0)")
    if mean < TARGET_P10 or audio_only_hits:
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "eval/labels"))
