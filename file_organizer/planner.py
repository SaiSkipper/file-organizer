"""Builds the list of moves needed to organize a folder.

Nothing on disk is changed here: every function returns a plan that can be shown
to the user first and applied later by history.apply().
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .categories import Rules

HISTORY_FILE = ".file-organizer-history.json"
SYSTEM_FILES = {"desktop.ini", "thumbs.db", ".ds_store"}
STRATEGIES = {
    "type": "By file type",
    "date": "By month modified",
    "type-date": "By type, then year",
}


@dataclass(frozen=True)
class Operation:
    """Move or rename one file."""

    source: Path
    target: Path
    reason: str = ""


def is_ignored(path: Path) -> bool:
    """Hidden files, OS files and Office lock files (~$report.docx) are never touched."""
    name = path.name.lower()
    return name.startswith((".", "~$")) or name in SYSTEM_FILES


def list_files(folder: Path) -> list[Path]:
    """Files directly inside the folder, sorted by name. Sub-folders are left alone."""
    files = (path for path in folder.iterdir() if path.is_file() and not is_ignored(path))
    return sorted(files, key=lambda path: path.name.lower())


def modified(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime)


def free_name(name: str, used: set[str]) -> str:
    """Return name, or "name (2).ext", "name (3).ext"… if it is already used.

    `used` holds lower-case names because Windows and macOS ignore case in file names.
    """
    if name.lower() not in used:
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    number = 2
    while f"{stem} ({number}){suffix}".lower() in used:
        number += 1
    return f"{stem} ({number}){suffix}"


def names_in(directory: Path) -> set[str]:
    return {path.name.lower() for path in directory.iterdir()} if directory.is_dir() else set()


def destination(path: Path, strategy: str, rules: Rules) -> Path:
    """Sub-folder (relative to the organized folder) that the file should go to."""
    if strategy == "type":
        return Path(rules.category_for(path))
    when = modified(path)
    if strategy == "date":
        return Path(f"{when:%Y}") / f"{when:%m} {when:%B}"
    if strategy == "type-date":
        return Path(rules.category_for(path)) / f"{when:%Y}"
    raise ValueError(f"unknown strategy {strategy!r}, choose from: {', '.join(STRATEGIES)}")


def plan_organize(folder: Path, strategy: str = "type", rules: Rules | None = None) -> list[Operation]:
    rules = rules or Rules()
    used: dict[Path, set[str]] = {}
    plan = []
    for path in list_files(folder):
        subfolder = destination(path, strategy, rules)
        target_dir = folder / subfolder
        taken = used.setdefault(target_dir, names_in(target_dir))
        name = free_name(path.name, taken)
        taken.add(name.lower())
        plan.append(Operation(path, target_dir / name, subfolder.as_posix()))
    return plan
