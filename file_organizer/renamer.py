"""Bulk renaming with regular expressions, templates and simple clean-ups."""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from .names import problem_with
from .planner import Operation, free_name, list_files, modified

CASES = ("keep", "lower", "upper", "title")
TEMPLATE_HELP = "{name} original name · {n} or {n:03} counter · {date:%Y-%m-%d} date modified · {ext} extension"


_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")  # "don't" is one word: str.title() makes it "Don'T"


@dataclass(frozen=True)
class RenameOptions:
    find: str = ""  # regular expression searched in the name (without extension)
    replace: str = ""  # replacement, may use groups such as \1
    template: str = ""  # builds a new name, see TEMPLATE_HELP
    case: str = "keep"
    spaces: str = ""  # replace runs of spaces with this text, e.g. "_" ("" keeps them)
    only: str = "*"  # only rename files matching this pattern, e.g. "*.jpg"
    start: int = 1  # first value of {n}

    def is_empty(self) -> bool:
        return not (self.find or self.template or self.case != "keep" or self.spaces)


def shorten(text: str, width: int = 60) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def compile_find(find: str) -> re.Pattern[str] | None:
    if not find:
        return None
    try:
        return re.compile(find)
    except re.error as error:
        raise ValueError(f"Invalid regular expression: {error}") from None


def new_name(path: Path, index: int, options: RenameOptions, pattern: re.Pattern[str] | None = None) -> str:
    """The name a file gets; index is its position among the files being renamed."""
    stem, extension = path.stem, path.suffix

    if options.template:
        try:
            stem = options.template.format(
                name=stem, n=options.start + index, date=modified(path), ext=extension.lstrip(".")
            )
        except (KeyError, IndexError, AttributeError, TypeError) as error:
            raise ValueError(f"Unknown placeholder in template: {error}") from None
        except ValueError as error:
            raise ValueError(f"Invalid template: {error}") from None

    if pattern is not None:
        try:
            stem = pattern.sub(options.replace, stem)
        except (re.error, IndexError) as error:
            raise ValueError(f"Invalid replacement: {error}") from None

    if options.case == "lower":
        stem, extension = stem.lower(), extension.lower()
    elif options.case == "upper":
        stem = stem.upper()
    elif options.case == "title":
        stem = _WORD.sub(lambda m: m[0][0].upper() + m[0][1:].lower(), stem)
    elif options.case != "keep":
        raise ValueError(f"case must be one of: {', '.join(CASES)}")

    if options.spaces:
        stem = re.sub(r"\s+", options.spaces, stem.strip())

    stem = stem.strip().rstrip(".")
    if not stem:
        raise ValueError(f"{path.name} would end up with an empty name")
    if stem + extension != path.name and (problem := problem_with(stem + extension)):
        raise ValueError(f'"{shorten(stem)}" {problem}')
    return stem + extension


def plan_rename(folder: Path, options: RenameOptions) -> list[Operation]:
    pattern = compile_find(options.find)
    only = (options.only or "*").lower()
    files = [path for path in list_files(folder) if fnmatch(path.name.lower(), only)]
    proposals = [(path, new_name(path, index, options, pattern)) for index, path in enumerate(files)]

    # Names that stay in the folder after renaming: everything except the files being renamed.
    renamed = {path.name.lower() for path, name in proposals if name != path.name}
    used = {path.name.lower() for path in folder.iterdir()} - renamed

    plan = []
    for path, name in proposals:
        if name == path.name:
            continue
        final = free_name(name, used)
        used.add(final.lower())
        plan.append(Operation(path, folder / final, "renamed"))
    return plan
