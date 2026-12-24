# File Organizer

[![tests](https://github.com/SaiSkipper/file-organizer/actions/workflows/tests.yml/badge.svg)](https://github.com/SaiSkipper/file-organizer/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-none-lightgrey)

A desktop app and command-line tool that tidies up messy folders like *Downloads*:

- **Organize**: sort loose files into folders by type (`Images/`, `Documents/`…), by month, or both
- **Rename** many files at once with regular expressions, templates and clean-ups
- **Find duplicates** by comparing file contents, not names
- **Undo** any of it, even after the app was closed

Nothing is ever deleted or overwritten, and every change is shown as a preview first.

![Organize tab](docs/screenshots/organize.png)

| Bulk rename with a live preview | Duplicate finder |
|---|---|
| ![Rename tab](docs/screenshots/rename.png) | ![Duplicates tab](docs/screenshots/duplicates.png) |

Pure Python (standard library only, the window uses Tkinter), so it runs anywhere Python 3.10+ is installed.

## Download for Windows

**[Download FileOrganizer-windows.zip](https://github.com/SaiSkipper/file-organizer/releases/latest/download/FileOrganizer-windows.zip)**,
extract it and start `FileOrganizer.exe`. Python is not needed.

The program is built from this code by [GitHub Actions](.github/workflows/release.yml), but it is not signed with a
paid certificate. Windows may warn about it, and Smart App Control refuses to start it. If so, use Python as below.

## Installation

```bash
git clone https://github.com/SaiSkipper/file-organizer.git
cd file-organizer
pip install -e .
```

This installs two commands: `file-organizer-app` (the window) and `file-organizer` (the terminal version).
Without installing, use `python -m file_organizer.gui` or `python -m file_organizer`.
On Windows you can also double-click `app.pyw`.

## Desktop app

1. Click **Choose folder…**, or **Try a demo folder** to experiment on a generated messy folder
   (created in your temp directory, your own files are not touched).
2. Pick a tab:
   - **Organize**: choose *By file type*, *By month modified* or *By type, then year* and check the preview.
   - **Rename**: type a regular expression, a template, or pick a letter case. The preview updates as you type,
     and invalid patterns are explained instead of crashing.
   - **Duplicates**: scan the folder (sub-folders included). The oldest copy of each file is kept, the others
     can be moved into a `Duplicates` folder for you to review.
3. Press the blue button to apply. **↶ Undo last change** reverts the most recent action, one step at a time.

## Command line

```bash
# See what would happen, then do it (asks for confirmation)
file-organizer organize ~/Downloads --dry-run
file-organizer organize ~/Downloads --by type-date

# IMG_20260314_101500.jpg  ->  Photo 2026-03-14.jpg
file-organizer rename ~/Pictures --only "IMG_*" --find "IMG_(\d{4})(\d\d)(\d\d)_\d+" --replace "Photo \1-\2-\3"

# Holiday 001.jpg, Holiday 002.jpg, ...
file-organizer rename ~/Pictures/trip --template "Holiday {n:03}"

# "My Cool File.TXT"  ->  "my_cool_file.txt"
file-organizer rename ~/Documents --case lower --spaces "_"

# List duplicates, then move the copies aside
file-organizer duplicates ~/Downloads
file-organizer duplicates ~/Downloads --move

# What has been done here, and revert the last action
file-organizer history ~/Downloads
file-organizer undo ~/Downloads
```

Add `--yes` to skip the confirmation (useful in scripts) and `--help` after any command for all options.

### Template placeholders

| Placeholder | Example | Result |
|---|---|---|
| `{name}` | `{name} (old)` | `report (old).pdf` |
| `{n}`, `{n:03}` | `Scan {n:03}` | `Scan 001.pdf`, `Scan 002.pdf` |
| `{date:%Y-%m-%d}` | `{date:%Y-%m-%d} {name}` | `2026-03-14 report.pdf` (date modified) |
| `{ext}` | `{name} [{ext}]` | `report [pdf].pdf` |

### Custom categories

Pass a JSON file with `--rules` to add folders or move extensions between them. Extensions given for a folder that
exists already are added to it, and `"Work/Invoices"` makes a folder in a folder:

```json
{
  "Books": [".epub", ".mobi"],
  "Design": [".psd", ".fig", ".sketch"]
}
```

## How it works

```text
file_organizer/
├── categories.py  # extension -> folder rules, optional JSON additions
├── names.py       # which file and folder names are allowed
├── planner.py     # builds the list of moves for "organize" (changes nothing on disk)
├── renamer.py     # regex / template / case rules for "rename" (changes nothing on disk)
├── duplicates.py  # groups files by size, then by SHA-256 hash
├── history.py     # applies a plan safely and records it for undo
├── cli.py         # command line (argparse sub-commands)
├── gui.py         # desktop app (Tkinter)
└── demo.py        # generates the messy demo folder
```

Some design decisions worth pointing out:

- **Plan, then apply.** `planner`, `renamer` and `duplicates` only *describe* what should happen as a list of
  `Operation(source, target)`. The same plan is shown in the preview, applied by `history.apply()` and stored
  for undo, so the preview is always exactly what happens.
- **All or nothing.** If any move fails, everything already moved is put back. Files whose place is needed first step
  aside under a temporary name, which makes swaps (`a → b`, `b → a`) and case-only renames
  (`photo.jpg → Photo.jpg` on Windows) work.
- **Never overwrite.** When a name is taken, ` (2)`, ` (3)`… is added. Names are compared case-insensitively,
  like Windows and macOS do.
- **Persistent undo.** Each action is saved to a small hidden JSON file in the folder
  (`.file-organizer-history.json`) before the first file moves, so undo works after restarting the app and even
  when an action was cut short. Empty folders created by an action
  are removed again when it is undone.
- **Fast duplicate search.** Only files of the same size can be identical, so most files are never read.
  Files with matching sizes are compared by SHA-256 hash, read in 1 MB chunks so large videos don't fill memory.
  The scan runs in a background thread to keep the window responsive.
  OneDrive files that are only online are skipped instead of downloaded, and so are files another program locks.
- Hidden files, `desktop.ini`, `Thumbs.db`, Office lock files (`~$report.docx`) and unfinished downloads
  (`.crdownload`, `.part`) are never touched,
  and existing sub-folders are left as they are.

## Running the tests

```bash
pip install -e ".[dev]"
pytest
```

The tests run on GitHub Actions on Linux and Windows with Python 3.10, 3.12, 3.13 and 3.14.

## Ideas for later

- Watch a folder and organize new files automatically
- Drag and drop a folder onto the window
- Preview images in the duplicate finder

## License

MIT, see [LICENSE](LICENSE).
