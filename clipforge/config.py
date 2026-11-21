"""Settings read from the environment (and an optional .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    anthropic_key: str
    model: str
    whisper_key: str
    whisper_base_url: str
    whisper_model: str

    @property
    def db_path(self) -> Path:
        return self.data_dir / "clipforge.db"

    @property
    def ranker_path(self) -> Path:
        return self.data_dir / "ranker.json"


def get_settings() -> Settings:
    _load_dotenv()
    data_dir = Path(os.environ.get("CLIPFORGE_DATA_DIR", "./data")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        anthropic_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        model=os.environ.get("CLIPFORGE_MODEL", "claude-opus-5-5"),
        whisper_key=os.environ.get("WHISPER_API_KEY", ""),
        whisper_base_url=os.environ.get("WHISPER_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        whisper_model=os.environ.get("WHISPER_MODEL", "whisper-1"),
    )
