"""Builds the list of moves needed to organize a folder.

Nothing on disk is changed here: every function returns a plan that can be shown
to the user first and applied later by history.apply().
"""

from __future__ import annotations

import re
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .categories import Rules

HISTORY_FILE = ".file-organizer-history.json"
SYSTEM_FILES = {"desktop.ini", "thumbs.db", ".ds_store"}
DOWNLOADING = {".crdownload", ".part", ".partial", ".download", ".opdownload", ".aria2", ".tmp"}
_HIDDEN_FLAGS = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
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
    """Hidden files, OS files, Office lock files (~$report.docx) and unfinished downloads are never touched."""
    name = path.name.lower()
    return name.startswith((".", "~$")) or name in SYSTEM_FILES or path.suffix.lower() in DOWNLOADING


def is_hidden(path: Path) -> bool:
    """Marked as hidden or as a system file in Windows. Always False elsewhere."""
    try:
        return bool(getattr(path.lstat(), "st_file_attributes", 0) & _HIDDEN_FLAGS)
    except OSError:
        return False


def natural_key(path: Path) -> tuple[list[str | int], str]:
    """Sorts like a file manager: photo.jpg, photo2.jpg, photo10.jpg."""
    parts = re.split(r"(\d+)", path.stem.lower())
    return [int(part) if index % 2 else part for index, part in enumerate(parts)], path.suffix.lower()


def list_files(folder: Path) -> list[Path]:
    """Files directly inside the folder, sorted by name. Sub-folders and links are left alone."""
    files = (path for path in folder.iterdir()
             if path.is_file() and not path.is_symlink() and not is_ignored(path) and not is_hidden(path))
    return sorted(files, key=natural_key)


def modified(path: Path) -> datetime:
    seconds = path.stat().st_mtime
    try:
        return datetime.fromtimestamp(seconds)
    except (OSError, OverflowError, ValueError):  # Windows refuses dates before 1970
        return datetime(1970, 1, 1) + timedelta(seconds=max(-6e10, min(seconds, 2e11)))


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
    files = [(path, destination(path, strategy, rules)) for path in list_files(folder)]
    used = {subfolder: names_in(folder / subfolder) for _, subfolder in files}

    # Files whose own name is free keep it. Only then do the others get a number, so that "photo.jpg"
    # does not take the name of a "photo (2).jpg" that is moving to the same folder.
    names: dict[Path, str] = {}
    for path, subfolder in files:
        if path.name.lower() not in used[subfolder]:
            names[path] = path.name
            used[subfolder].add(path.name.lower())
    for path, subfolder in files:
        if path not in names:
            names[path] = free_name(path.name, used[subfolder])
            used[subfolder].add(names[path].lower())
    return [Operation(path, folder / subfolder / names[path], subfolder.as_posix()) for path, subfolder in files]
