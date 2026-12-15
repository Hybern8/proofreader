"""Proofreader — offline-first proofreading for Windows.

V1 runs entirely on the user's PC: no network calls, no API keys, and the
text being checked never leaves the machine. An optional AI checker can be
added later behind the interface in :mod:`proofreader.ai`.
"""

from .dictionary import PersonalDictionary
from .engine import Issue, Stats, apply_fix, apply_safe_fixes, check_text, compute_stats
from .spelling import SpellingService

__version__ = "0.1.0"

__all__ = [
    "Issue",
    "PersonalDictionary",
    "SpellingService",
    "Stats",
    "apply_fix",
    "apply_safe_fixes",
    "check_text",
    "compute_stats",
    "__version__",
]
