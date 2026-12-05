from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest


def make_file(folder: Path, name: str, content: bytes | str = b"x", modified: datetime | None = None) -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    if modified:
        stamp = modified.timestamp()
        os.utime(path, (stamp, stamp))
    return path


def names(folder: Path) -> set[str]:
    """Every file below folder as a relative POSIX path (hidden history file excluded)."""
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")
            if p.is_file() and not p.name.startswith(".")}


@pytest.fixture
def messy(tmp_path: Path) -> Path:
    folder = tmp_path / "Downloads"
    folder.mkdir()
    make_file(folder, "photo.jpg", "img-1", datetime(2026, 3, 14, 10, 0))
    make_file(folder, "Report.PDF", "pdf", datetime(2025, 12, 1, 9, 0))
    make_file(folder, "song.mp3", "mp3", datetime(2026, 3, 2, 8, 0))
    make_file(folder, "data.csv", "a,b", datetime(2026, 1, 20, 8, 0))
    make_file(folder, "mystery.xyz", "?", datetime(2026, 1, 20, 8, 0))
    make_file(folder, "desktop.ini", "system file")
    make_file(folder, ".hidden", "secret")
    make_file(folder, "Projects/keep-me.txt", "already sorted")
    return folder
