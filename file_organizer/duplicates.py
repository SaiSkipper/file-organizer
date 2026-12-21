"""Finds files with identical content, whatever their names."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .planner import Operation, free_name, is_ignored, names_in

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
    for path in folder.rglob("*"):
        relative = path.relative_to(folder)
        if relative.parts[0] == DUPLICATES_FOLDER or any(is_ignored(Path(part)) for part in relative.parts):
            continue
        if path.is_file():
            yield path


def find_duplicates(folder: Path) -> list[DuplicateGroup]:
    # Only files of the same size can be identical, so most files are never read.
    by_size: dict[int, list[Path]] = defaultdict(list)
    for path in iter_files(folder):
        size = path.stat().st_size
        if size:
            by_size[size].append(path)

    groups = []
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for path in paths:
            by_hash[file_hash(path)].append(path)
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
