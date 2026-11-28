"""Voice presets are data (packages/shared/presets/voice_presets.json), not code."""
import json
from functools import cache
from pathlib import Path

PRESETS_PATH = Path(__file__).resolve().parents[2] / "packages/shared/presets/voice_presets.json"


@cache
def presets() -> dict[str, dict]:
    return {p["id"]: p for p in json.loads(PRESETS_PATH.read_text())}


def preset(preset_id: str) -> dict:
    try:
        return presets()[preset_id]
    except KeyError:
        raise ValueError(f"unknown voice preset: {preset_id}") from None
