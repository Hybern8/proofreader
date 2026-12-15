"""Personal dictionary, persisted in the user's app-data folder.

Windows: %APPDATA%\\Proofreader\\personal_dictionary.json
Elsewhere: ~/.proofreader/personal_dictionary.json
Override with the PROOFREADER_DATA_DIR environment variable (used by tests).
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def data_dir() -> Path:
    override = os.environ.get("PROOFREADER_DATA_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if os.name == "nt" and appdata:
        return Path(appdata) / "Proofreader"
    return Path.home() / ".proofreader"


class PersonalDictionary:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (data_dir() / "personal_dictionary.json")
        self.words: set[str] = set()
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.words = {str(w).strip().lower() for w in data if str(w).strip()}
        except (OSError, ValueError):
            self.words = set()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(sorted(self.words), indent=2, ensure_ascii=False),
            encoding="utf-8")

    def add(self, word: str) -> bool:
        """Add a word; returns True if it was new."""
        cleaned = word.strip().lower().strip(".,;:!?\"'()[]{}")
        if not cleaned or cleaned in self.words:
            return False
        self.words.add(cleaned)
        self.save()
        return True

    def __contains__(self, word: str) -> bool:
        return word.lower() in self.words

    def __len__(self) -> int:
        return len(self.words)
