"""Which folder a file belongs in, decided by its extension."""

from __future__ import annotations

import json
from pathlib import Path

from .names import problem_with

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".svg", ".webp", ".heic", ".tif", ".tiff", ".ico", ".raw",
               ".heif", ".avif", ".jfif", ".psd"],
    "Documents": [".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".ppt", ".pptx", ".epub",
                  ".docm", ".pages", ".mobi"],
    "Spreadsheets": [".xls", ".xlsx", ".csv", ".ods", ".tsv", ".xlsm", ".numbers"],
    "Audio": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".opus", ".amr"],
    "Video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v", ".mpg", ".mpeg", ".3gp"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz", ".zst"],
    "Code": [".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".yml", ".yaml", ".java", ".c",
             ".cpp", ".cs", ".go", ".rs", ".php", ".sh", ".ps1", ".sql", ".ipynb"],
    "Installers": [".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".apk", ".iso"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
}
OTHER = "Other"


def _normalize(extension: str) -> str:
    extension = extension.strip().lower()
    return extension if extension.startswith(".") else f".{extension}"


class Rules:
    """Maps file extensions to category (folder) names."""

    def __init__(self, categories: dict[str, list[str]] | None = None) -> None:
        self.categories = DEFAULT_CATEGORIES if categories is None else categories
        self._by_extension: dict[str, str] = {}
        for name, extensions in self.categories.items():
            for extension in extensions:
                self._by_extension[_normalize(extension)] = name  # later categories win

    def category_for(self, path: Path) -> str:
        return self._by_extension.get(path.suffix.lower(), OTHER)

    @classmethod
    def from_json(cls, path: Path) -> Rules:
        """Load custom categories from a JSON file and add them to the defaults.

        Extensions are added to a folder that exists already ("Images": [".fig"] keeps .jpg there), and
        an extension listed in the file leaves the folder it had. "Work/Invoices" is a folder in a folder.

        Example file:  {"Books": [".epub", ".mobi"], "Design": [".psd", ".fig"]}
        """
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
        except ValueError as error:  # not JSON, or not UTF-8 text
            raise ValueError(f"{path.name} is not valid JSON: {error}") from None

        valid = isinstance(data, dict) and all(
            isinstance(name, str) and name.strip()
            and isinstance(exts, list) and all(isinstance(e, str) and e.strip() for e in exts)
            for name, exts in data.items()
        )
        if not valid:
            raise ValueError(f'{path.name} must look like {{"Folder name": [".ext1", ".ext2"]}}')

        merged = {name: list(exts) for name, exts in DEFAULT_CATEGORIES.items()}
        known = {name.lower(): name for name in merged}
        for name, exts in data.items():
            parts = [part.strip() for part in name.replace("\\", "/").split("/")]
            for part in parts:  # also refuses "..", which would put files outside the folder
                if problem := problem_with(part):
                    raise ValueError(f'{path.name}: the folder name "{name}" {problem}')
            clean = known.setdefault("/".join(parts).lower(), "/".join(parts))
            merged[clean] = merged.pop(clean, []) + exts  # last, so that these extensions win
        return cls(merged)
