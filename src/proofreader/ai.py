"""Optional AI checking — interface only in v1 (hybrid plan).

V1 is fully offline: nothing in this module makes network calls and no API
keys are stored or requested. A future version can implement
:class:`AIChecker` with a provider of the user's choosing; the GUI already
has a disabled "Optional AI check" button wired to this interface so the
feature can be switched on without redesigning the app.
"""

from __future__ import annotations

from typing import Protocol

from .engine import Issue


class AIChecker(Protocol):
    """Interface a future AI checker must implement."""

    name: str

    def is_available(self) -> bool:
        ...

    def check(self, text: str) -> list[Issue]:
        ...


class DisabledAIChecker:
    """V1 placeholder: present in the UI, deliberately inert."""

    name = "Optional AI check — coming later"

    def is_available(self) -> bool:
        return False

    def check(self, text: str) -> list[Issue]:
        return []
