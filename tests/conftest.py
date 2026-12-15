import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from proofreader import SpellingService  # noqa: E402


@pytest.fixture(scope="session")
def spelling() -> SpellingService:
    return SpellingService()
