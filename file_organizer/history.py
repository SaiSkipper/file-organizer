"""Applies planned operations and records them so they can be undone.

The history is a small JSON file inside the organized folder, so undo still works
after the program is closed.
"""

from __future__ import annotations

import json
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
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise ValueError(f"The history file {path.name} is damaged, so undo is not possible") from None


def _save_history(folder: Path, batches: list[dict]) -> None:
    path = history_path(folder)
    if batches:
        path.write_text(json.dumps(batches, indent=2, ensure_ascii=False), encoding="utf-8")
    elif path.exists():
        path.unlink()


def move_all(pairs: list[tuple[Path, Path]]) -> None:
    """Move every (source, target) pair, all or nothing.

    Files are first moved to temporary names, then to their targets. This makes
    swaps (a -> b, b -> a) and case-only renames (photo.jpg -> Photo.jpg) work, and
    lets everything be put back if one move fails.
    """
    state: list[list[Path]] = []  # [original, current location, target]
    try:
        for source, target in pairs:
            temporary = source.with_name(f".~fo-{uuid.uuid4().hex[:8]}-{source.name}")
            source.rename(temporary)
            state.append([source, temporary, target])
        for item in state:
            _, current, target = item
            if target.exists():
                raise FileExistsError(f"{target.name} already exists in {target.parent}")
            target.parent.mkdir(parents=True, exist_ok=True)
            current.rename(target)
            item[1] = target
    except OSError:
        for original, current, _ in reversed(state):
            try:
                current.rename(original)
            except OSError:
                pass
        raise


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
    move_all(pairs)

    batches = load_history(folder)
    batches.append({
        "time": datetime.now().isoformat(timespec="seconds"),
        "action": action,
        "moves": [[_relative(folder, s), _relative(folder, t)] for s, t in pairs],
    })
    _save_history(folder, batches)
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
        if current.exists():
            pairs.append((current, original))
        else:
            missing.append(target)  # moved or deleted by someone since

    move_all(pairs)
    remove_empty_dirs(folder, {current.parent for current, _ in pairs})
    batches.pop()
    _save_history(folder, batches)
    return UndoResult(batch["action"], batch["time"], len(pairs), missing)
