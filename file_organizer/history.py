"""Applies planned operations and records them so they can be undone.

The history is a small JSON file inside the organized folder, so undo still works
after the program is closed.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .planner import HISTORY_FILE, Operation


@dataclass
class UndoResult:
    action: str
    time: str
    restored: int
    missing: list[str] = field(default_factory=list)


def history_path(folder: Path) -> Path:
    return folder / HISTORY_FILE


def load_history(folder: Path) -> list[dict]:
    path = history_path(folder)
    if not path.exists():
        return []
    try:
        batches = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        batches = None
    if not _is_history(batches):
        raise ValueError(f"The history file {path.name} is damaged, so undo is not possible. "
                         "Delete it to start a new one")
    return batches


def _is_history(batches: object) -> bool:
    return isinstance(batches, list) and all(
        isinstance(batch, dict) and isinstance(batch.get("time"), str) and isinstance(batch.get("action"), str)
        and isinstance(batch.get("moves"), list)
        and all(isinstance(move, list) and len(move) == 2 and all(isinstance(name, str) for name in move)
                for move in batch["moves"])
        for batch in batches
    )


def _save_history(folder: Path, batches: list[dict]) -> None:
    path = history_path(folder)
    if batches:
        # Written beside the old one and swapped in, so a crash or a full disk cannot leave half a file.
        new = path.with_name(path.name + ".new")
        new.write_text(json.dumps(batches, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(new, path)
    elif path.exists():
        path.unlink()


def move_all(pairs: list[tuple[Path, Path]]) -> None:
    """Move every (source, target) pair, all or nothing.

    A file goes straight to its target, unless its place is needed first: a swap (a -> b, b -> a), a
    case-only rename (photo.jpg -> Photo.jpg), or a file called "Images" beside a new folder "Images".
    Those step aside under a temporary name. If one move fails, everything is put back.
    """
    needed = {_key(place) for _, target in pairs for place in (target, *target.parents)}
    moved: list[tuple[Path, Path]] = []  # (from, to), in the order they happened
    created: list[Path] = []

    def move(source: Path, target: Path) -> None:
        source.rename(target)
        moved.append((source, target))

    def finish(source: Path, target: Path) -> None:
        if target.exists():
            raise FileExistsError(f"{target.name} already exists in {target.parent}")
        missing = [d for d in (target.parent, *target.parent.parents) if not d.exists()]
        for directory in reversed(missing):
            directory.mkdir()
            created.append(directory)
        move(source, target)

    try:
        direct, aside = [], []
        for source, target in pairs:
            in_the_way = target.is_dir()  # undo: the file "Images" comes back once the folder is empty
            if in_the_way or _key(source) in needed:
                temporary = (target if in_the_way else source).with_name(
                    f".~fo-{uuid.uuid4().hex[:8]}-{source.name[-200:]}")
                move(source, temporary)
                aside.append((temporary, target))
            else:
                direct.append((source, target))
        for source, target in direct:
            finish(source, target)
        for source, target in aside:
            if target.is_dir() and not any(target.iterdir()):
                target.rmdir()
            finish(source, target)
    except OSError:
        for source, target in reversed(moved):
            try:
                source.parent.mkdir(parents=True, exist_ok=True)
                target.rename(source)
            except OSError:
                pass
        for directory in reversed(created):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise


def _key(path: Path) -> str:
    return str(path).lower()  # Windows and macOS ignore case in file names


def remove_empty_dirs(folder: Path, directories: set[Path]) -> None:
    """Delete directories left empty, walking up but never past the organized folder."""
    for directory in sorted(directories, key=lambda d: len(d.parts), reverse=True):
        while directory != folder and folder in directory.parents and directory.is_dir():
            if any(directory.iterdir()):
                break
            directory.rmdir()
            directory = directory.parent


def _inside(folder: Path, relative: str) -> Path:
    """A path read from the history file, refused unless it stays inside the folder.

    The history file travels with the folder, so a folder someone else shares may
    bring a doctored one: undo must never move a file into or out of another place."""
    path = folder / relative
    root = folder.resolve()
    resolved = path.resolve()
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError(f"The history file {HISTORY_FILE} points outside this folder, so undo is not possible")
    return path


def _relative(folder: Path, path: Path) -> str:
    return path.relative_to(folder).as_posix()


def apply(folder: Path, operations: list[Operation], action: str) -> int:
    """Carry out a plan and add it to the folder's history. Returns how many files changed."""
    if not operations:
        return 0
    pairs = [(op.source, op.target) for op in operations]

    # The history is written first: nothing moves unless it can be undone, even after a power cut half-way.
    before = load_history(folder)
    batches = [*before, {
        "time": datetime.now().isoformat(timespec="seconds"),
        "action": action,
        "moves": [[_relative(folder, s), _relative(folder, t)] for s, t in pairs],
    }]
    _save_history(folder, batches)
    try:
        move_all(pairs)
    except OSError:
        _save_history(folder, before)
        raise
    return len(pairs)


def undo_last(folder: Path) -> UndoResult:
    """Put back the files changed by the most recent action."""
    batches = load_history(folder)
    if not batches:
        raise LookupError("There is nothing to undo in this folder")

    batch = batches[-1]
    pairs, missing = [], []
    for source, target in reversed(batch["moves"]):
        current, original = _inside(folder, target), _inside(folder, source)
        if current.is_file():
            pairs.append((current, original))
        elif not original.is_file():  # already in its place when the action was cut short
            missing.append(target)  # moved or deleted by someone since

    move_all(pairs)
    remove_empty_dirs(folder, {current.parent for current, _ in pairs})
    batches.pop()
    _save_history(folder, batches)
    return UndoResult(batch["action"], batch["time"], len(pairs), missing)
