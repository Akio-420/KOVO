"""
Identifier sanitisation for filesystem-backed names (SECURITY C3).

Sub-agent and skill names are used directly as directory components. Without
validation, a name like ``../../.claude`` or ``../../../etc`` lets an
attacker-authored create request escape the intended tree. This enforces a
strict, traversal-proof identifier.
"""
from __future__ import annotations

import re

_VALID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class InvalidName(ValueError):
    """Raised when a user-supplied name is not a safe identifier."""


def sanitize_name(name: str) -> str:
    """Return a validated lowercase identifier or raise InvalidName.

    Allowed: 1–64 chars, ``[a-z0-9_-]``, must start with an alphanumeric.
    Rejects path separators, traversal, dotfiles, and empty/oversized input.
    """
    n = (name or "").strip().lower()
    if "/" in n or "\\" in n or ".." in n or n.startswith("."):
        raise InvalidName(f"Invalid name {name!r}: path separators/traversal not allowed")
    if not _VALID.match(n):
        raise InvalidName(
            f"Invalid name {name!r}: use 1–64 chars of [a-z0-9_-], starting with a letter or digit"
        )
    return n
