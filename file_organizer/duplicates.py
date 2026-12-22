"""Finds files with identical content, whatever their names."""

from __future__ import annotations

import hashlib
import os
import stat
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .planner import Operation, free_name, is_hidden, is_ignored, names_in

DUPLICATES_FOLDER = "Duplicates"
CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class DuplicateGroup:
    files: tuple[Path, ...]  # oldest first: the first one is kept
    size: int

    @property
    def keep(self) -> Path:
        return self.files[0]

    @property
    def extras(self) -> tuple[Path, ...]:
        return self.files[1:]

    @property
    def wasted(self) -> int:
        return self.size * len(self.extras)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(folder: Path) -> Iterator[Path]:
    """Every file in the folder and its sub-folders, except hidden ones and the Duplicates folder."""
    for directory, folders, files in os.walk(folder):  # does not follow links to other folders
        here = Path(directory)
        folders[:] = [name for name in folders if not is_ignored(Path(name)) and not is_hidden(here / name)
                      and not (here == folder and name == DUPLICATES_FOLDER)]
        for name in files:
            path = here / name
            if not is_ignored(path) and not is_hidden(path) and path.is_file() and not path.is_symlink():
                yield path


def _only_online(info: os.stat_result) -> bool:
    """A OneDrive file that is not on this computer: reading it would download it."""
    return bool(getattr(info, "st_file_attributes", 0) & (stat.FILE_ATTRIBUTE_OFFLINE | 0x400000))


def find_duplicates(folder: Path, skipped: list[Path] | None = None) -> list[DuplicateGroup]:
    """Groups of identical files. Files that could not be compared (no permission, open in another
    program, only online) are added to ``skipped``."""
    skipped = [] if skipped is None else skipped
    # Only files of the same size can be identical, so most files are never read.
    by_size: dict[int, list[Path]] = defaultdict(list)
    seen: set[tuple[int, int]] = set()
    for path in iter_files(folder):
        try:
            info = path.stat()
        except OSError:
            skipped.append(path)
            continue
        if _only_online(info):
            skipped.append(path)
            continue
        if info.st_nlink > 1 and info.st_ino:  # two names of one file: a second one takes no space
            if (info.st_dev, info.st_ino) in seen:
                continue
            seen.add((info.st_dev, info.st_ino))
        if info.st_size:
            by_size[info.st_size].append(path)

    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for path in paths:
            try:
                by_hash[file_hash(path)].append(path)
            except OSError:
                skipped.append(path)
        for same in by_hash.values():
            if len(same) > 1:
                same.sort(key=lambda p: (p.stat().st_mtime, len(p.name), p.name.lower()))
                groups.append(DuplicateGroup(tuple(same), size))

    groups.sort(key=lambda group: (-group.wasted, str(group.keep).lower()))
    return groups


def plan_duplicates(folder: Path, groups: list[DuplicateGroup]) -> list[Operation]:
    """Move every copy except the oldest into a "Duplicates" folder (nothing is deleted)."""
    target_dir = folder / DUPLICATES_FOLDER
    used = names_in(target_dir)
    plan = []
    for group in groups:
        for extra in group.extras:
            name = free_name(extra.name, used)
            used.add(name.lower())
            plan.append(Operation(extra, target_dir / name, f"same as {group.keep.relative_to(folder).as_posix()}"))
    return plan
