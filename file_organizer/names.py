"""Which file and folder names are allowed."""

from __future__ import annotations

import re

INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = {"con", "prn", "aux", "nul"} | {f"{port}{n}" for port in ("com", "lpt") for n in range(1, 10)}
MAX_LENGTH = 240  # systems stop at 255; the rest leaves room for " (2)" and a temporary name


def problem_with(name: str) -> str | None:
    """Why a name cannot be used on every system, or None when it is fine."""
    if not name.strip(" ."):
        return "is empty or only dots"
    if INVALID_CHARS.search(name):
        return "contains characters that are not allowed in file names"
    if name.split(".")[0].strip().lower() in RESERVED:
        return "is a name reserved by Windows"
    if len(name) > MAX_LENGTH:
        return f"is too long ({len(name)} characters, the limit is {MAX_LENGTH})"
    return None
