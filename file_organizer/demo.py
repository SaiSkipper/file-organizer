"""Creates a realistic messy folder to try the organizer on safely."""

from __future__ import annotations

import os
import random
import shutil
import tempfile
import time
from pathlib import Path

MARKER = ".file-organizer-demo"  # lets us recreate the folder without risk of deleting anything else
DEFAULT_LOCATION = Path(tempfile.gettempdir()) / "file-organizer-demo"

# (name, size in KB); names with the same "content" key get identical bytes.
FILES = [
    ("IMG_20251103_142233.jpg", 240), ("IMG_20251103_142240.jpg", 251), ("IMG_20260714_183012.jpg", 198),
    ("Screenshot 2026-11-02 101533.png", 120), ("Screenshot 2026-11-28 090211.png", 96),
    ("vacation.jpg", 310), ("vacation (1).jpg", 310), ("logo.svg", 6), ("profile picture.webp", 44),
    ("funny cat.gif", 180),
    ("CV.pdf", 88), ("CV - Copy.pdf", 88), ("Cover Letter.docx", 32), ("invoice_march.pdf", 54),
    ("invoice_april.pdf", 55), ("notes.txt", 2), ("meeting notes.md", 3), ("presentation FINAL final.pptx", 420),
    ("contract-signed.pdf", 140),
    ("budget 2026.xlsx", 28), ("sales_data.csv", 64), ("grades.xls", 22),
    ("song.mp3", 520), ("song (2).mp3", 520), ("voice message.m4a", 90), ("podcast episode 12.mp3", 610),
    ("screen recording.mp4", 900), ("birthday.mov", 760), ("tutorial.mkv", 840),
    ("project.zip", 300), ("backup_2025.rar", 450), ("photos.7z", 380),
    ("script.py", 4), ("index.html", 6), ("style.css", 3), ("data.json", 12),
    ("python-3.14.0-amd64.exe", 700), ("Discord Setup.exe", 650), ("vscode-installer.msi", 680),
    ("Roboto-Regular.ttf", 160), ("random_file.xyz", 10), ("README", 1),
]
SAME_CONTENT = {"vacation (1).jpg": "vacation.jpg", "CV - Copy.pdf": "CV.pdf", "song (2).mp3": "song.mp3"}


def create_demo_folder(target: Path = DEFAULT_LOCATION, seed: int = 7) -> Path:
    """(Re)create the demo folder and return its path."""
    if target.exists():
        if not (target / MARKER).exists():
            raise FileExistsError(f"{target} already exists and is not a demo folder")
        shutil.rmtree(target)
    target.mkdir(parents=True)
    (target / MARKER).write_text("Demo folder created by file-organizer. Safe to delete.\n", encoding="utf-8")

    rng = random.Random(seed)
    contents: dict[str, bytes] = {}
    now = time.time()
    for name, size_kb in FILES:
        original = SAME_CONTENT.get(name)
        data = contents[original] if original else rng.randbytes(size_kb * 1024)
        contents[name] = data
        path = target / name
        path.write_bytes(data)
        days_ago = rng.randint(3, 420) if not original else rng.randint(0, 2)
        stamp = now - days_ago * 86_400 - rng.randint(0, 86_399)
        os.utime(path, (stamp, stamp))

    old = target / "Old stuff"  # existing sub-folders are left alone by "organize"
    old.mkdir()
    (old / "vacation copy.jpg").write_bytes(contents["vacation.jpg"])
    (old / "old notes.txt").write_bytes(rng.randbytes(1500))
    return target
