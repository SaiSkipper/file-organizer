"""Command-line interface: file-organizer {organize,rename,duplicates,undo,history} FOLDER."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .categories import Rules
from .duplicates import find_duplicates, plan_duplicates
from .history import apply, load_history, undo_last
from .planner import STRATEGIES, Operation, plan_organize
from .renamer import CASES, TEMPLATE_HELP, RenameOptions, plan_rename

EXIT_OK = 0
EXIT_ERROR = 1


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def show_plan(folder: Path, plan: list[Operation]) -> None:
    for op in plan:
        print(f"  {op.source.relative_to(folder).as_posix()}  →  {op.target.relative_to(folder).as_posix()}")


def confirm(count: int, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        answer = input(f"\nApply {count} change(s)? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def carry_out(folder: Path, plan: list[Operation], action: str, args: argparse.Namespace) -> int:
    if args.dry_run:
        print("\nDry run: nothing was changed.")
        return EXIT_OK
    if not confirm(len(plan), args.yes):
        print("Cancelled.")
        return EXIT_OK
    count = apply(folder, plan, action)
    print(f"\nDone: {count} file(s) changed. To revert: file-organizer undo \"{folder}\"")
    return EXIT_OK


# --------------------------------------------------------------------------- commands


def cmd_organize(folder: Path, args: argparse.Namespace) -> int:
    rules = Rules.from_json(args.rules) if args.rules else Rules()
    plan = plan_organize(folder, args.by, rules)
    if not plan:
        print("Nothing to organize: there are no loose files in this folder.")
        return EXIT_OK

    print(f"{len(plan)} file(s) will be moved ({STRATEGIES[args.by].lower()}):\n")
    for subfolder, count in sorted(Counter(op.reason for op in plan).items()):
        print(f"  {subfolder + '/':<28}{count:>4} file(s)")
    if args.verbose:
        print()
        show_plan(folder, plan)
    return carry_out(folder, plan, f"Organize {STRATEGIES[args.by].lower()}", args)


def cmd_rename(folder: Path, args: argparse.Namespace) -> int:
    options = RenameOptions(find=args.find or "", replace=args.replace or "", template=args.template or "",
                            case=args.case, spaces=args.spaces or "", only=args.only, start=args.start)
    if options.is_empty():
        print("file-organizer: give at least one of --find, --template, --case or --spaces", file=sys.stderr)
        return EXIT_ERROR

    plan = plan_rename(folder, options)
    if not plan:
        print("No file names would change.")
        return EXIT_OK
    print(f"{len(plan)} file(s) will be renamed:\n")
    show_plan(folder, plan)
    return carry_out(folder, plan, "Rename files", args)


def cmd_duplicates(folder: Path, args: argparse.Namespace) -> int:
    skipped: list[Path] = []
    groups = find_duplicates(folder, skipped)
    if skipped:
        print(f"{len(skipped)} file(s) could not be compared (in use, no permission, or only online):")
        for path in skipped[:10]:
            print(f"  {path.relative_to(folder).as_posix()}")
        print()
    if not groups:
        print("No duplicate files found.")
        return EXIT_OK

    copies = sum(len(g.extras) for g in groups)
    wasted = sum(g.wasted for g in groups)
    print(f"Found {copies} duplicate file(s) in {len(groups)} group(s), wasting {human_size(wasted)}:\n")
    for group in groups:
        print(f"  keep  {group.keep.relative_to(folder).as_posix()}  ({human_size(group.size)})")
        for extra in group.extras:
            print(f"   dup  {extra.relative_to(folder).as_posix()}")
    if not args.move:
        print("\nRun again with --move to move the copies into a \"Duplicates\" folder.")
        return EXIT_OK
    return carry_out(folder, plan_duplicates(folder, groups), "Move duplicates", args)


def cmd_undo(folder: Path, args: argparse.Namespace) -> int:
    result = undo_last(folder)
    print(f"Undid \"{result.action}\" from {result.time.replace('T', ' ')}: {result.restored} file(s) put back.")
    for name in result.missing:
        print(f"  could not find {name} (moved or deleted since)")
    return EXIT_OK


def cmd_history(folder: Path, args: argparse.Namespace) -> int:
    batches = load_history(folder)
    if not batches:
        print("No changes recorded in this folder.")
        return EXIT_OK
    for number, batch in enumerate(batches, 1):
        print(f"  {number}. {batch['time'].replace('T', ' ')}  {batch['action']:<32}{len(batch['moves']):>4} file(s)")
    print("\n`file-organizer undo` reverts the last one.")
    return EXIT_OK


COMMANDS = {
    "organize": cmd_organize,
    "rename": cmd_rename,
    "duplicates": cmd_duplicates,
    "undo": cmd_undo,
    "history": cmd_history,
}


# --------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="file-organizer",
        description="Tidy up messy folders: sort files into sub-folders, rename in bulk and find duplicates. "
                    "Every change can be undone.",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, help_text: str, changes_files: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.add_argument("folder", type=Path, help="the folder to work on")
        if changes_files:
            sub.add_argument("-n", "--dry-run", action="store_true", help="only show what would happen")
            sub.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
        return sub

    organize = add("organize", "Move loose files into sub-folders.")
    organize.add_argument("--by", choices=STRATEGIES, default="type",
                          help="type: Images/, Documents/… · date: 2026/11 November/ · type-date: Images/2026/")
    organize.add_argument("--rules", type=Path, help='JSON file with extra categories, e.g. {"Books": [".epub"]}')
    organize.add_argument("-v", "--verbose", action="store_true", help="list every file")

    rename = add("rename", "Rename many files at once.", )
    rename.add_argument("--find", metavar="REGEX", help="regular expression to search for in names")
    rename.add_argument("--replace", metavar="TEXT", default="", help=r"replacement for --find (\1 for groups)")
    rename.add_argument("--template", help=f"new name pattern: {TEMPLATE_HELP}".replace("%", "%%"))
    rename.add_argument("--case", choices=CASES, default="keep", help="change letter case")
    rename.add_argument("--spaces", metavar="TEXT", help='replace spaces, e.g. --spaces "_"')
    rename.add_argument("--only", metavar="PATTERN", default="*", help='only files matching, e.g. "*.jpg"')
    rename.add_argument("--start", type=int, default=1, help="first number for {n} (default: 1)")

    duplicates = add("duplicates", "Find files with identical content (sub-folders included).")
    duplicates.add_argument("--move", action="store_true", help='move the copies into a "Duplicates" folder')

    add("undo", "Revert the last change made in the folder.", changes_files=False)
    add("history", "List the changes that can be undone.", changes_files=False)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    folder = args.folder.expanduser().resolve()
    if not folder.is_dir():
        print(f"file-organizer: not a folder: {args.folder}", file=sys.stderr)
        return EXIT_ERROR

    try:
        return COMMANDS[args.command](folder, args)
    except (ValueError, LookupError, OSError) as error:
        print(f"file-organizer: {error}", file=sys.stderr)
        return EXIT_ERROR
